"""
Mode alternatif pencarian highlight: kirim LINK YouTube langsung ke Gemini,
biar model yang MENONTON videonya - bukan sekadar membaca transkrip.

Kenapa ini berguna: membaca transkrip hanya melihat teks. Gemini yang menonton
video ikut menangkap ekspresi wajah, gestur, jeda dramatis, dan konteks visual -
sinyal yang sering justru menentukan apakah sebuah momen layak jadi short.

BATASAN YANG SUDAH DIVERIFIKASI (2026-08-18, diuji langsung di mesin ini):

  * HANYA Gemini. Endpoint OpenAI-compatible yang dipakai program untuk provider
    lain MENOLAK video: `Invalid content part type: video_url`. Jadi modul ini
    memakai SDK native `google-genai`, bukan lewat src/llm_client.py.
  * Lewat URL: hanya video PUBLIK (bukan private/unlisted).
  * Boros: satu video podcast panjang = sekitar 424.000 prompt token.
  * Server sering mengembalikan 503 "high demand" - pada pengujian, panggilan
    pertama gagal lalu berhasil di percobaan kedua. Retry WAJIB.
  * Lambat: 26-130 detik per panggilan.

FILE LOKAL (ditambahkan v10). `find_highlights_from_file()` mengunggah video lewat
File API, sehingga podcast yang tidak ada di YouTube ikut bisa "ditonton". Unggahan
podcast utuh memakan waktu dan kuota, jadi untuk pemakaian per-klip potong dulu
rentangnya baru unggah potongannya.

DAFTAR MODEL tidak lagi hardcode - lihat daftar_model(). Daftar tetap selalu jadi
basi karena Google menarik/menambah model tanpa pemberitahuan.

Whisper TETAP dibutuhkan setelah ini: caption per-kata butuh timestamp level kata,
dan Gemini tidak menyediakannya. Mode ini memperbaiki PEMILIHAN MOMEN, bukan
menggantikan transkripsi.
"""
import json
import re
import time

import config

DEFAULT_MODEL = "gemini-3.7-flash"

# Cadangan kalau penemuan model lewat API gagal (offline, key belum diisi, SDK
# lama). Daftar hardcode SELALU jadi basi - Google menarik dan menambah model
# tanpa pemberitahuan, dan `gemini-2.0-flash` / `gemini-2.5-flash` di versi
# sebelumnya sudah mengembalikan HTTP 404 "no longer available". Karena itu
# daftar sebenarnya diambil dari /models milik key yang dipakai.
FALLBACK_MODELS = ("gemini-3.7-flash", "gemini-3.6-flash", "gemini-flash-latest")

# Model yang jelas bukan untuk memahami video - disaring dari hasil penemuan.
BUKAN_MODEL_VIDEO = ("embedding", "aqa", "imagen", "veo", "tts", "image",
                     "learnlm", "gemma")

RETRY_MAX = 3
RETRY_DELAY = 12          # detik; 503 biasanya pulih dalam belasan detik

# File API: unggahan diproses dulu sebelum bisa dipakai.
UPLOAD_POLL_DELAY = 3
UPLOAD_TIMEOUT = 300

_model_cache = {}


class GeminiVideoError(RuntimeError):
    pass


SYSTEM_PROMPT = """Kamu clipper profesional yang memotong podcast panjang jadi
short-form clip (YouTube Shorts/TikTok/Reels) yang viral.

TONTON video ini, lalu pilih {n} momen TERBAIK untuk dijadikan clip vertikal.

Kriteria momen bagus:
- Pernyataan mengejutkan, kontroversial, emosional, atau angka tak terduga
- Cerita personal yang relatable
- Ada twist atau punchline
- Bisa berdiri sendiri tanpa konteks panjang
- Reaksi visual yang kuat (ekspresi, gestur) - kamu bisa MELIHAT ini, manfaatkan
{custom_focus}
ATURAN DURASI DAN BATAS:
- Tiap clip 30-90 detik. Jangan lebih pendek dari 20 detik.
- Momen yang berdekatan dan membahas topik SAMA harus jadi SATU clip, bukan dipecah.
- Antar clip tidak boleh tumpang tindih.
- Mulai dan akhiri di batas kalimat, jangan memotong di tengah ucapan.

Balas HANYA array JSON, tanpa penjelasan, tanpa markdown fence:
[{{
  "start": <detik dari awal video, angka>,
  "end": <detik, angka>,
  "title": "<judul singkat>",
  "hook_caption": "<1 kalimat Bahasa Indonesia super catchy, bikin penasaran, maks 12 kata>",
  "reason": "<1 kalimat kenapa berpotensi viral>",
  "virality_score": <1-10>,
  "suggested_caption": "<caption untuk posting, Bahasa Indonesia, ada emoji & CTA ringan>",
  "suggested_hashtags": ["<5-8 hashtag huruf kecil tanpa spasi>"]
}}]
"""


def is_available(api_key: str = "") -> bool:
    """Apakah mode ini bisa dipakai: SDK terpasang DAN key Gemini ada."""
    try:
        import google.genai  # noqa: F401
    except ImportError:
        return False
    return bool((api_key or "").strip() or (config.GEMINI_API_KEY or "").strip())


def alasan_tidak_tersedia(api_key: str = "", provider: str = "") -> str:
    """Penjelasan singkat untuk ditampilkan di UI kalau opsi ini dimatikan."""
    try:
        import google.genai  # noqa: F401
    except ImportError:
        return "Paket `google-genai` belum terpasang (pip install google-genai)."
    if provider and provider != "gemini":
        return (f"Provider aktif '{provider}' tidak bisa membaca video. Endpoint "
                f"OpenAI-compatible menolak input video - hanya Gemini yang bisa.")
    if not ((api_key or "").strip() or (config.GEMINI_API_KEY or "").strip()):
        return "API key Gemini belum diisi."
    return ""


def _parse_json_array(text: str) -> list:
    text = (text or "").strip()
    text = re.sub(r"^```(json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]", text, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def _panggil_dengan_retry(fn, progress_cb=None):
    """Jalankan fn(), ulangi kalau kena 503/UNAVAILABLE.

    503 terbukti sering muncul pada endpoint video dan biasanya sementara -
    tanpa retry, mode ini terasa rusak padahal cuma perlu dicoba lagi.
    """
    terakhir = None
    for percobaan in range(1, RETRY_MAX + 1):
        try:
            return fn()
        except Exception as exc:                     # noqa: BLE001
            terakhir = exc
            pesan = str(exc)
            kuota = "429" in pesan or "RESOURCE_EXHAUSTED" in pesan
            sementara = "503" in pesan or "UNAVAILABLE" in pesan or kuota
            if not sementara or percobaan == RETRY_MAX:
                raise
            # Rate limit free tier butuh jeda lebih panjang daripada 503 biasa:
            # kuotanya per menit, jadi mencoba lagi 12 detik kemudian hampir
            # pasti kena tolak lagi dan cuma menghabiskan jatah percobaan.
            jeda = 35 if kuota else RETRY_DELAY
            sebab = "kuota Gemini tercapai" if kuota else "server Gemini sibuk"
            catatan = (f"{sebab} (percobaan {percobaan}/{RETRY_MAX}), "
                       f"coba lagi dalam {jeda} detik ...")
            print(f"[gemini_video] {catatan}")
            if progress_cb:
                progress_cb(catatan, 0.3)
            time.sleep(jeda)
    raise terakhir


def _klien(api_key: str = ""):
    """Klien google-genai + key yang dipakai. Melempar pesan yang jelas kalau
    salah satunya tidak ada."""
    try:
        from google import genai
    except ImportError as exc:
        raise GeminiVideoError(
            "Paket `google-genai` belum terpasang. Jalankan: pip install google-genai"
        ) from exc

    key = (api_key or "").strip() or (config.GEMINI_API_KEY or "").strip()
    if not key:
        raise GeminiVideoError("API key Gemini belum diisi.")
    return genai.Client(api_key=key), key


def daftar_model(api_key: str = "", paksa_segar: bool = False) -> list:
    """Model yang BENAR-BENAR tersedia di key ini, hasil dari endpoint /models.

    KENAPA TIDAK HARDCODE. Versi sebelumnya mengunci daftar model di konstanta,
    dan model yang tidak ada di daftar itu diam-diam diturunkan ke default. Dua
    akibatnya sama-sama buruk: model baru (mis. 3.7 Flash) tidak bisa dipilih
    sama sekali, dan model yang sudah ditarik Google tetap ditawarkan lalu gagal
    dengan HTTP 404 saat dipakai. Daftar yang ditanya langsung ke API tidak
    pernah basi.

    Hasilnya di-cache per key selama proses berjalan - satu panggilan ringan,
    tapi tidak perlu diulang tiap kali UI menggambar ulang.
    """
    kunci_cache = (api_key or "").strip() or (config.GEMINI_API_KEY or "").strip()
    if not paksa_segar and kunci_cache in _model_cache:
        return _model_cache[kunci_cache]

    try:
        client, _ = _klien(api_key)
        hasil = []
        for m in client.models.list():
            nama = (getattr(m, "name", "") or "").replace("models/", "")
            if not nama.startswith("gemini-"):
                continue
            if any(x in nama.lower() for x in BUKAN_MODEL_VIDEO):
                continue
            # Nama atributnya berbeda antar versi SDK. Kalau dua-duanya tidak
            # ada, jangan menyaring - lebih baik menawarkan model yang mungkin
            # tidak cocok daripada menyembunyikan semuanya.
            aksi = (getattr(m, "supported_actions", None)
                    or getattr(m, "supported_generation_methods", None))
            if aksi and "generateContent" not in aksi:
                continue
            hasil.append(nama)

        if not hasil:
            raise GeminiVideoError("endpoint /models tidak mengembalikan model apa pun")

        # Flash lebih dulu: untuk menonton video panjang, biayanya jauh lebih
        # masuk akal daripada Pro, dan inilah yang dipakai sehari-hari.
        hasil.sort(key=lambda n: (0 if "flash" in n else 1, n), reverse=False)
        _model_cache[kunci_cache] = hasil
        print(f"[gemini_video] {len(hasil)} model tersedia: {', '.join(hasil[:6])}"
              + (" ..." if len(hasil) > 6 else ""))
        return hasil
    except Exception as exc:                          # noqa: BLE001
        print(f"[gemini_video] gagal mengambil daftar model ({type(exc).__name__}: "
              f"{str(exc)[:120]}) - pakai daftar cadangan")
        return list(FALLBACK_MODELS)


def model_default(api_key: str = "") -> str:
    """Model bawaan yang benar-benar ada di key ini."""
    tersedia = daftar_model(api_key)
    if DEFAULT_MODEL in tersedia:
        return DEFAULT_MODEL
    return tersedia[0] if tersedia else DEFAULT_MODEL


def _unggah_file(client, path: str, progress_cb=None):
    """Unggah video lewat File API dan tunggu sampai siap dipakai.

    File API dibutuhkan supaya file LOKAL ikut bisa "ditonton" - sebelumnya mode
    ini hanya menerima URL YouTube publik, sehingga podcast yang direkam sendiri
    tidak pernah bisa memakainya.
    """
    if progress_cb:
        progress_cb("uploading video to Gemini ...", 0.05)

    berkas = client.files.upload(file=str(path))
    batas = time.time() + UPLOAD_TIMEOUT

    while True:
        keadaan = getattr(getattr(berkas, "state", None), "name", "") or str(
            getattr(berkas, "state", ""))
        if keadaan == "ACTIVE":
            return berkas
        if keadaan == "FAILED":
            raise GeminiVideoError(
                f"Gemini gagal memproses file yang diunggah: "
                f"{getattr(berkas, 'error', '')}")
        if time.time() > batas:
            raise GeminiVideoError(
                f"File masih diproses setelah {UPLOAD_TIMEOUT} detik - dibatalkan.")
        time.sleep(UPLOAD_POLL_DELAY)
        berkas = client.files.get(name=berkas.name)


def _minta_momen(client, model: str, prompt: str, bagian_video, progress_cb=None,
                 label: str = "video") -> list:
    """Inti yang dipakai bersama jalur URL dan jalur file lokal."""
    from google.genai import types

    if progress_cb:
        progress_cb(f"Gemini is watching the {label} (can take 1-2 minutes) ...", 0.1)

    def sekali():
        return client.models.generate_content(
            model=model,
            contents=types.Content(parts=[types.Part(text=prompt), bagian_video]),
        )

    t0 = time.time()
    resp = _panggil_dengan_retry(sekali, progress_cb)
    durasi = time.time() - t0

    pakai = getattr(resp, "usage_metadata", None)
    token = getattr(pakai, "prompt_token_count", None) if pakai else None
    print(f"[gemini_video] selesai dalam {durasi:.0f}s"
          + (f", {token:,} prompt token" if token else ""))

    teks = (getattr(resp, "text", "") or "").strip()
    if not teks:
        raise GeminiVideoError(
            "Gemini tidak mengembalikan teks. Coba model lain atau ulangi."
        )

    try:
        items = _parse_json_array(teks)
    except json.JSONDecodeError as exc:
        raise GeminiVideoError(
            f"Balasan Gemini bukan JSON yang valid: {teks[:200]}"
        ) from exc

    bersih = []
    for it in items:
        try:
            s, e = float(it["start"]), float(it["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if e <= s:
            continue
        bersih.append(it)

    if progress_cb:
        progress_cb(f"Gemini found {len(bersih)} moments", 1.0)
    return bersih


def _prompt_momen(num_clips: int, custom_prompt: str = None) -> str:
    fokus = ""
    if custom_prompt and custom_prompt.strip():
        fokus = (f"\nFOKUS KHUSUS dari user: \"{custom_prompt.strip()}\". "
                 f"Prioritaskan momen yang berkaitan dengan ini.\n")
    return SYSTEM_PROMPT.format(n=num_clips, custom_focus=fokus)


def find_highlights_from_url(url: str, num_clips: int = 3, custom_prompt: str = None,
                             api_key: str = "", model: str = "",
                             progress_cb=None) -> list:
    """Minta Gemini menonton video YouTube dan mengembalikan daftar momen.

    Return list dict (bukan objek Highlight) supaya pemanggil bisa menyaring dan
    men-snap timestamp-nya ke batas kata memakai transkrip.
    """
    from google.genai import types

    client, _ = _klien(api_key)
    # Nama model TIDAK lagi dipaksa masuk daftar putih. Kalau modelnya keliru,
    # API menjawab dengan pesan yang jelas - itu jauh lebih berguna daripada
    # diam-diam diturunkan ke model lain seperti perilaku sebelumnya.
    model = (model or "").strip() or model_default(api_key)

    return _minta_momen(
        client, model, _prompt_momen(num_clips, custom_prompt),
        types.Part(file_data=types.FileData(file_uri=url)),
        progress_cb, label="YouTube video",
    )


def find_highlights_from_file(path: str, num_clips: int = 3, custom_prompt: str = None,
                              api_key: str = "", model: str = "",
                              progress_cb=None) -> list:
    """Sama seperti find_highlights_from_url, tapi untuk file video LOKAL.

    Filenya diunggah lewat File API dulu. Perlu diketahui: unggahan podcast utuh
    memakan waktu dan kuota - untuk penyempurnaan batas per-klip, potong dulu
    rentang yang dibutuhkan lalu unggah potongannya saja.
    """
    client, _ = _klien(api_key)
    model = (model or "").strip() or model_default(api_key)

    berkas = _unggah_file(client, path, progress_cb)
    try:
        return _minta_momen(
            client, model, _prompt_momen(num_clips, custom_prompt),
            berkas, progress_cb, label="uploaded video",
        )
    finally:
        # File API menyimpan unggahan 48 jam dan dihitung terhadap kuota
        # penyimpanan project. Dibersihkan sendiri supaya pemakaian berulang
        # tidak menumpuk sisa file.
        try:
            client.files.delete(name=berkas.name)
        except Exception:                             # noqa: BLE001
            pass

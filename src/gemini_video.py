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
  * Hanya video PUBLIK (bukan private/unlisted).
  * Boros: satu video podcast panjang = sekitar 424.000 prompt token.
  * Server sering mengembalikan 503 "high demand" - pada pengujian, panggilan
    pertama gagal lalu berhasil di percobaan kedua. Retry WAJIB.
  * Lambat: 26-130 detik per panggilan.

Whisper TETAP dibutuhkan setelah ini: caption per-kata butuh timestamp level kata,
dan Gemini tidak menyediakannya. Mode ini memperbaiki PEMILIHAN MOMEN, bukan
menggantikan transkripsi.
"""
import json
import re
import time

import config

DEFAULT_MODEL = "gemini-flash-latest"
SUPPORTED_MODELS = ("gemini-flash-latest", "gemini-3.6-flash", "gemini-3.7-flash")

RETRY_MAX = 3
RETRY_DELAY = 12          # detik; 503 biasanya pulih dalam belasan detik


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
            sementara = "503" in pesan or "UNAVAILABLE" in pesan or "429" in pesan
            if not sementara or percobaan == RETRY_MAX:
                raise
            catatan = (f"server Gemini sibuk (percobaan {percobaan}/{RETRY_MAX}), "
                       f"coba lagi dalam {RETRY_DELAY} detik ...")
            print(f"[gemini_video] {catatan}")
            if progress_cb:
                progress_cb(catatan, 0.3)
            time.sleep(RETRY_DELAY)
    raise terakhir


def find_highlights_from_url(url: str, num_clips: int = 3, custom_prompt: str = None,
                             api_key: str = "", model: str = DEFAULT_MODEL,
                             progress_cb=None) -> list:
    """Minta Gemini menonton video YouTube dan mengembalikan daftar momen.

    Return list dict (bukan objek Highlight) supaya pemanggil bisa menyaring dan
    men-snap timestamp-nya ke batas kata memakai transkrip.
    """
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise GeminiVideoError(
            "Paket `google-genai` belum terpasang. Jalankan: pip install google-genai"
        ) from exc

    key = (api_key or "").strip() or (config.GEMINI_API_KEY or "").strip()
    if not key:
        raise GeminiVideoError("API key Gemini belum diisi.")
    if model not in SUPPORTED_MODELS:
        model = DEFAULT_MODEL

    fokus = ""
    if custom_prompt and custom_prompt.strip():
        fokus = (f"\nFOKUS KHUSUS dari user: \"{custom_prompt.strip()}\". "
                 f"Prioritaskan momen yang berkaitan dengan ini.\n")

    prompt = SYSTEM_PROMPT.format(n=num_clips, custom_focus=fokus)
    client = genai.Client(api_key=key)

    if progress_cb:
        progress_cb("Gemini is watching the video (can take 1-2 minutes) ...", 0.1)

    def sekali():
        return client.models.generate_content(
            model=model,
            contents=types.Content(parts=[
                types.Part(text=prompt),
                types.Part(file_data=types.FileData(file_uri=url)),
            ]),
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

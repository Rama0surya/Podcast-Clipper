"""
B-roll untuk opening: cari, unduh, dan siapkan footage pendek yang relevan dengan
topik highlight, untuk ditumpuk di atas detik-detik awal clip.

Tiga sumber, bisa dipilih di UI:

  "pexels"  - stock footage berlisensi bebas (CC0). AMAN dipakai komersial.
  "youtube" - klip dari YouTube berdasarkan kata kunci hasil LLM. Paling nyambung
              dengan isu yang dibahas, TAPI footage-nya milik orang lain.
  "local"   - folder koleksi milikmu sendiri.

CATATAN JUJUR SOAL HAK CIPTA
Zoom, crop 9:16, dan color grading di modul ini ada supaya b-roll MENYATU dengan
gaya video - bukan untuk menghindari klaim. Transformasi seperti itu tidak
menghapus hak cipta dan tidak andal menghindari Content ID. Kalau kamu memakai
sumber "youtube", tanggung jawab atas hak pakainya ada padamu.

Semua kegagalan di modul ini FAIL SOFT: get_broll_for_highlight() mengembalikan
None, dan opening jatuh ke perilaku tanpa b-roll. B-roll tidak boleh pernah
menggagalkan render.
"""
from dataclasses import dataclass, field
from pathlib import Path

import requests

import config
from . import utils, color

PEXELS_SEARCH_URL = "https://api.pexels.com/videos/search"
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")

LICENSE_NOTES = {
    "pexels": "Pexels - free for commercial use, no attribution required.",
    "youtube": ("Third-party footage. The usage rights are your responsibility. "
                "Visual transformation does NOT remove copyright."),
    "local": "Your own files.",
}


@dataclass
class BrollCandidate:
    provider: str
    url: str
    title: str = ""
    duration: float = 0.0
    width: int = 0
    height: int = 0
    thumbnail: str = ""
    author: str = ""
    license_note: str = ""
    extra: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# kata kunci
# --------------------------------------------------------------------------- #
BROLL_QUERY_SYSTEM = """Kamu asisten editor video pendek berbahasa Indonesia.

Diberi judul dan isi sebuah potongan podcast, buat kata kunci PENCARIAN VIDEO
untuk mencari footage b-roll yang cocok dipakai sebagai pembuka.

Aturan:
- Balas HANYA array JSON berisi string. Tanpa penjelasan, tanpa markdown fence.
- Maksimal {n} kata kunci, tiap kata kunci 2-5 kata.
- Kata kunci harus VISUAL (sesuatu yang bisa difilmkan), bukan abstrak.
  Baik : "gedung perkantoran jakarta", "orang menghitung uang"
  Buruk: "kesenjangan ekonomi", "rasa frustrasi"
- Urutkan dari yang paling relevan.

Contoh keluaran: ["antrian orang kantor", "uang rupiah ditumpuk", "kemacetan jakarta"]
"""


def generate_broll_queries(highlight, llm_cfg=None, style=None, max_queries: int = 3) -> list:
    """Kata kunci pencarian b-roll.

    Kalau style.broll_queries diisi manual, LLM dilewati sepenuhnya. Kalau LLM
    gagal, jatuh ke kata-kata dari judul highlight - jangan sampai b-roll batal
    hanya karena LLM error.
    """
    manual = (getattr(style, "broll_queries", "") or "").strip()
    if manual:
        return [q.strip() for q in manual.split(",") if q.strip()][:max_queries]

    fallback = [" ".join((highlight.title or "").split()[:4])] or []

    if llm_cfg is None:
        return [q for q in fallback if q]

    try:
        from . import llm_client
        from .highlight_finder import _parse_json_array

        user = (f"Judul: {highlight.title}\n"
                f"Hook: {highlight.hook_caption}\n"
                f"Alasan menarik: {getattr(highlight, 'reason', '')}\n")
        raw = llm_client.chat(BROLL_QUERY_SYSTEM.format(n=max_queries), user,
                              llm_cfg, max_tokens=2000)
        got = _parse_json_array(raw)
        queries = [str(q).strip() for q in got if str(q).strip()][:max_queries]
        return queries or [q for q in fallback if q]
    except Exception as exc:                        # noqa: BLE001
        print(f"[broll] gagal bikin kata kunci lewat LLM ({type(exc).__name__}), "
              f"pakai judul highlight")
        return [q for q in fallback if q]


# --------------------------------------------------------------------------- #
# pencarian per provider
# --------------------------------------------------------------------------- #
def search_pexels(query: str, api_key: str = "", min_duration: int = 3,
                  max_duration: int = 30, limit: int = 10) -> list:
    key = (api_key or config.PEXELS_API_KEY or "").strip()
    if not key:
        raise EnvironmentError("PEXELS_API_KEY belum diisi - sumber b-roll Pexels butuh ini.")

    resp = requests.get(
        PEXELS_SEARCH_URL, headers={"Authorization": key},
        params={"query": query, "orientation": "portrait", "per_page": limit},
        timeout=20,
    )
    resp.raise_for_status()

    out = []
    for v in resp.json().get("videos", []):
        dur = float(v.get("duration", 0) or 0)
        if not (min_duration <= dur <= max_duration):
            continue
        files = sorted(
            [f for f in v.get("video_files", []) if f.get("height", 0) >= f.get("width", 1)],
            key=lambda f: f.get("height", 0), reverse=True,
        )
        if not files:
            continue
        out.append(BrollCandidate(
            provider="pexels", url=files[0]["link"], title=query, duration=dur,
            width=files[0].get("width", 0), height=files[0].get("height", 0),
            thumbnail=v.get("image", ""), author=(v.get("user") or {}).get("name", ""),
            license_note=LICENSE_NOTES["pexels"],
        ))
    return out


def search_youtube(query: str, max_results: int = 8, min_duration: float = 5,
                   max_duration: float = 1800, cookiefile: str = None) -> list:
    """Cari kandidat lewat yt-dlp `ytsearch`. Pakai extract_flat supaya cepat -
    metadata penuh baru diambil saat mengunduh."""
    try:
        import yt_dlp
    except ImportError:
        return []

    opts = {"quiet": True, "no_warnings": True, "skip_download": True,
            "extract_flat": "in_playlist", "noplaylist": True}
    if cookiefile:
        opts["cookiefile"] = cookiefile

    out = []
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)

    for e in (info or {}).get("entries", []) or []:
        if not e:
            continue
        dur = float(e.get("duration") or 0)
        if dur and not (min_duration <= dur <= max_duration):
            continue
        url = e.get("url") or e.get("webpage_url") or ""
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={e.get('id')}"
        out.append(BrollCandidate(
            provider="youtube", url=url, title=e.get("title", ""), duration=dur,
            thumbnail=(e.get("thumbnails") or [{}])[0].get("url", ""),
            author=e.get("uploader", ""), license_note=LICENSE_NOTES["youtube"],
        ))
    return out


def search_local(folder: str, query: str = "") -> list:
    """Cari di folder lokal. Kalau `query` diisi, file yang namanya memuat salah
    satu kata kunci diprioritaskan."""
    d = Path(folder or "")
    if not d.is_dir():
        return []

    files = [f for f in sorted(d.rglob("*")) if f.suffix.lower() in VIDEO_EXTS]
    terms = [t.lower() for t in query.split() if len(t) > 2]

    def score(f):
        name = f.stem.lower()
        return -sum(1 for t in terms if t in name)

    out = []
    for f in sorted(files, key=score):
        try:
            info = utils.ffprobe_info(str(f))
        except Exception:                            # noqa: BLE001
            continue
        out.append(BrollCandidate(
            provider="local", url=str(f), title=f.stem, duration=info["duration"],
            width=info["width"], height=info["height"],
            license_note=LICENSE_NOTES["local"],
        ))
    return out


def search(query: str, style, pexels_api_key: str = "", cookiefile: str = None) -> list:
    provider = getattr(style, "broll_provider", "off")
    limit = int(getattr(style, "broll_max_results", 8))

    if provider == "pexels":
        return search_pexels(query, api_key=pexels_api_key, limit=limit)
    if provider == "youtube":
        return search_youtube(query, max_results=limit, cookiefile=cookiefile)
    if provider == "local":
        return search_local(getattr(style, "broll_local_folder", ""), query)
    return []


# --------------------------------------------------------------------------- #
# unduh & siapkan
# --------------------------------------------------------------------------- #
def download_candidate(cand: BrollCandidate, out_path: str, want_seconds: float = 8.0,
                       start_offset: float = 0.0, progress_cb=None,
                       cookiefile: str = None) -> str:
    """Ambil footage-nya. Untuk YouTube HANYA jendela yang dibutuhkan yang diunduh
    (download_ranges), jadi hitungan detik - bukan mengunduh video utuh."""
    if cand.provider == "local":
        return cand.url

    if cand.provider == "pexels":
        with requests.get(cand.url, stream=True, timeout=90) as r:
            r.raise_for_status()
            with open(out_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
        return out_path

    # youtube
    import yt_dlp
    from yt_dlp.utils import download_range_func

    start = max(0.0, float(start_offset))
    end = start + max(1.0, float(want_seconds)) + 1.0

    opts = {
        "outtmpl": str(out_path),
        "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        "merge_output_format": "mp4",
        "quiet": True, "no_warnings": True, "noplaylist": True, "retries": 2,
        # inilah yang bikin cepat: cuma potongan yang diminta yang diambil
        "download_ranges": download_range_func(None, [(start, end)]),
        "force_keyframes_at_cuts": True,
    }
    if cookiefile:
        opts["cookiefile"] = cookiefile

    from .downloader import PLAYER_CLIENT_CHAIN
    last = None
    for client in PLAYER_CLIENT_CHAIN:
        o = dict(opts)
        if client:
            o["extractor_args"] = {"youtube": {"player_client": [client]}}
        try:
            with yt_dlp.YoutubeDL(o) as ydl:
                ydl.download([cand.url])
            if Path(out_path).exists():
                return out_path
        except Exception as exc:                     # noqa: BLE001
            last = exc
            continue
    raise RuntimeError(f"gagal unduh b-roll dari YouTube: {last}")


def prepare_broll(src_path: str, out_path: str, duration: float, style,
                  start_offset: float = 0.0) -> str:
    """Ubah footage apa pun jadi 9:16 full-bleed dengan perlakuan blur background
    yang sama seperti reframe_fit, plus zoom & grading supaya menyatu dengan klip.

    Satu panggilan ffmpeg - fit, zoom, crop, dan grade sekaligus.
    """
    W, H = style.width, style.height
    zoom = max(1.0, float(getattr(style, "broll_zoom", 1.08)))
    zw, zh = int(W * zoom), int(H * zoom)
    # dimensi harus genap untuk yuv420p
    zw -= zw % 2
    zh -= zh % 2

    grade = color.grade_chain(
        getattr(style, "broll_grade", "") or style.color_grade,
        style.color_grade_intensity, style.color_lut_path,
    )
    grade_tail = f",{grade}" if grade else ""

    filter_complex = (
        f"[0:v]split=2[bg][fg];"
        f"[bg]scale={W}:{H}:force_original_aspect_ratio=increase,"
        f"crop={W}:{H},gblur=sigma=25,eq=brightness=-0.08:saturation=1.1[bgblur];"
        f"[fg]scale={W}:-2[fgs];"
        f"[bgblur][fgs]overlay=(W-w)/2:(H-h)/2:shortest=1[flat];"
        f"[flat]scale={zw}:{zh},crop={W}:{H}:({zw}-{W})/2:({zh}-{H})/2,"
        f"setsar=1{grade_tail}[outv]"
    )

    utils.run([
        "ffmpeg", "-y",
        "-ss", f"{max(0.0, float(start_offset)):.3f}",
        "-i", str(src_path),
        "-t", f"{float(duration):.3f}",
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-an",                                   # audio b-roll dibuang: audio podcast yang jalan
        *utils.encoder_args(style, "intermediate"),
        "-r", str(style.fps),
        str(out_path),
    ])
    return out_path


def get_broll_for_highlight(highlight, out_path: str, style, llm_cfg=None,
                            pexels_api_key: str = "", progress_cb=None,
                            cookiefile: str = None):
    """Alur lengkap: kata kunci -> cari -> unduh -> siapkan 9:16.

    Return path file siap pakai, atau None kalau apa pun gagal. TIDAK PERNAH raise -
    b-roll adalah pemanis, bukan syarat.
    """
    provider = getattr(style, "broll_provider", "off")
    if not provider or provider == "off":
        return None

    duration = float(style.hook_duration_sec)
    raw = str(Path(out_path).with_name(Path(out_path).stem + "_src.mp4"))

    try:
        queries = generate_broll_queries(highlight, llm_cfg=llm_cfg, style=style)
        if not queries:
            return None
        print(f"[broll] kata kunci: {queries}")

        for q in queries:
            try:
                cands = search(q, style, pexels_api_key=pexels_api_key,
                               cookiefile=cookiefile)
            except Exception as exc:                 # noqa: BLE001
                print(f"[broll] pencarian '{q}' gagal: {type(exc).__name__}: {exc}")
                continue
            if not cands:
                continue

            for cand in cands[:3]:
                try:
                    if progress_cb:
                        progress_cb(f"fetching b-roll: {cand.title[:40]}", 0.55)
                    src = download_candidate(
                        cand, raw, want_seconds=duration,
                        start_offset=float(getattr(style, "broll_start_offset", 0.0)),
                        cookiefile=cookiefile,
                    )
                    prepare_broll(src, out_path, duration, style,
                                  start_offset=float(getattr(style, "broll_start_offset", 0.0))
                                  if cand.provider == "local" else 0.0)
                    print(f"[broll] pakai [{cand.provider}] {cand.title[:60]}")
                    return out_path
                except Exception as exc:             # noqa: BLE001
                    print(f"[broll] kandidat gagal ({type(exc).__name__}: {exc}), coba lain")
                    continue

        print("[broll] tidak ada kandidat yang berhasil - opening tanpa b-roll")
        return None
    except Exception as exc:                         # noqa: BLE001
        print(f"[broll] dilewati: {type(exc).__name__}: {exc}")
        return None


# --------------------------------------------------------------------------- #
# kompatibilitas API lama
# --------------------------------------------------------------------------- #
def search_vertical_clip(query: str, min_duration: int = 3, max_duration: int = 20,
                         api_key: str = None):
    """API lama - dipertahankan supaya kode/eksperimen lama tidak patah."""
    got = search_pexels(query, api_key=api_key or "", min_duration=min_duration,
                        max_duration=max_duration)
    return got[0].url if got else None


def download_broll(query: str, out_path: str, api_key: str = None) -> str:
    """API lama. api_key diteruskan eksplisit supaya key dari Web UI dipakai."""
    url = search_vertical_clip(query, api_key=api_key)
    if not url:
        raise RuntimeError(f"Tidak ada B-roll vertikal ditemukan untuk query: '{query}'")
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    return out_path

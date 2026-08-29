"""Helper umum: menjalankan ffmpeg/ffprobe, format waktu, dsb.

Semua fungsi di sini ditulis supaya jalan sama baiknya di Windows, macOS, maupun
Linux — lihat `ffmpeg_escape_path()` khususnya untuk kenapa ini penting di Windows.
"""
import json
import re
import platform
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def has_nvenc() -> bool:
    """Apakah ffmpeg build ini punya encoder NVENC (GPU NVIDIA)?

    Di-cache karena memanggil `ffmpeg -encoders` butuh ~100ms dan hasilnya tidak
    berubah selama proses hidup. Catatan jujur: NVENC belum tentu lebih cepat
    untuk klip pendek (overhead startup mendominasi); keuntungannya terasa pada
    klip panjang 1080x1920 dan pada beban CPU yang jadi lebih ringan.
    """
    try:
        out = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=20,
        )
        return "h264_nvenc" in (out.stdout or "")
    except (OSError, subprocess.SubprocessError):
        return False


def encoder_args(style=None, quality: str = "final") -> list:
    """Argumen encoder video sesuai StyleOptions.

    quality "intermediate" dipakai untuk file antara (lebih bagus, supaya
    re-encode berikutnya tidak menumpuk artefak), "final" untuk output akhir.
    """
    enc = getattr(style, "video_encoder", "auto") if style else "auto"
    if enc == "auto":
        enc = "h264_nvenc" if has_nvenc() else "libx264"

    if enc == "h264_nvenc":
        cq = int(getattr(style, "nvenc_cq", 19) if style else 19)
        if quality == "intermediate":
            cq = max(1, cq - 2)
        preset = getattr(style, "nvenc_preset", "p6") if style else "p6"
        args = ["-c:v", "h264_nvenc", "-preset", preset, "-tune", "hq",
                "-rc", "vbr", "-cq", str(cq), "-b:v", "0",
                "-profile:v", "high", "-bf", "3"]
        # AQ dan lookahead menekan banding pada gradien halus - paling kelihatan
        # di background blur mode "fit", yang mengisi hampir separuh frame.
        if getattr(style, "nvenc_spatial_aq", True) if style else True:
            args += ["-spatial-aq", "1", "-aq-strength", "8"]
        la = int(getattr(style, "nvenc_lookahead", 20) if style else 20)
        if la > 0:
            args += ["-rc-lookahead", str(la)]
        return args

    crf = int(getattr(style, "x264_crf", 18) if style else 18)
    preset = getattr(style, "x264_preset", "veryfast") if style else "veryfast"
    if quality == "intermediate":
        crf = max(0, crf - 2)
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf)]


def folder_output_untuk(judul_sumber: str, base_dir, pakai_subfolder: bool = True):
    """Folder output untuk satu sumber podcast.

    Tiap podcast dapat subfoldernya sendiri, dinamai judul aslinya - tanpa ini,
    hasil dari beberapa podcast bercampur jadi satu dan sulit dilacak.

    Helper ini SENGAJA dipakai bersama oleh CLI, mode Auto, dan tab Render.
    Sebelumnya logikanya cuma ada di main.py, sehingga hasil dari Web UI tetap
    menumpuk datar di output/ - persis keluhan yang muncul di pemakaian nyata.
    """
    d = Path(base_dir)
    if pakai_subfolder:
        nama = sanitize_filename((judul_sumber or "").strip(), max_len=80)
        nama = nama.rstrip("_. ").strip()
        if nama and nama.lower() != "file":
            d = d / nama
    return ensure_dir(d)


def run(cmd: list, quiet: bool = True):
    """Jalankan command list via subprocess, raise kalau gagal.
    Pakai list argumen (bukan string shell) supaya path berspasi/karakter aneh
    aman otomatis di semua OS tanpa perlu quoting manual."""
    cmd = [str(c) for c in cmd]
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE if quiet else None,
        stderr=subprocess.PIPE if quiet else None,
        text=True,
        encoding="utf-8",
        errors="replace",  # cegah crash kalau output ffmpeg ada karakter non-UTF8
        shell=False,
    )
    if result.returncode != 0:
        stderr = result.stderr if quiet else "(lihat output di atas)"
        raise RuntimeError(
            f"Command gagal ({result.returncode}): {' '.join(cmd)}\n{stderr}"
        )
    return result


def is_windows() -> bool:
    return platform.system() == "Windows"


def _ffmpeg_escape_once(s: str) -> str:
    """Satu tingkat escape. URUTAN PENTING: backslash digandakan DULU, baru ':'
    di-escape — kalau dibalik, pass kedua akan merusak escape dari pass pertama."""
    return s.replace("\\", "\\\\").replace(":", "\\:")


def ffmpeg_escape_path(path) -> str:
    """
    Escape path untuk dipakai SEBAGAI NILAI di dalam filter ffmpeg (mis. `ass=...`,
    `subtitles=...`, `fontsdir=...`) — BUKAN untuk argumen -i/-o biasa (itu tidak
    perlu escape apapun karena diteruskan sebagai argumen list, aman otomatis).

    Kenapa perlu DUA tingkat escape: nilai filter dilewatkan ke DUA parser berurutan.
    Pertama parser deskripsi filtergraph (yang memakan '\\:' jadi ':'), lalu parser
    opsi per-filter yang MEMECAH ':' LAGI. Escape satu tingkat bikin
    'ass=E\\:/x.ass' berubah jadi 'ass=E:/x.ass' di parser kedua, sehingga filter
    `ass` salah membaca posisional: filename='E', original_size='/x.ass' -> error
    "Unable to parse original_size" dan render mati.

    'E:/a/b.ass' -> 'E\\\\\\:/a/b.ass'  (harfiah: E \\ \\ \\ : / a / b . a s s)
    """
    p = str(Path(path).resolve())
    p = p.replace("\\", "/")   # ffmpeg terima forward-slash di Windows
    return _ffmpeg_escape_once(_ffmpeg_escape_once(p))


def sanitize_filename(name: str, max_len: int = 120) -> str:
    """Bersihkan nama file dari karakter yang tidak valid di Windows
    (< > : " / \\ | ? *) supaya aman dipakai sebagai nama file/folder di semua OS."""
    invalid = '<>:"/\\|?*'
    cleaned = "".join("_" if c in invalid else c for c in name)
    cleaned = cleaned.strip(" .")  # Windows tidak suka trailing dot/spasi
    return cleaned[:max_len] or "file"


def ffprobe_info(path: str) -> dict:
    """Ambil metadata video (durasi, resolusi, fps) via ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(path),
    ]
    out = run(cmd).stdout
    data = json.loads(out)
    video_stream = next(
        (s for s in data["streams"] if s["codec_type"] == "video"), None
    )
    duration = float(data["format"].get("duration", 0))
    width = height = 0
    fps = 30.0
    if video_stream:
        width = int(video_stream.get("width", 0))
        height = int(video_stream.get("height", 0))
        rate = video_stream.get("r_frame_rate", "30/1")
        num, den = rate.split("/")
        fps = float(num) / float(den) if float(den) != 0 else 30.0
    return {"duration": duration, "width": width, "height": height, "fps": fps}


def check_binaries():
    """Pastikan ffmpeg & ffprobe tersedia di PATH (cross-platform)."""
    missing = [b for b in ("ffmpeg", "ffprobe") if shutil.which(b) is None]
    if missing:
        if is_windows():
            hint = (
                "Windows: install lewat 'winget install ffmpeg' (PowerShell/CMD), atau "
                "download dari https://ffmpeg.org/download.html lalu tambahkan folder "
                "'bin'-nya ke PATH (System Properties > Environment Variables)."
            )
        else:
            hint = "Install ffmpeg: 'apt install ffmpeg' (Linux) / 'brew install ffmpeg' (macOS)."
        raise EnvironmentError(
            f"Binary berikut tidak ditemukan di PATH: {missing}. {hint}"
        )


def ass_timestamp(seconds: float) -> str:
    """Konversi detik -> format timestamp ASS: H:MM:SS.cc"""
    if seconds < 0:
        seconds = 0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    """Konversi warna hex '#RRGGBB' (format yang dipakai color picker di UI)
    ke format warna ASS '&HAABBGGRR' (urutan byte kebalikan + alpha di depan)."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        raise ValueError(f"Warna hex tidak valid: {hex_color}")
    r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
    return f"&H{alpha:02X}{b.upper()}{g.upper()}{r.upper()}"


def hex_to_rgba(hex_color: str, alpha: int = 255):
    hex_color = hex_color.lstrip("#")
    r, g, b = tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return (r, g, b, alpha)


def ensure_dir(path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p

def format_mmss(seconds: float, decimals: int = 0) -> str:
    """Detik -> "MM:SS" (atau "H:MM:SS" kalau lewat satu jam), untuk DIBACA manusia.

    Beda tujuan dengan ass_timestamp: yang itu format wajib libass, ini untuk UI.
    Dipakai supaya posisi klip di dalam podcast bisa langsung dicocokkan dengan
    player - "229s" memaksa user menghitung sendiri, "03:49" tidak.
    """
    try:
        total = float(seconds)
    except (TypeError, ValueError):
        return "--:--"
    if total < 0:
        total = 0.0

    # Bulatkan LEBIH DULU, baru dipecah. Kalau dibalik, 59.9 detik dengan
    # decimals=0 berubah jadi "00:60" - pembulatannya tidak pernah naik ke menit.
    total = round(total, decimals)

    jam = int(total // 3600)
    menit = int((total % 3600) // 60)
    detik = total % 60

    lebar = 2 + (decimals + 1 if decimals > 0 else 0)
    inti = f"{menit:02d}:{detik:0{lebar}.{decimals}f}"
    return f"{jam}:{inti}" if jam else inti


# "1:02:03.4" | "03:49.2" | "3:49" | "229.2" - semuanya sah.
_POLA_WAKTU = re.compile(
    r"^\s*(?:(?P<jam>\d+):)?(?:(?P<menit>\d+):)?(?P<detik>\d+(?:[.,]\d+)?)\s*$"
)


def parse_mmss(text) -> "float | None":
    """Teks waktu -> detik, atau None kalau tidak masuk akal.

    Sengaja mengembalikan None alih-alih melempar: ini dipanggil dari kolom teks
    yang diketik user, dan satu ketikan setengah jadi tidak boleh menjatuhkan
    seluruh halaman. Pemanggil yang memutuskan cara menandainya.
    """
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text) if float(text) >= 0 else None

    m = _POLA_WAKTU.match(str(text))
    if not m:
        return None

    detik = float(m.group("detik").replace(",", "."))
    menit = int(m.group("menit") or 0)
    jam = int(m.group("jam") or 0)

    # "3:49" hanya punya dua bagian: regex menaruhnya di jam+detik, padahal
    # maksudnya menit+detik. Geser supaya penafsirannya sesuai kebiasaan orang.
    if m.group("jam") and not m.group("menit"):
        menit, jam = jam, 0

    if detik >= 60 and (menit or jam):
        return None                      # "03:75" bukan waktu yang sah
    return jam * 3600 + menit * 60 + detik

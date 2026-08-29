"""
Konfigurasi global untuk Podcast Clipper.
Semua nilai bisa di-override lewat file .env (lihat .env.example).
"""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent
load_dotenv(ROOT_DIR / ".env")

# ---- API keys ----
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")

# ElevenLabs: generate sound effect & background music.
# Opsional - tanpa ini, program memakai SFX sintetis ffmpeg dan musik lokal.
# Menerima dua nama env supaya .env yang sudah terlanjur memakai
# ELEVENLABS_KEY tidak perlu diganti.
ELEVENLABS_API_KEY = (os.getenv("ELEVENLABS_API_KEY", "")
                      or os.getenv("ELEVENLABS_KEY", ""))

# Cookies browser untuk yt-dlp. Tanpa ini, YouTube sering menolak unduhan anonim
# (403) dan client cadangan hanya menyediakan 360p. Lihat .env.example.
YOUTUBE_COOKIEFILE = os.getenv("YOUTUBE_COOKIEFILE", "")

# ---- Whisper (transkripsi lokal) ----
WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "medium")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "id") or None

# ---- Output video ----
OUTPUT_WIDTH = int(os.getenv("OUTPUT_WIDTH", 1080))
OUTPUT_HEIGHT = int(os.getenv("OUTPUT_HEIGHT", 1920))
OUTPUT_FPS = int(os.getenv("OUTPUT_FPS", 30))

# ---- Paths ----
ASSETS_DIR = ROOT_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
MUSIC_DIR = ASSETS_DIR / "music"
SFX_DIR = ASSETS_DIR / "sfx"
LUTS_DIR = ASSETS_DIR / "luts"
MODELS_DIR = ASSETS_DIR / "models"
TEMP_DIR = ROOT_DIR / "temp"
OUTPUT_DIR = ROOT_DIR / "output"
TEMP_DIR.mkdir(exist_ok=True, parents=True)
OUTPUT_DIR.mkdir(exist_ok=True, parents=True)

# ---- Fallback font ----
# Dipakai kalau assets/fonts/ kosong. Nama family (untuk ASS/libass) dan nama file
# (untuk Pillow, yang me-resolve nama polos ke direktori font sistem di Windows).
# Tanpa ini, Pillow jatuh ke ImageFont.load_default() -> bitmap kecil & hook card jelek.
FONT_FALLBACK_FAMILIES = [
    "Poppins ExtraBold", "Montserrat ExtraBold",
    "Segoe UI Black", "Impact", "Arial Black", "Arial",
]
FONT_FALLBACK_FILES = ["seguibl.ttf", "impact.ttf", "ariblk.ttf", "arialbd.ttf"]
# Font emoji BERWARNA untuk overlay emoji (src/emoji_overlay.py).
# Kosong = biar modul itu yang mencari sendiri; daftar kandidatnya sudah memuat
# assets/fonts/NotoColorEmoji.ttf, Segoe UI Emoji di Windows, dan lokasi Noto
# di Linux. Isi ini hanya kalau fontmu ada di tempat yang tidak lazim.
EMOJI_FONT_PATH = os.getenv("EMOJI_FONT_PATH", "")

# ---- Style caption kata-per-kata (badan clip) ----
CAPTION_FONT = os.getenv("CAPTION_FONT", "Poppins ExtraBold")
CAPTION_FONT_SIZE = int(os.getenv("CAPTION_FONT_SIZE", 88))
CAPTION_WORDS_PER_GROUP = int(os.getenv("CAPTION_WORDS_PER_GROUP", 2))
CAPTION_COLOR_PRIMARY = "&H00FFFFFF"     # putih (format ASS: &HAABBGGRR)
CAPTION_COLOR_EMPHASIS = "&H0000E5FF"    # kuning keemasan untuk kata penting
CAPTION_OUTLINE_COLOR = "&H00000000"     # hitam
CAPTION_MARGIN_V = int(os.getenv("CAPTION_MARGIN_V", 760))  # jarak dari bawah

# ---- Hook opening ----
HOOK_DURATION_SEC = float(os.getenv("HOOK_DURATION_SEC", 4.0))
HOOK_ACCENT_COLOR = os.getenv("HOOK_ACCENT_COLOR", "#FF3B30")  # merah label

# ---- Closing ----
CLOSING_DURATION_SEC = float(os.getenv("CLOSING_DURATION_SEC", 2.5))
CLOSING_CTA_TEXT = os.getenv("CLOSING_CTA_TEXT", "FOLLOW BUAT PART SELANJUTNYA")

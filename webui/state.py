"""Helper untuk inisialisasi & akses st.session_state, dipakai di semua komponen webui."""
import os

import streamlit as st

import config
from src import llm_client
from src.style import StyleOptions

WHISPER_SIZES = ["tiny", "base", "small", "medium", "large-v3"]

# Env var yang menyimpan key tiap provider (cerminan PROVIDER_ENV_KEYS di main.py).
_PROVIDER_ENV_KEYS = {
    "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY", "moonshot": "MOONSHOT_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY", "qwen": "DASHSCOPE_API_KEY",
    "groq": "GROQ_API_KEY", "openrouter": "OPENROUTER_API_KEY",
    "ollama": "", "custom": "LLM_API_KEY",
}


def _detect_provider() -> str:
    """Pilih provider awal: hormati LLM_PROVIDER, kalau tidak ada ambil provider
    pertama yang key-nya sudah terisi di .env. Jatuh ke 'gemini' kalau tak ada."""
    explicit = os.getenv("LLM_PROVIDER", "").strip()
    if explicit:
        return explicit
    for key, env_name in _PROVIDER_ENV_KEYS.items():
        if env_name and os.getenv(env_name, "").strip():
            return key
    return "gemini"


def _kumpulkan_key_env() -> dict:
    """Kumpulkan key tiap provider dari environment, sekali di awal sesi."""
    hasil = {}
    for kunci, env_name in _PROVIDER_ENV_KEYS.items():
        if env_name:
            nilai = os.getenv(env_name, "").strip()
            if nilai:
                hasil[kunci] = nilai
    return hasil


_default_provider = _detect_provider()
_default_api_key = os.getenv(_PROVIDER_ENV_KEYS.get(_default_provider, ""), "") \
    if _PROVIDER_ENV_KEYS.get(_default_provider) else ""


def init_state():
    defaults = {
        # --- provider AI (bebas pilih ala MoneyPrinterTurbo) ---
        # Default diambil dari .env kalau ada, supaya Web UI langsung siap pakai
        # tanpa menempel key ulang di tab Settings.
        "llm_provider": _default_provider,
        "llm_api_key": _default_api_key,
        # Key disimpan PER PROVIDER. Sebelumnya cuma satu variabel bersama,
        # sehingga ganti provider tetap menampilkan key provider sebelumnya -
        # dan key satu vendor bisa terkirim ke endpoint vendor lain.
        "llm_api_keys": _kumpulkan_key_env(),
        "llm_base_url": "",     # override manual, kosong = pakai default preset
        "llm_model": llm_client.get_preset(_default_provider).default_model,

        # --- B-roll opsional ---
        "pexels_api_key": config.PEXELS_API_KEY,
        "elevenlabs_api_key": config.ELEVENLABS_API_KEY,

        # --- cookies yt-dlp (buka akses resolusi penuh, diatur di tab Settings) ---
        "cookiefile": config.YOUTUBE_COOKIEFILE,

        # --- whisper ---
        "whisper_model_size": "medium",
        "whisper_device": "cpu",
        "whisper_language": "id",

        # --- sumber video ---
        "video_source_mode": "upload",  # "upload" | "youtube"
        "youtube_url": "",
        "video_path": None,
        "video_name": None,
        "judul_sumber": "",   # menamai subfolder output

        # --- transcript & highlight ---
        "transcript": None,
        "transcript_cache_path": None,
        "custom_prompt": "",
        "highlights": [],
        "selected": {},

        # --- mode auto ---
        "auto_url": "",
        "auto_running": False,
        "auto_log": [],

        # --- style & hasil ---
        "style": StyleOptions(),
        "style_preset": None,
        "render_results": {},
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ---------------------------------------------------------------------------
# Satu field, dua widget
#
# Beberapa setelan punya widget di DUA tempat: kontrol lengkapnya di tab Style /
# Audio, dan pintasannya di panel "Look & sound check" milik Studio. Streamlit
# mengunci nilai widget ke `key`-nya dan MENGABAIKAN `value=` setelah run pertama,
# jadi dua widget yang menunjuk satu field akan saling menimpa: ubah lewat tab
# Style, lalu widget Studio yang masih menyimpan angka lama mengembalikannya pada
# rerun berikutnya.
#
# bind() menutup celah itu dengan menyimpan "bayangan" nilai terakhir yang
# diketahui. Kalau model berubah dari tempat LAIN (bayangan != nilai sekarang),
# key widget di-seed ulang. Kalau yang berubah widget itu sendiri, bayangannya
# sudah ikut diperbarui lewat commit() sehingga tidak ada seed yang menimpanya.
#
# Catatan urutan: Studio dirender sebelum tab Style dalam satu run, jadi ubahan
# dari tab Style baru tampak di Studio pada rerun berikutnya. Setiap interaksi
# widget memang memicu rerun, jadi tidak ada kondisi yang macet.
# ---------------------------------------------------------------------------

def bind(key: str, current):
    """Seed key widget dari model HANYA kalau model berubah di tempat lain."""
    shadow = f"_shadow_{key}"
    if st.session_state.get(shadow) != current:
        st.session_state[key] = current
        st.session_state[shadow] = current
    return current


def commit(key: str, value):
    """Catat nilai hasil widget sebagai bayangan baru, lalu kembalikan apa adanya."""
    st.session_state[f"_shadow_{key}"] = value
    return value

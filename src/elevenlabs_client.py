"""
Klien ElevenLabs untuk sound effect dan background music.

Dipakai lewat dua jalur:
  1. PUSTAKA  - setup_assets.py --elevenlabs membuat koleksi sekali, lalu dipakai
                ulang selamanya. Ini default, dan yang paling hemat kredit.
  2. PER-KLIP - StyleOptions.audio_source == "elevenlabs_perclip" membuat musik
                khusus tiap klip dari topiknya. Hasilnya di-cache berdasarkan
                hash prompt, jadi render ulang tidak memanggil API lagi.

Setiap generate MENGHABISKAN KREDIT berbayar. Karena itu modul ini:
  - memvalidasi rentang parameter SEBELUM request (request yang pasti ditolak
    tetap membuang waktu dan bisa terhitung percobaan),
  - membatasi ukuran unduhan,
  - membaca body error secukupnya saja,
  - TIDAK pernah retry otomatis - retry membakar kredit tanpa sepengetahuan user.

Endpoint diverifikasi terhadap dokumentasi resmi ElevenLabs, 2026-08-18.
"""
import hashlib
from pathlib import Path

import requests

import config

BASE_URL = "https://api.elevenlabs.io"
SFX_PATH = "/v1/sound-generation"
MUSIC_PATH = "/v1/music"
SUBSCRIPTION_PATH = "/v1/user/subscription"

SFX_MODEL = "eleven_text_to_sound_v2"
MUSIC_MODELS = ("music_v1", "music_v2")
DEFAULT_MUSIC_MODEL = "music_v2"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"

# Batas resmi API. Divalidasi lokal supaya kredit tidak terbuang.
SFX_MIN_SEC, SFX_MAX_SEC = 0.5, 30.0
MUSIC_MIN_MS, MUSIC_MAX_MS = 3000, 600000

MAX_AUDIO_BYTES = 50 * 1024 * 1024
MAX_ERROR_BODY = 500
TIMEOUT = (15, 300)          # (connect, read); generate musik memang lama


class ElevenLabsError(RuntimeError):
    pass


def get_api_key(explicit: str = "") -> str:
    """Urutan: argumen eksplisit -> config (.env)."""
    return (explicit or "").strip() or (config.ELEVENLABS_API_KEY or "").strip()


def is_configured(explicit: str = "") -> bool:
    return bool(get_api_key(explicit))


def _headers(api_key: str) -> dict:
    return {"xi-api-key": api_key}


def _safe_error(resp) -> str:
    """Ambil sedikit body error saja - response error bisa besar atau streaming."""
    try:
        chunk = next(resp.iter_content(chunk_size=MAX_ERROR_BODY), b"") or b""
        text = chunk.decode("utf-8", errors="replace")
    except Exception:                                # noqa: BLE001
        text = ""
    text = " ".join(text.split())[:MAX_ERROR_BODY]
    return f"HTTP {resp.status_code}" + (f" - {text}" if text else "")


def _stream_to_file(resp, out_path) -> int:
    """Tulis response ke file dengan batas ukuran. Return jumlah byte."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    total = 0
    try:
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1 << 16):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_AUDIO_BYTES:
                    raise ElevenLabsError(
                        f"audio melebihi batas {MAX_AUDIO_BYTES // (1024 * 1024)} MB"
                    )
                f.write(chunk)
        tmp.replace(out)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise
    return total


def test_connection(api_key: str = "") -> dict:
    """Cek key dan tampilkan sisa kredit. TIDAK menghabiskan kredit."""
    key = get_api_key(api_key)
    if not key:
        return {"ok": False, "pesan": "API key ElevenLabs belum diisi."}
    try:
        r = requests.get(BASE_URL + SUBSCRIPTION_PATH,
                         headers=_headers(key), timeout=(15, 30))
    except requests.RequestException as exc:
        return {"ok": False, "pesan": f"Gagal terhubung: {type(exc).__name__}"}

    if r.status_code != 200:
        return {"ok": False, "pesan": _safe_error(r)}

    try:
        d = r.json()
    except ValueError:
        return {"ok": False, "pesan": "Balasan bukan JSON yang valid."}

    dipakai = int(d.get("character_count", 0) or 0)
    limit = int(d.get("character_limit", 0) or 0)
    sisa = max(0, limit - dipakai)
    tier = d.get("tier", "?")
    return {
        "ok": True, "tier": tier, "dipakai": dipakai, "limit": limit, "sisa": sisa,
        "pesan": f"tier {tier} - sisa {sisa:,} dari {limit:,} kredit",
    }


def generate_sfx(text: str, out_path: str, duration_seconds: float = None,
                 loop: bool = False, prompt_influence: float = 0.3,
                 api_key: str = "", output_format: str = DEFAULT_OUTPUT_FORMAT) -> str:
    """POST /v1/sound-generation. MENGHABISKAN KREDIT."""
    key = get_api_key(api_key)
    if not key:
        raise ElevenLabsError("API key ElevenLabs belum diisi.")
    if not (text or "").strip():
        raise ElevenLabsError("prompt SFX kosong.")

    payload = {
        "text": text.strip(),
        "model_id": SFX_MODEL,
        "prompt_influence": max(0.0, min(1.0, float(prompt_influence))),
        "loop": bool(loop),
    }
    if duration_seconds is not None:
        d = float(duration_seconds)
        if not (SFX_MIN_SEC <= d <= SFX_MAX_SEC):
            raise ElevenLabsError(
                f"duration_seconds harus {SFX_MIN_SEC}-{SFX_MAX_SEC} detik, dapat {d}"
            )
        payload["duration_seconds"] = d

    try:
        with requests.post(BASE_URL + SFX_PATH, headers=_headers(key), json=payload,
                           params={"output_format": output_format},
                           stream=True, timeout=TIMEOUT) as r:
            if r.status_code != 200:
                raise ElevenLabsError(f"generate SFX gagal: {_safe_error(r)}")
            _stream_to_file(r, out_path)
    except requests.RequestException as exc:
        raise ElevenLabsError(f"generate SFX gagal: {type(exc).__name__}: {exc}") from exc
    return str(out_path)


def generate_music(prompt: str, out_path: str, length_ms: int = 45000,
                   model_id: str = DEFAULT_MUSIC_MODEL, force_instrumental: bool = True,
                   seed: int = None, api_key: str = "",
                   output_format: str = DEFAULT_OUTPUT_FORMAT) -> str:
    """POST /v1/music. MENGHABISKAN KREDIT (lebih mahal daripada SFX)."""
    key = get_api_key(api_key)
    if not key:
        raise ElevenLabsError("API key ElevenLabs belum diisi.")
    if not (prompt or "").strip():
        raise ElevenLabsError("prompt musik kosong.")

    ms = int(length_ms)
    if not (MUSIC_MIN_MS <= ms <= MUSIC_MAX_MS):
        raise ElevenLabsError(
            f"music_length_ms harus {MUSIC_MIN_MS}-{MUSIC_MAX_MS}, dapat {ms}"
        )
    model = model_id if model_id in MUSIC_MODELS else DEFAULT_MUSIC_MODEL

    payload = {
        "prompt": prompt.strip(),
        "music_length_ms": ms,
        "model_id": model,
        "force_instrumental": bool(force_instrumental),
    }
    if seed is not None:
        payload["seed"] = int(seed)

    try:
        with requests.post(BASE_URL + MUSIC_PATH, headers=_headers(key), json=payload,
                           params={"output_format": output_format},
                           stream=True, timeout=TIMEOUT) as r:
            if r.status_code != 200:
                raise ElevenLabsError(f"generate musik gagal: {_safe_error(r)}")
            _stream_to_file(r, out_path)
    except requests.RequestException as exc:
        raise ElevenLabsError(f"generate musik gagal: {type(exc).__name__}: {exc}") from exc
    return str(out_path)


def cache_key(kind: str, prompt: str, **params) -> str:
    """Hash stabil dari prompt + parameter, dipakai sebagai nama file cache."""
    bagian = [kind, (prompt or "").strip()]
    bagian += [f"{k}={params[k]}" for k in sorted(params)]
    return hashlib.sha1("|".join(bagian).encode("utf-8")).hexdigest()[:16]


def cache_path(kind: str, prompt: str, ext: str = ".mp3", **params) -> Path:
    """Lokasi cache hasil generate. Render ulang dengan prompt sama = nol API call."""
    d = Path(config.TEMP_DIR) / "el_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / (cache_key(kind, prompt, **params) + ext)

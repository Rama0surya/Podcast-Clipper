"""
Siapkan aset yang dibutuhkan render: font, SFX, dan struktur folder.

Prinsip desain:

1. OFFLINE-FIRST. Kegagalan jaringan TIDAK PERNAH menggagalkan apa pun.
   main() selalu return 0. Kalau font gagal diunduh, pipeline tetap jalan
   memakai font sistem (lihat config.FONT_FALLBACK_*).

2. SFX DISINTESIS LOKAL dengan ffmpeg, bukan diunduh. Alasannya: link pack
   pihak ketiga gampang mati, sebagian butuh login, dan tiap file menambah
   beban audit lisensi. Sintesis lewat lavfi itu deterministik, nol jaringan,
   nol risiko lisensi. Kalau kamu punya pack sendiri, tinggal timpa filenya
   di assets/sfx/ - program cuma membaca isi folder.

3. BGM sengaja TIDAK diunduh otomatis. Musik berlisensi bebas tetap punya
   syarat atribusi yang berbeda-beda, jadi lebih jujur kalau kamu yang pilih
   dan taruh sendiri di assets/music/.

4. IDEMPOTEN. File yang sudah ada dan sha256-nya cocok dengan manifest akan
   dilewati. Pakai --force untuk mengunduh/membuat ulang.

Modul di src/ TIDAK BOLEH meng-import file ini. Pipeline hanya bertanya ke
config.FONTS_DIR / config.SFX_DIR apa yang tersedia.

Pemakaian:
    python setup_assets.py                 # font + sfx
    python setup_assets.py --offline       # sfx saja, tanpa jaringan
    python setup_assets.py --force         # buat ulang semua
    python setup_assets.py --fonts-only
    python setup_assets.py --sfx-only
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import config
from src import utils

# Google Fonts, lisensi SIL Open Font License 1.1 (boleh dipakai komersial).
# Catatan jujur: URL memakai branch `main`, bukan commit SHA. Pinning ke SHA
# lebih reproducible tapi cepat basi kalau file dipindah upstream. Sebagai
# gantinya sha256 hasil unduhan dicatat di manifest.json, jadi perubahan isi
# file tetap terdeteksi.
FONT_SOURCES = [
    ("Poppins-ExtraBold.ttf",
     "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-ExtraBold.ttf",
     "OFL-1.1"),
    ("Poppins-Bold.ttf",
     "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-Bold.ttf",
     "OFL-1.1"),
    # Font emoji BERWARNA untuk overlay emoji (src/emoji_overlay.py).
    #
    # Sengaja build CBDT dari repo noto-emoji, bukan versi COLRv1 di repo
    # google/fonts: Pillow merender CBDT dengan andal lewat embedded_color=True.
    # Konsekuensinya font ini cuma punya SATU strike bitmap (109 px), jadi
    # emoji_overlay memuatnya di 109 lalu me-resize hasilnya - lihat catatan
    # di modul itu.
    #
    # Ukurannya ~10 MB, jauh lebih besar dari font lain di sini. Kalau kamu
    # render di Windows, Segoe UI Emoji bawaan sistem sudah cukup dan file ini
    # tidak wajib diunduh.
    ("NotoColorEmoji.ttf",
     "https://raw.githubusercontent.com/googlefonts/noto-emoji/main/fonts/NotoColorEmoji.ttf",
     "OFL-1.1"),
]

# Tiap entry: (nama file, daftar argumen -f lavfi input, filter, catatan)
SFX_RECIPES = [
    (
        "whoosh_01.wav",
        ["-f", "lavfi", "-i", "anoisesrc=d=0.7:c=pink:a=0.6"],
        "highpass=f=250,lowpass=f=7000,"
        "afade=t=in:d=0.35:curve=exp,afade=t=out:st=0.35:d=0.35",
        "transisi / pergantian scene",
    ),
    (
        "ding_01.wav",
        ["-f", "lavfi", "-i", "sine=frequency=1400:duration=0.45"],
        "afade=t=out:d=0.45:curve=exp,volume=0.7",
        "penekanan kata penting",
    ),
    (
        "click_01.wav",
        ["-f", "lavfi", "-i", "anoisesrc=d=0.09:c=white:a=0.9"],
        "highpass=f=1500,afade=t=out:d=0.09:curve=exp,alimiter=limit=0.95",
        "klik tepat di titik potong opening",
    ),
    (
        "riser_01.wav",
        ["-f", "lavfi", "-i", "anoisesrc=d=1.5:c=white:a=0.4"],
        "highpass=f=300,afade=t=in:d=1.4,volume=0.8",
        "build-up sebelum punchline",
    ),
]

# Semua SFX diratakan ke level yang sama supaya sfx_gain_db bisa diprediksi.
SFX_NORMALIZE = "loudnorm=I=-16:TP=-1.5:LRA=7"

# Ambang "senyap". File di bawah ini tidak akan terdengar sama sekali di dalam mix
# dan harus ditolak - pustaka ElevenLabs sempat menghasilkan pop.mp3 dengan max
# -68,7 dB, dan klik transisi jadi tidak pernah berbunyi tanpa ada yang sadar.
SFX_MIN_PEAK_DB = -40.0

# impact butuh dua input yang dicampur, jadi ditangani terpisah dari SFX_RECIPES
IMPACT_NAME = "impact_01.wav"

# Model deteksi wajah untuk mode reframe "crop" (OpenCV 5 tidak memaketkannya).
#
# PENTING: HARUS memakai host `media.githubusercontent.com`. File ini disimpan di
# Git LFS, sehingga `raw.githubusercontent.com` hanya mengembalikan POINTER teks
# ~131 byte, bukan modelnya. Karena itu ukuran hasil unduhan diverifikasi.
MODEL_SOURCES = [
    ("face_detection_yunet_2023mar.onnx",
     "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
     "models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
     "Apache-2.0", 100_000),   # ukuran minimum yang masuk akal (asli ~232 KB)
]

# ---- Pustaka ElevenLabs (opsional, BERBAYAR) --------------------------------
# Dibuat sekali lewat `python setup_assets.py --elevenlabs`, lalu dipakai ulang
# selamanya. Prompt ditulis literal di sini supaya hasilnya bisa kamu ubah dan
# regenerasi terkontrol - bukan tersembunyi di dalam kode.

EL_MUSIC_LIBRARY = [
    ("tegang",      "tense cinematic underscore, low pulsing strings, subtle heartbeat "
                    "percussion, building suspense, no melody, loopable", 45000),
    ("inspiratif",  "uplifting inspirational underscore, warm piano and soft strings, "
                    "hopeful, gentle build, no vocals", 45000),
    ("santai",      "relaxed lofi hip hop instrumental, soft rhodes, brushed drums, "
                    "warm vinyl texture, calm and steady", 45000),
    ("gelap",       "dark brooding cinematic bed, deep sub bass drone, sparse metallic "
                    "hits, ominous and serious", 45000),
    ("energik",     "energetic modern trap instrumental, punchy 808, crisp hi-hats, "
                    "confident and driving, no vocals", 45000),
    ("emosional",   "emotional reflective piano underscore, sparse notes, soft ambient "
                    "pad, intimate and sincere", 45000),
]

EL_SFX_LIBRARY = [
    ("impact",         "deep cinematic impact hit, short punchy boom with tight tail", 2.0),
    ("whoosh",         "fast clean whoosh transition, air movement, short", 1.0),
    ("ding",           "bright short notification ding, clean bell, quick decay", 1.0),
    ("riser",          "rising tension riser building to a peak, white noise sweep", 3.0),
    ("boom",           "heavy low boom, sub bass drop, cinematic trailer hit", 2.5),
    ("pop",            "short crisp ui pop, plastic click, very brief", 0.5),
    ("swoosh_reverse", "reverse swoosh sucking inward before a cut", 1.5),
    ("tension_hit",    "sharp dissonant string stab, sudden tension accent", 1.5),
]

MANIFEST_PATH = config.ASSETS_DIR / "manifest.json"
ASSET_DIRS = [config.FONTS_DIR, config.MUSIC_DIR, config.SFX_DIR,
              config.LUTS_DIR, config.MODELS_DIR]


# --------------------------------------------------------------------------- #
# helper
# --------------------------------------------------------------------------- #
def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        try:
            data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            return {e["name"]: e for e in data.get("entries", [])}
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    return {}


def write_manifest(entries: list) -> Path:
    config.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "note": "Dibuat otomatis oleh setup_assets.py. Aman dihapus - jalankan ulang untuk regenerasi.",
        "entries": sorted(entries, key=lambda e: (e["kind"], e["name"])),
    }
    MANIFEST_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return MANIFEST_PATH


def download_file(url: str, dest: Path, timeout: int = 30) -> bool:
    """Unduh ke dest. Return False pada kegagalan apa pun - TIDAK PERNAH raise."""
    try:
        import requests
    except ImportError:
        print("  ! modul 'requests' tidak ada, lewati unduhan")
        return False

    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with requests.get(url, stream=True, timeout=timeout) as r:
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
        tmp.replace(dest)
        return True
    except Exception as exc:                      # noqa: BLE001 - sengaja selebar mungkin
        print(f"  ! gagal unduh ({type(exc).__name__}: {exc})")
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        return False


def ensure_dirs():
    for d in ASSET_DIRS:
        d.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# font
# --------------------------------------------------------------------------- #
def ensure_fonts(force: bool = False, offline: bool = False) -> list:
    entries, prev = [], load_manifest()
    print("\n[font] assets/fonts/")

    if offline:
        print("  mode offline - lewati unduhan font")

    for name, url, license_id in FONT_SOURCES:
        dest = config.FONTS_DIR / name
        old = prev.get(name)

        if dest.exists() and not force:
            digest = sha256_file(dest)
            if old and old.get("sha256") == digest:
                print(f"  skip (sha256 cocok)  {name}")
            else:
                print(f"  sudah ada            {name}")
            entries.append(_font_entry(name, dest, url, license_id, digest))
            continue

        if offline:
            print(f"  lewati (offline)     {name}")
            continue

        print(f"  unduh                {name} ...")
        if download_file(url, dest):
            entries.append(_font_entry(name, dest, url, license_id, sha256_file(dest)))
            print(f"    -> OK ({dest.stat().st_size:,} bytes)")
        else:
            print(f"    -> GAGAL. Pipeline tetap jalan pakai font sistem "
                  f"({config.FONT_FALLBACK_FAMILIES[2]}).")

    return entries


def _font_entry(name, dest, url, license_id, digest) -> dict:
    return {
        "name": name, "kind": "font", "path": str(dest.relative_to(config.ROOT_DIR)),
        "source": "google-fonts", "url": url, "sha256": digest,
        "bytes": dest.stat().st_size, "license": license_id, "generated": False,
    }


# --------------------------------------------------------------------------- #
# model (deteksi wajah)
# --------------------------------------------------------------------------- #
def ensure_models(force: bool = False, offline: bool = False) -> list:
    entries, prev = [], load_manifest()
    print("\n[model] assets/models/  (deteksi wajah untuk reframe mode 'crop')")

    if offline:
        print("  mode offline - lewati unduhan model")

    for name, url, license_id, min_bytes in MODEL_SOURCES:
        dest = config.MODELS_DIR / name
        old_entry = prev.get(name)

        if dest.exists() and not force:
            digest = sha256_file(dest)
            tag = "skip (sha256 cocok)" if (old_entry and old_entry.get("sha256") == digest) else "sudah ada"
            print(f"  {tag:<20} {name}")
            entries.append(_model_entry(name, dest, url, license_id, digest))
            continue

        if offline:
            print(f"  lewati (offline)     {name}")
            continue

        print(f"  unduh                {name} ...")
        if not download_file(url, dest):
            print("    -> GAGAL. Mode crop akan memakai center statis.")
            continue

        size = dest.stat().st_size
        if size < min_bytes:
            # Ini yang terjadi kalau URL-nya salah host: yang terunduh cuma
            # pointer Git LFS, bukan model. Dibuang supaya tidak dikira valid.
            print(f"    -> DITOLAK: cuma {size:,} byte (kemungkinan pointer Git LFS, "
                  f"bukan model). File dihapus.")
            try:
                dest.unlink()
            except OSError:
                pass
            continue

        entries.append(_model_entry(name, dest, url, license_id, sha256_file(dest)))
        print(f"    -> OK ({size:,} bytes)")

    return entries


def _model_entry(name, dest, url, license_id, digest) -> dict:
    return {
        "name": name, "kind": "model", "path": str(dest.relative_to(config.ROOT_DIR)),
        "source": "opencv_zoo", "url": url, "sha256": digest,
        "bytes": dest.stat().st_size, "license": license_id, "generated": False,
    }


# --------------------------------------------------------------------------- #
# sfx
# --------------------------------------------------------------------------- #
def ukur_level_audio(path):
    """(mean_db, max_db) sebuah file audio lewat filter volumedetect ffmpeg.

    Return (None, None) kalau tidak terbaca - pemanggil harus menanganinya, jangan
    menganggap file itu senyap hanya karena pengukurannya gagal.
    """
    import re
    import subprocess
    try:
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect",
             "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None

    mean = re.search(r"mean_volume:\s*(-?[\d.]+)", r.stderr or "")
    puncak = re.search(r"max_volume:\s*(-?[\d.]+)", r.stderr or "")
    return (float(mean.group(1)) if mean else None,
            float(puncak.group(1)) if puncak else None)


def audio_terdengar(path, ambang_db: float = SFX_MIN_PEAK_DB) -> bool:
    """Apakah file ini benar-benar berbunyi. Gagal ukur dianggap LOLOS supaya
    file yang sebenarnya baik tidak ikut terbuang."""
    _, puncak = ukur_level_audio(path)
    if puncak is None:
        return True
    return puncak > ambang_db


def _synth(name: str, inputs: list, afilter: str) -> Path:
    """Render satu SFX lewat ffmpeg lavfi. Semua output stereo 48kHz agar
    langsung cocok dengan graph audio di src/audio_design.py."""
    dest = config.SFX_DIR / name
    # loudnorm di ujung rantai: tanpa ini level antar-SFX bisa berselisih puluhan
    # dB (terukur: -4 dB sampai -85 dB pada pustaka lama), sehingga satu nilai
    # sfx_gain_db mustahil benar untuk semuanya - sebagian menghentak, sebagian
    # hilang sama sekali.
    utils.run(["ffmpeg", "-y", *inputs,
               "-af", afilter + "," + SFX_NORMALIZE,
               "-ac", "2", "-ar", "48000", str(dest)])
    return dest


def _synth_impact() -> Path:
    """Impact = sine bass 55Hz + tick noise ter-highpass, dicampur.
    normalize=0 wajib supaya amix tidak membagi level dengan jumlah input."""
    dest = config.SFX_DIR / IMPACT_NAME
    utils.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "sine=frequency=55:duration=0.6",
        "-f", "lavfi", "-i", "anoisesrc=d=0.12:c=white:a=0.5",
        "-filter_complex",
        "[0:a]afade=t=out:d=0.6:curve=exp[low];"
        "[1:a]highpass=f=1200,afade=t=out:d=0.12[tick];"
        "[low][tick]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.9,"
        + SFX_NORMALIZE + "[out]",
        "-map", "[out]", "-ac", "2", "-ar", "48000", str(dest),
    ])
    return dest


def synth_sfx(force: bool = False) -> list:
    entries, prev = [], load_manifest()
    print("\n[sfx] assets/sfx/  (disintesis ffmpeg, tanpa jaringan)")

    jobs = [(n, i, f, note) for n, i, f, note in SFX_RECIPES]
    jobs.append((IMPACT_NAME, None, None, "hentakan di awal hook"))

    for name, inputs, afilter, note in jobs:
        dest = config.SFX_DIR / name
        old = prev.get(name)

        if dest.exists() and not force:
            digest = sha256_file(dest)
            if old and old.get("sha256") == digest:
                print(f"  skip (sha256 cocok)  {name}")
                entries.append(_sfx_entry(name, dest, note, digest))
                continue
            print(f"  sudah ada            {name}")
            entries.append(_sfx_entry(name, dest, note, digest))
            continue

        try:
            dest = _synth_impact() if inputs is None else _synth(name, inputs, afilter)
            mean_db, puncak_db = ukur_level_audio(dest)
            if puncak_db is not None and puncak_db <= SFX_MIN_PEAK_DB:
                print(f"  ! DITOLAK {name}: praktis senyap "
                      f"(puncak {puncak_db:.1f} dB). File dihapus.")
                try:
                    dest.unlink()
                except OSError:
                    pass
                continue
            level = f"puncak {puncak_db:.1f} dB" if puncak_db is not None else "level ?"
            print(f"  buat                 {name}  ({note}) [{level}]")
            entries.append(_sfx_entry(name, dest, note, sha256_file(dest)))
        except Exception as exc:                  # noqa: BLE001
            print(f"  ! gagal buat {name}: {type(exc).__name__}: {exc}")

    return entries


def _sfx_entry(name, dest, note, digest) -> dict:
    return {
        "name": name, "kind": "sfx", "path": str(dest.relative_to(config.ROOT_DIR)),
        "source": "ffmpeg-lavfi", "url": "", "sha256": digest,
        "bytes": dest.stat().st_size, "license": "generated-public-domain",
        "generated": True, "note": note,
    }


# --------------------------------------------------------------------------- #
# pustaka ElevenLabs (opsional, BERBAYAR)
# --------------------------------------------------------------------------- #
def _minta_konfirmasi(jumlah_musik: int, jumlah_sfx: int) -> bool:
    """Pagar biaya. Generate ElevenLabs memakai kredit berbayar, jadi tidak boleh
    pernah jalan tanpa persetujuan eksplisit."""
    total = jumlah_musik + jumlah_sfx
    print()
    print("  PERHATIAN: ini memanggil API ElevenLabs yang BERBAYAR.")
    print(f"  Akan dibuat {jumlah_musik} musik + {jumlah_sfx} sound effect = {total} panggilan API.")
    print("  Musik jauh lebih mahal daripada sound effect.")
    print("  File yang sudah ada akan dilewati (pakai --force untuk membuat ulang).")
    print()
    try:
        jawab = input("  Ketik 'ya' untuk lanjut, apa pun yang lain untuk batal: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return jawab == "ya"


def generate_elevenlabs_library(force: bool = False, yes: bool = False,
                                music_only: bool = False, sfx_only: bool = False) -> list:
    """Isi assets/music dan assets/sfx dengan hasil generate ElevenLabs."""
    try:
        from src import elevenlabs_client as el
    except ImportError as exc:
        print("")
        print(f"[elevenlabs] modul tidak bisa dimuat: {exc}")
        return []

    print()
    print("[elevenlabs] pustaka musik & sound effect")

    if not el.is_configured():
        print("  API key belum diisi (ELEVENLABS_API_KEY di .env). Dilewati.")
        return []

    cek = el.test_connection()
    if not cek.get("ok"):
        print(f"  koneksi gagal: {cek.get('pesan')}")
        print("  Dilewati - tidak ada kredit yang terpakai.")
        return []
    print(f"  koneksi OK: {cek.get('pesan')}")

    musik = [] if sfx_only else EL_MUSIC_LIBRARY
    sfx = [] if music_only else EL_SFX_LIBRARY

    # hitung yang benar-benar perlu dibuat
    perlu_musik = [m for m in musik if force or not (config.MUSIC_DIR / (m[0] + ".mp3")).exists()]
    perlu_sfx = [x for x in sfx if force or not (config.SFX_DIR / (x[0] + ".mp3")).exists()]

    if not perlu_musik and not perlu_sfx:
        print("  semua sudah ada - tidak ada yang perlu dibuat (pakai --force untuk ulang)")
        return []

    if not yes and not _minta_konfirmasi(len(perlu_musik), len(perlu_sfx)):
        print("  dibatalkan - tidak ada kredit yang terpakai.")
        return []

    entries = []

    for nama, prompt, ms in perlu_musik:
        dest = config.MUSIC_DIR / (nama + ".mp3")
        print(f"  musik  {nama:<12} ({ms // 1000}s) ...")
        try:
            el.generate_music(prompt, str(dest), length_ms=ms, force_instrumental=True)
            entries.append(_el_entry(nama + ".mp3", dest, "music", prompt))
            print(f"    -> OK ({dest.stat().st_size:,} bytes)")
        except Exception as exc:                     # noqa: BLE001
            pesan = str(exc)
            print(f"    -> GAGAL: {pesan[:200]}")
            # Music API butuh plan berbayar. Kalau ditolak karena itu, sisa
            # antrian pasti ditolak juga - berhenti daripada membuang waktu
            # (dan berpotensi kredit) untuk 5 penolakan berikutnya.
            if "paid_plan_required" in pesan or "payment_required" in pesan:
                print()
                print("    Music API ElevenLabs hanya untuk akun berbayar.")
                print("    Sisa musik dilewati. Sound effect tetap dilanjutkan.")
                print("    Alternatif gratis: taruh file musikmu sendiri di assets/music/")
                break

    for nama, prompt, dur in perlu_sfx:
        dest = config.SFX_DIR / (nama + ".mp3")
        print(f"  sfx    {nama:<12} ({dur}s) ...")
        try:
            el.generate_sfx(prompt, str(dest), duration_seconds=dur)
            _, puncak_db = ukur_level_audio(dest)
            if puncak_db is not None and puncak_db <= SFX_MIN_PEAK_DB:
                # Terjadi sungguhan: pop.mp3 hasil ElevenLabs keluar dengan puncak
                # -68,7 dB alias tidak berbunyi, dan klik transisi diam-diam hilang.
                print(f"    -> DITOLAK: praktis senyap (puncak {puncak_db:.1f} dB). "
                      f"Dihapus - versi sintetis ffmpeg akan dipakai.")
                try:
                    dest.unlink()
                except OSError:
                    pass
                continue
            entries.append(_el_entry(nama + ".mp3", dest, "sfx", prompt))
            level = f", puncak {puncak_db:.1f} dB" if puncak_db is not None else ""
            print(f"    -> OK ({dest.stat().st_size:,} bytes{level})")
        except Exception as exc:                     # noqa: BLE001
            print(f"    -> GAGAL: {exc}")

    return entries


def _el_entry(name, dest, kind, prompt) -> dict:
    return {
        "name": name, "kind": kind, "path": str(dest.relative_to(config.ROOT_DIR)),
        "source": "elevenlabs", "url": "", "sha256": sha256_file(dest),
        "bytes": dest.stat().st_size, "license": "elevenlabs-generated",
        "generated": True, "prompt": prompt,
    }


# --------------------------------------------------------------------------- #
# perbaikan SFX bermasalah
# --------------------------------------------------------------------------- #
def periksa_sfx() -> list:
    """Laporan level semua SFX. [(nama, mean_db, puncak_db, status)]"""
    hasil = []
    d = config.SFX_DIR
    if not d.is_dir():
        return hasil
    for f in sorted(d.iterdir()):
        if f.suffix.lower() not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
            continue
        mean_db, puncak_db = ukur_level_audio(f)
        if puncak_db is None:
            status = "tidak terbaca"
        elif puncak_db <= SFX_MIN_PEAK_DB:
            status = "SENYAP"
        elif mean_db is not None and mean_db < -30:
            status = "lirih"
        else:
            status = "ok"
        hasil.append((f.name, mean_db, puncak_db, status))
    return hasil


def fix_sfx() -> list:
    """Buang SFX yang senyap, lalu buat ulang versi sintetisnya.

    File yang levelnya sudah baik TIDAK disentuh - normalisasi ulang hanya akan
    mengubah karakternya tanpa manfaat.
    """
    print("")
    print("[fix-sfx] memeriksa level semua sound effect")

    laporan = periksa_sfx()
    if not laporan:
        print("  assets/sfx/ kosong - jalankan `python setup_assets.py` dulu")
        return []

    bermasalah = []
    for nama, mean_db, puncak_db, status in laporan:
        m = f"{mean_db:6.1f}" if mean_db is not None else "     ?"
        pk = f"{puncak_db:6.1f}" if puncak_db is not None else "     ?"
        tanda = "  <-- diperbaiki" if status == "SENYAP" else ""
        print(f"  {nama:<22} mean {m} dB  puncak {pk} dB  {status}{tanda}")
        if status == "SENYAP":
            bermasalah.append(nama)

    if not bermasalah:
        print("  semua sound effect terdengar - tidak ada yang perlu diperbaiki")
        return []

    for nama in bermasalah:
        try:
            (config.SFX_DIR / nama).unlink()
        except OSError as exc:
            print(f"  ! gagal hapus {nama}: {exc}")

    print("")
    print(f"  {len(bermasalah)} file senyap dihapus, membuat ulang versi sintetis ...")
    return synth_sfx(force=True)


# --------------------------------------------------------------------------- #
# status (dipakai Web UI)
# --------------------------------------------------------------------------- #
def verify_assets() -> dict:
    """Laporan status aset. Aman di-import dari Web UI - tidak menyentuh jaringan."""
    font_exts = (".ttf", ".otf", ".ttc")
    fonts = [f.name for f in config.FONTS_DIR.glob("*") if f.suffix.lower() in font_exts] \
        if config.FONTS_DIR.is_dir() else []
    audio_exts = (".mp3", ".wav", ".m4a", ".ogg", ".flac")
    sfx = ([f.name for f in config.SFX_DIR.iterdir()
            if f.suffix.lower() in audio_exts] if config.SFX_DIR.is_dir() else [])
    music = [f.name for f in config.MUSIC_DIR.glob("*")
             if f.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac")] \
        if config.MUSIC_DIR.is_dir() else []
    luts = [f.name for f in config.LUTS_DIR.glob("*.cube")] if config.LUTS_DIR.is_dir() else []
    models = ([f.name for f in config.MODELS_DIR.glob("*.onnx")]
              if config.MODELS_DIR.is_dir() else [])

    # Font emoji BERWARNA: tanpa ini overlay emoji dilewati diam-diam, dan
    # itu persis gejala yang bikin "emote tidak berasa" susah dilacak.
    try:
        from src import emoji_overlay
        emoji_font, _ = emoji_overlay.cari_font(96)
        emoji_ok = emoji_font is not None
    except Exception:                                # noqa: BLE001
        emoji_ok = False

    # Musik per-mood (assets/music/<mood>/). Tanpa ini semua klip memakai satu
    # track yang sama - lihat audio_design.pick_bgm.
    mood_dirs = []
    if config.MUSIC_DIR.is_dir():
        try:
            from src.music_gen import MOOD_PRESETS
            mood_dirs = [d.name for d in config.MUSIC_DIR.iterdir()
                         if d.is_dir() and d.name.lower() in MOOD_PRESETS
                         and any(f.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac")
                                 for f in d.iterdir() if f.is_file())]
        except Exception:                            # noqa: BLE001
            mood_dirs = []

    return {
        "fonts": fonts, "sfx": sfx, "music": music, "luts": luts, "models": models,
        "fonts_ok": bool(fonts),
        "sfx_ok": bool(sfx),
        "music_ok": bool(music),
        "models_ok": bool(models),
        "emoji_font_ok": emoji_ok,
        "music_moods": sorted(mood_dirs),
        "manifest": str(MANIFEST_PATH) if MANIFEST_PATH.exists() else None,
        "hint": "" if fonts else "Jalankan `python setup_assets.py` untuk mengunduh font.",
    }


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="Siapkan aset render (font, SFX, folder).")
    ap.add_argument("--force", action="store_true", help="buat/unduh ulang walau sudah ada")
    ap.add_argument("--offline", action="store_true", help="jangan sentuh jaringan sama sekali")
    ap.add_argument("--fonts-only", action="store_true")
    ap.add_argument("--sfx-only", action="store_true")
    ap.add_argument("--models-only", action="store_true",
                    help="hanya unduh model deteksi wajah (mode reframe crop)")
    ap.add_argument("--fix-sfx", action="store_true",
                    help="periksa level semua SFX, buang yang senyap, buat ulang")
    ap.add_argument("--elevenlabs", action="store_true",
                    help="BERBAYAR: generate pustaka musik & SFX lewat ElevenLabs")
    ap.add_argument("--el-music-only", action="store_true", help="hanya musik ElevenLabs")
    ap.add_argument("--el-sfx-only", action="store_true", help="hanya SFX ElevenLabs")
    ap.add_argument("--yes", action="store_true",
                    help="lewati konfirmasi biaya (untuk pemakaian non-interaktif)")
    args = ap.parse_args()

    print("=" * 62)
    print("SETUP ASET - podcast-clipper")
    print("=" * 62)

    ensure_dirs()

    try:
        utils.check_binaries()
    except EnvironmentError as exc:
        print(f"\n! ffmpeg tidak ditemukan: {exc}")
        print("  SFX tidak bisa dibuat. Font tetap dicoba.")

    entries = []
    only_flags = (args.fonts_only or args.sfx_only or args.models_only or args.fix_sfx
                  or args.elevenlabs or args.el_music_only or args.el_sfx_only)
    do_fonts = args.fonts_only or not only_flags
    do_sfx = args.sfx_only or not only_flags
    do_models = args.models_only or not only_flags

    if do_fonts:
        entries += ensure_fonts(force=args.force, offline=args.offline)
    if do_models:
        entries += ensure_models(force=args.force, offline=args.offline)
    if args.fix_sfx:
        entries += fix_sfx()
    elif do_sfx:
        entries += synth_sfx(force=args.force)

    # ElevenLabs TIDAK PERNAH jalan tanpa flag eksplisit - ini yang berbayar.
    if args.elevenlabs or args.el_music_only or args.el_sfx_only:
        entries += generate_elevenlabs_library(
            force=args.force, yes=args.yes,
            music_only=args.el_music_only, sfx_only=args.el_sfx_only,
        )

    if entries:
        write_manifest(entries)
        print(f"\nmanifest -> {MANIFEST_PATH.relative_to(config.ROOT_DIR)}")

    st = verify_assets()
    print("\n" + "-" * 62)
    print(f"font  : {len(st['fonts'])} file  {'OK' if st['fonts_ok'] else '(pakai font sistem)'}")
    print(f"sfx   : {len(st['sfx'])} file  {'OK' if st['sfx_ok'] else '(SFX nonaktif)'}")
    print(f"musik : {len(st['music'])} file  "
          f"{'OK' if st['music_ok'] else '(kosong - taruh .mp3/.wav di assets/music/ untuk BGM)'}")
    print(f"LUT   : {len(st['luts'])} file  (opsional, .cube di assets/luts/)")
    print(f"model : {len(st['models'])} file  "
          f"{'OK' if st['models_ok'] else '(mode crop pakai center statis)'}")
    print("-" * 62)
    print("Selesai. Aset yang gagal tidak menghalangi render - ada fallback.")

    # SELALU 0: setup yang gagal sebagian tidak boleh menghentikan alur kerja
    # apa pun (mis. dipanggil dari installer atau CI).
    return 0


if __name__ == "__main__":
    sys.exit(main())

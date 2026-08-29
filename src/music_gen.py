"""
Generator background music prosedural memakai ffmpeg - tanpa model AI, tanpa
jaringan, tanpa risiko lisensi sama sekali.

KENAPA INI ADA (hasil investigasi 2026-08-18, bukan asumsi):

Untuk konten yang DIMONETISASI, tidak ada generator musik gratis yang benar-benar
layak dipakai:

  * MusicGen (Meta)        - kualitas bagus, jalan lokal, TAPI lisensinya CC-BY-NC.
                             Tidak boleh untuk konten komersial.
  * Stable Audio Open      - maksimal 11 detik, lisensinya perlu evaluasi terpisah.
  * Pixabay API musik      - tidak ada endpoint musik (404).
  * Free Music Archive API - sudah mati (404).
  * Jamendo API            - hidup, tapi tier gratisnya non-komersial.

Jadi yang tersisa adalah menyintesis sendiri. Hasilnya JUJUR SAJA: ini ambient pad
sederhana, bukan lagu. Tapi untuk BGM podcast yang toh diletakkan di -22 dB dan
di-duck di bawah suara bicara, pad seperti ini justru sering lebih cocok daripada
lagu penuh yang menarik perhatian.

Musik pilihanmu sendiri di assets/music/ SELALU menang - modul ini cuma jaring
pengaman supaya BGM tidak pernah "nonaktif" begitu saja.

Catatan teknis: filter `tremolo` ffmpeg menolak frekuensi di bawah 0,1 Hz
(diverifikasi: "Value 0.090000 for parameter 'f' out of range").
"""
import hashlib
from pathlib import Path

import config
from . import utils

# Tiap mood: (akor dalam Hz, warna lowpass, kecepatan tremolo, kedalaman echo)
#
# Akor dipilih dari nada rendah supaya tidak bertabrakan dengan pita suara manusia
# (sekitar 300-3400 Hz) - itu yang membuat pad tetap terdengar "di belakang".
MOOD_PRESETS = {
    "tenang":    ((110.00, 164.81, 220.00), 1800, (0.13, 0.11, 0.17), 0.28),   # A minor-ish
    "hangat":    ((130.81, 196.00, 261.63), 2000, (0.11, 0.15, 0.12), 0.32),   # C major
    "tegang":    ((98.00, 138.59, 196.00), 1400, (0.19, 0.23, 0.17), 0.22),    # tritonus samar
    "gelap":     ((87.31, 130.81, 174.61), 1100, (0.10, 0.13, 0.11), 0.35),    # F rendah
    "netral":    ((110.00, 146.83, 220.00), 1700, (0.12, 0.14, 0.16), 0.26),
}

DEFAULT_MOOD = "netral"
TARGET_LUFS = -20.0        # sengaja lebih pelan dari suara; masih di-duck lagi nanti


def daftar_mood() -> list:
    return list(MOOD_PRESETS.keys())


def _cache_path(mood: str, durasi: float) -> Path:
    d = Path(config.TEMP_DIR) / "pad_cache"
    d.mkdir(parents=True, exist_ok=True)
    kunci = hashlib.sha1(f"{mood}|{durasi:.1f}".encode("utf-8")).hexdigest()[:12]
    return d / f"pad_{mood}_{kunci}.wav"


def generate_pad(mood: str = DEFAULT_MOOD, out_path=None,
                 duration_sec: float = 45.0) -> str:
    """Bikin satu ambient pad. Return path filenya.

    Susunannya: tiga sine harmonis + pink noise lirih -> tremolo pelan (memberi
    gerak) -> lowpass (menghangatkan) -> aecho (kesan ruang) -> fade -> loudnorm.
    """
    mood = mood if mood in MOOD_PRESETS else DEFAULT_MOOD
    nada, lowpass_hz, trem, echo = MOOD_PRESETS[mood]
    dur = max(3.0, float(duration_sec))
    out = Path(out_path) if out_path else _cache_path(mood, dur)

    inputs = []
    for f in nada:
        inputs += ["-f", "lavfi", "-i", f"sine=frequency={f:.2f}:duration={dur:.2f}"]
    inputs += ["-f", "lavfi", "-i", f"anoisesrc=d={dur:.2f}:c=pink:a=0.05"]

    volume = (0.30, 0.20, 0.14)
    tahap = []
    for i, (v, tf) in enumerate(zip(volume, trem)):
        # tremolo menolak f < 0.1 - dijaga di sini, bukan diserahkan ke ffmpeg
        tf = max(0.1, float(tf))
        tahap.append(f"[{i}:a]volume={v},tremolo=f={tf}:d=0.35[a{i}]")
    tahap.append(f"[{len(nada)}:a]lowpass=f=900,volume=0.5[an]")

    campur = "".join(f"[a{i}]" for i in range(len(nada))) + "[an]"
    fade_out = max(0.0, dur - 2.0)
    tahap.append(
        f"{campur}amix=inputs={len(nada) + 1}:normalize=0,"
        f"lowpass=f={lowpass_hz},"
        f"aecho=0.8:0.85:420|780:{echo}|{echo * 0.65:.2f},"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
        f"afade=t=in:d=2,afade=t=out:st={fade_out:.2f}:d=2,"
        f"loudnorm=I={TARGET_LUFS}:TP=-3:LRA=7[out]"
    )

    utils.run(["ffmpeg", "-y", *inputs,
               "-filter_complex", ";".join(tahap),
               "-map", "[out]", "-t", f"{dur:.2f}", str(out)])
    return str(out)


def mood_untuk(highlight, style=None, llm_cfg=None) -> str:
    """Pilih mood dari topik klip.

    Kalau style.bgm_mood diisi eksplisit, itu yang dipakai. Kalau "auto", LLM
    diminta memilih satu kata dari daftar. Kalau LLM tidak tersedia atau gagal,
    jatuh ke "netral" - mood yang salah jauh lebih baik daripada render gagal.
    """
    manual = (getattr(style, "bgm_mood", "auto") or "auto").strip().lower()
    if manual and manual != "auto":
        return manual if manual in MOOD_PRESETS else DEFAULT_MOOD

    if llm_cfg is None or highlight is None:
        return DEFAULT_MOOD

    try:
        from . import llm_client
        sistem = (
            "Pilih SATU kata mood musik latar yang paling cocok untuk klip ini.\n"
            f"Pilihan: {', '.join(MOOD_PRESETS)}.\n"
            "Balas HANYA satu kata dari daftar itu, tanpa penjelasan."
        )
        user = (f"Judul: {getattr(highlight, 'title', '')}"
                + chr(10) + f"Hook: {getattr(highlight, 'hook_caption', '')}")
        out = llm_client.chat(sistem, user, llm_cfg, max_tokens=2000)
        kata = (out or "").strip().lower().split()
        for k in kata:
            bersih = k.strip(".,\"'")
            if bersih in MOOD_PRESETS:
                return bersih
    except Exception as exc:                          # noqa: BLE001
        print(f"[music_gen] gagal pilih mood lewat LLM ({type(exc).__name__}), pakai netral")
    return DEFAULT_MOOD


def pastikan_ada_bgm(style, highlight=None, llm_cfg=None, durasi: float = 45.0,
                     mood: str = ""):
    """Sediakan BGM prosedural. Return path, atau None kalau dimatikan/gagal.

    `mood` boleh diisi pemanggil kalau sudah dihitung di tempat lain - itu yang
    dilakukan audio_design.resolve_bgm, supaya LLM penentu mood tidak dipanggil
    dua kali untuk satu klip yang sama.

    Hasilnya di-cache per (mood, durasi) supaya render berikutnya tidak menyintesis
    ulang - pembuatan pad 45 detik makan beberapa detik, dan itu sia-sia kalau
    diulang tiap klip.
    """
    if not getattr(style, "bgm_fallback_procedural", True):
        return None

    mood = (mood or "").strip().lower()
    if mood not in MOOD_PRESETS:
        mood = mood_untuk(highlight, style, llm_cfg)
    cache = _cache_path(mood, durasi)
    if cache.is_file() and cache.stat().st_size > 10000:
        print(f"[music_gen] pad '{mood}' dari cache")
        return str(cache)

    try:
        print(f"[music_gen] menyintesis pad ambient '{mood}' ({durasi:.0f} detik) ...")
        return generate_pad(mood, cache, durasi)
    except Exception as exc:                          # noqa: BLE001
        print(f"[music_gen] gagal bikin pad ({type(exc).__name__}: {exc}) - BGM dilewati")
        return None

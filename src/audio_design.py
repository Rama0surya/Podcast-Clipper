"""
Desain audio: background music (dengan ducking) + sound effect.

Prinsip: SEMUANYA disusun jadi satu fragmen `filter_complex` yang ikut menumpang
pass render terakhir. Tidak ada pass encode tambahan, tidak ada file antara.

Tiga hal yang gampang salah dan sudah ditangani di sini:

1. `amix` default-nya membagi level dengan jumlah input (normalize=1). Begitu BGM
   dan 2 SFX ditambahkan, suara bicara langsung turun ~12 dB dan klip terdengar
   rusak. Karena itu SELALU dipakai `normalize=0`.

2. `sidechaincompress` MENGONSUMSI input key-nya. Suara bicara harus di-`asplit`
   dulu: satu cabang masuk mixer, satu cabang jadi key ducking. Tanpa itu
   suara bicara hilang dari hasil akhir.

3. `adelay` memakai MILIDETIK dan butuh satu nilai per kanal (`ms|ms` untuk
   stereo). Memberi satu nilai saja bikin kanal kanan tidak tergeser.
"""
from dataclasses import dataclass
from pathlib import Path

import config

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")

# Nama file SFX per peran. Dicocokkan dengan awalan nama supaya pack pengganti
# milik user tetap kebaca asal penamaannya konsisten.
SFX_ROLES = {
    "hook": "impact",
    "transition": "whoosh",
    # Klik pendek tepat di titik potong opening -> podcast.
    # Dicocokkan ke "click" (versi sintetis ffmpeg). Nama "pop" dari pustaka
    # ElevenLabs sengaja TIDAK dipakai lagi: file yang dihasilkannya praktis
    # senyap (puncak -68,7 dB) sehingga klik tidak pernah terdengar.
    "cut": "click",
    "emphasis": "ding",
    "riser": "riser",
}


@dataclass
class SfxCue:
    """Satu penempatan SFX pada timeline OUTPUT (detik, 0-based)."""
    path: str
    at: float
    gain_db: float = -8.0
    label: str = ""


def list_sfx(role: str = "") -> list:
    """File SFX yang tersedia untuk sebuah peran. Kosong kalau assets/sfx/ kosong."""
    d = Path(config.SFX_DIR)
    if not d.is_dir():
        return []
    prefix = SFX_ROLES.get(role, role)
    out = []
    for f in sorted(d.iterdir()):
        if f.suffix.lower() not in AUDIO_EXTS:
            continue
        if not prefix or f.stem.lower().startswith(prefix.lower()):
            out.append(str(f))
    return out


def pick_sfx(role: str):
    got = list_sfx(role)
    return got[0] if got else None


def pick_bgm(style):
    """Pilih file BGM: style.bgm_path kalau diisi, kalau tidak ambil file pertama
    di assets/music/. Return None kalau tidak ada - BGM lalu dilewati diam-diam."""
    if getattr(style, "bgm_path", ""):
        p = Path(style.bgm_path)
        return str(p) if p.is_file() else None
    d = Path(config.MUSIC_DIR)
    if not d.is_dir():
        return None
    for f in sorted(d.iterdir()):
        if f.suffix.lower() in AUDIO_EXTS:
            return str(f)
    return None


MUSIC_PROMPT_SYSTEM = """Kamu music director untuk video pendek.

Diberi topik sebuah klip podcast, tulis SATU prompt bahasa Inggris untuk generator
musik instrumental yang jadi background klip itu.

Aturan:
- Balas HANYA prompt-nya. Tanpa tanda kutip, tanpa penjelasan, tanpa awalan.
- Maksimal 25 kata.
- Deskripsikan mood, instrumen, dan tempo. Selalu instrumental, tanpa vokal.
- Musiknya harus MENDUKUNG suara bicara, bukan bersaing: hindari melodi menonjol,
  hindari perubahan dinamika yang tiba-tiba.

Contoh: dark tense underscore, low pulsing strings, sparse percussion, slow build, no vocals
"""


def _music_prompt_for(highlight, style, llm_cfg=None) -> str:
    """Prompt musik: manual kalau diisi, kalau tidak ditulis LLM, kalau gagal pakai default."""
    manual = (getattr(style, "el_music_prompt", "") or "").strip()
    if manual:
        return manual

    default = ("neutral cinematic underscore, soft pads, subtle percussion, "
               "steady and unobtrusive, no vocals")
    if llm_cfg is None or highlight is None:
        return default

    try:
        from . import llm_client
        user = (f"Judul klip: {getattr(highlight, 'title', '')}"
                + chr(10) + f"Hook: {getattr(highlight, 'hook_caption', '')}"
                + chr(10) + f"Kenapa menarik: {getattr(highlight, 'reason', '')}")
        out = llm_client.chat(MUSIC_PROMPT_SYSTEM, user, llm_cfg, max_tokens=2000)
        out = " ".join((out or "").split()).strip().strip('"')
        return out or default
    except Exception as exc:                         # noqa: BLE001
        print(f"[audio] gagal bikin prompt musik lewat LLM ({type(exc).__name__}), pakai default")
        return default


def _pad_prosedural(style, highlight=None, llm_cfg=None, durasi: float = 45.0):
    """Jaring pengaman terakhir: pad ambient yang disintesis ffmpeg.

    Dipakai HANYA kalau tidak ada musik lain sama sekali. Musik pilihan user
    selalu menang - lihat urutan di resolve_bgm.
    """
    try:
        from . import music_gen
        return music_gen.pastikan_ada_bgm(style, highlight, llm_cfg, durasi)
    except Exception as exc:                         # noqa: BLE001
        print(f"[audio] pad prosedural gagal ({type(exc).__name__}) - BGM dilewati")
        return None


def resolve_bgm(style, highlight=None, llm_cfg=None):
    """Tentukan file BGM yang dipakai untuk satu klip.

    Urutan prioritas:
      1. assets/music/ (atau style.bgm_path)  - musik pilihanmu, selalu menang
      2. ElevenLabs per-klip                   - kalau mode itu aktif
      3. pad prosedural ffmpeg                 - jaring pengaman, selalu tersedia

    SELALU fail-soft: kegagalan apa pun turun ke tingkat berikutnya, karena BGM
    adalah pemanis dan tidak boleh menggagalkan render.
    """
    if getattr(style, "audio_source", "library") != "elevenlabs_perclip":
        return pick_bgm(style) or _pad_prosedural(style, highlight, llm_cfg)

    try:
        from . import elevenlabs_client as el
    except ImportError:
        return pick_bgm(style)

    if not el.is_configured():
        print("[audio] ElevenLabs belum dikonfigurasi - pakai pustaka lokal")
        return pick_bgm(style) or _pad_prosedural(style, highlight, llm_cfg)

    prompt = _music_prompt_for(highlight, style, llm_cfg)
    length_ms = int(getattr(style, "el_music_length_ms", 45000))
    model = getattr(style, "el_music_model", "music_v2")

    cache = el.cache_path("music", prompt, length_ms=length_ms, model=model)
    if getattr(style, "el_cache_enabled", True) and cache.is_file():
        print(f"[audio] BGM dari cache ({cache.name}) - nol panggilan API")
        return str(cache)

    try:
        print(f"[audio] generate BGM ElevenLabs: {prompt[:70]}")
        el.generate_music(prompt, str(cache), length_ms=length_ms, model_id=model,
                          force_instrumental=True)
        return str(cache)
    except Exception as exc:                         # noqa: BLE001
        print(f"[audio] generate BGM gagal ({exc}) - pakai pustaka lokal")
        return pick_bgm(style) or _pad_prosedural(style, highlight, llm_cfg)


def build_sfx_cues(style, total_duration: float, hook_duration: float,
                   words=None) -> list:
    """Tentukan kapan tiap SFX dibunyikan.

    Dibatasi `style.sfx_max_cues` dan jarak minimal 1,5 detik - tanpa itu SFX
    penekanan akan bertumpuk dan hasilnya berisik, bukan dramatis.
    """
    if not getattr(style, "sfx_enabled", False):
        return []

    gain = float(getattr(style, "sfx_gain_db", -8.0))
    cues = []

    if getattr(style, "sfx_on_hook", True):
        p = pick_sfx("hook")
        if p:
            cues.append(SfxCue(p, 0.05, gain, "hook"))

    if getattr(style, "sfx_on_transition", True) and hook_duration > 0.5:
        p = pick_sfx("transition")
        if p:
            cues.append(SfxCue(p, max(0.0, hook_duration - 0.15), gain, "transition"))

    # Klik TEPAT di titik potong. Whoosh mengantar (mulai 0,15 dtk sebelumnya),
    # klik menandai potongannya - pola yang dipakai editor sungguhan. Dua-duanya
    # dipertahankan karena perannya berbeda.
    if getattr(style, "sfx_on_cut", True) and hook_duration > 0.5:
        p = pick_sfx("cut")
        if p:
            cues.append(SfxCue(p, hook_duration, gain + 2.0, "cut"))

    if getattr(style, "sfx_on_emphasis", False) and words:
        from .captions import _is_emphasis
        p = pick_sfx("emphasis")
        if p:
            for w in words:
                if w.start <= hook_duration:      # jangan tabrakan dengan area hook
                    continue
                if _is_emphasis(w.text):
                    cues.append(SfxCue(p, float(w.start), gain, "emphasis"))

    # buang yang di luar durasi, urutkan, terapkan jarak minimal & batas jumlah
    cues = sorted((c for c in cues if 0 <= c.at < max(0.0, total_duration - 0.2)),
                  key=lambda c: c.at)
    # Jarak minimal antar-cue. Pasangan whoosh+klik di transisi SENGAJA
    # dikecualikan - jaraknya cuma 0,15 detik dan memang harus begitu.
    spaced, last = [], -99.0
    for c in cues:
        wajib = c.label in ("cut", "hook")
        if not wajib and c.at - last < 1.5:
            continue
        spaced.append(c)
        last = c.at
        if len(spaced) >= int(getattr(style, "sfx_max_cues", 4)):
            break
    return spaced


def build_audio_graph(style, total_duration: float, cues: list,
                      speech_label: str = "0:a",
                      bgm_input_idx: int = None,
                      sfx_input_idxs: list = None):
    """Bangun fragmen filter_complex untuk audio.

    Return (fragment, out_label). Kalau tidak ada yang perlu dicampur, fragment
    kosong dan out_label = speech_label -> pemanggil memetakan audio asli apa adanya.
    """
    sfx_input_idxs = sfx_input_idxs or []
    use_bgm = bgm_input_idx is not None
    if not use_bgm and not sfx_input_idxs:
        return "", speech_label

    stages = []
    mix_inputs = []

    fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    duck = use_bgm and bool(getattr(style, "bgm_duck_enabled", True))

    if duck:
        # asplit WAJIB: sidechaincompress mengonsumsi input key-nya.
        stages.append(f"[{speech_label}]{fmt},asplit=2[sp][spkey]")
    else:
        stages.append(f"[{speech_label}]{fmt}[sp]")
    mix_inputs.append("[sp]")

    if use_bgm:
        fi = float(getattr(style, "bgm_fade_in_sec", 1.0))
        fo = float(getattr(style, "bgm_fade_out_sec", 1.5))
        gain = float(getattr(style, "bgm_gain_db", -22.0))
        fade_out_start = max(0.0, total_duration - fo)
        # aloop dengan size besar = ulang tak terbatas; atrim memotong ke durasi klip.
        stages.append(
            f"[{bgm_input_idx}:a]aloop=loop=-1:size=2147483647,"
            f"atrim=0:{total_duration:.3f},{fmt},"
            f"volume={gain:.1f}dB,"
            f"afade=t=in:st=0:d={fi:.2f},"
            f"afade=t=out:st={fade_out_start:.2f}:d={fo:.2f}[bgm0]"
        )
        if duck:
            ratio = float(getattr(style, "bgm_duck_ratio", 8.0))
            thr = float(getattr(style, "bgm_duck_threshold", 0.03))
            stages.append(
                f"[bgm0][spkey]sidechaincompress="
                f"threshold={thr}:ratio={ratio}:attack=20:release=350[bgm]"
            )
        else:
            stages.append("[bgm0]anull[bgm]")
        mix_inputs.append("[bgm]")

    for n, (idx, cue) in enumerate(zip(sfx_input_idxs, cues)):
        ms = int(round(cue.at * 1000))
        # adelay: MILIDETIK, satu nilai per kanal.
        stages.append(
            f"[{idx}:a]{fmt},volume={cue.gain_db:.1f}dB,adelay={ms}|{ms}[s{n}]"
        )
        mix_inputs.append(f"[s{n}]")

    # normalize=0 WAJIB - lihat catatan di docstring modul.
    stages.append(
        "".join(mix_inputs)
        + f"amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0:normalize=0[premix]"
    )

    if getattr(style, "normalize_loudness", True):
        # TikTok/IG/YouTube menormalkan audio ke sekitar -14 LUFS. Klip yang lebih
        # pelan dari feed sekitarnya langsung di-scroll, jadi targetnya disamakan.
        # alimiter tetap dipasang sebagai pengaman puncak setelah loudnorm.
        lufs = float(getattr(style, "target_lufs", -14.0))
        stages.append(
            f"[premix]loudnorm=I={lufs:.1f}:TP=-1.5:LRA=11,alimiter=limit=0.97[aout]"
        )
    else:
        stages.append("[premix]anull[aout]")

    return ";".join(stages), "[aout]"


def build_inputs(style, cues: list, bgm_path: str = None, start_idx: int = 0):
    """Argumen `-i` untuk BGM + tiap SFX, plus indeks yang dipakai graph.

    Return (args, bgm_idx, sfx_idxs). bgm_idx None kalau BGM tidak dipakai.
    """
    args, sfx_idxs = [], []
    idx = start_idx
    bgm_idx = None

    if bgm_path:
        args += ["-i", str(bgm_path)]
        bgm_idx = idx
        idx += 1

    for c in cues:
        args += ["-i", str(c.path)]
        sfx_idxs.append(idx)
        idx += 1

    return args, bgm_idx, sfx_idxs

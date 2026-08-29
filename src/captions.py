"""
Generate caption "pop per kata" ala CapCut / Opus Clip / Submagic, persis seperti
di video referensi (1-2 kata besar muncul bold di tengah bawah, sinkron dengan suara).

Kita pakai format ASS (Advanced SubStation Alpha) karena support animasi
(\\t transform untuk efek "pop") dan render lewat libass (built-in di ffmpeg).
"""
import re
from pathlib import Path
from typing import List

import config
from .transcribe import Word
from . import utils

EMPHASIS_PATTERN = re.compile(
    r"(\d|rp|persen|%|juta|miliar|triliun|gila|banget|parah)", re.IGNORECASE
)

# Kamus kata-kunci -> emoji, dicek urut dari atas (yang pertama cocok dipakai).
# Dirancang buat konten Bahasa Indonesia (podcast/berita/lifestyle) - bisa
# ditambah/diedit sesuai kebutuhan.
EMOJI_KEYWORDS = [
    (re.compile(r"\b(rp|rupiah|juta|miliar|triliun|uang|duit|cuan|untung|profit)\b", re.IGNORECASE), "💰"),
    (re.compile(r"\b(gila|parah|gokil|anjir|sinting|ngeri|serem)\b", re.IGNORECASE), "😱"),
    (re.compile(r"\b(bahaya|awas|waspada|hati-?hati)\b", re.IGNORECASE), "⚠️"),
    (re.compile(r"\b(ketawa|lucu|kocak|ngakak|receh)\b", re.IGNORECASE), "😂"),
    (re.compile(r"\b(cinta|sayang|romantis|jatuh cinta)\b", re.IGNORECASE), "❤️"),
    (re.compile(r"\b(wow|keren|mantap|top|juara)\b", re.IGNORECASE), "🔥"),
    (re.compile(r"\?"), "🤔"),
]

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},{size},{primary},{primary},{outline},&H64000000,-1,0,0,0,100,100,0,0,1,7,0,2,40,40,{marginv},1
Style: Emphasis,{font},{size_emph},{emphasis},{emphasis},{outline},&H64000000,-1,0,0,0,100,100,0,0,1,7,0,2,40,40,{marginv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _group_words(words: List[Word], group_size: int):
    groups = []
    cur = []
    for w in words:
        cur.append(w)
        if len(cur) >= group_size:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def _is_emphasis(text: str) -> bool:
    return bool(EMPHASIS_PATTERN.search(text)) or (text.isupper() and len(text) > 2)


def _auto_emoji_for(text: str) -> str:
    for pattern, emoji in EMOJI_KEYWORDS:
        if pattern.search(text):
            return emoji
    return ""


# Override warna inline ASS. Dipisah jadi konstanta raw-string supaya
# backslash-nya eksplisit dan tidak memicu SyntaxWarning.
_OVERRIDE = r"{{\c{c}}}"


def _normalisasi_kata(t: str) -> str:
    """Bentuk banding kata: huruf kecil, tanpa tanda baca."""
    return re.sub(r"[^\w]", "", (t or "").lower())


def _teks_dengan_kata_kunci(grp, keywords, warna_kunci: str,
                            warna_utama: str) -> str:
    r"""Rangkai teks grup, mewarnai kata kunci DI TENGAH baris.

    ASS mendukung override warna inline (`{\c&HBBGGRR&}`) - sudah diverifikasi
    render: satu frasa bisa memuat kata merah dan kata kuning sekaligus, persis
    gaya klip referensi. Warna dikembalikan ke warna utama setelah tiap kata
    supaya sisanya tidak ikut berubah.
    """
    if not keywords:
        return " ".join(w.text for w in grp).upper()

    potongan = []
    for w in grp:
        teks = w.text.upper()
        if _normalisasi_kata(w.text) in keywords:
            potongan.append(_OVERRIDE.format(c=warna_kunci) + teks
                            + _OVERRIDE.format(c=warna_utama))
        else:
            potongan.append(teks)
    return " ".join(potongan)


def build_ass(
    words: List[Word],
    out_ass: str,
    clip_start_offset: float = 0.0,
    width: int = None,
    height: int = None,
    words_per_group: int = None,
    font: str = None,
    font_size: int = None,
    color_primary: str = None,
    color_emphasis: str = None,
    color_outline: str = None,
    margin_v: int = None,
    auto_emoji: bool = False,
    keywords=None,
    color_keyword: str = None,
):
    """
    words: daftar Word (timestamp ABSOLUT dari transcript asli podcast).
    clip_start_offset: waktu mulai clip di video asli -> dikurangkan supaya
                        timestamp jadi relatif terhadap video hasil potongan (mulai dari 0).
    color_*: format ASS "&HAABBGGRR" (pakai utils.hex_to_ass_color kalau dari hex UI).
    auto_emoji: kalau True, tambahkan 1 emoji otomatis di akhir grup kata yang cocok
                kamus kata-kunci (lihat EMOJI_KEYWORDS). Butuh font emoji berwarna
                ter-install (mis. Noto Color Emoji) supaya tampil optimal - kalau
                tidak ada, sebagian viewer/OS mungkin lihat kotak putus-putus.
    """
    width = width or config.OUTPUT_WIDTH
    height = height or config.OUTPUT_HEIGHT
    words_per_group = words_per_group or config.CAPTION_WORDS_PER_GROUP
    font = resolve_font_name(font or config.CAPTION_FONT)
    font_size = font_size or config.CAPTION_FONT_SIZE
    color_primary = color_primary or config.CAPTION_COLOR_PRIMARY
    color_emphasis = color_emphasis or config.CAPTION_COLOR_EMPHASIS
    color_outline = color_outline or config.CAPTION_OUTLINE_COLOR
    margin_v = margin_v if margin_v is not None else config.CAPTION_MARGIN_V

    header = ASS_HEADER.format(
        width=width, height=height, font=font,
        size=font_size, size_emph=int(font_size * 1.05),
        primary=color_primary,
        emphasis=color_emphasis,
        outline=color_outline,
        marginv=margin_v,
    )

    lines = []
    groups = _group_words(words, words_per_group)
    kw = {_normalisasi_kata(k) for k in (keywords or []) if _normalisasi_kata(k)}
    warna_kunci = color_keyword or color_emphasis

    for grp in groups:
        text = _teks_dengan_kata_kunci(grp, kw, warna_kunci, color_primary)
        # Emoji SENGAJA tidak ditempel di sini lagi. libass merendernya monokrom
        # dan seukuran huruf, sehingga praktis tak terbaca sebagai emoji - itu
        # sebab keluhan "emote tidak berasa". Sekarang ditangani src/emoji_overlay.py
        # sebagai PNG berwarna berukuran besar. Parameter auto_emoji dipertahankan
        # demi kompatibilitas pemanggil lama, tapi tidak lagi memengaruhi ASS.
        start = grp[0].start - clip_start_offset
        end = grp[-1].end - clip_start_offset
        if end <= start:
            end = start + 0.15
        # sedikit "hold" antar grup supaya tidak flicker & lebih enak dibaca
        end += 0.05

        # Kalau grup ini sudah memuat kata kunci berwarna inline, jangan lagi
        # memakai style Emphasis - dua sumber warna sekaligus bikin kacau.
        ada_kunci = any(_normalisasi_kata(w.text) in kw for w in grp)
        style = "Caption" if ada_kunci else (
            "Emphasis" if any(_is_emphasis(w.text) for w in grp) else "Caption")
        # Efek pop-in: scale 72% -> 100% dalam 90ms, plus fade out halus di akhir.
        # Grup yang memuat kata kunci dapat pop yang MELEWATI 100% dulu (overshoot
        # ke 105%) sebelum turun. Tanpa itu, kata kunci cuma beda warna sementara
        # gerakannya identik dengan kata biasa - matanya tidak tertarik ke sana.
        if ada_kunci:
            pop = (r"{\an2\fscx58\fscy58\t(0,110,\fscx105\fscy105)"
                   r"\t(110,200,\fscx100\fscy100)\fad(0,60)}")
        else:
            pop = r"{\an2\fscx72\fscy72\t(0,90,\fscx100\fscy100)\fad(0,60)}"
        lines.append(
            f"Dialogue: 0,{utils.ass_timestamp(start)},{utils.ass_timestamp(end)},"
            f"{style},,0,0,0,,{pop}{text}"
        )

    Path(out_ass).write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out_ass


def emoji_fallback_pairs(words, maks: int = 3) -> list:
    """Pasangan {"kata","emoji"} dari kamus regex - cadangan kalau LLM tidak
    memberi emoji apa pun.

    Kamusnya sengaja kecil dan jelas keliru untuk topik di luar cakupannya; ini
    memang cuma jaring pengaman. Pilihan LLM di highlight_finder jauh lebih tepat
    sasaran karena ia membaca isi klipnya.
    """
    hasil, dipakai = [], set()
    for w in words or []:
        emo = _auto_emoji_for(w.text)
        if not emo or emo in dipakai:
            continue
        dipakai.add(emo)
        hasil.append({"kata": w.text, "emoji": emo})
        if len(hasil) >= maks:
            break
    return hasil


FONT_EXTS = (".ttf", ".otf", ".ttc")


def available_font_dir(fonts_dir: str = None):
    """Kembalikan fonts_dir HANYA kalau benar-benar berisi file font.

    Mengirim fontsdir yang isinya bukan font bikin libass berisik
    ("Error opening memory font 'README.txt'") tanpa manfaat apa-apa, dan
    mengirim direktori kosong sama sekali tidak berguna.
    """
    d = Path(fonts_dir or config.FONTS_DIR)
    if not d.is_dir():
        return None
    for f in d.iterdir():
        if f.suffix.lower() in FONT_EXTS:
            return str(d)
    return None


def _normalize_font_key(name: str) -> str:
    return name.lower().replace("-", "").replace("_", "").replace(" ", "")


def resolve_font_name(requested: str, fonts_dir: str = None) -> str:
    """Pilih nama family yang realistis bisa dirender.

    Kalau ada .ttf di fonts_dir yang cocok dengan `requested`, pakai apa adanya.
    Kalau tidak, ambil kandidat pertama dari config.FONT_FALLBACK_FAMILIES dan
    catat substitusinya — supaya tidak diam-diam merender dengan font lain.
    """
    d = Path(fonts_dir or config.FONTS_DIR)
    want = _normalize_font_key(requested)
    if d.is_dir():
        for f in d.iterdir():
            if f.suffix.lower() in FONT_EXTS and _normalize_font_key(f.stem) == want:
                return requested

    fallback = config.FONT_FALLBACK_FAMILIES[0]
    for fam in config.FONT_FALLBACK_FAMILIES:
        if _normalize_font_key(fam) != want:
            fallback = fam
            break
    print(f"[captions] font '{requested}' tidak ada di assets/fonts/, "
          f"pakai fallback sistem '{fallback}'. "
          f"Jalankan `python setup_assets.py` untuk hasil sesuai desain.")
    return fallback


def burn_captions(in_video: str, ass_path: str, out_video: str, fonts_dir: str = None):
    # path di-escape khusus supaya aman dipakai DI DALAM filter ffmpeg (bukan cuma
    # sebagai argumen biasa) - penting terutama di Windows karena "C:\..." punya
    # karakter ':' yang bentrok dengan syntax filter ffmpeg. Lihat utils.ffmpeg_escape_path.
    ass_escaped = utils.ffmpeg_escape_path(ass_path)
    vf = f"ass={ass_escaped}"
    usable_dir = available_font_dir(fonts_dir)
    if usable_dir:
        vf += f":fontsdir={utils.ffmpeg_escape_path(usable_dir)}"
    utils.run([
        "ffmpeg", "-y", "-i", str(in_video),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "copy",
        str(out_video),
    ])
    return out_video

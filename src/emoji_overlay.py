"""
Emoji berwarna sebagai overlay PNG - bukan sebagai teks di dalam caption.

KENAPA MODUL INI ADA (keluhan nyata: "emote tidak begitu berasa"):

Sebelumnya emoji ditempel ke akhir teks caption dan ikut dirender libass. Masalahnya
libass merender emoji MONOKROM - jadi yang muncul di layar adalah glif hitam-putih
seukuran huruf, di ujung baris. Secara visual itu praktis tidak terbaca sebagai emoji.

Di sini emoji dirender Pillow jadi PNG transparan BERWARNA (jalur yang sama yang
sudah terbukti di hook_card.py), lalu di-overlay ffmpeg pada ukuran besar dengan
animasi pop. Tidak ada pass encode tambahan: stage-nya menumpang filter_complex
yang sudah ada.

CATATAN TEKNIS FONT - ini yang paling gampang bikin gagal diam-diam:

  * Segoe UI Emoji (Windows, seguiemj.ttf) berformat COLR/CPAL. Pillow bisa
    merendernya BERWARNA pada ukuran berapa pun, asal `embedded_color=True`.
  * Noto Color Emoji berformat CBDT: fontnya cuma punya SATU strike bitmap, yaitu
    109 px. `ImageFont.truetype(path, 64)` akan melempar OSError "invalid pixel
    size" - bukan menghasilkan emoji kecil. Karena itu font seperti ini dimuat di
    109 lalu PNG-nya di-resize.

Semua kegagalan FAIL SOFT: kalau font emoji tidak ada atau satu emoji gagal
dirender, cue-nya dibuang dan render tetap jalan tanpa emoji.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config

# Satu-satunya ukuran strike yang dipunyai Noto Color Emoji (CBDT).
CBDT_STRIKE_PX = 109

# Kandidat font emoji berwarna, diurutkan: yang diset user -> aset lokal ->
# lokasi sistem yang lazim di Windows dan Linux.
FONT_CANDIDATES = [
    str(config.FONTS_DIR / "NotoColorEmoji.ttf"),
    r"C:\Windows\Fonts\seguiemj.ttf",
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf",
    "/usr/share/fonts/noto/NotoColorEmoji.ttf",
    "/System/Library/Fonts/Apple Color Emoji.ttc",
]

_font_cache = {}


@dataclass
class EmojiCue:
    """Satu emoji pada timeline OUTPUT (detik, 0-based)."""
    emoji: str
    at: float
    kata: str = ""
    png: str = ""


def _normalisasi(t: str) -> str:
    """Bentuk banding kata - sengaja sama persis dengan captions._normalisasi_kata
    supaya kata kunci dan emoji dicocokkan dengan aturan yang identik."""
    return re.sub(r"[^\w]", "", (t or "").lower())


def cari_font(size_px: int):
    """Font emoji berwarna pada ukuran yang diminta.

    Return (font, skala_perlu) - `skala_perlu` True kalau font cuma bisa dimuat
    pada strike CBDT, sehingga hasil gambarnya harus di-resize sendiri.
    Return (None, False) kalau tidak ada font emoji berwarna sama sekali.
    """
    kunci = int(size_px)
    if kunci in _font_cache:
        return _font_cache[kunci]

    kandidat = []
    diset = (getattr(config, "EMOJI_FONT_PATH", "") or "").strip()
    if diset:
        kandidat.append(diset)
    kandidat += FONT_CANDIDATES

    for path in kandidat:
        if not Path(path).exists():
            continue
        # COLR/CPAL (Segoe UI Emoji): ukuran bebas.
        try:
            hasil = (ImageFont.truetype(path, kunci), False)
            _font_cache[kunci] = hasil
            return hasil
        except OSError:
            pass
        # CBDT (Noto Color Emoji): hanya strike 109 yang diterima.
        try:
            hasil = (ImageFont.truetype(path, CBDT_STRIKE_PX), True)
            _font_cache[kunci] = hasil
            return hasil
        except OSError:
            continue

    print("[emoji_overlay] tidak ada font emoji berwarna yang bisa dimuat - "
          "emoji dilewati. Jalankan `python setup_assets.py` untuk mengunduh "
          "Noto Color Emoji ke assets/fonts/.")
    _font_cache[kunci] = (None, False)
    return None, False


def render_png(emoji: str, size_px: int, out_png: str):
    """Render satu emoji jadi PNG transparan berwarna. Return path, atau None.

    Diberi bayangan halus: emoji polos di atas video terang gampang hilang, dan
    bayangan tipis membuatnya terbaca tanpa terlihat seperti stiker tempelan.
    """
    size_px = max(24, int(size_px))
    font, perlu_skala = cari_font(size_px)
    if font is None:
        return None

    kanvas = int((CBDT_STRIKE_PX if perlu_skala else size_px) * 1.6)
    img = Image.new("RGBA", (kanvas, kanvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        draw.text((kanvas / 2, kanvas / 2), emoji, font=font,
                  embedded_color=True, anchor="mm")
    except Exception as exc:                          # noqa: BLE001
        print(f"[emoji_overlay] gagal render {emoji!r} ({type(exc).__name__}) - dilewati")
        return None

    kotak = img.getbbox()
    if not kotak:
        # Font tidak punya glif untuk emoji ini: hasilnya kanvas kosong. Kalau
        # diteruskan, yang muncul di video adalah PNG transparan 1x1 - overlay
        # "berhasil" tapi tidak terlihat apa-apa.
        print(f"[emoji_overlay] font tidak punya glif untuk {emoji!r} - dilewati")
        return None
    img = img.crop(kotak)

    if perlu_skala or max(img.size) != size_px:
        rasio = size_px / max(img.size)
        img = img.resize((max(1, int(img.width * rasio)),
                          max(1, int(img.height * rasio))), Image.LANCZOS)

    pad = max(6, size_px // 10)
    keluar = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))

    # Bayangan: siluet emoji berwarna hitam, digeser sedikit ke bawah lalu di-blur.
    gelap = Image.new("RGBA", img.size, (0, 0, 0, 255))
    gelap.putalpha(img.getchannel("A").point(lambda a: int(a * 0.55)))
    bayangan = Image.new("RGBA", keluar.size, (0, 0, 0, 0))
    bayangan.paste(gelap, (pad, pad + pad // 3))
    keluar.alpha_composite(bayangan.filter(ImageFilter.GaussianBlur(pad / 2.2)))

    keluar.alpha_composite(img, (pad, pad))
    keluar.save(out_png)
    return out_png


def build_cues(words, pasangan, style, hook_duration: float,
               total_duration: float) -> list:
    """Cocokkan tiap pasangan {"kata","emoji"} ke waktu kemunculan katanya.

    `words` memakai timestamp OUTPUT (sudah relatif terhadap awal klip), sama
    seperti yang dipakai captions dan punch-in - jadi hasilnya otomatis sinkron
    dengan kata yang sedang tampil di layar.
    """
    if not pasangan or not words:
        return []

    maks = int(getattr(style, "caption_emoji_max", 3))
    tahan = float(getattr(style, "caption_emoji_hold_sec", 1.4))
    jarak_min = max(tahan, 2.0)

    # Peta kata -> daftar waktu kemunculan, supaya pencocokan sekali jalan.
    kemunculan = {}
    for w in words:
        kemunculan.setdefault(_normalisasi(w.text), []).append(float(w.start))

    mentah = []
    for it in pasangan:
        kata = _normalisasi(it.get("kata", ""))
        emo = (it.get("emoji", "") or "").strip()
        if not kata or not emo:
            continue
        for t in kemunculan.get(kata, []):
            # Jangan tabrakan dengan kartu hook, dan jangan mepet ujung klip
            # sampai emoji terpotong di tengah animasi.
            if t <= hook_duration + 0.3:
                continue
            if t >= total_duration - tahan - 0.3:
                continue
            mentah.append(EmojiCue(emoji=emo, at=t, kata=it.get("kata", "")))
            break

    mentah.sort(key=lambda c: c.at)
    hasil, terakhir = [], -99.0
    for c in mentah:
        if c.at - terakhir < jarak_min:
            continue
        hasil.append(c)
        terakhir = c.at
        if len(hasil) >= maks:
            break
    return hasil


def siapkan(cues: list, work_dir, tag: str, style) -> list:
    """Render PNG untuk tiap cue. Cue yang gagal dibuang dari daftar."""
    if not cues:
        return []
    ukuran = int(style.width * float(getattr(style, "caption_emoji_size_ratio", 0.16)))
    d = Path(work_dir)
    siap = []
    for n, c in enumerate(cues):
        out = str(d / f"{tag}_emoji{n}.png")
        if render_png(c.emoji, ukuran, out):
            c.png = out
            siap.append(c)
    if siap:
        print(f"[emoji_overlay] {len(siap)} emoji: "
              + ", ".join(f"{c.emoji}@{c.at:.1f}s" for c in siap))
    return siap


def build_inputs(cues: list, style, start_idx: int):
    """Argumen `-i` untuk tiap PNG emoji, plus indeks input yang dipakai graph."""
    inputs, idxs = [], []
    idx = start_idx
    for c in cues:
        inputs += ["-loop", "1", "-r", str(style.fps), "-i", str(c.png)]
        idxs.append(idx)
        idx += 1
    return inputs, idxs, idx


def build_stages(cues: list, idxs: list, style, caption_margin_v: int,
                 in_label: str, out_label: str) -> list:
    """Stage overlay untuk tiap emoji, dengan fade dan pop.

    Posisi: tepat DI ATAS blok caption, di tengah horizontal. Menaruhnya di area
    caption akan menutupi teks; menaruhnya di tengah layar akan menutupi wajah.

    Pop dibuat lewat ekspresi `y` overlay - `sin(pi*x)` untuk x 0..1 naik lalu
    kembali, jadi emoji seolah melompat sekali saat muncul. Ini jauh lebih murah
    daripada menganimasikan skala, yang butuh evaluasi per-frame di filter scale.
    """
    if not cues or not idxs:
        return []

    H = style.height
    ukuran = int(style.width * float(getattr(style, "caption_emoji_size_ratio", 0.16)))
    tahan = float(getattr(style, "caption_emoji_hold_sec", 1.4))

    # Sisakan jarak dari baris caption teratas. caption_margin_v dihitung dari
    # BAWAH frame, jadi posisi emoji diturunkan dari situ.
    base_y = H - int(caption_margin_v) - int(style.caption_font_size * 1.5) - ukuran
    base_y = max(int(H * 0.12), base_y)

    lompat = max(12, ukuran // 5)
    durasi_pop = 0.32

    stages = []
    cur = in_label
    for n, (idx, c) in enumerate(zip(idxs, cues)):
        t0 = float(c.at)
        t1 = t0 + tahan
        stages.append(
            f"[{idx}:v]format=rgba,"
            f"fade=in:st={t0:.2f}:d=0.12:alpha=1,"
            f"fade=out:st={max(t0, t1 - 0.25):.2f}:d=0.25:alpha=1[emo{n}]"
        )
        y = (f"{base_y}-{lompat}*sin(3.14159*clip((t-{t0:.2f})/{durasi_pop:.2f},0,1))")
        keluar = f"vemo{n}"
        stages.append(
            f"[{cur}][emo{n}]overlay=(W-w)/2:'{y}':"
            f"enable='between(t,{t0:.2f},{t1:.2f})':shortest=0[{keluar}]"
        )
        cur = keluar

    stages.append(f"[{cur}]null[{out_label}]")
    return stages

"""
Bikin overlay "hook card" untuk opening - persis gaya di video referensi:

- style="quote": ikon kutip kecil + teks besar bold per baris dengan background
  kotak putih/hitam (seperti Download.mp4)
- style="label" : badge warna ("FAKTA MENARIK") + paragraf di box putih
  (seperti Download__1_.mp4)

Dirender sebagai PNG transparan pakai Pillow, lalu di-overlay ke video opening
lewat ffmpeg. Pendekatan ini dipilih ketimbang ASS supaya box/badge dengan
rounded-corner dan multi-warna lebih gampang & presisi.
"""
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config


def _load_font(size: int, bold_path: str = None):
    """Cari font bold yang bisa dipakai pada `size`.

    Urutan: path eksplisit -> assets/fonts/ -> font sistem (nama polos, Pillow
    me-resolve-nya ke direktori font OS) -> path Linux -> load_default().

    load_default() adalah bitmap berukuran tetap ~11px: kalau sampai kesitu,
    hook card akan tampak rusak (teks super kecil). Karena itu kasusnya
    diberi warning keras, bukan gagal diam-diam.
    """
    candidates = []
    if bold_path:
        candidates.append(bold_path)
    candidates += [
        str(config.FONTS_DIR / "Poppins-ExtraBold.ttf"),
        str(config.FONTS_DIR / "Poppins-Bold.ttf"),
        str(config.FONTS_DIR / "Montserrat-ExtraBold.ttf"),
    ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)

    # Font sistem: Pillow menerima nama file polos dan mencarinya di direktori
    # font OS (C:\Windows\Fonts di Windows, fontconfig di Linux).
    for name in config.FONT_FALLBACK_FILES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue

    for c in ("/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(c).exists():
            return ImageFont.truetype(c, size)

    print(
        "[hook_card] PERINGATAN: tidak ada font TrueType yang bisa dimuat, "
        "jatuh ke bitmap default (teks akan tampak sangat kecil). "
        "Jalankan `python setup_assets.py` atau taruh .ttf di assets/fonts/."
    )
    return ImageFont.load_default()


def _hex_to_rgba(hex_color: str, alpha: int = 255):
    hex_color = hex_color.lstrip("#")
    r, g, b = tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return (r, g, b, alpha)


def _wrap_text(draw, text, font, max_width):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] > max_width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def render_quote_style(hook_text: str, width: int, out_png: str, font_path: str = None,
                        icon_color_hex: str = "#2DB39E"):
    """Gaya box hitam-di-atas-putih per baris + ikon kutip (mirip Download.mp4)."""
    pad_x, pad_y, line_gap = 34, 18, 10
    font_size = int(width * 0.072)
    font = _load_font(font_size, font_path)

    margin_x = 70          # jarak box kiri dari tepi kanvas
    tmp_img = Image.new("RGBA", (width, 10))
    draw = ImageDraw.Draw(tmp_img)
    # Lebar wrap = ruang yang tersisa setelah margin kiri, padding box kiri+kanan,
    # dan margin kanan yang setara. Sebelumnya (width - 140) menyisakan hanya 2px
    # di tepi kanan pada teks terpanjang - terlalu mepet.
    lines = _wrap_text(draw, hook_text.upper(), font,
                       width - margin_x * 2 - pad_x * 2)

    line_sizes = []
    for ln in lines:
        bbox = draw.textbbox((0, 0), ln, font=font)
        # tambah sedikit slack supaya descender (g/j/p/q/y) tidak terpotong
        line_sizes.append((bbox[2] - bbox[0], int((bbox[3] - bbox[1]) * 1.15)))
    block_h = sum(h + pad_y * 2 for _, h in line_sizes) + line_gap * (len(lines) - 1)
    icon_h = int(font_size * 0.9)

    canvas_h = block_h + icon_h + 30
    img = Image.new("RGBA", (width, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # ikon kutip bulat kecil (warna bisa dikustomisasi, default teal ala referensi)
    icon_font = _load_font(int(icon_h * 0.9), font_path)
    draw.rounded_rectangle([margin_x, 0, margin_x + icon_h, icon_h], radius=10,
                           fill=_hex_to_rgba(icon_color_hex))
    draw.text((margin_x + icon_h / 2, icon_h / 2), "\u201d", font=icon_font,
              fill="white", anchor="mm")

    y = icon_h + 20
    for ln, (lw, lh) in zip(lines, line_sizes):
        box_w = lw + pad_x * 2
        box_h = lh + pad_y * 2
        draw.rectangle([margin_x, y, margin_x + box_w, y + box_h], fill=(255, 255, 255, 255))
        draw.text((margin_x + pad_x, y + box_h / 2), ln, font=font,
                  fill=(15, 15, 15, 255), anchor="lm")
        y += box_h + line_gap

    img.save(out_png)
    return out_png, canvas_h


def render_label_style(hook_text: str, width: int, out_png: str,
                        label: str = "FAKTA MENARIK", font_path: str = None,
                        accent_hex: str = None):
    """Gaya badge warna + paragraf di box putih (mirip Download__1_.mp4)."""
    pad = 36
    label_font = _load_font(int(width * 0.052), font_path)
    body_font = _load_font(int(width * 0.062), font_path)

    # Geometri box ditetapkan DULU, lalu lebar wrap diturunkan dari situ.
    # Sebelumnya lebar wrap ditebak (width - pad*2 - 40 = 968px) sementara ruang
    # teks sebenarnya cuma 936px, sehingga kata terakhir tiap baris terpotong
    # di tepi kanan box.
    margin_x = 60          # jarak box dari tepi kanvas
    text_pad = 24          # padding teks di dalam box
    box_x0, box_x1 = margin_x, width - margin_x
    text_x = box_x0 + text_pad
    max_text_w = (box_x1 - text_pad) - text_x

    tmp = Image.new("RGBA", (width, 10))
    draw = ImageDraw.Draw(tmp)
    lines = _wrap_text(draw, hook_text.upper(), body_font, max_text_w)
    line_h = draw.textbbox((0, 0), "Ay", font=body_font)[3] + 14

    label_bbox = draw.textbbox((0, 0), label, font=label_font)
    label_w, label_h = label_bbox[2] - label_bbox[0], label_bbox[3] - label_bbox[1]
    label_box_h = label_h + 26

    body_h = line_h * len(lines) + pad * 2
    total_h = label_box_h + body_h + 4

    img = Image.new("RGBA", (width, total_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    accent = _hex_to_rgba(accent_hex or config.HOOK_ACCENT_COLOR)
    draw.rectangle([box_x0, 0, box_x0 + label_w + 36, label_box_h], fill=accent)
    draw.text((box_x0 + 18, label_box_h / 2), label, font=label_font, fill="white", anchor="lm")

    draw.rectangle([box_x0, label_box_h + 4, box_x1, label_box_h + 4 + body_h],
                   fill=(255, 255, 255, 255))
    ty = label_box_h + 4 + pad
    for ln in lines:
        draw.text((text_x, ty), ln, font=body_font, fill=(10, 10, 10, 255))
        ty += line_h

    img.save(out_png)
    return out_png, total_h


def render_cta(text: str, width: int, out_png: str, font_path: str = None,
               accent_hex: str = None):
    """Card CTA sederhana untuk closing, mis. 'FOLLOW BUAT PART SELANJUTNYA'."""
    pad_x, pad_y = 40, 26
    font_size = int(width * 0.052)
    font = _load_font(font_size, font_path)

    tmp = Image.new("RGBA", (width, 10))
    draw = ImageDraw.Draw(tmp)
    lines = _wrap_text(draw, text.upper(), font, width - 200)
    line_h = draw.textbbox((0, 0), "Ay", font=font)[3] + 8
    max_line_w = max(draw.textbbox((0, 0), ln, font=font)[2] for ln in lines)

    box_w = max_line_w + pad_x * 2
    box_h = line_h * len(lines) + pad_y * 2

    # Ruang ekstra di bawah untuk panah + di sekeliling untuk bayangan. Pil polos
    # tanpa kedalaman terlihat seperti template gratisan; bayangan halus dan
    # penunjuk arah membuatnya terbaca sebagai elemen yang sengaja didesain.
    arrow_h = int(box_h * 0.28)
    shadow_pad = 18
    total_h = box_h + arrow_h + shadow_pad

    img = Image.new("RGBA", (width, total_h), (0, 0, 0, 0))
    accent = _hex_to_rgba(accent_hex or config.HOOK_ACCENT_COLOR)
    x0 = (width - box_w) / 2

    # bayangan: pil yang sama, digambar di layer terpisah lalu di-blur
    bayangan = Image.new("RGBA", (width, total_h), (0, 0, 0, 0))
    ImageDraw.Draw(bayangan).rounded_rectangle(
        [x0, 10, x0 + box_w, box_h + 10], radius=box_h / 2, fill=(0, 0, 0, 130),
    )
    img.alpha_composite(bayangan.filter(ImageFilter.GaussianBlur(9)))

    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([x0, 0, x0 + box_w, box_h], radius=box_h / 2, fill=accent)

    ty = pad_y
    for ln in lines:
        draw.text((width / 2, ty + line_h / 2), ln, font=font, fill="white", anchor="mm")
        ty += line_h

    # panah kecil di bawah pil - mengarahkan mata ke tombol follow platform
    cx = width / 2
    aw = arrow_h * 0.9
    ay = box_h + 12
    draw.polygon([(cx - aw / 2, ay), (cx + aw / 2, ay), (cx, ay + arrow_h * 0.62)],
                 fill=accent)

    img.save(out_png)
    return out_png, total_h


def render(hook_text: str, style: str, width: int, out_png: str, **kwargs):
    if style == "label":
        return render_label_style(hook_text, width, out_png, **kwargs)
    return render_quote_style(hook_text, width, out_png, **kwargs)

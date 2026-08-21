"""
Preset gaya caption siap pakai ("brand kit" ringan, ala Opus Clip) — 1 klik ganti
semua warna/font sekaligus. User tetap bisa edit manual sesudahnya, preset cuma
starting point yang cepat.
"""
from dataclasses import dataclass
from typing import Dict


@dataclass
class StylePreset:
    key: str
    label: str
    overrides: Dict[str, object]


STYLE_PRESETS = [
    StylePreset(
        key="merah_berita",
        label="🔴 News Red",
        overrides=dict(
            hook_style="label", hook_label_text="FAKTA MENARIK",
            hook_accent_hex="#FF3B30", closing_accent_hex="#FF3B30",
            caption_color_primary_hex="#FFFFFF", caption_color_emphasis_hex="#FFE500",
            color_grade="punchy_sosmed",
        ),
    ),
    StylePreset(
        key="teal_podcast",
        label="🩵 Podcast Teal",
        overrides=dict(
            hook_style="quote", hook_accent_hex="#2DB39E", closing_accent_hex="#2DB39E",
            caption_color_primary_hex="#FFFFFF", caption_color_emphasis_hex="#2DB39E",
            color_grade="dingin_moody",
        ),
    ),
    StylePreset(
        key="bold_kuning",
        label="🟡 Bold Yellow",
        overrides=dict(
            hook_style="label", hook_label_text="WAJIB TAHU",
            hook_accent_hex="#F5A623", closing_accent_hex="#F5A623",
            caption_color_primary_hex="#FFE500", caption_color_emphasis_hex="#FFFFFF",
            caption_font_size=96,
            color_grade="hangat_sinematik",
        ),
    ),
    StylePreset(
        key="minimal_putih",
        label="⚪ Minimal White",
        overrides=dict(
            hook_style="quote", hook_accent_hex="#111111", closing_accent_hex="#111111",
            caption_color_primary_hex="#FFFFFF", caption_color_emphasis_hex="#FFFFFF",
            caption_font_size=76, caption_auto_emoji=False,
            color_grade="netral_tajam",
        ),
    ),
    StylePreset(
        key="neon",
        label="🟣 Neon",
        overrides=dict(
            hook_style="label", hook_label_text="GILA SIH INI",
            hook_accent_hex="#B026FF", closing_accent_hex="#00E5FF",
            caption_color_primary_hex="#00E5FF", caption_color_emphasis_hex="#FF2ED1",
            caption_font_size=92,
            color_grade="teal_orange",
        ),
    ),
]

_BY_KEY = {p.key: p for p in STYLE_PRESETS}


def get_preset(key: str) -> StylePreset:
    return _BY_KEY.get(key)


def apply_preset(style, key: str):
    """Terapkan override preset ke objek StyleOptions yang sudah ada (in-place),
    return style yang sama untuk chaining."""
    preset = get_preset(key)
    if not preset:
        return style
    for field_name, value in preset.overrides.items():
        if hasattr(style, field_name):
            setattr(style, field_name, value)
    return style

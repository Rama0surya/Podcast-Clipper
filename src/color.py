"""
Color grading sebagai POTONGAN RANTAI FILTER, bukan pass render tersendiri.

Kenapa begitu: menambah satu pass encode per klip biaya-nya mahal (waktu + kualitas
turun karena re-encode berulang). Karena grading cuma butuh filter video biasa, ia
bisa disisipkan ke graph yang sudah ada di reframe.py secara gratis.

Semua fungsi mengembalikan STRING rantai filter (tanpa koma di ujung). String kosong
berarti "tidak ada grading" - pemanggil WAJIB menanganinya, jangan sampai bikin koma
menggantung yang merusak filtergraph.
"""
from . import utils

# Tiap preset: (label untuk UI, rantai filter dasar pada intensitas 1.0)
#
# Sengaja pakai eq/colorbalance/unsharp saja - semuanya menerima parameter numerik
# sederhana sehingga gampang di-lerp oleh `intensity`. `curves` dihindari di preset
# default karena sintaks kutipnya rapuh saat bersarang di dalam filter_complex.
GRADE_PRESETS = {
    "none": ("No grading", ""),
    "netral_tajam": (
        "Neutral & sharp (safe)",
        "eq=contrast={contrast}:saturation={saturation},unsharp=5:5:{sharp}",
    ),
    "hangat_sinematik": (
        "Warm cinematic",
        "colorbalance=rs={rs}:gs={gs}:bs={bs},"
        "eq=contrast={contrast}:saturation={saturation}",
    ),
    "dingin_moody": (
        "Cool & moody",
        "colorbalance=rs={rs}:bs={bs},"
        "eq=contrast={contrast}:saturation={saturation}:brightness={brightness}",
    ),
    "punchy_sosmed": (
        "Punchy social (high contrast)",
        "eq=contrast={contrast}:saturation={saturation}:gamma={gamma},"
        "unsharp=5:5:{sharp}",
    ),
    "teal_orange": (
        "Teal & orange",
        "colorbalance=rs={rs}:bs={bs}:rm={rm}:bm={bm},"
        "eq=contrast={contrast}:saturation={saturation}",
    ),
}

# Nilai pada intensitas penuh. Nilai netral (dipakai saat intensity=0) ada di NEUTRAL.
_PARAMS = {
    "netral_tajam":     {"contrast": 1.06, "saturation": 1.05, "sharp": 0.6},
    "hangat_sinematik": {"rs": 0.04, "gs": 0.01, "bs": -0.05,
                         "contrast": 1.08, "saturation": 1.08},
    "dingin_moody":     {"rs": -0.04, "bs": 0.06, "contrast": 1.12,
                         "saturation": 0.92, "brightness": -0.02},
    "punchy_sosmed":    {"contrast": 1.14, "saturation": 1.25, "gamma": 0.98,
                         "sharp": 0.8},
    "teal_orange":      {"rs": 0.05, "bs": -0.03, "rm": -0.03, "bm": 0.05,
                         "contrast": 1.06, "saturation": 1.10},
}

# Nilai yang berarti "tidak berefek" untuk tiap parameter.
NEUTRAL = {
    "contrast": 1.0, "saturation": 1.0, "gamma": 1.0, "brightness": 0.0,
    "sharp": 0.0, "rs": 0.0, "gs": 0.0, "bs": 0.0,
    "rm": 0.0, "gm": 0.0, "bm": 0.0,
}


def grade_labels():
    """[(key, label)] untuk selectbox di Web UI."""
    return [(k, v[0]) for k, v in GRADE_PRESETS.items()]


def _lerp(value: float, neutral: float, t: float) -> float:
    return neutral + (value - neutral) * t


def grade_chain(preset_key: str, intensity: float = 1.0, lut_path: str = "") -> str:
    """Bangun rantai filter untuk preset ini.

    intensity 0..1 melerp tiap parameter menuju nilai netralnya, jadi 0.5 berarti
    setengah efek - bukan sekadar mengurangi satu angka.

    Mengembalikan "" kalau tidak ada apa-apa yang perlu diterapkan.
    """
    parts = []

    entry = GRADE_PRESETS.get(preset_key)
    if entry and entry[1]:
        t = max(0.0, min(1.0, float(intensity)))
        if t > 0:
            params = _PARAMS.get(preset_key, {})
            resolved = {
                name: round(_lerp(val, NEUTRAL.get(name, 0.0), t), 4)
                for name, val in params.items()
            }
            parts.append(entry[1].format(**resolved))

    if lut_path:
        # lut3d butuh path yang di-escape karena dipakai sebagai NILAI opsi filter.
        parts.append(f"lut3d={utils.ffmpeg_escape_path(lut_path)}")

    return ",".join(p for p in parts if p)


def apply_grade(in_path: str, out_path: str, preset_key: str,
                intensity: float = 1.0, lut_path: str = "",
                encoder_args=None) -> str:
    """Terapkan grading sebagai render tersendiri.

    HANYA untuk preview/uji coba. Di pipeline sungguhan, grading disisipkan ke
    graph reframe lewat grade_chain() supaya tidak menambah pass encode.
    """
    chain = grade_chain(preset_key, intensity, lut_path)
    vf = chain or "null"
    cmd = ["ffmpeg", "-y", "-i", str(in_path), "-vf", vf]
    cmd += list(encoder_args) if encoder_args else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    cmd += ["-c:a", "copy", str(out_path)]
    utils.run(cmd)
    return out_path

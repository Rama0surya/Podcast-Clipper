"""
Punch-in: zoom masuk sesaat di momen penekanan.

Kenapa ini penting: framing yang DIAM TOTAL sepanjang klip adalah penanda paling
kentara bahwa video tidak disunting manusia. Editor menambahkan perubahan skala
kecil di beat penting - penonton tidak menyadarinya secara sadar, tapi klip terasa
"diproduksi" alih-alih "dipotong mesin".

Dipakai lewat filter `zoompan` ffmpeg. Catatan teknis penting: filter `crop` di
ffmpeg 8.x TIDAK punya opsi `eval`, jadi zoom beranimasi TIDAK bisa dibuat lewat
crop - `zoompan` satu-satunya jalan (sudah diuji di mesin ini).

Biaya: sekitar +17% waktu encode pada 1080x1920.
"""


def pick_punch_moments(words, total_duration: float, style,
                       hook_duration: float = 0.0, keywords=None) -> list:
    """Pilih detik-detik yang layak diberi punch-in.

    `keywords` adalah kata paling berdampak pilihan LLM (lihat
    highlight_finder.pilih_kata_kunci_dan_emoji). Kalau ada, kata-kata itu yang
    diprioritaskan; sisa slot baru diisi dari regex `_is_emphasis`.

    KENAPA BEGINI. Regex-nya cuma mengenali angka, nominal, dan segelintir kata
    ("gila", "banget", "parah"). Pada klip yang tidak memuat kata-kata itu, punch
    bisa muncul sekali atau tidak sama sekali - dan framing yang diam total
    sepanjang klip adalah penanda paling kentara bahwa video tidak disunting
    manusia. LLM sudah dipanggil untuk memilih kata kunci caption; memakai
    hasilnya di sini tidak menambah satu pun panggilan API.

    Bonus penting: sumbernya SAMA dengan cue SFX penekanan, jadi zoom dan bunyi
    jatuh di kata yang sama. Itu yang membuatnya terbaca sebagai keputusan
    editing, bukan efek acak.
    """
    if not getattr(style, "punch_enabled", True) or not words:
        return []

    from .captions import _is_emphasis, _normalisasi_kata

    jarak_min = float(getattr(style, "punch_min_gap_sec", 6.0))
    maks = int(getattr(style, "punch_max", 4))
    hold = float(getattr(style, "punch_hold_sec", 1.2))

    kw = {_normalisasi_kata(k) for k in (keywords or []) if _normalisasi_kata(k)}

    utama, cadangan = [], []
    for w in words:
        # jangan menabrak area opening (masih ada kartu hook di layar) dan
        # jangan terlalu mepet ujung klip
        if w.start <= hook_duration + 0.5:
            continue
        if w.start >= total_duration - hold - 0.5:
            continue
        if kw and _normalisasi_kata(w.text) in kw:
            utama.append(float(w.start))
        elif _is_emphasis(w.text):
            cadangan.append(float(w.start))

    def muat(t, sudah):
        return all(abs(t - x) >= jarak_min for x in sudah)

    # Dua lintasan: kata kunci LLM dulu, baru regex mengisi sisa slot. Dengan
    # begitu kata kunci tidak pernah kalah cuma karena kata regex kebetulan
    # muncul lebih dulu di timeline.
    terpilih = []
    for sumber in (utama, cadangan):
        for t in sumber:
            if len(terpilih) >= maks:
                break
            if muat(t, terpilih):
                terpilih.append(t)

    return sorted(terpilih)


def build_zoom_expression(moments, style) -> str:
    """Bangun ekspresi `z` untuk zoompan.

    Bentuk tiap punch: naik cepat (~0,25 dtk), tahan, lalu turun halus (~0,4 dtk).
    Kenaikan sengaja lebih cepat daripada penurunan - itu yang membuatnya terasa
    seperti aksen, bukan seperti kamera yang melayang.
    """
    if not moments:
        return "1"

    amount = float(getattr(style, "punch_amount", 0.05))
    hold = float(getattr(style, "punch_hold_sec", 1.2))
    naik, turun = 0.25, 0.40

    bagian = []
    for t in moments:
        t0 = t
        t1 = t0 + naik
        t2 = t1 + hold
        t3 = t2 + turun
        # naik: 0 -> amount ; tahan: amount ; turun: amount -> 0
        bagian.append(
            f"if(between(in_time,{t0:.2f},{t1:.2f}),"
            f"{amount:.4f}*(in_time-{t0:.2f})/{naik:.2f},"
            f"if(between(in_time,{t1:.2f},{t2:.2f}),{amount:.4f},"
            f"if(between(in_time,{t2:.2f},{t3:.2f}),"
            f"{amount:.4f}*(1-(in_time-{t2:.2f})/{turun:.2f}),0)))"
        )

    # jumlahkan semua punch (jarak minimal menjamin tidak tumpang tindih)
    return "1+" + "+".join(bagian)


SENTENCE_END = ".?!"


def pick_shot_changes(words, total_duration: float, style,
                      hook_duration: float = 0.0) -> list:
    """Titik pergantian ukuran shot: [(detik, level), ...].

    level 0.0 = framing lebar (apa adanya), 1.0 = framing ketat.

    Editor manusia tidak memakai satu ukuran shot sepanjang klip; ia berpindah
    antara lebar dan ketat supaya mata penonton dapat sesuatu yang baru. Kita
    hanya berpindah DI BATAS KALIMAT (kata yang diakhiri . ? !) - berpindah di
    tengah kalimat terasa seperti gangguan, bukan sunting.
    """
    if not getattr(style, "shot_variation", True) or not words:
        return []

    jarak_min = float(getattr(style, "shot_min_gap_sec", 8.0))
    ramp = float(getattr(style, "shot_ramp_sec", 0.5))

    # jangan mengubah skala saat kartu hook masih di layar, dan kembalikan ke
    # framing lebar sebelum area closing supaya kartu CTA tidak duduk di atas
    # gambar yang sedang bergerak skalanya.
    mulai = hook_duration + jarak_min
    batas = total_duration - (ramp + 2.0)

    perubahan, level, terakhir = [], 0.0, hook_duration
    for w in words:
        t = float(w.end)
        if t < mulai or t > batas:
            continue
        if not (w.text or "").rstrip().endswith(tuple(SENTENCE_END)):
            continue
        if t - terakhir < jarak_min:
            continue
        # Masuk ke framing ketat HANYA kalau masih ada ruang menahannya selama
        # satu jarak penuh. Ketat 1-2 detik lalu kembali lebar terbaca sebagai
        # glitch, bukan sebagai perpindahan shot.
        if not level and t + jarak_min > batas:
            break
        level = 0.0 if level else 1.0
        perubahan.append((t, level))
        terakhir = t

    # kalau berakhir dalam keadaan ketat, kembalikan ke lebar di ujung klip
    if perubahan and perubahan[-1][1] == 1.0:
        perubahan.append((min(batas, perubahan[-1][0] + jarak_min), 0.0))
    return perubahan


def build_shot_expression(changes, style) -> str:
    """Bagian ekspresi zoom untuk variasi shot (tambahan, bukan pengali).

    Fungsi tangga dengan lereng: tiap pergantian dinyatakan sebagai
    `delta * clip((in_time - t)/ramp, 0, 1)`. Menjumlahkan semuanya menghasilkan
    kurva yang naik-turun mulus tanpa perlu if bersarang - dan karena bentuknya
    penjumlahan, ia bisa langsung digabung dengan punch-in dalam SATU zoompan.
    """
    if not changes:
        return ""

    tinggi = float(getattr(style, "shot_tight_zoom", 1.18)) - 1.0
    ramp = max(0.05, float(getattr(style, "shot_ramp_sec", 0.5)))

    bagian, sebelum = [], 0.0
    for t, level in changes:
        delta = (level - sebelum) * tinggi
        if abs(delta) < 1e-6:
            continue
        bagian.append(f"{delta:.4f}*clip((in_time-{t:.2f})/{ramp:.2f},0,1)")
        sebelum = level
    return "+".join(bagian)


def build_zoom_stage(punch_moments, shot_changes, style,
                     in_label: str, out_label: str) -> str:
    """SATU tahap zoompan yang memuat punch-in dan variasi shot sekaligus.

    Menumpuk dua filter zoom akan membuat keduanya saling melawan (yang kedua
    men-zoom hasil zoom pertama, jadi besarannya berkali lipat dan pusatnya
    melenceng). Karena kedua efek dinyatakan sebagai TAMBAHAN terhadap 1, cukup
    dijumlahkan di satu ekspresi.

    x/y wajib ditulis eksplisit: bawaan zoompan adalah 0,0 - artinya zoom
    menempel di pojok kiri-atas, bukan ke tengah frame.
    """
    bagian = []
    z_punch = build_zoom_expression(punch_moments, style)
    if z_punch != "1":
        bagian.append(z_punch[2:])            # buang awalan "1+"
    z_shot = build_shot_expression(shot_changes, style)
    if z_shot:
        bagian.append(z_shot)

    if not bagian:
        return ""

    z = "1+" + "+".join(bagian)
    return (f"[{in_label}]zoompan=z='{z}':d=1:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"s={style.width}x{style.height}:fps={style.fps}[{out_label}]")


def build_punch_stage(moments, style, in_label: str, out_label: str) -> str:
    """Kompatibilitas lama: punch-in saja, tanpa variasi shot."""
    return build_zoom_stage(moments, [], style, in_label, out_label)

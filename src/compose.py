"""
Orkestrasi akhir: gabungkan semua modul (reframe, captions, hook_card) jadi
satu clip jadi, dengan alur persis seperti yang diminta:

    OPENING (hook card menarik)  ->  VIDEO CLIP (word-pop captions)  ->  CLOSING (CTA)

Semua fungsi di sini menerima `StyleOptions` supaya CLI maupun Web UI bisa
memakai pipeline yang SAMA persis, cuma beda cara nyusun opsinya.
"""
from pathlib import Path
from typing import Callable, Optional

import config
from . import (utils, reframe as reframe_mod, captions as captions_mod, hook_card,
               trimmer, color, audio_design, broll, motion, emoji_overlay)
from .style import StyleOptions

ProgressCB = Optional[Callable[[str, float], None]]


def _report(cb: ProgressCB, message: str, fraction: float):
    if cb:
        cb(message, fraction)
    print(f"[compose] {message}")


def cut_segment(source_video: str, start: float, end: float, out_path: str,
                style: StyleOptions = None):
    """Potong bagian [start, end] dari video sumber (re-encode supaya frame-accurate)."""
    utils.run([
        "ffmpeg", "-y", "-i", str(source_video),
        "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
        *utils.encoder_args(style, "intermediate"),
        "-c:a", "aac", "-b:a", "192k",
        str(out_path),
    ])
    return out_path


def build_opening(vertical_clip: str, hook_text: str, out_path: str, style: StyleOptions):
    """Opening = beberapa detik pertama clip + overlay 'hook card' yang bikin penasaran."""
    duration = style.hook_duration_sec
    width = style.width
    stem = str(Path(out_path).with_suffix(""))
    base_path = f"{stem}_base.mp4"
    png_path = f"{stem}_card.png"

    utils.run([
        "ffmpeg", "-y", "-i", str(vertical_clip),
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
        "-c:a", "aac", "-b:a", "192k",
        base_path,
    ])

    if style.hook_style == "label":
        hook_card.render_label_style(
            hook_text, width, png_path,
            label=style.hook_label_text, accent_hex=style.hook_accent_hex,
        )
    else:
        hook_card.render_quote_style(
            hook_text, width, png_path, icon_color_hex=style.hook_accent_hex,
        )
    y_pos = int(style.height * 0.50)

    vf = (
        "[1:v]format=rgba,fade=in:st=0.1:d=0.35:alpha=1[card];"
        f"[0:v][card]overlay=(W-w)/2:{y_pos}:shortest=1:enable='gte(t,0.1)'[outv]"
    )
    utils.run([
        "ffmpeg", "-y", "-i", base_path,
        "-loop", "1", "-r", str(style.fps), "-i", png_path,
        "-filter_complex", vf,
        "-map", "[outv]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
        "-c:a", "aac", "-b:a", "192k",
        "-r", str(style.fps),
        str(out_path),
    ])
    return out_path


def add_closing_card(captioned_clip: str, out_path: str, style: StyleOptions):
    """Perpanjang frame terakhir clip + overlay CTA singkat (mis. 'FOLLOW BUAT PART SELANJUTNYA')."""
    duration = style.closing_duration_sec
    if not style.add_closing or duration <= 0:
        utils.run(["ffmpeg", "-y", "-i", str(captioned_clip), "-c", "copy", str(out_path)])
        return out_path

    info = utils.ffprobe_info(captioned_clip)
    orig_duration = info["duration"]
    width = style.width
    stem = str(Path(out_path).with_suffix(""))
    png_path = f"{stem}_cta.png"
    hook_card.render_cta(style.closing_cta_text, width, png_path, accent_hex=style.closing_accent_hex)

    vf = (
        f"[0:v]tpad=stop_mode=clone:stop_duration={duration:.2f}[vext];"
        "[1:v]format=rgba,fade=in:st=0:d=0.3:alpha=1[card];"
        f"[vext][card]overlay=(W-w)/2:(H-h)*0.78-h/2:shortest=1:enable='gte(t,{orig_duration:.2f})'[outv]"
    )
    utils.run([
        "ffmpeg", "-y", "-i", str(captioned_clip),
        "-loop", "1", "-r", str(style.fps), "-i", png_path,
        "-filter_complex", vf,
        "-map", "[outv]", "-map", "0:a?",
        "-af", f"apad=pad_dur={duration:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
        "-c:a", "aac", "-b:a", "192k",
        "-r", str(style.fps),
        str(out_path),
    ])
    return out_path


def render_hook_card(hook_text: str, out_png: str, style: StyleOptions) -> str:
    """Render PNG kartu hook sesuai gaya yang dipilih."""
    if style.hook_style == "label":
        hook_card.render_label_style(
            hook_text, style.width, out_png,
            label=style.hook_label_text, accent_hex=style.hook_accent_hex,
        )
    else:
        hook_card.render_quote_style(
            hook_text, style.width, out_png, icon_color_hex=style.hook_accent_hex,
        )
    return out_png


def hitung_margin_caption(vertical: str, style: StyleOptions) -> int:
    """Tentukan jarak caption dari bawah supaya tidak menimpa wajah.

    margin_v di ASS diukur dari BAWAH frame. Caption harus berada di bawah dagu
    pembicara tapi tetap di atas area yang tertutup UI platform (TikTok/Reels
    menutupi sekitar 15% bagian bawah).

    Kalau deteksi gagal atau fitur dimatikan, kembalikan nilai manual apa adanya -
    perilaku lama tetap jadi jaring pengaman.
    """
    default = int(style.caption_margin_v)
    if not getattr(style, "caption_auto_position", True):
        return default

    try:
        rasio = reframe_mod.sample_face_bottom(vertical, sample_every=2.0)
    except Exception as exc:                        # noqa: BLE001
        print(f"[compose] deteksi posisi wajah gagal ({exc}) - pakai margin manual")
        return default

    if not rasio:
        return default

    # ambil persentil ~75 supaya caption aman untuk MAYORITAS frame, tidak
    # tergeser jauh oleh satu frame yang wajahnya kebetulan sangat rendah
    urut = sorted(rasio)
    p75 = urut[min(len(urut) - 1, int(len(urut) * 0.75))]

    jarak = int(getattr(style, "caption_min_gap_px", 60))
    y_caption = int(style.height * p75) + jarak      # dari ATAS
    margin = style.height - y_caption                # ubah ke jarak dari BAWAH

    # Jaga di dalam batas wajar: jangan masuk area UI platform (bawah ~15%),
    # dan jangan naik terlalu tinggi sampai menempel wajah lagi.
    minimum = int(style.height * 0.16)
    maksimum = int(style.height * 0.62)
    margin = max(minimum, min(maksimum, margin))

    if abs(margin - default) > 20:
        print(f"[compose] caption digeser otomatis: margin {default} -> {margin} px "
              f"(dagu di ~{p75:.0%} tinggi frame)")
    return margin


def ekstrak_still_pembuka(sumber: str, out_png: str, style: StyleOptions) -> str:
    """Ambil satu frame dari AWAL video untuk dipakai di closing loop-back.

    Diambil pada detik 0,5 (bukan 0,0) karena frame paling awal sering gelap
    akibat fade-in encoder.
    """
    utils.run([
        "ffmpeg", "-y", "-ss", "0.5", "-i", str(sumber),
        "-frames:v", "1",
        "-vf", f"scale={style.width}:{style.height}:force_original_aspect_ratio=increase,"
               f"crop={style.width}:{style.height}",
        str(out_png),
    ])
    return out_png


def build_final_video_stages(style: StyleOptions, ass_path: str, orig_duration: float,
                             card_idx: int, broll_idx=None, cta_idx=None,
                             punch_moments=None, loop_idx=None,
                             shot_changes=None, emoji_cues=None, emoji_idxs=None,
                             caption_margin_v: int = None) -> list:
    """Tahapan video untuk pass terakhir, sebagai daftar string bernama.

    URUTAN DISENGAJA dan penting:
      tpad  -> perpanjang frame beku LEBIH DULU, supaya caption tidak ikut
               ter-clone dan membeku di layar
      broll -> ditumpuk full-bleed selama t < hook_duration
      ass   -> caption dibakar DI ATAS b-roll (persis video referensi: caption
               tetap berjalan di atas footage opening)
      emoji -> emoji berwarna di atas caption, tapi DI BAWAH kartu hook. Cue-nya
               toh selalu jatuh setelah hook_duration, jadi keduanya tidak pernah
               tampil bersamaan - urutan ini cuma jaring pengaman.
      card  -> kartu hook di atas caption
      cta   -> paling akhir supaya selalu di lapisan teratas

    punch-in disisipkan PALING AWAL (sebelum caption & kartu) supaya teks dan
    kartu TIDAK ikut ter-zoom. Kalau ikut, efeknya langsung terlihat murahan.
    """
    W, H = style.width, style.height
    hook = float(style.hook_duration_sec)
    closing = float(style.closing_duration_sec) if style.add_closing else 0.0

    stages = []
    cur = "0:v"

    if closing > 0:
        stages.append(f"[{cur}]tpad=stop_mode=clone:stop_duration={closing:.2f}[vpad]")
        cur = "vpad"

    tahap = motion.build_zoom_stage(punch_moments or [], shot_changes or [],
                                    style, cur, "vzoom")
    if tahap:
        stages.append(tahap)
        cur = "vzoom"

    if broll_idx is not None:
        stages.append(
            f"[{broll_idx}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},setsar=1,fps={style.fps}[bro]"
        )
        # eof_action=pass: kalau b-roll lebih pendek dari hook, sisa waktu memakai
        # video utama, bukan membekukan frame terakhir b-roll.
        stages.append(
            f"[{cur}][bro]overlay=0:0:enable='lt(t,{hook:.2f})':"
            f"eof_action=pass:shortest=0[vbro]"
        )
        cur = "vbro"

    stages.append(f"[{cur}]ass={utils.ffmpeg_escape_path(ass_path)}"
                  + (f":fontsdir={utils.ffmpeg_escape_path(fd)}"
                     if (fd := captions_mod.available_font_dir()) else "")
                  + "[vcap]")
    cur = "vcap"

    tahap_emoji = emoji_overlay.build_stages(
        emoji_cues or [], emoji_idxs or [], style,
        caption_margin_v if caption_margin_v is not None else style.caption_margin_v,
        cur, "vemoji",
    )
    if tahap_emoji:
        stages += tahap_emoji
        cur = "vemoji"

    fade_out_at = max(0.1, hook - 0.4)
    stages.append(
        f"[{card_idx}:v]format=rgba,"
        f"fade=in:st=0.15:d=0.35:alpha=1,"
        f"fade=out:st={fade_out_at:.2f}:d=0.4:alpha=1[card]"
    )
    y_pos = int(H * style.hook_card_y_ratio)
    stages.append(
        f"[{cur}][card]overlay=(W-w)/2:{y_pos}:enable='lt(t,{hook:.2f})':shortest=0[vcard]"
    )
    cur = "vcard"

    # --- closing loop-back ---
    # Alih-alih membekukan frame TERAKHIR (yang biasanya wajah setengah bicara,
    # terlihat seperti video macet), tampilkan kembali visual PEMBUKA. Penonton
    # melihat awal video lagi sehingga terasa mengulang - trik rewatch yang
    # dipakai akun-akun besar.
    if loop_idx is not None:
        gelap = float(getattr(style, "closing_darken", 0.12))
        stages.append(
            f"[{loop_idx}:v]scale={W}:{H},setsar=1,"
            f"eq=brightness=-{gelap:.2f}:saturation=0.9,"
            f"format=rgba,fade=in:st=0:d=0.25:alpha=1[loopstill]"
        )
        stages.append(
            f"[{cur}][loopstill]overlay=0:0:"
            f"enable='gte(t,{orig_duration:.2f})':shortest=0[vloop]"
        )
        cur = "vloop"

    if cta_idx is not None:
        stages.append(f"[{cta_idx}:v]format=rgba,fade=in:st=0:d=0.3:alpha=1[cta]")
        stages.append(
            # 0.72, bukan 0.78: UI TikTok/Reels menutupi sekitar 15% bagian
            # bawah layar, dan CTA di 0.78 berisiko tertutup tombol platform.
            f"[{cur}][cta]overlay=(W-w)/2:(H-h)*0.72-h/2:"
            f"enable='gte(t,{orig_duration:.2f})':shortest=0[vcta]"
        )
        cur = "vcta"

    stages.append(f"[{cur}]null[outv]")
    return stages


def concat_parts(parts: list, out_path: str, fps: int = None):
    fps = fps or config.OUTPUT_FPS
    inputs = []
    filter_bits = []
    for i, p in enumerate(parts):
        inputs += ["-i", str(p)]
        filter_bits.append(f"[{i}:v][{i}:a]")
    filter_complex = "".join(filter_bits) + f"concat=n={len(parts)}:v=1:a=1[outv][outa]"
    utils.run([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
        "-c:a", "aac", "-b:a", "192k",
        "-r", str(fps),
        str(out_path),
    ])
    return out_path


def _render_final_single_pass(vertical: str, ass_path: str, card_png: str,
                              cta_png, broll_file, words_local, out_path: str,
                              style: StyleOptions, highlight=None, llm_cfg=None,
                              loop_png=None, emoji_cues=None,
                              caption_margin_v: int = None, varian: int = 0) -> str:
    """Pass render terakhir: SATU filter_complex, SATU encode.

    Menggantikan 4 pass lama (burn caption, closing, opening base, concat).
    """
    info = utils.ffprobe_info(vertical)
    orig_duration = info["duration"]
    closing = float(style.closing_duration_sec) if style.add_closing else 0.0
    total_duration = orig_duration + closing

    # ---- daftar input; urutan menentukan indeks yang dipakai di graph ----
    inputs = ["-i", str(vertical)]
    idx = 1

    inputs += ["-loop", "1", "-r", str(style.fps), "-i", str(card_png)]
    card_idx = idx
    idx += 1

    broll_idx = None
    if broll_file:
        inputs += ["-i", str(broll_file)]
        broll_idx = idx
        idx += 1

    cta_idx = None
    if cta_png:
        inputs += ["-loop", "1", "-r", str(style.fps), "-i", str(cta_png)]
        cta_idx = idx
        idx += 1

    loop_idx = None
    if loop_png and Path(loop_png).is_file():
        inputs += ["-loop", "1", "-r", str(style.fps), "-i", str(loop_png)]
        loop_idx = idx
        idx += 1

    emoji_cues = list(emoji_cues or [])
    emoji_inputs, emoji_idxs, idx = emoji_overlay.build_inputs(emoji_cues, style, idx)
    inputs += emoji_inputs

    # Kata kunci pilihan LLM jadi sumber BERSAMA untuk cue SFX penekanan dan
    # punch-in, sehingga bunyi dan zoom jatuh di kata yang sama. Sudah tersedia
    # di sini: process_highlight mengisinya ke highlight sebelum memanggil fungsi ini.
    kata_kunci = list(getattr(highlight, "keywords", []) or [])

    # ---- audio: BGM + SFX ----
    cues = audio_design.build_sfx_cues(style, total_duration,
                                       float(style.hook_duration_sec), words_local,
                                       keywords=kata_kunci, varian=varian)
    # resolve_bgm menangani mode pustaka maupun generate per-klip ElevenLabs
    # (termasuk cache dan fallback). pick_bgm dipanggil di dalamnya.
    bgm_path = (audio_design.resolve_bgm(style, highlight, llm_cfg, varian=varian)
                if style.bgm_enabled else None)
    audio_inputs, bgm_idx, sfx_idxs = audio_design.build_inputs(
        style, cues, bgm_path=bgm_path, start_idx=idx,
    )
    inputs += audio_inputs
    if cues:
        print("[compose] SFX di detik: "
              + ", ".join(f"{c.at:.1f}({c.label})" for c in cues))

    # ---- rakit graph ----
    punch_moments = motion.pick_punch_moments(
        words_local, orig_duration, style, float(style.hook_duration_sec),
        keywords=kata_kunci,
    )
    if punch_moments:
        print(f"[compose] punch-in di detik: "
              f"{', '.join(f'{t:.1f}' for t in punch_moments)}")

    shot_changes = motion.pick_shot_changes(
        words_local, orig_duration, style, float(style.hook_duration_sec),
    )
    if shot_changes:
        print("[compose] variasi shot: "
              + ", ".join(f"{t:.1f}s->{'ketat' if lv else 'lebar'}"
                          for t, lv in shot_changes))

    stages = build_final_video_stages(style, ass_path, orig_duration,
                                      card_idx, broll_idx, cta_idx,
                                      punch_moments=punch_moments,
                                      loop_idx=loop_idx,
                                      shot_changes=shot_changes,
                                      emoji_cues=emoji_cues,
                                      emoji_idxs=emoji_idxs,
                                      caption_margin_v=caption_margin_v)

    speech_label = "0:a"
    if closing > 0:
        # audio harus ikut diperpanjang sepanjang freeze-frame closing
        stages.append(f"[0:a]apad=pad_dur={closing:.2f}[spad]")
        speech_label = "spad"

    audio_frag, audio_label = audio_design.build_audio_graph(
        style, total_duration, cues, speech_label=speech_label,
        bgm_input_idx=bgm_idx, sfx_input_idxs=sfx_idxs,
    )
    if audio_frag:
        stages.append(audio_frag)
        map_audio = audio_label
    elif speech_label != "0:a":
        map_audio = f"[{speech_label}]"
    else:
        map_audio = "0:a?"

    filter_complex = ";".join(stages)

    utils.run([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", map_audio,
        *utils.encoder_args(style, "final"),
        "-c:a", "aac", "-b:a", "192k",
        "-r", str(style.fps),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-t", f"{total_duration:.3f}",
        str(out_path),
    ])
    return out_path


def nama_file_final(index: int, judul: str, ext: str = ".mp4") -> str:
    """Nama file akhir yang enak dibaca manusia: `clip01 - Judul Topik.mp4`.

    utils.sanitize_filename sudah menangani karakter terlarang Windows dan
    memotong panjang, jadi judul dari LLM aman dipakai apa adanya.
    """
    # Buang tanda baca di UJUNG judul sebelum sanitasi. Kalau tidak, "?" dan "!"
    # diubah sanitize_filename jadi "_" dan menyisakan garis bawah menggantung
    # seperti "Dibilang Strategi_.mp4" atau "Ngadu ke Siapa_!.mp4".
    mentah = (judul or "").strip().rstrip("?!.,:;-— ").strip()
    bersih = utils.sanitize_filename(mentah, max_len=70).rstrip("_. ").strip()
    # sanitize_filename mengembalikan "file" kalau hasilnya kosong - itu nama
    # generik yang tidak informatif, lebih baik pakai nomor klip saja.
    if bersih.lower() == "file":
        bersih = ""
    if not bersih:
        return f"clip{index:02d}{ext}"
    return f"clip{index:02d} - {bersih}{ext}"


# Pola file antara yang boleh dihapus setelah render sukses. Sengaja ditulis
# eksplisit (bukan "hapus semua kecuali final") supaya file lain milik user yang
# kebetulan ada di folder itu tidak ikut terhapus.
POLA_ANTARA = (
    "{tag}_00_raw.mp4", "{tag}_00b_trimmed.mp4", "{tag}_01_vertical.mp4",
    "{tag}_captions.ass", "{tag}_02_captioned.mp4", "{tag}_03_with_closing.mp4",
    "{tag}_03_with_closing_cta.png", "{tag}_04_opening.mp4",
    "{tag}_04_opening_base.mp4", "{tag}_04_opening_card.png",
    "{tag}_card.png", "{tag}_cta.png", "{tag}_loop.png",
    "{tag}_broll.mp4", "{tag}_broll_src.mp4",
)

# Pola yang jumlahnya tidak tetap - dicocokkan dengan glob, bukan nama persis.
# Jumlah PNG emoji bergantung berapa cue yang benar-benar jadi (0 sampai
# caption_emoji_max), jadi tidak bisa didaftar satu per satu di atas.
GLOB_ANTARA = ("{tag}_emoji*.png",)

UKURAN_FINAL_MINIMUM = 50_000      # byte; di bawah ini render dianggap tidak wajar


def bersihkan_file_antara(work_dir, tag: str, final_path, keep: bool = False) -> int:
    """Hapus bahan editing setelah file final benar-benar jadi.

    PENGAMAN: penghapusan hanya jalan kalau file final ada DAN ukurannya wajar.
    Kalau render gagal di tengah, bahan sengaja ditinggal supaya bisa diperiksa.
    Return jumlah file yang dihapus.
    """
    if keep:
        return 0

    fp = Path(final_path)
    if not fp.is_file() or fp.stat().st_size < UKURAN_FINAL_MINIMUM:
        print(f"[compose] ({tag}) file final belum wajar - bahan editing TIDAK dihapus")
        return 0

    work_dir = Path(work_dir)
    n = 0

    def hapus(f: Path):
        nonlocal n
        try:
            f.unlink()
            n += 1
        except OSError as exc:
            print(f"[compose] ({tag}) gagal hapus {f.name}: {exc}")

    for pola in POLA_ANTARA:
        f = work_dir / pola.format(tag=tag)
        if f.is_file():
            hapus(f)
    for pola in GLOB_ANTARA:
        for f in sorted(work_dir.glob(pola.format(tag=tag))):
            if f.is_file():
                hapus(f)
    return n


def process_highlight(source_video: str, transcript, highlight, work_dir: str,
                       index: int, style: StyleOptions = None,
                       progress_cb: ProgressCB = None,
                       llm_cfg=None, pexels_api_key: str = "",
                       keep_intermediates: bool = False) -> dict:
    """
    Pipeline lengkap untuk 1 highlight terpilih -> hasil 1 file clip siap upload.
    `style` : StyleOptions - semua kustomisasi visual (default StyleOptions() kalau None)
    `progress_cb(message, fraction)` : dipanggil tiap tahap selesai, fraction 0..1
                                        (dipakai Web UI untuk update progress bar)
    Return dict berisi path final + metadata (judul, caption, hashtag).
    """
    style = style or StyleOptions()
    work_dir = utils.ensure_dir(work_dir)
    tag = f"clip{index:02d}"

    # Pertahanan berlapis: highlight sependek ini hampir pasti akibat timestamp
    # yang salah, bukan pilihan editorial. Lebih baik gagal jelas di sini daripada
    # menghasilkan klip 1 detik seperti bug _snap_to_words yang lama.
    seg_duration = highlight.end - highlight.start
    if seg_duration < 3.0:
        raise ValueError(
            f"({tag}) durasi highlight cuma {seg_duration:.2f}s "
            f"({highlight.start:.2f} - {highlight.end:.2f}). Terlalu pendek untuk "
            f"dirender - kemungkinan timestamp dari LLM tidak valid."
        )

    raw_cut = work_dir / f"{tag}_00_raw.mp4"
    trimmed_cut = work_dir / f"{tag}_00b_trimmed.mp4"
    vertical = work_dir / f"{tag}_01_vertical.mp4"
    ass_path = work_dir / f"{tag}_captions.ass"
    captioned = work_dir / f"{tag}_02_captioned.mp4"
    with_closing = work_dir / f"{tag}_03_with_closing.mp4"
    opening = work_dir / f"{tag}_04_opening.mp4"
    final_out = work_dir / nama_file_final(index, highlight.title)

    card_png = work_dir / f"{tag}_card.png"
    cta_png = work_dir / f"{tag}_cta.png"
    broll_path = work_dir / f"{tag}_broll.mp4"

    # Kata dikonversi ke waktu CLIP-LOCAL (0-based, relatif awal clip) dari sini,
    # supaya konsisten dipakai baik lewat jalur trimmer maupun langsung ke caption.
    from .transcribe import Word as _Word
    words_local = [
        _Word(text=w.text, start=w.start - highlight.start, end=w.end - highlight.start)
        for w in transcript.words_between(highlight.start, highlight.end)
    ]

    grade = color.grade_chain(style.color_grade, style.color_grade_intensity,
                              style.color_lut_path)
    trimming = style.remove_filler_words or style.trim_silence
    can_seek = style.reframe_mode in reframe_mod.SEEK_CAPABLE_MODES

    # ---- PASS 1: potong + reframe + grade -------------------------------------
    # Kalau tidak ada trimming dan mode reframe-nya bisa seek sendiri, pass
    # `cut_segment` dilewati sepenuhnya - reframe langsung memotong lewat -ss/-t.
    if trimming or not can_seek:
        _report(progress_cb, f"({tag}) cutting segment {highlight.start:.1f}s - {highlight.end:.1f}s ...", 0.05)
        cut_segment(source_video, highlight.start, highlight.end, raw_cut, style)

        source_for_reframe, ss, to = raw_cut, None, None
        if trimming:
            _report(progress_cb, f"({tag}) removing filler words / long pauses ...", 0.15)
            cuts = trimmer.find_cuts(words_local, style)
            if cuts:
                _, words_local = trimmer.apply_cuts(str(raw_cut), words_local, cuts, str(trimmed_cut))
                source_for_reframe = trimmed_cut
                total_cut = sum(e - s for s, e in cuts)
                print(f"[compose] ({tag}) terpotong {total_cut:.2f}s dari filler/silence")
    else:
        source_for_reframe = source_video
        ss, to = highlight.start, highlight.end

    _report(progress_cb, f"({tag}) reframing to 9:16 (mode={style.reframe_mode}) ...", 0.30)
    reframe_mod.reframe(str(source_for_reframe), str(vertical), mode=style.reframe_mode,
                        width=style.width, height=style.height,
                        grade=grade, ss=ss, to=to, style=style)

    # ---- aset overlay ---------------------------------------------------------
    _report(progress_cb, f"({tag}) preparing hook card and b-roll ...", 0.50)
    render_hook_card(highlight.hook_caption, str(card_png), style)
    if style.add_closing and style.closing_duration_sec > 0:
        hook_card.render_cta(style.closing_cta_text, style.width, str(cta_png),
                             accent_hex=style.closing_accent_hex)

    broll_file = None
    if style.broll_provider and style.broll_provider != "off":
        try:
            broll_file = broll.get_broll_for_highlight(
                highlight, str(broll_path), style, llm_cfg=llm_cfg,
                pexels_api_key=pexels_api_key, progress_cb=progress_cb,
            )
        except Exception as exc:                    # noqa: BLE001
            print(f"[compose] ({tag}) b-roll dilewati: {type(exc).__name__}: {exc}")

    # Still untuk closing loop-back. Sumbernya harus SAMA dengan yang dilihat
    # penonton di detik pertama: b-roll kalau dipakai, kalau tidak frame awal
    # klip. Salah sumber = ilusi mengulangnya tidak terjadi.
    loop_png = None
    if (style.add_closing and style.closing_duration_sec > 0
            and getattr(style, "closing_style", "loopback") == "loopback"):
        try:
            loop_png = str(work_dir / f"{tag}_loop.png")
            ekstrak_still_pembuka(broll_file or str(vertical), loop_png, style)
        except Exception as exc:                    # noqa: BLE001
            print(f"[compose] ({tag}) still loop-back gagal ({exc}) - pakai freeze biasa")
            loop_png = None

    # Kata kunci (diwarnai di caption) DAN emoji (di-overlay besar) datang dari
    # SATU panggilan LLM - keduanya menilai hal yang sama: kata mana di klip ini
    # yang paling berdampak. Di-cache di objek highlight supaya render ulang klip
    # yang sama tidak memanggil LLM lagi.
    kata_kunci = list(getattr(highlight, "keywords", []) or [])
    pasangan_emoji = list(getattr(highlight, "emoji_cues", []) or [])
    butuh_llm = (style.caption_keyword_color and not kata_kunci) or \
                (style.caption_auto_emoji and not pasangan_emoji)
    if butuh_llm and llm_cfg is not None:
        from .highlight_finder import pilih_kata_kunci_dan_emoji
        kata_baru, emoji_baru = pilih_kata_kunci_dan_emoji(
            transcript, highlight, llm_cfg,
            maks_emoji=int(getattr(style, "caption_emoji_max", 3)),
        )
        kata_kunci = kata_kunci or kata_baru
        pasangan_emoji = pasangan_emoji or emoji_baru
        try:
            highlight.keywords = kata_kunci
            highlight.emoji_cues = pasangan_emoji
        except Exception:                            # noqa: BLE001
            pass
        if kata_kunci:
            print(f"[compose] ({tag}) kata kunci diwarnai: {kata_kunci}")

    # Kamus regex hanya jadi cadangan. Ia mengenali segelintir kata saja, jadi
    # kalau dipakai sebagai sumber utama banyak klip tidak dapat emoji sama sekali.
    if style.caption_auto_emoji and not pasangan_emoji:
        pasangan_emoji = captions_mod.emoji_fallback_pairs(
            words_local, maks=int(getattr(style, "caption_emoji_max", 3)))

    margin_caption = hitung_margin_caption(str(vertical), style)

    _report(progress_cb, f"({tag}) generating per-word captions ...", 0.60)
    captions_mod.build_ass(
        words_local, str(ass_path), clip_start_offset=0.0,
        width=style.width, height=style.height,
        words_per_group=style.caption_words_per_group,
        font=style.caption_font, font_size=style.caption_font_size,
        color_primary=utils.hex_to_ass_color(style.caption_color_primary_hex),
        color_emphasis=utils.hex_to_ass_color(style.caption_color_emphasis_hex),
        color_outline=utils.hex_to_ass_color(style.caption_outline_hex),
        margin_v=margin_caption,
        auto_emoji=style.caption_auto_emoji,
        keywords=kata_kunci,
        color_keyword=utils.hex_to_ass_color(style.caption_keyword_hex),
    )

    # Emoji berwarna: dirender jadi PNG di sini (butuh work_dir & tag), lalu
    # di-overlay di pass render terakhir. Gagal apa pun -> daftar kosong, dan
    # render berjalan tanpa emoji.
    emoji_siap = []
    if style.caption_auto_emoji and pasangan_emoji:
        try:
            durasi_klip = utils.ffprobe_info(str(vertical))["duration"]
            emoji_siap = emoji_overlay.siapkan(
                emoji_overlay.build_cues(words_local, pasangan_emoji, style,
                                         float(style.hook_duration_sec), durasi_klip),
                work_dir, tag, style,
            )
        except Exception as exc:                     # noqa: BLE001
            print(f"[compose] ({tag}) emoji dilewati: {type(exc).__name__}: {exc}")

    if not style.debug_single_pass or style.opening_mode == "prepend":
        # Jalur lama per-langkah: lebih banyak encode, tapi tiap tahap menghasilkan
        # file yang bisa diperiksa satu per satu saat filter graph gabungan bermasalah.
        _report(progress_cb, f"({tag}) [debug] burning captions ...", 0.65)
        captions_mod.burn_captions(str(vertical), str(ass_path), str(captioned))
        _report(progress_cb, f"({tag}) [debug] closing card ...", 0.78)
        add_closing_card(str(captioned), str(with_closing), style)
        body = with_closing if style.add_closing else captioned
        _report(progress_cb, f"({tag}) [debug] opening hook ...", 0.90)
        build_opening(str(vertical), highlight.hook_caption, str(opening), style)
        _report(progress_cb, f"({tag}) [debug] joining ...", 0.96)
        concat_parts([opening, body], final_out, fps=style.fps)
    else:
        # ---- PASS 2: caption + b-roll + kartu + closing + audio dalam SATU encode
        _report(progress_cb, f"({tag}) final render (captions + hook + audio) ...", 0.70)
        _render_final_single_pass(
            vertical=str(vertical), ass_path=str(ass_path), card_png=str(card_png),
            cta_png=str(cta_png) if (style.add_closing and style.closing_duration_sec > 0) else None,
            broll_file=broll_file, words_local=words_local,
            out_path=str(final_out), style=style,
            highlight=highlight, llm_cfg=llm_cfg, loop_png=loop_png,
            emoji_cues=emoji_siap, caption_margin_v=margin_caption, varian=index,
        )

    dihapus = bersihkan_file_antara(work_dir, tag, final_out, keep=keep_intermediates)
    if dihapus:
        print(f"[compose] ({tag}) {dihapus} file bahan editing dihapus")

    _report(progress_cb, f"({tag}) done!", 1.0)
    return {
        "file": str(final_out),
        "title": highlight.title,
        "start": highlight.start,
        "end": highlight.end,
        "duration": highlight.end - highlight.start,
        "hook_caption": highlight.hook_caption,
        "virality_score": highlight.virality_score,
        "suggested_caption": highlight.suggested_caption,
        "suggested_hashtags": highlight.suggested_hashtags,
    }

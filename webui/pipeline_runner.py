"""
Wrapper tipis di atas src/* supaya Web UI (dan CLI) pakai pipeline yang PERSIS SAMA.
Juga berisi helper "live preview" yang cepat (render 1 frame/gambar saja, bukan
render video penuh) supaya user bisa lihat efek kustomisasi secara instan.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from src import utils, transcribe as transcribe_mod, highlight_finder as hf_mod  # noqa: E402
from src import compose as compose_mod, hook_card, captions as captions_mod  # noqa: E402
from src import llm_client, downloader as downloader_mod, trimmer  # noqa: E402
from src import color as color_mod, broll as broll_mod  # noqa: E402
from src import gemini_video, emoji_overlay  # noqa: E402
from src.style import StyleOptions  # noqa: E402


# ---------------------------------------------------------------------------
# Pipeline utama (dipanggil dari tombol "Transkripsi" / "Cari Highlight" / "Render")
# ---------------------------------------------------------------------------

def run_transcription(video_path, model_size, device, language, cache_json, progress_cb=None):
    return transcribe_mod.transcribe_video(
        video_path, cache_json=cache_json, model_size=model_size,
        device=device, language=language, progress_cb=progress_cb,
    )


def run_download_youtube(url, out_dir, progress_cb=None, cookiefile=None, style=None):
    # cookiefile diteruskan eksplisit: tanpa itu YouTube sering hanya memberi 360p
    # lewat client cadangan (lihat downloader.PLAYER_CLIENT_CHAIN).
    return downloader_mod.download_youtube(
        url, out_dir, progress_cb=progress_cb, cookiefile=cookiefile or None,
        abort_on_low_res=bool(getattr(style, "abort_on_low_res", False)),
        min_height=int(getattr(style, "min_source_height", 720)),
    )


def run_highlight_search(transcript, num_clips, min_score, llm_cfg: llm_client.LLMConfig,
                          custom_prompt=None, progress_cb=None, style=None):
    return hf_mod.find_highlights(
        transcript, num_clips=num_clips, min_score=min_score,
        llm_cfg=llm_cfg, custom_prompt=custom_prompt, progress_cb=progress_cb,
        style=style,
    )


def run_highlight_from_youtube(url, transcript, num_clips, min_score, style,
                               custom_prompt=None, api_key="", progress_cb=None,
                               llm_cfg=None):
    """Cari highlight dengan cara Gemini MENONTON video, bukan membaca transkrip.

    Transkrip tetap diperlukan sesudahnya: timestamp dari Gemini di-snap ke batas
    kata memakai transkrip itu, dan caption per-kata juga bersandar padanya.
    """
    # Model kosong = biar gemini_video memilih dari daftar yang benar-benar ada
    # di key ini. Menyodorkan konstanta di sini akan mengembalikan masalah lama:
    # nama model yang sudah ditarik Google tetap dipakai lalu gagal 404.
    items = gemini_video.find_highlights_from_url(
        url, num_clips=num_clips, custom_prompt=custom_prompt,
        api_key=api_key, model=getattr(style, "gemini_video_model", "") or "",
        progress_cb=progress_cb,
    )
    # llm_cfg diteruskan supaya pass refine batas & penulisan ulang hook ikut
    # jalan di mode ini. Tanpa itu, mode Gemini-video melewatkan penyempurnaan
    # yang justru paling dibutuhkannya.
    return hf_mod.highlights_dari_items(transcript, items, num_clips=num_clips,
                                        min_score=min_score, style=style,
                                        llm_cfg=llm_cfg, progress_cb=progress_cb)


def render_clip(source_video, transcript, highlight, work_dir, index, style: StyleOptions,
                progress_cb=None, llm_cfg=None, pexels_api_key=""):
    return compose_mod.process_highlight(
        source_video, transcript, highlight, work_dir=work_dir, index=index,
        style=style, progress_cb=progress_cb,
        llm_cfg=llm_cfg, pexels_api_key=pexels_api_key,
    )


# ---------------------------------------------------------------------------
# Mode Auto: satu tombol, link -> clip jadi
# ---------------------------------------------------------------------------

def _scaled_cb(progress_cb, lo: float, hi: float, prefix: str = ""):
    """Petakan progres 0..1 sebuah sub-tahap ke pita [lo, hi] progres global."""
    if not progress_cb:
        return None

    def cb(msg, frac=0.0):
        frac = min(max(float(frac or 0.0), 0.0), 1.0)
        progress_cb(f"{prefix}{msg}" if prefix else msg, lo + (hi - lo) * frac)

    return cb


def run_auto(source: str, num_clips: int, min_score: int, llm_cfg, style: StyleOptions,
             whisper_opts: dict, custom_prompt: str = None, pexels_api_key: str = "",
             cookiefile: str = "", out_dir: str = None, gemini_api_key: str = "",
             progress_cb=None) -> list:
    """Rantai lengkap: (download) -> transkrip -> cari highlight -> render semua.

    Sekadar penjahit di atas fungsi-fungsi di atas - TIDAK ada logika pipeline baru
    di sini, supaya mode Auto dan mode manual tidak pernah berbeda perilaku.
    """
    base_dir = out_dir or str(config.OUTPUT_DIR)

    # 1. sumber video
    if downloader_mod.is_youtube_url(source):
        video_path = run_download_youtube(
            source, str(config.TEMP_DIR),
            progress_cb=_scaled_cb(progress_cb, 0.0, 0.12), cookiefile=cookiefile,
            style=style,
        )
        judul_sumber = downloader_mod.JUDUL_TERAKHIR or Path(video_path).stem
    else:
        video_path = source
        if not Path(video_path).is_file():
            raise FileNotFoundError(f"No such file: {video_path}")
        judul_sumber = Path(video_path).stem
        if progress_cb:
            progress_cb("using the local file", 0.12)

    # Subfolder per judul - helper yang SAMA dipakai CLI, jadi hasilnya konsisten.
    out_dir = str(utils.folder_output_untuk(judul_sumber, base_dir))
    print(f"[auto] folder output: {out_dir}")

    # 2. transkrip (pakai cache kalau ada)
    cache_json = str(config.TEMP_DIR / f"{Path(video_path).stem}_transcript.json")
    transcript = run_transcription(
        video_path,
        model_size=whisper_opts.get("model_size"), device=whisper_opts.get("device"),
        language=whisper_opts.get("language"), cache_json=cache_json,
        progress_cb=_scaled_cb(progress_cb, 0.12, 0.55),
    )

    # 3. cari highlight - dua sumber, hasil akhirnya sama-sama objek Highlight
    pakai_gemini_video = (
        getattr(style, "highlight_source", "transcript") == "gemini_video"
        and downloader_mod.is_youtube_url(source)
        and gemini_video.is_available(gemini_api_key)
    )
    if pakai_gemini_video:
        highlights = run_highlight_from_youtube(
            source, transcript, num_clips=num_clips, min_score=min_score,
            style=style, custom_prompt=custom_prompt, api_key=gemini_api_key,
            progress_cb=_scaled_cb(progress_cb, 0.55, 0.68), llm_cfg=llm_cfg,
        )
    else:
        highlights = run_highlight_search(
            transcript, num_clips=num_clips, min_score=min_score, llm_cfg=llm_cfg,
            custom_prompt=custom_prompt, style=style,
            progress_cb=_scaled_cb(progress_cb, 0.55, 0.68),
        )
    if not highlights:
        raise RuntimeError("AI tidak menemukan highlight yang memenuhi syarat. "
                           "Coba turunkan skor minimum atau ubah fokus topik.")

    # 4. render semua
    results = []
    span = 1.0 - 0.68
    for i, h in enumerate(highlights, 1):
        lo = 0.68 + span * (i - 1) / len(highlights)
        hi = 0.68 + span * i / len(highlights)
        try:
            results.append(render_clip(
                video_path, transcript, h, out_dir, i, style,
                progress_cb=_scaled_cb(progress_cb, lo, hi, prefix=f"clip {i}/{len(highlights)}: "),
                llm_cfg=llm_cfg, pexels_api_key=pexels_api_key,
            ))
        except Exception as exc:                     # noqa: BLE001
            # satu clip gagal tidak boleh membatalkan sisanya
            print(f"[auto] clip {i} gagal: {type(exc).__name__}: {exc}")
            if progress_cb:
                progress_cb(f"clip {i} failed: {exc}", hi)

    with open(Path(out_dir) / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    if progress_cb:
        progress_cb(f"done - {len(results)} clips", 1.0)
    return results


def check_assets() -> dict:
    """Status aset (font/sfx/musik) untuk ditampilkan di UI."""
    try:
        import setup_assets
        return setup_assets.verify_assets()
    except Exception as exc:                         # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}",
                "fonts": [], "sfx": [], "music": [], "luts": [],
                "fonts_ok": False, "sfx_ok": False, "music_ok": False}


def preview_grade(video_path: str, preset_key: str, intensity: float = 1.0) -> str:
    """Preview grading pada SATU frame - selesai <1 detik, bukan encode video."""
    frame = str(config.TEMP_DIR / "preview_grade_frame.jpg")
    _extract_middle_frame(video_path, frame, PREVIEW_W, PREVIEW_H)
    out_png = str(config.TEMP_DIR / f"preview_grade_{preset_key}.png")
    chain = color_mod.grade_chain(preset_key, intensity)
    utils.run(["ffmpeg", "-y", "-i", frame, "-vf", chain or "null",
               "-frames:v", "1", out_png])
    return out_png


def preview_broll_candidates(highlight, style: StyleOptions, llm_cfg=None,
                             pexels_api_key: str = "", cookiefile: str = "") -> list:
    """Cari kandidat b-roll TANPA mengunduh - untuk ditampilkan di UI."""
    queries = broll_mod.generate_broll_queries(highlight, llm_cfg=llm_cfg, style=style)
    out = []
    for q in queries:
        try:
            out += broll_mod.search(q, style, pexels_api_key=pexels_api_key,
                                    cookiefile=cookiefile or None)
        except Exception as exc:                     # noqa: BLE001
            print(f"[preview_broll] '{q}' gagal: {exc}")
    return out[:12]


# ---------------------------------------------------------------------------
# Live preview - semuanya dirancang supaya SELESAI DALAM <1-2 DETIK,
# karena cuma proses 1 gambar, bukan encode video penuh.
# ---------------------------------------------------------------------------

PREVIEW_W, PREVIEW_H = 360, 640  # skala kecil supaya preview cepat


def preview_hook_card(style: StyleOptions, sample_text: str = None) -> str:
    sample_text = sample_text or "CONTOH HOOK CAPTION YANG BIKIN PENASARAN?!"
    out_png = str(config.TEMP_DIR / "preview_hook.png")
    if style.hook_style == "label":
        hook_card.render_label_style(
            sample_text, 720, out_png,
            label=style.hook_label_text, accent_hex=style.hook_accent_hex,
        )
    else:
        hook_card.render_quote_style(
            sample_text, 720, out_png, icon_color_hex=style.hook_accent_hex,
        )
    return out_png


def preview_cta_card(style: StyleOptions) -> str:
    out_png = str(config.TEMP_DIR / "preview_cta.png")
    hook_card.render_cta(
        style.closing_cta_text or "CONTOH CTA", 720, out_png,
        accent_hex=style.closing_accent_hex,
    )
    return out_png


def _extract_middle_frame(video_path: str, out_jpg: str, width: int, height: int):
    info = utils.ffprobe_info(video_path)
    mid = max(info["duration"] / 2, 0.1)
    utils.run([
        "ffmpeg", "-y", "-ss", f"{mid:.2f}", "-i", str(video_path),
        "-vframes", "1", "-vf", f"scale={width}:-2",
        out_jpg,
    ])
    return out_jpg


def preview_reframe(video_path: str, mode: str) -> str:
    """Preview 1 frame reframe. Mode 'crop' di preview pakai center-crop simple
    (bukan full face-tracking) supaya instan - hasil render asli tetap pakai
    face-tracking penuh (lihat src/reframe.py)."""
    out_png = str(config.TEMP_DIR / f"preview_reframe_{mode}.png")
    if mode == "crop":
        vf = f"crop=ih*9/16:ih,scale={PREVIEW_W}:{PREVIEW_H}"
    elif mode == "split":
        half_h = PREVIEW_H // 2
        vf = (
            f"[0:v]crop=iw/2:ih:0:0,scale={PREVIEW_W}:{half_h}:force_original_aspect_ratio=increase,"
            f"crop={PREVIEW_W}:{half_h}[top];"
            f"[0:v]crop=iw/2:ih:iw/2:0,scale={PREVIEW_W}:{half_h}:force_original_aspect_ratio=increase,"
            f"crop={PREVIEW_W}:{half_h}[bottom];"
            f"[top][bottom]vstack=inputs=2,drawbox=x=0:y={half_h - 1}:w={PREVIEW_W}:h=3:color=black@0.85:t=fill"
        )
    else:
        vf = (
            f"split=2[bg][fg];"
            f"[bg]scale={PREVIEW_W}:{PREVIEW_H}:force_original_aspect_ratio=increase,"
            f"crop={PREVIEW_W}:{PREVIEW_H},gblur=sigma=20,eq=brightness=-0.08[bgblur];"
            f"[fg]scale={PREVIEW_W}:-2[fgscaled];"
            f"[bgblur][fgscaled]overlay=(W-w)/2:(H-h)/2"
        )
    info = utils.ffprobe_info(video_path)
    mid = max(info["duration"] / 2, 0.1)
    filter_flag = "-filter_complex" if mode == "split" else "-vf"
    utils.run([
        "ffmpeg", "-y", "-ss", f"{mid:.2f}", "-i", str(video_path),
        "-vframes", "1", filter_flag, vf,
        out_png,
    ])
    return out_png


def preview_caption(video_path: str, style: StyleOptions) -> str:
    """Burn 1 contoh baris caption ke 1 frame video (pakai style saat ini)."""
    from src.transcribe import Word

    frame_jpg = str(config.TEMP_DIR / "preview_caption_frame.jpg")
    _extract_middle_frame(video_path, frame_jpg, PREVIEW_W, PREVIEW_H)

    sample_words_text = ["INI", "CONTOH", "CAPTION", "RP17.500"]
    words = []
    t = 0.0
    for w in sample_words_text[: max(1, style.caption_words_per_group * 2)]:
        words.append(Word(text=w, start=t, end=t + 0.4))
        t += 0.45

    ass_path = str(config.TEMP_DIR / "preview_caption.ass")
    captions_mod.build_ass(
        words, ass_path, clip_start_offset=0.0,
        width=PREVIEW_W, height=PREVIEW_H,
        words_per_group=style.caption_words_per_group,
        font=style.caption_font, font_size=int(style.caption_font_size * (PREVIEW_W / style.width)),
        color_primary=utils.hex_to_ass_color(style.caption_color_primary_hex),
        color_emphasis=utils.hex_to_ass_color(style.caption_color_emphasis_hex),
        color_outline=utils.hex_to_ass_color(style.caption_outline_hex),
        margin_v=int(style.caption_margin_v * (PREVIEW_H / style.height)),
        auto_emoji=style.caption_auto_emoji,
    )

    out_png = str(config.TEMP_DIR / "preview_caption_out.png")
    ass_escaped = utils.ffmpeg_escape_path(ass_path)
    vf = f"ass={ass_escaped}"
    usable_dir = captions_mod.available_font_dir()
    if usable_dir:
        vf += f":fontsdir={utils.ffmpeg_escape_path(usable_dir)}"
    utils.run([
        "ffmpeg", "-y", "-loop", "1", "-i", frame_jpg, "-frames:v", "1",
        "-vf", vf,
        out_png,
    ])
    return out_png


def estimate_trim(transcript, highlight, style: StyleOptions) -> dict:
    """Perkiraan cepat (tanpa render) berapa detik akan terpotong oleh filler/silence
    removal untuk 1 highlight - dipakai di live preview tab kustomisasi."""
    from src.transcribe import Word
    words = [
        Word(text=w.text, start=w.start - highlight.start, end=w.end - highlight.start)
        for w in transcript.words_between(highlight.start, highlight.end)
    ]
    cuts = trimmer.find_cuts(words, style)
    removed = sum(e - s for s, e in cuts)
    original = highlight.end - highlight.start
    return {
        "removed_sec": removed,
        "original_sec": original,
        "final_sec": max(0.0, original - removed),
        "num_cuts": len(cuts),
    }


# ---------------------------------------------------------------------------
# Preview satu frame dari KLIP TERTENTU, lewat rantai render yang sebenarnya.
#
# Beda tajam dengan preview_reframe / preview_caption di atas, dan itu disengaja:
# dua fungsi itu mengambil frame TENGAH SELURUH PODCAST, mode fit-nya tidak
# menerapkan fit_zoom maupun color grade, dan captionnya teks contoh palsu. Enak
# untuk mencoba-coba warna, tapi tidak bisa menjawab "apakah style ini cocok untuk
# klip INI" - dan itu justru pertanyaan yang muncul tepat sebelum render.
# ---------------------------------------------------------------------------
PREVIEW_JENDELA_SEC = 1.2


def preview_clip_frame(video_path: str, transcript, highlight,
                       style: StyleOptions, at_sec: float = None) -> dict:
    """Satu frame klip pada detik `at_sec`, MELALUI reframe + grade + caption asli.

    Mengembalikan {"file": png, "at": detik, "words": [teks kata yang tampil]}.
    Field `words` dipakai UI untuk menegaskan bahwa yang terbakar adalah ucapan
    asli di detik itu, bukan contoh.

    Biaya: satu reframe sepanjang ~1,2 detik plus satu burn - hitungan detik.
    Tetap terlalu mahal untuk dijalankan tiap slider bergeser, jadi pemanggil
    wajib memicunya lewat tombol.
    """
    from src import reframe as reframe_mod

    mulai = float(highlight.start)
    selesai = float(highlight.end)
    if at_sec is None:
        at_sec = mulai + (selesai - mulai) * 0.4
    at_sec = max(mulai, min(float(at_sec), max(mulai, selesai - PREVIEW_JENDELA_SEC)))

    tmp = Path(config.TEMP_DIR)
    potong = tmp / "preview_clip_cut.mp4"
    tegak = tmp / "preview_clip_vertical.mp4"
    ass_path = tmp / "preview_clip.ass"
    out_png = str(tmp / "preview_clip_frame.png")

    # 1. potong dulu, jangan mengandalkan ss/to di reframe: mode "crop" sengaja
    #    membuang ss/to (lihat reframe.reframe) karena penjejakan wajahnya memakai
    #    timeline file utuh. Dengan memotong lebih dulu, ketiga mode diperlakukan
    #    sama dan hasilnya jujur untuk mode mana pun.
    compose_mod.cut_segment(video_path, at_sec, at_sec + PREVIEW_JENDELA_SEC,
                            str(potong), style)

    # 2. reframe + grade PERSIS seperti render sungguhan
    grade = color_mod.grade_chain(style.color_grade, style.color_grade_intensity,
                                  style.color_lut_path)
    reframe_mod.reframe(str(potong), str(tegak), mode=style.reframe_mode,
                        width=style.width, height=style.height,
                        grade=grade, style=style)

    # 3. caption dari kata ASLI di jendela itu, di-rebase ke 0
    from src.transcribe import Word
    kata = [Word(text=w.text, start=w.start - at_sec, end=w.end - at_sec)
            for w in transcript.words
            if w.end > at_sec and w.start < at_sec + PREVIEW_JENDELA_SEC]
    if not kata:
        # jeda diam - tetap tampilkan framing-nya, cukup tanpa caption
        kata = []

    kunci = list(getattr(highlight, "keywords", None) or [])
    margin = compose_mod.hitung_margin_caption(str(tegak), style)
    captions_mod.build_ass(
        kata, str(ass_path), clip_start_offset=0.0,
        width=style.width, height=style.height,
        words_per_group=style.caption_words_per_group,
        font=style.caption_font, font_size=style.caption_font_size,
        color_primary=utils.hex_to_ass_color(style.caption_color_primary_hex),
        color_emphasis=utils.hex_to_ass_color(style.caption_color_emphasis_hex),
        color_outline=utils.hex_to_ass_color(style.caption_outline_hex),
        margin_v=margin,
        auto_emoji=style.caption_auto_emoji,
        keywords=kunci,
        color_keyword=utils.hex_to_ass_color(style.caption_keyword_hex),
    )

    # 4. emoji: dirender sebagai PNG berwarna, bukan lewat ASS (libass monokrom).
    #    Preview HARUS memakai jalur yang sama dengan render sungguhan - kalau
    #    tidak, "look check" tidak lagi memeriksa apa yang benar-benar keluar.
    emoji_png = None
    if style.caption_auto_emoji:
        pasangan = list(getattr(highlight, "emoji_cues", None) or [])
        if not pasangan:
            pasangan = captions_mod.emoji_fallback_pairs(kata, maks=1)
        emoji_cues = emoji_overlay.build_cues(kata, pasangan, style,
                                              hook_duration=0.0,
                                              total_duration=PREVIEW_JENDELA_SEC)
        # Tampilkan emoji yang paling dekat dengan frame yang diambil - kalau
        # tidak ada yang jatuh di jendela ini, memang tidak ada emoji di sini.
        tengah = PREVIEW_JENDELA_SEC / 2
        dekat = [c for c in emoji_cues
                 if abs(c.at - tengah) <= float(style.caption_emoji_hold_sec)]
        siap = emoji_overlay.siapkan(dekat[:1], str(tmp), "preview", style)
        emoji_png = siap[0].png if siap else None

    # 5. ambil satu frame di tengah jendela, dengan caption terbakar di atasnya
    vf = f"ass={utils.ffmpeg_escape_path(str(ass_path))}"
    usable_dir = captions_mod.available_font_dir()
    if usable_dir:
        vf += f":fontsdir={utils.ffmpeg_escape_path(usable_dir)}"

    cmd = ["ffmpeg", "-y", "-ss", f"{PREVIEW_JENDELA_SEC / 2:.2f}", "-i", str(tegak)]
    if emoji_png:
        ukuran = int(style.width * float(style.caption_emoji_size_ratio))
        y = max(int(style.height * 0.12),
                style.height - int(margin) - int(style.caption_font_size * 1.5) - ukuran)
        cmd += ["-i", emoji_png, "-filter_complex",
                f"[0:v]{vf}[v];[v][1:v]overlay=(W-w)/2:{y}[out]",
                "-map", "[out]"]
    else:
        cmd += ["-vf", vf]
    cmd += ["-frames:v", "1", out_png]
    utils.run(cmd)

    for f in (potong, tegak):
        try:
            f.unlink()
        except OSError:
            pass

    return {"file": out_png, "at": at_sec, "words": [w.text for w in kata]}

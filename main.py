#!/usr/bin/env python3
"""
PODCAST CLIPPER (CLI) - ubah podcast panjang jadi beberapa short clip siap upload.

Alur (persis seperti brief):
    OPENING (video + caption menarik bikin penasaran)
        -> VIDEO CLIP (potongan podcast, vertikal, caption per kata)
        -> CLOSING (CTA singkat)

Untuk pemakaian interaktif dengan preview & kustomisasi visual langsung di browser,
pakai Web UI: `streamlit run webui/Main.py` (lihat README.md).

Contoh pemakaian CLI:
    python main.py --input podcast.mp4 --clips 3
    python main.py --youtube-url https://youtu.be/xxxx --clips 5 --reframe split
    python main.py --input podcast.mp4 --llm-provider openai --llm-model gpt-4o-mini \\
        --custom-prompt "cari momen soal harga rumah" --remove-filler-words --trim-silence
"""
import argparse
import json
import os
from pathlib import Path

import config
from src import utils, transcribe, highlight_finder, compose, downloader, llm_client, presets
from src.style import StyleOptions

# Env var yang dicek per provider kalau --llm-api-key tidak diisi.
# Sebelumnya semua provider jatuh ke ANTHROPIC_API_KEY, jadi memilih mis. --llm-provider
# openai tanpa --llm-api-key diam-diam mengirim key Anthropic ke endpoint OpenAI.
PROVIDER_ENV_KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "moonshot": "MOONSHOT_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "qwen": "DASHSCOPE_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "ollama": "",          # lokal, tidak butuh key
    "custom": "LLM_API_KEY",
}


def _resolve_api_key(provider: str, cli_key: str = None) -> str:
    """Key dari CLI menang; kalau kosong, ambil env var milik provider itu sendiri."""
    if cli_key:
        return cli_key
    env_name = PROVIDER_ENV_KEYS.get(provider, "LLM_API_KEY")
    return os.getenv(env_name, "") if env_name else ""


def parse_args():
    p = argparse.ArgumentParser(description="Podcast -> Shorts/Reels/TikTok clipper")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--input", help="path video podcast sumber (mp4/mov/mkv)")
    src.add_argument("--youtube-url", help="link YouTube - akan didownload otomatis via yt-dlp")

    p.add_argument("--clips", type=int, default=3, help="jumlah clip yang mau dihasilkan")
    p.add_argument("--min-score", type=int, default=0, help="skor virality minimum (1-10)")
    p.add_argument("--custom-prompt", default=None,
                   help='fokus topik pencarian highlight, ala ClipAnything (mis. "soal harga rumah")')

    # --- provider AI ---
    p.add_argument("--llm-provider", default=os.getenv("LLM_PROVIDER", "gemini"),
                   help="anthropic|openai|gemini|moonshot|deepseek|qwen|groq|openrouter|ollama|custom "
                        "(default: gemini, bisa diubah lewat env LLM_PROVIDER)")
    p.add_argument("--llm-api-key", default=None, help="API key provider AI (default: dari .env)")
    p.add_argument("--llm-base-url", default=None, help="override base URL (opsional)")
    p.add_argument("--llm-model", default=None, help="nama model (default: sesuai preset provider)")

    # --- gaya visual ---
    p.add_argument("--style-preset", default=None,
                   help="pakai preset siap pakai: " + ", ".join(pp.key for pp in presets.STYLE_PRESETS))
    p.add_argument("--reframe", choices=["fit", "crop", "split"], default="fit",
                   help="fit = blur background (default). crop = follow wajah. split = 2 speaker berdampingan.")
    p.add_argument("--hook-style", choices=["quote", "label"], default="quote")
    p.add_argument("--hook-label-text", default="FAKTA MENARIK")
    p.add_argument("--accent-color", default=config.HOOK_ACCENT_COLOR)
    p.add_argument("--caption-words-per-group", type=int, default=config.CAPTION_WORDS_PER_GROUP)
    p.add_argument("--caption-font-size", type=int, default=config.CAPTION_FONT_SIZE)
    p.add_argument("--no-auto-emoji", action="store_true", help="matikan emoji otomatis di caption")
    p.add_argument("--no-closing", action="store_true", help="skip closing/CTA card")
    p.add_argument("--closing-text", default=config.CLOSING_CTA_TEXT)

    # --- filler word & silence removal ---
    p.add_argument("--remove-filler-words", action="store_true")
    p.add_argument("--filler-words", default="um, eh, emm, hmm, anu, ee, eee, apa itu")
    p.add_argument("--trim-silence", action="store_true")
    p.add_argument("--silence-threshold", type=float, default=0.6)

    # --- color / audio / b-roll (v4) ---
    p.add_argument("--color-grade", default=None,
                   help="none|netral_tajam|hangat_sinematik|dingin_moody|punchy_sosmed|teal_orange")
    p.add_argument("--color-intensity", type=float, default=None,
                   help="0.0-1.0 kekuatan grading (default 1.0)")
    p.add_argument("--bgm", action="store_true", help="pakai background music dari assets/music/")
    p.add_argument("--bgm-path", default=None, help="file musik spesifik")
    p.add_argument("--bgm-gain-db", type=float, default=None, help="volume musik, mis. -22")
    p.add_argument("--sfx", action="store_true", help="pakai sound effect dari assets/sfx/")
    p.add_argument("--broll", default=None, choices=["off", "pexels", "youtube", "local"],
                   help="sumber b-roll opening")
    p.add_argument("--broll-folder", default=None, help="folder b-roll untuk --broll local")
    p.add_argument("--broll-queries", default=None,
                   help="kata kunci b-roll manual (pisah koma); kosong = dibuat AI")
    p.add_argument("--encoder", default=None, choices=["auto", "h264_nvenc", "libx264"],
                   help="encoder video (default auto: NVENC kalau tersedia)")
    p.add_argument("--audio-source", default=None, choices=["library", "elevenlabs_perclip"],
                   help="library (default, gratis) | elevenlabs_perclip (BERBAYAR, "
                        "generate musik khusus tiap klip; hasilnya di-cache)")
    p.add_argument("--el-music-prompt", default=None,
                   help="prompt musik manual; kosong = ditulis AI dari topik klip")
    p.add_argument("--el-music-model", default=None, choices=["music_v1", "music_v2"])
    p.add_argument("--el-music-seconds", type=int, default=None,
                   help="panjang musik per klip dalam detik (3-600)")
    p.add_argument("--no-el-cache", action="store_true",
                   help="jangan pakai cache hasil ElevenLabs (BOROS KREDIT)")
    p.add_argument("--keep-intermediates", action="store_true",
                   help="jangan hapus file bahan editing setelah render (untuk debug)")
    p.add_argument("--no-subfolder", action="store_true",
                   help="taruh hasil langsung di folder output, tanpa subfolder per judul")
    p.add_argument("--legacy-render", action="store_true",
                   help="pakai rantai render lama per-langkah (lebih lambat, buat debug)")

    # --- v9: porsi layar, variasi shot, kata kunci berwarna ---
    p.add_argument("--fit-zoom", type=float, default=None,
                   help="perbesaran band video pada mode reframe 'fit' (default 1.7). "
                        "1.0 = perilaku lama, band cuma mengisi ~32%% tinggi frame")
    p.add_argument("--no-fit-follow-face", action="store_true",
                   help="jangan geser crop mengikuti wajah saat --fit-zoom > 1")
    p.add_argument("--no-shot-variation", action="store_true",
                   help="matikan pergantian framing lebar<->ketat di batas kalimat")
    p.add_argument("--shot-tight-zoom", type=float, default=None,
                   help="besar framing ketat (default 1.18)")
    p.add_argument("--no-keyword-color", action="store_true",
                   help="jangan warnai kata kunci di caption (pakai aturan lama saja)")

    p.add_argument("--out", default=str(config.OUTPUT_DIR), help="folder output")
    p.add_argument("--transcript-cache", default=None,
                   help="path json untuk cache transcript (biar tidak transkrip ulang)")
    p.add_argument("--cookiefile", default=None,
                   help="file cookies.txt browser untuk yt-dlp. Tanpa ini YouTube "
                        "sering cuma memberi 360p. Default: env YOUTUBE_COOKIEFILE")
    p.add_argument("--abort-on-low-res", action="store_true",
                   help="berhenti (bukan sekadar memperingatkan) kalau sumber di bawah "
                        "--min-source-height. Mencegah render buram terlanjur jadi")
    p.add_argument("--min-source-height", type=int, default=None,
                   help="tinggi minimum sumber yang dianggap layak (default 720)")
    p.add_argument("--no-refine-boundaries", action="store_true",
                   help="matikan pass LLM yang memperbaiki titik potong tiap klip")
    p.add_argument("--no-rewrite-hook", action="store_true",
                   help="pakai hook dari tahap scan, jangan ditulis ulang")
    return p.parse_args()


def _bangun_style(args) -> StyleOptions:
    """Susun StyleOptions dari argumen CLI.

    Dipisah jadi fungsi supaya bisa dipanggil SEBELUM download - gerbang
    `abort_on_low_res` butuh style, sementara download terjadi di langkah 0.
    """
    style = StyleOptions(
        reframe_mode=args.reframe,
        hook_style=args.hook_style,
        hook_label_text=args.hook_label_text,
        hook_accent_hex=args.accent_color,
        closing_accent_hex=args.accent_color,
        caption_words_per_group=args.caption_words_per_group,
        caption_font_size=args.caption_font_size,
        caption_auto_emoji=not args.no_auto_emoji,
        add_closing=not args.no_closing,
        closing_cta_text=args.closing_text,
        remove_filler_words=args.remove_filler_words,
        filler_words=args.filler_words,
        trim_silence=args.trim_silence,
        silence_threshold_sec=args.silence_threshold,
    )
    if args.style_preset:
        presets.apply_preset(style, args.style_preset)

    # Flag v4 diterapkan SETELAH preset, supaya pilihan eksplisit di CLI selalu
    # menang atas nilai bawaan preset.
    if args.color_grade is not None:
        style.color_grade = args.color_grade
    if args.color_intensity is not None:
        style.color_grade_intensity = args.color_intensity
    if args.bgm or args.bgm_path:
        style.bgm_enabled = True
    if args.bgm_path:
        style.bgm_path = args.bgm_path
    if args.bgm_gain_db is not None:
        style.bgm_gain_db = args.bgm_gain_db
    if args.sfx:
        style.sfx_enabled = True
    if args.broll is not None:
        style.broll_provider = args.broll
    if args.broll_folder:
        style.broll_local_folder = args.broll_folder
    if args.broll_queries:
        style.broll_queries = args.broll_queries
    if args.encoder is not None:
        style.video_encoder = args.encoder
    if args.legacy_render:
        style.debug_single_pass = False
    if args.audio_source is not None:
        style.audio_source = args.audio_source
    if args.el_music_prompt is not None:
        style.el_music_prompt = args.el_music_prompt
    if args.el_music_model is not None:
        style.el_music_model = args.el_music_model
    if args.el_music_seconds is not None:
        style.el_music_length_ms = max(3000, min(600000, args.el_music_seconds * 1000))
    if args.no_el_cache:
        style.el_cache_enabled = False
    if args.fit_zoom is not None:
        style.fit_zoom = max(1.0, args.fit_zoom)
    if args.no_fit_follow_face:
        style.fit_follow_face = False
    if args.no_shot_variation:
        style.shot_variation = False
    if args.shot_tight_zoom is not None:
        style.shot_tight_zoom = max(1.0, args.shot_tight_zoom)
    if args.no_keyword_color:
        style.caption_keyword_color = False
    if args.abort_on_low_res:
        style.abort_on_low_res = True
    if args.min_source_height is not None:
        style.min_source_height = args.min_source_height
    if args.no_refine_boundaries:
        style.refine_boundaries = False
    if args.no_rewrite_hook:
        style.rewrite_hook = False
    return style


def main():
    args = parse_args()
    utils.check_binaries()

    # Style dibangun DULU: gerbang abort_on_low_res dipakai di langkah download
    # di bawah, yang jalan sebelum apa pun yang lain.
    style = _bangun_style(args)

    if args.youtube_url:
        print("=" * 60)
        print("STEP 0/3 - Download video dari YouTube")
        print("=" * 60)
        input_path = Path(downloader.download_youtube(
            args.youtube_url, str(config.TEMP_DIR),
            progress_cb=lambda msg, frac: print(f"[download] {msg}"),
            cookiefile=args.cookiefile or config.YOUTUBE_COOKIEFILE or None,
            abort_on_low_res=style.abort_on_low_res,
            min_height=style.min_source_height,
        ))
        print(f"[main] video terdownload -> {input_path}")
        judul_sumber = downloader.JUDUL_TERAKHIR or input_path.stem
    else:
        input_path = Path(args.input)
        judul_sumber = input_path.stem
        if not input_path.exists():
            raise SystemExit(f"File input tidak ditemukan: {input_path}")

    # Tiap sumber podcast dapat subfoldernya sendiri, dinamai judul aslinya.
    # Tanpa ini, hasil dari beberapa podcast bercampur di satu folder dan sulit
    # dilacak mana milik mana.
    out_dir = utils.folder_output_untuk(judul_sumber, args.out,
                                        pakai_subfolder=not args.no_subfolder)
    print(f"[main] folder output: {out_dir}")
    cache_path = args.transcript_cache or str(config.TEMP_DIR / f"{input_path.stem}_transcript.json")

    llm_cfg = llm_client.LLMConfig(
        provider=args.llm_provider,
        api_key=_resolve_api_key(args.llm_provider, args.llm_api_key),
        base_url=args.llm_base_url or "",
        model=args.llm_model or llm_client.get_preset(args.llm_provider).default_model,
    )

    print("=" * 60)
    print("STEP 1/3 - Transkripsi podcast (Whisper lokal)")
    print("=" * 60)
    transcript = transcribe.transcribe_video(str(input_path), cache_json=cache_path)
    print(f"[main] total kata: {len(transcript.words)}")

    print("=" * 60)
    print("STEP 2/3 - Cari highlight & tulis hook caption (AI)")
    print("=" * 60)
    highlights = highlight_finder.find_highlights(
        transcript, num_clips=args.clips, min_score=args.min_score,
        style=style,
        llm_cfg=llm_cfg, custom_prompt=args.custom_prompt,
    )
    if not highlights:
        raise SystemExit("Tidak ada highlight yang ditemukan. Coba turunkan --min-score.")

    print("=" * 60)
    print("STEP 3/3 - Render tiap clip (trim + reframe + caption + opening + closing)")
    print("=" * 60)
    results = []
    for i, h in enumerate(highlights, start=1):
        print(f"\n>>> Clip {i}/{len(highlights)}: {h.title}  (score={h.virality_score})")
        meta = compose.process_highlight(
            str(input_path), transcript, h, work_dir=out_dir, index=i, style=style,
            llm_cfg=llm_cfg, pexels_api_key=config.PEXELS_API_KEY,
            keep_intermediates=args.keep_intermediates,
        )
        results.append(meta)
        print(f"[main] selesai -> {meta['file']}")

    meta_path = Path(out_dir) / "metadata.json"
    meta_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 60)
    print(f"SELESAI. {len(results)} clip dihasilkan di: {out_dir}")
    print(f"Metadata (judul/caption/hashtag) tersimpan di: {meta_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()

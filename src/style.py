"""
Satu tempat untuk SEMUA opsi kustomisasi visual, dipakai bareng oleh CLI (main.py)
maupun Web UI (webui/). Defaultnya diambil dari config.py (yang baca dari .env),
tapi tiap field bisa di-override per-run tanpa perlu edit .env / restart apapun -
ini yang bikin Web UI bisa nawarin "bebas kustomisasi" secara langsung.
"""
from dataclasses import dataclass, field, asdict
from typing import List

import config


@dataclass
class StyleOptions:
    # ---- output umum ----
    width: int = config.OUTPUT_WIDTH
    height: int = config.OUTPUT_HEIGHT
    fps: int = config.OUTPUT_FPS

    # ---- reframe (potrait) ----
    # Tanpa zoom, band video cuma 32% tinggi frame (606 dari 1920) dan 68%
    # sisanya blur - wajah pembicara jadi kecil di ponsel. 1.7x menaikkannya
    # ke 53,8%, dengan konsekuensi 41% lebar terpotong (posisi ikut wajah).
    fit_zoom: float = 1.7
    fit_follow_face: bool = True
    reframe_mode: str = "fit"  # "fit" (blur background) | "crop" (follow wajah) | "split" (2 speaker)

    # ---- sumber pencarian highlight ----
    # "transcript"   : kirim transkrip ke LLM (semua provider, cara lama)
    # "gemini_video" : kirim LINK YouTube ke Gemini, model MENONTON videonya.
    #                  Khusus Gemini - endpoint OpenAI-compat menolak input video.
    highlight_source: str = "transcript"
    gemini_video_model: str = "gemini-flash-latest"

    # ---- batas potongan klip ----
    # Keluhan nyata: klip berhenti di tengah kalimat. Transkrip Whisper membawa
    # tanda baca, jadi ujung klip bisa dimajukan sampai kalimatnya tuntas.
    extend_to_sentence: bool = True
    sentence_lookahead_sec: float = 6.0    # batas majunya, supaya klip tidak melar
    clip_tail_padding_sec: float = 0.35    # jaga kata terakhir dari pembulatan frame
    # Klip yang mulai di TENGAH jawaban terasa menggantung karena pertanyaan
    # pemicunya tidak ikut. Awal klip dimundurkan sampai kalimatnya utuh.
    extend_to_sentence_start: bool = True
    sentence_lookback_sec: float = 8.0
    # Klip pendek dituntut skor lebih tinggi - pendek boleh, asal kuat.
    short_clip_sec: float = 30.0
    short_clip_min_score: int = 8
    merge_max_gap_sec: float = 3.0         # gabung klip berjarak di bawah ini

    # ---- penghalus gerak crop (mode reframe "crop") ----
    # Tanpa deadzone, crop bergeser ~7 px SETIAP DETIK tanpa henti dan terbaca
    # sebagai getar. Deadzone membuatnya menahan posisi lalu berpindah sekali
    # saat subjek benar-benar bergerak - seperti editor manusia.
    crop_smooth_window: int = 7
    crop_deadzone_ratio: float = 0.10     # relatif terhadap lebar crop
    crop_move_duration: float = 0.6

    # ---- filler word & silence removal (ala Opus Clip) ----
    # Editor memangkas tanpa ampun - jeda 1 detik di short terasa seperti 5.
    # Dinyalakan default sejak v6. Konsekuensinya +1 pass encode.
    remove_filler_words: bool = True
    filler_words: str = "um, eh, emm, hmm, anu, ee, eee, apa itu"  # dipisah koma, bisa diedit user
    trim_silence: bool = True
    silence_threshold_sec: float = 0.5   # jeda lebih lama dari ini dianggap "berlebih"
    silence_keep_sec: float = 0.15       # sisa jeda yang dipertahankan di tiap ujung potongan

    # ---- caption per-kata (badan clip) ----
    caption_font: str = config.CAPTION_FONT
    caption_font_size: int = config.CAPTION_FONT_SIZE
    # 3 kata per grup (naik dari 2): frasa perlu cukup panjang supaya kata
    # kunci berwarna punya konteks, seperti di klip referensi.
    caption_words_per_group: int = 3
    caption_color_primary_hex: str = "#FFFFFF"
    caption_color_emphasis_hex: str = "#FFE500"
    caption_outline_hex: str = "#000000"
    caption_margin_v: int = config.CAPTION_MARGIN_V
    caption_auto_emoji: bool = True
    # Caption yang menimpa mulut pembicara adalah penanda khas editing otomatis.
    # Posisinya dihitung dari deteksi wajah, dengan margin manual sebagai fallback.
    # Warnai 2-3 kata paling berdampak di dalam frasa (gaya klip referensi).
    # Kata dipilih LLM; kalau gagal, jatuh ke penekanan regex yang lama.
    caption_keyword_color: bool = True
    caption_keyword_hex: str = "#FF3B30"
    caption_auto_position: bool = True
    caption_min_gap_px: int = 60

    # ---- opening hook card ----
    hook_style: str = "quote"  # "quote" | "label"
    hook_duration_sec: float = config.HOOK_DURATION_SEC
    hook_accent_hex: str = config.HOOK_ACCENT_COLOR
    hook_label_text: str = "FAKTA MENARIK"

    # ---- closing / CTA ----
    # Dimatikan default sejak v8 atas permintaan: kartu CTA di ujung dirasa
    # tidak perlu. Nyalakan lagi lewat tab Kustomisasi Gaya kalau berubah pikiran.
    add_closing: bool = False
    closing_duration_sec: float = config.CLOSING_DURATION_SEC
    closing_cta_text: str = config.CLOSING_CTA_TEXT
    closing_accent_hex: str = config.HOOK_ACCENT_COLOR
    # "loopback": tampilkan kembali visual pembuka (ilusi mengulang, rewatch naik)
    # "freeze"  : bekukan frame terakhir (perilaku lama)
    closing_style: str = "loopback"
    closing_darken: float = 0.12

    # ---- color grading (src/color.py) ----
    # Rantai filter murni, jadi menyatu ke graph reframe tanpa pass encode tambahan.
    color_grade: str = "netral_tajam"
    color_grade_intensity: float = 1.0   # 0.0 = netral, 1.0 = kekuatan penuh
    color_lut_path: str = ""             # .cube opsional di assets/luts/

    # ---- background music (src/audio_design.py) ----
    # Aktif default sejak v8. Aman karena ada rantai fallback: musikmu ->
    # ElevenLabs (kalau aktif) -> pad prosedural. BGM tidak pernah gagal.
    bgm_enabled: bool = True
    bgm_path: str = ""                   # kosong = ambil otomatis dari assets/music/
    bgm_gain_db: float = -22.0
    bgm_duck_enabled: bool = True        # turunkan BGM saat ada suara bicara
    bgm_duck_ratio: float = 8.0
    bgm_duck_threshold: float = 0.03
    bgm_fade_in_sec: float = 1.0
    bgm_fade_out_sec: float = 1.5
    # Kalau assets/music/ kosong, pad ambient disintesis ffmpeg dipakai supaya
    # BGM tidak pernah "nonaktif". Musik pilihanmu tetap selalu menang.
    bgm_fallback_procedural: bool = True
    bgm_mood: str = "auto"          # auto | tenang | hangat | tegang | gelap | netral

    # ---- sound effect ----
    # Dinyalakan default sejak v8: sebelumnya mati, dan itu penyebab utama
    # sound effect tidak pernah terdengar di hasil render.
    sfx_enabled: bool = True
    sfx_gain_db: float = -5.0
    sfx_on_hook: bool = True             # hentakan di awal
    sfx_on_transition: bool = True       # whoosh saat kartu hook memudar
    sfx_on_emphasis: bool = False        # ding di kata penting (mudah jadi berisik)
    sfx_on_cut: bool = True              # klik tepat di titik potong opening
    sfx_max_cues: int = 6
    normalize_loudness: bool = True
    target_lufs: float = -14.0           # standar TikTok/IG/YouTube

    # ---- b-roll opening (src/broll.py) ----
    # Pexels jadi default: aman komersial (CC0) dan fail-soft kalau key tidak
    # ada atau jaringan mati - opening cuma kehilangan b-roll, tidak gagal.
    broll_provider: str = "pexels"       # "off" | "youtube" | "pexels" | "local"
    broll_local_folder: str = ""
    broll_queries: str = ""              # dipisah koma; kosong = biar LLM yang bikin
    broll_max_results: int = 8
    broll_zoom: float = 1.08
    broll_grade: str = ""                # kosong = ikut color_grade
    broll_start_offset: float = 0.0

    # ---- punch-in (src/motion.py) ----
    # Framing yang diam total sepanjang klip adalah penanda paling kentara bahwa
    # video tidak disunting manusia. Zoom kecil di beat penting memperbaikinya.
    punch_enabled: bool = True
    punch_amount: float = 0.05        # 5%; di atas 0.08 mulai terlihat murahan
    punch_max: int = 4                # per klip; lebih dari ini jadi gimmick
    punch_min_gap_sec: float = 6.0
    punch_hold_sec: float = 1.2

    # ---- variasi ukuran shot (src/motion.py) ----
    # Berpindah antara framing lebar dan ketat di batas kalimat. Digabung dengan
    # punch-in dalam satu zoompan supaya dua efek zoom tidak saling melawan.
    shot_variation: bool = True
    shot_tight_zoom: float = 1.18     # di atas 1.25 mulai terlihat seperti crop paksa
    shot_min_gap_sec: float = 8.0     # jangan lebih sering dari ini - bikin gelisah
    shot_ramp_sec: float = 0.5        # transisi, bukan potongan keras

    # ---- struktur opening ----
    # "overlay": hook ditumpuk di atas detik-detik awal klip yang sama (audio TIDAK
    #            terdengar dua kali, dan hemat 2 encode)
    # "prepend": perilaku lama - potongan terpisah disambung di depan
    opening_mode: str = "overlay"
    hook_card_y_ratio: float = 0.42      # posisi vertikal kartu, rasio terhadap tinggi

    # ---- sumber audio (src/elevenlabs_client.py) ----
    # "library"            : pakai file di assets/music + assets/sfx (default, gratis)
    # "elevenlabs_perclip" : generate musik khusus tiap klip dari topiknya (BERBAYAR,
    #                        tapi di-cache berdasarkan hash prompt)
    audio_source: str = "library"
    el_music_prompt: str = ""        # kosong = prompt ditulis LLM dari topik highlight
    el_music_model: str = "music_v2"
    el_music_length_ms: int = 45000
    el_sfx_perclip: bool = False
    el_cache_enabled: bool = True

    # ---- encoding ----
    video_encoder: str = "auto"          # "auto" | "h264_nvenc" | "libx264"
    nvenc_cq: int = 21
    x264_crf: int = 18
    x264_preset: str = "veryfast"
    debug_single_pass: bool = True       # False = pakai rantai lama per-langkah (buat debug)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict):
        valid_keys = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in valid_keys})

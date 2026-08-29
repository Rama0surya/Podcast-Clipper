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
    # Kosong = pakai model bawaan yang benar-benar tersedia di key kamu, ditanya
    # langsung ke endpoint /models (lihat gemini_video.model_default). Daftar
    # model yang ditulis mati di kode selalu jadi basi.
    gemini_video_model: str = ""

    # ---- penyempurnaan momen & hook (src/highlight_finder.py) ----
    # Aturan tanda baca saja tidak cukup: _extend_to_sentence_end berhenti di
    # TITIK PERTAMA, padahal satu gagasan sering butuh 2-3 kalimat - itu penyebab
    # klip berhenti tepat sebelum punchline. Dua pass di bawah ini menilai secara
    # semantik, satu panggilan LLM murah per klip.
    refine_boundaries: bool = True
    refine_min_sec: float = 25.0
    refine_max_sec: float = 90.0
    # hook_caption bawaan ditulis saat scan window 8 menit, sebelum batas klip
    # final. Ditulis ulang di sini dengan teks klip yang sebenarnya.
    rewrite_hook: bool = True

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
    # Emoji dulu ditempel ke teks ASS, dan libass merendernya MONOKROM - itu
    # sebabnya emoji terasa tidak berdampak. Sekarang dirender Pillow jadi PNG
    # berwarna lalu di-overlay, jalur yang sama dengan hook card.
    caption_auto_emoji: bool = True
    caption_emoji_size_ratio: float = 0.16   # relatif terhadap lebar frame
    caption_emoji_max: int = 3               # per klip; lebih dari ini jadi ramai
    caption_emoji_hold_sec: float = 1.4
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
    # pick_bgm dulu SELALU mengembalikan file pertama di assets/music/, jadi semua
    # klip dapat lagu yang sama persis. Sekarang: pilih dari assets/music/<mood>/
    # sesuai mood pilihan LLM, dan hindari track yang sudah dipakai klip lain
    # dalam batch yang sama.
    bgm_per_mood: bool = True
    bgm_hindari_ulang: bool = True

    # ---- sound effect ----
    # Dinyalakan default sejak v8: sebelumnya mati, dan itu penyebab utama
    # sound effect tidak pernah terdengar di hasil render.
    sfx_enabled: bool = True
    # Dinaikkan dari -5: loudnorm bekerja di premix dan mengintegrasi pelan,
    # sehingga transien pendek tertekan relatif terhadap suara bicara yang
    # kontinu. -2 dB mengembalikan bobotnya tanpa membuat SFX menyakitkan.
    sfx_gain_db: float = -2.0
    sfx_on_hook: bool = True             # hentakan di awal
    sfx_on_transition: bool = True       # whoosh saat kartu hook memudar
    # DINYALAKAN sejak v10. Sebelumnya False, dan itulah sebab utama "sound effect
    # tidak terasa": hook/transition/cut ketiganya bunyi dalam 4 detik pertama,
    # jadi sisa 30-60 detik klip benar-benar tanpa satu pun SFX. Sekarang cue-nya
    # mengikuti kata kunci pilihan LLM, bukan regex - jadi jatuhnya tepat sasaran.
    sfx_on_emphasis: bool = True         # ding di kata penting
    sfx_on_cut: bool = True              # klik tepat di titik potong opening
    sfx_max_cues: int = 10
    sfx_min_gap_sec: float = 2.5         # jarak minimal antar cue penekanan
    # Tiap klip memakai varian file yang berbeda (deterministik dari indeks klip)
    # supaya batch 3 klip tidak terdengar identik. pick_sfx dulu selalu got[0].
    sfx_variasi: bool = True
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

    # ---- penjagaan resolusi sumber (src/downloader.py) ----
    # Tanpa cookiefile, YouTube menolak dan rantai fallback jatuh ke client
    # `android` yang cuma 360p. Peringatannya sudah ada tapi gampang terlewat,
    # dan hasilnya video buram yang terlanjur dianggap jadi.
    abort_on_low_res: bool = False
    min_source_height: int = 720

    # ---- encoding ----
    video_encoder: str = "auto"          # "auto" | "h264_nvenc" | "libx264"
    # cq 19 (turun dari 21): TikTok/IG/YouTube meng-encode ULANG apa pun yang
    # diunggah, jadi artefak dari encode pertama ikut terbawa dan diperparah.
    # Sedikit bitrate ekstra di sini terbayar di hasil yang dilihat penonton.
    nvenc_cq: int = 19
    # p6, bukan p5: GPU modern jauh lebih cepat daripada kebutuhan render ini,
    # jadi preset yang lebih lambat praktis gratis. Turunkan ke p4/p5 kalau
    # dijalankan di GPU lama.
    nvenc_preset: str = "p6"
    # Adaptive quantization + lookahead: paling terasa pada gradien halus seperti
    # background blur mode "fit", yang tanpa ini gampang muncul banding.
    nvenc_spatial_aq: bool = True
    nvenc_lookahead: int = 20
    x264_crf: int = 18
    x264_preset: str = "veryfast"
    debug_single_pass: bool = True       # False = pakai rantai lama per-langkah (buat debug)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict):
        valid_keys = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in valid_keys})

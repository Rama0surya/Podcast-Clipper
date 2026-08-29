# Podcast Clipper — dokumentasi lengkap 🎬

> Versi ringkas (fitur + cara pakai saja) ada di [../README.md](../README.md).

Program Python untuk mengubah **podcast panjang** (upload file ATAU link YouTube) jadi
beberapa **short clip siap upload** (YouTube Shorts / TikTok / Instagram Reels):

```
OPENING (video + caption menarik bikin penasaran)
   -> VIDEO CLIP (potongan podcast, vertikal 9:16, caption per-kata sinkron suara)
   -> CLOSING (CTA singkat, mis. "follow buat part selanjutnya")
```

Kamu kasih 1 video podcast (upload atau link YouTube), AI cari momen paling
"viral-worthy" (atau fokus ke topik tertentu kalau kamu mau), tulis hook caption,
buang filler word & jeda diam, crop ke vertikal, kasih caption animasi ala
CapCut/Opus Clip, dan susun jadi beberapa clip jadi — semua **bisa dikustomisasi
bebas** lewat Web UI.

## Daftar fitur

| Fitur | Keterangan |
|---|---|
| 📤 Upload file atau link YouTube | `yt-dlp` built-in, tinggal paste link |
| 🤖 Bebas pilih AI provider | Anthropic, OpenAI, Gemini, Moonshot, DeepSeek, Qwen, Groq, OpenRouter, Ollama, atau custom endpoint OpenAI-compatible manapun |
| 🎯 Highlight AI + fokus topik custom | Cari momen paling viral, atau kasih instruksi spesifik ("cari tiap kali bahas harga rumah") |
| ✂️ Filler word & silence removal | Buang otomatis "um/eh/anu" & jeda diam berlebih, caption tetap sinkron |
| 🖼️ 3 mode reframe | `fit` (blur background), `crop` (follow wajah), `split` (2 speaker berdampingan) |
| 🔤 Caption per-kata animasi | Pop-in ala CapCut, kata penting otomatis beda warna, emoji otomatis di kata kunci |
| 💬 Opening hook card | 2 gaya (quote-icon / label badge), teks ditulis AI khusus tiap clip |
| 🎨 Preset gaya siap pakai | 5 "brand kit" 1-klik, atau kustom manual semua warna/font/posisi |
| 🖥️ Web UI interaktif | Live preview instan tiap ubah setting, tanpa perlu render penuh |
| ⌨️ CLI | Untuk automation/batch processing |
| ⚡ **Mode Auto** | Tempel link → download, transkrip, cari highlight, render semua clip, satu tombol |
| 🎬 **B-roll opening** | Footage relevan otomatis dari Pexels / YouTube / folder lokal, kata kunci ditulis AI |
| 🌈 **Color grading** | 5 preset warna + slider kekuatan. Gratis — menumpang proses reframe, tidak menambah waktu render |
| 🔊 **BGM & sound effect** | Musik latar dengan *ducking* otomatis saat ada suara, plus impact/whoosh/ding di titik penting |
| 🔊 **Audio ElevenLabs** | Pustaka SFX & musik hasil generate AI, atau BGM khusus per klip yang cocok dengan topiknya |
| 🖥️ **UI dirombak** | 5 tab padat, tema kustom, tes koneksi provider + kuota, galeri hasil |
| 🎬 **Punch-in otomatis** | Zoom halus di kata penting — penanda paling kuat bahwa video disunting manusia |
| 🏁 **Closing loop-back** | Berakhir dengan visual pembuka + CTA, menciptakan ilusi mengulang (rewatch naik) |
| 🔉 **Loudness −14 LUFS** | Standar TikTok/IG/YouTube, supaya tidak terdengar pelan di feed |
| 🔗 **Gemini nonton YouTube** | Opsi: kirim link langsung ke Gemini, model MENONTON videonya (lihat ekspresi & gestur), bukan cuma baca transkrip |
| 👁️ **Preview kandidat** | Tonton tiap kandidat sebelum dirender — diputar langsung dari sumber, tanpa render |
| ✂️ **Potongan tuntas** | Ujung klip dimajukan sampai kalimat selesai, dan klip bersebelahan digabung otomatis |
| 📁 **Output rapi** | Subfolder per judul, nama `clip01 - Topik.mp4`, bahan editing otomatis dihapus |
| 🎼 **BGM prosedural** | Pad ambient disintesis ffmpeg sebagai cadangan — BGM tidak pernah "nonaktif", nol risiko lisensi |
| 🔧 **Slot provider custom** | Simpan beberapa endpoint + key sendiri (gateway/router), pilih dari dropdown |
| 🎯 **Deteksi wajah YuNet** | Mode `crop` pakai detektor DNN modern, bukan Haar cascade |
| 🚀 **Render 2 pass** | Dari ~8 encode per clip jadi 2, plus NVENC otomatis kalau ada GPU NVIDIA |
| 🔍 **Porsi layar 54%** | Mode `fit` men-zoom band video (default 1,7x) dan menggeser crop mengikuti wajah — dari 31,6% jadi 53,8% tinggi frame (diukur, bukan taksiran) |
| 🎥 **Variasi ukuran shot** | Berpindah lebar ↔ ketat di batas kalimat, minimal 8 detik per ukuran, digabung satu `zoompan` dengan punch-in |
| 🖍️ **Kata kunci berwarna** | AI memilih maksimal 3 kata per klip, diwarnai DI TENGAH baris caption (override `\c` inline ASS) |
| 🇬🇧 **Antarmuka English** | Seluruh label & tooltip Web UI dalam Bahasa Inggris, audio punya satu tab sendiri, setelan jarang dipakai dilipat ke *Advanced* |
| ✂️ **Trim manual kandidat** | Kolom `mm:ss.d` + tombol nudge ±0,1/±0,5 detik per kandidat; nilai yang diketik dipakai persis, `Snap to words` opsional |
| 🔎 **Look & sound check** | Satu frame klip lewat rantai render asli (framing + grade + caption kata asli), ringkasan setelan, dan 6 pintasan — tanpa pindah tab |
| ⏱ **Waktu format mm:ss** | Posisi klip di dalam podcast ditulis `03:49–04:56`, bukan `229s–296s` |

Berjalan di **Windows, macOS, dan Linux** — lihat catatan khusus Windows di bagian bawah.

## Inspirasi & referensi

- **Pencarian highlight + scoring viral-worthiness**: terinspirasi dari pendekatan
  [AI-Youtube-Shorts-Generator](https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator).
- **Web UI, arsitektur multi-provider AI, & B-roll opsional**: terinspirasi dari
  [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo).
- **Filler word removal, custom prompt highlight ("ClipAnything"), split-screen,
  caption presets**: terinspirasi dari fitur [Opus Clip](https://www.opus.pro/).

Tidak ada kode yang di-copy langsung dari ketiganya — semua dipakai sebagai referensi
pendekatan/arsitektur, lalu ditulis ulang dari nol sesuai kebutuhan spesifik tool ini.
Beberapa hal SENGAJA tidak diikuti (auto-publish scheduler, export XML editor, team
workspace) karena tidak relevan untuk tool lokal single-user — lihat bagian "Batasan"
di bawah untuk penjelasan tiap keputusan desain.

## Struktur project

```
podcast-clipper/
├── main.py                    # CLI entry point
├── config.py                   # setting default (baca dari .env)
├── run_webui.sh / .bat          # starter Web UI
├── requirements.txt
├── .env.example                  # salin -> .env, isi API key
├── assets/fonts/                   # taruh file .ttf di sini (lihat bawah)
├── webui/                           # Web UI (Streamlit)
│   ├── Main.py                       # entry point (`streamlit run webui/Main.py`)
│   ├── state.py                       # session_state helper
│   ├── pipeline_runner.py              # wrapper src/* + live-preview cepat
│   └── components/
│       ├── sidebar.py                    # provider AI, model Whisper, dll
│       ├── tab_upload.py                  # upload file / link YouTube + transkripsi
│       ├── tab_highlights.py               # cari highlight + custom prompt
│       ├── tab_style.py                     # kustomisasi gaya + live preview
│       └── tab_render.py                     # render & download
└── src/
    ├── style.py                  # StyleOptions - satu tempat semua opsi kustomisasi
    ├── llm_client.py               # abstraksi multi-provider AI
    ├── downloader.py                # wrapper yt-dlp (download link YouTube)
    ├── transcribe.py                 # Whisper lokal, transkrip + timestamp per kata
    ├── highlight_finder.py            # cari momen terbaik + hook caption (+ custom prompt)
    ├── trimmer.py                      # filler word & silence removal
    ├── reframe.py                       # convert ke vertikal (fit / crop / split)
    ├── captions.py                       # caption pop-per-kata + emoji otomatis
    ├── hook_card.py                       # render PNG opening hook & closing CTA
    ├── presets.py                          # preset gaya caption siap pakai
    ├── broll.py                             # (opsional) fetch B-roll dari Pexels
    ├── compose.py                            # orkestrasi seluruh pipeline
    └── utils.py                               # helper ffmpeg/ffprobe (cross-platform)
```

CLI (`main.py`) dan Web UI (`webui/`) sama-sama memanggil pipeline yang PERSIS SAMA
di `src/*.py` — hasil render dari keduanya konsisten, cuma beda cara input opsinya.

## 1. Instalasi

```bash
cd podcast-clipper
python -m venv venv
# aktifkan venv:
#   Windows (cmd)        : venv\Scripts\activate.bat
#   Windows (PowerShell) : venv\Scripts\Activate.ps1
#   macOS/Linux           : source venv/bin/activate
pip install -r requirements.txt
```

**ffmpeg wajib ada di PATH sistem:**
- **Windows**: `winget install ffmpeg` (paling gampang), atau download dari
  [ffmpeg.org](https://ffmpeg.org/download.html) lalu tambahkan folder `bin`-nya ke
  PATH lewat *System Properties → Environment Variables*. Cek berhasil dengan buka
  cmd baru lalu ketik `ffmpeg -version`.
- **macOS**: `brew install ffmpeg`
- **Linux**: `sudo apt install ffmpeg` (Ubuntu/Debian) atau setara di distro lain

### Font (opsional, tapi disarankan)

Program pakai font **Poppins ExtraBold/Bold** untuk caption & hook card supaya mirip
gaya CapCut. Download gratis dari [Google Fonts](https://fonts.google.com/specimen/Poppins)
lalu taruh file `.ttf`-nya di `assets/fonts/`:

```
assets/fonts/Poppins-Bold.ttf
assets/fonts/Poppins-ExtraBold.ttf
```

Kalau tidak ada, program otomatis fallback ke font bold default sistem.

**Untuk fitur emoji otomatis di caption**, pastikan ada font emoji berwarna ter-install:
- Windows sudah ada bawaan (**Segoe UI Emoji**), biasanya langsung jalan
- macOS sudah ada bawaan (**Apple Color Emoji**)
- Linux: install `fonts-noto-color-emoji` (`sudo apt install fonts-noto-color-emoji`)

Kalau font emoji tidak ada, emoji mungkin muncul sebagai kotak putus-putus — caption
teks-nya tetap tampil normal, cuma emoji-nya yang tidak optimal.

## 2. Konfigurasi

```bash
cp .env.example .env
```

Isi minimal `ANTHROPIC_API_KEY` (atau API key provider AI lain pilihanmu — bisa
diisi langsung di Web UI juga, tidak wajib lewat `.env`). `PEXELS_API_KEY` opsional,
cuma untuk fitur B-roll asli.

## 3. Pemakaian

### 3a. Web UI — direkomendasikan

```bash
./run_webui.sh
# Windows:  run_webui.bat
# atau langsung di OS manapun:  python -m streamlit run webui/Main.py
```

Buka `http://localhost:8501` di browser. **Label antarmuka berbahasa Inggris.**
Ada 5 tab:

1. **⚡ Auto** — tempel link YouTube, tekan satu tombol, selesai. Semua setelan
   diambil dari tab lain, jadi hasil Auto tidak akan pernah berbeda dari Studio.
2. **🎞️ Studio** — ruang kerja utama, empat langkah bernomor dalam satu halaman:
   *Source & transcript* · *Find highlights* · *Look & sound check* ·
   *Render & download*.
   - **Trim manual per kandidat.** AI pandai menemukan momen mana yang menarik dan
     rutin meleset sepersekian detik soal di mana persisnya dimulai. Tiap kandidat
     punya kolom Start/End format `mm:ss.d` plus tombol nudge ±0,1 / ±0,5 detik.
     **Angka yang kamu ketik dipakai persis** saat render — tidak ada snap diam-diam.
     `Snap to words` tersedia sebagai tombol terpisah kalau kamu memang mau
     dirapikan ke batas kata. Preview ikut rentang hasil edit secara langsung.
   - **Look & sound check.** Menjawab pertanyaan yang dulu memaksamu pindah tab:
     apakah style cocok untuk klip INI, dan apakah level musiknya sudah pas.
     Tombolnya merender **satu frame klip itu lewat rantai render yang sebenarnya**
     — framing, `fit_zoom`, color grade, dan caption dari **kata asli** yang
     diucapkan di detik itu (bukan teks contoh seperti preview di tab Style).
     Di sebelahnya: ringkasan semua yang akan diterapkan, plus 6 pintasan yang
     paling sering ditimbang sebelum render (preset, Video size, color grade,
     musik on/off + track + level, SFX on/off + level). Pintasan itu menulis ke
     objek setelan yang **sama** dengan tab Style/Audio, disinkronkan dua arah.
3. **🎨 Style** — hanya urusan visual. Di permukaan: **Framing** (termasuk slider
   *Video size* untuk porsi layar), **Color**, **Captions**, **Camera motion**
   (punch-in + variasi ukuran shot), dan **Opening b-roll**. Yang jarang disentuh
   — hook card, filler/silence, ending/CTA, detail gerak kamera — dilipat di
   **Advanced**. Live preview di kanan langsung ikut berubah.
4. **🔊 Audio** — satu rumah untuk semua bunyi: saklar musik & sound effect beserta
   levelnya, pustaka file, tes kuota ElevenLabs, dan mode musik per-klip.
5. **⚙️ Settings** — provider AI (key disimpan terpisah per provider), slot provider
   custom, key Pexels/ElevenLabs, cookies YouTube, model Whisper, dan encoder.

**Sidebar hanya menampilkan status**, bukan tempat mengatur — supaya tidak ada dua
tempat yang mengubah hal yang sama.

Mau diakses dari HP/device lain di jaringan WiFi yang sama? `./run_webui.sh --network`
lalu buka `http://<IP-komputer>:8501` dari device lain.

### 3b. CLI (untuk automation/batch)

```bash
# dari file lokal
python main.py --input podcast.mp4 --clips 3

# dari link YouTube
python main.py --youtube-url https://youtu.be/xxxx --clips 5

# provider AI custom + fokus topik + filler/silence removal + split-screen
python main.py --input podcast.mp4 \
  --llm-provider openai --llm-model gpt-4o-mini \
  --custom-prompt "cari momen soal harga rumah" \
  --remove-filler-words --trim-silence \
  --reframe split --style-preset neon
```

```bash
# flag v9: atur porsi layar, matikan variasi shot, matikan kata kunci berwarna
python main.py --input podcast.mp4 --fit-zoom 1.4 --no-shot-variation --no-keyword-color
```

Lihat semua opsi: `python main.py --help`

Hasil akhir tiap clip: `output/clip01_FINAL.mp4`, dst, plus `output/metadata.json`
berisi judul, saran caption, dan hashtag tiap clip. Transkrip di-cache di
`temp/<nama_file>_transcript.json` (dipakai bareng oleh CLI & Web UI).

## Provider AI yang didukung

| Provider | Backend | Catatan |
|---|---|---|
| Anthropic (Claude) | SDK native | Default |
| OpenAI | OpenAI-compatible | — |
| Google Gemini | OpenAI-compatible | Pakai endpoint resmi Gemini yang OpenAI-compatible |
| Moonshot (Kimi) | OpenAI-compatible | — |
| DeepSeek | OpenAI-compatible | — |
| Qwen (DashScope) | OpenAI-compatible | — |
| Groq | OpenAI-compatible | — |
| OpenRouter | OpenAI-compatible | Akses banyak model dengan 1 API key |
| Ollama (lokal) | OpenAI-compatible | Jalankan `ollama serve` dulu, gratis & privat |
| Custom | OpenAI-compatible | Isi base URL provider lain (OneAPI, LiteLLM, Azure, dst) |

Ganti provider tinggal pilih dari dropdown sidebar — base URL & nama model default
otomatis terisi, API key & nama model bisa diedit manual.

## Cara kerja singkat (pipeline)

1. **Sumber video** — upload langsung, atau download otomatis dari link YouTube (`downloader.py`, via `yt-dlp`)
2. **Transkripsi** (`transcribe.py`) — Whisper lokal, timestamp per KATA
3. **Cari highlight** (`highlight_finder.py`) — AI (provider bebas pilih) scan
   transcript per window, opsional diarahkan pakai custom prompt, lalu ranking final
4. **Potong & bersihkan** (`trimmer.py`) — kalau diaktifkan, buang filler word &
   jeda diam berlebih, timestamp caption di-remap otomatis supaya tetap sinkron
5. **Reframe** (`reframe.py`) — ke vertikal 9:16: `fit` (blur bg), `crop` (follow
   wajah), atau `split` (2 speaker berdampingan)
6. **Caption per-kata** (`captions.py`) — animasi pop-in, kata penting beda warna,
   emoji otomatis di kata kunci
7. **Opening hook + closing CTA** (`hook_card.py`, `compose.py`) — overlay card
   dengan kalimat penasaran yang ditulis AI, ditambah CTA di akhir
8. Semua bagian digabung jadi 1 file final per clip

## Catatan khusus Windows

Program ini sudah ditulis & di-audit supaya jalan optimal di Windows, termasuk:
- **Escaping path ffmpeg**: path Windows (`C:\Users\...`) mengandung karakter `:`
  yang secara default bentrok dengan syntax filter ffmpeg — sudah ditangani lewat
  `utils.ffmpeg_escape_path()` di semua tempat yang relevan (caption burn-in, preview).
- **Sanitasi nama file**: nama file dari upload/download otomatis dibersihkan dari
  karakter yang tidak valid di Windows (`< > : " / \ | ? *`).
- **`run_webui.bat`** disediakan sebagai starter khusus Windows.
- Semua path internal pakai `pathlib.Path` (bukan concat string manual), jadi aman
  di semua OS.
- **yt-dlp** butuh ffmpeg untuk merge video+audio — pastikan ffmpeg sudah di PATH
  (lihat langkah instalasi di atas) sebelum pakai fitur link YouTube.

Kalau nemu masalah spesifik Windows yang belum tertangani, kabari — akan diperbaiki.

## Batasan & keputusan desain (jujur, bukan overclaim)

- **Mode `crop`** pakai detektor wajah DNN **YuNet** (`FaceDetectorYN`, model ONNX
  di `assets/models/`) dan mengikuti 1 wajah dominan — bukan active-speaker
  detection berbasis audio diarization seperti tool komersial (Opus Clip).
  Haar Cascade sudah tidak dipakai sejak OpenCV 5 menghapusnya dari namespace utama.
- **Mode `split`** pakai pendekatan *fixed split* (belah kiri/kanan tetap), BUKAN
  active-speaker AI dinamis yang otomatis switch fokus ke siapa yang lagi bicara.
  Cocok untuk podcast dengan speaker duduk tetap di posisi kiri/kanan (setup studio
  paling umum), tapi tidak akan mengikuti kalau speaker berpindah posisi.
- **Download YouTube sering kena HTTP 403.** Sudah diuji sungguhan (2026-08-18).
  YouTube memblokir sebagian *player client*. Program mencoba beberapa client
  berurutan: `default` dulu demi kualitas, lalu `android` sebagai jaring pengaman.
  Masalahnya `android` **hanya menyediakan 360p** — kalau di-render ke 1080×1920
  hasilnya buram, dan program akan memperingatkanmu saat itu terjadi.
  **Solusi sebenarnya: isi `cookiefile`** (ekspor cookies browser yang sudah login)
  di sidebar Web UI atau lewat `--cookiefile`. Itu membuka akses resolusi penuh.
- **Hak cipta b-roll.** Sumber `youtube` mengambil klip milik orang lain. Crop 9:16,
  zoom, dan color grading di program ini ada supaya footage **menyatu dengan gaya
  video** — bukan untuk menghindari klaim, dan memang tidak bisa: transformasi
  seperti itu tidak menghapus hak cipta dan tidak andal menghindari Content ID.
  Untuk jalur aman komersial, pakai sumber **Pexels** (CC0) atau folder lokal.
- **Emoji sekarang di-overlay sebagai PNG berwarna**, bukan lagi ditempel ke teks
  caption. Sebabnya: libass merender emoji **monokrom** dan seukuran huruf,
  sehingga praktis tidak terbaca sebagai emoji — itu keluhan "emote tidak berasa".
  Sejak v10 emoji dirender Pillow (`src/emoji_overlay.py`) pada ~16% lebar frame
  dengan animasi pop, lalu ditumpuk lewat filter yang sudah ada — tanpa pass
  encode tambahan. Kata yang dapat emoji dipilih LLM dalam panggilan yang **sama**
  dengan pemilihan kata kunci caption, jadi tidak menambah biaya API.
  Butuh font emoji berwarna: `setup_assets.py` mengunduh Noto Color Emoji (~10 MB),
  atau Segoe UI Emoji bawaan Windows sudah cukup. Kalau tidak ada, emoji dilewati
  dan statusnya kelihatan di panel **Asset health**.
- **BGM tidak diunduh otomatis** oleh `setup_assets.py`. Musik "bebas royalti" punya
  syarat berbeda-beda (atribusi, larangan monetisasi), jadi lebih jujur kalau kamu
  yang memilih. Lihat `assets/music/README.txt`.
- **Semua fitur aktif secara default kecuali closing/CTA.** BGM, SFX, punch-in,
  b-roll Pexels, trim, caption otomatis — semua hidup. Konsekuensinya render paling
  lambat (~40-50 detik per klip). Matikan `trim_silence` kalau butuh cepat.
- **`sfx_on_emphasis` DINYALAKAN sejak v10** (sebelumnya `False`). Itu penyebab
  utama "sound effect tidak terasa": hook, transition, dan cut ketiganya berbunyi
  di **4 detik pertama**, sehingga sisa 30-60 detik klip benar-benar tanpa satu pun
  sound effect. `sfx_gain_db` juga naik dari −5 ke −2 dB, karena `loudnorm` bekerja
  di premix dan mengintegrasi pelan sehingga transien pendek tertekan relatif
  terhadap suara bicara yang kontinu.
- **Klip pendek disaring.** Minimum 25 detik, dan klip di bawah 30 detik hanya lolos
  kalau skornya ≥ 8. Awal klip juga dimundurkan sampai kalimat utuh (maks 8 detik)
  supaya pertanyaan pemicunya ikut terbawa — klip yang mulai di tengah jawaban
  terasa menggantung.
- **Klip bersebelahan digabung otomatis** kalau tumpang tindih atau berjarak
  < 3 detik (batas gabungan `MAX_CLIP_SEC` = 90 detik). Ini dikerjakan di kode, bukan diserahkan
  ke prompt — LLM terbukti tetap memecah satu topik jadi dua walau sudah diminta
  tidak begitu. Atur lewat `merge_max_gap_sec`.
- **Ujung klip dimajukan sampai kalimat tuntas** (maks 6 detik), memanfaatkan
  tanda baca yang dibawa transkrip Whisper. Kalau tidak ada tanda baca dalam
  jendela itu, dipakai jeda bicara terdekat.
- **Aturan tanda baca saja tidak cukup, jadi ada pass refine (v10).**
  `_extend_to_sentence_end` berhenti di **titik PERTAMA** dalam jendela lookahead,
  padahal satu gagasan sering butuh dua sampai tiga kalimat — itulah sebab klip
  berhenti tepat sebelum punchline. `refine_batas_klip()` mengirim transkrip
  ±25 detik di sekitar kandidat lalu meminta model menentukan titik potong yang
  benar-benar memuat setup **dan** payoff. Satu panggilan murah per klip.
  Pengaman: hasil di luar rentang konteks yang dilihat model ditolak sebagai
  halusinasi, dan kegagalan apa pun jatuh ke batas hasil aturan. Matikan lewat
  `refine_boundaries` / `--no-refine-boundaries`.
- **Hook ditulis ulang setelah batas final (v10).** `hook_caption` bawaan ditulis
  saat scan window 8 menit, sebelum batas klip ada — jadi sering menggambarkan
  sesuatu yang ujungnya tidak masuk ke klip. `tulis_hook()` meminta 3 varian
  terhadap teks klip yang sebenarnya lalu memakai yang skornya tertinggi.
  Matikan lewat `rewrite_hook` / `--no-rewrite-hook`.
- **Trim jeda & filler AKTIF sejak v6.** Editor memangkas tanpa ampun, tapi ini
  menambah 2 pass encode. Render per klip naik dari ~12 detik jadi ~35 detik.
  Matikan lewat tab Kustomisasi Gaya kalau kecepatan lebih penting.
- **Punch-in dan SFX penekanan sekarang mengikuti kata kunci pilihan LLM.**
  Sebelumnya keduanya bersandar pada regex `_is_emphasis` yang cuma mengenali
  angka, nominal, dan segelintir kata — pada klip tanpa kata-kata itu, punch bisa
  muncul sekali atau tidak sama sekali. Sejak v10 sumbernya `highlight.keywords`
  (regex tetap jadi cadangan). Karena **sumbernya sama**, zoom dan bunyi jatuh di
  kata yang persis sama — itu yang membuatnya terbaca sebagai keputusan editing,
  bukan efek acak.
- **Mode `crop` butuh model YuNet.** OpenCV 5.0 menghapus `cv2.CascadeClassifier`
  dan tidak lagi memaketkan file XML haarcascade, jadi deteksi wajah sekarang memakai
  `FaceDetectorYN` (YuNet) yang butuh model ONNX ~232 KB. `setup_assets.py`
  mengunduhnya. Kalau modelnya tidak ada, mode `crop` turun ke center-crop statis
  dengan peringatan — render tidak pernah gagal karenanya.
- **Mode `crop` tidak bisa melipat pemotongan segmen** ke satu pass seperti `fit`
  dan `split`, karena deteksi wajahnya berjalan di file utuh sehingga ekspresi
  posisi crop-nya memakai timeline yang berbeda.
- Tidak ada auto-publish scheduler ke TikTok/IG/YouTube (butuh OAuth app registration
  per platform, di luar scope tool lokal ini), tidak ada export XML ke Premiere/DaVinci,
  tidak ada team workspace — semua ini fitur SaaS yang sengaja tidak diikuti karena
  tidak relevan untuk tool lokal single-user gratis seperti ini.
- Voiceover TTS untuk opening belum aktif by default, tapi bisa ditambah pakai
  `edge-tts` — tinggal generate audio & mix ke `build_opening()` di `compose.py`.

## Background music: kenapa tidak ada generator gratis yang bagus

Diselidiki langsung (2026-08-18), dan hasilnya perlu diketahui sebelum berharap:

| Opsi | Kenapa tidak dipakai |
|---|---|
| **MusicGen** (Meta) | Lisensinya **CC-BY-NC** — tidak boleh untuk konten yang dimonetisasi |
| **Stable Audio Open** | Maksimal **11 detik**, lisensi komersial perlu evaluasi terpisah |
| Pixabay API musik | Tidak ada endpoint musik (404) |
| Free Music Archive API | Sudah mati (404) |
| Jamendo API | Hidup, tapi tier gratisnya non-komersial |

Jadi urutan BGM-nya begini:

```
assets/music/<mood>/  →  assets/music/  →  ElevenLabs per-klip  →  pad prosedural
```

**Pustaka per-mood (v10).** `pick_bgm` dulu SELALU mengembalikan file pertama di
`assets/music/` urut abjad — artinya setiap klip dalam satu batch memakai lagu
yang sama persis, dan mood yang sudah dipilih LLM cuma dipakai untuk pad
prosedural (yang tidak pernah jalan selama ada file musik). Itu penyebab langsung
kesan "musiknya berulang".

Sekarang taruh lagu di subfolder mood — `tenang`, `hangat`, `tegang`, `gelap`,
`netral` — dan program memilih folder yang cocok dengan topik klip, lalu memutar
varian di dalamnya berdasarkan indeks klip (deterministik, jadi render ulang klip
yang sama menghasilkan musik yang sama). Tiga lagu per mood sudah cukup.

Pustaka lama tanpa subfolder tetap kebaca apa adanya, dan panel **Asset health**
akan memberi tahu kalau pustakamu masih datar. Punya langganan **Google AI Pro**?
Flow Music bisa dipakai membuat trek instrumental sendiri untuk mengisi folder ini
— lihat `assets/music/README.txt`.

Pad prosedural **jujur saja adalah ambient sederhana, bukan lagu** — tapi karena BGM
di sini diletakkan di −22 dB dan di-duck di bawah suara, pad justru sering lebih pas
daripada lagu penuh. Untuk kualitas terbaik, tetap taruh musikmu sendiri di
`assets/music/`. Matikan lewat `bgm_fallback_procedural` kalau tidak suka.

## Sound effect

```bash
python setup_assets.py --fix-sfx    # periksa level, buang yang senyap, buat ulang
```

Semua SFX dinormalisasi ke `loudnorm=I=-16` saat dibuat, dan file dengan puncak
di bawah **−40 dB ditolak otomatis**. Ini bukan teori: `pop.mp3` hasil generate
ElevenLabs pernah keluar dengan puncak **−68,7 dB** alias tidak berbunyi sama
sekali, sehingga klik transisi diam-diam hilang tanpa ada yang sadar.

## Mode pencarian highlight

Ada dua cara, dipilih di tab **⚡ Auto**:

| | Baca transkrip (default) | Gemini menonton video |
|---|---|---|
| Provider | semua (10 pilihan) | **hanya Gemini** |
| Sumber | file lokal atau YouTube | **hanya link YouTube publik** |
| Yang dilihat AI | teks transkrip | video utuh: ekspresi, gestur, konteks visual |
| Biaya | murah | ~**424.000 token** per video |
| Waktu | detik | 30–130 detik (server sering sibuk, ada retry otomatis) |

Diverifikasi 2026-08-18: endpoint OpenAI-compatible **menolak** input video
(`Invalid content part type: video_url`), jadi mode kedua memakai SDK native
`google-genai` dan otomatis dinonaktifkan untuk provider lain.

**Perubahan v10.** Daftar model tidak lagi ditulis mati di kode: diambil langsung
dari endpoint `/models` milik API key-mu (`gemini_video.daftar_model()`), jadi
tidak pernah basi. Daftar hardcode sebelumnya menyebabkan dua masalah sekaligus —
model baru tidak bisa dipilih, dan model yang sudah ditarik Google tetap
ditawarkan lalu gagal HTTP 404 saat dipakai. Ditambahkan juga
`find_highlights_from_file()` yang mengunggah lewat File API, sehingga video
lokal (bukan cuma YouTube publik) ikut bisa "ditonton". Retry sekarang juga
menangani HTTP 429 dengan jeda lebih panjang, karena kuota free tier dihitung
per menit.

**Whisper tetap jalan di kedua mode.** Caption per-kata butuh timestamp level kata
yang tidak diberikan Gemini. Jadi mode video memperbaiki *pemilihan momen*, bukan
memangkas waktu transkripsi.

## Struktur output

```
output/
└── Untung Maut - Kenapa Pejabat Blunder/
    ├── clip01 - Kenapa Pejabat Blunder Dibilang Strategi.mp4
    ├── clip02 - Pemimpin Ngeluh, Rakyat Ngadu ke Siapa.mp4
    └── metadata.json
```

Folder dinamai judul YouTube aslinya, dan **bahan editing otomatis dihapus** begitu
file final jadi — hanya video siap posting yang tersisa.

Pengaman: penghapusan hanya berjalan kalau file final benar-benar ada dan ukurannya
wajar. Kalau render gagal di tengah, bahan sengaja ditinggal supaya bisa diperiksa.
Pakai `--keep-intermediates` untuk selalu menyimpannya, atau `--no-subfolder` kalau
mau hasil langsung di `output/`.

## Audio: ElevenLabs (opsional, berbayar)

Isi `ELEVENLABS_API_KEY` di `.env` — key asli **diawali `sk_`**. ID key tidak bisa
dipakai; program akan bilang begitu lewat tombol **Tes Koneksi** di tab Pengaturan.

```bash
python setup_assets.py --el-sfx-only   # 8 sound effect (jalan di plan FREE)
python setup_assets.py --elevenlabs    # musik + SFX (musik BUTUH plan berbayar)
```

Batasan yang sudah diverifikasi (2026-08-18):

- **Sound effect** tersedia di semua plan, termasuk free.
- **Musik** menolak akun free: `HTTP 402 - Music API is not available for free users`.
  Alternatif gratis: taruh file musikmu sendiri di `assets/music/`.

Kedua perintah di atas **minta konfirmasi** dulu dan menampilkan berapa panggilan API
yang akan dipakai. Tanpa flag `--elevenlabs`, program tidak pernah menyentuh API-nya.

Mode per-klip (`--audio-source elevenlabs_perclip`) membuat BGM baru sesuai topik tiap
klip, dengan prompt yang ditulis AI. Hasilnya di-cache berdasarkan hash prompt di
`temp/el_cache/`, jadi render ulang klip yang sama **tidak** memanggil API lagi.

## Setup aset (font, sound effect & model)

```bash
python setup_assets.py          # font Poppins + SFX sintetis + model deteksi wajah
# Windows: klik run_setup.bat
```

- **Font** diunduh dari Google Fonts (lisensi OFL, bebas komersial).
- **SFX disintesis lokal dengan ffmpeg** — tanpa jaringan, tanpa beban lisensi.
  Kalau punya pack sendiri, tinggal timpa file di `assets/sfx/`.
- Aman dijalankan berulang (idempoten lewat sha256) dan **selalu `exit 0`**:
  aset yang gagal tidak menghalangi render, semuanya punya fallback.
- `python setup_assets.py --offline` melewati semua akses jaringan.

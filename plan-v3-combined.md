# Plan v3 (gabungan): Link YouTube + Bebas Pilih AI + 5 fitur ala Opus Clip

Gabungan dari `plan-v2-ytdlp-multiprovider.md` (belum dieksekusi) + hasil diskusi
perbandingan dengan Opus Clip. Ini plan FINAL yang akan dieksekusi — mencakup semua
yang dibahas sejauh ini.

## Ringkasan fitur yang akan ditambah

| # | Fitur | Terinspirasi dari | Effort |
|---|---|---|---|
| 1 | Input link YouTube -> download via yt-dlp | Opus Clip (paste link) + permintaan awal | Sedang |
| 2 | Bebas pilih AI provider (Anthropic/OpenAI/Gemini/dst) | MoneyPrinterTurbo | Sedang |
| 3 | Prompt highlight custom ("ClipAnything"-style) | Opus Clip | Kecil |
| 4 | Filler word & silence removal | Opus Clip | Besar |
| 5 | Split-screen 2 speaker | Opus Clip (active speaker) | Sedang |
| 6 | Caption style presets ("brand kit" ringan) | Opus Clip | Kecil |
| 7 | Emoji otomatis di caption | Opus Clip | Kecil |

Tidak jadi ditambah (sudah disepakati sebelumnya): auto-publish scheduler, export
XML Premiere/DaVinci, team workspace — tidak relevan untuk tool lokal single-user.

---

## 1. Link YouTube + yt-dlp

- Modul baru `src/downloader.py`:
  `download_youtube(url, out_dir, progress_cb=None) -> path_video`
  Pakai `yt-dlp` Python API (`YoutubeDL` class) dengan `progress_hooks` supaya bisa
  update progress bar di UI. Format target: mp4 h264+aac (paling kompatibel dengan
  pipeline ffmpeg kita), resolusi maks 1080p (tidak perlu lebih, toh nanti di-reframe).
- Validasi URL sederhana (regex `youtube.com|youtu.be`) sebelum manggil yt-dlp.
- Error handling: video private/region-locked/age-restricted -> pesan error jelas ke UI.
- **UI** (`webui/components/tab_upload.py`): radio "Upload File" / "Link YouTube".
  Kalau pilih Link YouTube: text input URL + tombol Download + progress bar. Setelah
  selesai, alur lanjut sama persis seperti upload file (video player muncul, tombol
  transkripsi muncul).
- **CLI**: `main.py` tambah `--youtube-url` sebagai alternatif `--input`.
- ⚠️ **Batasan pengujian**: sandbox saya tidak punya akses ke domain YouTube, jadi
  saya cuma bisa pastikan kode & API call-nya benar, tidak bisa tes download
  sungguhan di sini (sudah dijelaskan sebelumnya).

## 2. Bebas pilih AI provider

- Modul baru `src/llm_client.py`:
  - `chat(system, messages, provider_config) -> str` — satu fungsi generic
  - 2 backend: `anthropic` (SDK native, sudah ada) dan `openai_compatible`
    (SDK `openai`, base_url bisa diganti)
  - Daftar preset (dropdown UI): Anthropic, OpenAI, Google Gemini, Moonshot, DeepSeek,
    Qwen, Groq, OpenRouter, Ollama (lokal), Custom
- `src/highlight_finder.py` direfactor supaya manggil `llm_client.chat(...)`
  menggantikan `anthropic.Anthropic()` langsung. Prompt & parsing JSON tidak berubah.
- **UI** (`webui/components/sidebar.py`): dropdown provider + field API key/base
  URL/model yang muncul dinamis sesuai provider terpilih.
- **CLI**: `--llm-provider`, `--llm-base-url`, `--llm-model`, `--llm-api-key`.

## 3. Prompt highlight custom (ala ClipAnything)

- `highlight_finder.find_highlights()` dapat parameter baru `custom_prompt: str = None`.
  Kalau diisi, disisipkan ke `SYSTEM_PROMPT_SCAN` sebagai instruksi tambahan:
  > "Fokus khusus ke: {custom_prompt}. Selain kriteria umum di atas, PRIORITASKAN
  > momen yang berkaitan dengan topik/instruksi ini."
- **UI** (`tab_highlights.py`): text input opsional "Fokus ke topik tertentu (opsional)"
  dengan placeholder contoh: *"tiap kali bahas soal harga rumah"*, *"momen paling lucu"*,
  *"bagian yang menyebutkan angka/statistik"*.
- Tanpa diisi, perilaku tetap sama seperti sekarang (virality generik).

## 4. Filler word & silence removal

Bagian paling kompleks. Karena kita SUDAH punya timestamp per-kata dari Whisper,
ini bisa dibangun murni dari data yang sudah ada (tidak butuh model baru).

- Modul baru `src/trimmer.py`:
  - `find_cuts(words, style) -> List[(start,end)]` — cari 2 jenis rentang untuk dipotong:
    1. **Filler word**: kata yang cocok dengan daftar filler (`um, eh, emm, hmm, anu, ee`
       — bisa diedit user) -> seluruh durasi kata itu jadi rentang potong
    2. **Silence berlebih**: jeda antar kata > `silence_threshold_sec` (default 0.6s)
       -> potong BAGIAN TENGAH jeda, sisakan `silence_keep_sec` (default 0.15s) di
       tiap ujung supaya tidak terasa seperti jump-cut kasar
  - `apply_cuts(video_path, words, cuts, out_path) -> (new_video_path, new_words)`
    — potong video pakai filter `trim`+`concat` ffmpeg (per segmen yang DIPERTAHANKAN,
    bukan yang dibuang), lalu **remap semua timestamp kata** yang tersisa supaya
    caption tetap sinkron persis dengan audio yang sudah dipendekkan.
- Ditempatkan di pipeline SEBELUM reframe (beroperasi di `raw_cut`, sebelum jadi
  vertikal), supaya semua langkah setelahnya (reframe, caption, opening, closing)
  otomatis pakai video & timestamp yang sudah bersih.
- **StyleOptions baru**: `remove_filler_words`, `filler_words` (teks dipisah koma),
  `trim_silence`, `silence_threshold_sec`, `silence_keep_sec`.
- **UI** (`tab_style.py`): toggle "Buang filler words" + toggle "Pangkas jeda diam"
  + slider threshold, di bawah section caption. Preview di panel kanan menampilkan
  estimasi berapa detik yang akan terpotong dari clip contoh.
- ⚠️ Ini FITUR PALING BERISIKO secara teknis (paling banyak edge-case: kata di
  awal/akhir clip, cut yang overlap, dst) — saya akan uji dengan transcript dummy
  yang sengaja berisi filler words + jeda panjang untuk pastikan hasilnya benar
  sebelum dianggap selesai.

## 5. Split-screen 2 speaker

- Alih-alih active-speaker AI tracking penuh (butuh diarization audio, kompleks &
  berat), saya pakai pendekatan **fixed split** yang jadi standar de-facto banyak
  clipper tool untuk layout podcast 2-orang duduk berdampingan (persis seperti
  video referensi kamu yang trader podcast): frame asli dibelah dua **kiri/kanan**,
  masing-masing di-crop & di-scale mengisi **atas/bawah** dari kanvas 9:16.
- Fungsi baru `reframe_split()` di `src/reframe.py`, jadi opsi ke-3 di `reframe_mode`
  (`fit` / `crop` / `split`).
- ⚠️ **Batasan**: ini TIDAK dinamis mengikuti siapa yang lagi ngomong (beda dari
  Opus Clip yang pakai active-speaker detection) — asumsinya speaker posisinya
  tetap kiri/kanan sepanjang clip (paling umum di setup podcast studio). Kalau
  kamu butuh yang benar-benar dinamis ikut siapa lagi bicara, itu perlu audio
  diarization terpisah — bisa jadi iterasi berikutnya kalau diperlukan.
- **UI**: radio mode reframe di `tab_style.py` nambah opsi "split", dengan live
  preview yang sama seperti mode lain.

## 6. Caption style presets ("brand kit" ringan)

- File baru `src/presets.py`: beberapa preset siap pakai, tiap preset = dict
  override sebagian field `StyleOptions` (warna, font size, hook style, dst):
  - **"Merah Berita"** — ala video referensi 1 (badge merah, box putih-hitam)
  - **"Teal Podcast"** — ala video referensi 2 (quote icon teal, box hitam-putih)
  - **"Bold Kuning"** — caption kuning tebal, kontras tinggi
  - **"Minimal Putih"** — bersih, putih polos, tanpa banyak warna
  - **"Neon"** — aksen cyan/magenta, gaya gaming/energic
- **UI** (`tab_style.py`): dropdown "Preset gaya" di paling atas — pilih preset
  langsung override semua slider/color picker di bawahnya (tapi user tetap bisa
  edit manual sesudahnya, preset cuma starting point).

## 7. Emoji otomatis di caption

- `src/captions.py`: tambah kamus kata-kunci -> emoji (mis. `rp/juta/miliar/uang`
  -> 💰, `gila/parah/gokil` -> 😱, kalimat tanya -> 🤔, `wow/gokil banget` -> 🔥).
  Saat bangun tiap grup kata caption, kalau ada kata yang cocok kamus, tambahkan
  1 emoji di akhir grup itu (maks 1 per grup, supaya tidak ramai).
- **StyleOptions baru**: `caption_auto_emoji: bool = True` (bisa dimatikan).
- ⚠️ **Catatan teknis jujur**: render emoji berwarna di ASS/libass tergantung font
  emoji yang ter-install di sistem (mis. Noto Color Emoji). Kalau tidak ada, emoji
  bisa muncul sebagai kotak putus-putus ("tofu"). Saya akan cek font apa yang
  tersedia di environment ini, dan catat di README kalau perlu install font
  tambahan di komputer user untuk hasil optimal.

---

## File yang akan ditambah/diubah — daftar lengkap

```
src/
├── downloader.py         # BARU - wrapper yt-dlp
├── llm_client.py           # BARU - abstraksi multi-provider
├── trimmer.py                # BARU - filler word & silence removal
├── presets.py                  # BARU - caption style presets
├── style.py                      # DIUBAH - field baru (filler/silence/emoji)
├── highlight_finder.py             # DIUBAH - pakai llm_client + custom_prompt
├── captions.py                       # DIUBAH - auto-emoji per grup kata
├── reframe.py                          # DIUBAH - tambah reframe_split()
└── compose.py                            # DIUBAH - alur baru: trim -> reframe -> caption

webui/
├── state.py                 # DIUBAH - state provider AI, dsb
└── components/
    ├── sidebar.py              # DIUBAH - dropdown provider dinamis
    ├── tab_upload.py             # DIUBAH - toggle Upload/Link YouTube
    ├── tab_highlights.py           # DIUBAH - field custom prompt
    └── tab_style.py                   # DIUBAH - preset dropdown, split mode,
                                           toggle filler/silence, live preview update

main.py                       # DIUBAH - flag CLI baru untuk semua di atas
requirements.txt                # DIUBAH - tambah yt-dlp, openai
.env.example                      # DIUBAH - field provider & preset baru
README.md                           # DIUBAH - dokumentasi semua fitur baru
```

## Urutan eksekusi

1. `src/llm_client.py` + refactor `highlight_finder.py` (termasuk custom_prompt) —
   test pakai Anthropic key yang sudah terbukti jalan, pastikan tidak regresi
2. `src/downloader.py` — test import & struktur (tidak bisa full network test)
3. `src/trimmer.py` — bagian paling riskan, test menyeluruh pakai transcript dummy
   berisi filler word & jeda panjang buatan, verifikasi video & caption tetap sinkron
4. `src/reframe.py` tambah `reframe_split()` — test render & screenshot hasilnya
5. `src/presets.py` + `src/captions.py` (auto-emoji) — test render visual
6. Update `src/compose.py` menggabungkan urutan baru (trim sebelum reframe)
7. Regression test penuh: pipeline lama (tanpa fitur baru aktif) HARUS tetap
   menghasilkan output identik seperti sebelumnya
8. Update semua komponen `webui/` + `main.py` CLI
9. Test UI menyeluruh via Playwright (screenshot tiap tab, coba beberapa kombinasi
   preset/toggle)
10. Update `README.md`, zip, present

## Estimasi risiko

- **Rendah risiko, aman**: custom prompt, presets, emoji, provider selector
- **Risiko sedang**: split-screen (perlu tes visual beberapa kali biar proporsinya pas)
- **Risiko lebih tinggi**: filler/silence trimming (matematika remap timestamp harus
  presisi, banyak edge case) — akan saya uji paling ketat, dan kalau ada kasus yang
  tidak bisa saya buat sempurna dalam waktu wajar, saya akan jujur laporkan
  keterbatasannya alih-alih diam-diam ship yang setengah jadi.

---
Kalau plan ini sudah oke, saya lanjut eksekusi dari langkah 1. Kasih tahu kalau ada
yang mau dikurangi/ditambah/diubah urutan prioritasnya.

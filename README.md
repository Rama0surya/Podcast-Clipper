# Podcast Clipper 🎬

Ubah podcast panjang jadi klip vertikal 9:16 siap posting ke TikTok / Reels /
Shorts. Tempel link YouTube, AI mencari momen terbaiknya, kamu yang menentukan
gayanya.

> Dokumentasi teknis lengkap (arsitektur, semua flag CLI, catatan lisensi,
> batasan per-modul) ada di **[docs/README-lengkap.md](docs/README-lengkap.md)**.

---

## Fitur

**Otomatis dari link**
- Download YouTube (`yt-dlp`) atau pakai file lokal
- Transkripsi Whisper lokal dengan timestamp per kata
- AI mencari momen paling layak jadi klip — bebas pilih provider: Anthropic,
  OpenAI, Gemini, DeepSeek, Groq, OpenRouter, Qwen, Moonshot, Ollama, atau
  endpoint OpenAI-compatible milikmu sendiri
- **Titik potong dinilai ulang per klip** supaya setup dan punchline sama-sama
  ikut — aturan tanda baca saja berhenti di titik pertama, padahal satu gagasan
  sering butuh 2-3 kalimat
- **Hook ditulis ulang** setelah batas klip final, 3 varian lalu ambil yang terkuat
- Opsi khusus Gemini: kirim link YouTube langsung, modelnya **menonton** videonya

**Hasil video**
- Reframe 9:16: `fit` (background blur), `crop` (mengikuti wajah), `split` (2 orang)
- **Video mengisi ~54% layar**, bukan 32% — band video di-zoom dan posisinya
  mengikuti wajah pembicara
- Caption per-kata animasi pop-in, **kata kunci beda warna** di tengah kalimat
- **Emoji berwarna berukuran besar** di-overlay pada kata kunci (bukan glif
  monokrom seukuran huruf seperti sebelumnya)
- Gerak kamera: punch-in di kata penting + pergantian shot lebar ↔ ketat
- **Punch-in dan sound effect jatuh di kata yang sama** — keduanya mengikuti kata
  kunci pilihan AI, jadi terbaca sebagai keputusan editing, bukan efek acak
- Color grading (5 preset), opening hook card, closing loop-back + CTA
- B-roll pembuka otomatis dari Pexels / YouTube / folder lokal
- Musik latar **dipilih per mood** dari `assets/music/<mood>/`, dengan *ducking*
  otomatis dan sound effect di titik penting
- Loudness −14 LUFS (standar sosmed), encode NVENC kalau ada GPU NVIDIA

**Kontrol manusia**
- **Trim manual tiap kandidat** — kolom `mm:ss.d` + tombol nudge ±0,1 / ±0,5 detik.
  Angka yang kamu ketik dipakai persis; `Snap to words` tersedia kalau diperlukan
- **Look & sound check** — lihat satu frame klip lewat rantai render sungguhan
  sebelum memutuskan render penuh
- Buang filler word ("um", "eh", "anu") dan jeda diam berlebih
- Preset gaya 1-klik, atau atur manual semua warna, font, dan posisi

---

## Instalasi

Butuh **Python 3.10+** dan **ffmpeg** di PATH.

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install -r requirements.txt
python setup_assets.py         # font, sound effect, model deteksi wajah
```

Lalu salin `.env.example` jadi `.env` dan isi API key yang kamu punya
(minimal satu provider AI; Pexels dan ElevenLabs opsional).

---

## Cara pakai

### Web UI — cara yang disarankan

```bash
run_webui.bat            # Windows
./run_webui.sh           # macOS / Linux
```

Buka `http://localhost:8501`. Ada 5 tab (label antarmuka berbahasa Inggris):

| Tab | Isinya |
|---|---|
| **⚡ Auto** | Tempel link, tekan satu tombol, selesai |
| **🎞️ Studio** | Ruang kerja utama — 4 langkah, lihat di bawah |
| **🎨 Style** | Framing, warna, caption, gerak kamera, b-roll |
| **🔊 Audio** | Musik, sound effect, level, pustaka file |
| **⚙️ Settings** | Provider AI, API key, Whisper, encoder |

**Alur di tab Studio:**

1. **Source & transcript** — upload file atau tempel link YouTube, lalu transkripsi
2. **Find highlights** — AI mencari kandidat. Tonton preview tiap kandidat, geser
   titik awal/akhir sampai pas, edit saran caption
3. **Look & sound check** — render **satu frame** klip itu lewat rantai render
   sungguhan untuk memastikan framing, warna, dan caption sudah cocok. Level musik
   dan SFX bisa disetel di sini juga
4. **Render & download** — render semua klip terpilih, lalu unduh

Hasil masuk ke `output/<judul podcast>/clip01 - Topik.mp4`, plus `metadata.json`
berisi saran caption dan hashtag. Bahan editing sementara dihapus otomatis.

### CLI — untuk automation

```bash
# dari file lokal
python main.py --input podcast.mp4 --clips 3

# dari link YouTube
python main.py --youtube-url https://youtu.be/xxxx --clips 5

# atur gaya
python main.py --input podcast.mp4 \
  --llm-provider openai --llm-model gpt-4o-mini \
  --custom-prompt "cari momen soal harga rumah" \
  --remove-filler-words --trim-silence --style-preset neon
```

Semua opsi: `python main.py --help`

---

## Yang perlu kamu tahu sejak awal

- **Download YouTube sering dibatasi 360p** kalau tanpa cookies. Isi
  `cookiefile` di tab Settings untuk membuka resolusi penuh — kalau tidak, hasil
  render ke 1080×1920 akan terlihat buram (program akan memperingatkan).
- **B-roll dari YouTube memakai klip milik orang lain.** Crop, zoom, dan grading
  di program ini ada supaya footage menyatu dengan gaya video — **bukan** untuk
  menghindari klaim hak cipta, dan memang tidak bisa. Untuk monetisasi, pakai
  **Pexels** (default) atau folder lokalmu sendiri.
- **Musik tidak diunduh otomatis.** Taruh sendiri di `assets/music/<mood>/`
  (`tenang`, `hangat`, `tegang`, `gelap`, `netral`) — syarat lisensi musik "bebas
  royalti" berbeda-beda, jadi pilihannya ada di tanganmu. **Kalau semua file
  ditaruh datar tanpa subfolder mood, setiap klip akan memakai lagu yang sama
  persis.** Panel *Asset health* di tab Settings akan memberi tahu kalau itu
  terjadi. Lihat `assets/music/README.txt`.
- **Emoji butuh font emoji berwarna.** `python setup_assets.py` mengunduh Noto
  Color Emoji (~10 MB); di Windows, Segoe UI Emoji bawaan sistem sudah cukup.
  Tanpa itu emoji dilewati diam-diam.
- **Punya GPU NVIDIA?** Isi `.env` dengan `WHISPER_MODEL_SIZE=large-v3`,
  `WHISPER_DEVICE=cuda`, `WHISPER_COMPUTE_TYPE=float16`. Akurasi transkrip
  menentukan kualitas pemilihan momen dan teks caption, bukan cuma kecepatan.
- **API key disimpan di `.env`** dan `custom_providers.json` sebagai teks biasa.
  Keduanya sudah masuk `.gitignore`; jangan pindahkan ke folder yang dibagikan.
- **Semua fitur aktif secara default kecuali closing/CTA**, jadi render paling
  lengkap (~25-50 detik per klip). Matikan `trim_silence` kalau butuh lebih cepat.

---

## Struktur singkat

```
main.py              CLI
webui/               Web UI Streamlit (Main.py + components/)
src/                 Pipeline: transcribe, highlight_finder, reframe,
                     captions, compose, audio_design, broll, motion, ...
assets/              font, musik, sound effect, model deteksi wajah
output/<judul>/      hasil render + metadata.json
docs/                dokumentasi lengkap
```

Web UI dan CLI memanggil fungsi `src/*` yang **sama persis**, jadi hasilnya tidak
akan pernah berbeda.

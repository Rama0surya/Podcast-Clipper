# Plan: Web UI untuk Podcast Clipper (ala MoneyPrinterTurbo)

## 0. Riset singkat pembanding
MoneyPrinterTurbo pakai **Streamlit** sebagai web UI (`webui/Main.py`, port 8501),
dengan sidebar untuk pengaturan global (provider LLM, TTS, dll), area utama untuk
workflow step-by-step, progress/log real-time, dan dialog settings terpisah. Struktur
ini yang akan ditiru pendekatannya (bukan kode-nya) untuk Podcast Clipper.

## 1. Tujuan
Tambahkan **web UI** di atas pipeline yang sudah ada (`src/*.py`), supaya user bisa:
- Upload video podcast & jalankan seluruh pipeline lewat browser (tanpa command line)
- Lihat & pilih highlight yang ditemukan Claude (bukan cuma auto-terima semua)
- **Bebas kustomisasi** semua aspek visual (bukan cuma edit `.env` lalu restart):
  reframe mode, gaya hook card, warna, font size caption, posisi, teks closing/CTA, dst
- Lihat **live preview** hasil kustomisasi sebelum render penuh
- Render, preview video hasil, dan download langsung dari browser

CLI (`main.py`) tetap dipertahankan apa adanya untuk kebutuhan batch/automation -
web UI jadi *tambahan* interface, bukan pengganti.

## 2. Tech stack
**Streamlit** — alasan: sama seperti referensi, setup cepat, komponen bawaan
(file uploader, slider, color picker, video player, progress bar) pas banget buat
kebutuhan tool ini, dan gampang dijalankan lokal (`streamlit run webui/Main.py`).

## 3. Struktur menu (mirip pola MoneyPrinterTurbo: sidebar settings + workflow utama)

```
Sidebar (selalu terlihat - "⚙️ Pengaturan Global")
├── API Key Anthropic (wajib)
├── API Key Pexels (opsional, untuk B-roll)
├── Model Claude (dropdown)
├── Model Whisper: tiny/base/small/medium/large-v3 (dropdown) + device cpu/cuda
├── Bahasa transcript
└── Resolusi output (1080x1920 default, bisa ubah)

Area utama - 4 tab berurutan (workflow step-by-step):

Tab 1: 📤 Upload & Transkrip
  - File uploader (mp4/mov/mkv)
  - Tombol "Mulai Transkripsi" -> progress bar + status text
  - Preview transcript hasil (text area, collapsible)
  - Cache: kalau file sama sudah pernah ditranskrip, tawarkan pakai cache

Tab 2: 🔍 Cari Highlight
  - Slider "Jumlah clip" (1-10), slider "Skor minimum" (1-10)
  - Tombol "Cari Highlight dengan AI"
  - Hasil ditampilkan sebagai card per kandidat: judul, hook caption, skor,
    durasi, checkbox pilih/tidak, tombol edit manual (ubah start/end/hook text
    kalau user mau override AI)

Tab 3: 🎨 Kustomisasi Gaya  <-- INI BAGIAN "bebas kustomisasi"
  - Reframe: radio "fit" (blur background) / "crop" (auto-follow wajah)
    -> live preview 1 frame dari video upload dengan style terpilih
  - Opening hook card: radio "quote" / "label"
    -> live preview render PNG langsung (pakai hook_card.py, instan)
    -> input teks hook manual (override AI) opsional
    -> color picker warna aksen/badge
  - Caption per-kata: slider font size, slider jumlah kata per grup,
    color picker warna utama & warna emphasis, slider posisi vertikal
    -> live preview render contoh caption di atas 1 frame video
  - Closing/CTA: toggle aktif/nonaktif, text input teks CTA, color picker,
    slider durasi
  - Tombol "Simpan sebagai default" (opsional, tulis ke .env)

Tab 4: 🚀 Render & Download
  - Ringkasan: berapa clip dipilih, style apa yang dipakai
  - Tombol "Render Semua"
  - Progress per clip (step: potong -> reframe -> caption -> opening -> closing -> gabung)
  - Setelah selesai: video player preview tiap clip + tombol download
  - Metadata (suggested caption & hashtag dari Claude) ditampilkan, siap copy-paste
```

## 4. Perubahan teknis pada kode yang sudah ada
Modul `src/*.py` saat ini banyak baca default langsung dari `config.py` (hasil dari
`.env`). Supaya UI bisa override nilai-nilai itu **per sesi/per klik**, tanpa perlu
edit `.env` + restart app, fungsi-fungsi berikut akan sedikit di-refactor jadi
menerima parameter eksplisit (dengan default tetap dari `config.py`, jadi CLI lama
tidak berubah perilakunya):
- `src/captions.py` (`build_ass`) — sudah cukup fleksibel, tinggal pastikan semua
  parameter visual bisa di-pass
- `src/hook_card.py` — tambah parameter warna/label yang saat ini hardcode
- `src/compose.py` — teruskan semua parameter kustomisasi dari UI ke pemanggilan
  `captions`/`hook_card`/`reframe`
- `src/reframe.py` — tidak banyak berubah, sudah menerima `mode` sebagai parameter

Tidak ada perubahan struktur besar/breaking change ke pipeline inti.

## 5. File baru yang akan dibuat

```
webui/
├── Main.py                # entry point streamlit, gabungin semua tab
├── state.py                # helper session_state (default values, get/set)
├── pipeline_runner.py        # wrapper src/* dengan callback progress buat UI
└── components/
    ├── sidebar.py
    ├── tab_upload.py
    ├── tab_highlights.py
    ├── tab_style.py           # termasuk semua live-preview
    └── tab_render.py

run_webui.sh                 # script starter (mirip webui.sh di referensi)
run_webui.bat                 # versi Windows
```//
`requirements.txt` akan ditambah: `streamlit`

## 6. Live preview — bagaimana caranya
Supaya user "bebas kustomisasi" dan langsung lihat hasilnya tanpa render clip penuh
(yang lambat), preview dibuat ringan:
- **Hook card / CTA card**: render PNG langsung pakai `hook_card.py` tiap ada
  perubahan slider/warna (instan, <1 detik) → ditampilkan pakai `st.image`
- **Caption style**: ambil 1 frame dari video yang diupload + burn 1 baris contoh
  caption pakai setting terbaru → `st.image`
- **Reframe mode**: ambil 1 frame asli, terapkan filter fit/crop, tampilkan
  side-by-side → `st.image`

Render video penuh (butuh ffmpeg encode, lebih lambat) baru dilakukan pas user
klik tombol "Render" di Tab 4.

## 7. Batasan yang perlu di-notice ke user
- Proses transkripsi & render tetap butuh waktu (tergantung panjang podcast &
  spek komputer) — di UI ditampilkan progress bar & status text supaya jelas
  lagi di step mana, bukan freeze tanpa keterangan.
- Streamlit berjalan lokal (`localhost:8501`); kalau mau diakses dari device lain
  di jaringan yang sama, perlu jalankan dengan flag `--server.address 0.0.0.0`
  (akan didokumentasikan di README).
- API key tetap perlu diisi sendiri oleh user (Anthropic wajib, Pexels opsional) —
  UI cuma nyimpen di session, tidak dikirim kemana-mana selain ke API resminya.

## 8. Urutan eksekusi
1. Refactor kecil di `src/*.py` supaya semua parameter visual bisa di-override
2. Bikin `webui/state.py` + `webui/pipeline_runner.py`
3. Bikin tiap komponen tab satu-satu (upload → highlights → style+preview → render)
4. Rakit `webui/Main.py`
5. Test jalanin app di sandbox, screenshot tiap tab untuk verifikasi visual
6. Update `README.md` (cara install streamlit, cara jalanin webui)
7. Zip ulang project & present ke user

---
Mohon dicek dulu — kalau plan ini sudah sesuai, saya lanjut eksekusi dari langkah 1.
Kalau ada bagian yang mau diubah (misal urutan tab, ada menu yang kurang, atau mau
tambah dark mode / bahasa Inggris toggle seperti di referensi), tinggal bilang saja.

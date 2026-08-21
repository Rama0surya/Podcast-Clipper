# Plan v2: Download via link YouTube (yt-dlp) + Bebas Pilih AI Provider (ala MoneyPrinterTurbo)

Lanjutan dari `plan-v1-webui.md` (sudah selesai & jalan: Web UI Streamlit dengan 4 tab,
live preview, kustomisasi visual penuh). Plan ini fokus ke 2 fitur baru yang diminta:

1. Input link YouTube -> download otomatis via `yt-dlp`
2. Bebas pilih AI agent/API (bukan cuma Claude/Anthropic) — ala provider selector di MoneyPrinterTurbo

## 1. Riset pembanding: bagaimana MoneyPrinterTurbo handle multi-provider?

MoneyPrinterTurbo (per Agustus 2026) support provider berikut lewat `config.toml` +
dropdown di WebUI: OpenAI, Anthropic, Moonshot, Azure, Qwen, DeepSeek, Gemini, Ollama,
Groq, MiniMax, ERNIE, ModelScope, OneAPI, Cloudflare, LiteLLM, AI/ML API, Pollinations,
dan beberapa lainnya. Arsitekturnya: **FastAPI backend** (port 8080, expose REST API +
`/docs`) dipanggil oleh **Streamlit WebUI** (port 8501) sebagai client HTTP.

## 2. Keputusan desain (mohon dikonfirmasi)

### 2a. Provider LLM — pendekatan generic OpenAI-compatible client
Daripada integrasi SDK terpisah untuk belasan provider (berat di maintenance untuk
manfaat yang tipis), saya pakai pendekatan yang **sama seperti kebanyakan provider itu
sendiri mendokumentasikan diri**: hampir semua (OpenAI, Moonshot, DeepSeek, Qwen, Groq,
Ollama, OpenRouter, dst) expose endpoint yang **kompatibel dengan format OpenAI API** —
termasuk Gemini sekarang juga punya endpoint OpenAI-compatible resmi dari Google.

Jadi cukup **2 backend client**:
- `anthropic` — pakai SDK resmi Anthropic (yang sudah ada)
- `openai_compatible` — pakai SDK `openai`, tinggal ganti `base_url` + `api_key` + `model`

Lalu di UI disediakan **dropdown preset** (mengisi otomatis `base_url` yang benar),
persis pengalaman seperti pilih provider di MoneyPrinterTurbo:

| Preset | base_url terisi otomatis |
|---|---|
| Anthropic (Claude) | (pakai SDK native) |
| OpenAI | default resmi OpenAI |
| Google Gemini | `generativelanguage.googleapis.com/v1beta/openai/` |
| Moonshot (Kimi) | `api.moonshot.cn/v1` |
| DeepSeek | `api.deepseek.com` |
| Qwen (DashScope) | `dashscope.aliyuncs.com/compatible-mode/v1` |
| Groq | `api.groq.com/openai/v1` |
| OpenRouter | `openrouter.ai/api/v1` |
| Ollama (lokal) | `localhost:11434/v1` |
| Custom / Lainnya | user isi manual (OneAPI, LiteLLM, aimlapi, Azure, dst) |

User tinggal pilih preset -> isi API key + nama model -> selesai. Kalau providernya
tidak ada di daftar, pilih "Custom" dan isi base_url sendiri — tetap bisa dipakai
selama providernya OpenAI-compatible (mayoritas provider modern begitu).

**Kalau kamu maunya integrasi SDK native per-provider (bukan lewat OpenAI-compatible
layer), kasih tahu saya provider mana yang paling penting duluan** — bisa ditambah,
tapi akan lebih banyak kode per-provider.

### 2b. Tech stack — TETAP Streamlit-only (tidak nambah FastAPI backend)
MoneyPrinterTurbo pisah jadi FastAPI + Streamlit karena dia didesain sebagai *service*
(bisa dipanggil dari luar, multi-user, ada `/docs` REST API). Podcast Clipper ini
didesain sebagai *tool lokal single-user* — Streamlit manggil fungsi Python langsung
(tanpa lewat HTTP) sudah cukup dan lebih simpel untuk dijalankan & di-maintain.

Saya **tidak menambah FastAPI backend**, kecuali kamu memang butuh REST API-nya
(misal mau dipanggil dari aplikasi lain, atau dijalankan sebagai service multi-user).
Kalau iya, kasih tahu use case-nya supaya saya desain endpoint-nya dengan tepat.

### 2c. yt-dlp — batasan pengujian di sandbox ini
Saya akan implementasi pakai `yt-dlp` Python API (cara resmi & terawat, dipakai luas).
**Catatan penting**: sandbox tempat saya coding ini punya firewall yang cuma izinkan
domain tertentu (pypi, github, npm, dst) — `youtube.com`/`googlevideo.com` **tidak**
termasuk, jadi saya **tidak bisa benar-benar mengetes download dari YouTube sungguhan**
di sini. Yang bisa & akan saya lakukan:
- Pastikan `yt-dlp` ter-install & ter-import dengan benar
- Pastikan kode pemanggilannya sesuai API resmi yt-dlp (progress hook, pilihan format,
  penanganan error)
- Uji alur UI (input URL -> validasi -> pemanggilan fungsi) sejauh yang bisa disimulasikan
Begitu kamu jalankan di komputer sendiri (yang punya akses internet penuh), harusnya
langsung jalan — tapi kalau ada edge case yt-dlp yang meleset (YouTube sering ubah
struktur), kabari saya buat saya perbaiki.

## 3. Perubahan/file baru

```
src/
├── downloader.py        # BARU - wrapper yt-dlp: download by URL, progress callback
└── llm_client.py         # BARU - abstraksi 2 backend (anthropic / openai_compatible)
                             + daftar preset provider

highlight_finder.py        # DIUBAH - pakai llm_client.py, bukan hardcode Anthropic SDK

webui/
├── state.py                # DIUBAH - tambah state provider/base_url/model per-provider
└── components/
    ├── sidebar.py             # DIUBAH - dropdown pilih provider + field dinamis
    └── tab_upload.py            # DIUBAH - toggle "Upload File" vs "Link YouTube"
                                     + progress bar download

main.py                     # DIUBAH - tambah --youtube-url dan --llm-provider/--base-url/--model
requirements.txt             # DIUBAH - tambah yt-dlp, openai
.env.example                  # DIUBAH - tambah field provider/base_url per preset
```

`src/highlight_finder.py` **tidak dibongkar total** — cuma bagian yang manggil
`anthropic.Anthropic()` diganti manggil `llm_client.chat(...)` yang di dalamnya
route ke backend yang sesuai. Prompt & parsing JSON tetap sama persis.

## 4. Alur baru di Tab 1 (Upload & Transkrip)

```
[ Pilih sumber:  ( ) Upload File   ( ) Link YouTube ]

--- kalau "Link YouTube" ---
[ Input: tempel link youtube.com/watch?v=... ]
[ Tombol: "Download" ]
  -> progress bar (persen download dari yt-dlp)
  -> setelah selesai, otomatis lanjut ke alur sama seperti upload file
     (video player muncul, tombol "Mulai Transkripsi" muncul)
```

## 5. Alur baru di Sidebar (provider AI)

```
🤖 AI Provider
[ Dropdown preset: Anthropic / OpenAI / Gemini / Moonshot / DeepSeek / Qwen /
                     Groq / OpenRouter / Ollama (lokal) / Custom ]
[ API Key ]                    <- disembunyikan (password) kecuali Ollama
[ Base URL ]                    <- otomatis terisi sesuai preset, bisa diedit manual
[ Nama model ]                   <- teks bebas, mis. "gpt-4o-mini", "claude-sonnet-5",
                                     "moonshot-v1-8k", dst
```

## 6. Urutan eksekusi
1. `src/llm_client.py` — abstraksi provider + daftar preset
2. Refactor `src/highlight_finder.py` supaya pakai `llm_client`
3. `src/downloader.py` — wrapper yt-dlp
4. Update `webui/state.py` + `webui/components/sidebar.py` (provider selector)
5. Update `webui/components/tab_upload.py` (toggle upload/link YouTube)
6. Update `main.py` (CLI flags baru, opsional)
7. Test: compile check semua, test `llm_client` dengan Anthropic key (yang sudah
   terbukti jalan) untuk pastikan refactor tidak merusak alur lama, test import &
   struktur `downloader.py`, screenshot UI baru via Playwright
8. Update `README.md`
9. Zip & present

---
Mohon dicek terutama poin **2a** dan **2b** di atas (pendekatan OpenAI-compatible
generic buat multi-provider, dan tetap Streamlit-only tanpa FastAPI) — kalau setuju,
saya lanjut eksekusi. Kalau mau pendekatan lain, tinggal bilang.

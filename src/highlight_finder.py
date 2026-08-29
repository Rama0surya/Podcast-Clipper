"""
Cari segmen podcast yang paling berpotensi jadi short/clip viral, pakai LLM
(provider bebas dipilih - lihat src/llm_client.py).

Konsep ini terinspirasi dari pendekatan "AI-Youtube-Shorts-Generator"
(github.com/Anil-matcha/AI-Youtube-Shorts-Generator): kirim transcript ke LLM,
minta LLM me-ranking bagian mana yang paling punya "hook value" - lalu ambil
timestamp-nya untuk dipotong.

Bedanya di sini:
- Podcast panjang (30-120 menit) dipecah jadi beberapa window supaya muat
  di context LLM & analisisnya lebih fokus per window.
- Selain timestamp, kita juga minta LLM menuliskan "hook_caption" - kalimat
  pembuka yang bikin penasaran, dipakai di overlay opening (lihat hook_card.py).
- Bisa dikasih `custom_prompt` opsional (ala "ClipAnything"-nya Opus Clip) supaya
  pencarian highlight fokus ke topik tertentu, bukan cuma virality generik.
"""
import json
import re
from dataclasses import dataclass, field
from typing import List, Optional

import config
from . import llm_client
from .transcribe import Transcript

WINDOW_SECONDS = 8 * 60          # analisis per 8 menit transcript
WINDOW_OVERLAP_SECONDS = 30      # overlap supaya momen di perbatasan tidak kelewat
CANDIDATES_PER_WINDOW = 2

# Model modern memakai 'thinking token' yang ikut memakan budget keluaran.
# 2000 terlalu mepet untuk sebagian model dan menghasilkan balasan KOSONG.
SCAN_MAX_TOKENS = 6000
FINALIZE_MAX_TOKENS = 8000
# Dua pass penyempurnaan di bawah ini hanya mengembalikan objek/array kecil,
# tapi budget-nya tetap dibuat lega: model modern membakar 'thinking token'
# sebelum menulis, dan balasan KOSONG adalah gejala budget terlalu mepet.
REFINE_MAX_TOKENS = 3000
HOOK_MAX_TOKENS = 3000

MIN_CLIP_SEC = 25.0              # dinaikkan dari 15 di v8: klip 20 detik sering
                                 # terasa fragmen, bukan momen utuh
MAX_CLIP_SEC = 90.0              # diturunkan dari 120 di v9: klip referensi
                                 # berdurasi 19-43 detik, punya kita sempat 77


@dataclass
class Highlight:
    start: float
    end: float
    title: str
    hook_caption: str
    reason: str
    virality_score: int
    suggested_hashtags: List[str] = field(default_factory=list)
    suggested_caption: str = ""
    # Kata yang diwarnai berbeda di caption. Diisi LLM lewat
    # pilih_kata_kunci_dan_emoji(), di-cache di sini supaya render ulang tidak
    # memanggil API lagi.
    keywords: List[str] = field(default_factory=list)
    # Emoji besar yang di-overlay: [{"kata": str, "emoji": str}, ...]. Berasal dari
    # panggilan LLM yang SAMA dengan keywords, jadi mengisinya tidak menambah biaya.
    emoji_cues: List[dict] = field(default_factory=list)

    # Saran ASLI dari AI. start/end boleh diedit manual di Web UI; dua field ini
    # tidak pernah ikut berubah, sehingga tombol "Reset to AI" selalu punya titik
    # balik. Diisi sendiri di __post_init__ supaya tidak ada pemanggil yang perlu
    # tahu - termasuk jalur CLI dan mode Auto.
    ai_start: Optional[float] = None
    ai_end: Optional[float] = None

    def __post_init__(self):
        if self.ai_start is None:
            self.ai_start = self.start
        if self.ai_end is None:
            self.ai_end = self.end


SYSTEM_PROMPT_SCAN = """Kamu adalah seorang "clipper" profesional yang sudah bertahun-tahun \
memotong podcast panjang menjadi short-form clip (YouTube Shorts/TikTok/Reels) yang viral.

Tugasmu: baca potongan transcript podcast (dengan timestamp per kata dalam detik), lalu \
temukan momen-momen yang PALING punya potensi jadi clip viral. Sasaran utama 30-60 detik; maksimal 90 detik dan hanya untuk cerita yang benar-benar butuh ruang.

Kriteria momen bagus:
- Ada pernyataan mengejutkan, kontroversial, emosional, atau angka/fakta yang tak terduga
- Cerita personal yang related / relatable
- Ada "twist" atau punchline
- Bisa berdiri sendiri tanpa perlu konteks panjang dari luar segmen itu
- Punya kalimat pembuka atau kalimat kunci yang bisa dijadikan hook
{custom_focus}
Balas HANYA dalam format JSON array, tanpa teks lain, tanpa markdown code fence. \
Setiap item:
{{
  "start": <detik, float, HARUS sama persis dengan timestamp kata di transcript>,
  "end": <detik, float>,
  "title": "<judul singkat internal>",
  "hook_caption": "<1 kalimat pendek super catchy dalam Bahasa Indonesia, huruf kapital \
di kata penting, boleh pakai tanda tanya/seru, tujuannya bikin penonton PENASARAN dan \
tidak scroll away dalam 1 detik pertama. Maksimal 12 kata>",
  "reason": "<1 kalimat kenapa ini berpotensi viral>",
  "virality_score": <1-10>
}}

Kembalikan maksimal {n} kandidat terbaik dari window ini. Kalau tidak ada momen yang cukup \
kuat (atau tidak ada yang cocok dengan fokus topik di atas, kalau ada), boleh kembalikan \
array kosong [].
"""

SYSTEM_PROMPT_FINALIZE = """Kamu adalah head editor tim clipping podcast. Kamu menerima daftar \
kandidat highlight dari beberapa window transcript (mungkin ada yang tumpang tindih). \
Pilih {n} clip TERBAIK secara keseluruhan (paling unik, paling kuat, tidak duplikat/overlap \
satu sama lain), urutkan dari virality_score tertinggi. Untuk tiap clip terpilih, tulis juga:
- "suggested_caption": caption untuk posting di TikTok/YT Shorts (dengan emoji secukupnya, \
Bahasa Indonesia, ada CTA ringan)
- "suggested_hashtags": array 5-8 hashtag relevan (tanpa spasi, huruf kecil, boleh campur \
niche + broad)

Balas HANYA JSON array, tanpa teks lain, tanpa markdown fence, dengan field yang SAMA seperti \
input ditambah dua field baru di atas.
"""


def _parse_json_array(text: str) -> list:
    text = text.strip()
    text = re.sub(r"^```(json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def _parse_json_object(text: str) -> dict:
    """Versi objek dari _parse_json_array - dipakai pass refine yang mengembalikan
    satu objek, bukan array."""
    text = (text or "").strip()
    text = re.sub(r"^```(json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def _format_window_transcript(transcript: Transcript, start: float, end: float) -> str:
    words = transcript.words_between(start, end)
    lines = [f"[{w.start:.2f}-{w.end:.2f}] {w.text}" for w in words]
    return "\n".join(lines)


SENTENCE_END_CHARS = ".?!"
SPEECH_GAP_SEC = 0.45          # jeda antar-kata yang dianggap "napas"/akhir frasa
SNAP_TOLERANCE_SEC = 3.0       # geser lebih dari ini = snapping tidak masuk akal


def _extend_to_sentence_end(transcript: Transcript, end: float,
                            max_lookahead: float = 6.0) -> float:
    """Majukan ujung klip sampai kalimatnya tuntas.

    Keluhan nyata dari pemakaian: klip berhenti di tengah kalimat sehingga kata
    terakhir menggantung. Transkrip Whisper ternyata MEMBAWA TANDA BACA (sekitar
    1 dari 5 kata), jadi akhir kalimat bisa dideteksi betulan - jauh lebih baik
    daripada sekadar menambah padding buta.

    Urutan usaha:
      1. kata pertama setelah `end` yang berakhir dengan . ? !
      2. kalau tidak ada, kata terakhir sebelum jeda bicara > SPEECH_GAP_SEC
      3. kalau dua-duanya gagal, kembalikan `end` apa adanya
    """
    words = transcript.words
    if not words or max_lookahead <= 0:
        return end

    batas = end + max_lookahead
    kandidat_jeda = None

    for i, w in enumerate(words):
        if w.end <= end:
            continue
        if w.start > batas:
            break

        if w.text.rstrip().endswith(tuple(SENTENCE_END_CHARS)):
            return w.end

        # catat jeda pertama yang cukup panjang sebagai cadangan
        if kandidat_jeda is None and i + 1 < len(words):
            if words[i + 1].start - w.end > SPEECH_GAP_SEC:
                kandidat_jeda = w.end

    return kandidat_jeda if kandidat_jeda is not None else end


def _extend_to_sentence_start(transcript: Transcript, start: float,
                              max_lookback: float = 8.0) -> float:
    """Mundurkan awal klip sampai kalimatnya utuh dari depan.

    Keluhan nyata: klip pendek terasa menggantung karena mulai di TENGAH jawaban -
    pertanyaan yang memicunya tidak ikut terbawa, jadi penonton kehilangan konteks.
    Cerminan dari _extend_to_sentence_end, tapi ke arah sebaliknya.

    Urutan usaha:
      1. kata pertama SESUDAH tanda baca akhir kalimat terdekat sebelum `start`
      2. kalau tidak ada, kata sesudah jeda bicara > SPEECH_GAP_SEC
      3. kalau dua-duanya gagal, kembalikan `start` apa adanya
    """
    words = transcript.words
    if not words or max_lookback <= 0:
        return start

    batas = start - max_lookback
    kandidat_jeda = None

    # telusuri mundur dari kata tepat sebelum `start`
    for i in range(len(words) - 1, 0, -1):
        w = words[i]
        if w.start >= start:
            continue
        if w.start < batas:
            break

        sebelumnya = words[i - 1]
        if sebelumnya.text.rstrip().endswith(tuple(SENTENCE_END_CHARS)):
            return w.start
        if kandidat_jeda is None and w.start - sebelumnya.end > SPEECH_GAP_SEC:
            kandidat_jeda = w.start

    return kandidat_jeda if kandidat_jeda is not None else start


def layak_dipakai(skor: int, durasi: float, style=None) -> bool:
    """Saringan mutu untuk klip pendek.

    Bukan soal pendek itu buruk - momen 25 detik yang kuat tetap layak. Yang
    bermasalah adalah klip pendek yang SEKADAR lewat: cukup untuk mengisi daftar,
    tidak cukup untuk ditonton. Jadi klip pendek dituntut skor lebih tinggi.
    """
    batas_pendek = float(getattr(style, "short_clip_sec", 30.0))
    skor_min = int(getattr(style, "short_clip_min_score", 8))
    if durasi >= batas_pendek:
        return True
    return skor >= skor_min


def finalize_batas_klip(transcript: Transcript, start: float, end: float,
                        style=None):
    """Snap ke batas kata -> perpanjang ke akhir kalimat -> tambah padding ekor.

    Dipakai untuk SEMUA highlight yang benar-benar dirender, termasuk hasil tahap
    finalize (yang sebelumnya dipakai mentah-mentah - itu penyebab utama omongan
    terpotong) dan hasil mode Gemini-video.
    """
    s, e = _snap_to_words(transcript, start, end)

    # PENJAGAAN: snapping hanya masuk akal kalau timestamp asalnya memang berada
    # di dalam rentang transkrip. Kalau timestamp datang dari sumber lain (mis.
    # mode Gemini-video) dan transkripnya tidak cocok, min()-by-distance akan
    # menempel ke kata terdekat yang ada - hasilnya klip 0,4 detik di ujung
    # transkrip, bukan error. Lebih baik percaya timestamp asli daripada
    # menghasilkan potongan yang jelas salah tanpa peringatan.
    di_luar_jangkauan = (abs(s - start) > SNAP_TOLERANCE_SEC
                         or abs(e - end) > SNAP_TOLERANCE_SEC)
    if di_luar_jangkauan:
        print(f"[highlight_finder] PERINGATAN: {start:.1f}-{end:.1f}s jauh di luar "
              f"jangkauan transkrip (snap jadi {s:.1f}-{e:.1f}s). Timestamp asli "
              f"dipertahankan - pastikan transkrip berasal dari video yang sama.")
        # Kembalikan apa adanya. Perpanjangan kalimat dan klem akhir transkrip
        # juga dilewati: keduanya bersandar pada transkrip yang jelas tidak cocok,
        # dan klem itu justru akan menghasilkan end < start.
        return start, end + float(getattr(style, "clip_tail_padding_sec", 0.35))

    if getattr(style, "extend_to_sentence_start", True):
        s = _extend_to_sentence_start(
            transcript, s,
            max_lookback=float(getattr(style, "sentence_lookback_sec", 8.0)),
        )

    if getattr(style, "extend_to_sentence", True):
        e = _extend_to_sentence_end(
            transcript, e,
            max_lookahead=float(getattr(style, "sentence_lookahead_sec", 6.0)),
        )

    e += float(getattr(style, "clip_tail_padding_sec", 0.35))

    # jangan melewati akhir transkrip
    if transcript.words:
        e = min(e, transcript.words[-1].end + 0.5)
    return s, e


def _snap_to_words(transcript: Transcript, start: float, end: float,
                    min_duration: float = MIN_CLIP_SEC,
                    max_duration: float = MAX_CLIP_SEC):
    """LLM kadang meleset dikit dari timestamp asli; snap ke kata terdekat
    supaya potongan video tidak memotong di tengah kata.

    Catatan: pencarian sengaja GLOBAL (tanpa pra-filter rentang). Versi lama
    memfilter ke [start-1, end+1] lalu memakai max()-by-distance untuk ujung
    akhir, yang justru selalu memilih kata terdekat ke START — snapped_end
    jatuh sebelum snapped_start dan guard memaksa durasi jadi 1 detik.
    """
    words = transcript.words
    if not words:
        return start, end

    snapped_start = min(words, key=lambda w: abs(w.start - start)).start
    snapped_end = min(words, key=lambda w: abs(w.end - end)).end

    if snapped_end - snapped_start < min_duration:
        # pertahankan maksud LLM, snap ulang hanya ujung akhirnya
        target = max(end, snapped_start + min_duration)
        snapped_end = min(words, key=lambda w: abs(w.end - target)).end

    if snapped_end - snapped_start > max_duration:
        target = snapped_start + max_duration
        snapped_end = min(words, key=lambda w: abs(w.end - target)).end

    if snapped_end <= snapped_start:
        return start, end  # menyerah snapping, percaya timestamp LLM

    return snapped_start, snapped_end


def merge_overlapping(items: list, max_duration: float = MAX_CLIP_SEC,
                      max_gap: float = 3.0) -> list:
    """Gabungkan kandidat yang tumpang tindih ATAU hanya berjarak sedikit.

    Kenapa harus di KODE, bukan lewat prompt: prompt finalize sudah sejak awal
    meminta LLM "jangan menghasilkan clip yang overlap", dan LLM tetap saja
    memecah satu topik jadi dua (mis. 0-24 dtk dan 22-61 dtk). Prompt itu
    imbauan; kode inilah yang menjamin.

    Metadata (judul, hook, skor) diambil dari kandidat dengan skor tertinggi -
    itu yang paling mungkin merangkum gabungannya dengan baik.
    """
    if not items:
        return []

    def skor(x):
        try:
            return int(x.get("virality_score", 0) or 0)
        except (TypeError, ValueError):
            return 0

    urut = sorted(items, key=lambda x: float(x.get("start", 0)))
    hasil = [dict(urut[0])]

    for kand in urut[1:]:
        akhir = hasil[-1]
        a_start, a_end = float(akhir["start"]), float(akhir["end"])
        b_start, b_end = float(kand["start"]), float(kand["end"])

        jarak = b_start - a_end          # negatif berarti tumpang tindih
        gabungan = max(a_end, b_end) - a_start

        if jarak <= max_gap and gabungan <= max_duration:
            induk = akhir if skor(akhir) >= skor(kand) else kand
            digabung = dict(induk)
            digabung["start"] = a_start
            digabung["end"] = max(a_end, b_end)
            digabung["virality_score"] = max(skor(akhir), skor(kand))
            hasil[-1] = digabung
        else:
            hasil.append(dict(kand))

    return hasil


def highlights_dari_items(transcript: Transcript, items: list, num_clips: int = 3,
                          min_score: int = 0, style=None,
                          llm_cfg=None, progress_cb=None) -> List[Highlight]:
    """Ubah daftar dict (mis. hasil mode Gemini-video) jadi objek Highlight.

    Melewati jalur pembersihan yang SAMA dengan hasil transkrip: merge yang
    tumpang tindih, lalu snap + perpanjang ke akhir kalimat. Jadi apa pun sumber
    momennya, potongan akhirnya tunduk pada aturan yang sama.
    """
    items = merge_overlapping(items, max_gap=float(getattr(style, "merge_max_gap_sec", 3.0)))

    hasil = []
    for it in items:
        try:
            skor = int(it.get("virality_score", 0) or 0)
        except (TypeError, ValueError):
            skor = 0
        if skor < min_score:
            continue

        s_fix, e_fix = finalize_batas_klip(transcript, float(it["start"]),
                                           float(it["end"]), style)
        if not layak_dipakai(skor, e_fix - s_fix, style):
            print(f"[highlight_finder] dilewati: {e_fix - s_fix:.0f} dtk, skor {skor}")
            continue
        hasil.append(Highlight(
            start=s_fix, end=e_fix,
            title=it.get("title", ""),
            hook_caption=it.get("hook_caption", ""),
            reason=it.get("reason", ""),
            virality_score=skor,
            suggested_hashtags=it.get("suggested_hashtags", []) or [],
            suggested_caption=it.get("suggested_caption", ""),
        ))

    # Penyempurnaan yang SAMA dengan jalur transkrip. Mode Gemini-video justru
    # paling butuh ini: timestamp-nya berasal dari model yang menonton video,
    # bukan dari transkrip, jadi batasnya paling sering meleset beberapa detik.
    hasil = hasil[:num_clips]
    return sempurnakan_highlights(transcript, hasil, style, llm_cfg, progress_cb)


KEYWORD_SYSTEM = """Kamu editor caption video pendek.

Dari transkrip potongan klip berikut, kerjakan DUA hal sekaligus.

(1) KATA KUNCI - maksimal {n} kata yang paling berdampak, yang kalau diberi warna
    berbeda akan langsung menarik mata penonton.
    - Pilih KATA TUNGGAL yang benar-benar muncul di transkrip, persis ejaannya.
    - Utamakan kata bermuatan: angka, nominal, kata ekstrem, kata kunci topik.
    - Hindari kata sambung dan kata umum (yang, dan, itu, ini, adalah).

(2) EMOJI - maksimal {e} penanda emoji, tiap satu menempel pada SATU kata di
    transkrip. Emoji ini akan muncul BESAR di layar, bukan sekadar ikon kecil di
    ujung caption, jadi pilih yang benar-benar memperkuat maksud kalimatnya.
    - "kata" harus muncul persis di transkrip.
    - Satu emoji per kata, emoji standar Unicode, tanpa variasi kulit.
    - Sebarkan di sepanjang klip - jangan menumpuk di kalimat yang sama.
    - Kalau tidak ada momen yang benar-benar cocok, kembalikan array kosong.
      Emoji yang dipaksakan lebih merusak daripada tidak ada emoji.

Balas HANYA satu objek JSON, tanpa penjelasan, tanpa markdown fence:
{{"kata_kunci": ["<kata>"], "emoji": [{{"kata": "<kata>", "emoji": "<1 emoji>"}}]}}

Contoh: {{"kata_kunci": ["terbesar", "gagal", "17.500"],
 "emoji": [{{"kata": "17.500", "emoji": "\U0001F4B0"}}, {{"kata": "gagal", "emoji": "\U0001F631"}}]}}
"""


def pilih_kata_kunci_dan_emoji(transcript: Transcript, highlight, llm_cfg=None,
                               maks: int = 3, maks_emoji: int = 3):
    """Kata yang diwarnai di caption DAN emoji besar yang di-overlay.

    Keduanya digabung dalam SATU panggilan karena sumber penilaiannya sama: kata
    mana di klip ini yang paling berdampak. Memisahnya jadi dua panggilan cuma
    menggandakan biaya tanpa menambah kualitas - dan di free tier, kuota panggilan
    justru sumber daya yang paling terbatas.

    Return (kata_kunci, pasangan_emoji) dengan pasangan_emoji berbentuk
    [{"kata": str, "emoji": str}, ...]. Gagal apa pun -> ([], []), dan pemanggil
    jatuh ke perilaku regex lama.
    """
    if llm_cfg is None:
        return [], []
    try:
        teks = transcript.text_between(highlight.start, highlight.end)
        if not teks.strip():
            return [], []
        raw = llm_client.chat(KEYWORD_SYSTEM.format(n=maks, e=maks_emoji),
                              teks[:4000], llm_cfg, max_tokens=2000)
        data = _parse_json_object(raw)
    except Exception as exc:                          # noqa: BLE001
        print(f"[highlight_finder] pilih kata kunci gagal ({type(exc).__name__}) - "
              f"pakai penekanan regex biasa")
        return [], []

    kata = [str(k).strip() for k in (data.get("kata_kunci") or []) if str(k).strip()]

    pasangan = []
    for it in (data.get("emoji") or []):
        if not isinstance(it, dict):
            continue
        k = str(it.get("kata", "") or "").strip()
        e = str(it.get("emoji", "") or "").strip()
        # Model kadang mengembalikan deskripsi ("api") alih-alih karakter emoji.
        # Saring di sini, bukan nanti saat Pillow gagal merender sesuatu yang
        # bukan emoji dan overlay-nya hilang diam-diam.
        if k and e and not e.isascii():
            pasangan.append({"kata": k, "emoji": e})

    return kata[:maks], pasangan[:maks_emoji]


def pilih_kata_kunci(transcript: Transcript, highlight, llm_cfg=None,
                     maks: int = 3) -> list:
    """Kompatibilitas lama - hanya kata kuncinya."""
    kata, _ = pilih_kata_kunci_dan_emoji(transcript, highlight, llm_cfg, maks)
    return kata


REFINE_SYSTEM = """Kamu editor senior yang menentukan TITIK POTONG sebuah klip pendek.

Kamu diberi transkrip ber-timestamp. Bagian yang sedang dipertimbangkan ditandai
dengan >>> di awal barisnya. Bagian sebelum dan sesudahnya adalah KONTEKS - kamu
boleh memakainya untuk melebarkan potongan.

Tugasmu: tentukan detik MULAI dan SELESAI terbaik untuk klip ini.

Kriteria, urut dari yang paling penting:
1. SETUP IKUT MASUK. Kalau momen ini jawaban dari sebuah pertanyaan, atau butuh
   satu kalimat pengantar supaya masuk akal, mulai dari situ. Klip yang mulai di
   tengah jawaban terasa menggantung.
2. PUNCHLINE TUNTAS. Jangan berhenti sebelum gagasannya selesai. Titik bukan
   akhir gagasan - satu argumen sering butuh 2-3 kalimat. Kalau kalimat setelah
   batas masih bagian dari gagasan yang sama, IKUTKAN.
3. JANGAN memasukkan basa-basi, pengulangan, atau topik lain yang tidak nyambung.
   Melebarkan potongan hanya boleh kalau benar-benar menambah makna.
4. Durasi hasil harus antara {min_sec:.0f} dan {max_sec:.0f} detik.

Balas HANYA satu objek JSON, tanpa penjelasan, tanpa markdown fence:
{{"start": <detik, angka>, "end": <detik, angka>, "alasan": "<1 kalimat singkat>"}}
"""


def _format_konteks_refine(transcript: Transcript, ctx_start: float, ctx_end: float,
                           kand_start: float, kand_end: float) -> str:
    """Transkrip konteks dengan kandidat saat ini ditandai >>>.

    Penanda ini yang membuat model tahu mana yang sedang dinilai dan mana yang
    boleh dipakai untuk melebarkan - tanpa itu ia cenderung mengembalikan seluruh
    rentang konteks.
    """
    baris = []
    for w in transcript.words_between(ctx_start, ctx_end):
        tanda = ">>>" if kand_start <= w.start <= kand_end else "   "
        baris.append(f"{tanda} [{w.start:.2f}] {w.text}")
    return "\n".join(baris)


def refine_batas_klip(transcript: Transcript, start: float, end: float,
                      style=None, llm_cfg=None, konteks_sec: float = 25.0):
    """Perbaiki titik potong klip dengan sekali panggilan LLM per klip.

    KENAPA INI ADA. `_extend_to_sentence_end` berhenti di TANDA BACA PERTAMA dalam
    jendela lookahead. Titik bukan akhir gagasan: satu argumen sering butuh dua
    sampai tiga kalimat, jadi klip tetap terpotong tepat sebelum punchline-nya.
    Menaikkan `sentence_lookahead_sec` tidak menyelesaikannya - itu cuma membuat
    semua klip melar, termasuk yang batasnya sudah benar. Yang dibutuhkan adalah
    penilaian semantik: apakah gagasannya sudah tuntas?

    Modelnya cuma melihat sekitar 50 detik transkrip, jadi ini panggilan murah -
    beda jauh dengan tahap scan yang harus mencerna window 8 menit.

    SELALU fail-soft: kegagalan apa pun mengembalikan (start, end) apa adanya.
    """
    if llm_cfg is None or not transcript.words:
        return start, end

    batas_bawah = transcript.words[0].start
    batas_atas = transcript.words[-1].end
    ctx_start = max(batas_bawah, start - konteks_sec)
    ctx_end = min(batas_atas, end + konteks_sec)

    min_sec = float(getattr(style, "refine_min_sec", MIN_CLIP_SEC))
    max_sec = float(getattr(style, "refine_max_sec", MAX_CLIP_SEC))

    try:
        konteks = _format_konteks_refine(transcript, ctx_start, ctx_end, start, end)
        if not konteks.strip():
            return start, end

        raw = llm_client.chat(
            REFINE_SYSTEM.format(min_sec=min_sec, max_sec=max_sec),
            konteks[:12000], llm_cfg, max_tokens=REFINE_MAX_TOKENS,
        )
        data = _parse_json_object(raw)
        s_baru = float(data["start"])
        e_baru = float(data["end"])
    except Exception as exc:                          # noqa: BLE001
        print(f"[highlight_finder] refine batas gagal ({type(exc).__name__}) - "
              f"pakai batas hasil aturan")
        return start, end

    if e_baru <= s_baru:
        return start, end

    # Model tidak boleh menyeret klip keluar dari konteks yang ia lihat. Kalau
    # itu terjadi, angkanya halusinasi - bukan penilaian.
    if s_baru < ctx_start - 1.0 or e_baru > ctx_end + 1.0:
        print(f"[highlight_finder] refine mengembalikan {s_baru:.1f}-{e_baru:.1f}s "
              f"di luar konteks {ctx_start:.1f}-{ctx_end:.1f}s - diabaikan")
        return start, end

    s_baru, e_baru = _snap_to_words(transcript, s_baru, e_baru,
                                    min_duration=min_sec, max_duration=max_sec)

    if abs(s_baru - start) > 0.05 or abs(e_baru - end) > 0.05:
        print(f"[highlight_finder] batas diperbaiki: {start:.1f}-{end:.1f}s "
              f"-> {s_baru:.1f}-{e_baru:.1f}s "
              f"({e_baru - s_baru:.0f} dtk, dari {end - start:.0f} dtk)")
    return s_baru, e_baru


HOOK_SYSTEM = """Kamu penulis hook untuk video pendek Bahasa Indonesia.

Dari transkrip klip berikut, tulis 3 KALIMAT HOOK yang akan ditaruh sebagai teks
besar di 4 detik pertama video. Tugas hook: bikin penonton BERHENTI scroll.

Aturan:
- Bahasa Indonesia sehari-hari, bukan bahasa formal atau bahasa berita.
- Maksimal 12 kata per hook. Lebih pendek lebih baik.
- Ambil dari isi klip yang SEBENARNYA - jangan menjanjikan sesuatu yang tidak
  dibahas. Hook yang bohong bikin penonton langsung skip dan itu menghukum
  jangkauan video berikutnya.
- Pilih sudut yang paling kuat: angka mengejutkan, klaim kontroversial,
  pertanyaan yang bikin penasaran, atau kalimat paling ekstrem dari pembicara.
- Hindari klise: "kamu nggak akan percaya", "ini yang terjadi", "simak sampai habis".
- Boleh huruf kapital untuk 1-2 kata paling penting.

Beri skor 1-10 untuk tiap hook: seberapa besar kemungkinan orang berhenti scroll.

Balas HANYA array JSON, tanpa penjelasan, tanpa markdown fence:
[{{"hook": "<kalimatnya>", "skor": <1-10>}}]
"""


def tulis_hook(transcript: Transcript, highlight, llm_cfg=None) -> str:
    """Tulis ulang hook_caption setelah batas klip final.

    KENAPA INI ADA. `hook_caption` bawaan ditulis di tahap scan, saat model sedang
    membaca window 8 menit dan batas klip belum ditentukan. Jadi hook itu sering
    menggambarkan sesuatu yang ujungnya tidak masuk ke klip final. Di sini model
    melihat PERSIS teks yang akan didengar penonton, lalu diminta beberapa varian
    supaya ada yang bisa dipilih - bukan sekali tembak.

    Return string hook. Kalau gagal, kembalikan hook lama - tidak ada yang rusak.
    """
    lama = getattr(highlight, "hook_caption", "") or ""
    if llm_cfg is None:
        return lama

    try:
        teks = transcript.text_between(highlight.start, highlight.end)
        if not teks.strip():
            return lama

        raw = llm_client.chat(HOOK_SYSTEM, teks[:6000], llm_cfg,
                              max_tokens=HOOK_MAX_TOKENS)
        kandidat = _parse_json_array(raw)
    except Exception as exc:                          # noqa: BLE001
        print(f"[highlight_finder] tulis hook gagal ({type(exc).__name__}) - "
              f"pakai hook dari tahap scan")
        return lama

    terbaik, skor_terbaik = "", -1
    for k in kandidat:
        if not isinstance(k, dict):
            continue
        teks_hook = str(k.get("hook", "") or "").strip().strip('"')
        if not teks_hook:
            continue
        try:
            skor = int(k.get("skor", 0) or 0)
        except (TypeError, ValueError):
            skor = 0
        if skor > skor_terbaik:
            terbaik, skor_terbaik = teks_hook, skor

    if not terbaik:
        return lama
    if terbaik != lama:
        print(f"[highlight_finder] hook (skor {skor_terbaik}): {terbaik!r} "
              f"| sebelumnya: {lama!r}")
    return terbaik


def sempurnakan_highlights(transcript: Transcript, highlights: list, style=None,
                           llm_cfg=None, progress_cb=None) -> list:
    """Terapkan refine batas + tulis ulang hook ke daftar Highlight.

    Ditaruh di satu tempat supaya jalur transkrip DAN jalur Gemini-video melewati
    penyempurnaan yang sama persis - sama seperti alasan `finalize_batas_klip`
    dipakai bersama. Kegagalan per-klip tidak menjatuhkan klip lain.
    """
    if llm_cfg is None or not highlights:
        return highlights

    refine = bool(getattr(style, "refine_boundaries", True))
    tulis = bool(getattr(style, "rewrite_hook", True))
    if not refine and not tulis:
        return highlights

    total = len(highlights)
    for i, h in enumerate(highlights, 1):
        if progress_cb:
            progress_cb(f"refining clip {i}/{total} ...", i / max(1, total))
        try:
            if refine:
                s, e = refine_batas_klip(transcript, h.start, h.end, style, llm_cfg)
                # ai_start/ai_end sengaja TIDAK diubah: tombol "Reset to AI" di Web
                # UI harus tetap mengembalikan ke saran asli, bukan ke hasil refine.
                h.start, h.end = s, e
            if tulis:
                h.hook_caption = tulis_hook(transcript, h, llm_cfg)
        except Exception as exc:                      # noqa: BLE001
            print(f"[highlight_finder] penyempurnaan klip {i} dilewati "
                  f"({type(exc).__name__}: {exc})")
    return highlights


def find_highlights(transcript: Transcript, num_clips: int = 3, min_score: int = 0,
                     progress_cb=None, llm_cfg: llm_client.LLMConfig = None,
                     custom_prompt: str = None, style=None,
                     # kompatibilitas lama (dipakai CLI sebelum multi-provider):
                     api_key: str = None, model: str = None) -> List[Highlight]:
    """Pipeline 2 tahap: scan per-window -> finalize/ranking global.
    progress_cb(message, fraction) dipanggil tiap window selesai di-scan (dipakai Web UI).
    llm_cfg: konfigurasi provider AI (lihat src/llm_client.py). Kalau None, dibentuk dari
             api_key/model (backward-compat) atau config.py.
    custom_prompt: instruksi fokus topik opsional ala "ClipAnything" (mis. "cari momen
                   soal harga rumah"). Kosongkan untuk perilaku default (virality generik)."""
    if llm_cfg is None:
        llm_cfg = llm_client.LLMConfig(
            provider="anthropic",
            api_key=api_key or config.ANTHROPIC_API_KEY,
            model=model or config.CLAUDE_MODEL,
        )

    custom_focus = ""
    if custom_prompt and custom_prompt.strip():
        custom_focus = (
            f"\nFOKUS KHUSUS dari user: \"{custom_prompt.strip()}\". Selain kriteria umum "
            "di atas, PRIORITASKAN momen yang berkaitan dengan topik/instruksi ini. Kalau "
            "window ini sama sekali tidak ada yang relevan dengan fokus tsb, boleh kembalikan "
            "array kosong meskipun ada momen menarik lain.\n"
        )

    total_duration = transcript.words[-1].end if transcript.words else 0
    candidates = []
    n_window_dicoba = n_window_sukses = 0
    error_terakhir = None

    n_windows = max(1, int(total_duration // (WINDOW_SECONDS - WINDOW_OVERLAP_SECONDS)) + 1)
    window_start = 0.0
    window_idx = 0
    while window_start < total_duration:
        window_end = min(window_start + WINDOW_SECONDS, total_duration)
        chunk_text = _format_window_transcript(transcript, window_start, window_end)
        if chunk_text.strip():
            msg = f"scan window {window_start:.0f}s - {window_end:.0f}s ..."
            print(f"[highlight_finder] {msg}")
            if progress_cb:
                progress_cb(msg, min(0.85, 0.1 + 0.75 * (window_idx / n_windows)))
            # Panggilan API ikut dibungkus try: satu window yang gagal tidak boleh
            # menggagalkan seluruh run, TAPI penyebabnya harus tercatat supaya
            # tidak berakhir sebagai "gagal parse" yang menyesatkan.
            n_window_dicoba += 1
            try:
                raw = llm_client.chat(
                    system=SYSTEM_PROMPT_SCAN.format(n=CANDIDATES_PER_WINDOW,
                                                     custom_focus=custom_focus),
                    user_message=chunk_text,
                    cfg=llm_cfg,
                    max_tokens=SCAN_MAX_TOKENS,
                )
            except Exception as exc:  # noqa: BLE001
                error_terakhir = exc
                print(f"[highlight_finder] window ini gagal dipanggil, skip. "
                      f"({type(exc).__name__}: {str(exc)[:180]})")
                window_start += WINDOW_SECONDS - WINDOW_OVERLAP_SECONDS
                window_idx += 1
                continue

            try:
                items = _parse_json_array(raw)
                for it in items:
                    s, e = _snap_to_words(transcript, float(it["start"]), float(it["end"]))
                    it["start"], it["end"] = s, e
                    candidates.append(it)
                n_window_sukses += 1
            except Exception as exc:  # noqa: BLE001
                error_terakhir = exc
                cuplikan = (raw or "")[:120].replace(chr(10), " ")
                print(f"[highlight_finder] gagal parse window ini, skip. ({exc}) "
                      f"| balasan model: {cuplikan!r}")
        window_start += WINDOW_SECONDS - WINDOW_OVERLAP_SECONDS
        window_idx += 1

    # Window sengaja saling overlap 30 detik supaya momen di perbatasan tidak
    # kelewat - efek sampingnya kandidat yang sama muncul dua kali. Dibersihkan
    # di sini sebelum masuk ke tahap finalize.
    sebelum = len(candidates)
    candidates = merge_overlapping(candidates, max_gap=3.0)
    if len(candidates) != sebelum:
        print(f"[highlight_finder] {sebelum} kandidat -> {len(candidates)} "
              f"setelah menggabungkan yang tumpang tindih")

    if not candidates:
        # Bedakan dua situasi yang sangat berbeda:
        #  (a) LLM jalan normal tapi memang tidak menemukan momen kuat -> [] wajar
        #  (b) SEMUA window gagal (key salah, saldo habis, model ditarik, balasan
        #      kosong) -> ini KEGAGALAN, dan diam-diam mengembalikan [] cuma
        #      menyembunyikan penyebabnya dari user.
        if n_window_dicoba and n_window_sukses == 0:
            raise RuntimeError(
                f"Semua {n_window_dicoba} window gagal diproses oleh model "
                f"'{llm_cfg.model}' ({llm_cfg.provider}). "
                f"Penyebab terakhir: {type(error_terakhir).__name__}: "
                f"{str(error_terakhir)[:300]}"
            )
        if progress_cb:
            progress_cb("no candidates found", 1.0)
        return []

    msg = f"finalisasi {len(candidates)} kandidat -> pilih top {num_clips} ..."
    print(f"[highlight_finder] {msg}")
    if progress_cb:
        progress_cb(msg, 0.9)
    raw = llm_client.chat(
        system=SYSTEM_PROMPT_FINALIZE.format(n=num_clips),
        user_message=json.dumps(candidates, ensure_ascii=False),
        cfg=llm_cfg,
        max_tokens=FINALIZE_MAX_TOKENS,
    )
    final_items = _parse_json_array(raw)

    # Jaring pengaman terakhir: LLM tetap sering memecah satu topik jadi dua klip
    # bersebelahan walau sudah diminta tidak begitu.
    sebelum = len(final_items)
    final_items = merge_overlapping(final_items, max_gap=3.0)
    if len(final_items) != sebelum:
        print(f"[highlight_finder] hasil akhir {sebelum} -> {len(final_items)} clip "
              f"setelah menggabungkan yang bersebelahan")

    highlights = []
    for it in final_items:
        if int(it.get("virality_score", 0)) < min_score:
            continue

        # PENTING: sebelumnya timestamp finalize dipakai MENTAH di sini, padahal
        # cuma kandidat tahap scan yang di-snap. Akibatnya potongan yang benar-benar
        # dirender bisa jatuh di tengah kata - inilah penyebab utama keluhan
        # "omongan kepotong". Sekarang semuanya lewat finalize_batas_klip.
        s_fix, e_fix = finalize_batas_klip(transcript, float(it["start"]),
                                           float(it["end"]), style)

        # Saringan mutu SETELAH batas final diketahui - durasi bisa berubah
        # karena perpanjangan kalimat, jadi menyaring sebelum ini akan salah.
        skor = int(it.get("virality_score", 0) or 0)
        if not layak_dipakai(skor, e_fix - s_fix, style):
            print(f"[highlight_finder] dilewati: {s_fix:.0f}-{e_fix:.0f}s "
                  f"({e_fix - s_fix:.0f} dtk, skor {skor}) - terlalu pendek "
                  f"untuk skor segitu")
            continue

        highlights.append(Highlight(
            start=s_fix,
            end=e_fix,
            title=it.get("title", ""),
            hook_caption=it.get("hook_caption", ""),
            reason=it.get("reason", ""),
            virality_score=int(it.get("virality_score", 0)),
            suggested_hashtags=it.get("suggested_hashtags", []),
            suggested_caption=it.get("suggested_caption", ""),
        ))
    # Penyempurnaan dijalankan SETELAH pemotongan ke num_clips - memanggil LLM
    # untuk klip yang toh akan dibuang cuma membakar kuota gratis.
    highlights = highlights[:num_clips]
    highlights = sempurnakan_highlights(
        transcript, highlights, style, llm_cfg,
        progress_cb=(lambda m, f: progress_cb(m, 0.9 + 0.1 * f)) if progress_cb else None,
    )

    if progress_cb:
        progress_cb("done", 1.0)
    return highlights

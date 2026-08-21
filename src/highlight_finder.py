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
    # Kata yang diwarnai berbeda di caption. Diisi LLM lewat pilih_kata_kunci(),
    # di-cache di sini supaya render ulang tidak memanggil API lagi.
    keywords: List[str] = field(default_factory=list)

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
                          min_score: int = 0, style=None) -> List[Highlight]:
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
    return hasil[:num_clips]


KEYWORD_SYSTEM = """Kamu editor caption video pendek.

Dari transkrip potongan klip berikut, pilih maksimal {n} KATA yang paling berdampak -
kata yang kalau diberi warna berbeda akan langsung menarik mata penonton.

Aturan:
- Balas HANYA array JSON berisi string, tanpa penjelasan, tanpa markdown fence.
- Pilih KATA TUNGGAL yang benar-benar muncul di transkrip, persis ejaannya.
- Utamakan kata bermuatan: angka, nominal, kata ekstrem, kata kunci topik.
- Hindari kata sambung dan kata umum (yang, dan, itu, ini, adalah).

Contoh keluaran: ["terbesar", "gagal", "17.500"]
"""


def pilih_kata_kunci(transcript: Transcript, highlight, llm_cfg=None,
                     maks: int = 3) -> list:
    """Kata yang layak diwarnai berbeda di caption.

    Regex `_is_emphasis` yang ada hanya mengenali angka dan segelintir kata, jadi
    warnanya sering tidak tepat sasaran. LLM jauh lebih baik memilihnya - tapi
    kalau gagal, fallback-nya tetap perilaku lama, tidak ada yang rusak.
    """
    if llm_cfg is None:
        return []
    try:
        teks = transcript.text_between(highlight.start, highlight.end)
        if not teks.strip():
            return []
        raw = llm_client.chat(KEYWORD_SYSTEM.format(n=maks), teks[:4000],
                              llm_cfg, max_tokens=2000)
        got = _parse_json_array(raw)
        return [str(k).strip() for k in got if str(k).strip()][:maks]
    except Exception as exc:                          # noqa: BLE001
        print(f"[highlight_finder] pilih kata kunci gagal ({type(exc).__name__}) - "
              f"pakai penekanan regex biasa")
        return []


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
    if progress_cb:
        progress_cb("done", 1.0)
    return highlights[:num_clips]

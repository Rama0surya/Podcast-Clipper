"""
Buang filler word ("um", "eh", dst) & pangkas jeda diam berlebih dari clip,
berdasarkan timestamp per-kata yang sudah ada dari Whisper — tidak perlu model
tambahan apapun (ala fitur "Remove filler words" & "speech enhancement" di Opus Clip,
versi sederhana yang murni berbasis data transcript).

Alur:
1. find_cuts()          -> cari rentang waktu yang mau DIBUANG (filler word + jeda berlebih)
2. apply_cuts()          -> potong video ffmpeg (pertahankan bagian yang TIDAK kena cut,
                             gabung balik pakai trim+concat) & remap timestamp semua kata
                             yang tersisa supaya caption tetap sinkron persis dengan audio
                             yang sudah dipendekkan.

PENTING: modul ini beroperasi di waktu CLIP-LOCAL (0-based, relatif terhadap awal
clip yang sudah dipotong dari podcast asli) — bukan waktu absolut podcast penuh.
Dipanggil di compose.py SEBELUM reframe, supaya semua langkah setelahnya otomatis
pakai video & timestamp yang sudah bersih.
"""
import re
from typing import List, Tuple

from . import utils
from .transcribe import Word

MIN_KEPT_SEGMENT_SEC = 0.08  # segmen sisa yang lebih pendek dari ini digabung/dibuang


def _normalize_word(text: str) -> str:
    return re.sub(r"[^\w]", "", text.lower()).strip()


def find_cuts(words: List[Word], style, clip_duration: float = None) -> List[Tuple[float, float]]:
    """
    Cari rentang waktu [start, end] yang mau dibuang dari clip:
    - kata yang cocok daftar filler word (style.filler_words, dipisah koma)
    - jeda antar kata yang lebih lama dari style.silence_threshold_sec
      (cuma bagian TENGAH jeda yang dibuang, sisa style.silence_keep_sec di tiap ujung)

    Return list (start, end) TERURUT & TIDAK OVERLAP.
    """
    cuts = []

    filler_set = set()
    if style.remove_filler_words and style.filler_words:
        filler_set = {_normalize_word(w) for w in style.filler_words.split(",") if w.strip()}

    if style.remove_filler_words and filler_set:
        for w in words:
            if _normalize_word(w.text) in filler_set:
                cuts.append((w.start, w.end))

    if style.trim_silence and len(words) >= 2:
        threshold = style.silence_threshold_sec
        keep = style.silence_keep_sec
        for a, b in zip(words, words[1:]):
            gap = b.start - a.end
            if gap > threshold and gap > keep * 2:
                cuts.append((a.end + keep, b.start - keep))

    if not cuts:
        return []

    # sort & merge rentang yang overlap/bersinggungan supaya perhitungan shift akurat
    cuts.sort(key=lambda c: c[0])
    merged = [cuts[0]]
    for start, end in cuts[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))

    return merged


def _kept_segments(cuts: List[Tuple[float, float]], total_duration: float) -> List[Tuple[float, float]]:
    """Komplemen dari `cuts` dalam rentang [0, total_duration] -> segmen yang DIPERTAHANKAN."""
    if not cuts:
        return [(0.0, total_duration)]

    kept = []
    cursor = 0.0
    for start, end in cuts:
        start = max(0.0, min(start, total_duration))
        end = max(0.0, min(end, total_duration))
        if start > cursor:
            kept.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < total_duration:
        kept.append((cursor, total_duration))

    # buang segmen yang kependekan (sisa remah-remah antar cut yang berdempetan)
    kept = [(s, e) for s, e in kept if (e - s) >= MIN_KEPT_SEGMENT_SEC]
    return kept


def _shift_at(t: float, cuts: List[Tuple[float, float]]) -> float:
    """Total durasi yang sudah dibuang SEBELUM waktu t (dipakai untuk remap timestamp)."""
    shift = 0.0
    for start, end in cuts:
        if end <= t:
            shift += (end - start)
        elif start < t < end:
            shift += (t - start)
        else:
            break
    return shift


def _word_is_cut(word: Word, cuts: List[Tuple[float, float]]) -> bool:
    """True kalau seluruh durasi kata ada di dalam salah satu rentang cut
    (artinya kata ini sendiri yang dibuang, bukan cuma kena geser waktu)."""
    for start, end in cuts:
        if start <= word.start and word.end <= end:
            return True
        if start > word.end:
            break
    return False


def remap_words(words: List[Word], cuts: List[Tuple[float, float]]) -> List[Word]:
    """Buang kata yang kena cut penuh, geser timestamp kata yang tersisa."""
    result = []
    for w in words:
        if _word_is_cut(w, cuts):
            continue
        shift_start = _shift_at(w.start, cuts)
        shift_end = _shift_at(w.end, cuts)
        new_start = max(0.0, w.start - shift_start)
        new_end = max(new_start + 0.01, w.end - shift_end)
        result.append(Word(text=w.text, start=new_start, end=new_end))
    return result


def apply_cuts(video_path: str, words: List[Word], cuts: List[Tuple[float, float]],
                out_path: str) -> Tuple[str, List[Word]]:
    """
    Potong video sesuai `cuts` (buang rentang itu, gabung sisanya), dan return
    (path_video_baru, daftar_word_yang_sudah_diremap).

    Kalau `cuts` kosong, video di-copy apa adanya (tidak ada re-encode sia-sia).
    """
    if not cuts:
        utils.run(["ffmpeg", "-y", "-i", str(video_path), "-c", "copy", str(out_path)])
        return str(out_path), list(words)

    info = utils.ffprobe_info(video_path)
    total_duration = info["duration"]
    kept = _kept_segments(cuts, total_duration)

    if not kept:
        raise ValueError("Semua bagian clip terpotong (cuts terlalu agresif) - tidak ada yang tersisa.")

    if len(kept) == 1 and kept[0] == (0.0, total_duration):
        utils.run(["ffmpeg", "-y", "-i", str(video_path), "-c", "copy", str(out_path)])
        return str(out_path), remap_words(words, cuts)

    filter_parts = []
    concat_inputs = []
    for i, (start, end) in enumerate(kept):
        filter_parts.append(
            f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{i}]"
        )
        filter_parts.append(
            f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{i}]"
        )
        concat_inputs.append(f"[v{i}][a{i}]")

    filter_complex = ";".join(filter_parts) + ";" + "".join(concat_inputs) + \
        f"concat=n={len(kept)}:v=1:a=1[outv][outa]"

    utils.run([
        "ffmpeg", "-y", "-i", str(video_path),
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
        "-c:a", "aac", "-b:a", "192k",
        str(out_path),
    ])

    return str(out_path), remap_words(words, cuts)


def estimate_removed_duration(words: List[Word], style, clip_duration: float = None) -> float:
    """Perkiraan cepat berapa detik yang akan terpotong (dipakai buat live preview UI,
    tanpa perlu benar-benar render video)."""
    cuts = find_cuts(words, style, clip_duration)
    return sum(end - start for start, end in cuts)

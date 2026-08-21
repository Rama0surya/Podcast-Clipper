"""
Transkripsi audio podcast -> teks dengan timestamp per KATA.
Pakai faster-whisper (jalan lokal, gratis, tidak perlu API key).

Kenapa word-level timestamp penting?
Karena caption "pop per kata" (ala CapCut/Opus Clip) butuh waktu mulai & selesai
tiap kata, bukan cuma per kalimat.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from . import utils
import config


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Transcript:
    words: List[Word] = field(default_factory=list)
    full_text: str = ""
    language: str = "id"

    def words_between(self, start: float, end: float) -> List[Word]:
        return [w for w in self.words if w.start >= start and w.end <= end]

    def text_between(self, start: float, end: float) -> str:
        return " ".join(w.text for w in self.words_between(start, end))


def extract_audio(video_path: str, out_wav: str) -> str:
    """Ekstrak audio mono 16kHz dari video (format yang disukai Whisper)."""
    utils.run([
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(out_wav),
    ])
    return out_wav


def transcribe_video(
    video_path: str,
    cache_json: Optional[str] = None,
    model_size: str = None,
    device: str = None,
    compute_type: str = None,
    language: str = None,
    progress_cb=None,
) -> Transcript:
    """
    Transkripsi 1 file video podcast, return objek Transcript berisi semua kata
    beserta timestamp-nya. Hasil di-cache ke JSON supaya tidak perlu transkripsi
    ulang tiap kali script dijalankan (transkripsi podcast panjang bisa makan
    banyak waktu).
    progress_cb(message, fraction) : dipanggil berkala selama transkripsi berjalan
                                      (fraction dihitung dari posisi waktu segmen / total durasi).
    """
    import json

    model_size = model_size or config.WHISPER_MODEL_SIZE
    device = device or config.WHISPER_DEVICE
    compute_type = compute_type or config.WHISPER_COMPUTE_TYPE
    language = language or config.WHISPER_LANGUAGE

    if cache_json and Path(cache_json).exists():
        data = json.loads(Path(cache_json).read_text(encoding="utf-8"))
        words = [Word(**w) for w in data["words"]]
        if progress_cb:
            progress_cb("using the cached transcript", 1.0)
        return Transcript(words=words, full_text=data["full_text"], language=data["language"])

    from faster_whisper import WhisperModel

    tmp_wav = str(Path(config.TEMP_DIR) / f"{Path(video_path).stem}_audio.wav")
    if progress_cb:
        progress_cb("extracting audio ...", 0.02)
    extract_audio(video_path, tmp_wav)

    total_duration = utils.ffprobe_info(video_path)["duration"] or 1.0

    print(f"[transcribe] load model '{model_size}' ({device}/{compute_type})...")
    if progress_cb:
        progress_cb(f"loading whisper model '{model_size}' ...", 0.05)
    model = WhisperModel(model_size, device=device, compute_type=compute_type)

    print("[transcribe] transkripsi berjalan, ini bisa makan waktu untuk podcast panjang...")
    segments, info = model.transcribe(
        tmp_wav,
        language=language,
        word_timestamps=True,
        vad_filter=True,  # buang bagian silence/noise supaya lebih akurat
    )

    words: List[Word] = []
    full_text_parts = []
    for seg in segments:
        full_text_parts.append(seg.text.strip())
        if seg.words:
            for w in seg.words:
                clean = w.word.strip()
                if clean:
                    words.append(Word(text=clean, start=w.start, end=w.end))
        if progress_cb:
            frac = 0.05 + 0.9 * min(1.0, seg.end / total_duration)
            progress_cb(f"transcribing ... ({seg.end:.0f}s / {total_duration:.0f}s)", frac)

    transcript = Transcript(
        words=words,
        full_text=" ".join(full_text_parts),
        language=info.language,
    )

    if cache_json:
        Path(cache_json).write_text(
            json.dumps({
                "words": [w.__dict__ for w in transcript.words],
                "full_text": transcript.full_text,
                "language": transcript.language,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"[transcribe] cache disimpan ke {cache_json}")

    if progress_cb:
        progress_cb("transcription done", 1.0)
    return transcript

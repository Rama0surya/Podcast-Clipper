"""
Download video dari link YouTube pakai yt-dlp — alternatif dari upload file manual.

CATATAN PENTING soal pengujian: modul ini ditulis & di-review sesuai dokumentasi
resmi yt-dlp (Python API `YoutubeDL` + `progress_hooks`), tapi TIDAK bisa diuji
end-to-end (download sungguhan) di lingkungan development karena firewall sandbox
tidak mengizinkan akses ke domain YouTube. Sudah diuji: import, validasi URL, dan
struktur pemanggilan API. Kalau ada perilaku yt-dlp yang berubah (YouTube cukup
sering ubah struktur internal), laporkan supaya bisa diperbaiki.
"""
import re
import time
from pathlib import Path
from typing import Optional

# YouTube memblokir sebagian "player client" dengan HTTP 403 di tengah unduhan,
# dan client mana yang lolos BERUBAH dari waktu ke waktu. Karena itu dicoba
# berurutan, bukan dikunci ke satu nilai.
#
# Diuji 2026-08-18 di mesin ini terhadap video publik:
#   default     -> menawarkan 144p..2160p + 6 stream audio, TAPI unduhan
#                  putus dengan 403 Forbidden di ~8%
#   android     -> unduhan BERHASIL, tapi hanya menawarkan 360p tanpa stream
#                  audio terpisah
#   android_vr  -> 403 Forbidden
#   tv          -> "The page needs to be reloaded"
#   ios / mweb / web_safari / web_embedded -> tidak menawarkan format sama sekali
#
# URUTAN DISENGAJA: `default` dicoba lebih dulu demi kualitas, walaupun saat ini
# sering 403. `android` ditaruh sebagai jaring pengaman karena andal tapi cuma
# 360p - sumber 360p yang di-upscale ke 1080x1920 hasilnya kelihatan buruk, jadi
# ia tidak boleh jadi pilihan pertama.
#
# Kalau semuanya gagal, jalan keluar sebenarnya adalah cookiefile (ekspor cookies
# browser), bukan menambah client baru secara membabi buta.
PLAYER_CLIENT_CHAIN = [None, "android", "tv_simply", "web_safari"]

# Judul video dari unduhan terakhir (dipakai untuk menamai folder output).
JUDUL_TERAKHIR = ""

# Client yang diketahui hanya menyediakan resolusi rendah - dipakai untuk
# memperingatkan pengguna, bukan untuk memblokir.
LOW_QUALITY_CLIENTS = {"android"}

from . import utils

YOUTUBE_URL_PATTERN = re.compile(
    r"^https?://(www\.)?(youtube\.com/(watch\?v=|shorts/|live/)|youtu\.be/)[\w\-]+",
    re.IGNORECASE,
)


class DownloadError(Exception):
    pass


def is_youtube_url(url: str) -> bool:
    return bool(YOUTUBE_URL_PATTERN.match((url or "").strip()))


def download_youtube(url: str, out_dir: str, progress_cb=None, cookiefile: str = None,
                     abort_on_low_res: bool = False, min_height: int = 720) -> str:
    """
    Download video YouTube ke `out_dir`, return path file mp4 hasil download.
    progress_cb(message, fraction) : dipanggil berkala selama download (dipakai Web UI).
    cookiefile : opsional, path file cookies.txt (Netscape format) untuk video yang
                 butuh login (age-restricted/private-unlisted milik sendiri).

    Format yang diminta: mp4 (h264+aac kalau tersedia) resolusi maks 1080p — cukup
    untuk pipeline reframe/caption kita, tidak perlu lebih tinggi.
    """
    url = (url or "").strip()
    if not is_youtube_url(url):
        raise DownloadError(
            "URL tidak terlihat seperti link YouTube yang valid. Contoh format yang "
            "didukung: https://www.youtube.com/watch?v=xxxx atau https://youtu.be/xxxx"
        )

    try:
        import yt_dlp
    except ImportError as exc:
        raise DownloadError(
            "Package 'yt-dlp' belum ter-install. Jalankan: pip install yt-dlp"
        ) from exc

    out_dir = utils.ensure_dir(out_dir)
    # restrictfilenames=True -> nama file otomatis aman dipakai di semua OS
    # (termasuk Windows yang melarang karakter < > : " / \ | ? *)
    outtmpl = str(out_dir / "%(title).100s [%(id)s].%(ext)s")

    last_reported = {"pct": -1}

    def _hook(d):
        if not progress_cb:
            return
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes", 0)
            if total:
                pct = downloaded / total
                pct_int = int(pct * 100)
                if pct_int != last_reported["pct"]:
                    last_reported["pct"] = pct_int
                    speed = d.get("speed")
                    speed_txt = f", {speed / 1024 / 1024:.1f} MB/s" if speed else ""
                    progress_cb(f"download {pct_int}%{speed_txt}", min(0.95, pct))
            else:
                progress_cb("downloading ...", 0.3)
        elif status == "finished":
            progress_cb("download finished, processing the file ...", 0.97)

    ydl_opts = {
        "outtmpl": outtmpl,
        "format": "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4][height<=1080]/best",
        "merge_output_format": "mp4",
        "restrictfilenames": True,
        "windowsfilenames": True,   # ekstra aman untuk nama file di Windows
        "noplaylist": True,         # kalau linknya bagian dari playlist, ambil 1 video saja
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [_hook],
        "retries": 3,
    }
    if cookiefile:
        ydl_opts["cookiefile"] = cookiefile

    if progress_cb:
        progress_cb("fetching video info ...", 0.02)

    # Dipakai untuk menyaring fallback di bawah. Dikurangi 5 detik sebagai toleransi
    # resolusi mtime & jeda antara mulai dan file benar-benar ditulis.
    started_at = time.time() - 5

    last_error = None
    info = filepath = None

    for attempt, client in enumerate(PLAYER_CLIENT_CHAIN, 1):
        opts = dict(ydl_opts)
        if client:
            opts["extractor_args"] = {"youtube": {"player_client": [client]}}
        label = client or "default"

        try:
            if attempt > 1:
                print(f"[downloader] percobaan {attempt}: player_client={label}")
                if progress_cb:
                    progress_cb(f"retrying via client '{label}' ...", 0.03)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                filepath = ydl.prepare_filename(info)
            # Periksa tinggi SEBENARNYA, bukan sekadar client mana yang dipakai:
            # video bisa saja memang cuma 480p walau diunduh lewat client default.
            tinggi = int(info.get("height") or 0)
            rendah = (client in LOW_QUALITY_CLIENTS) or (0 < tinggi < int(min_height))
            if rendah:
                warn = (f"sumber cuma {tinggi or '?'}p"
                        + (f" (client '{label}' memang hanya menyediakan resolusi rendah)"
                           if client in LOW_QUALITY_CLIENTS else "")
                        + f". Hasil render 1080x1920 akan terlihat buram. Untuk "
                          f"kualitas penuh, isi 'cookiefile' dengan cookies browser.")
                if abort_on_low_res:
                    # Dihentikan, bukan sekadar diperingatkan. Peringatan di log
                    # gampang terlewat, dan hasilnya file buram yang terlanjur
                    # dianggap jadi lalu diposting.
                    raise DownloadError(
                        f"Download dihentikan: {warn}\n"
                        f"Matikan 'abort_on_low_res' kalau memang mau melanjutkan "
                        f"dengan sumber {tinggi or '?'}p."
                    )
                print(f"[downloader] PERINGATAN: {warn}")
                if progress_cb:
                    progress_cb(f"WARNING: the source is only {tinggi or '?'}p", 0.96)
            break
        except yt_dlp.utils.DownloadError as exc:
            last_error = exc
            print(f"[downloader] client '{label}' gagal: {str(exc).splitlines()[0][:120]}")
            continue

    if info is None:
        raise DownloadError(
            f"Gagal download setelah mencoba {len(PLAYER_CLIENT_CHAIN)} player client. "
            f"Error terakhir: {last_error}\n"
            "Kalau videonya butuh login/umur, ekspor cookies browser ke file "
            "lalu isi 'cookiefile'."
        ) from last_error

    # merge_output_format bisa ubah ekstensi akhir jadi .mp4 walau ekstensi
    # sementara beda -> pastikan kita ambil path final yang benar
    final_path = Path(filepath).with_suffix(".mp4")
    if not final_path.exists():
        # Kalau ekstensi akhir ternyata bukan .mp4 (mis. merge gagal dan
        # yt-dlp menyimpan .mkv/.webm), coba path apa adanya dulu.
        as_is = Path(filepath)
        if as_is.exists():
            final_path = as_is
        else:
            # Fallback terakhir: file video terbaru DI FOLDER INI yang dibuat
            # SETELAH unduhan dimulai. Filter waktu itu penting - tanpa itu
            # glob bisa memungut file lama (mis. temp/upload_source_*.mp4)
            # dan diam-diam memproses video yang salah.
            candidates = [
                p for ext in ("*.mp4", "*.mkv", "*.webm")
                for p in out_dir.glob(ext)
                if p.stat().st_mtime >= started_at
            ]
            if candidates:
                final_path = max(candidates, key=lambda p: p.stat().st_mtime)
            else:
                raise DownloadError(
                    f"Download selesai tapi file hasilnya tidak ditemukan di {out_dir}."
                )

    # Judul asli video disimpan supaya pemanggil bisa memberi nama folder output.
    # Dipakai atribut modul (bukan mengubah tipe return) supaya kode lama yang
    # mengharapkan sebuah string tetap jalan.
    global JUDUL_TERAKHIR
    JUDUL_TERAKHIR = (info.get("title") or "").strip()

    if progress_cb:
        progress_cb("done", 1.0)
    return str(final_path)

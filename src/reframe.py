"""
Ubah video podcast (biasanya 16:9) jadi vertikal 9:16, dengan tampilan
"blurred background fill" persis seperti di video referensi:
video asli di-fit ke lebar penuh, ruang kosong atas/bawah diisi versi
blur+zoom dari video yang sama.

Ada 2 mode:
- "fit"  (default) : seluruh frame asli ditampilkan, di-scale ke lebar 1080,
                      lalu ditaruh center secara vertikal. Ini yang dipakai
                      di kedua video contoh yang di-upload user.
- "crop" (opsional) : ala AI-Youtube-Shorts-Generator, ikuti wajah pembicara
                       dan crop rapat ke 9:16 (tidak ada blur bar). Cocok untuk
                       source yang sudah landscape penuh & mau lebih "zoom in".
"""
from contextlib import contextmanager
import cv2
import numpy as np

import config
from . import utils

# OpenCV 5.0 MENGHAPUS cv2.CascadeClassifier dari namespace utama, dan tidak lagi
# memaketkan file XML haarcascade (cv2.legacy juga kosong). Penggantinya adalah
# FaceDetectorYN alias "YuNet" - detektor wajah berbasis DNN yang jauh lebih akurat
# daripada Haar, tapi butuh file model ONNX yang diunduh terpisah.
#
# Kalau modelnya belum ada, deteksi wajah dilewati dan crop jatuh ke center statis
# (lihat _build_x_expression) - render TIDAK BOLEH gagal hanya karena aset opsional.
YUNET_FILENAME = "face_detection_yunet_2023mar.onnx"
YUNET_SCORE_THRESHOLD = 0.7
YUNET_NMS_THRESHOLD = 0.3
YUNET_TOP_K = 50

_yunet_warned = False


def yunet_model_path():
    return config.MODELS_DIR / YUNET_FILENAME


@contextmanager
def _cv2_diam():
    """Bungkam peringatan OpenCV HANYA selama pembuatan detektor.

    OpenCV 5 memanggil setPreferableTarget sendiri di dalam FaceDetectorYN dan
    graph engine barunya membalas "Targets are not supported ..." — sekali per
    klip, ke stderr. Tidak ada yang bisa kita perbaiki dari sisi sini (kita tidak
    pernah memanggil fungsi itu), dan hasilnya tetap benar, jadi peringatan itu
    murni derau.

    Level log dikembalikan lagi setelahnya supaya peringatan OpenCV yang LAIN —
    yang mungkin memang penting — tetap terlihat.
    """
    try:
        import cv2.utils.logging as _log
    except ImportError:
        yield
        return
    sebelum = _log.getLogLevel()
    _log.setLogLevel(_log.LOG_LEVEL_ERROR)
    try:
        yield
    finally:
        _log.setLogLevel(sebelum)


def _make_face_detector(frame_w: int, frame_h: int):
    """Buat FaceDetectorYN, atau None kalau model/API tidak tersedia.

    Sengaja mengembalikan None (bukan raise) supaya pemanggil bisa turun ke
    center-crop dengan mulus.
    """
    global _yunet_warned
    model = yunet_model_path()
    if not model.is_file():
        if not _yunet_warned:
            _yunet_warned = True
            print(f"[reframe] model deteksi wajah belum ada ({model.name}). "
                  f"Mode crop memakai center statis. "
                  f"Jalankan `python setup_assets.py` untuk mengunduhnya.")
        return None
    if not hasattr(cv2, "FaceDetectorYN_create"):
        if not _yunet_warned:
            _yunet_warned = True
            print("[reframe] OpenCV ini tidak punya FaceDetectorYN. "
                  "Mode crop memakai center statis.")
        return None
    try:
        with _cv2_diam():
            return cv2.FaceDetectorYN_create(
                str(model), "", (frame_w, frame_h),
                YUNET_SCORE_THRESHOLD, YUNET_NMS_THRESHOLD, YUNET_TOP_K,
            )
    except cv2.error as exc:
        print(f"[reframe] gagal memuat detektor wajah: {exc}. Pakai center statis.")
        return None


def _seek_args(ss=None, to=None):
    """Argumen potong. `-ss`/`-to` ditaruh SEBELUM -i supaya seek-nya cepat
    (input seeking), lalu `-t` dihitung manual karena `-to` setelah input
    seeking dihitung relatif terhadap titik seek, bukan awal file."""
    args = []
    if ss is not None:
        args += ["-ss", f"{float(ss):.3f}"]
        if to is not None:
            args += ["-t", f"{float(to) - float(ss):.3f}"]
    elif to is not None:
        args += ["-t", f"{float(to):.3f}"]
    return args


def _fit_x_expression(in_path: str, scaled_w: int, out_w: int, style,
                      ss: float = None, to: float = None) -> str:
    """Posisi crop horizontal untuk mode fit ber-zoom.

    Saat frame di-zoom, sebagian lebar ikut terpotong. Memotong di tengah secara
    buta bisa membuang pembicara yang duduk di sisi. Jadi dipakai penjejak wajah
    yang SAMA dengan mode crop - termasuk deadzone-nya, supaya hasilnya tidak
    bergetar (terukur turun dari 7,15 ke 1,85 px/detik di v6).

    Kalau deteksi tidak tersedia, kembalikan center statis.
    """
    tengah = f"{max(0, (scaled_w - out_w) // 2)}"
    if not getattr(style, "fit_follow_face", True):
        return tengah

    try:
        samples, durasi = _sample_face_centers(
            in_path, sample_every=1.5, start_sec=ss, end_sec=to)
    except Exception as exc:                          # noqa: BLE001
        print(f"[reframe] deteksi wajah untuk fit gagal ({exc}) - crop di tengah")
        return tengah

    if not samples:
        return tengah

    return _build_x_expression(
        samples, scaled_w, out_w, durasi,
        smooth_window=int(getattr(style, "crop_smooth_window", 7)),
        deadzone_ratio=float(getattr(style, "crop_deadzone_ratio", 0.10)),
        move_duration=float(getattr(style, "crop_move_duration", 0.6)),
    )


def reframe_fit(in_path: str, out_path: str, width: int = None, height: int = None,
                grade: str = "", ss: float = None, to: float = None,
                style=None):
    """Mode default: fit lebar penuh + background blur (sama seperti video referensi).

    `grade` adalah rantai filter dari color.grade_chain() - disisipkan SETELAH
    overlay supaya foreground dan bar blur ter-grade seragam. Gratis: tidak
    menambah pass encode.

    `ss`/`to` memungkinkan pemotongan segmen dilakukan di sini juga, sehingga
    compose tidak perlu pass `cut_segment` terpisah.
    """
    width = width or config.OUTPUT_WIDTH
    height = height or config.OUTPUT_HEIGHT
    fps = getattr(style, "fps", None) or config.OUTPUT_FPS

    # --- Kenapa ada zoom di sini ---
    #
    # Tanpa zoom, sumber 16:9 di-fit ke lebar penuh menghasilkan band setinggi
    # 606 px dari 1920 - hanya 32% layar, sisanya 68% blur. Terukur, dan di ponsel
    # wajah pembicara jadi kecil. Semua klip referensi menampilkan subjek jauh
    # lebih besar.
    #
    # zoom 1.7x menaikkan band jadi 1032 px (53,8%), dengan konsekuensi 41% lebar
    # frame terpotong - karena itu posisi potongnya mengikuti wajah, bukan center
    # buta (lihat _fit_x_expression).
    zoom = max(1.0, float(getattr(style, "fit_zoom", 1.0) or 1.0))
    scaled_w = int(width * zoom)
    scaled_w -= scaled_w % 2
    band_h = int(scaled_w * 9 / 16)
    band_h -= band_h % 2
    band_h = min(band_h, height)

    if zoom > 1.0:
        x_expr = _fit_x_expression(in_path, scaled_w, width, style, ss, to)
        fg = (f"[fg]scale={scaled_w}:-2,"
              f"crop={width}:{band_h}:'{x_expr}':(ih-{band_h})/2[fgscaled];")
    else:
        fg = f"[fg]scale={width}:-2[fgscaled];"

    # Rantai grading disisipkan di ujung; kalau kosong, label overlay langsung
    # dipakai sebagai output (jangan sampai ada koma menggantung).
    if grade:
        tail = f"[bgblur][fgscaled]overlay=(W-w)/2:(H-h)/2:shortest=1[preg];[preg]{grade}[outv]"
    else:
        tail = "[bgblur][fgscaled]overlay=(W-w)/2:(H-h)/2:shortest=1[outv]"

    filter_complex = (
        f"[0:v]split=2[bg][fg];"
        f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},gblur=sigma=25,eq=brightness=-0.08:saturation=1.1[bgblur];"
        f"{fg}"
        f"{tail}"
    )
    utils.run([
        "ffmpeg", "-y", *_seek_args(ss, to), "-i", str(in_path),
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "0:a?",
        *utils.encoder_args(style, "intermediate"),
        "-c:a", "aac", "-b:a", "160k",
        "-r", str(fps),
        str(out_path),
    ])
    return out_path


def _sample_face_centers(in_path: str, sample_every: float = 1.0,
                          start_sec: float = None, end_sec: float = None):
    """Sample frame tiap `sample_every` detik, deteksi wajah dominan (paling besar),
    return list (t_detik, center_x_ratio 0..1)."""
    cap = cv2.VideoCapture(str(in_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    step = max(int(fps * sample_every), 1)

    # Batasi ke rentang yang benar-benar dirender, lalu REBASE waktunya ke 0.
    #
    # Tanpa ini, memindai seluruh file untuk klip 4 detik menghasilkan ekspresi
    # ffmpeg sepanjang 16.000 karakter DAN timeline-nya salah: `t` di output mulai
    # dari 0, sedangkan sample memakai waktu absolut sumber. Crop jadi melompat ke
    # posisi yang tidak ada hubungannya dengan isi frame.
    mulai_idx = int(max(0.0, start_sec or 0.0) * fps)
    akhir_idx = min(int(end_sec * fps) if end_sec else frame_count, frame_count)
    offset = start_sec or 0.0

    detector = _make_face_detector(w, h)
    if detector is None:
        cap.release()
        return [], (akhir_idx - mulai_idx) / fps if fps else 0

    samples = []
    idx = mulai_idx
    while idx < akhir_idx:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            break
        # YuNet menerima BGR apa adanya (tidak perlu grayscale seperti Haar).
        # detect() -> (retval, faces); faces bisa None kalau tidak ada wajah.
        # Tiap baris: [x, y, w, h, 5 titik landmark..., skor]
        try:
            _, faces = detector.detect(frame)
        except cv2.error:
            faces = None
        t = idx / fps - offset          # rebase: 0 = awal segmen yang dirender
        if faces is not None and len(faces) > 0:
            biggest = max(faces, key=lambda f: float(f[2]) * float(f[3]))
            cx = float(biggest[0]) + float(biggest[2]) / 2
            samples.append((t, cx / w))
        idx += step
    cap.release()
    return samples, (akhir_idx - mulai_idx) / fps if fps else 0


def sample_face_bottom(in_path: str, sample_every: float = 2.0):
    """Rasio batas BAWAH wajah (0..1 terhadap tinggi frame) di beberapa titik waktu.

    Dipakai untuk menaruh caption di bawah wajah, bukan menimpanya. Caption yang
    menutupi mulut pembicara adalah penanda khas editing otomatis.

    Sampelnya jarang (default tiap 2 detik) supaya biayanya kecil - kita cuma
    butuh gambaran kasar di mana wajah berada, bukan tracking presisi.
    Return list rasio; kosong kalau deteksi tidak tersedia.
    """
    cap = cv2.VideoCapture(str(in_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    step = max(int(fps * sample_every), 1)

    detector = _make_face_detector(w, h)
    if detector is None or h <= 0:
        cap.release()
        return []

    hasil = []
    idx = 0
    while idx < frame_count:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            break
        try:
            _, faces = detector.detect(frame)
        except cv2.error:
            faces = None
        if faces is not None and len(faces) > 0:
            besar = max(faces, key=lambda f: float(f[2]) * float(f[3]))
            bawah = float(besar[1]) + float(besar[3])
            hasil.append(min(1.0, max(0.0, bawah / h)))
        idx += step
    cap.release()
    return hasil


def _build_x_expression(samples, video_width: int, crop_width: int, duration: float,
                        smooth_window: int = 7, deadzone_ratio: float = 0.10,
                        move_duration: float = 0.6):
    """Bangun ffmpeg expression untuk posisi x crop yang smooth mengikuti wajah,
    berbasis interpolasi linear antar sample point (dievaluasi dengan variabel t)."""
    if not samples:
        # tidak ada wajah terdeteksi sama sekali -> center statis
        cx = video_width / 2
        return f"{max(min(cx - crop_width / 2, video_width - crop_width), 0):.1f}"

    # --- Kenapa ini tidak sekadar moving average ---
    #
    # Diukur pada video uji (459 sample): dengan MA(+-3) saja, posisi crop bergeser
    # rata-rata 7,1 piksel SETIAP DETIK tanpa henti. Mata membacanya sebagai getar,
    # bukan sebagai gerakan kamera. Editor manusia tidak pernah melakukan itu -
    # mereka MENAHAN frame diam, lalu mereframe sekali ketika subjek benar-benar
    # berpindah.
    #
    # Karena itu dipakai dua lapis:
    #   1. moving average lebih lebar (menghaluskan derau deteksi)
    #   2. DEADZONE - posisi baru diabaikan sampai selisihnya melewati ambang
    #
    # Hasil ukur MA(+-7) + deadzone 10%: gerak turun 7,15 -> 1,85 px/detik dan
    # titik yang benar-benar berpindah turun dari 379 jadi 19 (dari 458).
    xs = [s[1] * video_width for s in samples]

    window = max(1, int(smooth_window))
    smoothed = []
    for i in range(len(xs)):
        lo, hi = max(0, i - window), min(len(xs), i + window + 1)
        smoothed.append(sum(xs[lo:hi]) / (hi - lo))

    deadzone = max(0.0, float(deadzone_ratio)) * crop_width
    if deadzone > 0:
        ditahan = [smoothed[0]]
        for v in smoothed[1:]:
            ditahan.append(v if abs(v - ditahan[-1]) > deadzone else ditahan[-1])
        smoothed = ditahan

    points = list(zip([s[0] for s in samples], smoothed))
    if points[0][0] > 0:
        points.insert(0, (0.0, points[0][1]))
    if points[-1][0] < duration:
        points.append((duration, points[-1][1]))

    # bangun expression piecewise-linear bersarang: if(lt(t,t1), interp, if(lt(t,t2), ...))
    expr = None
    for i in range(len(points) - 1, 0, -1):
        t0, x0 = points[i - 1]
        t1, x1 = points[i]
        cx0 = min(max(x0 - crop_width / 2, 0), video_width - crop_width)
        cx1 = min(max(x1 - crop_width / 2, 0), video_width - crop_width)
        if t1 == t0:
            seg = f"{cx0:.1f}"
        else:
            seg = f"({cx0:.1f}+({cx1:.1f}-{cx0:.1f})*(t-{t0:.2f})/{(t1 - t0):.2f})"
        if expr is None:
            expr = seg
        else:
            expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr


def reframe_crop_facetrack(in_path: str, out_path: str, width: int = None, height: int = None,
                            grade: str = "", ss: float = None, to: float = None,
                            style=None):
    """Mode alternatif: crop rapat 9:16 mengikuti posisi wajah pembicara
    (terinspirasi dari pendekatan active-speaker crop di AI-Youtube-Shorts-Generator),
    tanpa blur padding.

    CATATAN: deteksi wajah berjalan di FILE UTUH, jadi kalau `ss`/`to` diisi,
    ekspresi x yang dihasilkan memakai timeline file asli sementara video hasil
    potong dimulai dari 0. Karena itu untuk mode ini pemotongan TIDAK dilipat -
    compose tetap memberi file yang sudah dipotong.
    """
    width = width or config.OUTPUT_WIDTH
    height = height or config.OUTPUT_HEIGHT
    fps = getattr(style, "fps", None) or config.OUTPUT_FPS

    info = utils.ffprobe_info(in_path)
    src_w, src_h, duration = info["width"], info["height"], info["duration"]
    target_ratio = width / height
    crop_h = src_h
    crop_w = int(crop_h * target_ratio)
    if crop_w > src_w:
        crop_w = src_w
        crop_h = int(crop_w / target_ratio)

    print("[reframe] mendeteksi wajah untuk auto-crop, mohon tunggu...")
    samples, real_duration = _sample_face_centers(in_path)
    x_expr = _build_x_expression(
        samples, src_w, crop_w, real_duration or duration,
        smooth_window=int(getattr(style, 'crop_smooth_window', 7)),
        deadzone_ratio=float(getattr(style, 'crop_deadzone_ratio', 0.10)),
        move_duration=float(getattr(style, 'crop_move_duration', 0.6)),
    )

    vf = (
        f"crop={crop_w}:{crop_h}:'{x_expr}':{(src_h - crop_h) // 2},"
        f"scale={width}:{height}"
    )
    if grade:
        vf += f",{grade}"
    utils.run([
        "ffmpeg", "-y", "-i", str(in_path),
        "-vf", vf,
        *utils.encoder_args(style, "intermediate"),
        "-c:a", "aac", "-b:a", "160k",
        "-r", str(fps),
        str(out_path),
    ])
    return out_path


def reframe_split(in_path: str, out_path: str, width: int = None, height: int = None,
                   divider: bool = True, grade: str = "", ss: float = None,
                   to: float = None, style=None):
    """
    Mode split-screen untuk podcast 2 speaker duduk berdampingan (layout paling umum
    di studio podcast — persis seperti video referensi "trader podcast"). Frame asli
    dibelah KIRI/KANAN, masing-masing di-crop & scale mengisi ATAS/BAWAH kanvas 9:16.

    Ini pendekatan "fixed split" (bukan active-speaker AI dinamis ala Opus Clip yang
    butuh audio diarization) - asumsinya posisi speaker tetap kiri/kanan sepanjang
    clip, yang paling umum di setup podcast studio 2 orang.
    """
    width = width or config.OUTPUT_WIDTH
    height = height or config.OUTPUT_HEIGHT
    half_h = height // 2
    fps = getattr(style, "fps", None) or config.OUTPUT_FPS

    divider_filter = ""
    if divider:
        # garis pembatas tipis supaya kelihatan jelas 2 speaker berbeda (bukan 1 frame aneh)
        divider_filter = (
            f",drawbox=x=0:y={half_h - 2}:w={width}:h=4:color=black@0.85:t=fill"
        )

    grade_tail = f",{grade}" if grade else ""
    filter_complex = (
        f"[0:v]crop=iw/2:ih:0:0,scale={width}:{half_h}:force_original_aspect_ratio=increase,"
        f"crop={width}:{half_h}[top];"
        f"[0:v]crop=iw/2:ih:iw/2:0,scale={width}:{half_h}:force_original_aspect_ratio=increase,"
        f"crop={width}:{half_h}[bottom];"
        f"[top][bottom]vstack=inputs=2{divider_filter}{grade_tail}[outv]"
    )
    utils.run([
        "ffmpeg", "-y", *_seek_args(ss, to), "-i", str(in_path),
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "0:a?",
        *utils.encoder_args(style, "intermediate"),
        "-c:a", "aac", "-b:a", "160k",
        "-r", str(fps),
        str(out_path),
    ])
    return out_path


# Mode yang bisa memotong segmen sendiri lewat -ss/-t, sehingga compose tidak perlu
# pass `cut_segment` terpisah. `crop` TIDAK termasuk: deteksi wajahnya berjalan di
# file utuh sehingga ekspresi x-nya memakai timeline yang berbeda.
SEEK_CAPABLE_MODES = {"fit", "split"}


def reframe(in_path: str, out_path: str, mode: str = "fit", **kwargs):
    if mode == "crop":
        kwargs.pop("ss", None)
        kwargs.pop("to", None)
        return reframe_crop_facetrack(in_path, out_path, **kwargs)
    if mode == "split":
        return reframe_split(in_path, out_path, **kwargs)
    return reframe_fit(in_path, out_path, **kwargs)

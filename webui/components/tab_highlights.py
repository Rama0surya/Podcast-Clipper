"""Studio step 2: let the AI find highlights, then review and edit them by hand.

The AI is good at finding *which* moment matters and routinely half a second off
about *where* it starts. That last half second is the difference between a clip
that opens mid-word and one that opens clean - so the boundaries are editable
here, and whatever you type is what gets cut. Nothing re-snaps them behind your
back; `Snap to words` is a button you press, not a rule that runs.
"""
import streamlit as st

from src import utils
from src.highlight_finder import MAX_CLIP_SEC, MIN_CLIP_SEC, _snap_to_words
from webui import pipeline_runner as pr
from webui.components.sidebar import current_llm_config

# Prefiks widget milik kartu kandidat. Dikumpulkan di satu tempat karena semuanya
# harus dibuang bersamaan saat pencarian diulang - lihat _bersihkan_key_kandidat.
PREFIKS_KANDIDAT = ("sel_", "hook_", "cap_", "title_", "hl_start_", "hl_end_")

NUDGE = (-0.5, -0.1, 0.1, 0.5)


def _bersihkan_key_kandidat():
    """Buang state widget kandidat lama.

    Streamlit mengunci nilai widget ke `key`-nya: `hook_0` yang masih tersimpan
    akan menempel di kandidat baru nomor 0, walaupun isinya dari pencarian
    sebelumnya. Tanpa ini, hasil pencarian kedua menampilkan teks - dan sekarang
    juga timestamp - milik pencarian pertama.
    """
    for k in [k for k in st.session_state
              if isinstance(k, str) and k.startswith(PREFIKS_KANDIDAT)]:
        del st.session_state[k]


def render():
    st.subheader("🔍 Find highlights with AI")

    if not st.session_state.transcript:
        st.warning("Transcribe the video in step 1 first.")
        return

    col1, col2 = st.columns(2)
    with col1:
        num_clips = st.slider("Number of clips to find", 1, 10, 3)
    with col2:
        min_score = st.slider("Minimum virality score", 1, 10, 1,
                              help="Highlights scoring below this are dropped.")

    st.session_state.custom_prompt = st.text_input(
        "🎯 Focus on a specific topic (optional)",
        value=st.session_state.custom_prompt,
        placeholder='e.g. "whenever house prices come up", "the funniest moment"',
        help="Leave empty for a general virality search. With a focus, the AI "
             "prioritises moments matching it.",
    )

    if st.button("🔎 Find highlights", type="primary"):
        cfg = current_llm_config()
        if not cfg.api_key and cfg.provider != "ollama":
            st.error("Add an API key for the AI provider in the sidebar first.")
        else:
            progress_bar = st.progress(0.0)
            status = st.empty()

            def cb(msg, frac):
                progress_bar.progress(min(max(frac, 0.0), 1.0))
                status.write(msg)

            try:
                highlights = pr.run_highlight_search(
                    st.session_state.transcript, num_clips=num_clips, min_score=min_score,
                    llm_cfg=cfg, custom_prompt=st.session_state.custom_prompt, progress_cb=cb,
                )
                _bersihkan_key_kandidat()
                st.session_state.highlights = highlights
                st.session_state.selected = {i: True for i in range(len(highlights))}
                st.session_state.render_results = {}
                if highlights:
                    st.success(f"Found {len(highlights)} highlights.")
                else:
                    st.warning("No highlights found. Try a lower minimum score or a "
                               "different topic focus.")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Highlight search failed: {exc}")

    if st.session_state.highlights:
        st.write("### Candidate clips")
        st.caption("Tick the clips you want to render. Watch the preview, nudge the "
                   "in/out points until they land clean, then edit the suggested "
                   "caption on the right.")
        for i, h in enumerate(st.session_state.highlights):
            _kartu_kandidat(i, h)


# --------------------------------------------------------------------------- #
# kartu kandidat
# --------------------------------------------------------------------------- #
def _kartu_kandidat(i: int, h):
    with st.container(border=True):
        c1, c2 = st.columns([1, 7])
        with c1:
            st.session_state.selected[i] = st.checkbox(
                "Render", value=st.session_state.selected.get(i, True), key=f"sel_{i}",
            )
        with c2:
            durasi = max(0.0, h.end - h.start)
            st.markdown(
                f"**{h.title}**  ·  ⭐ {h.virality_score}/10  ·  "
                f"⏱ {durasi:.1f}s "
                f"({utils.format_mmss(h.start)}–{utils.format_mmss(h.end)})"
            )
            kiri, kanan = st.columns([1, 1.3])

            with kiri:
                _preview(h)
                _editor_trim(i, h)

            with kanan:
                h.hook_caption = st.text_input(
                    "Hook caption (shown over the opening)",
                    value=h.hook_caption, key=f"hook_{i}",
                )
                h.suggested_caption = st.text_area(
                    "Suggested post caption",
                    value=h.suggested_caption, key=f"cap_{i}", height=110,
                    help="This is what you paste on TikTok/IG/YouTube. Edit it "
                         "freely - your edit is saved into metadata.json.",
                )
                if h.suggested_hashtags:
                    st.caption("Hashtags: " + " ".join(h.suggested_hashtags))
                with st.expander("More detail"):
                    h.title = st.text_input("Internal title (becomes the filename)",
                                            value=h.title, key=f"title_{i}")
                    st.caption(f"Why the AI picked it: {h.reason}")
                    if getattr(h, "keywords", None):
                        st.caption("Highlighted words: " + ", ".join(h.keywords))


def _preview(h):
    """Preview diputar LANGSUNG dari video sumber pada rentang kandidat - tanpa
    render sama sekali, jadi instan dan gratis.

    start_time/end_time menerima float (diverifikasi di Streamlit 1.61), jadi
    hasil nudge 0,1 detik benar-benar terdengar di preview, bukan dibulatkan.
    """
    vp = st.session_state.get("video_path")
    if not vp:
        st.caption("The preview needs the source video loaded first.")
        return
    try:
        st.video(vp, start_time=float(h.start), end_time=float(h.end) + 0.5)
        st.caption("Raw preview - captions, hook and effects only appear after "
                   "rendering.")
    except Exception as exc:                          # noqa: BLE001
        st.caption(f"Preview unavailable: {exc}")


def _baris_waktu(label: str, i: int, h, medan: str):
    """Satu baris: kolom teks mm:ss.d + empat tombol nudge.

    Kolomnya di-seed SEKALI lalu dibiarkan dimiliki session_state, dan `value=`
    sengaja TIDAK dipakai. Tombol nudge/Reset/Snap menulis key ini lewat Session
    State API; menambahkan `value=` di atasnya membuat dua sumber kebenaran untuk
    satu widget - Streamlit menandainya sebagai peringatan, dan pada rerun tertentu
    angka hasil nudge memang bisa tertimpa nilai lama.

    Key-nya dibuang saat pencarian diulang (lihat _bersihkan_key_kandidat), jadi
    seed di bawah ini berjalan lagi untuk kandidat yang baru.
    """
    key = f"hl_{medan}_{i}"
    if key not in st.session_state:
        st.session_state[key] = utils.format_mmss(getattr(h, medan), 1)

    kolom = st.columns([3, 1, 1, 1, 1])

    with kolom[0]:
        teks = st.text_input(label, key=key)
    detik = utils.parse_mmss(teks)
    if detik is None:
        st.caption(f"⚠️ `{teks}` is not a time - keeping "
                   f"{utils.format_mmss(getattr(h, medan), 1)}")
    else:
        setattr(h, medan, detik)

    for kol, delta in zip(kolom[1:], NUDGE):
        with kol:
            st.button(f"{delta:+.1f}".replace("+", "＋").replace("-", "−"),
                      key=f"{key}_n{delta}", use_container_width=True,
                      on_click=_geser, args=(h, medan, delta, key))


def _geser(h, medan: str, delta: float, key: str):
    """Callback tombol nudge.

    Nilai kolom teks WAJIB ikut ditulis ulang di sini. Streamlit mengabaikan
    `value=` untuk key yang sudah ada, jadi kalau hanya objeknya yang digeser,
    kolomnya akan tetap menampilkan angka lama dan menimpanya kembali pada rerun
    berikutnya.
    """
    baru = max(0.0, round(getattr(h, medan) + delta, 2))
    setattr(h, medan, baru)
    st.session_state[key] = utils.format_mmss(baru, 1)


def _editor_trim(i: int, h):
    with st.container(border=True):
        st.caption("**Trim** — typed values are used exactly as entered.")
        _baris_waktu("Start", i, h, "start")
        _baris_waktu("End", i, h, "end")

        durasi = h.end - h.start
        if durasi <= 0:
            st.error(f"End is before start ({utils.format_mmss(h.end, 1)} ≤ "
                     f"{utils.format_mmss(h.start, 1)}). This clip cannot render.")
        else:
            st.markdown(f"⏱ **{durasi:.1f}s**")
            # Peringatan, bukan penghalang: batas ini panduan bentuk short-form,
            # dan kamu boleh sengaja melanggarnya.
            if durasi < MIN_CLIP_SEC:
                st.caption(f"ℹ️ Shorter than the usual {MIN_CLIP_SEC:.0f}s floor - "
                           f"fine if you meant it.")
            elif durasi > MAX_CLIP_SEC:
                st.caption(f"ℹ️ Longer than the usual {MAX_CLIP_SEC:.0f}s ceiling - "
                           f"fine if you meant it.")

        b1, b2 = st.columns(2)
        with b1:
            st.button("↩ Reset to AI", key=f"hl_reset_{i}", use_container_width=True,
                      on_click=_reset_ai, args=(i, h),
                      help=f"Back to {utils.format_mmss(h.ai_start, 1)}–"
                           f"{utils.format_mmss(h.ai_end, 1)}")
        with b2:
            st.button("⇥ Snap to words", key=f"hl_snap_{i}", use_container_width=True,
                      on_click=_snap, args=(i, h),
                      help="Move both ends to the nearest word boundary so the clip "
                           "never opens or closes mid-word.")


def _reset_ai(i: int, h):
    h.start, h.end = float(h.ai_start), float(h.ai_end)
    _tulis_ulang_kolom(i, h)


def _snap(i: int, h):
    """Bulatkan ke batas kata - HANYA saat tombol ini ditekan.

    Memakai _snap_to_words yang sama dengan jalur AI, tapi batas durasinya
    dilonggarkan: di sini kamu yang menentukan panjangnya, fungsi ini cuma
    diminta merapikan ujungnya.
    """
    tr = st.session_state.get("transcript")
    if tr is None:
        return
    s, e = _snap_to_words(tr, float(h.start), float(h.end),
                          min_duration=0.0, max_duration=float("inf"))
    h.start, h.end = float(s), float(e)
    _tulis_ulang_kolom(i, h)


def _tulis_ulang_kolom(i: int, h):
    st.session_state[f"hl_start_{i}"] = utils.format_mmss(h.start, 1)
    st.session_state[f"hl_end_{i}"] = utils.format_mmss(h.end, 1)

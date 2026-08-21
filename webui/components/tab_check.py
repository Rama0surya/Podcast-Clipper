"""Studio step 3: prove the style and the sound are right BEFORE the full render.

The problem this solves: judging a clip meant leaving Studio for the Style and
Audio tabs, and switching tabs hides Studio. You came back with no way to tell
whether the look suited this particular clip or whether the music sat at the
right level.

So this panel answers both questions in place:

- **Left** - one real frame of THIS clip, produced by the actual reframe + grade +
  caption chain, with the words that are genuinely spoken at that second. Not the
  generic sample frame the Style tab shows.
- **Right** - a summary of everything that will be applied, plus the six controls
  most often reconsidered right before rendering.

Studio does not OWN any setting. The full controls stay in 🎨 Style and 🔊 Audio;
these are shortcuts writing to the same object, kept in sync by state.bind/commit.
"""
from pathlib import Path

import streamlit as st

import config
from src import color as color_mod, presets as presets_mod, utils
from webui import pipeline_runner as pr
from webui import state as state_mod

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".flac")


def render():
    st.subheader("🔎 Look & sound check")

    highlights = st.session_state.highlights
    if not highlights:
        st.warning("Find highlights in step 2 first - this panel previews a real clip.")
        return
    if not st.session_state.get("video_path"):
        st.warning("The source video is not loaded.")
        return

    style = st.session_state.style

    terpilih = [i for i, v in st.session_state.selected.items() if v] or list(range(len(highlights)))
    label = {
        i: f"Clip {i + 1}: {highlights[i].title}  "
           f"({utils.format_mmss(highlights[i].start)}–{utils.format_mmss(highlights[i].end)})"
        for i in terpilih
    }
    pilih = st.selectbox("Clip to inspect", terpilih, format_func=lambda i: label[i],
                         key="chk_klip")
    h = highlights[pilih]

    kiri, kanan = st.columns([1, 1.15])
    with kiri:
        _bukti_visual(h, style)
    with kanan:
        _ringkasan(style)
        _kontrol_cepat(style)


# --------------------------------------------------------------------------- #
# kiri - bukti visual
# --------------------------------------------------------------------------- #
def _bukti_visual(h, style):
    durasi = max(0.0, h.end - h.start)
    st.markdown(f"**⏱ {durasi:.1f}s** · {utils.format_mmss(h.start)}–{utils.format_mmss(h.end)}")

    posisi = st.slider("Preview at", 0.0, max(0.1, durasi - 1.2),
                       min(durasi * 0.4, max(0.0, durasi - 1.2)), 0.5,
                       key="chk_at",
                       help="Which second of the clip to sample.")
    st.caption(f"= {utils.format_mmss(h.start + posisi, 1)} in the podcast")

    # Tombol, bukan otomatis: fungsi ini memanggil ffmpeg dua kali (~3 detik), jadi
    # menjalankannya tiap slider bergeser akan membuat panel ini terasa macet.
    if st.button("🖼 Render preview frame", key="chk_render", use_container_width=True,
                 type="primary"):
        with st.spinner("running the real reframe + caption chain..."):
            try:
                hasil = pr.preview_clip_frame(
                    st.session_state.video_path, st.session_state.transcript,
                    h, style, at_sec=h.start + posisi,
                )
                st.session_state.chk_hasil = hasil
            except Exception as exc:                  # noqa: BLE001
                st.session_state.chk_hasil = None
                st.error(f"Preview failed: {type(exc).__name__}: {exc}")

    hasil = st.session_state.get("chk_hasil")
    if hasil and Path(hasil["file"]).is_file():
        st.image(hasil["file"], width="stretch",
                 caption=f"Real render chain at {utils.format_mmss(hasil['at'], 1)}")
        if hasil["words"]:
            st.caption("Words burned in: " + " ".join(hasil["words"]))
        else:
            st.caption("No speech at this second - framing only.")
    else:
        st.info("Press the button above to render one frame of this clip through the "
                "real chain: framing, zoom, color grade, and the actual captions.")

    with st.expander("Cards", expanded=False):
        try:
            st.image(pr.preview_hook_card(style), caption="Opening hook card",
                     width="stretch")
        except Exception as exc:                      # noqa: BLE001
            st.error(f"Hook preview failed: {exc}")
        if style.add_closing:
            try:
                st.image(pr.preview_cta_card(style), caption="Closing CTA card",
                         width="stretch")
            except Exception as exc:                  # noqa: BLE001
                st.error(f"CTA preview failed: {exc}")
        else:
            st.caption("Ending card is off.")


# --------------------------------------------------------------------------- #
# kanan - ringkasan
# --------------------------------------------------------------------------- #
def _pill(ok: bool, teks: str) -> str:
    kelas = "pc-pill--ok" if ok else "pc-pill--warn"
    return f'<span class="pc-pill {kelas}">{"✅" if ok else "○"} {teks}</span>'


def _nama_track(style) -> str:
    if style.bgm_path:
        return Path(style.bgm_path).name
    lagu = _daftar_musik()
    return f"auto ({lagu[0].name})" if lagu else "auto (none found)"


def _daftar_musik():
    d = Path(config.MUSIC_DIR)
    if not d.is_dir():
        return []
    return sorted([f for f in d.iterdir() if f.suffix.lower() in AUDIO_EXTS])


def _ringkasan(style):
    st.markdown("#### What will be applied")

    grade = dict(color_mod.grade_labels()).get(style.color_grade, style.color_grade)
    framing = style.reframe_mode + (f" · {style.fit_zoom:.2f}x"
                                    if style.reframe_mode == "fit" else "")
    gerak = []
    if style.punch_enabled:
        gerak.append("punch-in")
    if style.shot_variation:
        gerak.append("shot variation")

    pills = [
        _pill(True, f"Framing: {framing}"),
        _pill(style.color_grade != "none", f"Color: {grade}"),
        _pill(True, f"Captions: {style.caption_font_size}px / "
                    f"{style.caption_words_per_group} words"),
        _pill(style.caption_keyword_color, "Keyword color"),
        _pill(bool(gerak), f"Motion: {', '.join(gerak) if gerak else 'static frame'}"),
        _pill(style.broll_provider != "off", f"B-roll: {style.broll_provider}"),
        _pill(style.bgm_enabled,
              f"Music: {_nama_track(style)} @ {style.bgm_gain_db:.0f} dB"
              if style.bgm_enabled else "Music: off"),
        _pill(style.sfx_enabled,
              f"SFX: {style.sfx_gain_db:.0f} dB" if style.sfx_enabled else "SFX: off"),
        _pill(style.add_closing, "Ending card" if style.add_closing else "No ending card"),
    ]
    st.markdown("".join(pills), unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# kanan - kontrol cepat
# --------------------------------------------------------------------------- #
def _kontrol_cepat(style):
    st.markdown("#### Quick adjust")

    preset_labels = ["(keep current)"] + [p.label for p in presets_mod.STYLE_PRESETS]
    preset_keys = [None] + [p.key for p in presets_mod.STYLE_PRESETS]
    dipilih = st.selectbox("Style preset", preset_labels, index=0, key="chk_preset")
    kunci_preset = preset_keys[preset_labels.index(dipilih)]
    if kunci_preset and st.button("Apply preset", key="chk_preset_go",
                                  use_container_width=True):
        presets_mod.apply_preset(style, kunci_preset)
        st.session_state.style_preset = kunci_preset
        # bayangan dibuang supaya semua pintasan di bawah ikut nilai preset baru
        _lupakan_bayangan()
        st.rerun()

    if style.reframe_mode == "fit":
        k = "chk_fit_zoom"
        state_mod.bind(k, float(style.fit_zoom))
        style.fit_zoom = state_mod.commit(k, st.slider(
            "Video size", 1.0, 2.2, key=k, step=0.05,
            help="How much of the 9:16 screen the video band fills.",
        ))

    gkeys = [k for k, _ in color_mod.grade_labels()]
    glabels = [lbl for _, lbl in color_mod.grade_labels()]
    k = "chk_grade"
    state_mod.bind(k, style.color_grade if style.color_grade in gkeys else gkeys[0])
    pilihan = st.selectbox("Color grade", gkeys, key=k,
                           format_func=lambda x: glabels[gkeys.index(x)])
    style.color_grade = state_mod.commit(k, pilihan)

    st.divider()

    k = "chk_bgm_on"
    state_mod.bind(k, bool(style.bgm_enabled))
    style.bgm_enabled = state_mod.commit(k, st.toggle("Background music", key=k))

    if style.bgm_enabled:
        lagu = _daftar_musik()
        if lagu:
            nama = ["(automatic - first file)"] + [f.name for f in lagu]
            sekarang = Path(style.bgm_path).name if style.bgm_path else nama[0]
            k = "chk_bgm_track"
            state_mod.bind(k, sekarang if sekarang in nama else nama[0])
            dipilih_lagu = st.selectbox("Track", nama, key=k)
            state_mod.commit(k, dipilih_lagu)
            style.bgm_path = ("" if dipilih_lagu == nama[0]
                              else str(config.MUSIC_DIR / dipilih_lagu))
        else:
            st.caption("ℹ️ `assets/music/` is empty - nothing to play.")

        k = "chk_bgm_gain"
        state_mod.bind(k, float(style.bgm_gain_db))
        style.bgm_gain_db = state_mod.commit(k, st.slider(
            "Music level (dB)", -40.0, -6.0, key=k, step=1.0,
        ))

    k = "chk_sfx_on"
    state_mod.bind(k, bool(style.sfx_enabled))
    style.sfx_enabled = state_mod.commit(k, st.toggle("Sound effects", key=k))
    if style.sfx_enabled:
        k = "chk_sfx_gain"
        state_mod.bind(k, float(style.sfx_gain_db))
        style.sfx_gain_db = state_mod.commit(k, st.slider(
            "SFX level (dB)", -24.0, 0.0, key=k, step=1.0,
        ))

    st.caption("Full controls live in the **🎨 Style** and **🔊 Audio** tabs - these "
               "are shortcuts to the same settings.")


def _lupakan_bayangan():
    """Buang bayangan bind() supaya pintasan ikut nilai model yang baru.

    Dipakai setelah apply_preset menulis banyak field sekaligus: tanpa ini,
    bayangan yang masih cocok dengan nilai LAMA membuat widget menahan angka
    lamanya dan menimpa preset yang baru saja diterapkan.
    """
    for k in [k for k in st.session_state
              if isinstance(k, str) and k.startswith("_shadow_chk_")]:
        del st.session_state[k]

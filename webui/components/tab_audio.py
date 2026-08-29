"""Tab 🔊 Audio - everything that makes sound, in one place.

Two rules kept here on purpose:

1. Every switch that affects the audio mix lives in THIS tab. Splitting the BGM
   toggle from the music library across two tabs forced users to hop back and
   forth for a single decision.
2. Any button that SPENDS CREDIT states the cost first and needs its own click.
   No generation ever happens as a side effect of changing a setting.
"""
from pathlib import Path

import streamlit as st

import config
from src import audio_design, elevenlabs_client as el
from webui import pipeline_runner as pr
from webui import state as state_mod
from webui.components import health

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".flac")


def _daftar(folder) -> list:
    d = Path(folder)
    if not d.is_dir():
        return []
    return sorted([f for f in d.iterdir() if f.suffix.lower() in AUDIO_EXTS])


def _pemutar(files, kolom: int = 2, key_prefix: str = "aud"):
    if not files:
        st.caption("(empty)")
        return
    cols = st.columns(kolom)
    for i, f in enumerate(files):
        with cols[i % kolom]:
            st.caption(f.name)
            try:
                st.audio(str(f))
            except Exception as exc:                  # noqa: BLE001
                st.error(f"cannot play: {exc}")


def render():
    st.subheader("🔊 Audio")
    style = st.session_state.style

    el_key = st.session_state.get("elevenlabs_api_key", "")
    el_siap = el.is_configured(el_key)

    _mix(style)
    _status_elevenlabs(el_key, el_siap)
    _pustaka(style)
    _generate_pustaka()
    _per_klip(style, el_siap)


# --------------------------------------------------------------------------- #
# 1. mixer - saklar yang benar-benar mengubah hasil render
# --------------------------------------------------------------------------- #
def _mix(style):
    assets = pr.check_assets()

    with st.container(border=True):
        st.markdown("#### 🎚️ Mix")
        st.caption("These switches decide what you actually hear in the rendered clip.")

        kiri, kanan = st.columns(2)

        with kiri:
            # bind/commit: saklar ini juga muncul sebagai pintasan di Studio.
            # Lihat webui/state.py untuk alasannya.
            state_mod.bind("aud_bgm_on", bool(style.bgm_enabled))
            style.bgm_enabled = state_mod.commit("aud_bgm_on", st.toggle(
                "Background music", key="aud_bgm_on",
                disabled=not assets.get("music_ok"),
                help=("Put music files in assets/music/ first."
                      if not assets.get("music_ok") else
                      "Ducked automatically whenever someone is speaking."),
            ))
            if not assets.get("music_ok"):
                st.caption("ℹ️ `assets/music/` is empty, so music is off. "
                           "See the README in that folder.")
            elif style.bgm_enabled:
                state_mod.bind("aud_bgm_gain", float(style.bgm_gain_db))
                style.bgm_gain_db = state_mod.commit("aud_bgm_gain", st.slider(
                    "Music level (dB)", -40.0, -6.0, key="aud_bgm_gain", step=1.0))
                style.bgm_duck_enabled = st.toggle(
                    "Duck the music under speech", value=style.bgm_duck_enabled)
                style.bgm_per_mood = st.checkbox(
                    "Pick music by mood", value=style.bgm_per_mood,
                    help="Looks in assets/music/<mood>/ (tenang, hangat, tegang, "
                         "gelap, netral) and gives each clip a different track. "
                         "With a flat assets/music/ folder every clip gets the "
                         "same one.")

        with kanan:
            state_mod.bind("aud_sfx_on", bool(style.sfx_enabled))
            style.sfx_enabled = state_mod.commit("aud_sfx_on", st.toggle(
                "Sound effects", key="aud_sfx_on",
                disabled=not assets.get("sfx_ok"),
                help=("Run `python setup_assets.py` first."
                      if not assets.get("sfx_ok") else
                      "Whoosh, impact and ding at structural moments."),
            ))
            if style.sfx_enabled:
                style.sfx_on_hook = st.checkbox("Impact on the opening",
                                                value=style.sfx_on_hook)
                style.sfx_on_transition = st.checkbox("Whoosh on the transition",
                                                      value=style.sfx_on_transition)
                style.sfx_on_emphasis = st.checkbox(
                    "Ding on key words", value=style.sfx_on_emphasis,
                    help="ON by default. Without it the only sound effects land in "
                         "the first 4 seconds and the rest of the clip is silent. "
                         "Cues follow the key words the AI picked, so they land on "
                         "the same words as the punch-in.")
                c1, c2 = st.columns(2)
                with c1:
                    style.sfx_max_cues = st.number_input("Max cues", 1, 20,
                                                         int(style.sfx_max_cues))
                with c2:
                    state_mod.bind("aud_sfx_gain", float(style.sfx_gain_db))
                    style.sfx_gain_db = state_mod.commit("aud_sfx_gain", st.slider(
                        "SFX level (dB)", -24.0, 0.0, key="aud_sfx_gain", step=1.0))
                c1, c2 = st.columns(2)
                with c1:
                    style.sfx_min_gap_sec = st.slider(
                        "Min gap between cues (s)", 1.0, 8.0,
                        float(style.sfx_min_gap_sec), step=0.5)
                with c2:
                    style.sfx_variasi = st.checkbox(
                        "Vary the SFX per clip", value=style.sfx_variasi,
                        help="Rotates through the variants in assets/sfx/ so three "
                             "clips in a batch do not sound identical.")


# --------------------------------------------------------------------------- #
# 2. status penyedia
# --------------------------------------------------------------------------- #
def _status_elevenlabs(el_key, el_siap):
    with st.container(border=True):
        st.markdown("#### ElevenLabs status")
        if not el_siap:
            st.info(
                "No ElevenLabs API key yet. Add one in the **⚙️ Settings** tab or as "
                "`ELEVENLABS_API_KEY` in `.env`. Without it everything still works "
                "using the free synthetic ffmpeg SFX and whatever music you add "
                "yourself.",
                icon="ℹ️",
            )
        else:
            if st.button("Check quota", key="run_el_quota"):
                with st.spinner("contacting ElevenLabs..."):
                    r = health.test_elevenlabs(el_key)
                if r["ok"]:
                    st.success(r["pesan"])
                    if r.get("detail"):
                        st.caption(r["detail"])
                else:
                    st.error(r["pesan"])


# --------------------------------------------------------------------------- #
# 3. pustaka
# --------------------------------------------------------------------------- #
def _pustaka(style):
    kiri, kanan = st.columns(2)

    with kiri:
        with st.container(border=True):
            musik = _daftar(config.MUSIC_DIR)
            st.markdown(f"#### 🎵 Music ({len(musik)})")
            st.caption("The first file is used automatically when music is on and "
                       "nothing specific is picked.")
            _pemutar(musik, kolom=1, key_prefix="mus")

            if musik:
                nama = ["(automatic - first file)"] + [f.name for f in musik]
                sekarang = Path(style.bgm_path).name if style.bgm_path else nama[0]
                state_mod.bind("pilih_bgm", sekarang if sekarang in nama else nama[0])
                pilih = state_mod.commit("pilih_bgm",
                                         st.selectbox("Track to use", nama, key="pilih_bgm"))
                style.bgm_path = "" if pilih == nama[0] else str(config.MUSIC_DIR / pilih)

    with kanan:
        with st.container(border=True):
            sfx = _daftar(config.SFX_DIR)
            st.markdown(f"#### 💥 Sound effects ({len(sfx)})")
            st.caption("The filename decides the role: `impact*` = opening, "
                       "`whoosh*` = transition, `ding*` = emphasis.")
            _pemutar(sfx, kolom=1, key_prefix="sfx")

            if sfx:
                st.caption("Currently used per role:")
                for peran, nama_peran in (("hook", "opening"),
                                          ("transition", "transition"),
                                          ("emphasis", "emphasis")):
                    p = audio_design.pick_sfx(peran)
                    st.markdown(f"- **{nama_peran}**: `{Path(p).name if p else '—'}`")


# --------------------------------------------------------------------------- #
# 4. mengisi pustaka (berbayar)
# --------------------------------------------------------------------------- #
def _generate_pustaka():
    with st.container(border=True):
        st.markdown("#### ✨ Fill the library with ElevenLabs")
        st.caption(
            "Generate once, reuse forever. This spends **paid credit**, so it never "
            "runs without an explicit command from you."
        )
        st.info(
            "**Music needs a paid ElevenLabs plan** (`Music API is not available for "
            "free users`). Sound effects work on every plan, free included.",
            icon="💡",
        )
        st.caption("Run it from a terminal so the cost is always your own decision:")
        st.code("python setup_assets.py --el-sfx-only     # sound effects only (works on free)\n"
                "python setup_assets.py --elevenlabs      # music + sound effects (paid plan)",
                language="bash")


# --------------------------------------------------------------------------- #
# 5. musik khusus per klip
# --------------------------------------------------------------------------- #
def _per_klip(style, el_siap):
    with st.container(border=True):
        st.markdown("#### 🎯 Per-clip music")
        mode_perclip = st.toggle(
            "Generate fresh music matching each clip's topic",
            value=(style.audio_source == "elevenlabs_perclip"),
            key="run_perclip",
            disabled=not el_siap,
            help="The AI writes a music prompt from the clip topic and ElevenLabs "
                 "renders it. Paid, but the result is cached.",
        )
        style.audio_source = "elevenlabs_perclip" if mode_perclip else "library"

        if mode_perclip:
            st.warning(
                "This calls the API for every new prompt. Results are cached by prompt "
                "hash, so re-rendering the same clip does **not** call it again.",
                icon="💰",
            )
            style.el_music_prompt = st.text_input(
                "Manual music prompt (empty = written by the AI from the clip topic)",
                value=style.el_music_prompt, key="el_prompt",
            )
            c1, c2 = st.columns(2)
            with c1:
                style.el_music_model = st.radio(
                    "Model", ["music_v2", "music_v1"], horizontal=True,
                    index=0 if style.el_music_model == "music_v2" else 1,
                    key="el_model",
                )
            with c2:
                detik = st.slider("Music length (seconds)", 10, 120,
                                  int(style.el_music_length_ms / 1000), 5, key="el_len")
                style.el_music_length_ms = detik * 1000
            style.el_cache_enabled = st.checkbox("Use cache", value=style.el_cache_enabled,
                                                 key="el_cache")

            cache_dir = Path(config.TEMP_DIR) / "el_cache"
            n_cache = len(list(cache_dir.glob("*.mp3"))) if cache_dir.is_dir() else 0
            st.caption(f"Cache right now: {n_cache} files in `temp/el_cache/`")

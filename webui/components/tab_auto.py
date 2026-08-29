"""Tab ⚡ Auto - paste a YouTube link, press one button, get clips.

Every setting comes from the sidebar plus the 🎨 Style and 🔊 Audio tabs, so this
tab deliberately owns no controls of its own: one source of truth, and no way for
Auto and Studio to ever produce different results.
"""
from pathlib import Path

import streamlit as st

import config
from src import (broll as broll_mod, color as color_mod, downloader,
                 gemini_video)
from webui import pipeline_runner as pr
from webui.components import gallery
from webui.components.sidebar import current_llm_config


def _settings_summary(style):
    grade_label = dict(color_mod.grade_labels()).get(style.color_grade, style.color_grade)
    rows = [
        ("AI provider", f"{st.session_state.llm_provider} / {st.session_state.llm_model}"),
        ("Whisper", f"{st.session_state.whisper_model_size} @ {st.session_state.whisper_device}"),
        ("Framing", f"{style.reframe_mode}"
                    + (f", {style.fit_zoom:.2f}x" if style.reframe_mode == "fit" else "")),
        ("Color", grade_label),
        ("Opening", f"{style.hook_style}, {style.hook_duration_sec:.1f}s"),
        ("B-roll", style.broll_provider),
        ("Music / SFX", f"{'on' if style.bgm_enabled else 'off'} / "
                        f"{'on' if style.sfx_enabled else 'off'}"),
        ("Encoder", style.video_encoder),
    ]
    return rows


def render():
    st.subheader("⚡ Automatic mode")
    st.caption(
        "Paste a YouTube link (or a local file path) and press one button. It "
        "downloads, transcribes, finds the strongest moments, and renders every clip "
        "using the settings from the sidebar and the **🎨 Style** tab."
    )

    style = st.session_state.style

    st.session_state.auto_url = st.text_input(
        "YouTube link or file path",
        value=st.session_state.get("auto_url", ""),
        placeholder="https://www.youtube.com/watch?v=...",
    )

    c1, c2 = st.columns(2)
    with c1:
        num_clips = st.slider("Number of clips", 1, 10, 3, key="auto_num_clips")
    with c2:
        min_score = st.slider("Minimum score", 1, 10, 1, key="auto_min_score")

    # --- how the AI looks for highlights ---
    with st.container(border=True):
        st.markdown("**How the AI finds moments**")
        gemini_key = (st.session_state.get("llm_api_key", "")
                      if st.session_state.get("llm_provider") == "gemini"
                      else config.GEMINI_API_KEY)
        alasan = gemini_video.alasan_tidak_tersedia(
            gemini_key, st.session_state.get("llm_provider", ""))
        bisa_video = not alasan and downloader.is_youtube_url(
            (st.session_state.get("auto_url") or "").strip())

        opsi = ["Read the transcript (works with every provider)",
                "Send the link to Gemini - the model watches the video"]
        pilih = st.radio(
            "How AI finds moments", opsi,
            index=1 if style.highlight_source == "gemini_video" and bisa_video else 0,
            key="run_hl_source", disabled=not bisa_video,
        )
        style.highlight_source = "gemini_video" if pilih == opsi[1] else "transcript"

        if not bisa_video:
            sebab = alasan or "This mode needs a YouTube link, not a local file."
            st.caption(f"Second option disabled: {sebab}")
        elif style.highlight_source == "gemini_video":
            # Daftar model ditanya langsung ke key yang dipakai. Sebelumnya
            # dikunci di konstanta, jadi model baru tidak bisa dipilih dan model
            # yang sudah ditarik tetap ditawarkan lalu gagal 404 saat dipakai.
            tersedia = gemini_video.daftar_model(gemini_key)
            sekarang = style.gemini_video_model or gemini_video.model_default(gemini_key)
            if sekarang not in tersedia:
                tersedia = [sekarang] + tersedia
            style.gemini_video_model = st.selectbox(
                "Gemini model", tersedia, index=tersedia.index(sekarang),
                key="run_gemini_model",
                help="Read live from your API key, so it is never out of date.",
            )
            st.warning(
                "Gemini watches the entire video. **Heavy on quota** - one long "
                "podcast costs around 424,000 tokens and takes 1-2 minutes. What you "
                "get for it: the model sees expression and gesture, not just text. "
                "Whisper still runs afterwards, because per-word captions need "
                "word-level timestamps that Gemini does not return.",
                icon="💸",
            )

    custom_prompt = st.text_input(
        "Topic focus (optional)",
        value=st.session_state.get("custom_prompt", ""),
        placeholder='e.g. "moments about house prices"',
    )

    # ---- b-roll copyright warning ----
    if style.broll_provider == "youtube":
        st.warning(
            "**B-roll from YouTube.** " + broll_mod.LICENSE_NOTES["youtube"] + "\n\n"
            "The crop, zoom and color grading in this program exist to make footage "
            "match the clip's look - **not** to avoid a claim, and they cannot do "
            "that. For the safe route, switch the b-roll source to **Pexels** in the "
            "Style tab.",
            icon="⚠️",
        )

    # ---- settings summary ----
    with st.expander("Settings that will be used", expanded=False):
        for k, v in _settings_summary(style):
            st.markdown(f"- **{k}**: {v}")
        st.caption("Change them in the sidebar, the 🎨 Style tab or the 🔊 Audio tab.")

    # ---- asset health ----
    with st.expander("Asset health", expanded=False):
        a = pr.check_assets()
        if a.get("error"):
            st.error(a["error"])
        else:
            fonts = (f"✅ {len(a['fonts'])} files" if a["fonts_ok"]
                     else "⚠️ empty (falls back to a system font)")
            sfx = (f"✅ {len(a['sfx'])} files" if a["sfx_ok"]
                   else "⚠️ empty (sound effects off)")
            music = (f"✅ {len(a['music'])} files" if a["music_ok"]
                     else "ℹ️ empty (background music off)")
            st.markdown(f"- Fonts: {fonts}\n- Sound effects: {sfx}\n- Music: {music}")
            if not a["fonts_ok"]:
                st.code("python setup_assets.py", language="bash")

    # ---- validate before running ----
    url = (st.session_state.auto_url or "").strip()
    problems = []
    if not url:
        problems.append("No link or file path entered yet.")
    elif not downloader.is_youtube_url(url) and not Path(url).is_file():
        problems.append("Not a valid YouTube link, and no file exists at that path.")
    if not st.session_state.llm_api_key and st.session_state.llm_provider != "ollama":
        problems.append("No API key for the AI provider yet - see the sidebar.")

    for p in problems:
        st.error(p)

    if st.button("🚀 Run automatically", type="primary", disabled=bool(problems),
                 use_container_width=True):
        bar = st.progress(0.0)
        log = st.empty()

        def cb(msg, frac=0.0):
            bar.progress(min(max(float(frac or 0.0), 0.0), 1.0))
            log.write(f"`{frac:5.1%}` {msg}")

        try:
            with st.status("Running...", expanded=True) as status:
                results = pr.run_auto(
                    url,
                    num_clips=num_clips, min_score=min_score,
                    llm_cfg=current_llm_config(), style=style,
                    whisper_opts={
                        "model_size": st.session_state.whisper_model_size,
                        "device": st.session_state.whisper_device,
                        "language": st.session_state.whisper_language,
                    },
                    custom_prompt=custom_prompt or None,
                    pexels_api_key=st.session_state.get("pexels_api_key", ""),
                    cookiefile=st.session_state.get("cookiefile", "").strip(),
                    gemini_api_key=(st.session_state.get("llm_api_key", "")
                                    if st.session_state.get("llm_provider") == "gemini"
                                    else config.GEMINI_API_KEY),
                    out_dir=str(config.OUTPUT_DIR),
                    progress_cb=cb,
                )
                status.update(label=f"Done - {len(results)} clips", state="complete")

            # keep them so the Studio render step lists them as well
            st.session_state.render_results = {i: r for i, r in enumerate(results, 1)}
            st.balloons()
        except Exception as exc:                     # noqa: BLE001
            st.error(f"Failed: {type(exc).__name__}: {exc}")
            results = []

        gallery.render_results(results, judul="Results", key_prefix="auto")

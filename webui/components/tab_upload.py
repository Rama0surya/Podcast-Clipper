"""Studio step 1: load the podcast (local file OR YouTube link) and transcribe it."""
from pathlib import Path

import streamlit as st

import config
from src import utils, downloader
from webui import pipeline_runner as pr


def _reset_downstream_state():
    st.session_state.transcript = None
    st.session_state.highlights = []
    st.session_state.selected = {}
    st.session_state.render_results = {}


def render():
    st.subheader("📤 Podcast source")

    mode = st.radio(
        "Video source", ["Upload a file", "YouTube link"], horizontal=True,
        index=0 if st.session_state.video_source_mode == "upload" else 1,
    )
    st.session_state.video_source_mode = "upload" if mode == "Upload a file" else "youtube"

    if st.session_state.video_source_mode == "upload":
        uploaded = st.file_uploader("Choose a video file", type=["mp4", "mov", "mkv", "m4v"])
        if uploaded is not None and st.session_state.video_name != uploaded.name:
            safe_name = utils.sanitize_filename(uploaded.name)
            video_path = config.TEMP_DIR / f"upload_{safe_name}"
            video_path.write_bytes(uploaded.getvalue())
            st.session_state.video_path = str(video_path)
            st.session_state.video_name = uploaded.name
            # local file: the filename becomes the output folder name
            st.session_state.judul_sumber = Path(uploaded.name).stem
            _reset_downstream_state()
            st.toast(f"Uploaded '{uploaded.name}'.")

    else:
        st.session_state.youtube_url = st.text_input(
            "YouTube link", value=st.session_state.youtube_url,
            placeholder="https://www.youtube.com/watch?v=... or https://youtu.be/...",
        )
        if st.button("⬇️ Download from YouTube", type="primary"):
            progress_bar = st.progress(0.0)
            status = st.empty()

            def cb(msg, frac):
                progress_bar.progress(min(max(frac, 0.0), 1.0))
                status.write(msg)

            try:
                path = pr.run_download_youtube(
                    st.session_state.youtube_url, str(config.TEMP_DIR), progress_cb=cb,
                    cookiefile=st.session_state.get("cookiefile", "").strip(),
                    style=st.session_state.get("style"),
                )
                st.session_state.video_path = path
                st.session_state.video_name = Path(path).name
                # the real YouTube title names the output folder
                st.session_state.judul_sumber = (
                    downloader.JUDUL_TERAKHIR or Path(path).stem
                )
                _reset_downstream_state()
                st.success(f"Downloaded: {Path(path).name}")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Download failed: {exc}")

    if st.session_state.video_path:
        st.video(st.session_state.video_path)

        cache_path = config.TEMP_DIR / f"{Path(st.session_state.video_path).stem}_transcript.json"
        st.session_state.transcript_cache_path = str(cache_path)
        has_cache = cache_path.exists()

        if has_cache and not st.session_state.transcript:
            st.info("💾 A transcript cache from an earlier run was found - press the "
                    "button below to load it instantly instead of transcribing again.")

        label = "🔁 Transcribe again" if st.session_state.transcript else "▶️ Start transcription"
        if st.button(label, type="primary", key="btn_transcribe"):
            progress_bar = st.progress(0.0)
            status = st.empty()

            def cb(msg, frac):
                progress_bar.progress(min(max(frac, 0.0), 1.0))
                status.write(msg)

            try:
                transcript = pr.run_transcription(
                    st.session_state.video_path,
                    model_size=st.session_state.whisper_model_size,
                    device=st.session_state.whisper_device,
                    language=(st.session_state.whisper_language or None),
                    cache_json=str(cache_path),
                    progress_cb=cb,
                )
                st.session_state.transcript = transcript
                st.success(f"Transcription done - {len(transcript.words)} words detected.")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Transcription failed: {exc}")

    else:
        st.info("Upload a video or paste a YouTube link to get started.")

    if st.session_state.transcript:
        with st.expander("📝 View the transcript"):
            st.text_area(
                "Full transcript", st.session_state.transcript.full_text,
                height=220, disabled=True,
            )

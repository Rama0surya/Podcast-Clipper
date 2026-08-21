"""Result gallery - shared by the Auto tab and the Studio tab.

One place, so results always look the same and there are never two copies of the
result-card code slowly drifting apart.
"""
from pathlib import Path

import streamlit as st

from src import utils


def _thumb(video_path: str, index: int):
    """Middle frame as a thumbnail. On failure skip it quietly - one bad thumbnail
    must not take the whole gallery down."""
    try:
        from webui import pipeline_runner as pr
        import config
        out = str(Path(config.TEMP_DIR) / f"thumb_{index:02d}.jpg")
        pr._extract_middle_frame(video_path, out, 270, 480)
        return out
    except Exception:                                 # noqa: BLE001
        return None


def render_results(results, judul: str = "Results", key_prefix: str = "gal"):
    """results: list of dicts from compose.process_highlight."""
    st.markdown(f"### {judul}")

    if not results:
        st.info("Nothing rendered yet.")
        return

    for i, r in enumerate(results, 1):
        path = r.get("file")
        if not path or not Path(path).is_file():
            continue

        with st.container(border=True):
            kiri, kanan = st.columns([1, 1.35])

            with kiri:
                st.video(path)

            with kanan:
                st.markdown(f"**{i}. {r.get('title', '(untitled)')}**")
                durasi = r.get("duration", 0)
                skor = r.get("virality_score", "-")
                posisi = ""
                if r.get("start") is not None and r.get("end") is not None:
                    posisi = (f"{utils.format_mmss(r['start'])}–"
                              f"{utils.format_mmss(r['end'])} · ")
                st.markdown(
                    f'<div class="pc-card-meta">{durasi:.1f}s · {posisi}score {skor} · '
                    f'{Path(path).name}</div>',
                    unsafe_allow_html=True,
                )
                if r.get("hook_caption"):
                    st.caption(f"Hook: {r['hook_caption']}")

                st.text_area("Caption to post",
                             r.get("suggested_caption", ""),
                             key=f"{key_prefix}_cap_{i}", height=120)

                tags = r.get("suggested_hashtags") or []
                if tags:
                    st.code(" ".join(tags), language=None)

                try:
                    with open(path, "rb") as f:
                        st.download_button("⬇️ Download MP4", f,
                                           file_name=Path(path).name, mime="video/mp4",
                                           key=f"{key_prefix}_dl_{i}",
                                           use_container_width=True)
                except OSError as exc:
                    st.error(f"Cannot read the file: {exc}")

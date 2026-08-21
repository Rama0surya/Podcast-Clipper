"""Studio step 3: render the selected clips (using the Style tab) and download them."""
import json
from pathlib import Path

import streamlit as st

import config
from src import utils
from webui import pipeline_runner as pr
from webui.components.sidebar import current_llm_config


def render():
    st.subheader("🚀 Render & download")

    highlights = st.session_state.highlights
    if not highlights:
        st.warning("Find and select highlights in step 2 first.")
        return

    selected_idxs = [i for i, v in st.session_state.selected.items() if v]
    style = st.session_state.style

    st.write(
        f"**{len(selected_idxs)}** clips selected — "
        f"framing: `{style.reframe_mode}`, hook: `{style.hook_style}`, "
        f"ending card: {'on' if style.add_closing else 'off'}"
    )

    if st.button("🎬 Render all selected clips", type="primary",
                 disabled=len(selected_idxs) == 0):
        # one subfolder per source title - the same helper the CLI and Auto use
        out_dir = str(utils.folder_output_untuk(
            st.session_state.get('judul_sumber') or '', config.OUTPUT_DIR))
        overall = st.progress(0.0)

        for n, idx in enumerate(selected_idxs):
            h = highlights[idx]
            st.write(f"---\n**Clip {idx + 1}: {h.title}**")
            bar = st.progress(0.0)
            status = st.empty()

            def cb(msg, frac, bar=bar, status=status):
                bar.progress(min(max(frac, 0.0), 1.0))
                status.write(msg)

            try:
                meta = pr.render_clip(
                    st.session_state.video_path, st.session_state.transcript, h,
                    work_dir=out_dir, index=idx + 1, style=style, progress_cb=cb,
                    # passed through so b-roll can write its search terms with the
                    # LLM and use the Pexels key from Settings
                    llm_cfg=current_llm_config(),
                    pexels_api_key=st.session_state.get("pexels_api_key", ""),
                )
                st.session_state.render_results[idx] = meta
                st.success(f"Clip {idx + 1} done ✅")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Clip {idx + 1} failed: {exc}")

            overall.progress((n + 1) / len(selected_idxs))

        meta_path = Path(out_dir) / "metadata.json"
        meta_path.write_text(
            json.dumps(list(st.session_state.render_results.values()),
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        st.balloons()

    if st.session_state.render_results:
        st.write("### 📦 Results")
        for idx in sorted(st.session_state.render_results.keys()):
            meta = st.session_state.render_results[idx]
            with st.container(border=True):
                st.markdown(
                    f"**Clip {idx + 1}: {meta['title']}**  "
                    f"(score {meta['virality_score']}/10 · ⏱ {meta['duration']:.1f}s · "
                    f"{utils.format_mmss(meta['start'])}–{utils.format_mmss(meta['end'])})"
                )
                st.video(meta["file"])
                with open(meta["file"], "rb") as f:
                    st.download_button(
                        "⬇️ Download clip", f, file_name=Path(meta["file"]).name,
                        key=f"dl_{idx}", mime="video/mp4",
                    )
                st.text_area("Suggested post caption", meta["suggested_caption"],
                             height=68, key=f"rcap_{idx}")
                st.caption("Hashtags: " + " ".join(meta["suggested_hashtags"]))

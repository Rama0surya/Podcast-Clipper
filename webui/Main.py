"""
Podcast Clipper web UI.

Layout: brand header plus five dense tabs. Every pipeline call goes through
webui/pipeline_runner.py, which uses the EXACT SAME src/* functions as the CLI -
so Auto, Studio and `python main.py` can never produce different results.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from webui import state  # noqa: E402
from webui.components import (sidebar, tab_auto, tab_upload, tab_highlights,  # noqa: E402
                              tab_check, tab_style, tab_render, tab_audio,
                              tab_settings)

APP_VERSION = "v9"

st.set_page_config(page_title="Podcast Clipper", page_icon="🎬", layout="wide")

state.init_state()

# --- theme. Purely cosmetic: if the file is missing the UI still works fully. ---
_css = Path(__file__).with_name("styles.css")
if _css.is_file():
    st.markdown(f"<style>{_css.read_text(encoding='utf-8')}</style>",
                unsafe_allow_html=True)

# --- brand header ---
st.markdown(
    f"""
    <h1 class="pc-brand">
        <span class="pc-brand__name">Podcast Clipper<span class="pc-brand__dot">.</span></span>
        <span class="pc-brand__version">{APP_VERSION}</span>
    </h1>
    <p class="pc-tagline">
        Long podcast &rarr; ready-to-post 9:16 shorts. The AI finds the moments,
        you decide how they look.
    </p>
    """,
    unsafe_allow_html=True,
)

sidebar.render()

tab0, tab1, tab2, tab3, tab4 = st.tabs([
    "⚡ Auto",
    "🎞️ Studio",
    "🎨 Style",
    "🔊 Audio",
    "⚙️ Settings",
])

with tab0:
    tab_auto.render()

with tab1:
    # The old four steps are folded into numbered panels on ONE page. Each
    # render() is reused as-is - only the layout changed, never the logic.
    langkah = [
        ("1", "Source & transcript", tab_upload.render),
        ("2", "Find highlights", tab_highlights.render),
        ("3", "Look & sound check", tab_check.render),
        ("4", "Render & download", tab_render.render),
    ]
    for nomor, judul, fn in langkah:
        with st.container(border=True):
            st.markdown(
                f'<div class="pc-step-title">'
                f'<span class="pc-step">{nomor}</span>{judul}</div>',
                unsafe_allow_html=True,
            )
            fn()

with tab2:
    tab_style.render()

with tab3:
    tab_audio.render()

with tab4:
    tab_settings.render()

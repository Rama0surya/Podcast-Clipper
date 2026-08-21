"""Sidebar - a status summary, NOT a place to configure anything.

Every control lives in the ⚙️ Settings tab. The sidebar is deliberately read-only
so no two places set the same thing - that is confusing and drifts out of sync.

current_llm_config() stays here because many other components already import it
from this module.
"""
from pathlib import Path

import streamlit as st

import config
from src import llm_client


def _pill(ok: bool, teks: str) -> str:
    kelas = "pc-pill--ok" if ok else "pc-pill--warn"
    return f'<span class="pc-pill {kelas}">{"✅" if ok else "⚠️"} {teks}</span>'


def render():
    with st.sidebar:
        st.markdown("### Status")

        provider = st.session_state.get("llm_provider", "-")
        model = st.session_state.get("llm_model", "-")
        punya_key = bool(st.session_state.get("llm_api_key")) or provider == "ollama"

        st.markdown(_pill(punya_key, f"AI: {provider}"), unsafe_allow_html=True)
        st.caption(f"model: `{model}`")

        st.markdown(
            _pill(bool(st.session_state.get("pexels_api_key")), "Pexels")
            + _pill(bool(st.session_state.get("elevenlabs_api_key")), "ElevenLabs"),
            unsafe_allow_html=True,
        )

        cf = (st.session_state.get("cookiefile") or "").strip()
        st.markdown(
            _pill(bool(cf) and Path(cf).is_file(), "YouTube cookies"),
            unsafe_allow_html=True,
        )
        if not cf:
            st.caption("Without cookies, YouTube downloads are often capped at 360p.")

        st.divider()

        st.markdown("### Current source")
        nama = st.session_state.get("video_name")
        st.caption(nama if nama else "no video loaded yet")

        tr = st.session_state.get("transcript")
        if tr is not None:
            st.caption(f"transcript: {len(tr.words):,} words")

        hl = st.session_state.get("highlights") or []
        if hl:
            st.caption(f"highlights found: {len(hl)}")

        hasil = st.session_state.get("render_results") or {}
        if hasil:
            st.caption(f"clips rendered: {len(hasil)}")

        st.divider()
        st.caption(
            "All settings live in the **⚙️ Settings** tab. This web UI calls exactly "
            "the same pipeline as the CLI (`main.py`)."
        )


def current_llm_config() -> "llm_client.LLMConfig":
    return llm_client.LLMConfig(
        provider=st.session_state.llm_provider,
        api_key=st.session_state.llm_api_key,
        base_url=st.session_state.llm_base_url,
        model=st.session_state.llm_model,
    )

"""Tab ⚙️ Settings - every global configuration in one place.

All of this used to be crammed into the sidebar. Moving it to its own tab gives
it room to breathe, and gives the connection tests space to show their results.
"""
from pathlib import Path

import streamlit as st

import config
from src import llm_client, provider_store
from webui.components import health
from webui.components.sidebar import current_llm_config
from webui.state import WHISPER_SIZES


def render():
    st.subheader("⚙️ Settings")

    kiri, kanan = st.columns([1.1, 1])

    # ------------------------------------------------------------------ #
    with kiri:
        _provider_ai()
        _slot_custom()
        _layanan_lain()

    # ------------------------------------------------------------------ #
    with kanan:
        with st.container(border=True):
            health.render_connection_panel(current_llm_config())

        with st.container(border=True):
            health.render_asset_panel()

        _transkripsi_encoding()


def _provider_ai():
    with st.container(border=True):
        st.markdown("#### 🤖 AI provider")
        st.caption("Used to find highlights, write hook captions, pick b-roll search "
                   "terms, caption keywords, and music prompts.")

        semua = provider_store.semua_preset()
        labels = [p.label for p in semua]
        keys = [p.key for p in semua]
        idx = keys.index(st.session_state.llm_provider) \
            if st.session_state.llm_provider in keys else 0
        chosen = keys[labels.index(st.selectbox("Provider", labels, index=idx,
                                                key="set_provider"))]
        preset = llm_client.get_preset(chosen)
        if chosen != st.session_state.llm_provider:
            # Save the OLD provider's key before switching, then load the new
            # provider's own key. Without this the API Key field keeps showing the
            # previous provider's key - and one vendor's key can end up being sent
            # to another vendor's endpoint without anyone noticing.
            simpanan = st.session_state.setdefault("llm_api_keys", {})
            if st.session_state.llm_api_key:
                simpanan[st.session_state.llm_provider] = st.session_state.llm_api_key

            st.session_state.llm_provider = chosen
            st.session_state.llm_base_url = preset.base_url or ""
            st.session_state.llm_model = preset.default_model
            st.session_state.llm_api_key = simpanan.get(chosen, "")

        if preset.note:
            st.caption(f"ℹ️ {preset.note}")

        st.session_state.llm_api_key = st.text_input(
            "API key", value=st.session_state.llm_api_key, type="password",
            placeholder=preset.api_key_placeholder, key=f"set_llm_key_{chosen}",
            help="Stored separately per provider, so switching providers never "
                 "carries the wrong key over.",
        )
        # write it back so it is still there when you return to this provider
        st.session_state.setdefault("llm_api_keys", {})[chosen] = \
            st.session_state.llm_api_key

        # IMPORTANT: the `key` deliberately contains the provider name.
        #
        # Streamlit pins a widget's value to its `key`: once a key exists in
        # session_state, the `value=` argument is IGNORED on later runs. With a
        # static key, switching provider would never refresh the Base URL or model
        # shown - the user would see the old provider's URL and wonder why the
        # connection fails.
        #
        # Putting `chosen` in the key makes Streamlit treat it as a NEW widget
        # whenever the provider changes, so the preset default lands immediately.
        # Anything you edited by hand survives as long as you stay on that provider.
        if preset.backend == "openai_compatible":
            st.session_state.llm_base_url = st.text_input(
                "Base URL",
                value=st.session_state.llm_base_url or (preset.base_url or ""),
                key=f"set_base_url_{chosen}",
                help="Filled in automatically per provider. Editable by hand "
                     "(for a proxy, OneAPI, or LiteLLM).",
            )
        else:
            st.caption("This provider uses its own official SDK - no Base URL needed.")

        st.session_state.llm_model = st.text_input(
            "Model name",
            value=st.session_state.llm_model or preset.default_model,
            key=f"set_model_{chosen}",
            help=f"Default for this provider: `{preset.default_model}`",
        )


def _slot_custom():
    with st.container(border=True):
        st.markdown("#### 🔧 Custom provider slots")
        st.caption("Save your own endpoints (gateway, router, internal endpoint). "
                   "Each slot shows up in the Provider dropdown above.")

        slots = provider_store.muat_slot()
        if slots:
            for i, sl in enumerate(slots):
                c1, c2 = st.columns([5, 1])
                with c1:
                    st.markdown(
                        f"**{sl['nama']}** - `{sl['base_url']}`"
                        f" | model `{sl['model'] or '(empty)'}`"
                        f" | key `{provider_store.samarkan(sl['api_key'])}`"
                    )
                with c2:
                    if st.button("Delete", key=f"del_slot_{i}",
                                 use_container_width=True):
                        sisa = [x for x in slots if x["nama"] != sl["nama"]]
                        provider_store.simpan_slot(sisa)
                        st.rerun()
        else:
            st.caption("(no slots yet)")

        with st.expander("Add / update a slot"):
            nama = st.text_input("Slot name", key="slot_nama",
                                 placeholder="e.g. Office Router")
            base = st.text_input("API endpoint (base URL)", key="slot_url",
                                 placeholder="https://api.example.com/v1")
            model_slot = st.text_input("Default model name", key="slot_model",
                                       placeholder="gpt-4o-mini")
            key_slot = st.text_input("Slot API key", key="slot_key", type="password",
                                     help="Leave empty when updating if the key "
                                          "has not changed.")
            if st.button("Save slot", key="run_simpan_slot", type="primary"):
                if not nama.strip() or not base.strip():
                    st.error("Name and base URL are both required.")
                else:
                    lama = {x["nama"]: x for x in slots}
                    sebelumnya = lama.get(nama.strip(), {})
                    lama[nama.strip()] = {
                        "nama": nama.strip(), "base_url": base.strip(),
                        "model": model_slot.strip(),
                        # empty key = keep the existing one (do not wipe a key just
                        # because the field was deliberately left blank)
                        "api_key": key_slot.strip() or sebelumnya.get("api_key", ""),
                    }
                    provider_store.simpan_slot(list(lama.values()))
                    st.success(f"Slot '{nama.strip()}' saved.")
                    st.rerun()

        st.caption("⚠️ Stored in `custom_providers.json` as plain text, just like "
                   "`.env`. That file is already in `.gitignore`.")


def _layanan_lain():
    with st.container(border=True):
        st.markdown("#### 🔑 Other services")
        st.session_state.pexels_api_key = st.text_input(
            "Pexels API key", value=st.session_state.get("pexels_api_key", ""),
            type="password", key="set_pexels",
            help="For royalty-free stock b-roll.",
        )
        st.session_state.elevenlabs_api_key = st.text_input(
            "ElevenLabs API key", value=st.session_state.get("elevenlabs_api_key", ""),
            type="password", key="set_el",
            help="For generating sound effects and music. A real key starts with "
                 "'sk_' - the key ID will not work.",
        )

        with st.expander("🍪 YouTube cookies (for full quality)"):
            st.caption(
                "YouTube often refuses anonymous downloads with HTTP 403. The program "
                "falls back to a backup client automatically, but that client **only "
                "offers 360p** - rendered to 1080x1920 it looks blurry."
            )
            st.session_state.cookiefile = st.text_input(
                "Path to cookies.txt", value=st.session_state.get("cookiefile", ""),
                key="set_cookie",
            )
            cf = (st.session_state.get("cookiefile") or "").strip()
            if cf:
                if Path(cf).is_file():
                    st.success("File found - full resolution available.")
                else:
                    st.error("No file at that path.")
            st.markdown(
                "Export it with the *Get cookies.txt LOCALLY* extension while logged "
                "into YouTube. ⚠️ The file contains your login session - treat it like "
                "a password."
            )

            style = st.session_state.style
            style.abort_on_low_res = st.checkbox(
                "Stop the run if the source is too low-res",
                value=style.abort_on_low_res,
                help="Off by default it only warns, and the warning is easy to miss - "
                     "you end up with a blurry file you already treated as finished.",
            )
            if style.abort_on_low_res:
                style.min_source_height = st.slider(
                    "Minimum source height (px)", 360, 1080,
                    int(style.min_source_height), step=60)


def _transkripsi_encoding():
    with st.container(border=True):
        st.markdown("#### 🎙️ Transcription & encoding")
        st.session_state.whisper_model_size = st.selectbox(
            "Whisper model", WHISPER_SIZES,
            index=WHISPER_SIZES.index(st.session_state.whisper_model_size),
            key="set_whisper_size",
            help="large-v3 is the most accurate for Indonesian, and the slowest.",
        )
        st.session_state.whisper_device = st.radio(
            "Device", ["cpu", "cuda"], horizontal=True,
            index=["cpu", "cuda"].index(st.session_state.whisper_device),
            key="set_whisper_dev",
        )
        st.session_state.whisper_language = st.text_input(
            "Language code", value=st.session_state.whisper_language,
            key="set_whisper_lang",
            help="'id' for Indonesian, empty = auto-detect.",
        )

        style = st.session_state.style
        enc = ["auto", "h264_nvenc", "libx264"]
        style.video_encoder = st.radio(
            "Video encoder", enc, horizontal=True,
            index=enc.index(style.video_encoder) if style.video_encoder in enc else 0,
            key="set_encoder",
            help="auto = use NVENC when an NVIDIA GPU is available.",
        )
        if style.video_encoder in ("auto", "h264_nvenc"):
            c1, c2 = st.columns(2)
            with c1:
                style.nvenc_cq = st.slider(
                    "NVENC quality (cq)", 15, 28, int(style.nvenc_cq),
                    help="Lower = better and larger. TikTok/IG re-encode whatever you "
                         "upload, so artefacts from this pass get carried through and "
                         "made worse - spending a little extra bitrate here pays off.")
            with c2:
                presets_nvenc = ["p4", "p5", "p6", "p7"]
                style.nvenc_preset = st.selectbox(
                    "NVENC preset", presets_nvenc,
                    index=presets_nvenc.index(style.nvenc_preset)
                    if style.nvenc_preset in presets_nvenc else 2,
                    help="Slower preset = better quality at the same size. A modern "
                         "GPU is far faster than this pipeline needs, so p6 is "
                         "effectively free. Drop to p4 on an older card.")

"""Provider connection tests + local asset status.

Why this exists: during development the same class of problem kept costing the
most time - wrong key, model withdrawn by the vendor, quota exhausted, plan not
allowed. Every one of them only surfaced halfway through a render. This panel
moves all those failures to the FRONT, before credit and time are spent.

Every test function returns {ok, pesan, detail} and NEVER raises.
"""
import streamlit as st

import config
from src import elevenlabs_client as el
from webui import pipeline_runner as pr


def test_llm(cfg) -> dict:
    """One very short chat call. Cheap, but it proves both the key and the model."""
    if not cfg or (not cfg.api_key and cfg.provider != "ollama"):
        return {"ok": False, "pesan": "no API key yet"}
    try:
        from src import llm_client
        out = llm_client.chat("Reply with a single word.", "Name any color.",
                              cfg, max_tokens=2000)
        teks = " ".join((out or "").split())[:40]
        if not teks:
            return {"ok": False,
                    "pesan": "connected but the reply was empty",
                    "detail": "Newer models spend thinking tokens - raise max_tokens "
                              "or pick another model."}
        return {"ok": True, "pesan": f"{cfg.model} replied: {teks!r}"}
    except Exception as exc:                          # noqa: BLE001
        return {"ok": False, "pesan": f"{type(exc).__name__}", "detail": str(exc)[:300]}


def test_elevenlabs(api_key: str = "") -> dict:
    """Check the key and the remaining credit. Spends nothing."""
    r = el.test_connection(api_key)
    out = {"ok": bool(r.get("ok")), "pesan": r.get("pesan", "")}
    if r.get("ok"):
        out["detail"] = ("Music needs a paid plan; sound effects work on every plan."
                         if str(r.get("tier", "")).lower() == "free" else "")
    return out


def test_pexels(api_key: str = "") -> dict:
    key = (api_key or config.PEXELS_API_KEY or "").strip()
    if not key:
        return {"ok": False, "pesan": "no API key yet"}
    try:
        from src import broll
        got = broll.search_pexels("city", api_key=key, limit=1)
        return {"ok": True, "pesan": f"OK - {len(got)} results for the test query"}
    except Exception as exc:                          # noqa: BLE001
        return {"ok": False, "pesan": f"{type(exc).__name__}", "detail": str(exc)[:300]}


def _baris(nama: str, hasil: dict):
    ikon = "✅" if hasil.get("ok") else "❌"
    st.markdown(f"{ikon} **{nama}** — {hasil.get('pesan', '')}")
    if hasil.get("detail"):
        st.caption(hasil["detail"])


def render_connection_panel(llm_cfg=None):
    """Connection-test buttons. Each provider is tested separately so one failure
    never hides the others."""
    st.markdown("#### 🔌 Connection tests")
    st.caption("Check everything here first - far cheaper than finding out halfway "
               "through a render.")

    c1, c2, c3 = st.columns(3)
    with c1:
        uji_llm = st.button("Test AI provider", use_container_width=True, key="btn_test_llm")
    with c2:
        uji_el = st.button("Test ElevenLabs", use_container_width=True, key="btn_test_el")
    with c3:
        uji_px = st.button("Test Pexels", use_container_width=True, key="btn_test_px")

    if uji_llm:
        with st.spinner("contacting the AI provider..."):
            _baris("AI provider", test_llm(llm_cfg))
    if uji_el:
        with st.spinner("contacting ElevenLabs..."):
            _baris("ElevenLabs", test_elevenlabs(st.session_state.get("elevenlabs_api_key", "")))
    if uji_px:
        with st.spinner("contacting Pexels..."):
            _baris("Pexels", test_pexels(st.session_state.get("pexels_api_key", "")))


def render_asset_panel():
    """Summary of local assets: fonts, SFX, music, face-detection model."""
    st.markdown("#### 📦 Asset health")
    a = pr.check_assets()
    if a.get("error"):
        st.error(a["error"])
        return

    moods = a.get("music_moods", []) or []
    baris = [
        ("Fonts", a.get("fonts_ok"), len(a.get("fonts", [])),
         "falling back to a system font"),
        # Tanpa font emoji BERWARNA, overlay emoji dilewati diam-diam. Ditampilkan
        # di sini supaya penyebabnya kelihatan, bukan ditebak dari hasil render.
        ("Colour emoji font", a.get("emoji_font_ok"), 1,
         "emoji overlay off - install a colour emoji font"),
        ("Sound effects", a.get("sfx_ok"), len(a.get("sfx", [])), "sound effects off"),
        ("Music", a.get("music_ok"), len(a.get("music", [])), "background music off"),
        ("Face detection model", a.get("models_ok"), len(a.get("models", [])),
         "crop framing falls back to a static centre"),
    ]
    pills = []
    for nama, ok, jumlah, kalau_kosong in baris:
        kelas = "pc-pill--ok" if ok else "pc-pill--warn"
        teks = f"{nama}: {jumlah}" if ok else f"{nama}: {kalau_kosong}"
        pills.append(f'<span class="pc-pill {kelas}">{"✅" if ok else "⚠️"} {teks}</span>')
    st.markdown("".join(pills), unsafe_allow_html=True)

    # Pustaka musik yang datar berarti SETIAP klip memakai track yang sama.
    # Ini yang paling sering bikin hasil terdengar berulang, dan perbaikannya
    # cuma memindahkan file ke subfolder - jadi layak disebut eksplisit.
    if a.get("music_ok"):
        if moods:
            st.caption(f"Music sorted by mood: {', '.join(moods)} — clips in one "
                       f"batch will get different tracks.")
        else:
            st.caption("⚠️ All music sits directly in `assets/music/`, so **every clip "
                       "gets the same track**. Sort files into `assets/music/<mood>/` "
                       "(tenang, hangat, tegang, gelap, netral) to vary them.")

    if not all(r[1] for r in baris):
        st.caption("Fill in the missing pieces with:")
        st.code("python setup_assets.py", language="bash")

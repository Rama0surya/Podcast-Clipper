"""Tab 🎨 Style - visual look of the clip, with instant live preview.

Layout rule kept here on purpose: only the five controls that change how a clip
LOOKS at a glance stay on the surface (Framing, Color, Captions, Camera motion,
B-roll). Everything a user touches once a month lives inside "Advanced" - a wall
of 20 sliders teaches nobody which knob matters.

Audio lives in the 🔊 Audio tab, not here. One subject, one home.
"""
import streamlit as st

from src import presets as presets_mod, color as color_mod, broll as broll_mod
from webui import pipeline_runner as pr
from webui import state as state_mod


def render():
    st.subheader("🎨 Style")
    st.caption("Change anything on the left - the preview on the right updates instantly.")
    style = st.session_state.style

    preset_labels = ["(no preset)"] + [p.label for p in presets_mod.STYLE_PRESETS]
    preset_keys = [None] + [p.key for p in presets_mod.STYLE_PRESETS]
    chosen = st.selectbox("✨ Quick style preset (optional)", preset_labels, index=0)
    chosen_key = preset_keys[preset_labels.index(chosen)]
    if chosen_key and st.button("Apply preset"):
        presets_mod.apply_preset(style, chosen_key)
        st.session_state.style_preset = chosen_key
        st.toast(f"Preset '{chosen}' applied - you can still tweak everything below.")

    col_left, col_right = st.columns([1, 1])

    with col_left:
        _framing(style)
        _color(style)
        _captions(style)
        _camera_motion(style)
        _broll(style)
        _advanced(style)

    with col_right:
        st.markdown("#### 🔍 Live preview")
        _render_preview(style)

    st.session_state.style = style


# --------------------------------------------------------------------------- #
# panel di permukaan
# --------------------------------------------------------------------------- #
def _framing(style):
    st.markdown("#### 🖼️ Framing")
    modes = ["fit", "crop", "split"]
    labels = {
        "fit": "Fit + blurred background",
        "crop": "Crop to speaker",
        "split": "Split screen (2 speakers)",
    }
    style.reframe_mode = modes[
        [labels[m] for m in modes].index(
            st.radio("Framing", [labels[m] for m in modes], horizontal=True,
                     index=modes.index(style.reframe_mode),
                     key="reframe_mode_pick",
                     help="Fit keeps the whole 16:9 frame and fills the rest with a "
                          "blurred copy. Crop zooms in and follows the face. Split "
                          "stacks a left/right two-shot into two panels.")
        )
    ]

    if style.reframe_mode == "fit":
        # bind/commit: field ini juga punya pintasan di Studio. Tanpa ini, widget
        # yang dirender BELAKANGAN dalam satu run akan menimpa ubahan dari yang
        # lain. Lihat penjelasan lengkap di webui/state.py.
        state_mod.bind("fit_zoom", float(style.fit_zoom))
        style.fit_zoom = state_mod.commit("fit_zoom", st.slider(
            "Video size", 1.0, 2.2, key="fit_zoom", step=0.05,
            help="At 1.0 the video band fills only ~32% of a 9:16 screen and the "
                 "speaker looks tiny on a phone. 1.7 brings it to ~54%, at the "
                 "cost of cropping 41% of the width.",
        ))
        if style.fit_zoom > 1.05:
            style.fit_follow_face = st.toggle(
                "Keep the speaker centred while zoomed",
                value=style.fit_follow_face, key="fit_follow",
                help="Zooming crops the sides, so the horizontal offset tracks the "
                     "detected face. Turn off for a fixed centre crop.",
            )
            st.caption("⚠️ On a wide two-shot a high zoom can cut one person out of "
                       "frame. Lower it if that happens.")
    elif style.reframe_mode == "split":
        st.caption("ℹ️ Split assumes each speaker stays on their own side for the whole "
                   "clip - it is not dynamic active-speaker detection.")


def _color(style):
    st.markdown("#### 🌈 Color")
    grade_pairs = color_mod.grade_labels()
    gkeys = [k for k, _ in grade_pairs]
    glabels = [lbl for _, lbl in grade_pairs]
    state_mod.bind("grade", style.color_grade if style.color_grade in gkeys else gkeys[0])
    style.color_grade = state_mod.commit("grade", st.selectbox(
        "Color grade", gkeys, key="grade",
        format_func=lambda x: glabels[gkeys.index(x)],
    ))
    if style.color_grade != "none":
        style.color_grade_intensity = st.slider(
            "Strength", 0.0, 1.0, float(style.color_grade_intensity), 0.05,
            help="0 = neutral, 1 = full. Values in between interpolate every parameter.",
        )
    st.caption("Free: grading is folded into the reframe filter chain, so it costs "
               "no extra render time.")


def _captions(style):
    st.markdown("#### 🔤 Captions")
    c1, c2 = st.columns(2)
    with c1:
        style.caption_words_per_group = st.slider(
            "Words per line", 1, 4, style.caption_words_per_group,
            help="3 gives phrases long enough to hold a highlighted keyword.",
        )
    with c2:
        style.caption_font_size = st.slider("Font size", 40, 140, style.caption_font_size)

    c1, c2 = st.columns(2)
    with c1:
        style.caption_color_primary_hex = st.color_picker(
            "Text color", value=style.caption_color_primary_hex)
    with c2:
        style.caption_color_emphasis_hex = st.color_picker(
            "Emphasis color", value=style.caption_color_emphasis_hex,
            help="Used for numbers and high-intensity words detected by rule.")

    style.caption_keyword_color = st.toggle(
        "Highlight the key word of each clip", value=style.caption_keyword_color,
        key="cap_kw_on",
        help="The AI picks up to 3 words per clip and they are recolored mid-sentence, "
             "the way most viral clips do it. Falls back to the rule-based emphasis "
             "if the AI call fails.",
    )
    if style.caption_keyword_color:
        style.caption_keyword_hex = st.color_picker(
            "Keyword color", value=style.caption_keyword_hex, key="cap_kw_color")

    style.caption_margin_v = st.slider(
        "Caption position", 200, 1400, style.caption_margin_v,
        help="Distance from the bottom edge in px at 1080x1920. It is nudged "
             "automatically at render time so captions never cover the chin.",
    )
    style.caption_auto_emoji = st.toggle(
        "😀 Colour emoji overlay", value=style.caption_auto_emoji,
        help="Rendered as a large colour PNG over the video, not as subtitle text - "
             "libass draws emoji in monochrome at letter size, which is why they used "
             "to be barely noticeable. Needs a colour emoji font (Noto Color Emoji, or "
             "Segoe UI Emoji on Windows); see Asset health in Settings.",
    )
    if style.caption_auto_emoji:
        c1, c2 = st.columns(2)
        with c1:
            style.caption_emoji_max = st.number_input(
                "Max emoji per clip", 0, 8, int(style.caption_emoji_max))
        with c2:
            style.caption_emoji_size_ratio = st.slider(
                "Emoji size", 0.06, 0.30, float(style.caption_emoji_size_ratio),
                step=0.01, help="Fraction of the frame width.")


def _camera_motion(style):
    st.markdown("#### 🎬 Camera motion")
    st.caption("A frame that never moves is the clearest sign a clip was cut by a "
               "machine. Both effects below are folded into one zoom pass.")

    style.punch_enabled = st.toggle(
        "Punch-in on emphasised words", value=style.punch_enabled, key="punch_on",
        help="A short zoom accent on numbers and high-intensity words.",
    )
    style.shot_variation = st.toggle(
        "Vary shot size between wide and tight", value=style.shot_variation,
        key="shot_on",
        help="Switches framing at sentence boundaries, never mid-sentence, and holds "
             "each size for at least 8 seconds.",
    )


def _broll(style):
    st.markdown("#### 🎬 Opening b-roll")
    bkeys = ["off", "pexels", "youtube", "local"]
    blabels = ["None", "Pexels (commercially safe)",
               "YouTube (relevant, third-party copyright)", "Local folder"]
    style.broll_provider = bkeys[blabels.index(st.selectbox(
        "Footage source", blabels,
        index=bkeys.index(style.broll_provider) if style.broll_provider in bkeys else 0,
    ))]
    if style.broll_provider == "youtube":
        st.warning(broll_mod.LICENSE_NOTES["youtube"], icon="⚠️")
    elif style.broll_provider == "pexels":
        st.caption("✅ " + broll_mod.LICENSE_NOTES["pexels"])
    elif style.broll_provider == "local":
        style.broll_local_folder = st.text_input("B-roll folder",
                                                 value=style.broll_local_folder)
    if style.broll_provider != "off":
        style.broll_queries = st.text_input(
            "Manual search terms (comma separated, empty = written by the AI)",
            value=style.broll_queries,
        )
        style.broll_zoom = st.slider("B-roll zoom", 1.0, 1.4,
                                     float(style.broll_zoom), 0.02)


# --------------------------------------------------------------------------- #
# Advanced - jarang disentuh, sengaja dilipat
# --------------------------------------------------------------------------- #
def _advanced(style):
    with st.expander("⚙️ Advanced", expanded=False, key="adv_style"):
        st.markdown("##### Moment and hook refinement")
        st.caption("Punctuation rules alone stop at the FIRST full stop after the "
                   "cut, but one idea often runs two or three sentences - that is "
                   "why clips stopped just before the punchline. These two passes "
                   "cost one cheap AI call per clip each.")
        style.refine_boundaries = st.checkbox(
            "Let the AI fix each clip's in/out points", value=style.refine_boundaries,
            help="Shows the model ~25s either side of the cut and asks where the "
                 "moment really starts and ends.")
        style.rewrite_hook = st.checkbox(
            "Rewrite the hook after the cut is final", value=style.rewrite_hook,
            help="The original hook is written while scanning an 8-minute window, "
                 "before the clip boundaries exist. This rewrites it against the "
                 "actual clip text and picks the strongest of three variants.")

        st.markdown("##### Opening hook card")
        style.hook_style = st.radio(
            "Card style", ["quote", "label"], horizontal=True,
            index=["quote", "label"].index(style.hook_style),
            help="Quote shows the hook sentence. Label shows a short badge instead.",
        )
        if style.hook_style == "label":
            style.hook_label_text = st.text_input("Badge text", value=style.hook_label_text)
        style.hook_accent_hex = st.color_picker("Accent color", value=style.hook_accent_hex)
        style.hook_duration_sec = st.slider(
            "Opening length (seconds)", 2.0, 8.0, float(style.hook_duration_sec), step=0.5,
        )

        st.markdown("##### Camera motion detail")
        if style.punch_enabled:
            c1, c2 = st.columns(2)
            with c1:
                style.punch_amount = st.slider("Punch strength", 0.02, 0.10,
                                               float(style.punch_amount), 0.01,
                                               key="punch_amt",
                                               help="Above 0.08 it starts to look cheap.")
            with c2:
                style.punch_max = st.number_input("Max punches per clip", 1, 8,
                                                  int(style.punch_max), key="punch_max")
        if style.shot_variation:
            c1, c2 = st.columns(2)
            with c1:
                style.shot_tight_zoom = st.slider("Tight framing zoom", 1.05, 1.30,
                                                  float(style.shot_tight_zoom), 0.01,
                                                  key="shot_zoom",
                                                  help="Above 1.25 it reads as a forced crop.")
            with c2:
                style.shot_min_gap_sec = st.slider("Min. seconds per shot size", 5.0, 20.0,
                                                   float(style.shot_min_gap_sec), 1.0,
                                                   key="shot_gap",
                                                   help="Lower values feel restless.")

        st.markdown("##### Filler words & silence")
        style.remove_filler_words = st.toggle(
            "Remove filler words (um, eh, anu, ...)", value=style.remove_filler_words)
        if style.remove_filler_words:
            style.filler_words = st.text_input(
                "Filler word list (comma separated)", value=style.filler_words)
        style.trim_silence = st.toggle("Trim overlong pauses", value=style.trim_silence)
        if style.trim_silence:
            style.silence_threshold_sec = st.slider(
                "A pause counts as overlong after (seconds)",
                0.2, 3.0, float(style.silence_threshold_sec), step=0.1,
            )

        st.markdown("##### Ending")
        gaya = ["loopback", "freeze"]
        label = {"loopback": "Loop back to the opening visual (raises rewatches)",
                 "freeze": "Freeze the last frame"}
        style.closing_style = gaya[
            [label[g] for g in gaya].index(
                st.radio("Ending style", [label[g] for g in gaya],
                         index=gaya.index(style.closing_style)
                         if style.closing_style in gaya else 0,
                         key="closing_style_pick")
            )
        ]
        style.add_closing = st.toggle("Show a closing / CTA card", value=style.add_closing)
        if style.add_closing:
            style.closing_cta_text = st.text_input("CTA text", value=style.closing_cta_text)
            style.closing_accent_hex = st.color_picker("CTA color",
                                                       value=style.closing_accent_hex)
            style.closing_duration_sec = st.slider(
                "Closing length (seconds)", 1.0, 5.0,
                float(style.closing_duration_sec), step=0.5,
            )


def _render_preview(style):
    try:
        hook_png = pr.preview_hook_card(style)
        st.image(hook_png, caption="Opening hook card", width='stretch')
    except Exception as exc:  # noqa: BLE001
        st.error(f"Hook preview failed: {exc}")

    if style.add_closing:
        try:
            cta_png = pr.preview_cta_card(style)
            st.image(cta_png, caption="Closing CTA card", width='stretch')
        except Exception as exc:  # noqa: BLE001
            st.error(f"CTA preview failed: {exc}")

    if style.remove_filler_words or style.trim_silence:
        if st.session_state.highlights:
            h0 = st.session_state.highlights[0]
            try:
                est = pr.estimate_trim(st.session_state.transcript, h0, style)
                st.info(
                    f"✂️ First clip estimate: **{est['removed_sec']:.1f} seconds** will be "
                    f"cut from {est['original_sec']:.0f}s ({est['num_cuts']} cut points) "
                    f"-> final length about {est['final_sec']:.1f}s"
                )
            except Exception as exc:  # noqa: BLE001
                st.caption(f"(could not estimate: {exc})")
        else:
            st.caption("ℹ️ Find highlights in the Studio tab first to see the trim estimate.")

    if st.session_state.video_path:
        c1, c2 = st.columns(2)
        try:
            reframe_png = pr.preview_reframe(st.session_state.video_path, style.reframe_mode)
            with c1:
                st.image(reframe_png, caption=f"Framing ({style.reframe_mode})",
                         width='stretch')
        except Exception as exc:  # noqa: BLE001
            st.error(f"Framing preview failed: {exc}")

        try:
            caption_png = pr.preview_caption(st.session_state.video_path, style)
            with c2:
                st.image(caption_png, caption="Caption sample", width='stretch')
        except Exception as exc:  # noqa: BLE001
            st.error(f"Caption preview failed: {exc}")

        if style.reframe_mode == "crop":
            st.caption(
                "ℹ️ This crop preview uses a simple centre crop so it stays instant. "
                "The real render follows the face (see src/reframe.py)."
            )
        elif style.reframe_mode == "split":
            st.caption("ℹ️ The split preview uses the same frame layout as the real render.")
        elif style.reframe_mode == "fit" and style.fit_zoom > 1.05:
            st.caption(
                f"ℹ️ This preview shows the un-zoomed fit. The real render applies "
                f"{style.fit_zoom:.2f}x, so the video band fills a much larger share "
                f"of the screen."
            )
    else:
        st.info("Load a video in the Studio tab to preview framing and captions on your "
                "own footage.")

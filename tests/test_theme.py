"""Theme token and wiring locks (Phase 5 styling batch).

The palette is brand-derived (logo masters in assets/brand/) but it must never trade
readability for looks: WCAG AA contrast locks below fail loudly if a future token edit
drops text, links, or button ink below 4.5:1 on its background. AppTest locks prove the
toggle renders and the dark stylesheet actually injects.
"""

import pytest

pytest.importorskip("streamlit")

from closer2home import motif as theme_motif
from closer2home import theme


# ---------- WCAG relative luminance / contrast (independent reimplementation) ----------

def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# ---------- token integrity ----------

def test_mode_token_maps_share_one_key_set():
    assert set(theme.LIGHT) == set(theme.DARK)
    assert set(theme.MODES) == {"Light", "Dark"}


def test_all_tokens_are_valid_hex():
    for mode, tokens in theme.MODES.items():
        for key, value in tokens.items():
            assert theme._HEX_RE.match(value), f"{mode}.{key} = {value!r}"


def test_logo_colorways_exist_for_both_modes():
    for mode in ("Light", "Dark"):
        path = theme.logo_path(mode)
        assert path.exists(), f"missing brand asset for {mode}: {path}"
        assert "light" in path.name if mode == "Light" else "dark" in path.name


# ---------- readability locks (WCAG AA, 4.5:1 normal text) ----------

@pytest.mark.parametrize("mode", ["Light", "Dark"])
def test_body_text_contrast(mode):
    t = theme.MODES[mode]
    assert _contrast(t["text"], t["background"]) >= 4.5


@pytest.mark.parametrize("mode", ["Light", "Dark"])
def test_link_contrast(mode):
    t = theme.MODES[mode]
    assert _contrast(t["link"], t["background"]) >= 4.5


@pytest.mark.parametrize("mode", ["Light", "Dark"])
def test_primary_button_ink_contrast(mode):
    t = theme.MODES[mode]
    assert _contrast(t["button_ink"], t["primary"]) >= 4.5


# ---------- app wiring (AppTest) ----------

APP = str(theme.REPO / "scripts" / "clinician_app.py")


def _logged_in():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["auth"] = {"role": "provider", "username": "TESTPROVIDER"}
    return at


def test_light_mode_injects_token_stylesheet():
    at = _logged_in()          # default session has no theme_mode -> Light
    at.run()
    assert not at.exception
    styles = " ".join(str(m.value) for m in at.markdown)
    assert f"--background-color: {theme.LIGHT['background']}" in styles


def test_dark_mode_injects_readable_overrides():
    # the branded header component owns the toggle; headless tests set the session key
    # directly (documented degradation: no JS -> no toggle, stored mode persists)
    at = _logged_in()
    at.session_state["theme_mode"] = "Dark"
    at.run()
    assert not at.exception
    styles = " ".join(str(m.value) for m in at.markdown)
    # dark paper actually injected - asserted against the token map, not a hardcoded hex
    assert f"--background-color: {theme.DARK['background']}" in styles
    # readability sweep: form controls get panel background + mode text (the bug class
    # where a global --text-color swap left cream text on hardcoded light backgrounds)
    assert '[data-testid="stTextInput"] input' in styles
    assert f"color: {theme.DARK['text']}" in styles


def test_display_table_escapes_cell_values():
    # table content includes model extractions and trial text - never trusted markup
    import html as _html

    from closer2home import theme as th

    rows = [{"field": "<script>alert(1)</script>", "value": 'a & b'}]
    captured = {}

    class _FakeSt:
        def markdown(self, body, unsafe_allow_html=False):
            captured["body"] = body

    import sys
    import types

    fake = types.ModuleType("streamlit")
    fake.markdown = _FakeSt().markdown
    real_st = sys.modules.get("streamlit")
    # render_display_table imports streamlit lazily inside the function; patch via module attr
    th_current = th.current_mode
    th.current_mode = lambda: "Light"
    try:
        import streamlit as _st  # noqa: F401
        _orig_markdown = _st.markdown
        _st.markdown = captured.setdefault("set", None) or (lambda *a, **k: None)

        def capture(body, unsafe_allow_html=False):
            captured["body"] = body

        _st.markdown = capture
        th.render_display_table(rows)
    finally:
        th.current_mode = th_current
        if real_st is not None:
            _st.markdown = _orig_markdown
    body = captured.get("body", "")
    assert "<script>" not in body and "&lt;script&gt;" in body


def test_brand_header_component_artifacts_exist():
    # the React bar is a local custom component: committed build output must be present
    build = theme.REPO / "components" / "c2h_brand_header" / "frontend" / "build"
    assert (build / "index.html").exists()
    assert (build / "main.js").stat().st_size > 10_000


def test_app_renders_with_header_component_and_login_motif():
    # logged-OUT run: header component + molecular motif hero must not raise
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception




def test_distance_map_html_is_self_contained_and_attributed():
    from closer2home import maps

    html = maps.distance_map_html(
        40.8884, -121.6728, 500,
        [{"name": "NCT1", "lat": 41.0, "lon": -121.5, "miles": 12, "within": True},
         {"name": "NCT2", "lat": 36.0, "lon": -90.0, "miles": 900, "within": False}],
        "Burney, CA",
    )
    assert "leaflet" in html.lower()                      # zoomable/pannable Leaflet map
    assert "tile.openstreetmap.org" in html               # OSM raster tiles, no API key
    assert str(int(500 * maps.MILES_TO_METERS)) in html   # true geodesic radius ring
    assert maps.WITHIN_COLOR in html and maps.BEYOND_COLOR in html  # semantic site colors
    assert "OpenStreetMap" in html                        # attribution carried by folium


def test_dark_mode_pins_concrete_background_selectors():
    # deployed Streamlit builds can ignore the bare :root variable for the app shell;
    # concrete selectors with !important guarantee the mode paints (owner Dec 16)
    for mode in ("Light", "Dark"):
        css = theme.theme_css(mode)
        assert '[data-testid="stApp"]' in css and "!important" in css
        assert f"background-color: {theme.MODES[mode]['background']} !important" in css
        # html/body pinned too: the white paint can sit on them directly (inline or
        # variable-driven), outranking a bare :root override - owner-reported twice Dec 16
        assert "html, body {{ background-color".replace("{{", "{") in css.replace("}}", "}") or \
            f"html, body {{ background-color: {theme.MODES[mode]['background']} !important; }}" in css


def test_brand_font_rule_cannot_touch_icon_glyphs():
    # owner-reported Dec 16: the broad [class*="st-"] selector replaced Material Symbols
    # with ligature text; the guard must pin icon spans and the old selector stay gone.
    css = theme.theme_css("Light")
    assert '[class*="st-"]' not in css
    assert "Material Symbols Rounded" in css and "!important" in css

def test_verdict_boxes_match_owner_spec():
    # owner spec (Dec 16): met green checkbox / uncertain yellow question mark / not_met red mark
    assert theme.VERDICT_BOXES["met"][0] == "✓" and "#2E7D32" in theme.verdict_box_html("met")
    assert theme.VERDICT_BOXES["uncertain"][0] == "?" and "#F2BF1F" in theme.verdict_box_html("uncertain")
    assert theme.VERDICT_BOXES["not_met"][0] == "✕" and "#C62828" in theme.verdict_box_html("not_met")
    # an unknown status surfaces visibly instead of masquerading as a real verdict
    assert "!" in theme.verdict_box_html("meh")


def test_verdict_findings_escape_model_text():
    import streamlit as _st

    captured = {}

    def capture(body, unsafe_allow_html=False):
        captured["body"] = body

    orig = _st.markdown
    _st.markdown = capture
    try:
        theme.render_verdict_findings([("met", "<b>criterion</b>", "reason & <i>text</i>")])
    finally:
        _st.markdown = orig
    body = captured.get("body", "")
    assert "<b>" not in body and "&lt;b&gt;" in body     # model text never trusted markup
    assert "✓" in body
def test_motif_hero_is_theme_aware_and_motion_safe():
    html_light = theme_motif.login_hero_html("Light")
    html_dark = theme_motif.login_hero_html("Dark")
    for h in (html_light, html_dark):
        assert "prefers-reduced-motion" in h      # static frame when reduced motion set
        assert "<canvas" in h and "requestAnimationFrame" in h
        # the approved transparent lockup is the centerpiece (data URI, self-contained)
        assert "<img src=\"data:image/png;base64," in h
    assert theme.LIGHT["background"] in html_light
    assert theme.DARK["background"] in html_dark  # palette injected per mode

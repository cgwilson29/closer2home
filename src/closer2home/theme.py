"""closer2home brand theme - single source of truth for the app palette.

Provenance: the palette is the "Core palette" table from Closer2Home-brand-guide.pdf
(assets/brand/, authoritative): Deep navy #102A43, Salmon #E98978, Sea glass #69AAA1,
Cool white #F5F7F8, Mist gray #E8EEF2, Slate #526779. A 2026-12-16 raster extraction from
the logo masters confirmed the same three brand families (guide tokens are the softer,
official values and win where they differ). Dark-mode paper IS Deep navy for brand
consistency; panel/rule/muted/link tints are derived one step lighter or brighter and
are marked as such. Logo colorways pair with modes: light-colorway logo on light paper,
white-lettering dark colorway on navy. Favicon usage follows the guide: favicon.ico for
browser tabs, the 512 px PNG for app/site icon workflows (Streamlit page_icon).

Mechanism: .streamlit/config.toml sets the LIGHT base so first paint is correct before
any script runs; this module injects CSS-variable overrides for runtime light/dark
switching (Streamlit reads these variables live). Button styling mirrors cgwilson.com's
pattern - solid brand button, bright accent on hover.

Honesty note: theming is chrome only. Semantic data colors (verdict met/not-met,
in/out-of-radius markers) are defined at their call sites and are never restyled here -
a theme must never change what the data means or how it reads clinically.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BRAND_DIR = REPO / "assets" / "brand"

# ---- brand tokens: Closer2Home-brand-guide.pdf "Core palette" (authoritative) ----
NAVY = "#102A43"            # Deep navy - primary identity; light wordmark/emblem
SALMON = "#E98978"          # Salmon - the numeral 2 and warmth; dark-mode primary
SEA_GLASS = "#69AAA1"       # Sea glass - connection/care accents; map ring
SEA_GLASS_DEEP = "#2F6B64"  # sea glass darkened for links on light paper (WCAG AA)
COOL_WHITE = "#F5F7F8"      # Cool white - light neutral background
MIST_GRAY = "#E8EEF2"       # Mist gray - supporting neutral (sidebar/cards, light)
SLATE = "#526779"           # Slate - secondary text

# Dark-mode derivations (guide defines light surfaces only; these are one step off-brand):
DARK_PANEL = "#1B3853"      # derived tint of Deep navy for sidebar/cards on dark paper
DARK_RULE = "#2C4A66"       # derived hairline tint on dark paper
DARK_MUTED = "#9FB3C4"      # lightened slate-family secondary text on navy
DARK_LINK = "#7FC7BD"       # sea glass lightened for links on navy (WCAG AA)

FONT_STACK = (
    '"Atkinson Hyperlegible Next Variable", "Atkinson Hyperlegible", '
    "system-ui, sans-serif"
)
_FONT_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=Atkinson+Hyperlegible:ital,wght@0,400;0,700;1,400&display=swap');"
)

# Token maps share one key set - a missing key fails the theme tests loudly.
LIGHT = {
    "background": COOL_WHITE,            # guide: light neutral backgrounds
    "secondary_background": MIST_GRAY,   # guide: supporting neutral (sidebar/cards)
    "text": NAVY,                        # Deep navy ink on Cool white (~13.6:1)
    "primary": NAVY,                     # buttons/sliders/focus: WCAG-safe on light
    "accent": SALMON,                    # brand highlight (header rule, hovers)
    "link": SEA_GLASS_DEEP,              # darkened sea glass keeps links AA on light
    "muted": SLATE,                      # guide: secondary text
    "rule": "#D3DDE4",                   # derived hairline between the neutrals
    "button_ink": "#FFFFFF",
}
DARK = {
    "background": NAVY,                  # Deep navy IS the dark paper (brand-consistent)
    "secondary_background": DARK_PANEL,  # derived tint for sidebar/cards
    "text": COOL_WHITE,                  # guide cool white on navy (~13.6:1)
    "primary": SALMON,                   # bright brand button on navy...
    "accent": SEA_GLASS,                 # ...sea-glass hover (cgwilson gold-hover analog)
    "link": DARK_LINK,                   # lightened sea glass keeps links AA on navy
    "muted": DARK_MUTED,
    "rule": DARK_RULE,
    "button_ink": NAVY,                  # navy ink on salmon/sea-glass - contrast-safe
}

MODES = {"Light": LIGHT, "Dark": DARK}


def logo_path(mode: str) -> Path:
    """The approved horizontal logo in the colorway matching the mode."""
    colorway = "light" if mode == "Light" else "dark"
    path = BRAND_DIR / f"Closer2Home-horizontal-{colorway}-transparent.png"
    if not path.exists():
        raise FileNotFoundError(f"brand asset missing: {path}")
    return path


def theme_css(mode: str) -> str:
    """Full override stylesheet for one mode (Streamlit CSS variables + brand polish).

    Coverage note: Streamlit 1.68 has no runtime theme API and its dataframe canvas
    ignores injected CSS variables, so display tables render through render_display_table
    instead (single path in both modes). Everything CSS can reach is overridden here -
    form controls, popovers, expanders, captions, tabs, code blocks - because the global
    --text-color swap would otherwise leave cream text on hardcoded light backgrounds.
    """
    t = MODES[mode]
    hover_bg = t["accent"] if mode == "Light" else SEA_GLASS
    return f"""<style>
{_FONT_IMPORT}
:root {{
  --primary-color: {t['primary']};
  --background-color: {t['background']};
  --secondary-background-color: {t['secondary_background']};
  --text-color: {t['text']};
}}
/* Brand font on text containers only. The old broad attribute-wildcard selector matched
   Streamlit's icon spans (their classes contain "st-") and replaced the Material Symbols
   family with ligature TEXT - owner-reported Dec 16. Icon glyphs are guarded below. */
html, body, p, li, label, button, input, textarea, select, h1, h2, h3, h4, h5, h6,
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {{
  font-family: {FONT_STACK};
}}
/* Concrete background pins. Deployed Streamlit builds (version drift on Community Cloud)
   can ignore the bare :root variable for the app shell, leaving a white page under dark
   tokens - owner-reported Dec 16, twice: first via testid selectors, then because the white
   paint sits on html/body themselves (inline or variable-driven, outranking :root). Pinning
   html/body with !important beats any non-!important inline style and covers every element
   that shows page background through transparency. Block-container candidates pinned too. */
html, body {{ background-color: {t['background']} !important; }}
[data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"],
section.main, section[data-testid="stMain"], .stApp, .stMain, .block-container,
[data-testid="stMainBlockContainer"], [data-testid="stLayoutWrapper"] {{
  background-color: {t['background']} !important;
}}
/* Specificity escalation, not just importance: owner's DevTools probe (Dec 16) showed body
   and stApp computing to the LIGHT token while :root carried dark ones - two theme sheets
   coexist in the deployed DOM and order/specificity decides. Tripled simple selectors beat
   any plausible single/double-attribute or element rule regardless of sheet order. */
html.html.html, body.body.body {{ background-color: {t['background']} !important; }}
[data-testid="stApp"][data-testid="stApp"][data-testid="stApp"],
[data-testid="stMain"][data-testid="stMain"][data-testid="stMain"] {{
  background-color: {t['background']} !important;
}}
[data-testid="stHeader"] {{ background-color: {t['background']}; }}
/* widget labels must never inherit a washed-out color on the pinned backgrounds */
[data-testid="stCheckbox"] label p, [data-testid="stRadio"] label p,
[data-testid="stSelectbox"] label p, [data-testid="stNumberInput"] label p {{
  color: {t['text']};
}}
.material-symbols-rounded, .material-symbols-outlined, span[aria-hidden="true"] {{
  font-family: "Material Symbols Rounded", "Material Symbols Outlined" !important;
}}
h1, h2, h3, h4 {{ color: {t['text']}; }}
a {{ color: {t['link']}; }}
hr {{ border-color: {t['rule']}; }}
[data-testid="stSidebar"] {{
  background-color: {t['secondary_background']};
}}
/* brand rule under the app header - the salmon underline from cgwilson.com */
[data-testid="stHeader"] {{ border-bottom: 3px solid {t['accent']}; }}

/* ---- form controls: panel background + mode text (readability lock) ---- */
[data-testid="stTextInput"] input,
[data-testid="stTextArea"] textarea,
[data-testid="stNumberInput"] input,
[data-baseweb="select"] > div {{
  background-color: {t['secondary_background']};
  color: {t['text']};
  border-color: {t['rule']};
}}
input::placeholder, textarea::placeholder {{ color: {t['muted']}; }}
[data-testid="stWidgetLabel"] p, label {{ color: {t['text']}; }}

/* select dropdown popovers render in a portal with their own styles */
[data-baseweb="menu"], [data-baseweb="popover"] > div, ul[role="listbox"] {{
  background-color: {t['secondary_background']};
  color: {t['text']};
}}
li[role="option"]:hover {{ background-color: {t['rule']}; }}

/* captions / muted metadata */
[data-testid="stCaptionContainer"], .stCaption, small {{ color: {t['muted']}; }}

/* expanders */
[data-testid="stExpander"] details {{ border-color: {t['rule']}; }}
[data-testid="stExpander"] summary p {{ color: {t['text']}; }}

/* tabs */
.stTabs [role="tab"] {{ color: {t['muted']}; }}
.stTabs [aria-selected="true"] {{ color: {t['text']}; border-color: {t['accent']}; }}

/* code blocks follow the panel token */
code, pre {{ background-color: {t['secondary_background']}; color: {t['text']}; }}

/* primary buttons: solid brand color, bright accent hover (cgwilson pattern) */
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="secondaryFormSubmit"] {{
  background-color: {t['primary']};
  color: {t['button_ink']};
  border-color: {t['primary']};
}}
.stButton > button[kind="primary"]:hover,
.stFormSubmitButton > button[kind="secondaryFormSubmit"]:hover {{
  background-color: {hover_bg};
  color: {NAVY};
  border-color: {hover_bg};
}}

/* brand display tables (render_display_table) */
.c2h-table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
.c2h-table th {{
  text-align: left; padding: 0.4rem 0.6rem; color: {t['text']};
  background-color: {t['secondary_background']};
  border-bottom: 2px solid {t['accent']};
}}
.c2h-table td {{
  padding: 0.35rem 0.6rem; color: {t['text']};
  border-bottom: 1px solid {t['rule']};
}}
/* solid token, not translucent: on a pinned dark page an alpha row washed cream text out */
.c2h-table tbody tr:nth-child(even) {{ background-color: {t['secondary_background']}; }}
</style>"""



# Verdict boxes (owner spec, Dec 16): met = green checkbox, uncertain = yellow question
# mark box, not_met = red mark box. Semantic colors stay semantic - they are verdict
# meanings, never theme chrome. An unknown status gets a neutral "!" box so a kernel
# change surfaces visibly instead of masquerading as one of the three real verdicts.
VERDICT_BOXES: dict[str, tuple[str, str, str]] = {
    "met": ("✓", "#2E7D32", "#FFFFFF"),
    "uncertain": ("?", "#F2BF1F", "#102A43"),   # navy ink on gold for contrast
    "not_met": ("✕", "#C62828", "#FFFFFF"),
}


def verdict_box_html(status: str) -> str:
    glyph, bg, ink = VERDICT_BOXES.get(status, ("!", "#526779", "#FFFFFF"))
    return (
        f'<span style="display:inline-block;min-width:1.3em;text-align:center;'
        f'background:{bg};color:{ink};border-radius:4px;padding:2px 6px;'
        f'font-weight:700;margin-right:.5em">{glyph}</span>'
    )


def render_verdict_findings(items: list[tuple[str, str, str]]) -> None:
    """One row per criterion: verdict box + criterion text + reason (patient view).

    Items are (status, criterion, reason) tuples; all text is HTML-escaped - criterion
    and reason strings come from model labeling output, never trusted markup.
    """
    import html as _html

    import streamlit as st

    muted = MODES[current_mode()]["muted"]
    rows = []
    for status, criterion, reason in items:
        row = verdict_box_html(status) + f"<span>{_html.escape(criterion)}</span>"
        if reason:
            row += (
                f' <span style="color:{muted};font-size:.85em">'
                f"{_html.escape(reason)}</span>"
            )
        rows.append(f'<div style="margin:.35em 0;line-height:1.4">{row}</div>')
    st.markdown("".join(rows), unsafe_allow_html=True)

def current_mode() -> str:
    """Active theme mode from session state (header component is the writer)."""
    import streamlit as st

    return st.session_state.get("theme_mode", "Light")


def render_display_table(rows: list[dict]) -> None:
    """Brand-styled HTML table replacing st.dataframe for small display tables.

    Why not st.dataframe: its canvas grid takes theme colors as render-time props from
    config.toml and ignores runtime CSS-variable overrides (verified against the 1.68
    bundle), so a dark-mode dataframe would stay light-styled. This helper renders one
    path in both modes with full token control. All cell values are HTML-escaped - table
    content includes model extractions and trial text, never trusted markup.
    """
    import html as _html

    import streamlit as st

    if not rows:
        return
    t = MODES[current_mode()]
    headers = list(rows[0].keys())
    head = "".join(f"<th>{_html.escape(str(h))}</th>" for h in headers)
    body_rows = []
    for row in rows:
        cells = "".join(
            f"<td>{_html.escape('' if row.get(h) is None else str(row.get(h)))}</td>"
            for h in headers
        )
        body_rows.append(f"<tr>{cells}</tr>")
    st.markdown(
        f'<table class="c2h-table"><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table>',
        unsafe_allow_html=True,
    )


def apply_theme() -> str:
    """Inject the active mode's stylesheet. Returns the active mode ("Light"/"Dark").

    The branded header component (components/c2h-brand-header) owns the Light/Dark
    toggle and writes st.session_state["theme_mode"]; this reads it. Call once, early,
    before any other rendering so first paint matches the chosen mode.
    """
    import streamlit as st

    mode = current_mode()
    st.markdown(theme_css(mode), unsafe_allow_html=True)
    return mode


_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

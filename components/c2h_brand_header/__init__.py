"""closer2home branded header bar - custom Streamlit component (React + esbuild).

Single bar carrying the emblem, live wordmark/tagline text, and the Light/Dark theme
toggle. The toggle writes back through setComponentValue; the app stores it in
st.session_state["theme_mode"] which src/closer2home/theme.py reads for CSS injection.

The component runs in its own iframe and does NOT inherit page CSS variables, so all
colors arrive as props from theme.MODES (single source of truth stays in Python).
"""

from pathlib import Path

import streamlit.components.v1 as components

_FRONTEND_BUILD = Path(__file__).resolve().parent / "frontend" / "build"

brand_header = components.declare_component(
    "c2h_brand_header", path=str(_FRONTEND_BUILD)
)

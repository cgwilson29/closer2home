"""Login-screen molecular motif (Phase 5 styling batch, owner-approved).

A canvas-2D animated field evoking small-molecule therapeutics: hexagonal rings
(benzene-like scaffolds), atom nodes, and bond lines in the brand palette. Rendered as a
self-contained iframe hero via st.components.v1.html - no build step, no external scripts.

Honesty/accessibility notes:
  - prefers-reduced-motion renders ONE static frame (no animation loop).
  - Decorative only; it carries no data and never sits behind interactive controls.
  - Colors are injected from theme tokens at render time, so the motif always matches
    the active light/dark mode.
"""

from __future__ import annotations

import base64
import json

from .theme import BRAND_DIR, MODES, current_mode

# The hero centerpiece is the approved transparent horizontal lockup (wordmark + tagline
# are part of the artwork), embedded as a data URI: the iframe has no reliable base URL
# for relative asset paths, and a data URI keeps the hero self-contained and deterministic.
_LOGO_CACHE: dict[str, str] = {}


def _logo_data_uri(mode: str) -> str:
    if mode not in _LOGO_CACHE:
        colorway = "light" if mode == "Light" else "dark"
        path = BRAND_DIR / f"Closer2Home-horizontal-{colorway}-transparent.png"
        raw = path.read_bytes()
        _LOGO_CACHE[mode] = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    return _LOGO_CACHE[mode]


def _palette(mode: str) -> dict:
    t = MODES[mode]
    return {
        "bg": t["background"],
        "panel": t["secondary_background"],
        "ink": t["text"],
        "muted": t["muted"],
        "accent": t["accent"],
        "link": t["link"],
        "rule": t["rule"],
    }


def login_hero_html(mode: str | None = None, height: int = 240) -> str:
    """Full iframe HTML for the login hero: animated molecular field + wordmark/tagline."""
    mode = mode or current_mode()
    pal = _palette(mode)
    tagline = "Local connections. Clearer choices. Better-informed care."
    logo_uri = _logo_data_uri(mode)
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
  html, body {{ margin: 0; padding: 0; overflow: hidden; background: {pal['bg']}; }}
  #wrap {{ position: relative; width: 100%; height: {height}px; }}
  canvas {{ display: block; width: 100%; height: 100%; }}
  #overlay {{
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; text-align: center;
    font-family: "Atkinson Hyperlegible", system-ui, sans-serif; pointer-events: none;
  }}
  #overlay img {{ height: 96px; width: auto; max-width: 82%; }}
</style></head>
<body><div id="wrap"><canvas id="field"></canvas>
<div id="overlay"><img src="{logo_uri}" alt="Closer2Home - {tagline}"></div></div>
<script>
(function () {{
  var PAL = {json.dumps(pal)};
  var H = {height};
  var canvas = document.getElementById("field");
  var ctx = canvas.getContext("2d");
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function resize() {{
    canvas.width = canvas.clientWidth * (window.devicePixelRatio || 1);
    canvas.height = H * (window.devicePixelRatio || 1);
    ctx.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
  }}

  // deterministic pseudo-random so every load composes the same field
  var seed = 42;
  function rnd() {{ seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }}

  var W = 900;
  function build() {{
    W = canvas.clientWidth || 900;
    var nodes = [], bonds = [];
    // hexagonal ring scaffolds (small-molecule look)
    var rings = Math.max(3, Math.round(W / 260));
    for (var r = 0; r < rings; r++) {{
      var cx = 80 + rnd() * (W - 160), cy = 40 + rnd() * (H - 80);
      var rad = 22 + rnd() * 20, rot = rnd() * Math.PI;
      var ring = [];
      for (var i = 0; i < 6; i++) {{
        var a = rot + i * Math.PI / 3;
        ring.push({{ x: cx + rad * Math.cos(a), y: cy + rad * Math.sin(a),
                    vx: (rnd() - .5) * .12, vy: (rnd() - .5) * .12 }});
      }}
      for (var j = 0; j < 6; j++) bonds.push([ring[j], ring[(j + 1) % 6]]);
      nodes = nodes.concat(ring);
    }}
    // free atoms + a few connecting chains between rings
    var loose = Math.round(W / 90);
    for (var k = 0; k < loose; k++) {{
      nodes.push({{ x: rnd() * W, y: rnd() * H, vx: (rnd() - .5) * .18, vy: (rnd() - .5) * .18 }});
    }}
    for (var m = 0; m < Math.round(W / 220); m++) {{
      var a = nodes[Math.floor(rnd() * nodes.length)];
      var b = nodes[Math.floor(rnd() * nodes.length)];
      if (a !== b) bonds.push([a, b]);
    }}
    return {{ nodes: nodes, bonds: bonds }};
  }}

  var field = build();
  function draw(t) {{
    ctx.clearRect(0, 0, W, H);
    // soft panel wash so the overlay text stays readable over the field
    ctx.fillStyle = PAL.panel + "55";
    ctx.fillRect(0, 0, W, H);
    var drift = reduced ? 0 : t / 1000;
    function pos(n) {{
      return {{ x: n.x + Math.sin(drift * .6 + n.y * .05) * 6,
               y: n.y + Math.cos(drift * .5 + n.x * .04) * 5 }};
    }}
    ctx.lineWidth = 1.2;
    for (var i = 0; i < field.bonds.length; i++) {{
      var a = pos(field.bonds[i][0]), b = pos(field.bonds[i][1]);
      ctx.strokeStyle = PAL.rule + "cc";
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    }}
    for (var j = 0; j < field.nodes.length; j++) {{
      var p = pos(field.nodes[j]);
      var kind = j % 5;
      ctx.fillStyle = kind === 0 ? PAL.accent : kind === 1 ? PAL.link : PAL.muted + "99";
      ctx.beginPath(); ctx.arc(p.x, p.y, kind < 2 ? 4.5 : 3, 0, Math.PI * 2); ctx.fill();
    }}
    if (!reduced) requestAnimationFrame(draw);
  }}

  resize(); draw(0);
  window.addEventListener("resize", function () {{ resize(); field = build(); draw(performance.now()); }});
}})();
</script></body></html>"""

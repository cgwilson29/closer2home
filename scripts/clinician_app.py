#!/usr/bin/env python3
"""closer2home visit app (Phase 3c; extended in Phases 5a-5b).

Phase 5b adds the patient side of the owner's P4 product direction to the SAME session:
kept trials (or an honest empty state), on-demand plain-language explanations, and gated
typed/spoken questions. Same-session is deliberate - keeps live in this browser session's
state, so a separate patient app could not see them without a persistence layer v1 does
not have. The guided-tour streamlit_app.py (Phase 5d) will wrap this flow per §8.

Rank + label trials for a patient profile with explicit clinician confirmation driving
kernel verdicts, and - per the owner's P4 product direction - select up to three matching
trials ("keeps") from the ranked results. The profile source is either an adjudicated
preset vignette or a custom clinical note: typed, uploaded (.txt/.pdf/.docx), or dictated
via Groq whisper (owner-approved voice path).

Launch:
    uv run streamlit run scripts/clinician_app.py

Design notes - the honesty discipline carried into the UI:
  - Nothing is confirmed by default; the checkbox panel IS the confirmed_facts driver.
    v1 verdicts consume confirmations only for numeric-evidence fields (age,
    performance_status); the panel says so instead of implying more.
  - The vignette's answer-key expectation is shown next to the live ranking, never hidden.
  - Custom-note profiles are model extractions and every surface labels them as such -
    they are never presented with the authority of an adjudicated gold profile.
  - Analysis results persist across reruns (session state), so selections and verdicts
    survive unrelated widget interactions; each new ranking run resets the selection.
  - Configuration failures disable the run path with a visible reason; there is no silent
    fallback and no key material is ever displayed.
  - Synthetic data only: this is a prescreening demonstration, not medical advice or an
    eligibility determination.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for _p in (REPO / "src", REPO / "components"):
    if str(_p) not in sys.path:
        # streamlit run executes this file directly; make the src layout and the local
        # custom-component package importable even when not installed into the interpreter.
        sys.path.insert(0, str(_p))

import streamlit as st

from closer2home import auth as demoauth, cloud, harvest, maps, motif, usage
from closer2home import theme
from closer2home import embeddings, geo, intake, llm, qa, rank, speech, store
from closer2home.explain import explain_match
from closer2home.labeling import label_trial, stated_fields, summarize_findings
from closer2home.schema import PROFILE_FIELDS
from closer2home.uploads import extract_upload_text

VIGNETTE_DIR = REPO / "data" / "vignettes"
STORE_PATH = REPO / "data" / "store" / "trials.sqlite"
MAX_KEPT = 3          # owner product direction: clinician selects up to three trials
_SELECT_ROWS = 10     # ranked rows offered for selection


@st.cache_resource(show_spinner=False)
def _embedder() -> embeddings.GeminiEmbedder:
    return embeddings.GeminiEmbedder(env_file=REPO / ".env")


@st.cache_resource(show_spinner=False)
def _chat_settings() -> llm.LlmSettings:
    return llm.load_settings(env_file=REPO / ".env")


@st.cache_resource(show_spinner=False)
def _speech_settings() -> speech.SpeechSettings:
    return speech.load_speech_settings(env_file=REPO / ".env")



def _guarded_chat_client(settings):
    """Chat-client closure that registers against the demo call budgets (owner Dec 21).

    BudgetExceeded propagates to the handler's existing except clause, so a paused model
    feature is disclosed with its reason instead of silently skipping the network call.
    """
    def client(prompt: str) -> str:
        usage.consume_model_call(st.session_state, "chat")
        return llm.chat(settings, [{"role": "user", "content": prompt}])

    return client


def _load_vignettes() -> dict[str, tuple[Path, dict]]:
    vignettes: dict[str, tuple[Path, dict]] = {}
    for path in sorted(VIGNETTE_DIR.glob("C2H-*.json")):
        data = json.loads(path.read_text())
        vignettes[data.get("vignette_id", path.stem)] = (path, data)
    return vignettes


def _config_problems() -> list[str]:
    """Probe every external dependency up front; report visibly, never silently.

    The trial store is handled by _ensure_trial_store before this runs (live refresh or
    offline snapshot), so it is not re-checked here.
    """
    problems: list[str] = []
    store_problem = st.session_state.get("store_problem")
    if store_problem:
        problems.append(store_problem)
    try:
        _embedder()
    except Exception as exc:  # EmbeddingNotConfigured or anything else from config
        problems.append(f"embeddings unavailable - {exc}")
    try:
        _chat_settings()
    except Exception as exc:
        problems.append(f"criterion labeling unavailable - {exc}")
    return problems



# ---------------- demo login gate (owner decision 2026-12-15; DEMO-GRADE ONLY) ----------


def _logout() -> None:
    """Clear ALL session state, then drop back to the login form.

    Wiping everything (not just keeps) is deliberate: a shared browser must never carry
    one patient's profile, confirmations or selections into another login.
    """
    for key in list(st.session_state):
        del st.session_state[key]
    st.session_state["auth"] = None
    st.rerun()


def _login_gate() -> dict | None:
    """Demo credential gate. Returns the session auth record, or None while logged out."""
    auth = st.session_state.get("auth")
    if isinstance(auth, dict):
        with st.sidebar:
            st.caption(f"Signed in as **{auth['username']}** ({auth['role']})")
            if st.button("Log out", key="logout_btn"):
                _logout()
        return auth

    # molecular motif hero (owner-approved): decorative field in the active palette with
    # the transparent brand lockup centered; reduced-motion renders a static frame. Sits
    # above the form, never behind controls. st.iframe is the 1.68 replacement for the
    # deprecated components.v1.html (HTML strings embed as-is, JS allowed).
    st.iframe(motif.login_hero_html(theme.current_mode()), height=240)
    st.subheader("Demo sign-in")
    st.info(
        "Demonstration logins only - hardcoded synthetic credentials, no hashing and no "
        "real security. This gate keeps role-appropriate views apart in a demo; it must "
        "never guard real patient data."
    )
    # Demo Logins section sits above the fields so a selection fills them in the same run
    # (inline change-fill: AppTest and offline runs never fire widget on_change callbacks).
    with st.expander("Demo Logins"):
        st.caption(
            "Shared synthetic credentials - no hashing, no real security. Selecting a login "
            "fills the fields; press Sign in. Using the demo consumes the owner's free-tier "
            "API quota, never money (README: Demo logins & cost safety); model calls are "
            "budget-capped per session and per day."
        )
        choice = st.selectbox(
            "Demo Logins",
            ["PROVIDER"] + [f"PATIENT{i:02d}" for i in range(1, demoauth.DEMO_PATIENT_COUNT + 1)],
            key="demo_login_select",
        )
        # Fill on first paint (default PROVIDER preselected) and on every later change:
        # seeding without filling would make selecting the default option a no-op.
        if st.session_state.get("_demo_fill_for") != choice:
            acct = demoauth.DEMO_ACCOUNTS.get(choice)
            if acct:
                # the account mapping's KEY is the username; records hold password/role only
                st.session_state["login_user"] = choice
                st.session_state["login_pass"] = acct["password"]
            st.session_state["_demo_fill_for"] = choice

    username = st.text_input("Username", key="login_user")
    password = st.text_input("Password", type="password", key="login_pass")
    if st.button("Sign in", type="primary", key="login_btn"):
        record = demoauth.verify_credentials(username, password)
        if record is None:
            st.error("Invalid demo credentials - see the Demo Logins section below.")
        else:
            st.session_state["auth"] = record
            st.rerun()
    return None



def _keeps_store() -> dict:
    """Per-patient kept trials: {active_key: [{nct_id, title}, ...]} (session-scoped).

    Keyed by vignette id or "custom" so switching patients never mixes selections.
    """
    return st.session_state.setdefault("keeps_by_patient", {})


def _nearest_site_row(row: dict, lat: float, lon: float) -> tuple[dict | None, float | None]:
    """Closest coordinate-bearing site of a trial row plus its straight-line miles.

    Inline min over the attached sites so the map can plot WHICH site wins; rank.py's
    tested distance API stays untouched.
    """
    best: dict | None = None
    best_d: float | None = None
    for site in row.get("sites") or []:
        slat, slon = site.get("lat"), site.get("lon")
        if slat is None or slon is None:
            continue
        d = store.haversine_miles(lat, lon, float(slat), float(slon))
        if best_d is None or d < best_d:
            best, best_d = site, d
    return best, best_d


def _location_override(
    profile: dict, active_key: str,
) -> tuple[tuple[float, float] | None, str, str]:
    """Clinician-entered search center (owner request 2026-12-15).

    City/state inputs prefilled from the profile; the clinician may override them when a
    custom note lacks a location or the trial-relevant town differs. Overrides move the
    SEARCH CENTER only - the stored profile is never mutated. State accepts full names
    or postal codes (geo folds via schema.STATE_ALIASES). Returns (center, city, state).
    """
    col_city, col_state = st.columns(2)
    with col_city:
        city = st.text_input(
            "Search-center city", key=f"loc_city_{active_key}",
            value=str(profile.get("location_city") or ""),
        )
    with col_state:
        state = st.text_input(
            "Search-center state (name or postal)", key=f"loc_state_{active_key}",
            value=str(profile.get("location_state") or ""),
        )
    center = geo.resolve_town_coords(city, state)
    profile_city = str(profile.get("location_city") or "").strip()
    profile_state = str(profile.get("location_state") or "").strip()
    if (city.strip(), state.strip()) != (profile_city, profile_state):
        st.caption(
            f"Search center overridden by clinician: {city.strip()}, {state.strip()} "
            "(the stored profile is unchanged)."
        )
    return center, city.strip(), state.strip()


def _map_points(ranked: list[dict], current_radius: float | None) -> list[dict]:
    """Map point dicts from ranked entries (nearest site per trial, in/out of radius)."""
    points = []
    for rt in ranked:
        if rt.get("nearest_lat") is None or rt.get("nearest_lon") is None:
            continue
        miles = rt.get("nearest_miles")
        within = miles is not None and current_radius is not None and miles <= current_radius
        points.append({
            "name": rt["nct_id"], "lat": rt["nearest_lat"], "lon": rt["nearest_lon"],
            "miles": miles, "within": bool(within),
        })
    return points


def _render_distance_map(analysis: dict, current_radius: float) -> None:
    """Zoomable OSM basemap + radius ring at the CURRENT slider value + town/sites.

    Rendered from persisted analysis only - moving the slider never re-queries anything.
    Analyses without center coordinates (test fixtures, pre-map runs) say so visibly
    instead of drawing a misleading empty map. Folium/Leaflet carries OSM attribution.
    """
    st.subheader("Distance map")
    center_lat, center_lon = analysis.get("center_lat"), analysis.get("center_lon")
    if center_lat is None or center_lon is None or current_radius <= 0:
        st.caption(
            "(distance map unavailable - this ranking has no center coordinates to plot)"
        )
        return
    html = maps.distance_map_html(
        float(center_lat), float(center_lon), float(current_radius),
        _map_points(analysis["ranked"], current_radius),
        str(analysis.get("center_label", "?")),
    )
    st.iframe(html, height=420)



LIVE_STORE_TTL_MINUTES = 15   # CT.gov freshness window for the live refresh layer
LIVE_MAX_STUDIES = 400        # cold-start budget on Community Cloud; anchors fetched by id
# React header bar is opt-in: deployed environments that cannot fetch custom-component
# assets get the native bar by default (owner-reported Dec 16).
USE_REACT_HEADER = os.environ.get("CLOSER2HOME_REACT_HEADER", "0") == "1"
# Visible build stamp: deployed environments can lag or cache; the footer caption lets
# owner confirm which code a running instance actually serves (owner-reported Dec 16).
APP_BUILD = "2026-12-16i"


def _anchor_nct_ids(vignettes: dict) -> list[str]:
    """Adjudicated anchor NCT ids across all vignettes (live-refresh guarantee set)."""
    ids: list[str] = []
    # _load_vignettes values are (Path, dict) tuples - unpack the tuple, not the mapping
    for (_path, data) in vignettes.values():
        for a in data.get("anchor_trials", []) or []:
            if a.get("nct_id"):
                ids.append(a["nct_id"])
    return sorted(set(ids))


def _ensure_trial_store(vignettes: dict) -> str | None:
    """Make the trial store available; return an error message when it cannot be.

    Community Cloud default (owner spec Dec 16): refresh from ClinicalTrials.gov whenever
    the store is missing or older than LIVE_STORE_TTL_MINUTES, then upsert every adjudicated
    anchor by id so vignette expectations never depend on the capped walk including them.
    Set CLOSER2HOME_LIVE_STORE=0 for offline local snapshots (no network at all). A failed
    refresh with an existing store continues on it but says so loudly; a failed refresh
    with no store disables everything visibly.
    """
    if os.environ.get("CLOSER2HOME_LIVE_STORE", "1") == "0":
        st.session_state["store_note"] = (
            "Offline mode (CLOSER2HOME_LIVE_STORE=0): using the local snapshot as-is."
        )
        return None if STORE_PATH.exists() else "trial store missing - run scripts/harvest.py first"

    # Usability beats mtime: a partial or empty store from an earlier failed harvest must
    # never satisfy the TTL check (owner-reported Dec 16: fresh-mtime empty store skipped
    # refresh forever and every ranking died on missing anchors). Refresh whenever the
    # store is stale OR incomplete; skip only when fresh AND complete.
    try:
        STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = store.connect(str(STORE_PATH))
        existing = store.trial_count(conn)
        have = {r["nct_id"] for r in conn.execute("SELECT nct_id FROM trials")}
    except Exception as exc:
        return f"trial store unavailable - {exc}"

    ids = _anchor_nct_ids(vignettes)
    missing_anchors = [i for i in ids if i not in have]
    fresh = not cloud.store_needs_refresh(STORE_PATH, LIVE_STORE_TTL_MINUTES)
    if fresh and existing > 0 and not missing_anchors:
        mtime = datetime.fromtimestamp(
            STORE_PATH.stat().st_mtime, tz=timezone.utc
        ).isoformat(timespec="seconds")
        st.session_state["store_note"] = (
            f"Using existing trial store (last write {mtime}); live refresh TTL "
            f"{LIVE_STORE_TTL_MINUTES} min."
        )
        st.session_state["anchor_fetch_summary"] = (
            f"store complete at last check ({existing} trials, anchors present)"
        )
        return None

    try:
        summary = harvest.harvest(
            conn, query={"query.term": "cancer"}, max_studies=LIVE_MAX_STUDIES
        )
        anchor_res = harvest.harvest_by_ids(conn, ids) if ids else {"stored": 0, "missing": []}
        st.session_state["store_refresh_note"] = (
            f"Trial data refreshed from ClinicalTrials.gov at {summary['retrieved_on']} UTC - "
            f"{summary['stored']} studies stored; adjudicated anchors upserted by id: "
            f"{anchor_res['stored']}/{len(ids)}."
        )
        st.session_state["anchor_fetch_summary"] = (
            f"live refresh at {summary['retrieved_on']}: anchors {anchor_res['stored']}/{len(ids)}, "
            f"missing={anchor_res['missing'] or 'none'}"
        )
        if anchor_res["missing"]:
            st.warning(
                f"Anchor trial(s) {anchor_res['missing']} were not returned by the API and are "
                "not in the store - vignette expectations for them cannot be checked this run."
            )
        return None
    except Exception as exc:  # fail loud; a stale COMPLETE store continues, disclosed
        if existing > 0 and not missing_anchors:
            st.error(
                f"Live trial refresh failed ({exc}); continuing on the existing local snapshot "
                f"({existing} trials) - treat rankings/distances as of its last write."
            )
            return None
        # an empty or incomplete store is not a usable snapshot: continuing would silently
        # rank against missing anchors / zero trials
        return f"trial store unavailable and live refresh failed - {exc}"


def _brand_header() -> None:
    """Render the branded header bar and own the Light/Dark toggle.

    Default is a NATIVE Streamlit bar (emblem image + styled wordmark/tagline + Theme
    radio): zero iframe failure modes, so deployed environments that cannot fetch custom-
    component assets - owner-reported Dec 16 on Community Cloud, where the failure is
    client-side and invisible to Python - still get branding AND a working toggle with no
    error banner. The React bar stays in the repo as opt-in (CLOSER2HOME_REACT_HEADER=1);
    if it fails there we fall back to the native bar with a visible session flag, never
    silently. Both paths write the same st.session_state["theme_mode"] key.
    """
    if USE_REACT_HEADER:
        try:
            from c2h_brand_header import brand_header

            _render_brand_bar(brand_header)
            return
        except Exception as exc:  # component assets unreachable in this environment
            st.session_state["header_component_failed"] = f"{type(exc).__name__}: {exc}"
    _render_native_header()



def _initial_theme_mode(query_value) -> str | None:
    """Map a ?theme= query value to a mode name; unknown/absent values seed nothing."""
    return {"dark": "Dark", "light": "Light"}.get(str(query_value or "").lower())


def _on_theme_toggle() -> None:
    """Widget callback: commit the toggle state to theme_mode BEFORE any rendering.

    Without this the header read a stale mode on the click run and painted light tokens
    while apply_theme injected dark css one step behind - owner-reported Dec 16 mixed-mode
    screenshot (light wordmark/emblem over navy sidebar/inputs). Callbacks run before the
    script body, so every render sees one consistent mode.
    """
    st.session_state["theme_mode"] = (
        "Dark" if st.session_state.get("theme_dark_toggle") else "Light"
    )


def _render_native_header() -> None:
    """Native branded bar from theme tokens - no iframe, works everywhere."""
    mode = st.session_state.get("theme_mode", "Light")
    t = theme.MODES[mode]
    emblem = theme.BRAND_DIR / f"Closer2Home-emblem-{'dark' if mode == 'Dark' else 'light'}.png"
    c_logo, c_text, c_toggle = st.columns([1, 5, 1])
    with c_logo:
        st.image(str(emblem), width=64)
    with c_text:
        st.markdown(
            f"<div style='font-size:1.7rem;font-weight:800;line-height:1.1;color:{t['text']}'>"
            f"Closer<span style='color:{t['accent']}'>2</span>Home</div>"
            f"<div style='font-size:.82rem;color:{t['muted']}'>Local connections. "
            "Clearer choices. Better-informed care.</div>",
            unsafe_allow_html=True,
        )
    with c_toggle:
        # owner spec Dec 16: a slider-style toggle switch between modes, not radio dots
        st.toggle(
            "Dark mode", value=(mode == "Dark"), key="theme_dark_toggle",
            on_change=_on_theme_toggle,
        )


def _render_brand_bar(brand_header) -> None:
    mode = st.session_state.get("theme_mode", "Light")
    t = theme.MODES[mode]
    value = brand_header(
        mode=mode,
        emblem_url=f"/app/static/Closer2Home-emblem-{'dark' if mode == 'Dark' else 'light'}.png",
        tagline="Local connections. Clearer choices. Better-informed care.",
        tokens={
            "bg": t["background"], "panel": t["secondary_background"], "ink": t["text"],
            "muted": t["muted"], "accent": t["accent"], "rule": t["rule"],
        },
        key="c2h_brand_header",
    )
    if isinstance(value, str) and value in theme.MODES:
        st.session_state["theme_mode"] = value


def main() -> None:
    st.set_page_config(
        page_title="closer2home - clinician view",
        page_icon=str(theme.BRAND_DIR / "Closer2Home-favicon-512.png"),
        layout="wide",
    )
    # Deep-linkable theme (owner/test enabler, Dec 16): ?theme=dark|light seeds the initial
    # mode BEFORE any rendering reads it - placing this after the auth gate meant logged-out
    # pages never seeded and an existing session value blocked re-seeding forever.
    if "theme_mode" not in st.session_state:
        seeded = _initial_theme_mode(st.query_params.get("theme"))
        if seeded:
            st.session_state["theme_mode"] = seeded
    # branded bar (emblem + tagline + Light/Dark toggle) then CSS injection, before any
    # content renders, so the login screen and every later view paint in mode from frame one
    _brand_header()
    theme.apply_theme()
    st.sidebar.caption(f"build {APP_BUILD} · synthetic-data demonstration")
    st.caption(
        "Phase 5 demonstration on synthetic data. Prescreening aid only — not medical "
        "advice, not an eligibility determination."
    )

    # ---------------- demo login gate (owner decision 2026-12-15) ----------------
    auth = _login_gate()
    if auth is None:
        return

    # Community Cloud has no .env file: bridge st.secrets into the environment the
    # library loaders already read first (existing env entries always win).
    try:
        cloud.apply_secrets(dict(st.secrets))
    except Exception:
        pass  # no secrets file locally - the .env path is unchanged

    vignettes = _load_vignettes()
    if not vignettes:
        st.error("No vignettes found in data/vignettes/ — nothing to demonstrate.")
        return

    store_problem = _ensure_trial_store(vignettes)
    if store_problem:
        # surfaced through the view-level problems lists (run disabled with a visible
        # reason), never an early return - headless CI has no store and must still render
        st.session_state["store_problem"] = store_problem
    for key in ("store_refresh_note", "store_note"):
        note = st.session_state.get(key)
        if note:
            st.caption(note)

    # patient logins go straight to their own adjudicated case - no clinician controls,
    # no access to any other patient's profile or selections
    if auth["role"] == "patient":
        vid = str(auth.get("patient_id") or "")
        entry = vignettes.get(vid)
        if entry is None:
            st.error(
                f"No case file for {vid} in data/vignettes/ — cannot show this patient's data."
            )
            return
        _render_patient_view(entry[1]["gold_profile"], active_key=vid)
        return

    # ---------------- provider: view + profile source ----------------
    view = st.sidebar.radio("View", ["Clinician", "Patient"], key="view_select")
    source = st.sidebar.radio(
        "Profile source", ["Preset vignette", "Custom note"], key="source_select"
    )

    anchors: dict[str, dict] = {}
    profile: dict | None = None
    active_key = "custom"   # scopes keeps, confirmations and location widgets per patient
    if source == "Preset vignette":
        with st.sidebar:
            st.header("Vignette")
            vid = st.selectbox(
                "Draft synthetic case", sorted(vignettes), key="vignette_select"
            )
            _path, data = vignettes[vid]
            status = str(data.get("status", "unknown"))
            if status == "adjudicated":
                st.success(f"Status: {status}")
            else:
                st.warning(f"Status: {status} — labels are drafts, not clinical truth")
            prov = data.get("provenance", {})
            st.caption(
                f"format: {data.get('format', '?')} · authored {prov.get('authored', '?')} · "
                f"trial snapshot {prov.get('trial_snapshot_retrieved_on', '?')}"
            )
            with st.expander("Source input text (what the gold profile claims to state)"):
                st.text(data.get("input_text", ""))
        active_key = vid
        profile = data["gold_profile"]
        anchors = {
            a.get("nct_id"): a for a in data.get("anchor_trials", []) if a.get("nct_id")
        }
        profile_source_label = f"vignette {vid} ({status})"
    elif view == "Clinician":
        profile = _custom_note_intake()
        profile_source_label = "custom note (model extraction - not an adjudicated gold)"
    else:
        # patient view never renders the intake UI; it reads what the clinician prepared
        profile = st.session_state.get("extracted_profile")
        profile_source_label = "custom note (model extraction - not an adjudicated gold)"

    # owner spec (Dec 16): selecting a different patient resets to the main view so a
    # stale ranking from the previous case cannot linger and confuse. Per-patient keeps
    # are deliberately NOT cleared - they belong to their own vignette by design.
    if st.session_state.get("scope_marker") != active_key:
        for _key in ("last_analysis", "criterion_focus"):
            st.session_state.pop(_key, None)
        st.session_state["scope_marker"] = active_key

    if profile is None:
        if view == "Patient":
            st.info(
                "No patient profile prepared yet - switch to the Clinician view to type, "
                "upload, or dictate a note and extract it."
            )
        else:
            st.info(
                "Add a clinical note (type, upload, or dictate), then extract a profile to begin."
            )
        return

    if view == "Patient":
        _render_patient_view(profile, active_key=active_key)
        return

    problems = _config_problems()
    # clinician-entered search center (owner request): overrides move the search only
    center, o_city, o_state = _location_override(profile, active_key)
    if center is None:
        if not o_city or not o_state:
            problems.append(
                "distance search unavailable - no location stated in the profile and none "
                "entered above (city/state)"
            )
        else:
            problems.append(
                f"distance search unavailable - {o_city!r}, {o_state} is not in the coordinate "
                "table (src/closer2home/geo.py); add it or use a vignette town"
            )
    for problem in problems:
        st.error(problem)

    # ---------------- profile + explicit confirmation panel ----------------
    st.subheader(f"Patient profile — {profile_source_label}")
    stated = stated_fields(profile)
    rows = []
    for field in PROFILE_FIELDS:
        value = profile.get(field)
        if isinstance(value, (list, tuple)):
            shown = ", ".join(str(v) for v in value) if value else "—"
        elif value is None:
            shown = "— (not stated)"
        else:
            shown = str(value)
        rows.append({"field": field, "value": shown, "stated": "yes" if field in stated else "no"})
    theme.render_display_table(rows)

    st.markdown(
        "**Clinician confirmation** — v1 verdicts consume confirmations only for the "
        "numeric-evidence fields (age, performance_status); confirming other fields records "
        "the clinician's review without changing current verdicts."
    )
    confirmed: set[str] = set()
    cols = st.columns(4)
    for i, field in enumerate(sorted(stated)):
        with cols[i % 4]:
            if st.checkbox(field, key=f"confirm_{active_key}_{field}"):
                confirmed.add(field)
    if not confirmed:
        st.info("No fields confirmed — numeric verdicts will stay uncertain (strict default).")
    else:
        st.success(f"Confirmed for this run: {', '.join(sorted(confirmed))}")

    # ---------------- ranking controls + run ----------------
    c1, c2, c3 = st.columns(3)
    with c1:
        max_candidates = int(st.number_input("Max diagnosis-matched candidates", 5, 200, 25, key="max_cand"))
    with c2:
        top_k = int(st.number_input("Trials to label criteria for (top-K)", 1, 10, 3, key="top_k"))
    with c3:
        # Default 550 covers all ten adjudicated vignette anchors out of the box (max
        # observed anchor distance: 508 mi, Burney CA -> NCT07229339; probe 2026-12-15).
        radius_miles = int(
            st.slider("Search radius (miles)", 10, geo.MAX_RADIUS_MILES, 550, key="radius_slider")
        )

    if st.button(
        "Rank + label trials", type="primary", disabled=bool(problems), key="run_btn"
    ):
        _compute_analysis(
            profile, anchors, max_candidates, top_k, confirmed,
            profile_source_label, center, radius_miles,
            active_key=active_key, center_label=f"{o_city}, {o_state}",
        )

    _render_analysis(active_key)



def _custom_note_intake() -> dict | None:
    """Upload / dictate / type a clinical note and extract a profile from it.

    Returns the extracted profile dict, or None when no extraction has run yet.
    Extraction results are model output - every surface labels them as such.
    """
    st.subheader("Custom note intake")
    col_up, col_voice = st.columns(2)

    with col_up:
        uploaded = st.file_uploader(
            "Upload clinical note (.txt / .pdf / .docx)",
            type=["txt", "pdf", "docx"], key="note_upload",
        )
        if uploaded is not None:
            stamp = f"{uploaded.name}:{uploaded.size}"
            if st.session_state.get("last_upload_stamp") != stamp:
                try:
                    text = extract_upload_text(uploaded.getvalue(), uploaded.name)
                    st.session_state["custom_note"] = text
                    st.session_state["last_upload_stamp"] = stamp
                    st.success(f"Extracted {len(text)} characters from {uploaded.name}.")
                except (ValueError, RuntimeError) as exc:
                    st.error(str(exc))  # fail loud and visible; never a silent empty note

    with col_voice:
        try:
            speech_settings = _speech_settings()
            audio = st.audio_input("Dictate note", key="note_dictation")
            if audio is not None and st.button("Transcribe dictation", key="transcribe_btn"):
                usage.consume_model_call(st.session_state, "speech")
                try:
                    with st.spinner(f"Transcribing with {speech_settings.model}..."):
                        text = speech.transcribe(
                            speech_settings, audio.getvalue(),
                            filename=audio.name or "dictation.wav",
                        )
                    existing = (st.session_state.get("custom_note") or "").strip()
                    st.session_state["custom_note"] = (existing + "\n" + text).strip()
                    st.success("Dictation appended to the note.")
                except Exception as exc:
                    st.error(f"Transcription failed: {exc}")
        except Exception as exc:
            st.info(
                f"Voice dictation unavailable ({type(exc).__name__}) - type or upload instead."
            )

    note = st.text_area("Note text (editable)", key="custom_note", height=200)

    try:
        _chat_settings()
        chat_ready = True
    except Exception as exc:
        chat_ready = False
        st.error(f"Profile extraction needs the chat model: {exc}")

    if st.button(
        "Extract profile from note", type="primary",
        disabled=not (chat_ready and bool((note or "").strip())), key="extract_btn",
    ):
        try:
            settings = _chat_settings()

            client = _guarded_chat_client(settings)

            with st.spinner("Extracting profile (stated facts only)..."):
                extracted = intake.extract_profile(note, client)
            st.session_state["extracted_profile"] = extracted
            st.success(
                "Profile extracted - review below; unstated fields stay blank by design."
            )
        except Exception as exc:
            st.error(f"Extraction failed: {exc}")

    return st.session_state.get("extracted_profile")


def _anchor_visibility(
    candidates: list[dict], anchors: dict[str, dict], by_id: dict[str, dict],
    lat: float, lon: float, radius_miles: float,
) -> tuple[list[dict], list[str]]:
    """Radius-aware anchor visibility (pure; no streamlit calls).

    An anchor within the selected radius but past the candidate cap is appended so
    expectation-vs-live stays visible; an anchor beyond the radius is REPORTED, never
    smuggled past the filter. Empty anchors iterate zero times - the StopIteration flaw
    verified against commit 1656527 (2026-12-15) cannot recur by construction. Locked by
    tests/test_clinician_app_internals.py.
    """
    appended: list[dict] = []
    notes: list[str] = []
    have = {c["nct_id"] for c in candidates}
    for a_nct in sorted(anchors):
        if a_nct in have:
            continue
        row = by_id.get(a_nct)
        if row is None:
            continue  # missing-anchor error handled upstream
        d = rank.nearest_site_distance(row, lat, lon)
        if d is not None and d <= radius_miles:
            appended.append(row)
        elif d is None:
            notes.append(
                f"Vignette anchor {a_nct} has no coordinate-bearing sites; "
                "distance cannot be measured."
            )
        else:
            notes.append(
                f"Vignette anchor {a_nct} is ~{d:.0f} miles away - beyond the selected "
                f"{radius_miles:g}-mile radius, so it is not offered as a candidate."
            )
    return appended, notes


def _compute_analysis(
    profile: dict, anchors: dict[str, dict], max_candidates: int, top_k: int,
    confirmed: set[str], source_label: str,
    center: tuple[float, float] | None = None, radius_miles: int = 550,
    active_key: str = "custom", center_label: str | None = None,
) -> None:
    """Run the pipeline once per Run click; persist results so rendering is stable
    across reruns and selections survive unrelated widget interactions."""
    try:
        conn = sqlite3.connect(STORE_PATH)
        conn.row_factory = sqlite3.Row
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT nct_id, title, condition, eligibility_text FROM trials"
            )
        ]
        by_id = {r["nct_id"]: r for r in rows}

        missing_anchors = [a for a in anchors if a not in by_id]
        if missing_anchors:
            summary = st.session_state.get("anchor_fetch_summary") or "no live refresh ran this session"
            st.error(
                f"Anchor trial(s) {missing_anchors} not in the local store — "
                "re-harvest with scripts/harvest.py before ranking. "
                f"(Store path this session: {summary})"
            )
            return

        if center is None:
            # defense in depth: the Run button is disabled when the town is unresolvable
            st.error("Distance search requires a resolvable profile town - see above.")
            return

        # attach coordinate-bearing sites so distance filtering has something to measure
        site_map: dict[str, list[dict]] = {}
        for site_row in conn.execute(
            "SELECT nct_id, facility, city, state, country, status, lat, lon FROM sites"
        ):
            site_map.setdefault(site_row["nct_id"], []).append(dict(site_row))
        for r in rows:
            r["sites"] = site_map.get(r["nct_id"], [])

        diagnosis = str(profile.get("cancer_type") or "")
        matched = [r for r in rows if diagnosis and store.matches_diagnosis(r, diagnosis)]
        lat, lon = center
        in_radius = []
        for t in matched:
            d = rank.nearest_site_distance(t, lat, lon)
            if d is not None and d <= radius_miles:
                in_radius.append(t)
        candidates = in_radius[:max_candidates]

        appended, notes = _anchor_visibility(
            candidates, anchors, by_id, lat, lon, radius_miles
        )
        candidates.extend(appended)
        for note in notes:
            st.info(note)

        with st.spinner(f"Embedding profile + {len(candidates)} candidate trials..."):
            ranked = rank.rank_trials(profile, candidates, _embedder())

        chat_settings = _chat_settings()

        chat_client = _guarded_chat_client(chat_settings)

        labeled = []
        for rt in ranked[:top_k]:
            row = by_id[rt.nct_id]
            marker = "  ← vignette anchor" if rt.nct_id in anchors else ""
            with st.spinner(f"Labeling criteria for {rt.nct_id}..."):
                findings = label_trial(row, profile, chat_client, confirmed_facts=confirmed)
            labeled.append({
                "nct_id": rt.nct_id,
                "title": rt.title,
                "similarity": rt.similarity,
                "marker": marker,
                "findings": [
                    {"status": f.status, "criterion_id": f.criterion_id, "reason": f.reason}
                    for f in findings
                ],
            })

        # a fresh ranking run starts with a fresh selection FOR THIS PATIENT only
        # (predictable demo state; other patients' keeps are untouched)
        prefix = f"keep_{active_key}_"
        for key in [k for k in list(st.session_state) if k.startswith(prefix)]:
            del st.session_state[key]
        _keeps_store()[active_key] = []

        ranked_entries = []
        for rt in ranked:
            row_rt = by_id[rt.nct_id]
            d = rank.nearest_site_distance(row_rt, lat, lon)
            site, _site_d = _nearest_site_row(row_rt, lat, lon)
            ranked_entries.append({
                "nct_id": rt.nct_id,
                "title": rt.title,
                "similarity": rt.similarity,
                "nearest_miles": round(d) if d is not None else None,
                "nearest_lat": (site or {}).get("lat"),
                "nearest_lon": (site or {}).get("lon"),
            })

        st.session_state["last_analysis"] = {
            "ranked": ranked_entries,
            "radius_miles": radius_miles,
            "center_label": center_label
            or f"{profile.get('location_city')}, {profile.get('location_state')}",
            "center_lat": lat,
            "center_lon": lon,
            "anchors": anchors,
            "labeled": labeled,
            "confirmed": sorted(confirmed),
            "source_label": source_label,
            "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    except Exception as exc:  # fail loud and visible - no silent degradation
        st.exception(exc)


def _render_analysis(active_key: str) -> None:
    """Render the persisted analysis (if any): ranking, live radius feedback, distance
    map, selection workflow, verdicts. Everything here reads session state - moving a
    widget never re-queries the network or the store."""
    analysis = st.session_state.get("last_analysis")
    if not analysis:
        return
    ranked = analysis["ranked"]
    anchors = analysis["anchors"]

    run_radius = analysis.get("radius_miles")
    # the slider widget's live value; falls back to the radius this ranking ran at
    current_radius = st.session_state.get("radius_slider", run_radius)

    def _beyond(rt: dict) -> bool:
        miles = rt.get("nearest_miles")
        return (
            miles is not None and current_radius is not None
            and miles > current_radius
        )

    st.subheader("Ranking (Gemini embeddings)")
    display = []
    for position, rt in enumerate(ranked, 1):
        anchor_info = anchors.get(rt["nct_id"]) or {}
        nearest = rt.get("nearest_miles")
        display.append({
            "rank": position,
            "nct_id": rt["nct_id"],
            "title": rt["title"][:70],
            "similarity": round(rt["similarity"], 4),
            "nearest_site_miles": nearest if nearest is not None else "—",
            "vs_current_radius": ("⚠ beyond current radius" if _beyond(rt) else ""),
            "answer_key_expectation": anchor_info.get("expected_status", "—"),
        })
    theme.render_display_table(display)

    # ---------------- live slider feedback (owner request: no re-run to see the effect) ----
    if run_radius is not None and current_radius is not None and current_radius != run_radius:
        if current_radius < run_radius:
            st.warning(
                f"Slider narrowed to {current_radius:g} mi since this ranking ran at "
                f"{run_radius:g} mi. Trials beyond the current radius are marked above, "
                "cannot be kept, and would drop out on a re-run."
            )
        else:
            st.info(
                f"Slider widened to {current_radius:g} mi (this ranking ran at "
                f"{run_radius:g} mi). Re-rank to include trials farther than the run radius."
            )

    # ---------------- distance map (persisted analysis; the slider only moves the ring) ----
    _render_distance_map(
        analysis, float(current_radius) if current_radius is not None else 0.0
    )

    # ---------------- selection workflow (owner direction: keep up to three) ----------
    st.subheader(f"Select trials to keep (up to {MAX_KEPT})")
    st.caption(
        "Selections reset on each new ranking run. The patient view will show these keeps, "
        "or an honest no-match message."
    )
    keeps = _keeps_store()
    kept = keeps.setdefault(active_key, [])
    kept_ids = {k["nct_id"] for k in kept}
    at_cap = len(kept) >= MAX_KEPT

    selectable = ranked[:_SELECT_ROWS]
    if not selectable:
        st.caption("(no candidates to select)")
    for rt in selectable:
        already = rt["nct_id"] in kept_ids
        beyond = _beyond(rt)
        # a keep made under an earlier, wider radius stays visible; new keeps beyond the
        # CURRENT slider value are blocked until the clinician re-ranks
        disabled = ((not already) and at_cap) or beyond
        cbox, ctext = st.columns([1, 12])
        with cbox:
            checked = st.checkbox(
                "keep", value=already, key=f"keep_{active_key}_{rt['nct_id']}",
                disabled=disabled, label_visibility="collapsed",
            )
        with ctext:
            expectation = (anchors.get(rt["nct_id"]) or {}).get("expected_status", "—")
            suffix = f" · answer key: {expectation}" if expectation != "—" else ""
            beyond_note = " · ⚠ beyond current radius" if beyond and not already else ""
            st.markdown(
                f"**{rt['nct_id']}** · similarity {rt['similarity']:.4f} · "
                f"{rt['title'][:70]}{suffix}{beyond_note}"
            )
        if already and not checked:
            # unchecking is the only removal path - no separate button, so widget state
            # and the kept list can never desynchronize
            keeps[active_key] = [k for k in kept if k["nct_id"] != rt["nct_id"]]
            kept = keeps[active_key]
            kept_ids = {k["nct_id"] for k in kept}
        elif checked and not already and len(kept) < MAX_KEPT:
            kept.append({"nct_id": rt["nct_id"], "title": rt["title"]})

    current_kept = keeps.get(active_key, [])
    st.markdown(f"**Kept trials ({len(current_kept)}/{MAX_KEPT})**")
    if not current_kept:
        st.caption("(none selected yet - check up to three rows above)")
    else:
        for k in current_kept:
            st.markdown(f"- {k['nct_id']} · {k['title'][:70]}")

    # ---------------- criterion labels (persisted) ----------------
    st.subheader("Criterion labels")
    labeled = analysis["labeled"]
    if not labeled:
        st.caption("(no criteria extracted / no eligibility text)")
    else:
        # owner spec (Dec 16): one selectable button per trial, all in a row; the
        # criterion detail renders below only after a button is hit. Selection lives in
        # session_state so it survives unrelated reruns (slider moves, confirmations).
        known = {item["nct_id"] for item in labeled}
        focus = st.session_state.get("criterion_focus")
        if focus not in known:
            focus = None
        ids = [item["nct_id"] for item in labeled]
        for start in range(0, len(ids), 5):          # rows of at most five buttons
            cols = st.columns(len(ids[start:start + 5]))
            for col, nct in zip(cols, ids[start:start + 5]):
                with col:
                    if st.button(
                        nct, key=f"criterion_btn_{nct}",
                        type="primary" if focus == nct else "secondary",
                    ):
                        if focus == nct:
                            st.session_state["criterion_focus"] = None   # second click hides
                            focus = None
                        else:
                            st.session_state["criterion_focus"] = nct
                            focus = nct              # show its detail in this same run
        if focus is None:
            st.caption("Select a trial above to view its criterion labels.")
        else:
            item = next(it for it in labeled if it["nct_id"] == focus)
            st.markdown(
                f"**{item['nct_id']}** · similarity {item['similarity']:.4f} · "
                f"{item['title'][:80]}{item['marker']}"
            )
            if not item["findings"]:
                st.caption("(no criteria extracted / no eligibility text)")
            else:
                theme.render_verdict_findings(
                    [(fd["status"], fd["criterion_id"][:90], fd["reason"][:120])
                     for fd in item["findings"]]
                )
                counts = {"met": 0, "not_met": 0, "uncertain": 0}
                for fd in item["findings"]:
                    counts[fd["status"]] = counts.get(fd["status"], 0) + 1
                st.caption(
                    f"summary: met={counts['met']} not_met={counts['not_met']} "
                    f"uncertain={counts['uncertain']} total={len(item['findings'])}"
                )

    confirmed = analysis["confirmed"]
    st.caption(
        f"run_at {analysis['run_at']} · profile source: {analysis['source_label']} · "
        + (
            f"confirmation mode: explicit clinician confirmations ({', '.join(confirmed)})"
            if confirmed
            else "confirmation mode: STRICT (nothing confirmed)"
        )
        + f" · distance search: straight-line <= {analysis.get('radius_miles', '?')} mi from "
          f"{analysis.get('center_label', 'unknown town')}, nearest site per trial; trials "
          "without coordinate-bearing sites are excluded when a radius is set."
        + f" · v1 limits: numeric evidence only for age/performance_status; keyword "
          "corroboration is conservative by design; extraction granularity varies "
          f"run-to-run at temperature 0. · build {APP_BUILD}"
    )


def _patient_config_problems() -> list[str]:
    """The patient view needs the chat model - not embeddings; the store is ensured in main."""
    problems: list[str] = []
    store_problem = st.session_state.get("store_problem")
    if store_problem:
        problems.append(store_problem)
    try:
        _chat_settings()
    except Exception as exc:
        problems.append(f"answers/explanations unavailable - {exc}")
    return problems


def _render_patient_view(profile: dict, active_key: str) -> None:
    """Patient side of the same session (owner P4 direction): kept trials or an honest
    empty state, on-demand plain-language explanations, and gated typed/spoken questions.

    Distance search shipped December 15 per owner spec: profile town center from geo.py,
    selectable radius up to 2000 miles, straight-line measurement to each trial's nearest
    coordinate-bearing site (rank.py/store.py, tested since Phase 3a).
    """
    st.subheader("Patient view — synthetic demonstration")
    # per-patient keeps: a patient login only ever sees the case it is signed into
    kept = _keeps_store().get(active_key, [])

    if not kept:
        st.markdown(
            "**No match results to show.** No trials have been kept for this patient in "
            "this session."
        )
        st.caption(
            "Keeps are made in the Clinician view after ranking within your chosen search "
            "radius (straight-line miles from your town center to each trial's nearest site)."
        )
        analysis = st.session_state.get("last_analysis") or {}
        if analysis.get("center_label"):
            st.caption(
                f"Last ranking searched within {analysis.get('radius_miles', '?')} miles of "
                f"{analysis['center_label']}."
            )
        return

    problems = _patient_config_problems()
    for problem in problems:
        st.error(problem)
    ready = not problems

    stated = stated_fields(profile)
    confirmed = {
        f for f in stated if st.session_state.get(f"confirm_{active_key}_{f}")
    }
    st.caption(
        "Verdicts use this session's clinician confirmations: "
        + (
            ", ".join(sorted(confirmed))
            if confirmed
            else "none (strict mode - numeric verdicts stay uncertain)"
        )
    )

    if _rate_limit_cooldown_active():
        _cooldown_fragment()

    # owner spec (Dec 16 round 3): the distance map also serves the patient view, above
    # their selected trials and explanations; needs a ranking run for this patient.
    analysis = st.session_state.get("last_analysis") or {}
    if kept and analysis.get("center_lat") is not None:
        by_id = {rt["nct_id"]: rt for rt in analysis.get("ranked", [])}
        radius = st.session_state.get("radius_slider", analysis.get("radius_miles"))
        pts = [
            p for p in _map_points([by_id[k["nct_id"]] for k in kept if k["nct_id"] in by_id], radius)
        ]
        if pts:
            st.iframe(
                maps.distance_map_html(
                    float(analysis["center_lat"]), float(analysis["center_lon"]),
                    float(radius or analysis.get("radius_miles") or 0),
                    pts, str(analysis.get("center_label", "?")),
                ),
                height=380,
            )
        else:
            st.caption("(distance map unavailable - kept trials have no coordinate-bearing sites)")
    elif kept:
        st.caption("(distance map appears once a ranking has run for this patient)")

    for k in kept:
        nct_id, title = k["nct_id"], k["title"]
        st.markdown(f"### {nct_id} · {title[:90]}")
        if st.button(
            f"Explain this trial ({nct_id})",
            key=f"explain_{active_key}_{nct_id}", disabled=not ready,
        ):
            if _rate_limit_cooldown_active():
                _cooldown_fragment()   # click during cooldown: warn, never call the API
                return
            _explain_kept_trial(k, profile, confirmed)

    # ---------------- gated Q&A (typed or spoken) ----------------
    st.subheader("Ask a question about your kept trials")
    qcol1, qcol2 = st.columns([3, 2])
    with qcol2:
        try:
            speech_settings = _speech_settings()
            qa_audio = st.audio_input("Or dictate your question", key="qa_dictation")
            if qa_audio is not None and st.button(
                "Transcribe question", key="qa_transcribe_btn"
            ):
                usage.consume_model_call(st.session_state, "speech")
                try:
                    with st.spinner(f"Transcribing with {speech_settings.model}..."):
                        text = speech.transcribe(
                            speech_settings, qa_audio.getvalue(),
                            filename=qa_audio.name or "question.wav",
                        )
                    st.session_state["patient_question"] = text
                    st.success("Question transcribed - review it below, then ask.")
                except Exception as exc:
                    st.error(f"Transcription failed: {exc}")
        except Exception as exc:
            st.info(
                f"Voice questions unavailable ({type(exc).__name__}) - type instead."
            )
    with qcol1:
        question = st.text_input("Your question", key="patient_question")

    # owner decision Dec 16 (approved feasibility items 1-5): explicit-intent routing.
    # Default off keeps grounded trial-only Q&A the default; checking the box routes this
    # question to education mode, whose answer always carries its provenance badge.
    general_mode = st.checkbox(
        "Explain general terms/concepts (model knowledge, not trial documents)",
        key=f"qa_general_{active_key}", value=False,
    )

    if st.button(
        "Ask about kept trials", type="primary",
        disabled=not (ready and bool((question or "").strip())), key="ask_btn",
    ):
        if general_mode:
            _answer_general_question(question)
        else:
            _answer_patient_question(kept, question, profile)


RATE_LIMIT_COOLDOWN_SECONDS = 60   # owner spec (Dec 16): warn + countdown instead of raw errors
ELIGIBILITY_CHAR_CAP = 2500        # two model calls per click must fit one 8k-TPM minute
EXPLAIN_REASON_CHAR_CAP = 160      # compact findings keep the explain call inside budget
EXPLAIN_PROFILE_CHAR_CAP = 1500    # profile text cap for the same reason


def _capped_eligibility(text: str | None) -> tuple[str, bool]:
    """Cap eligibility text for the model's per-minute token budget; report truncation."""
    full = text or ""
    if len(full) > ELIGIBILITY_CHAR_CAP:
        return full[:ELIGIBILITY_CHAR_CAP], True
    return full, False


def _rate_limit_cooldown_active() -> bool:
    return time.time() < st.session_state.get("explain_cooldown_until", 0.0)


def _handle_rate_limit(exc: Exception) -> bool:
    """Detect Groq 413 / TPM errors; start the cooldown and report True when handled."""
    msg = str(exc).lower()
    if "413" in msg or "request too large" in msg or "tokens per minute" in msg:
        st.session_state["explain_cooldown_until"] = (
            time.time() + RATE_LIMIT_COOLDOWN_SECONDS
        )
        return True
    return False


@st.fragment(run_every="1s")
def _cooldown_fragment() -> None:
    """Live countdown warning while the rate-limit cooldown runs (owner spec Dec 16).

    A fragment re-runs itself every second without a full app rerun, so the number
    ticks down in place; when it reaches zero the key is dropped and the notice clears.
    """
    remaining = st.session_state.get("explain_cooldown_until", 0.0) - time.time()
    if remaining <= 0:
        st.session_state.pop("explain_cooldown_until", None)
        return
    secs = int(math.ceil(remaining))
    st.warning(
        f"Unable to process your request due to too many requests per minute. "
        f"Please wait {secs} seconds..."
    )


def _explain_kept_trial(kept_entry: dict, profile: dict, confirmed: set[str]) -> None:
    """Label + explain one kept trial on demand (network; disclosed as model output)."""
    try:
        conn = sqlite3.connect(STORE_PATH)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT nct_id, title, eligibility_text FROM trials WHERE nct_id=?",
            (kept_entry["nct_id"],),
        ).fetchone()
        if row is None:
            st.error(
                f"{kept_entry['nct_id']} not found in the local trial store - "
                "re-harvest with scripts/harvest.py first."
            )
            return
        row = dict(row)
        capped_text, was_capped = _capped_eligibility(row.get("eligibility_text"))
        if was_capped:
            row["eligibility_text"] = capped_text
            st.caption(
                f"Note: eligibility text truncated to {ELIGIBILITY_CHAR_CAP} characters for "
                "the model's per-minute token budget; verdicts cover the visible portion only."
            )

        settings = _chat_settings()

        client = _guarded_chat_client(settings)

        with st.spinner("Labeling criteria from the trial's eligibility text..."):
            findings = label_trial(row, profile, client, confirmed_facts=confirmed)
        summary = summarize_findings(findings)
        # keep the explain call inside Groq's per-minute token budget: compact finding
        # reasons and profile text (disclosed below); verdict display keeps full text.
        compact_findings = [
            dataclasses.replace(fd, reason=fd.reason[:EXPLAIN_REASON_CHAR_CAP])
            for fd in findings
        ]
        profile_text = rank.profile_text(profile)
        profile_capped = len(profile_text) > EXPLAIN_PROFILE_CHAR_CAP
        if profile_capped:
            profile_text = profile_text[:EXPLAIN_PROFILE_CHAR_CAP]
        if was_capped or profile_capped:
            st.caption(
                "Note: parts of the trial text / profile were shortened to fit the model's "
                "per-minute token budget; verdicts cover the visible portion only."
            )

        with st.spinner("Writing the plain-language explanation..."):
            explanation = explain_match(
                row["title"], compact_findings, profile_text, client
            )

        st.markdown(explanation.text)
        r = explanation.readability
        st.caption(
            f"Verdicts: met={summary['met']} not_met={summary['not_met']} "
            f"uncertain={summary['uncertain']} · measured reading grade {r.grade} "
            f"(target band 6-8, in_band={explanation.in_band}) · model-generated from the "
            "trial's stored eligibility text - synthetic demonstration only."
        )
        # owner spec (Dec 16): verdict boxes per criterion - green checkbox (met),
        # yellow question mark (uncertain), red mark (not_met); shown directly, not
        # hidden behind an expander, because this is the patient-facing reading.
        theme.render_verdict_findings(
            [(fd.status, fd.criterion_id[:90], fd.reason[:120]) for fd in findings]
        )
    except Exception as exc:
        if _handle_rate_limit(exc):
            _cooldown_fragment()   # owner spec: warn + countdown, never a raw stack trace
        else:
            st.error(f"Explanation failed: {exc}")



def _answer_general_question(question: str) -> None:
    """Education-mode answer (owner decision Dec 16): provenance badge always shown.

    Scope refusals and guard violations surface as honest notices, never raw stack traces;
    the measured reading grade is disclosed like every other model-output surface here.
    """
    try:
        settings = _chat_settings()

        client = _guarded_chat_client(settings)

        with st.spinner("Explaining the concept in plain language..."):
            answer, measure = qa.answer_general_question(question, client)
        st.markdown(answer)
        st.caption(
            f"{qa.GENERAL_MODE_DISCLOSURE} Measured reading grade {measure.grade} "
            "(target band 6-8)."
        )
    except qa.EducationScopeError as exc:
        st.info(str(exc))  # honest refusal - part of the design, not a failure
    except Exception as exc:
        st.error(f"Question failed: {exc}")


def _answer_patient_question(kept: list[dict], question: str, profile: dict) -> None:
    """Gate-first Q&A through qa.answer_question; refusals are shown honestly."""
    try:
        conn = sqlite3.connect(STORE_PATH)
        conn.row_factory = sqlite3.Row
        kept_trials = []
        for k in kept:
            row = conn.execute(
                "SELECT nct_id, title, eligibility_text FROM trials WHERE nct_id=?",
                (k["nct_id"],),
            ).fetchone()
            if row is None:
                st.error(
                    f"{k['nct_id']} not found in the local trial store - re-harvest first."
                )
                return
            kept_trials.append(
                qa.KeptTrial(row["nct_id"], row["title"], row["eligibility_text"] or "")
            )
        settings = _chat_settings()

        client = _guarded_chat_client(settings)

        with st.spinner("Answering from the kept trials only..."):
            answer = qa.answer_question(
                kept_trials, question, rank.profile_text(profile), client
            )
        st.markdown(answer)
        st.caption(
            "Answered by the model from the kept trials' text and your profile only; "
            "citations refer to those sources. Not medical advice."
        )
    except qa.KeepGateError as exc:
        st.info(str(exc))  # honest refusal - part of the design, not a failure
    except Exception as exc:
        st.error(f"Question failed: {exc}")


if __name__ == "__main__":
    main()

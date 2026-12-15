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

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    # streamlit run executes this file directly; make the src layout importable even
    # when the package is not installed into the running interpreter.
    sys.path.insert(0, str(REPO / "src"))

import streamlit as st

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


def _load_vignettes() -> dict[str, tuple[Path, dict]]:
    vignettes: dict[str, tuple[Path, dict]] = {}
    for path in sorted(VIGNETTE_DIR.glob("C2H-*.json")):
        data = json.loads(path.read_text())
        vignettes[data.get("vignette_id", path.stem)] = (path, data)
    return vignettes


def _config_problems() -> list[str]:
    """Probe every external dependency up front; report visibly, never silently."""
    problems: list[str] = []
    try:
        _embedder()
    except Exception as exc:  # EmbeddingNotConfigured or anything else from config
        problems.append(f"embeddings unavailable - {exc}")
    try:
        _chat_settings()
    except Exception as exc:
        problems.append(f"criterion labeling unavailable - {exc}")
    if not STORE_PATH.exists():
        problems.append("trial store missing - run scripts/harvest.py first")
    return problems


def main() -> None:
    st.set_page_config(
        page_title="closer2home - clinician view", page_icon="🏥", layout="wide"
    )
    st.title("closer2home — clinician view")
    st.caption(
        "Phase 5 demonstration on synthetic data. Prescreening aid only — not medical "
        "advice, not an eligibility determination."
    )

    vignettes = _load_vignettes()
    if not vignettes:
        st.error("No vignettes found in data/vignettes/ — nothing to demonstrate.")
        return

    # ---------------- view + profile source ----------------
    view = st.sidebar.radio("View", ["Clinician", "Patient"], key="view_select")
    source = st.sidebar.radio(
        "Profile source", ["Preset vignette", "Custom note"], key="source_select"
    )

    # keeps belong to one source; switching sources clears them and their widget states
    if st.session_state.get("kept_for") != source:
        for key in [k for k in list(st.session_state) if k.startswith("keep_")]:
            del st.session_state[key]
        st.session_state["kept_trials"] = []
        st.session_state["kept_for"] = source

    anchors: dict[str, dict] = {}
    profile: dict | None = None
    profile_source_label = ""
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
        _render_patient_view(profile)
        return

    problems = _config_problems()
    center = geo.resolve_town_coords(
        profile.get("location_city"), profile.get("location_state")
    )
    if center is None:
        city, state = profile.get("location_city"), profile.get("location_state")
        if not city or not state:
            problems.append(
                "distance search unavailable - the profile states no location (city/state)"
            )
        else:
            problems.append(
                f"distance search unavailable - {city!r}, {state} is not in the coordinate "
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
    st.dataframe(rows, width="stretch", hide_index=True)

    st.markdown(
        "**Clinician confirmation** — v1 verdicts consume confirmations only for the "
        "numeric-evidence fields (age, performance_status); confirming other fields records "
        "the clinician's review without changing current verdicts."
    )
    confirmed: set[str] = set()
    cols = st.columns(4)
    for i, field in enumerate(sorted(stated)):
        with cols[i % 4]:
            if st.checkbox(field, key=f"confirm_{field}"):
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
        )

    _render_analysis()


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

            def client(prompt: str) -> str:
                return llm.chat(settings, [{"role": "user", "content": prompt}])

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
            st.error(
                f"Anchor trial(s) {missing_anchors} not in the local store — "
                "re-harvest with scripts/harvest.py before ranking."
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

        def chat_client(prompt: str) -> str:
            return llm.chat(chat_settings, [{"role": "user", "content": prompt}])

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

        # a fresh ranking run starts with a fresh selection (predictable demo state)
        for key in [k for k in list(st.session_state) if k.startswith("keep_")]:
            del st.session_state[key]
        st.session_state["kept_trials"] = []
        st.session_state["last_analysis"] = {
            "ranked": [
                {
                    "nct_id": rt.nct_id,
                    "title": rt.title,
                    "similarity": rt.similarity,
                    "nearest_miles": (
                        round(d) if (d := rank.nearest_site_distance(by_id[rt.nct_id], lat, lon)) is not None else None
                    ),
                }
                for rt in ranked
            ],
            "radius_miles": radius_miles,
            "center_label": f"{profile.get('location_city')}, {profile.get('location_state')}",
            "anchors": anchors,
            "labeled": labeled,
            "confirmed": sorted(confirmed),
            "source_label": source_label,
            "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    except Exception as exc:  # fail loud and visible - no silent degradation
        st.exception(exc)


def _render_analysis() -> None:
    """Render the persisted analysis (if any): ranking, selection workflow, verdicts."""
    analysis = st.session_state.get("last_analysis")
    if not analysis:
        return
    ranked = analysis["ranked"]
    anchors = analysis["anchors"]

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
            "answer_key_expectation": anchor_info.get("expected_status", "—"),
        })
    st.dataframe(display, width="stretch", hide_index=True)

    # ---------------- selection workflow (owner direction: keep up to three) ----------
    st.subheader(f"Select trials to keep (up to {MAX_KEPT})")
    st.caption(
        "Selections reset on each new ranking run. The patient view will show these keeps, "
        "or an honest no-match message."
    )
    kept = st.session_state.setdefault("kept_trials", [])
    kept_ids = {k["nct_id"] for k in kept}
    at_cap = len(kept) >= MAX_KEPT

    selectable = ranked[:_SELECT_ROWS]
    if not selectable:
        st.caption("(no candidates to select)")
    for rt in selectable:
        already = rt["nct_id"] in kept_ids
        disabled = (not already) and at_cap
        cbox, ctext = st.columns([1, 12])
        with cbox:
            checked = st.checkbox(
                "keep", value=already, key=f"keep_{rt['nct_id']}",
                disabled=disabled, label_visibility="collapsed",
            )
        with ctext:
            expectation = (anchors.get(rt["nct_id"]) or {}).get("expected_status", "—")
            suffix = f" · answer key: {expectation}" if expectation != "—" else ""
            st.markdown(
                f"**{rt['nct_id']}** · similarity {rt['similarity']:.4f} · "
                f"{rt['title'][:70]}{suffix}"
            )
        if already and not checked:
            # unchecking is the only removal path - no separate button, so widget state
            # and the kept list can never desynchronize
            st.session_state["kept_trials"] = [
                k for k in kept if k["nct_id"] != rt["nct_id"]
            ]
            kept = st.session_state["kept_trials"]
            kept_ids = {k["nct_id"] for k in kept}
        elif checked and not already and len(kept) < MAX_KEPT:
            kept.append({"nct_id": rt["nct_id"], "title": rt["title"]})

    current_kept = st.session_state.get("kept_trials", [])
    st.markdown(f"**Kept trials ({len(current_kept)}/{MAX_KEPT})**")
    if not current_kept:
        st.caption("(none selected yet - check up to three rows above)")
    else:
        for k in current_kept:
            st.markdown(f"- {k['nct_id']} · {k['title'][:70]}")

    # ---------------- criterion labels (persisted) ----------------
    st.subheader("Criterion labels")
    if not analysis["labeled"]:
        st.caption("(no criteria extracted / no eligibility text)")
    for item in analysis["labeled"]:
        st.markdown(
            f"**{item['nct_id']}** · similarity {item['similarity']:.4f} · "
            f"{item['title'][:80]}{item['marker']}"
        )
        if not item["findings"]:
            st.caption("(no criteria extracted / no eligibility text)")
            continue
        verdict_rows = [
            {"verdict": fd["status"], "criterion": fd["criterion_id"][:90], "reason": fd["reason"][:120]}
            for fd in item["findings"]
        ]
        st.dataframe(verdict_rows, width="stretch", hide_index=True)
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
        + " · v1 limits: numeric evidence only for age/performance_status; keyword "
          "corroboration is conservative by design; extraction granularity varies "
          "run-to-run at temperature 0."
    )


def _patient_config_problems() -> list[str]:
    """The patient view needs the chat model and the store - not embeddings."""
    problems: list[str] = []
    try:
        _chat_settings()
    except Exception as exc:
        problems.append(f"answers/explanations unavailable - {exc}")
    if not STORE_PATH.exists():
        problems.append("trial store missing - run scripts/harvest.py first")
    return problems


def _render_patient_view(profile: dict) -> None:
    """Patient side of the same session (owner P4 direction): kept trials or an honest
    empty state, on-demand plain-language explanations, and gated typed/spoken questions.

    Distance search shipped December 15 per owner spec: profile town center from geo.py,
    selectable radius up to 2000 miles, straight-line measurement to each trial's nearest
    coordinate-bearing site (rank.py/store.py, tested since Phase 3a).
    """
    st.subheader("Patient view — synthetic demonstration")
    kept = st.session_state.get("kept_trials", [])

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
    confirmed = {f for f in stated if st.session_state.get(f"confirm_{f}")}
    st.caption(
        "Verdicts use this session's clinician confirmations: "
        + (
            ", ".join(sorted(confirmed))
            if confirmed
            else "none (strict mode - numeric verdicts stay uncertain)"
        )
    )

    for k in kept:
        nct_id, title = k["nct_id"], k["title"]
        st.markdown(f"### {nct_id} · {title[:90]}")
        if st.button(
            f"Explain this trial ({nct_id})", key=f"explain_{nct_id}", disabled=not ready
        ):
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

    if st.button(
        "Ask about kept trials", type="primary",
        disabled=not (ready and bool((question or "").strip())), key="ask_btn",
    ):
        _answer_patient_question(kept, question, profile)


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

        settings = _chat_settings()

        def client(prompt: str) -> str:
            return llm.chat(settings, [{"role": "user", "content": prompt}])

        with st.spinner("Labeling criteria from the trial's eligibility text..."):
            findings = label_trial(row, profile, client, confirmed_facts=confirmed)
        summary = summarize_findings(findings)
        with st.spinner("Writing the plain-language explanation..."):
            explanation = explain_match(
                row["title"], findings, rank.profile_text(profile), client
            )

        st.markdown(explanation.text)
        r = explanation.readability
        st.caption(
            f"Verdicts: met={summary['met']} not_met={summary['not_met']} "
            f"uncertain={summary['uncertain']} · measured reading grade {r.grade} "
            f"(target band 6-8, in_band={explanation.in_band}) · model-generated from the "
            "trial's stored eligibility text - synthetic demonstration only."
        )
        with st.expander("Why these verdicts"):
            verdict_rows = [
                {"verdict": fd.status, "criterion": fd.criterion_id[:90], "reason": fd.reason[:120]}
                for fd in findings
            ]
            st.dataframe(verdict_rows, width="stretch", hide_index=True)
    except Exception as exc:
        st.error(f"Explanation failed: {exc}")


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

        def client(prompt: str) -> str:
            return llm.chat(settings, [{"role": "user", "content": prompt}])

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

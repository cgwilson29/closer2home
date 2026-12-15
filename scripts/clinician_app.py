#!/usr/bin/env python3
"""closer2home clinician view (Phase 3c): rank + label trials for one vignette profile,
with explicit clinician confirmation driving kernel verdicts.

Launch:
    uv run streamlit run scripts/clinician_app.py

Design notes - the honesty discipline carried into the UI:
  - Nothing is confirmed by default; the checkbox panel IS the confirmed_facts driver.
    v1 verdicts currently consume confirmations only for numeric-evidence fields
    (age, performance_status); the panel says so instead of implying more.
  - The vignette's answer-key expectation (anchor expected_status) is shown next to the
    live ranking result, never hidden behind it.
  - Configuration failures disable the run path with a visible reason; there is no
    silent fallback and no key material is ever displayed.
  - Synthetic data only: draft vignettes from data/vignettes/ plus the local trial
    store. This is a prescreening demonstration, not medical advice or an eligibility
    determination.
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

from closer2home import embeddings, llm, rank, store
from closer2home.labeling import label_trial, stated_fields, summarize_findings
from closer2home.schema import PROFILE_FIELDS

VIGNETTE_DIR = REPO / "data" / "vignettes"
STORE_PATH = REPO / "data" / "store" / "trials.sqlite"


@st.cache_resource(show_spinner=False)
def _embedder() -> embeddings.GeminiEmbedder:
    return embeddings.GeminiEmbedder(env_file=REPO / ".env")


@st.cache_resource(show_spinner=False)
def _chat_settings() -> llm.LlmSettings:
    return llm.load_settings(env_file=REPO / ".env")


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
        "Phase 3c demonstration on synthetic draft vignettes. Prescreening aid only — "
        "not medical advice, not an eligibility determination."
    )

    vignettes = _load_vignettes()
    if not vignettes:
        st.error("No vignettes found in data/vignettes/ — nothing to demonstrate.")
        return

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

    profile: dict = data["gold_profile"]
    anchors: dict[str, dict] = {
        a.get("nct_id"): a for a in data.get("anchor_trials", []) if a.get("nct_id")
    }

    problems = _config_problems()
    for problem in problems:
        st.error(problem)

    # ---------------- profile + explicit confirmation panel ----------------
    st.subheader(f"Patient profile — {vid}")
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
    st.dataframe(rows, use_container_width=True, hide_index=True)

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
    c1, c2 = st.columns(2)
    with c1:
        max_candidates = int(st.number_input("Max diagnosis-matched candidates", 5, 200, 25, key="max_cand"))
    with c2:
        top_k = int(st.number_input("Trials to label criteria for (top-K)", 1, 10, 3, key="top_k"))

    if st.button(
        "Rank + label trials", type="primary", disabled=bool(problems), key="run_btn"
    ):
        _run_analysis(profile, anchors, max_candidates, top_k, confirmed)


def _run_analysis(
    profile: dict, anchors: dict[str, dict], max_candidates: int, top_k: int,
    confirmed: set[str],
) -> None:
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

        diagnosis = str(profile.get("cancer_type") or "")
        matched = [r for r in rows if diagnosis and store.matches_diagnosis(r, diagnosis)]
        candidates = matched[:max_candidates]
        if not any(c["nct_id"] in anchors for c in candidates):
            # keep the vignette's anchor visible so expectation-vs-live is never hidden
            first_anchor = next(iter(sorted(anchors)))
            candidates.append(by_id[first_anchor])

        st.subheader("Ranking (Gemini embeddings)")
        with st.spinner(f"Embedding profile + {len(candidates)} candidate trials..."):
            ranked = rank.rank_trials(profile, candidates, _embedder())

        display = []
        for position, rt in enumerate(ranked, 1):
            anchor_info = anchors.get(rt.nct_id) or {}
            display.append({
                "rank": position,
                "nct_id": rt.nct_id,
                "title": rt.title[:70],
                "similarity": round(rt.similarity, 4),
                "answer_key_expectation": anchor_info.get("expected_status", "—"),
            })
        st.dataframe(display, use_container_width=True, hide_index=True)

        chat_settings = _chat_settings()

        def chat_client(prompt: str) -> str:
            return llm.chat(chat_settings, [{"role": "user", "content": prompt}])

        st.subheader(f"Criterion labels (top-{top_k}, Groq {chat_settings.model})")
        for rt in ranked[:top_k]:
            row = by_id[rt.nct_id]
            marker = "  ← vignette anchor" if rt.nct_id in anchors else ""
            st.markdown(
                f"**{rt.nct_id}** · similarity {rt.similarity:.4f} · {rt.title[:80]}{marker}"
            )
            with st.spinner("Extracting + labeling criteria..."):
                findings = label_trial(row, profile, chat_client, confirmed_facts=confirmed)
            if not findings:
                st.caption("(no criteria extracted / no eligibility text)")
                continue
            verdict_rows = [
                {
                    "verdict": f.status,
                    "criterion": f.criterion_id[:90],
                    "reason": f.reason[:120],
                }
                for f in findings
            ]
            st.dataframe(verdict_rows, use_container_width=True, hide_index=True)
            summary = summarize_findings(findings)
            st.caption(
                f"summary: met={summary['met']} not_met={summary['not_met']} "
                f"uncertain={summary['uncertain']} total={summary['total']}"
            )

        st.caption(
            f"run_at {datetime.now(timezone.utc).isoformat(timespec='seconds')} · "
            + (
                f"confirmation mode: explicit clinician confirmations ({', '.join(sorted(confirmed))})"
                if confirmed
                else "confirmation mode: STRICT (nothing confirmed)"
            )
            + " · v1 limits: numeric evidence only for age/performance_status; keyword "
              "corroboration is conservative by design; extraction granularity varies "
              "run-to-run at temperature 0."
        )
    except Exception as exc:  # fail loud and visible - no silent degradation
        st.exception(exc)


if __name__ == "__main__":
    main()

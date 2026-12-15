#!/usr/bin/env python3
"""Live smoke (Phase 4): plain-language explanation + keep-gated Q&A on one vignette.

Usage:
    uv run python scripts/explain_qa_smoke.py [--vignette C2H-01]

Demonstrates the hard rules live:
  - explain.py: F-K band 6-8 measurement with honest flagging (downward-only rewrite loop)
  - qa.py: the keep gate refusing before a keep, then a cited answer after one-to-three keeps

The "keep" in this smoke is SIMULATED for demonstration; in the product it is a clinician
action. Gold-profile fields are treated as confirmed for labeling so the explanation has
verdicts to explain (disclosed below). No keys are ever printed.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from closer2home import llm, rank
from closer2home.explain import TARGET_GRADE_MAX, TARGET_GRADE_MIN, explain_match
from closer2home.labeling import label_trial, stated_fields, summarize_findings
from closer2home.qa import (
    KeepGateError,
    KeptTrial,
    answer_question,
    contains_eligibility_claim,
)

REPO = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live explanation + keep-gated Q&A smoke.")
    parser.add_argument("--vignette", default="C2H-01")
    args = parser.parse_args(argv)

    data = json.loads((REPO / "data" / "vignettes" / f"{args.vignette}.json").read_text())
    profile = data["gold_profile"]
    anchor_id = data["anchor_trials"][0]["nct_id"]

    conn = sqlite3.connect(REPO / "data" / "store" / "trials.sqlite")
    conn.row_factory = sqlite3.Row
    row = dict(conn.execute(
        "SELECT nct_id, title, condition, eligibility_text FROM trials WHERE nct_id=?",
        (anchor_id,),
    ).fetchone())

    chat_settings = llm.load_settings(env_file=REPO / ".env")

    def chat_client(prompt: str) -> str:
        return llm.chat(chat_settings, [{"role": "user", "content": prompt}])

    print("=== closer2home Phase 4 smoke: explain + keep-gated Q&A ===")
    print(f"vignette: {args.vignette} (status: {data.get('status', 'unknown')}) | anchor: {anchor_id}")
    print(f"labeling/answering model: groq/{chat_settings.model}")
    print("disclosure: gold-profile fields treated as clinician-confirmed for labeling;")
    print("            the trial 'keep' below is SIMULATED for this smoke.")

    # --- label the anchor's criteria (same pattern as rank_label_smoke) ---
    findings = label_trial(row, profile, chat_client, confirmed_facts=stated_fields(profile))
    summary = summarize_findings(findings)
    print(f"\nanchor criteria: {summary}")

    # --- explain.py: plain-language explanation with measured readability ---
    explanation = explain_match(row["title"], findings, rank.profile_text(profile), chat_client)
    r = explanation.readability
    print("\n--- plain-language explanation ---")
    print(explanation.text)
    print(
        f"\nreadability: grade {r.grade} (target band {TARGET_GRADE_MIN:g}-{TARGET_GRADE_MAX:g})"
        f" | in_band={explanation.in_band}"
        f" | rewrites_used={explanation.rewrites_used} | words={r.words} sentences={r.sentences}"
    )

    # --- qa.py: the keep gate refuses before a keep ---
    print("\n--- keep-gated Q&A ---")
    kept = KeptTrial(anchor_id, row["title"], row["eligibility_text"])
    try:
        answer_question([], "What does this trial involve?", rank.profile_text(profile), chat_client)
        print("UNEXPECTED: question answered before a keep!")
        return 1
    except KeepGateError as exc:
        print(f"before keep -> REFUSED as designed: {exc}")

    # --- simulated clinician keep (one of the allowed one-to-three), then one cited question ---
    answer = answer_question(
        [kept],
        "What does this trial involve, and what should I ask my doctor?",
        rank.profile_text(profile),
        chat_client,
    )
    claims = contains_eligibility_claim(answer)
    print(f"\nafter keep -> ANSWER (guards passed: citations present,"
          f" eligibility claims={claims or 'none'}):")
    print(answer)

    print(f"\nrun_at {datetime.now(timezone.utc).isoformat(timespec='seconds')} | no key material printed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

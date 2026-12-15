#!/usr/bin/env python3
"""End-to-end smoke (Phase 3b): rank diagnosis-matched trials and label criteria, live.

Usage:
    uv run python scripts/rank_label_smoke.py [--vignette C2H-01] [--top-k 3]
                                              [--max-candidates 25] [--confirm-stated]

Live calls: Gemini embeddings (ranking) + Groq chat (criteria extraction). No keys are
ever printed. Scope note: this smoke ranks a capped, diagnosis-matched slice of the
local store - full-store ranking with batched embedding and caching is the next increment.

Honesty default: confirmed_facts is EMPTY unless --confirm-stated is passed, so numeric
verdicts stay uncertain ("not confirmed by a clinician"). With --confirm-stated every
stated gold-profile field is treated as clinician-confirmed for this run only - an
assumption the script prints loudly; it is appropriate for gold reference data whose
adjudication status you are tracking, never for unreviewed extractions.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from closer2home import embeddings, llm, rank, store
from closer2home.labeling import label_trial, stated_fields, summarize_findings

REPO = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live rank+label smoke test.")
    parser.add_argument("--vignette", default="C2H-01")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--max-candidates", type=int, default=25)
    parser.add_argument(
        "--confirm-stated", action="store_true",
        help="treat every stated gold-profile field as clinician-confirmed for this run (disclosed)",
    )
    args = parser.parse_args(argv)

    vignette_path = REPO / "data" / "vignettes" / f"{args.vignette}.json"
    data = json.loads(vignette_path.read_text())
    profile = data["gold_profile"]
    anchor_id = data["anchor_trials"][0]["nct_id"]

    # --- local store candidates (diagnosis-matched, capped; anchor always included) ---
    conn = sqlite3.connect(REPO / "data" / "store" / "trials.sqlite")
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT nct_id, title, condition, eligibility_text FROM trials")]
    by_id = {r["nct_id"]: r for r in rows}
    if anchor_id not in by_id:
        print(f"anchor {anchor_id} not in local store - re-harvest first", file=sys.stderr)
        return 1
    diagnosis = profile.get("cancer_type") or ""
    matched = [r for r in rows if diagnosis and store.matches_diagnosis(r, diagnosis)]
    candidates = matched[: args.max_candidates]
    if not any(c["nct_id"] == anchor_id for c in candidates):
        candidates.append(by_id[anchor_id])

    # --- live ranking (Gemini embeddings) ---
    embedder = embeddings.GeminiEmbedder(env_file=REPO / ".env")
    ranked = rank.rank_trials(profile, candidates, embedder)
    top = ranked[: args.top_k]

    # --- live criterion labeling (Groq chat) ---
    chat_settings = llm.load_settings(env_file=REPO / ".env")

    def chat_client(prompt: str) -> str:
        return llm.chat(chat_settings, [{"role": "user", "content": prompt}])

    confirmed = stated_fields(profile) if args.confirm_stated else frozenset()

    print("=== closer2home rank+label smoke ===")
    print(f"vignette: {args.vignette} | profile: gold (status: {data.get('status', 'unknown')})")
    print(f"embeddings: gemini-embedding-001 | chat labeling: groq/{chat_settings.model}")
    print(f"run_at: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    if args.confirm_stated:
        print("confirmation mode: --confirm-stated -> stated gold fields treated as "
              "clinician-confirmed FOR THIS RUN ONLY (disclosed assumption)")
    else:
        print("confirmation mode: STRICT (no fields confirmed; numeric verdicts stay uncertain by design)")
    print(f"candidates: {len(candidates)} of {len(matched)} '{diagnosis}'-matched trials "
          f"(anchor included); ranked top-{args.top_k}")

    for position, rt in enumerate(top, 1):
        row = by_id[rt.nct_id]
        marker = "  <-- vignette anchor" if rt.nct_id == anchor_id else ""
        print(f"\n#{position} {rt.nct_id} | similarity {rt.similarity:.4f} | {rt.title[:70]}{marker}")
        findings = label_trial(row, profile, chat_client, confirmed_facts=confirmed)
        if not findings:
            print("    (no criteria extracted / no eligibility text)")
        for f in findings:
            print(f"    [{f.status:>9}] {f.criterion_id[:60]} - {f.reason[:80]}")
        print(f"    summary: {summarize_findings(findings)}")

    anchor_rank = next((i for i, rt in enumerate(ranked, 1) if rt.nct_id == anchor_id), None)
    print(f"\nanchor {anchor_id} rank among candidates: {anchor_rank}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

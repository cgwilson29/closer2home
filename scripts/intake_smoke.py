#!/usr/bin/env python3
"""First live numbers: run intake extraction on one vignette and score it.

Usage:
    uv run python scripts/intake_smoke.py [--vignette C2H-01] [--provider groq]

Reads the key from .env / environment (never printed), calls the configured public
model API, parses the profile, and scores every field against the gold answer key.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from closer2home import evaluate, intake, llm

REPO = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live intake extraction smoke test.")
    parser.add_argument("--vignette", default="C2H-01")
    parser.add_argument("--provider", default=None, choices=sorted(llm.PROVIDERS))
    args = parser.parse_args(argv)

    vignette_path = REPO / "data" / "vignettes" / f"{args.vignette}.json"
    data = json.loads(vignette_path.read_text())
    gold = data["gold_profile"]

    settings = llm.load_settings(provider=args.provider, env_file=REPO / ".env")
    print(f"provider: {settings.provider} | model: {settings.model}")

    prompt = intake.build_prompt(data["input_text"])
    raw = llm.chat(settings, [{"role": "user", "content": prompt}])
    extracted = intake.parse_extraction(raw)

    verdicts = evaluate.score_extraction(gold, extracted)
    summary = evaluate.summarize(verdicts)
    print(f"\n{args.vignette}: live extraction vs gold profile")
    for v in sorted(verdicts, key=lambda x: (x.status in ("correct", "correct_blank"), x.field)):
        mark = "+" if v.status in ("correct", "correct_blank") else "!"
        line = f"  [{mark}] {v.field}: {v.status}"
        if v.detail:
            line += f" ({v.detail})"
        print(line)
    print(f"\nsummary: {json.dumps(summary, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

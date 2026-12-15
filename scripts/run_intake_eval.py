#!/usr/bin/env python3
"""Full-set intake evaluation: every vignette through the live model, scored against gold.

Usage:
    uv run python scripts/run_intake_eval.py [--provider groq] [--out eval_results/]

Writes one JSON artifact per run (provenance: provider, model, UTC date, git commit) and
prints a per-vignette table plus totals. Numbers exist only because this script ran;
nothing here is estimated or carried over from earlier runs.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from closer2home import evaluate, intake, llm

REPO = Path(__file__).resolve().parents[1]


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO, capture_output=True, text=True, timeout=10,
        )
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Full-set live intake evaluation.")
    parser.add_argument("--provider", default=None, choices=sorted(llm.PROVIDERS))
    parser.add_argument("--out", default=str(REPO / "eval_results"))
    args = parser.parse_args(argv)

    settings = llm.load_settings(provider=args.provider, env_file=REPO / ".env")
    vignettes = sorted((REPO / "data" / "vignettes").glob("C2H-*.json"))
    if not vignettes:
        print("no vignettes found", file=sys.stderr)
        return 1

    print(f"provider: {settings.provider} | model: {settings.model} | commit: {git_commit()}")
    results = []
    totals_checked = totals_correct = 0
    for path in vignettes:
        data = json.loads(path.read_text())
        vid = data["vignette_id"]
        try:
            raw = llm.chat(
                settings, [{"role": "user", "content": intake.build_prompt(data["input_text"])}]
            )
            extracted = intake.parse_extraction(raw)
            error = None
        except (llm.LlmError, ValueError) as exc:
            extracted, error = {}, str(exc)

        if error:
            results.append({"vignette_id": vid, "error": error})
            print(f"  {vid}: ERROR {error[:110]}")
            continue

        verdicts = evaluate.score_extraction(data["gold_profile"], extracted)
        summary = evaluate.summarize(verdicts)
        results.append({
            "vignette_id": vid,
            "summary": summary,
            "verdicts": [{"field": v.field, "status": v.status, "detail": v.detail} for v in verdicts],
            "extracted_profile": extracted,
        })
        totals_checked += summary["checked"]
        totals_correct += summary["correct"]
        print(
            f"  {vid}: correct {summary['correct']}/{summary['checked']} ({summary['pct_correct']}%)"
            f" | wrong {summary['wrong']} missed {summary['missed']}"
            f" added_unstated {summary['added_unstated']} invented {summary['invented']}"
        )

    overall_pct = (
        round(100.0 * totals_correct / totals_checked, 1) if totals_checked else None
    )
    artifact = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": settings.provider,
        "model": settings.model,
        "git_commit": git_commit(),
        "vignettes_run": len(results),
        "overall": {"checked": totals_checked, "correct": totals_correct, "pct_correct": overall_pct},
        "results": results,
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = out_dir / f"intake-eval-{stamp}-{settings.provider}.json"
    out_path.write_text(json.dumps(artifact, indent=2) + "\n")

    print(f"\nOVERALL: {totals_correct}/{totals_checked} field checks correct ({overall_pct}%)"
          f" across {len(results)} vignettes")
    print(f"artifact: {out_path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

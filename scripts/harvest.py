#!/usr/bin/env python3
"""Harvest recruiting U.S. cancer trials from ClinicalTrials.gov into a local store.

Usage:
    uv run python scripts/harvest.py --db data/store/trials.sqlite [--limit 500]
                                     [--query-term cancer]

The database is a local artifact and is never committed (see .gitignore).
Every record is stamped with its retrieval date; re-running upserts by NCT id.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from closer2home import harvest, store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Harvest CT.gov trials into a local SQLite store.")
    parser.add_argument("--db", default="data/store/trials.sqlite", help="SQLite store path")
    parser.add_argument("--limit", type=int, default=None, help="stop after N stored studies")
    parser.add_argument("--query-term", default="cancer", help='API "query.term" (default: cancer)')
    args = parser.parse_args(argv)

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = store.connect(str(db_path))
    summary = harvest.harvest(conn, query={"query.term": args.query_term}, max_studies=args.limit)

    print(f"store         : {db_path}")
    print(f"retrieved_on  : {summary['retrieved_on']} (UTC)")
    print(f"pages fetched : {summary['pages']}")
    print(f"studies seen  : {summary['fetched']}")
    print(f"studies stored: {summary['stored']}")
    print(f"skipped (no US site): {summary['skipped_non_us']}")
    print(f"complete walk : {summary['complete']}")
    print(f"store total   : {store.trial_count(conn)} trials")

    for trial in store.search_trials(conn, limit=3):
        site = trial.get("nearest_site")
        where = f"{site['city']}, {site['state']}" if site else "no coordinates"
        print(f"  - {trial['nct_id']} | {trial['title'][:60]} | {where}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

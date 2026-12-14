"""SQLite trial store for closer2home: schema, idempotent upserts, honest queries.

Two documented honesty rules live here too:

* Distances are straight-line (haversine) miles from a center point to the
  nearest coordinate-bearing site of a trial. They are never presented as
  driving distance.
* Diagnosis matching is token-based against title and condition text. It can
  miss tumor-agnostic or biomarker-defined trials ("solid tumors") and common
  abbreviations; closing that gap is Phase 3 ranking work, not something to
  paper over here.

Filtering happens in Python over the stored rows: at portfolio scale this is
fast, obvious, and easy to test. A production deployment would push filters
into SQL with indexes.
"""

from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS trials (
    nct_id           TEXT PRIMARY KEY,
    title            TEXT NOT NULL DEFAULT '',
    condition        TEXT NOT NULL DEFAULT '',
    brief_summary    TEXT NOT NULL DEFAULT '',
    overall_status   TEXT NOT NULL DEFAULT '',
    phase            TEXT,
    eligibility_text TEXT NOT NULL DEFAULT '',
    retrieved_on     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sites (
    site_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    nct_id   TEXT NOT NULL REFERENCES trials(nct_id),
    facility TEXT,
    city     TEXT,
    state    TEXT,
    country  TEXT,
    status   TEXT,
    lat      REAL,
    lon      REAL
);
CREATE INDEX IF NOT EXISTS idx_sites_nct ON sites(nct_id);
"""

_EARTH_RADIUS_MILES = 3958.7611


def connect(path: str = ":memory:") -> sqlite3.Connection:
    """Open (and create if needed) a store connection with the schema applied."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _now_stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def upsert_trial(conn: sqlite3.Connection, trial: dict) -> None:
    """Insert or replace one trial keyed on nct_id; sites are replaced wholesale.

    Idempotent by design so an interrupted harvest can simply be re-run.
    retrieved_on is stamped with the current UTC time when not supplied.
    """
    conn.execute(
        """
        INSERT INTO trials (nct_id, title, condition, brief_summary, overall_status,
                            phase, eligibility_text, retrieved_on)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(nct_id) DO UPDATE SET
            title=excluded.title,
            condition=excluded.condition,
            brief_summary=excluded.brief_summary,
            overall_status=excluded.overall_status,
            phase=excluded.phase,
            eligibility_text=excluded.eligibility_text,
            retrieved_on=excluded.retrieved_on
        """,
        (
            trial["nct_id"],
            trial.get("title") or "",
            trial.get("condition") or "",
            trial.get("brief_summary") or "",
            trial.get("overall_status") or "",
            trial.get("phase"),
            trial.get("eligibility_text") or "",
            trial.get("retrieved_on") or _now_stamp(),
        ),
    )
    conn.execute("DELETE FROM sites WHERE nct_id = ?", (trial["nct_id"],))
    for site in trial.get("sites") or []:
        conn.execute(
            """
            INSERT INTO sites (nct_id, facility, city, state, country, status, lat, lon)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trial["nct_id"],
                site.get("facility"),
                site.get("city"),
                site.get("state"),
                site.get("country"),
                site.get("status"),
                site.get("lat"),
                site.get("lon"),
            ),
        )


def get_trial(conn: sqlite3.Connection, nct_id: str) -> dict | None:
    """One trial with its sites, or None when the id is unknown."""
    row = conn.execute("SELECT * FROM trials WHERE nct_id = ?", (nct_id,)).fetchone()
    if row is None:
        return None
    trial = dict(row)
    trial["sites"] = [
        dict(s)
        for s in conn.execute(
            "SELECT facility, city, state, country, status, lat, lon "
            "FROM sites WHERE nct_id = ? ORDER BY site_id",
            (nct_id,),
        )
    ]
    return trial


def trial_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM trials").fetchone()["n"]


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in miles. Straight line, always."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def nearest_site(
    conn: sqlite3.Connection, nct_id: str, lat: float, lon: float
) -> dict | None:
    """The coordinate-bearing site of a trial closest to (lat, lon), with distance.

    Returns {"facility", "city", "state", "distance_miles"} or None when the
    trial has no usable coordinates.
    """
    best = None
    for row in conn.execute(
        "SELECT facility, city, state, lat, lon FROM sites "
        "WHERE nct_id = ? AND lat IS NOT NULL AND lon IS NOT NULL",
        (nct_id,),
    ):
        d = haversine_miles(lat, lon, row["lat"], row["lon"])
        if best is None or d < best["distance_miles"]:
            best = {
                "facility": row["facility"],
                "city": row["city"],
                "state": row["state"],
                "distance_miles": d,
            }
    return best


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if len(t) >= 3}


def matches_diagnosis(trial: dict, diagnosis: str) -> bool:
    """True when every significant token of the diagnosis appears in the trial's
    title or condition text. Token-based and honest about its limits: abbreviations
    ("NSCLC") and tumor-agnostic trials can be missed by design in v1.
    """
    haystack = _tokens(f"{trial.get('title', '')} {trial.get('condition', '')}")
    wanted = _tokens(diagnosis)
    return bool(wanted) and wanted.issubset(haystack)


def search_trials(
    conn: sqlite3.Connection,
    *,
    diagnosis: str | None = None,
    text: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_miles: float | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict]:
    """Query the store. Returns trial dicts enriched with nearest-site info.

    - diagnosis: token match against title+condition (see matches_diagnosis).
    - text: case-insensitive substring of title or condition (loose fallback).
    - lat/lon + radius_miles: keep trials whose nearest coordinate-bearing site
      is within straight-line miles; when a radius is given, trials without
      coordinates are excluded. Results sort by distance when a center is given.
    """
    if radius_miles is not None and (lat is None or lon is None):
        raise ValueError("radius_miles requires lat and lon")

    rows = [dict(r) for r in conn.execute("SELECT * FROM trials")]
    results = []
    for trial in rows:
        if diagnosis and not matches_diagnosis(trial, diagnosis):
            continue
        if text and text.lower() not in f"{trial['title']} {trial['condition']}".lower():
            continue
        entry = dict(trial)
        distance = None
        site_info = None
        if lat is not None and lon is not None:
            site_info = nearest_site(conn, trial["nct_id"], lat, lon)
            if site_info is not None:
                distance = site_info["distance_miles"]
        if radius_miles is not None and (distance is None or distance > radius_miles):
            continue
        entry["nearest_site"] = site_info
        entry["distance_miles"] = distance
        results.append(entry)

    if lat is not None and lon is not None:
        results.sort(key=lambda t: (t["distance_miles"] is None, t["distance_miles"]))
    else:
        results.sort(key=lambda t: t["nct_id"])
    return results[offset : offset + limit]

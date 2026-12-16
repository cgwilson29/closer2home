"""ClinicalTrials.gov API v2 harvest into the local SQLite store.

Public data only; every record carries its retrieval date. The full store is a
local artifact and is never committed (.gitignore blocks *.sqlite and
data/store/); evaluation runs freeze a snapshot by copying the database file or
re-running against a fixed query.

The HTTP layer is injectable so tests never touch the network:

    harvest(conn, fetch=fake_fetch_page)

Field paths follow the public API v2 response shape (protocolSection.*), the
same contract any CT.gov client must use. Network failures raise; there is no
silent fallback to synthetic data, ever.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Callable

from . import store

API_BASE = "https://clinicaltrials.gov/api/v2/studies"

DEFAULT_QUERY: dict = {
    "query.term": "cancer",
    "filter.overallStatus": "RECRUITING",
    "pageSize": 100,
    "format": "json",
}
# API v2 rejects filter.locationCountry as an unknown parameter (verified live
# December 2026), so the US-site requirement is enforced client-side in harvest().

_US_COUNTRY_VALUES = {"us", "united states"}


def is_us_country(country: str | None) -> bool:
    """True for either country spelling. The live v2 API returns full names
    ("United States"); docs and older clients sometimes use "US". Verified live
    December 14, 2026 against a real response."""
    return (country or "").strip().lower() in _US_COUNTRY_VALUES


def fetch_page(params: dict, timeout: int = 30) -> dict:
    """One page of results from the public API."""
    url = API_BASE + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url, headers={"User-Agent": "closer2home/0.1 (personal portfolio project)"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def parse_study(study: dict, retrieved_on: str) -> dict | None:
    """Flatten one API v2 study into a store row. Returns None when the study
    carries no NCT id (nothing honest to key on)."""
    proto = study.get("protocolSection") or {}
    ident = proto.get("identificationModule") or {}
    nct_id = ident.get("nctId")
    if not nct_id:
        return None

    status_mod = proto.get("statusModule") or {}
    desc_mod = proto.get("descriptionModule") or {}
    elig_mod = proto.get("eligibilityModule") or {}
    conditions_mod = proto.get("conditionsModule") or {}
    design_mod = proto.get("designModule") or {}
    contacts_mod = proto.get("contactsLocationsModule") or {}

    sites = []
    for loc in contacts_mod.get("locations") or []:
        geo = loc.get("geoPoint") or {}
        lat, lon = geo.get("lat"), geo.get("lon")
        sites.append(
            {
                "facility": loc.get("facility"),
                "city": loc.get("city"),
                "state": loc.get("state"),
                "country": loc.get("country"),
                "status": loc.get("status"),
                "lat": float(lat) if lat is not None else None,
                "lon": float(lon) if lon is not None else None,
            }
        )

    phases = design_mod.get("phases") or []
    return {
        "nct_id": nct_id,
        "title": ident.get("briefTitle") or "",
        "condition": "; ".join(conditions_mod.get("conditions") or []),
        "brief_summary": desc_mod.get("briefSummary") or "",
        "overall_status": status_mod.get("overallStatus") or "",
        "phase": ", ".join(phases) if phases else None,
        "eligibility_text": (elig_mod.get("eligibilityCriteria") or "").strip(),
        "retrieved_on": retrieved_on,
        "sites": sites,
    }



def harvest_by_ids(
    conn,
    nct_ids: list[str],
    *,
    fetch: Callable[[dict], dict] = fetch_page,
    retrieved_on: str | None = None,
) -> dict:
    """Upsert specific NCT ids straight from the API (query.id per id).

    Live refreshes cap their walk for cold-start budget; adjudicated vignette anchors must
    never depend on that walk happening to include them, so the app calls this after the
    base harvest. Ids the API does not return are reported in "missing", never swallowed.
    """
    retrieved_on = retrieved_on or datetime.now(timezone.utc).isoformat(timespec="seconds")
    stored = 0
    missing: list[str] = []
    for nid in nct_ids:
        studies = (fetch({"query.id": nid, "pageSize": 1}).get("studies")) or []
        if not studies:
            # some environments/regions answer query.id with an empty list; term search on
            # the NCT id is the documented fallback - keep only an exact-id match so a
            # similar study can never be substituted for the anchor.
            page = (fetch({"query.term": nid, "pageSize": 5}).get("studies")) or []
            studies = [
                st_ for st_ in page
                if ((st_.get("protocolSection") or {}).get("identificationModule") or {})
                .get("nctId") == nid
            ]
        trial = parse_study(studies[0], retrieved_on) if studies else None
        if trial is None:
            missing.append(nid)
            continue
        store.upsert_trial(conn, trial)
        stored += 1
    conn.commit()
    return {"stored": stored, "missing": missing, "retrieved_on": retrieved_on}

def harvest(
    conn,
    *,
    fetch: Callable[[dict], dict] = fetch_page,
    query: dict | None = None,
    max_studies: int | None = None,
    retrieved_on: str | None = None,
    require_us_sites: bool = True,
) -> dict:
    """Page through the API and upsert every study into conn.

    Idempotent by nct_id: an interrupted run can simply be re-run. Trials with no
    US site are skipped (counted as skipped_non_us) unless require_us_sites=False,
    because the API offers no working server-side country filter. Returns a summary
    dict; "complete" is False when max_studies stopped the walk early.
    """
    params = dict(DEFAULT_QUERY)
    if query:
        params.update(query)
    retrieved_on = retrieved_on or datetime.now(timezone.utc).isoformat(timespec="seconds")

    fetched = stored = pages = skipped_non_us = 0
    token = None
    complete = True
    while True:
        page_params = dict(params)
        if token:
            page_params["pageToken"] = token
        data = fetch(page_params)
        pages += 1
        for study in data.get("studies") or []:
            fetched += 1
            trial = parse_study(study, retrieved_on)
            if trial is not None:
                if require_us_sites and not any(
                    is_us_country(s.get("country")) for s in trial["sites"]
                ):
                    skipped_non_us += 1
                    continue
                store.upsert_trial(conn, trial)
                stored += 1
            if max_studies is not None and stored >= max_studies:
                complete = False
                break
        conn.commit()
        if not complete:
            break
        token = data.get("nextPageToken")
        if not token:
            break

    return {
        "fetched": fetched,
        "stored": stored,
        "skipped_non_us": skipped_non_us,
        "pages": pages,
        "retrieved_on": retrieved_on,
        "complete": complete,
    }

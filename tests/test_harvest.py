"""Harvest logic against fake pages — the test suite never touches the network."""

import json
import urllib.parse

from closer2home import harvest, store


def study(nct, title="Lung Cancer Study", city="Gainesville", state="FL",
          lat=29.6516, lon=-82.3248):
    return {
        "protocolSection": {
            "identificationModule": {"nctId": nct, "briefTitle": title},
            "statusModule": {"overallStatus": "RECRUITING"},
            "descriptionModule": {"briefSummary": "A study."},
            "eligibilityModule": {"eligibilityCriteria": "Inclusion: adults 18+."},
            "conditionsModule": {"conditions": ["Non-Small Cell Lung Cancer"]},
            "designModule": {"phases": ["PHASE2"]},
            "contactsLocationsModule": {
                "locations": [
                    {
                        "facility": "UF Health", "city": city, "state": state,
                        "country": "United States", "status": "RECRUITING",
                        "geoPoint": {"lat": lat, "lon": lon},
                    }
                ]
            },
        }
    }


def fake_fetch(pages):
    """Returns a fetch callable that serves canned pages in order."""
    calls = []

    def _fetch(params):
        calls.append(dict(params))
        token = params.get("pageToken")
        return pages[token] if token else pages[None]

    _fetch.calls = calls
    return _fetch


def test_parse_study_flattens_api_shape():
    trial = harvest.parse_study(study("NCT00000001"), "2026-12-14T00:00:00+00:00")
    assert trial["nct_id"] == "NCT00000001"
    assert trial["condition"] == "Non-Small Cell Lung Cancer"
    assert trial["phase"] == "PHASE2"
    assert trial["eligibility_text"] == "Inclusion: adults 18+."
    assert trial["sites"][0]["lat"] == 29.6516
    assert trial["retrieved_on"] == "2026-12-14T00:00:00+00:00"


def test_parse_study_without_nct_id_is_skipped():
    assert harvest.parse_study({"protocolSection": {}}, "stamp") is None
    assert harvest.parse_study({}, "stamp") is None


def test_harvest_walks_pages_and_stamps_retrieval_date():
    conn = store.connect()
    pages = {
        None: {"studies": [study("NCT0000000A")], "nextPageToken": "p2"},
        "p2": {"studies": [study("NCT0000000B")]},
    }
    summary = harvest.harvest(conn, fetch=fake_fetch(pages), retrieved_on="2026-12-14T12:00:00+00:00")
    assert summary == {
        "fetched": 2, "stored": 2, "skipped_non_us": 0, "pages": 2,
        "retrieved_on": "2026-12-14T12:00:00+00:00", "complete": True,
    }
    assert store.trial_count(conn) == 2
    row = store.get_trial(conn, "NCT0000000B")
    assert row["retrieved_on"] == "2026-12-14T12:00:00+00:00"


def test_harvest_respects_max_studies_and_reports_incomplete():
    conn = store.connect()
    pages = {None: {"studies": [study("NCT0000000A"), study("NCT0000000B")], "nextPageToken": "p2"}}
    summary = harvest.harvest(conn, fetch=fake_fetch(pages), max_studies=1)
    assert summary["stored"] == 1
    assert summary["complete"] is False
    assert store.trial_count(conn) == 1


def test_harvest_is_idempotent_on_rerun():
    conn = store.connect()
    pages = {None: {"studies": [study("NCT0000000A")]}}
    harvest.harvest(conn, fetch=fake_fetch(pages), retrieved_on="2026-12-14T00:00:00+00:00")
    harvest.harvest(conn, fetch=fake_fetch(pages), retrieved_on="2026-12-14T00:00:00+00:00")
    assert store.trial_count(conn) == 1
    assert len(store.get_trial(conn, "NCT0000000A")["sites"]) == 1


def test_harvest_skips_trials_without_us_sites():
    conn = store.connect()
    abroad = study("NCT0000000C")
    for loc in abroad["protocolSection"]["contactsLocationsModule"]["locations"]:
        loc["country"] = "Canada"
    pages = {None: {"studies": [study("NCT0000000A"), abroad]}}
    summary = harvest.harvest(conn, fetch=fake_fetch(pages))
    assert summary["stored"] == 1
    assert summary["skipped_non_us"] == 1
    assert store.trial_count(conn) == 1


def test_harvest_can_keep_non_us_when_asked():
    conn = store.connect()
    abroad = study("NCT0000000C")
    for loc in abroad["protocolSection"]["contactsLocationsModule"]["locations"]:
        loc["country"] = "Canada"
    pages = {None: {"studies": [study("NCT0000000A"), abroad]}}
    summary = harvest.harvest(conn, fetch=fake_fetch(pages), require_us_sites=False)
    assert summary["stored"] == 2
    assert summary["skipped_non_us"] == 0


def test_is_us_country_accepts_both_spellings():
    assert harvest.is_us_country("United States")
    assert harvest.is_us_country("US")
    assert not harvest.is_us_country("Canada")
    assert not harvest.is_us_country(None)


def test_fetch_page_builds_public_api_url():
    captured = {}

    class FakeResponse:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["ua"] = request.get_header("User-agent")
        return FakeResponse({"studies": []})

    original = harvest.urllib.request.urlopen
    harvest.urllib.request.urlopen = fake_urlopen
    try:
        out = harvest.fetch_page({"query.term": "cancer"})
    finally:
        harvest.urllib.request.urlopen = original

    assert out == {"studies": []}
    parsed = urllib.parse.urlparse(captured["url"])
    assert parsed.netloc == "clinicaltrials.gov"
    assert parsed.path == "/api/v2/studies"
    qs = urllib.parse.parse_qs(parsed.query)
    assert qs["query.term"] == ["cancer"]
    assert "closer2home" in captured["ua"]


def test_harvest_by_ids_upserts_and_reports_missing():
    # live-refresh anchor guarantee: ids fetched straight from the API, misses reported
    conn = store.connect(":memory:")
    served = {"NCT07229339": study("NCT07229339", title="Zipalertinib Trial")}

    def fake(params):
        nid = params.get("query.id") or params.get("query.term")
        return {"studies": [served[nid]]} if nid in served else {"studies": []}

    summary = harvest.harvest_by_ids(
        conn, ["NCT07229339", "NCT00000000"], fetch=fake,
        retrieved_on="2026-12-16T00:00:00+00:00",
    )
    assert summary["stored"] == 1
    assert summary["missing"] == ["NCT00000000"]     # misses are reported, never swallowed
    row = conn.execute("SELECT title FROM trials WHERE nct_id='NCT07229339'").fetchone()
    assert row["title"] == "Zipalertinib Trial"


def test_harvest_by_ids_retries_via_term_search_with_exact_id_filter():
    # some environments answer query.id with an empty list; the term fallback must keep
    # only an exact-id match so a similar study can never substitute for the anchor
    conn = store.connect(":memory:")

    def fake(params):
        if params.get("query.id"):
            return {"studies": []}                       # id lookup comes back empty
        return {"studies": [
            study("NCT07229339", title="Zipalertinib Trial"),
            study("NCT07229340", title="Decoy Similar Study"),   # must be filtered out
        ]}

    summary = harvest.harvest_by_ids(conn, ["NCT07229339"], fetch=fake)
    assert summary["stored"] == 1 and summary["missing"] == []
    titles = [r["title"] for r in conn.execute("SELECT title FROM trials")]
    assert titles == ["Zipalertinib Trial"]              # decoy never substituted

    def fake_all_empty(params):
        return {"studies": []}

    summary2 = harvest.harvest_by_ids(conn, ["NCT07229339"], fetch=fake_all_empty)
    assert summary2["stored"] == 0 and summary2["missing"] == ["NCT07229339"]

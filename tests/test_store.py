"""Store behavior: idempotent upserts, honest distances, documented match limits."""

from closer2home import store


def make_trial(nct="NCT00000001", title="Advanced Non-Small Cell Lung Cancer Study",
               condition="Non-Small Cell Lung Cancer", sites=None, **extra):
    trial = {
        "nct_id": nct,
        "title": title,
        "condition": condition,
        "brief_summary": "A summary.",
        "overall_status": "RECRUITING",
        "phase": "PHASE2",
        "eligibility_text": "Inclusion: adults 18+.",
    }
    if sites is not None:
        trial["sites"] = sites
    trial.update(extra)
    return trial


GAINESESITE = {
    "facility": "UF Health", "city": "Gainesville", "state": "FL",
    "country": "US", "status": "RECRUITING", "lat": 29.6516, "lon": -82.3248,
}


def test_connect_is_idempotent(tmp_path):
    db = str(tmp_path / "t.sqlite")
    c1 = store.connect(db)
    c2 = store.connect(db)  # second connect must not explode
    assert store.trial_count(c1) == 0
    c1.close()
    c2.close()


def test_upsert_stamps_retrieval_date_and_get_roundtrips():
    conn = store.connect()
    store.upsert_trial(conn, make_trial())
    row = store.get_trial(conn, "NCT00000001")
    assert row is not None and row["retrieved_on"]  # stamped automatically
    assert row["sites"] == []
    assert store.get_trial(conn, "NCT99999999") is None


def test_explicit_retrieval_date_is_preserved():
    conn = store.connect()
    stamp = "2026-12-14T00:00:00+00:00"
    store.upsert_trial(conn, make_trial(retrieved_on=stamp))
    assert store.get_trial(conn, "NCT00000001")["retrieved_on"] == stamp


def test_reupsert_updates_fields_and_replaces_sites_without_duplicates():
    conn = store.connect()
    store.upsert_trial(conn, make_trial(sites=[GAINESESITE]))
    ocala = {**GAINESESITE, "city": "Ocala"}
    store.upsert_trial(
        conn, make_trial(title="Retitled", sites=[GAINESESITE, ocala])
    )
    row = store.get_trial(conn, "NCT00000001")
    assert row["title"] == "Retitled"
    assert len(row["sites"]) == 2


def test_haversine_properties():
    assert store.haversine_miles(29.6516, -82.3248, 29.6516, -82.3248) == 0.0
    d = store.haversine_miles(29.6516, -82.3248, 30.3322, -81.6557)  # Gainesville -> Jacksonville
    assert 55 < d < 62  # ~58-59 great-circle miles
    d_rev = store.haversine_miles(30.3322, -81.6557, 29.6516, -82.3248)
    assert abs(d - d_rev) < 1e-9  # symmetric


def test_nearest_site_picks_closest():
    conn = store.connect()
    ocala = {**GAINESESITE, "city": "Ocala", "lat": 29.1872, "lon": -82.1402}
    jax = {**GAINESESITE, "city": "Jacksonville", "lat": 30.3322, "lon": -81.6557}
    store.upsert_trial(conn, make_trial(sites=[jax, ocala]))
    near = store.nearest_site(conn, "NCT00000001", 29.65, -82.32)
    assert near["city"] == "Ocala"
    assert near["distance_miles"] > 0


def test_trial_without_coordinates_has_no_nearest_site():
    conn = store.connect()
    store.upsert_trial(conn, make_trial(sites=[{**GAINESESITE, "lat": None, "lon": None}]))
    assert store.nearest_site(conn, "NCT00000001", 29.65, -82.32) is None


def test_diagnosis_token_matching_and_its_documented_miss():
    conn = store.connect()
    store.upsert_trial(conn, make_trial())
    row = store.get_trial(conn, "NCT00000001")
    assert store.matches_diagnosis(row, "non-small cell lung cancer")
    assert not store.matches_diagnosis(row, "NSCLC")  # abbreviation miss: documented v1 limit
    assert not store.matches_diagnosis(row, "metastatic colorectal cancer")


def test_search_filters_radius_and_sorts_by_distance():
    conn = store.connect()
    store.upsert_trial(conn, make_trial(nct="NCT0000000A", sites=[GAINESESITE]))
    seattle = {**GAINESESITE, "city": "Seattle", "lat": 47.6062, "lon": -122.3321}
    store.upsert_trial(conn, make_trial(nct="NCT0000000B", sites=[seattle]))

    near = store.search_trials(conn, lat=29.65, lon=-82.32, radius_miles=100)
    assert [t["nct_id"] for t in near] == ["NCT0000000A"]
    assert near[0]["distance_miles"] < 5

    wide = store.search_trials(conn, lat=29.65, lon=-82.32, radius_miles=3000)
    assert [t["nct_id"] for t in wide] == ["NCT0000000A", "NCT0000000B"]  # distance-sorted

    no_center = store.search_trials(conn, diagnosis="non-small cell lung cancer")
    assert len(no_center) == 2


def test_search_text_filter_and_pagination():
    conn = store.connect()
    store.upsert_trial(conn, make_trial(nct="NCT0000000A"))
    store.upsert_trial(
        conn,
        make_trial(nct="NCT0000000B", title="Colorectal Study", condition="Colorectal Cancer"),
    )
    hits = store.search_trials(conn, text="colorectal")
    assert [t["nct_id"] for t in hits] == ["NCT0000000B"]

    page1 = store.search_trials(conn, limit=1, offset=0)
    page2 = store.search_trials(conn, limit=1, offset=1)
    assert len(page1) == 1 and len(page2) == 1
    assert page1[0]["nct_id"] != page2[0]["nct_id"]


def test_radius_without_center_fails_loud():
    conn = store.connect()
    try:
        store.search_trials(conn, radius_miles=100)
    except ValueError:
        pass
    else:
        raise AssertionError("radius without a center point must raise")

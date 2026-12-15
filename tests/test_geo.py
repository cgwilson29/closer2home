"""Town-coordinate table (owner distance decision, December 15)."""

import json
from pathlib import Path

from closer2home.geo import MAX_RADIUS_MILES, TOWN_COORDS, resolve_town_coords

REPO = Path(__file__).resolve().parents[1]


def test_max_radius_matches_owner_spec():
    assert MAX_RADIUS_MILES == 2000


def test_known_towns_resolve_with_plausible_values():
    lat, lon = resolve_town_coords("Burney", "CA")
    assert 40.0 < lat < 42.0 and -123.0 < lon < -120.0     # northern California sanity band
    lat, lon = resolve_town_coords("Mexico", "MO")
    assert 38.0 < lat < 40.0 and -93.0 < lon < -90.0       # mid-Missouri, not Mexico Beach FL


def test_matching_is_case_and_whitespace_insensitive():
    assert resolve_town_coords("  DEVILS  LAKE ", "nd") == TOWN_COORDS[("devils lake", "ND")]


def test_unknown_or_missing_inputs_return_none():
    assert resolve_town_coords("Springfield", "ZZ") is None
    assert resolve_town_coords(None, "CA") is None
    assert resolve_town_coords("Burney", None) is None


def test_every_vignette_town_is_in_the_table():
    # consistency lock: a new vignette town without table coordinates fails here loudly
    missing = []
    for path in sorted((REPO / "data" / "vignettes").glob("C2H-*.json")):
        data = json.loads(path.read_text())
        gp = data["gold_profile"]
        if resolve_town_coords(gp.get("location_city"), gp.get("location_state")) is None:
            missing.append((data["vignette_id"], gp.get("location_city"), gp.get("location_state")))
    assert not missing, f"towns missing from geo.TOWN_COORDS: {missing}"


def test_state_names_fold_to_postal_codes():
    # schema.STATE_ALIASES is adjudicated; geo must accept full state names too
    from closer2home.geo import resolve_town_coords as rtc
    assert rtc("Burney", "California") == rtc("burney", "CA")
    assert rtc("Mexico", "Missouri") is not None
    assert rtc("Nowhere", "ZZ") is None


def test_circle_polygon_is_closed_and_radius_accurate():
    from closer2home.geo import circle_polygon
    from closer2home.store import haversine_miles

    lat, lon, radius = 36.6106, -88.3021, 550.0
    ring = circle_polygon(lat, lon, radius)
    assert ring[0] == ring[-1]                       # closed
    assert len(ring) == 73                           # n_points + 1
    for lo, la in ring:
        d = haversine_miles(lat, lon, la, lo)
        assert abs(d - radius) / radius < 0.02       # within 2% of the requested radius


def test_circle_polygon_rejects_nonpositive_radius():
    from closer2home.geo import circle_polygon
    try:
        circle_polygon(0.0, 0.0, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("zero radius must raise")

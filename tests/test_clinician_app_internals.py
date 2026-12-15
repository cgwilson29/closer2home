"""Regression locks for the Phase 5a flaw verifications and anchor visibility.

Flaw 1 (StopIteration on empty anchors): reproduced against commit 1656527's logic; the
fix evolved into radius-aware `_anchor_visibility`, whose empty-anchors case is locked
here - iterating a mapping can never raise StopIteration by construction. Flaw 2 (results
vanished on any rerun) is locked behaviorally in tests/test_clinician_app.py.
"""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load_app_module():
    spec = importlib.util.spec_from_file_location(
        "clinician_app_under_test", REPO / "scripts" / "clinician_app.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)   # safe: main() is __main__-guarded
    return module


SITE_NEAR = {"lat": 36.61, "lon": -88.30}     # ~Murray KY center (distance ~0 from probe center)
SITE_FAR = {"lat": 47.60, "lon": -122.33}     # Seattle-ish (~1850 mi from the probe center)


def test_empty_anchors_is_safe():
    # Flaw 1 lock: the unguarded original raised StopIteration on next(iter(sorted({}))).
    mod = _load_app_module()
    candidates = [{"nct_id": "NCT11111111", "sites": [SITE_NEAR]}]
    appended, notes = mod._anchor_visibility(candidates, {}, {}, 36.61, -88.30, 500)
    assert appended == [] and notes == []


def test_within_radius_anchor_past_cap_is_appended():
    mod = _load_app_module()
    anchor_row = {"nct_id": "NCT07229339", "sites": [SITE_NEAR]}
    candidates = [{"nct_id": "NCT11111111", "sites": [SITE_FAR]}]   # cap-sized, without anchor
    appended, notes = mod._anchor_visibility(
        candidates, {"NCT07229339": {}}, {"NCT07229339": anchor_row}, 36.61, -88.30, 500
    )
    assert [r["nct_id"] for r in appended] == ["NCT07229339"]
    assert notes == []


def test_beyond_radius_anchor_is_reported_not_smuggled():
    mod = _load_app_module()
    anchor_row = {"nct_id": "NCT07229339", "sites": [SITE_FAR]}
    appended, notes = mod._anchor_visibility(
        [], {"NCT07229339": {}}, {"NCT07229339": anchor_row}, 36.61, -88.30, 100
    )
    assert appended == []
    assert len(notes) == 1 and "beyond the selected" in notes[0] and "radius" in notes[0]


def test_unmeasurable_anchor_is_reported():
    mod = _load_app_module()
    anchor_row = {"nct_id": "NCT07229339", "sites": []}   # no coordinate-bearing sites
    appended, notes = mod._anchor_visibility(
        [], {"NCT07229339": {}}, {"NCT07229339": anchor_row}, 36.61, -88.30, 500
    )
    assert appended == []
    assert len(notes) == 1 and "cannot be measured" in notes[0]


def test_anchor_already_in_candidates_is_left_alone():
    mod = _load_app_module()
    anchor_row = {"nct_id": "NCT07229339", "sites": [SITE_NEAR]}
    appended, notes = mod._anchor_visibility(
        [dict(anchor_row)], {"NCT07229339": {}}, {"NCT07229339": anchor_row}, 36.61, -88.30, 500
    )
    assert appended == [] and notes == []

"""Regression locks for the Phase 5a flaw verifications.

Flaw 1 (StopIteration on empty anchors): reproduced against commit 1656527's logic and
locked here through the extracted pure helper. Flaw 2 (results vanished on any rerun) is
locked behaviorally in tests/test_clinician_app.py via persisted session state.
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


def test_anchor_candidates_empty_anchors_is_safe():
    mod = _load_app_module()
    candidates = [{"nct_id": "NCT11111111"}, {"nct_id": "NCT22222222"}]
    out = mod._anchor_candidates(candidates, {}, {})
    assert [c["nct_id"] for c in out] == ["NCT11111111", "NCT22222222"]


def test_anchor_candidates_appends_missing_anchor():
    mod = _load_app_module()
    candidates = [{"nct_id": "NCT11111111"}]
    by_id = {"NCT07229339": {"nct_id": "NCT07229339", "title": "Anchor"}}
    out = mod._anchor_candidates(candidates, {"NCT07229339": {}}, by_id)
    assert [c["nct_id"] for c in out] == ["NCT11111111", "NCT07229339"]


def test_anchor_candidates_no_duplicate_when_present():
    mod = _load_app_module()
    candidates = [{"nct_id": "NCT07229339"}, {"nct_id": "NCT11111111"}]
    by_id = {"NCT07229339": {"nct_id": "NCT07229339"}}
    out = mod._anchor_candidates(candidates, {"NCT07229339": {}}, by_id)
    assert len(out) == 2

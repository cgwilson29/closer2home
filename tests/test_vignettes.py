"""Structural validation of the vignette set. Content adjudication is a human job;
this test only enforces shape, vocabulary, and provenance discipline."""

import json
import re
from pathlib import Path

from closer2home.schema import CANCER_TYPES, PROFILE_FIELDS

VIGNETTE_DIR = Path(__file__).resolve().parents[1] / "data" / "vignettes"
NCT_RE = re.compile(r"^NCT\d{8}$")
FORMATS = {"clinician_narrative", "structured_form", "first_person"}
KERNEL_STATUSES = {"met", "not_met", "uncertain"}
ANCHOR_STATUSES = {"match", "no_match", "indeterminate"}
LABEL_KINDS = {"numeric_min", "numeric_max", "prose", "conditional"}


def vignette_files():
    return sorted(VIGNETTE_DIR.glob("C2H-*.json"))


def load(f):
    return json.loads(f.read_text())


def test_set_is_complete_and_named():
    files = vignette_files()
    assert len(files) == 10
    assert {f.stem for f in files} == {f"C2H-{i:02d}" for i in range(1, 11)}


def test_every_vignette_is_structurally_valid():
    for f in vignette_files():
        data = load(f)
        assert data["vignette_id"] == f.stem
        assert data["format"] in FORMATS
        # lifecycle values; a future draft vignette stays valid
        assert data["status"] in {"draft_pending_clinician_adjudication", "adjudicated"}, f.stem
        assert set(data["gold_profile"]) == set(PROFILE_FIELDS)
        assert len(data["gold_profile"]) == len(PROFILE_FIELDS)
        assert data["gold_profile"]["cancer_type"] in CANCER_TYPES, f.stem
        assert data["input_text"].strip()
        anchors = data["anchor_trials"]
        assert len(anchors) >= 1
        for a in anchors:
            assert NCT_RE.match(a["nct_id"]), (f.stem, a["nct_id"])
            assert a["expected_status"] in ANCHOR_STATUSES
            labels = a["criteria_labels"]
            assert labels, f"{f.stem}: anchor without criterion labels"
            for cl in labels:
                assert cl["kind"] in LABEL_KINDS, (f.stem, cl)
                assert cl["expected_status"] in KERNEL_STATUSES, (f.stem, cl)
                assert cl["reason"].strip(), (f.stem, cl)
                if cl["kind"] in ("numeric_min", "numeric_max"):
                    # criterion-side facts are always knowable from the trial text;
                    # patient_value is required only when a verdict was rendered on one
                    assert {"threshold", "unit"} <= set(cl), (f.stem, cl)
                    if cl["expected_status"] in ("met", "not_met"):
                        assert "patient_value" in cl, (f.stem, cl)
        assert data["honesty_traps"], f.stem


def test_conflicting_statements_are_verbatim_spans():
    for f in vignette_files():
        data = load(f)
        for field, spans in (data.get("conflicting_statements") or {}).items():
            assert field in PROFILE_FIELDS
            assert isinstance(spans, list) and len(spans) >= 2
            for span in spans:
                assert span in data["input_text"], f"{f.stem}: span not verbatim"


def test_no_match_cases_document_behavior():
    named = []
    for f in vignette_files():
        data = load(f)
        if data.get("expected_no_match_behavior") or any(
            a["expected_status"] == "no_match" for a in data["anchor_trials"]
        ):
            named.append(data["vignette_id"])
    assert len(named) >= 2, f"need at least two no-match cases, got {named}"


def test_positive_control_exists():
    matches = []
    for f in vignette_files():
        data = load(f)
        for a in data["anchor_trials"]:
            if a["expected_status"] == "match":
                matches.append((data["vignette_id"], a["nct_id"]))
    assert len(matches) >= 1, "the set needs at least one clean 'match' positive control"


def test_provenance_present():
    for f in vignette_files():
        data = load(f)
        prov = data["provenance"]
        assert re.match(r"^\d{4}-\d{2}-\d{2}T", prov["trial_snapshot_retrieved_on"])
        assert "ClinicalTrials.gov" in prov["snapshot_source"]

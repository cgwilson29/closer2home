"""Criterion labeling (Phase 3b) - kernel integration tested with fakes, no network."""

import json

import pytest

from closer2home import labeling
from closer2home.kernel import MET, NOT_MET, UNCERTAIN


def spec(text="Age >= 18 years", kind="min", threshold=18.0, unit="years"):
    return labeling.CriterionSpec(text, kind, threshold, unit)


PROFILE = {"age": 63, "performance_status": "2"}


# ---------- parsing contract ----------

def test_parse_criteria_valid_array():
    response = json.dumps([
        {"criterion_text": "Age at least 18 years", "kind": "min", "threshold": 18, "unit": "years"},
        {"criterion_text": "ECOG 0 or 1", "kind": "max", "threshold": 1, "unit": "Score"},
        {"criterion_text": "Adequate organ function", "kind": "prose"},
    ])
    specs = labeling.parse_criteria(response)
    assert [s.kind for s in specs] == ["min", "max", "prose"]
    assert specs[0].threshold == 18.0 and specs[0].unit == "years"
    assert specs[1].unit == "score"          # units lowercased, kept as written otherwise
    assert specs[2].threshold is None


def test_parse_criteria_tolerates_one_fenced_block():
    specs = labeling.parse_criteria('```json\n[]\n```')
    assert specs == []


def test_unitless_numeric_criterion_parses_and_stays_uncertain():
    specs = labeling.parse_criteria(
        '[{"criterion_text": "ECOG performance status >= 0", "kind": "min", "threshold": 0}]'
    )
    assert specs[0].unit is None                      # accepted, not rejected
    f = labeling.label_criterion(specs[0], PROFILE, confirmed_facts=set(labeling.PROFILE_FIELDS))
    assert f.status == UNCERTAIN and "silent conversion" in f.reason


@pytest.mark.parametrize("bad", [
    "not json",
    '{"kind": "min"}',                                   # object, not array
    '[{"criterion_text": "x", "kind": "between"}]',      # bad kind
    '[{"criterion_text": "", "kind": "prose"}]',         # empty text
    '[{"criterion_text": "Age >= 18", "kind": "min", "unit": "years"}]',   # no threshold
])
def test_parse_criteria_fails_loud(bad):
    with pytest.raises(ValueError):
        labeling.parse_criteria(bad)


# ---------- kernel integration through label_criterion ----------

def test_confirmed_age_cutoff_met():
    f = labeling.label_criterion(spec(), PROFILE, confirmed_facts={"age"})
    assert f.status == MET and "18" in f.reason


def test_failed_cutoff_stays_not_met():
    profile = {"age": 17}
    f = labeling.label_criterion(spec(), profile, confirmed_facts={"age"})
    assert f.status == NOT_MET          # the kernel's headline rule via the labeling path


def test_unconfirmed_fact_stays_uncertain():
    f = labeling.label_criterion(spec(), PROFILE)     # no confirmed_facts -> strict default
    assert f.status == UNCERTAIN and "confirm" in f.reason.lower()


def test_missing_field_stays_uncertain_no_imputation():
    f = labeling.label_criterion(spec(), {}, confirmed_facts={"age"})
    assert f.status == UNCERTAIN and "not stated" in f.reason


def test_performance_status_max_cutoff():
    crit = spec("ECOG performance status 0 or 1", kind="max", threshold=1.0, unit="score")
    assert labeling.label_criterion(crit, {"performance_status": "2"}, confirmed_facts={"performance_status"}).status == NOT_MET
    assert labeling.label_criterion(crit, {"performance_status": "1"}, confirmed_facts={"performance_status"}).status == MET


def test_time_window_years_criterion_is_not_judged_against_age():
    # Live-run regression (2026-12-15): blind unit mapping produced a false MET -
    # "no other malignancy within the past 2 years" is about an interval, not age.
    crit = labeling.CriterionSpec(
        "No other malignancy within the past 2 years", "min", 2.0, "years"
    )
    f = labeling.label_criterion(crit, PROFILE, confirmed_facts={"age"})
    assert f.status == UNCERTAIN and "guess" in f.reason


def test_mappable_unit_without_field_reference_stays_uncertain():
    crit = labeling.CriterionSpec(
        "Participants must be adults at least 18 years", "min", 18.0, "years"
    )
    f = labeling.label_criterion(crit, PROFILE, confirmed_facts={"age"})
    assert f.status == UNCERTAIN and "guess" in f.reason


def test_unknown_unit_stays_uncertain_by_design():
    crit = spec("Creatinine clearance >= 60 mL/min", kind="min", threshold=60.0, unit="ml/min")
    f = labeling.label_criterion(crit, PROFILE, confirmed_facts=set(labeling.PROFILE_FIELDS))
    assert f.status == UNCERTAIN and "no v1 profile evidence" in f.reason


def test_prose_criteria_are_never_machine_judged():
    crit = labeling.CriterionSpec("Adequate organ function", "prose")
    f = labeling.label_criterion(crit, PROFILE, confirmed_facts=set(labeling.PROFILE_FIELDS))
    assert f.status == UNCERTAIN


def test_non_numeric_profile_value_is_uncertain():
    crit = spec("ECOG 0 or 1", kind="max", threshold=1.0, unit="score")
    f = labeling.label_criterion(crit, {"performance_status": "good"}, confirmed_facts={"performance_status"})
    assert f.status == UNCERTAIN and "not numeric" in f.reason


# ---------- end-to-end with a fake client ----------

def test_label_trial_end_to_end_with_fake_client():
    trial = {
        "title": "A Lung Cancer Trial",
        "eligibility_text": "Inclusion: adults >= 18 years. ECOG 0-1. Adequate organ function.",
    }
    def fake_client(prompt):
        assert ">= 18" in prompt or "18" in prompt
        return json.dumps([
            {"criterion_text": "Age at least 18 years", "kind": "min", "threshold": 18, "unit": "years"},
            {"criterion_text": "ECOG 0-1", "kind": "max", "threshold": 1, "unit": "score"},
            {"criterion_text": "Adequate organ function", "kind": "prose"},
        ])

    # both numeric fields must be confirmed for verdicts; an unconfirmed fact stays
    # uncertain even when it would fail its cutoff (kernel rule - the first draft of
    # this test got that wrong and the suite caught it)
    findings = labeling.label_trial(
        trial, PROFILE, fake_client, confirmed_facts={"age", "performance_status"}
    )
    assert [f.status for f in findings] == [MET, NOT_MET, UNCERTAIN]


def test_label_trial_without_eligibility_text_yields_nothing():
    def boom(prompt):
        raise AssertionError("must not call the client without eligibility text")
    assert labeling.label_trial({"title": "T", "eligibility_text": ""}, PROFILE, boom) == []


def test_label_trial_propagates_parse_failures():
    def bad_client(prompt):
        return "sorry, I cannot help with that"
    with pytest.raises(ValueError):
        labeling.label_trial({"title": "T", "eligibility_text": "some text"}, PROFILE, bad_client)


def test_summarize_findings_counts():
    findings = [labeling.label_criterion(spec(), PROFILE, confirmed_facts={"age"})]
    s = labeling.summarize_findings(findings)
    assert s == {"met": 1, "not_met": 0, "uncertain": 0, "total": 1}


def test_stated_fields_lists_only_present_values():
    assert labeling.stated_fields({"age": 63, "sex": None}) == {"age"}

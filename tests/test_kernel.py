"""Honesty kernel rules — one test per rule from ARCHITECTURE.md section 6."""

import math

from closer2home.kernel import (
    MET,
    NOT_MET,
    UNCERTAIN,
    Criterion,
    Fact,
    Finding,
    evaluate_numeric,
    evaluate_prose,
)

CRIT = Criterion("ecog", "min", threshold=2.0, unit="score")


def fact(value=1.0, unit="score", confirmed=True, conflict=False):
    return Fact(value=value, unit=unit, confirmed=confirmed, conflict=conflict)


def test_missing_fact_is_uncertain():
    assert evaluate_numeric(CRIT, None).status == UNCERTAIN
    assert evaluate_numeric(CRIT, fact(value=None)).status == UNCERTAIN


def test_conflict_stays_uncertain_even_when_passing_and_confirmed():
    f = evaluate_numeric(CRIT, fact(1.0, confirmed=True, conflict=True))
    assert f.status == UNCERTAIN
    assert "conflict" in f.reason.lower()


def test_unconfirmed_fact_is_uncertain():
    f = evaluate_numeric(CRIT, fact(1.0, confirmed=False))
    assert f.status == UNCERTAIN
    assert "confirm" in f.reason.lower()


def test_unit_mismatch_is_uncertain_without_conversion():
    assert evaluate_numeric(CRIT, fact(1.0, unit="mg")).status == UNCERTAIN
    assert evaluate_numeric(CRIT, fact(1.0, unit=None)).status == UNCERTAIN
    crit = Criterion("x", "min", 5.0, None)
    assert evaluate_numeric(crit, fact(1.0, unit="score")).status == UNCERTAIN


def test_min_cutoff_boundaries():
    assert evaluate_numeric(CRIT, fact(2.0)).status == MET  # equal passes a min
    assert evaluate_numeric(CRIT, fact(1.999)).status == NOT_MET
    assert evaluate_numeric(CRIT, fact(3.0)).status == MET


def test_max_cutoff_boundaries():
    crit = Criterion("wbc", "max", threshold=4.0, unit="x10^9/L")
    assert evaluate_numeric(crit, fact(4.0, unit="x10^9/L")).status == MET
    assert evaluate_numeric(crit, fact(4.1, unit="x10^9/L")).status == NOT_MET


def test_failed_cutoff_reason_explains():
    f = evaluate_numeric(CRIT, fact(1.0))  # below the min cutoff of 2.0
    assert f.status == NOT_MET
    assert "fails" in f.reason


def test_non_finite_values_are_uncertain():
    assert evaluate_numeric(CRIT, fact(math.nan)).status == UNCERTAIN
    assert evaluate_numeric(CRIT, fact(math.inf)).status == UNCERTAIN
    crit = Criterion("x", "min", math.inf, unit="score")
    assert evaluate_numeric(crit, fact(1.0)).status == UNCERTAIN


def test_unsupported_kind_is_uncertain():
    crit = Criterion("weird", "between", 1.0, unit="score")
    f = evaluate_numeric(crit, fact(1.0))
    assert f.status == UNCERTAIN
    assert "kind" in f.reason


def test_prose_criteria_are_always_uncertain():
    f = evaluate_prose("eligibility prose")
    assert f.status == UNCERTAIN
    assert isinstance(f, Finding)


def test_statuses_are_plain_strings():
    for status in (MET, NOT_MET, UNCERTAIN):
        assert isinstance(status, str)

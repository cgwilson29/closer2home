"""Deterministic honesty kernel for closer2home.

Pure Python: no model calls, no I/O, no network. Implements the non-negotiable
rules from ARCHITECTURE.md section 6:

    missing field                 -> uncertain (never imputed)
    unconfirmed fact              -> uncertain
    conflicting values            -> uncertain until a clinician resolves them
    unit mismatch                 -> uncertain (no silent conversion)
    failed numeric cutoff         -> not met (nothing may override this)
    prose criterion, no evidence  -> uncertain

Statuses are plain strings ("met", "not_met", "uncertain") so they serialize
cleanly into stores and UIs. The kernel lands with its test suite before any
model-calling code exists; that ordering is deliberate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MET = "met"
NOT_MET = "not_met"
UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Fact:
    """A candidate numeric value extracted from a patient record.

    confirmed - a clinician has verified this fact; voice and other
                non-clinician sources cannot confirm.
    conflict  - conflicting spans exist for this field; the caller keeps
                every span, the kernel refuses to pick a winner.
    """

    value: float | None
    unit: str | None
    confirmed: bool = False
    conflict: bool = False


@dataclass(frozen=True)
class Criterion:
    """A numeric eligibility cutoff.

    kind "min" means the fact must be >= threshold to pass;
    kind "max" means the fact must be <= threshold to pass.
    """

    identifier: str
    kind: str
    threshold: float
    unit: str | None = None


@dataclass(frozen=True)
class Finding:
    """The kernel's verdict on one criterion for one patient."""

    criterion_id: str
    status: str
    reason: str


def evaluate_numeric(criterion: Criterion, fact: Fact | None) -> Finding:
    """Apply the honesty rules in order; the first rule that fires wins.

    A failed cutoff returns NOT_MET and nothing downstream may flip it:
    similarity scores and model judgments are never consulted here.
    """
    cid = criterion.identifier

    if fact is None or fact.value is None:
        return Finding(cid, UNCERTAIN, "field not stated; no imputation")

    if fact.conflict:
        return Finding(
            cid, UNCERTAIN, "conflicting values kept; awaiting clinician resolution"
        )

    if not fact.confirmed:
        return Finding(cid, UNCERTAIN, "fact not confirmed by a clinician")

    if criterion.unit is None or fact.unit is None or criterion.unit != fact.unit:
        return Finding(
            cid,
            UNCERTAIN,
            f"unit mismatch ({fact.unit!r} vs {criterion.unit!r}); no silent conversion",
        )

    value = float(fact.value)
    threshold = float(criterion.threshold)
    if not (math.isfinite(value) and math.isfinite(threshold)):
        return Finding(cid, UNCERTAIN, "non-finite numeric input")

    if criterion.kind == "min":
        passed = value >= threshold
        direction = ">="
    elif criterion.kind == "max":
        passed = value <= threshold
        direction = "<="
    else:
        return Finding(cid, UNCERTAIN, f"unsupported criterion kind {criterion.kind!r}")

    if passed:
        return Finding(
            cid, MET, f"value {value:g} satisfies {direction} {threshold:g} {criterion.unit}"
        )
    return Finding(
        cid, NOT_MET, f"value {value:g} fails {direction} {threshold:g} {criterion.unit}"
    )


def evaluate_prose(criterion_id: str) -> Finding:
    """Prose eligibility sentences carry no labeled evidence in v1.

    They stay uncertain rather than being guessed at by a model.
    """
    return Finding(
        criterion_id, UNCERTAIN, "prose criterion without labeled evidence; not machine-judged"
    )

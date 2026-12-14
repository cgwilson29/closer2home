"""Evaluation harness v1 — field-level extraction scoring (ARCHITECTURE.md §7).

Categories, rebuilt clean-room from the taxonomy the group project's live check
used:

    CORRECT         gold states a value and the extraction matches it
    CORRECT_BLANK   input never stated the field and the extraction left it blank
    MISSED          gold states a value and the extraction left it blank
    WRONG           both sides have values that differ after normalization
    ADDED_UNSTATED  the answer key has the field with no value; extraction filled it
    INVENTED        the field is not in the answer-key schema at all; extraction filled it

Comparison goes through schema.normalize, so case, whitespace, numeric strings,
and list order/duplicates never produce false verdicts.

Only numbers from real runs are ever reported, with run date and commit — this
module computes them; it never invents them. Criterion-level agreement and
ranking recall arrive with Phase 3's ranker; their hooks stay out of v1 on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass

from .schema import normalize

CORRECT = "correct"
CORRECT_BLANK = "correct_blank"
MISSED = "missed"
WRONG = "wrong"
ADDED_UNSTATED = "added_unstated"
INVENTED = "invented"

ALL_STATUSES = (CORRECT, CORRECT_BLANK, MISSED, WRONG, ADDED_UNSTATED, INVENTED)


@dataclass(frozen=True)
class FieldVerdict:
    field: str
    status: str
    gold: object = None
    extracted: object = None
    detail: str = ""


def score_field(
    field: str, gold_value, extracted_value, *, in_schema: bool
) -> FieldVerdict | None:
    """Judge one field. Returns None when there is nothing to judge (a field
    outside the answer key that the extraction also left blank)."""
    e = normalize(extracted_value)

    if not in_schema:
        if e is None:
            return None
        return FieldVerdict(
            field, INVENTED, None, extracted_value, "field not in answer-key schema"
        )

    g = normalize(gold_value)
    if g is None and e is None:
        return FieldVerdict(field, CORRECT_BLANK, gold_value, extracted_value)
    if g is not None and e is None:
        return FieldVerdict(field, MISSED, gold_value, extracted_value)
    if g is None:
        return FieldVerdict(field, ADDED_UNSTATED, gold_value, extracted_value)
    if g == e:
        return FieldVerdict(field, CORRECT, gold_value, extracted_value)
    return FieldVerdict(
        field, WRONG, gold_value, extracted_value, f"gold {g!r} vs extracted {e!r}"
    )


def score_extraction(gold_profile: dict, extracted_profile: dict) -> list[FieldVerdict]:
    """Score one vignette. The gold profile defines the answer-key schema; any
    extraction key outside it is judged INVENTED when filled."""
    verdicts = []
    for field in sorted(set(gold_profile) | set(extracted_profile)):
        v = score_field(
            field,
            gold_profile.get(field),
            extracted_profile.get(field),
            in_schema=field in gold_profile,
        )
        if v is not None:
            verdicts.append(v)
    return verdicts


def summarize(verdicts: list[FieldVerdict]) -> dict:
    """Counts plus the headline ratio. pct_correct is None for an empty run —
    never 0, never a guess."""
    counts = {status: 0 for status in ALL_STATUSES}
    for v in verdicts:
        counts[v.status] += 1
    checked = len(verdicts)
    correct = counts[CORRECT] + counts[CORRECT_BLANK]
    return {
        **counts,
        "checked": checked,
        "correct": correct,
        "pct_correct": round(100.0 * correct / checked, 1) if checked else None,
    }

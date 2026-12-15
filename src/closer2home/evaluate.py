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

Comparison rules v1 (decided 2026-12-14, adjudicated by Cameron Wilson):

    R1  every comparison goes through schema.normalize (case/whitespace folding,
        numeric strings fold to floats, lists are order-insensitive and deduped)
    R2  alias folding inside normalize: sex f/F -> female, m/M -> male; state names
        <-> two-letter postal codes; explicit-none list items ("none", "none yet",
        "nil", "n/a") fold to empty (adjudicated 2026-12-15)
    R3  stage: parenthetical annotations and "stage"/"figo stage" prefixes are
        stripped before comparison ("iiib (n2)" == "iiib")
    R4  diagnosis: equal after normalization OR one is a whole-token substring
        of the other - verbosity tolerance without a thesaurus
    R5  cancer_type: strict normalized equality; gold values must come from
        schema.CANCER_TYPES (validated in tests); out-of-vocabulary extractions
        stay wrong because the prompt demands the vocabulary
    R6  list fields (biomarkers, prior_therapies, comorbidities): per-item phrase
        normalization before set comparison - trailing assay annotations ("by NGS",
        "by PCR", ...) and one trailing descriptor word ("mutation", "variant",
        "alteration") are stripped; negative phrasings ("no X", "X negative",
        "X not detected", "absence of X") collapse to "<x>: absent"
        (adjudicated 2026-12-15)
    R7  everything else: strict normalized equality

No rule converts units, imputes missing data, or resolves conflicts. Only
numbers from real runs are ever reported, with run date and commit — this module
computes them; it never invents them. Criterion-level agreement and ranking
recall arrive with Phase 3's ranker; their hooks stay out of v1 on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass

import re

from .schema import LIST_FIELDS, normalize, tokenize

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


_STAGE_PREFIXES = ("figo stage", "stage")


def _strip_stage(value):
    """Rule R3: drop parenthetical annotations and stage prefixes. Operates on
    already-normalized strings; non-strings pass through untouched."""
    if not isinstance(value, str):
        return value
    s = value
    while "(" in s:
        start = s.index("(")
        end = s.find(")", start)
        if end == -1:
            break
        s = s[:start] + " " + s[end + 1 :]
    s = " ".join(s.split()).strip()
    for prefix in _STAGE_PREFIXES:
        if s.startswith(prefix + " "):
            s = s[len(prefix) + 1 :].strip()
            break
    return s if s else value


def _diagnosis_equals(g, e) -> bool:
    """Rule R4: equality or whole-token containment in either direction."""
    if g == e:
        return True
    tg, te = tokenize(str(g)), tokenize(str(e))
    if not tg or not te:
        return False
    return tg.issubset(te) or te.issubset(tg)


_ASSAY_SUFFIXES = ("by ngs", "by pcr", "by fish", "by ihc", "by immunohistochemistry")
_DESCRIPTORS = {"mutation", "mutations", "variant", "variants", "alteration", "alterations"}


def list_item_phrase(item):
    """Rule R6: deterministic phrase normalization for one list-field item.

    Order matters: assay annotation, then descriptor word, then negation collapse.
    Non-strings pass through untouched. Applied symmetrically to gold and extraction.
    Known residual limits (documented findings, not silently fixed): qualifier words
    inside the core ("egfr exon 20 insertion" vs "exon 20 insertion") still differ.
    """
    if not isinstance(item, str):
        return item
    s = item.strip()
    low = s.lower()
    for suffix in _ASSAY_SUFFIXES:                       # a) trailing assay annotation
        if low.endswith(" " + suffix):
            s = s[: -(len(suffix) + 1)].strip()
            break
    parts = s.rsplit(" ", 1)                             # b) one trailing descriptor word
    if len(parts) == 2 and parts[1].lower() in _DESCRIPTORS:
        s = parts[0].strip()
    for pattern in (r"^no\s+(.+)$", r"^(.+)\s+negative$",          # c) negation collapse
                    r"^(.+)\s+not detected$", r"^absence of\s+(.+)$"):
        m = re.match(pattern, s, re.IGNORECASE)
        if m:
            return f"{m.group(1).strip().lower()}: absent"
    return s.lower()


def _values_match(field: str, g, e) -> bool:
    """Field-aware comparison (rules R3-R7)."""
    if field == "stage":
        g, e = _strip_stage(g), _strip_stage(e)
    if field == "diagnosis" and isinstance(g, str) and isinstance(e, str):
        return _diagnosis_equals(g, e)
    if field in LIST_FIELDS and isinstance(g, tuple) and isinstance(e, tuple):
        return {list_item_phrase(i) for i in g} == {list_item_phrase(i) for i in e}
    return g == e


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
    if _values_match(field, g, e):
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

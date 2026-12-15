"""Criterion-level labeling (Phase 3b): structured criteria from trial text, labeled
against the patient profile through the honesty kernel.

For one ranked trial:

    eligibility_text -> LLM extraction -> [CriterionSpec, ...]
    each criterion + profile facts -> kernel verdict (met / not_met / uncertain)

Honesty rules carried over from ARCHITECTURE.md section 6 and evaluate.py R-rules:

  - a criterion whose evidence is not in the profile stays uncertain - never guessed
  - a stated fact that is not clinician-confirmed stays uncertain
  - a failed numeric cutoff stays not_met; similarity can never override it
  - prose criteria are never machine-judged in v1 (kernel.evaluate_prose semantics)
  - extraction failures raise; there is no silent fallback to "all met"

Confirmation is an explicit caller-supplied set of profile fields
(`confirmed_facts`), never a default: the future clinician UI drives it, and scripts
must state their assumption loudly. The chat client is injectable (the intake/llm
pattern), so every rule is testable with fakes and zero network.

v1 schema note: only `age` (years) and `performance_status` (score) carry numeric
evidence; the schema has no lab fields, so criteria in other units stay uncertain by
design - a documented limitation, not a silent gap. Unitless numeric criteria are
accepted by the parser but always judged uncertain: mapping them to a field would be
a silent conversion (found live 2026-12-15 - real eligibility texts contain unitless
scores like ECOG, and rejecting whole trials over one was brittle).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Protocol

from .kernel import (
    UNCERTAIN,
    Criterion,
    Fact,
    Finding,
    evaluate_numeric,
    evaluate_prose,
)
from .schema import PROFILE_FIELDS


class LabelingClient(Protocol):
    """Anything that turns a prompt into a model response string (llm.chat fits)."""

    def __call__(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class CriterionSpec:
    """One eligibility criterion extracted from trial text."""

    criterion_text: str
    kind: str                       # "min" | "max" | "prose"
    threshold: float | None = None
    unit: str | None = None


# Canonical unit per numeric profile field, and its inverse. Exact matches only -
# a criterion in any other unit stays uncertain (no silent conversion).
FIELD_UNIT: dict[str, str] = {"age": "years", "performance_status": "score"}
UNIT_TO_FIELD: dict[str, str] = {unit: field for field, unit in FIELD_UNIT.items()}

# A mappable unit is necessary but not sufficient: "2 years" inside a time-window
# criterion ("no other malignancy within the past 2 years") is about the interval,
# not the patient's age. Found live 2026-12-15 - blind unit mapping produced a false
# MET against age=63. The criterion text must reference its field before we judge it;
# otherwise the verdict stays uncertain ("attribution would be a guess").
FIELD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "age": ("age",),  # word-boundary matched (avoids "average"/"percentage")
    "performance_status": ("ecog", "performance status"),
}


def references_field(criterion_text: str, field: str) -> bool:
    """Deterministic corroboration: does the criterion text mention its field?"""
    text = criterion_text.lower()
    if field == "age":
        return re.search(r"\bage\b", text) is not None
    return any(kw in text for kw in FIELD_KEYWORDS[field])


def stated_fields(profile: dict) -> set[str]:
    """Profile fields that carry a value - the honest universe for confirmation."""
    return {f for f in PROFILE_FIELDS if profile.get(f) is not None}


def build_labeling_prompt(title: str, eligibility_text: str) -> str:
    """The extraction prompt. The JSON contract and its rules live here so results are
    reproducible; changing them changes verdicts."""
    return (
        "You are a clinical trial criteria extractor. Read the trial's eligibility text and\n"
        "return ONLY a JSON array of objects, one per distinct eligibility criterion:\n"
        '  {"criterion_text": string, "kind": "min"|"max"|"prose",\n'
        '   "threshold": number|null, "unit": string|null}\n\n'
        "Rules:\n"
        '- kind "min" means the patient value must be >= threshold; "max" means <=.\n'
        "- Only numeric cutoffs stated in the text get min/max, with their threshold and\n"
        '  (if written) its unit exactly as written (e.g., "years", "score"). Never invent\n'
        "  a unit that is not in the text. Everything else is prose.\n"
        "- Never invent criteria, thresholds, or units that are not in the text.\n"
        "- Keep each criterion_text short and faithful to the source wording.\n"
        "- Return [] if the text contains no criteria.\n\n"
        f"Trial: {title}\n\n"
        "Eligibility text:\n"
        '"""\n' + (eligibility_text or "").strip() + '\n"""'
    )


def parse_criteria(response: str) -> list[CriterionSpec]:
    """Fail-loud parsing, same discipline as intake.parse_extraction."""
    text = response.strip()
    if text.startswith("```"):  # tolerate one fenced code block, nothing else
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"criteria response is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError("criteria response must be a JSON array")

    specs: list[CriterionSpec] = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("each criterion must be a JSON object")
        kind = str(item.get("kind", "")).strip().lower()
        criterion_text = str(item.get("criterion_text", "")).strip()
        if not criterion_text:
            raise ValueError("criterion_text must be non-empty")
        if kind not in ("min", "max", "prose"):
            raise ValueError(f"criterion {criterion_text!r}: unsupported kind {item.get('kind')!r}")
        if kind == "prose":
            specs.append(CriterionSpec(criterion_text, "prose"))
            continue
        threshold = item.get("threshold")
        unit = item.get("unit")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
            raise ValueError(f"criterion {criterion_text!r}: min/max requires a numeric threshold")
        # A missing unit is accepted, not rejected: the kernel judges unitless criteria
        # uncertain on its own rules; rejecting whole trials over one was brittle.
        normalized_unit = str(unit).strip().lower() if unit and str(unit).strip() else None
        specs.append(CriterionSpec(criterion_text, kind, float(threshold), normalized_unit))
    return specs


def label_criterion(
    spec: CriterionSpec, profile: dict, *, confirmed_facts=frozenset()
) -> Finding:
    """One criterion against one profile, through the honesty kernel.

    `confirmed_facts` names profile fields a clinician has verified; everything else
    stays uncertain by the kernel's own rules. No default confirms anything.
    """
    if spec.kind == "prose":
        return evaluate_prose(spec.criterion_text)

    if not spec.unit:
        return Finding(
            spec.criterion_text,
            UNCERTAIN,
            "criterion states no unit; mapping it to a field would be a silent conversion",
        )

    field = UNIT_TO_FIELD.get(spec.unit.lower())
    if field is None:
        return Finding(
            spec.criterion_text,
            UNCERTAIN,
            f"no v1 profile evidence for unit {spec.unit!r}; the schema carries numeric "
            "evidence only for years (age) and score (performance status)",
        )
    if not references_field(spec.criterion_text, field):
        return Finding(
            spec.criterion_text,
            UNCERTAIN,
            f"criterion unit {spec.unit!r} maps to {field!r}, but the criterion text does "
            "not reference that field; attribution would be a guess",
        )

    criterion = Criterion(spec.criterion_text, spec.kind, float(spec.threshold), FIELD_UNIT[field])
    raw = profile.get(field)
    if raw is None:
        return evaluate_numeric(criterion, Fact(None, FIELD_UNIT[field]))  # -> "field not stated"
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return Finding(
            spec.criterion_text, UNCERTAIN, f"profile field {field!r} is not numeric ({raw!r})"
        )
    fact = Fact(value, FIELD_UNIT[field], confirmed=field in set(confirmed_facts))
    return evaluate_numeric(criterion, fact)


def label_trial(
    trial: dict,
    profile: dict,
    client: LabelingClient,
    *,
    confirmed_facts=frozenset(),
) -> list[Finding]:
    """Extract criteria from one trial's eligibility text and label each against the
    profile. A trial without eligibility text yields no findings (nothing to judge)."""
    if not (trial.get("eligibility_text") or "").strip():
        return []
    prompt = build_labeling_prompt(trial.get("title", ""), trial["eligibility_text"])
    specs = parse_criteria(client(prompt))
    return [label_criterion(spec, profile, confirmed_facts=confirmed_facts) for spec in specs]


def summarize_findings(findings: list[Finding]) -> dict:
    counts = {"met": 0, "not_met": 0, "uncertain": 0}
    for f in findings:
        counts[f.status] = counts.get(f.status, 0) + 1
    counts["total"] = len(findings)
    return counts

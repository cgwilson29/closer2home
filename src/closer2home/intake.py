"""Intake extraction: notes or form text -> structured profile (ARCHITECTURE.md §4).

v1 ships the prompt contract, response parsing, and schema validation with an
injectable chat client, so every rule is testable without a provider. The live
wiring — which public model API — is the Phase 2 decision recorded in
ARCHITECTURE.md §12; until then nothing here talks to the network, and config
stays provider-agnostic.

The prompt carries guardrails learned the hard way in the group project's first
evaluation run: record only stated facts, leave unstated fields null, and never
emit an ICD-10 code absent from the text.
"""

from __future__ import annotations

import json
from typing import Protocol

from .schema import CANCER_TYPES, LIST_FIELDS, PROFILE_FIELDS


class ChatClient(Protocol):
    """Anything that turns a prompt into a model response string."""

    def __call__(self, prompt: str) -> str: ...


GUARDRAILS = (
    "Record only facts the text states. Leave unstated fields null; never impute.",
    "Never emit an ICD-10 code unless it appears verbatim in the text.",
    "List values exactly as stated; do not merge, split, or infer synonyms.",
)

# Contract additions decided 2026-12-14 after the first live run: bare values,
# canonical sex terms, controlled cancer_type vocabulary, and field conventions
# that make comparison rules (evaluate.py R3/R4) fair instead of arbitrary.
CONTRACT_RULES = (
    'Use bare values only - no labels or prefixes. Write 1, not "ECOG 1"; write female, not "sex: F".',
    '"sex" must be exactly "male" or "female".',
    f'"cancer_type" must be one of: {", ".join(CANCER_TYPES)}. It names the primary site/organ system only; keep histologic type in "diagnosis", biomarkers/subtype in "biomarkers", stage in "stage".',
    '"stage": copy as stated (e.g., "IIIB"); omit parenthetical annotations.',
    '"diagnosis": copy the diagnostic phrase as stated, including histologic type and stage when given; expand common abbreviations to full clinical terms (NSCLC -> non-small cell lung cancer, SCLC -> small cell lung cancer, HCC -> hepatocellular carcinoma).',
    '"biomarkers": molecular/genomic alterations and companion-diagnostic findings as stated, including explicit negatives (e.g., "TP53 wild-type"); never lab values or blood counts.',
    '"disease_status": exactly one short term - as stated or plainly described - from: metastatic, recurrent, progressive, stable, newly diagnosed. Map plain language to the closest listed term (e.g., "came back" -> recurrent); null if none applies. When several terms apply, use precedence: metastatic > recurrent > progressive > newly diagnosed > stable. Narrative context alone is not a status term ("found this spring" without a plain description stays null). Nodal/lymph-node involvement alone means recurrent - use "metastatic" only when distant spread is stated.',
)


def build_prompt(notes: str) -> str:
    """The extraction prompt. Field list and guardrails are part of the contract;
    changing them changes results, so they live in one place."""
    field_lines = []
    for f in PROFILE_FIELDS:
        if f in LIST_FIELDS:
            kind = "array of strings or null"
        elif f == "age":
            kind = "number or null"
        else:
            kind = "string or null"
        field_lines.append(f'  "{f}": {kind}')
    schema_block = "\n".join(field_lines)
    rules_block = "\n".join(f"- {r}" for r in GUARDRAILS + CONTRACT_RULES)
    return (
        "You are a clinical intake extractor. Read the patient note below and return ONLY\n"
        "a JSON object with exactly these keys:\n"
        f"{schema_block}\n\n"
        "Rules:\n"
        f"{rules_block}\n\n"
        "Patient note:\n"
        '"""\n' + notes.strip() + '\n"""'
    )


def parse_extraction(response: str) -> dict:
    """Parse the model's JSON response. Fails loud on malformed output — a silent
    fallback to blanks would hide exactly the errors this project exists to catch."""
    text = response.strip()
    if text.startswith("```"):  # tolerate one fenced code block, nothing else
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"model response is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("model response must be a JSON object")
    return validate_profile(data)


def validate_profile(data: dict) -> dict:
    """Coerce schema fields; keep unknown keys untouched so evaluation can judge
    them as INVENTED instead of silently losing the evidence."""
    profile: dict = {}
    for key, value in data.items():
        if key not in PROFILE_FIELDS:
            profile[key] = value  # preserved for invention auditing
            continue
        if value is None:
            profile[key] = None
            continue
        if key in LIST_FIELDS:
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, list):
                raise ValueError(f"field {key!r} must be a list or null")
            profile[key] = [str(v) for v in value]
        else:
            if isinstance(value, list):
                raise ValueError(f"field {key!r} must not be a list")
            if isinstance(value, (str, int, float)):
                profile[key] = value
            else:
                raise ValueError(
                    f"field {key!r} has unsupported type {type(value).__name__}"
                )
    return profile


def extract_profile(notes: str, client: ChatClient) -> dict:
    """One extraction run. The client is injected; no network happens here."""
    response = client(build_prompt(notes))
    return parse_extraction(response)

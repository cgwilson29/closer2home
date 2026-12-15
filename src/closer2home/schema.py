"""The v1 patient-profile schema shared by intake and evaluation.

Fields are plain dict keys with JSON-ish values: strings, numbers, or lists of
strings. None means "not stated in the input" — the schema never imputes.

This is a generic oncology prescreening schema, deliberately small for v1. It
can grow without breaking stored results: unknown fields are preserved by intake
and judged as inventions by evaluation rather than silently dropped.
"""

from __future__ import annotations

import re

# Fields expected in every profile. Order is presentation order only.
PROFILE_FIELDS: tuple[str, ...] = (
    "age",
    "sex",
    "location_city",
    "location_state",
    "diagnosis",
    "cancer_type",
    "stage",
    "disease_status",
    "biomarkers",
    "performance_status",
    "prior_therapies",
    "comorbidities",
)

# Fields that hold lists of strings; everything else is scalar.
LIST_FIELDS: frozenset[str] = frozenset(
    {"biomarkers", "prior_therapies", "comorbidities"}
)

# Decision 2026-12-14 (Cameron Wilson): abbreviations fold to canonical terms.
# Case is already handled by lowercasing; this covers the bare-letter forms.
SEX_ALIASES: dict[str, str] = {"f": "female", "m": "male"}

# Decision 2026-12-14 (Cameron Wilson): cancer_type names the primary site /
# organ system for all major cancer conditions. The clinical hierarchy stays
# spread across fields on purpose - histologic type lives in `diagnosis`,
# biomarkers/subtype in `biomarkers`, stage in `stage` - never packed into one
# string. Extensible; additions should be adjudicated like any schema change.
CANCER_TYPES: tuple[str, ...] = (
    "lung", "breast", "colorectal", "pancreatic", "prostate", "melanoma",
    "ovarian", "cervical", "uterine", "liver", "head and neck", "thyroid",
    "esophageal", "gastric", "renal", "bladder", "testicular",
    "leukemia", "lymphoma", "myeloma", "brain", "sarcoma",
)


def tokenize(text: str) -> set[str]:
    """Significant lowercase tokens (length >= 3). Shared by store matching and
    evaluation so both use one definition of 'the same words'."""
    return {t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if len(t) >= 3}


def normalize(value):
    """Canonical form used for comparisons and storage.

    - Strings are whitespace-collapsed, lowercased, and "" becomes None.
      Numeric strings fold to floats so "67" compares equal to 67.
    - Numbers become floats.
    - Lists become order-insensitive, deduplicated tuples of normalized items;
      an empty list becomes None ("stated as none" == "not stated" in v1).
    - Booleans and other types raise: fail loud rather than guess.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError("booleans are not valid profile values")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = " ".join(value.split()).lower()
        if not s:
            return None
        s = SEX_ALIASES.get(s, s)  # f/F -> female, m/M -> male (decision R2)
        try:
            return float(s)
        except ValueError:
            return s
    if isinstance(value, (list, tuple)):
        items = [normalize(v) for v in value]
        items = [i for i in items if i is not None]
        if not items:
            return None
        return tuple(sorted(set(items), key=str))
    raise TypeError(f"unsupported profile value type: {type(value).__name__}")

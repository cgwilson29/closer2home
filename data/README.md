# Vignette data — provenance and conventions

## What is here

Ten draft synthetic patient vignettes (`C2H-01` … `C2H-10`) with gold profiles and answer
keys, each anchored to one real recruiting trial from a local ClinicalTrials.gov harvest.

**Status: DRAFT — pending clinician adjudication (Cameron Wilson).** Every criterion label
is a draft until reviewed against the stored eligibility text and confirmed. Do not treat
any label here as clinical truth.

## Provenance

- Authored 2026-12-14 with AI assistance (Claude via Bionic session); see
  `docs/ai-teaming-log.md` for the session record. No vignette content was adapted from any
  prior project — clean solo provenance by decision.
- Anchor trials come from a local harvest of the **public** ClinicalTrials.gov API v2
  (`query.term=cancer`, `filter.overallStatus=RECRUITING`, US sites enforced client-side),
  snapshot retrieved **2026-12-14T19:07:59+00:00**, frozen in `data/store/trials.sqlite`
  (local artifact, never committed). Re-run `scripts/harvest.py` before any evaluation run —
  statuses, sites, and criteria change.
- Known store characteristic: `query.term=cancer` is loose; the harvest contains some
  non-oncology studies. Vignette selection filtered by cancer type and therapeutic relevance.

## Conventions

- `gold_profile` covers exactly the 12-field v1 schema (`src/closer2home/schema.py`).
  `null` means **not stated in the input** — never imputed, never inferred from context.
- Lab values, scores, and dates appearing in input text are used only for answer-key
  criterion labels; they are not extraction-scored in v1 (a `key_labs` schema field is a
  Phase 3 decision).
- `conflicting_statements` holds verbatim spans when the input contradicts itself on one
  field. Conflict-aware scoring arrives with kernel integration (Phase 3); until then the
  affected criterion label stays `uncertain`.
- `criteria_labels[].kind`: `numeric_min` / `numeric_max` (carry threshold, unit,
  patient_value), `prose`, or `conditional` (a criterion that applies only to a subtype the
  patient does not have — kept `uncertain` with an explanatory reason rather than invented).
- `criteria_labels[].expected_status` uses the kernel vocabulary: `met` / `not_met` /
  `uncertain`. Anchor-level `expected_status`: `match` (no not_met and no uncertain among
  labeled criteria), `no_match` (at least one stated-fact failure), or `indeterminate`
  (missing/conflicting evidence blocks the verdict).
- Numeric labels always carry the criterion-side `threshold` and `unit` (knowable from the
  trial text); `patient_value` appears only when a verdict was rendered on an actual value.
  An uncertain numeric label with no patient_value means the evidence is missing, conflicting,
  or not computable — the `reason` field says which.
- `not_labelled_note` lists criteria deliberately left unlabeled in v1 rather than guessed.

## Adjudication workflow

Review each `criteria_labels[]` entry against the trial's stored eligibility text (query the
local store by `nct_id`). Correct, confirm, or reject every label; when a vignette is fully
reviewed, flip its `status` to `adjudicated` and record reviewer + date here.

| Vignette | Anchor NCT | Status | Reviewer | Date |
|---|---|---|---|---|
| C2H-01 … C2H-10 | (see files) | draft | — | — |

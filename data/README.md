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

## Comparison rules (v1, decided 2026-12-14)

Scoring uses explicit rules defined in `src/closer2home/evaluate.py` (R1-R6):
normalization via `schema.normalize`; alias folding covers sex (f/m -> female/male),
state names <-> two-letter postal codes, and explicit-none list items ("none",
"none yet", "nil", "n/a"); stage is compared after stripping parentheticals and
"stage"/"figo stage" prefixes; diagnosis accepts whole-token containment in either
direction; cancer_type is strict equality against the controlled vocabulary;
everything else is strict normalized equality. No rule converts units, imputes
missing data, or resolves conflicts.

The `cancer_type` vocabulary (`schema.CANCER_TYPES`) names the primary site/organ
system for all major cancer conditions. The clinical hierarchy stays spread across
fields on purpose: histologic type in `diagnosis`, biomarkers/subtype in
`biomarkers`, stage in `stage`.

## Resolved conventions (adjudicated by Cameron Wilson, 2026-12-15)

The six questions raised by the first full eval were adjudicated ("apply recommendations")
and applied:

1. **State aliases** - state names fold to two-letter postal codes in normalize; exact
   full-string matches only (free text is never touched); DC included, territories deferred.
2. **Gold annotation style** - gold list entries are minimal canonical entities; temporal/
   progression annotations live in criterion labels and authoring_notes, not inside
   extractable values. Applied to C2H-02/03/04/06/10 prior_therapies.
3. **biomarkers scope** - molecular/genomic alterations and companion-diagnostic findings
   as stated, including explicit negatives; lab values never belong here (contract line in
   the prompt). C2H-08 gold now includes the form's stated cytogenetics (authoring
   inconsistency fixed); C2H-10 gold includes PD-L1 CPS 6; C2H-07 unchanged - a CA-125
   extraction stays wrong by design.
4. **disease_status vocabulary** - exactly one short term from {metastatic, recurrent,
   progressive, stable, newly diagnosed}, as stated or plainly described (plain language
   maps to the closest listed term), else null. "Newly diagnosed" counts: C2H-07 and
   C2H-08 golds updated; C2H-06 simplified to "recurrent" (unresectable stays in the
   diagnosis string); C2H-05 unchanged - "castration-resistant" is not a vocabulary term.
5. **diagnosis abbreviation policy** - the prompt instructs expanding common abbreviations
   (NSCLC/SCLC/HCC); golds stay canonical; R4 containment absorbs word-order and verbosity.
6. **Explicit-none folding** - none-statements fold to empty inside list fields during
   normalization.

Also corrected while applying these: C2H-09's gold comorbidity was over-specified
("cirrhosis due to hepatitis C" - cirrhosis was never stated); now "hepatitis C". Every
touched vignette discloses the change in its authoring_notes.

### Round 2 findings (post-adjudication eval, awaiting decision)

1. **List-field wording variance** - as-stated extraction vs minimal-entity gold still
   mismatches on strict set equality: "KRAS G12V mutation" vs "KRAS G12V"; "surgery" vs
   "surgical resection"; negative phrasing ("no X" / "X negative" / "X not detected");
   assay annotations ("TP53 wild-type by NGS"). Options: a documented phrase-normalization
   rule, or accept these as standing findings. Evidence: C2H-01/03/08/09.
2. **disease_status tie-break** - when two listed terms are both plainly described (C2H-06:
   "came back" = recurrent AND "growing again on treatment" = progressive), the one-term
   field forces a choice. Options: a documented precedence, or treat multi-term inputs as
   adjudication findings by design. Evidence: C2H-06.
3. **Granularity and borderline inference** - C2H-09 "liver disease from hepatitis C": one
   entity or two? And does narrative context ("found this spring", untreated) count as
   plainly describing "newly diagnosed"? Current golds: single entity; null status (the
   model's inference stays flagged added_unstated). Evidence: C2H-09.

## Adjudication workflow

Review each `criteria_labels[]` entry against the trial's stored eligibility text (query the
local store by `nct_id`). Correct, confirm, or reject every label; when a vignette is fully
reviewed, flip its `status` to `adjudicated` and record reviewer + date here.

| Vignette | Anchor NCT | Status | Reviewer | Date |
|---|---|---|---|---|
| C2H-01 … C2H-10 | (see files) | draft | — | — |

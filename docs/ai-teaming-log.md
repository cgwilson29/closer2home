# AI Teaming Log

Protocol (ARCHITECTURE.md §11): one entry per agent-assisted session — date, tool/model,
task requested, what was verified by hand afterward, what was rejected and why. Written
during the work, not reconstructed. The author is responsible for all submitted content.

---

## 2026-12-14 — Project scoping and architecture planning

- **Tool:** LM Studio Bionic agent session (model: Claude), working in Cameron's local repo.
- **Task:** Read the CAI 5724 AI Design Project Guidelines PDF; map requirements onto a fresh
  solo architecture for closer2home; research free hosting options; record four scope decisions.
- **Verified by hand afterward:** guideline requirements re-read directly from the extracted
  PDF text (not from memory of the group project); hosting claims checked against current
  Streamlit/Render documentation and a November 2026 comparison article — this is what caught
  that Hugging Face Spaces deprecated free Streamlit SDKs for new personal accounts.
- **Rejected / corrected during the session:** adapting the group project's vignettes
  (rejected — clean solo provenance preferred); NaviGator-style university model access
  (rejected — public APIs only); AWS hosting at this stage (deferred — no free-tier advantage
  for a static site plus one Streamlit app).
- **Decisions recorded:** portfolio context; public-online-models-only; fresh vignettes;
  Community Cloud + GitHub Pages hosting path. See ARCHITECTURE.md §12.

## 2026-12-14 — Repository creation

- **Tool:** same session, `gh` CLI authenticated as cgwilson29.
- **Task:** Create the private repo, blank-slate scaffold (.gitignore with secrets and
  reference-doc exclusions), initial commit, push; copy course reference documents into a
  git-ignored local folder.
- **Verified by hand afterward:** `git check-ignore` confirmed reference docs are invisible to
  git; remote visibility confirmed PRIVATE via `gh repo view`; commit authorship is Cameron's
  configured identity only — no collaborators, no imported history.

## 2026-12-14 — Phase 1 build (harvest, store, honesty kernel)

- **Tool:** LM Studio Bionic agent session (model: Claude), local repo.
- **Task:** Implement Phase 1 per ARCHITECTURE.md §10: ClinicalTrials.gov API v2 harvest into
  SQLite with retrieval-date stamps; idempotent upserts; straight-line distance and token-based
  diagnosis matching (limits documented in code); the deterministic honesty kernel (§6 rules) as
  pure Python; pytest suite written alongside; GitHub Actions CI on 3.12; uv-managed environment
  with committed lockfile. Zero runtime dependencies — stdlib only.
- **Verified by hand afterward:** live smoke harvest against the real API (--limit 5): 1 page,
  10 studies seen, 5 stored (US sites), 5 skipped (non-US), UTC retrieval stamp written. Full
  suite: 31 passed. Store inspected via SQL — stamps and site rows correct.
- **Real-world discoveries the tests could not have caught:**
  1. The API rejects `filter.locationCountry` ("unknown parameter") — a parameter the group
     project's client still carried, never exercised because no fresh download was run for its
     check-in. Fix: harvest with verified params and enforce US sites client-side.
  2. Live responses spell countries as full names ("United States"), not "US" — the first smoke
     run skipped all 21,948 studies until fixed. Both spellings are now accepted; fake-page tests
     mirror the real response shape.
- **Rejected / corrected during the session:** my own test asserted NOT_MET for a passing value
  (min cutoff 2.0 vs fact 5.0) — the kernel was right, the test was wrong; fixed the test.
  Server-side `query.locn` filtering was probed but not adopted: its semantics are ambiguous
  (text match vs site filter); the client-side gate is honest and testable instead.
- **Known data characteristic observed:** some US studies (registries, PRO studies) carry no
  geoPoint; radius search excludes them by design and the store documents it.

## 2026-12-14 — Phase 2b (draft vignette set) + free-provider research

- **Tool:** LM Studio Bionic agent session (model: Claude), local repo.
- **Task:** Draft ten synthetic vignettes (C2H-01…C2H-10) with gold profiles and answer keys,
  each anchored to a real recruiting trial from the local harvest snapshot; write data/README.md
  provenance conventions; add structural validation tests; research free public LLM API tiers.
- **Verified by hand afterward:** every anchor's eligibility text was read in full from the local
  store before labeling — no label rests on truncated text (C2H-07's ECOG criterion was cut off
  mid-sentence in the stored excerpt and is deliberately left unlabelled). NCT ids validated
  against ^NCT\d{8}$; conflict spans checked verbatim against input text by test.
- **Rejected / corrected during the session:** my first self-check used a wrong NCT length (12 vs
  11 chars) — files were fine, the check was wrong. Three numeric labels initially lacked
  criterion-side threshold/unit for uncertain verdicts; fixed the data and refined the test rule
  (threshold+unit always required; patient_value only when a verdict was rendered) rather than
  weakening either side.
- **Decisions recorded:** ten vignettes with a C2H prefix (clean separation from any prior
  project's numbering); lab values/scores stay outside the v1 gold schema (key_labs is a Phase 3
  decision point); anchor-level expected_status gains "indeterminate" for blocked verdicts;
  free-provider shortlist = Groq primary, Gemini Flash free tier secondary (data-use caveat),
  OpenRouter :free fallback — all OpenAI-compatible with the existing client design.
- **Status:** DRAFT pending clinician adjudication (Cameron Wilson). No label in this set is
  clinical truth until reviewed against the stored eligibility text and confirmed.

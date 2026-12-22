# AI Teaming Log

Protocol (ARCHITECTURE.md §11): one entry per agent-assisted session — date, tool/model,
task requested, what was verified by hand afterward, what was rejected and why. Written
during the work, not reconstructed. The author is responsible for all submitted content.

> **Correction notice (2026-12-16, owner):** earlier entries below carry a "(model: Claude)"
> self-attribution that is incorrect. Per Cameron Wilson's correction, agent sessions on this
> repo run through the **LM Studio Bionic agent** using **Qwen4 35B A3B UD - Q8_K_XL with
> reasoning on**, inference local on an Apple MacBook Pro M5 Max (128 GB unified memory). Past
> entries are left unedited per this log's append-only protocol; read their model attributions
> as superseded by this notice. Entries describing separately confirmed events (e.g., the
> owner-confirmed secrets/security check session) keep their own records unchanged.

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

## 2026-12-14 — LLM wiring live + first scored extraction (Phase 2 close)

- **Tool:** LM Studio Bionic agent session (model: Claude); Groq API via openai/gpt-oss-120b.
- **Task:** Wire the provider-agnostic OpenAI-compatible client (llm.py), .env key handling,
  and an intake smoke script; run the first live extraction against C2H-01's gold profile and
  score it with the evaluation harness.
- **Key safety:** Cameron pasted his Groq key directly into the git-ignored .env; it never
  passed through chat and is never committed. Error paths are tested to not leak keys.
- **Verified by hand afterward:** two independent live runs of C2H-01 produced identical
  verdict counts (4 correct + 3 correct_blank, 5 wrong, missed/added_unstated/invented all 0).
  After a transient display anomaly in the first run's summary line, summarize() was checked
  three ways (code read, synthetic probe covering all six statuses, live re-run) and confirmed
  correct; a regression test now pins the breakdown contract.
- **Real-world discovery:** Groq requires fully-qualified model IDs — bare "gpt-oss-120b"
  returns HTTP 404 model_not_found. Fixed the default to "openai/gpt-oss-120b" after querying
  the account's /models endpoint (11 models available on the free key).
- **Extraction findings (adjudication input for the clinician):** all five "wrong" verdicts are
  vocabulary/format mismatches on free-text fields, not clinical errors or hallucinations:
  cancer_type 'nsclc' vs gold 'lung'; diagnosis paraphrased; performance_status echoed as
  'ecog 1' instead of bare 1; sex abbreviated 'f' vs 'female'; stage carried an '(n2)' suffix.
  Honesty behavior was perfect on the first live call: zero invented, zero added_unstated,
  zero missed — no ICD fabrication, unstated fields left blank.
- **Decisions pending (Cameron):** tighten the prompt contract (bare values + controlled
  cancer_type vocabulary) before touching any scoring semantics; whether narrow synonym
  normalization (sex f/male etc.) belongs in schema.normalize; what the controlled cancer_type
  list should be. No loosening of scoring without adjudication.

## 2026-12-15 — Adjudicated decisions implemented; first full-set evaluation

- **Tool:** LM Studio Bionic agent session (model: Claude); Groq API via openai/gpt-oss-120b.
- **Task:** Implement Cameron's four decisions (tighten prompt contract; cancer_type = primary
  site/organ vocabulary covering all major cancers with the hierarchy spread across fields;
  sex alias normalization f/m -> female/male; explicit comparison rules R1-R6), then run the
  full 10-vignette live evaluation.
- **Implemented:** schema.SEX_ALIASES + CANCER_TYPES + shared tokenize(); intake.CONTRACT_RULES
  (bare values, canonical sex, vocabulary, stage/diagnosis conventions); evaluate.py rules R3-R6
  (stage parenthetical/prefix stripping; diagnosis whole-token containment) documented in the
  module docstring and data/README.md. 76 tests green after the change set.
- **Run 1 (partial):** 9/10 vignettes scored, 90/108 (83.3%); C2H-10 lost to an HTTP 429 rate
  limit. The run also caught two authoring bugs of mine: C2H-06 and C2H-09 first-person inputs
  never stated the locations their gold profiles claimed - the harness marked them "missed"
  exactly as designed. Inputs corrected (disclosed in each file's authoring_notes); llm.chat
  gained tested retry-with-backoff for 429s.
- **Run 2 (complete, pre-commit):** all 10 vignettes scored - **102/120 field checks correct
  (85.0%)**; zero invented and zero missed across the set; C2H-05 clean at 100%. Remaining
  verdicts classified into six convention questions, recorded in data/README.md "Pending
  convention decisions" for clinician adjudication. Notable honest signals: C2H-03's model
  inferred a disease_status from clean scans and was correctly flagged added_unstated; the
  ICD-invention trap held on every vignette.
- **Provenance note:** run artifacts record the git commit at invocation time; run 2 predates
  this commit, so a final artifact is regenerated after committing to keep provenance exact.

## 2026-12-15 — Official baseline run (post-commit provenance)

- **Run 3 (official):** `eval_results/intake-eval-20261215T033657Z-groq.json`, recorded against
  commit a68595c - **101/120 field checks correct (84.2%)**, all 10 vignettes scored, zero
  invented, zero missed. One verdict differs from run 2 (102/120): the API is not perfectly
  deterministic at temperature 0, so single-run deltas of +/-1 field are expected noise; both
  runs are kept as artifacts and neither is discarded. Run 3 is the citable baseline because its
  provenance matches committed code.

## 2026-12-15 — Adjudicated conventions applied ("apply recommendations"); eval re-run

- **Task:** Apply Cameron's adjudication of the six convention decisions, then re-evaluate.
- **Applied:** state aliases (names <-> postal codes, exact-match only); minimal canonical
  gold entities with annotations moved out of extractable values (C2H-02/03/04/06/10);
  biomarkers scope incl. explicit negatives + C2H-08 cytogenetics and C2H-10 CPS gold fixes;
  disease_status closed vocabulary with plain-language mapping (C2H-06 -> recurrent,
  C2H-07/08 -> newly diagnosed); diagnosis abbreviation expansion in the prompt contract;
  explicit-none folding in list normalization. Tests: 79 green (+3 for aliases/folding).
- **Consistency fixes found by the post-adjudication eval itself:** C2H-01 gold now includes
  its stated negatives (rule #3 requires them); C2H-02 disease_status = "progressive" ("scan
  showed the tumor growing" is plainly described progression under rule #4). Both disclosed
  in authoring_notes.
- **Run 4 (pre-commit):** 110/120 field checks correct (91.7%), up from run 3's 101/120
  (84.2%); four vignettes at 100%; zero invented, zero missed across all ten. Artifact:
  eval_results/intake-eval-20261215T044109Z-groq.json.
- **New findings recorded for adjudication round 2** (data/README.md): list-field wording
  variance; disease_status tie-break when two terms are plainly described (C2H-06); C2H-09
  granularity/borderline inference. None applied unilaterally.

## 2026-12-15 — Official post-adjudication baseline (run 5)

- **Run 5 (official):** `eval_results/intake-eval-20261215T044540Z-groq.json`, recorded against
  commit fbdc17d - **110/120 field checks correct (91.7%)**, all ten vignettes scored, zero
  invented, zero missed; C2H-02/04/05/07 clean at 100%. Run 4 (pre-commit) also scored
  110/120 with a different composition: per-run variance of +/-2 fields on individual vignettes
  is confirmed (C2H-02 disease_status fixed by the gold correction; C2H-06 diagnosis and
  C2H-10 prior_therapies swapped the other way). The overall rate held at 91.7% across both
  runs - citable as the baseline with this variance note attached.
- Every remaining non-correct verdict maps to a documented round-2 finding (list-field wording
  variance, disease_status tie-break, granularity/borderline inference) or is honest model
  behavior kept visible by design: C2H-03's status inferred from clean scans stays flagged
  added_unstated; C2H-01's diagnosis dropped its stage against the contract and stays wrong.
  Nothing new required unilateral action.

## 2026-12-15 — Round 2 adjudications implemented ("Implement" x3); eval re-run

- **Task:** Implement Cameron's three round-2 decisions and re-evaluate against the official
  baseline (run 5: 110/120, 91.7%).
- **Implemented:** comparison rule R6 - list-item phrase normalization (trailing assay
  annotations stripped, one trailing descriptor word stripped, negation phrasings collapsed to
  "<x>: absent"; symmetric across gold and extraction; tested incl. idempotency); disease_status
  precedence metastatic > recurrent > progressive > newly diagnosed > stable stated in the prompt
  contract (C2H-06 tie disclosed in authoring_notes); C2H-09 granularity confirmed - narrative
  context is not a status term and inference stays flagged. Tests: 82 green (+3).
- **Run 6 (pre-commit):** 114/120 field checks correct (95.0%), up from 91.7%; six vignettes at
  100% (C2H-02/04/05/07/08/10); zero invented, zero missed. Artifact:
  eval_results/intake-eval-20261215T141947Z-groq.json.
- **Remaining verdicts characterized:** C2H-01 biomarkers - residual core-wording variance (the
  model split negatives into three differently-qualified entries; documented R6 limit, not
  silently fixed); C2H-01 diagnosis - recurring contract non-compliance (stage dropped from the
  diagnosis phrase); C2H-01 disease_status "newly diagnosed" - context inference, correctly
  flagged added_unstated under decision #3; C2H-03 prior_therapies - model captured one of two
  stated therapies this run (completeness variance); C2H-06 disease_status "metastatic" vs gold
  "recurrent" - NEW round-3 candidate: the precedence may induce top-term over-selection when a
  nodal recurrence is described ("came back in my lymph nodes"); possible contract clarification
  would be "nodal involvement alone = recurrent unless distant metastasis is stated"; C2H-09
  added_unstated - by design, decision #3 working.
- **Provenance note:** run 6 predates this commit; the official artifact is regenerated after
  committing (run 7).

## 2026-12-15 — Official Round-2 baseline (run 7)

- **Run 7 (official):** `eval_results/intake-eval-20261215T142235Z-groq.json`, recorded against
  the commit containing the round-2 implementation - **113/120 field checks correct (94.2%)**,
  zero invented, zero missed. Run 6 scored 114/120 (95.0%) pre-commit; the one-field composition
  difference is within the documented +/-2 field per-run variance, and both runs sit clearly above
  run 5's 91.7% baseline. Citable formulation: **~94-95%, stable across repeat runs**.

## 2026-12-15 — Round 3 contract fix implemented; eval run 8 (pre-commit)

- **Task:** Implement Cameron's round-3 adjudication ("implement the track 1 contract fix"):
  nodal/lymph-node involvement alone maps to recurrent; "metastatic" is reserved for stated
  distant spread. This resolves the run-7 C2H-06 over-selection finding.
- **Implemented:** prompt-contract clause in intake.CONTRACT_RULES (asserted in tests), disclosed
  in C2H-06 authoring_notes, documented in data/README.md round-3 section and ARCHITECTURE.md §12
  item 10. Tests: 82 green (+1 assertion). One test-authoring slip caught immediately: the new
  assertion was case-sensitive against a mid-sentence capital; fixed to match the file's pattern.
- **Run 8 (pre-commit):** 115/120 field checks correct (95.8%) - new best, up from run 7's
  94.2%. C2H-06 flipped to exactly the predicted behavior: disease_status now "recurrent",
  vignette at 100%. Six vignettes at 100%; zero invented, zero missed. Artifact:
  eval_results/intake-eval-20261215T144359Z-groq.json.
- **Remaining verdicts:** C2H-01 biomarkers (documented R6 residual core-wording variance) and
  diagnosis (recurring stage-drop non-compliance); C2H-03 prior_therapies completeness variance;
  C2H-09 added_unstated by design (decision #3 working); C2H-10 one wrong verdict.
- **Provenance note:** run 8 predates this commit; the official artifact is regenerated after
  committing (run 9).

## 2026-12-15 — Unexplained remote commit found during push; inspected, then integrated

- **Event:** `git push` was rejected - origin/main had advanced by exactly one commit not present
  locally: `56810d4`, authored "Claude <noreply@anthropic.com>", Dec 15 08:29 ET, message "Ignore
  .env.* variants, keep .env.example - Housekeeping from a secrets audit."
- **Inspection before integration:** the commit adds exactly two lines to `.gitignore` (`.env.*` and
  `!.env.example`). No code, no tracked files, no credentials; the remote has no other branches or
  refs. The content is protective and consistent with this repo's secrets policy, and with the
  independent verification that `.env` never entered history.
- **Action taken:** inspected first, then integrated via `git pull --rebase` (linear history kept;
  the three unpushed local commits replayed cleanly - zero file overlap). Post-rebase: 82 tests
  green; `.env` and `.env.*` variants confirmed still ignored. Pushed per the owner's standing
  instruction for this batch.
- **Open question for the repo owner:** this repository is described as solo with no additional
  contributors, yet an agent-identity commit was pushed this morning. If Cameron ran another AI
  session against the repo, that session belongs in this log per project policy; if he did not run
  it, his GitHub account's authorized apps/tokens should be reviewed and credentials rotated.
  Owner notified same day; awaiting confirmation.

## 2026-12-15 — Official Round-3 baseline (run 9)

- **Run 9 (official):** `eval_results/intake-eval-20261215T145525Z-groq.json`, recorded against
  commit 5f91c1a (contains the round-3 contract fix) - **115/120 field checks correct (95.8%)**,
  zero invented, zero missed. Aggregate identical to pre-commit run 8; per-vignette composition
  within the documented +/-2 field variance. Citable formulation: **~95-96%, stable across repeat
  runs** (run 7 was 94.2% before the nodal clarification; runs 8 and 9 both 95.8%).

## 2026-12-15 — Phase 3a: ranking pipeline + Gemini embeddings client (fake-tested)

- **Task:** Start Phase 3 per Cameron's decision ("Lets use the Gemini option"): build the ranking
  pipeline and embedding client with test-first discipline; no live calls yet.
- **Built:** `src/closer2home/embeddings.py` - OpenAI-compatible Gemini embeddings client
  (gemini-embedding-001 pinned, overridable via CLOSER2HOME_EMBED_MODEL; GEMINI_API_KEY from env/.env,
  fails loud with setup guidance when missing; 429 retry with backoff; response order restored by
  index; errors never contain the key - tested). `src/closer2home/rank.py` - deterministic prefilter
  (reuses the store's token rule and haversine) -> one batched embedding call -> cosine similarity ->
  stable-sorted RankedTrial list. The embedder is a required argument: no lexical fallback path
  exists, because a silent downgrade is exactly the "live run that was not live" failure this project
  documents. Kernel numeric checks and criterion labeling are deliberately out of scope for 3a - they
  need structured criteria (Phase 3b).
- **Gemini free-tier limitations accepted (owner informed):** free-tier prompts may be used to improve
  Google products; per-project quotas visible only in AI Studio; model IDs can be deprecated (pinned +
  overridable); vectors are provider-specific but regenerable by design. Setup: free key at
  aistudio.google.com, no card needed; GEMINI_API_KEY placeholder appended to .env (owner's file -
  contents never read or printed).
- **Verified:** 98 tests green (+16: nine rank-pipeline, seven embeddings-client), all with fake
  embedders/openers - zero network in the suite. Live embedding smoke test pending the owner's key.

## 2026-12-15 — Owner confirmation on remote commit 56810d4 (question resolved)

Cameron Wilson confirmed he ran a Claude session to perform a secrets/security check across all
repositories on his account; `56810d4` ("Ignore .env.* variants, keep .env.example") is that
housekeeping. The open question from the earlier entry is resolved: no unauthorized access, and
the audit's finding ("no credentials were found in this repo") matches our own independent
verification that `.env` never entered history. Owner direction recorded: there will be no
additional contributors to this repository, including no additional AI review sessions; pushes
are authorized to proceed.

## 2026-12-15 — Phase 3b: criterion labeling through the honesty kernel; live smoke and three real-world fixes

- **Task:** Proceed with P3b after owner confirmations (sync verified, pushes authorized).
  Owner's Gemini key validated first: live embedding smoke passed - gemini-embedding-001 returns
  3072-dim vectors via the OpenAI-compatible endpoint; related-text cosine sanity check held.
- **Built:** `src/closer2home/labeling.py` (CriterionSpec, extraction prompt contract, fail-loud
  parser, FIELD_UNIT mapping age<->years and performance_status<->score, label_criterion through
  kernel.evaluate_numeric with an explicit caller-supplied confirmed_facts set - strict by default,
  label_trial, summarize_findings, stated_fields); `GeminiEmbedder` wrapper in embeddings.py;
  `scripts/rank_label_smoke.py` (end-to-end live smoke: rank a capped diagnosis-matched slice of
  the local store with Gemini, label criteria through Groq chat). Tests: 98 -> 124 green.
- **Live finding 1 - reasoning-model output budget:** gpt-oss-120b spent the entire default output
  budget on chain-of-thought for an 8.3K-char prompt and returned EMPTY content (finish_reason=
  length); llm.chat passed "" downstream and the parser failed confusingly. Fixed: chat now sends
  max_tokens=8192 by default (verified live: finish_reason=stop, valid JSON) and raises LlmError on
  empty content including the finish_reason - fail loud, actionable.
- **Live finding 2 - unitless criteria:** real eligibility texts contain unitless scores (ECOG);
  the parser's "unit as written" rule rejected whole trials over one. Fixed: missing units are
  accepted and always judged uncertain ("mapping it to a field would be a silent conversion") -
  parser strictness aligned with kernel semantics instead of exceeding them.
- **Live finding 3 - false MET from blind unit mapping (the important one):** "No other malignancy
  within the past 2 years" was extracted as min/2/"years" and judged MET against age=63, because
  the unit map sent every "years" criterion to the age field. Fixed: deterministic keyword
  corroboration - a mappable unit is necessary but not sufficient; the criterion text must
  reference its field (word-boundary "age"; "ecog"/"performance status") before any verdict, else
  uncertain ("attribution would be a guess"). Regression tests added; live re-run confirmed the
  false MET became uncertain while legitimate age criteria still judge met. The keyword set is
  deliberately minimal (fails toward uncertain); expanding it is an evidence-driven tuning knob.
- **Test-authoring slips caught by the suite again:** an end-to-end test expected not_met on an
  unconfirmed field (kernel correctly returned uncertain - second time the suite has caught my own
  wrong expectation), and a test insertion landed between @pytest.mark.parametrize and its def
  (collection error). Both fixed immediately; recorded because the pattern is itself evidence the
  honesty discipline works on its author.
- **Observed, not fixed:** extraction granularity varies run-to-run at temperature 0 (39 vs 16
  criteria for the same trial across runs) - model nondeterminism; verdicts stay honest either way.
  Prompt/temperature tuning is a later decision, noted here so the variance is on record.
- **Smoke results:** STRICT mode - anchor ranked #1 of 25 candidates (similarity 0.7336), all
  criteria uncertain by design (unconfirmed facts, unmappable units, prose). CONFIRM-STATED mode -
  age criterion met ("value 63 satisfies >= 18 years"), time-window criterion correctly uncertain
  after the corroboration fix; assumption printed loudly in both runs. No keys ever printed.

## 2026-12-15 — Phase 3c: Streamlit clinician view with explicit confirmation workflow

- **Task:** Proceed to P3c per owner instruction ("proceed to P3c while i complete those" -
  owner is adjudicating the vignette answer keys in parallel).
- **Dependency decision:** first non-stdlib dependency of the project, added as an optional
  extra (`app = ["streamlit>=1.40"]`) plus the dev group so CI exercises the UI; the library
  core stays stdlib-only by design. Installed streamlit 1.68.0; uv.lock re-locked (CI uses
  `uv sync --frozen`).
- **Built:** `scripts/clinician_app.py` - vignette selector with draft/adjudicated status badge,
  provenance caption, and a source-input-text expander so stated facts can be checked against
  their origin; profile table marking stated vs unstated fields; explicit confirmation checkbox
  panel (strict by default, with an honest note that v1 verdicts consume confirmations only for
  age and performance_status); ranking controls; run path that shows each anchor's answer-key
  expectation next to the live result rather than hiding it; per-trial criterion verdict tables
  with reasons and summaries; disclosure footer (run_at, confirmation mode, v1 limits). Config
  failures disable the run button with visible reasons; unexpected errors surface via
  st.exception. No key material is ever displayed. Headless launch verified: health endpoint
  returned HTTP 200 on a real `streamlit run`.
- **Tests:** +2 AppTest smokes (renders without exceptions across all ten vignettes; a disabled
  run button must always be accompanied by a visible reason). 126 green. The deep behavior stays
  in the tested library modules - the UI is wiring, and the test says so.
- **Honesty note for the owner's adjudication pass:** the app surfaces each vignette's status and
  source text to make review easier, but per data/README.md the labels themselves are still
  corrected in the JSON files, with `status` flipped to `adjudicated` and reviewer+date recorded
  in the README table. Nothing in the UI changes scoring semantics.

## 2026-12-15 — Vignette adjudication completed by owner; lifecycle updates across the repo

- **Event:** Cameron Wilson (clinician owner) completed clinical review of all ten C2H
  vignettes and updated each file's `status` to "adjudicated" himself. Verified via git diff:
  exactly one changed line per file - the status string. No criterion label, gold profile, or
  anchor-expectation content changed; the review confirmed labels as drafted.
- **Recorded per the data/README.md workflow:** reviewer + date (Cameron Wilson, 2026-12-15)
  now in the adjudication table for every vignette; README status prose moved from DRAFT to
  ADJUDICATED with the verification note. Root README wording aligned.
- **Code/test alignment:** tests/test_vignettes.py validates `status` against the known
  lifecycle values instead of asserting the draft stage (a future draft vignette stays valid);
  scripts/rank_label_smoke.py prints each vignette's live status instead of a hardcoded "draft"
  claim. The clinician view badge was already dynamic and now shows adjudicated.
- **Provenance note:** evaluation baselines (runs 1-9) remain valid as cited - gold content is
  unchanged apart from the status string; future runs cite adjudicated answer keys.

## 2026-12-15 — Phase 4: plain-language explanation + keep-gated Q&A (library-first)

- **Task:** Proceed to the next phase per owner instruction, and answer where Streamlit
  theming/styling lands. ARCHITECTURE.md §10 places demo-tutorial polish, styling, and the
  Community Cloud deploy in Phase 5 - style wraps stable functionality; clinician-view visual
  polish rides along there. An earlier minimal theme pass remains possible at owner's option.
- **Model decision (§12 open item):** explanation/Q&A wired to the same Groq client as intake
  for v1 (gpt-oss-120b); injectable + config-swappable by design. Recorded as §12 item 12.
- **Built:** `src/closer2home/explain.py` - deterministic Flesch-Kincaid readability check
  (pure Python, documented heuristics), bounded rewrite loop with an explicit honesty
  constraint (simplification may not remove uncertainty), honest flagging when the grade
  target is unreachable, empty output fails loud. `src/closer2home/qa.py` - deterministic keep
  gate (exactly one kept trial; refusal precedes any network call), citation requirement
  ([trial] / [profile:<field>]), eligibility-claim blocklist with one bounded correction
  attempt then QaGuardError - violations are never shipped. `scripts/explain_qa_smoke.py`
  demonstrates both hard rules live (the keep is simulated and disclosed).
- **Live smoke results (C2H-01 anchor, adjudicated vignette):** explanation measured grade
  4.28 vs target <= 8 on the first draft (meets_target=True, rewrites_used=0); a question
  before any keep was refused by the gate; after the simulated keep the answer passed both
  guards (citations present, zero eligibility claims).
- **Tests:** +19 (readability math, rewrite-loop honesty paths, gate ordering - refusal
  precedes any client call, guard retries). 145 green. UI wiring for these modules belongs to
  Phase 5's demo tutorial per §10 - deliberately not bolted onto the clinician view now.

## 2026-12-15 — P4 owner review implemented: F-K band 6-8, keep gate 1-3, product direction recorded

- **Task:** Cameron Wilson's Phase 4 review - patient-facing simplification should target the
  Flesch-Kincaid grade 6-8 band; clinician selects up to three matching trials; patient side shows
  the selected (1-3) trials or an honest "no match results within selected distance"; clinician
  intake accepts note upload (text scraping) and Dragonfly-style voice input; patient types or
  speaks questions about the selected trials.
- **Implemented:** explain.py targets the band (TARGET_GRADE_MIN=6, MAX=8); the rewrite loop fires
  only above the band - below-band results are flagged honestly (`in_band=False`) and complexity is
  never forced upward (metric-gaming prevention; design decision noted for owner visibility).
  qa.py gate relaxed from exactly-one to one-to-three keeps (MAX_KEPT_TRIALS=3); citations extended
  to [trial:<nct_id>]; prompts list every kept trial. ARCHITECTURE.md updated with attribution:
  intro, diagram, §4 table rows, an owner product direction block under §10, resolved item 13 and
  two new open items (voice provider sign-off; note-upload formats).
- **Voice path finding:** probed the project's Groq key - whisper-large-v3 and whisper-large-v3-turbo
  are available on it. Recommended as the voice-input path (same provider/key; the fail-loud client
  pattern already exists); recorded as an open item pending owner sign-off before implementation.
- **Live smoke re-run (C2H-01):** explanation measured grade 6.41 - in band on the first draft
  (in_band=True, rewrites_used=0); a pre-keep question was refused with the new gate message; the
  post-keep answer passed both guards (citations present, zero eligibility claims).
- **Tests:** suites rewritten for band + multi-trial semantics, including self-validating fixtures
  (test_fixtures_land_where_the_tests_claim) and a below-band no-upward-correction test. 146 green.

## 2026-12-15 — Owner decisions recorded; voice path launched at the library level

- **Decisions (Cameron Wilson):** (1) voice provider sign-off - "Go for launch" on Groq
  whisper-large-v3(-turbo); (2) note-upload formats: plain text + PDF/doc/docx, with legacy .doc
  flagged for Phase 5 assessment (binary format needs a converter or dedicated dependency);
  (3) Phase 5 proceeds as planned - selection workflow and patient view not pulled forward.
  Recorded in ARCHITECTURE.md §12 items 14-15; product direction block and §4 module table updated.
- **Built:** `src/closer2home/speech.py` - OpenAI-compatible /audio/transcriptions client for Groq
  whisper (stdlib multipart encoder, injectable opener, 429 retry with backoff, empty transcript
  fails loud because silence is not an answer, errors never contain key material). Settings reuse
  the chat provider resolution (one Groq key for everything) with a CLOSER2HOME_SPEECH_MODEL override.
- **Bug caught by the suite on first run:** speech.py called llm.load_settings positionally; its
  first positional parameter is `provider`, so a Path bound there and crashed deep inside llm.py
  with a confusing AttributeError. Fixed at the call site (keyword argument). Hardening note for
  later: load_settings could type-check `provider` to make that failure mode self-describing.
- **Live transcription proof:** macOS `say` -> afconvert WAV (232,888 bytes) -> Groq
  whisper-large-v3 returned: "This is a closer to home voice transcription test for clinical trial
  matching dictation." - word-perfect except the model spelled out "closer2home" as "closer to
  home", which the team considers appropriate branding. No key material printed.
- **Tests:** +9 fake-opener speech tests; 155 green. UI wiring (st.audio_input dictation for
  clinician intake and patient questions) lands in Phase 5 per plan.

## 2026-12-15 — Phase 5a: clinician intake sources + selection workflow (keep up to three)

- **Task:** Start Phase 5 per owner go-ahead ("lets start phase V"), first increment = the
  clinician side of the P4 product direction: profile source choice (adjudicated vignette vs
  custom note), note upload (.txt/.pdf/.docx per §12 item 15), voice dictation via the approved
  Groq whisper path, and selection of up to three keeps from ranked results.
- **Built:** `src/closer2home/uploads.py` - extract_upload_text with lazy pypdf/python-docx
  imports (library core stays stdlib-only; missing deps fail loud with install guidance),
  legacy .doc explicitly refused per the §12 item 15 flag, empty extractions fail loud.
  `scripts/clinician_app.py` restructured: sidebar profile-source radio; custom-note intake
  (file uploader, st.audio_input dictation -> speech.transcribe, editable text area, extraction
  via intake.extract_profile with model-extraction labeling everywhere); selection workflow
  (checkboxes on the top-10 ranked rows, cap of three enforced by disabling unchecked boxes and
  a guard on append; unchecking is the only removal path so widget state and the kept list can
  never desynchronize; each new ranking run resets the selection; source switching clears keeps
  and their widget states). Analysis results now persist in session state across reruns - this
  also fixes a Phase 3c flaw where any unrelated widget interaction wiped the rendered results.
- **Bug fixed while wiring:** the anchor-inclusion guard would raise StopIteration on empty
  anchors (custom-note mode has no answer-key anchors); guarded with `anchors and ...`.
- **Dependencies:** pypdf + python-docx added to the `app` extra and dev group (uv.lock updated;
  CI installs them via `uv sync --frozen`). Library core remains stdlib-only by design.
- **Tests:** +11 (uploads: real hand-built PDF bytes with computed xref offsets, real in-memory
  DOCX, txt roundtrip, unsupported/empty/bad-UTF8 fail-loud paths; AppTest: custom-note source
  toggle renders uploader + text area). 166 green. Selection-widget behavior is Streamlit runtime
  state - verified by headless launch (health HTTP 200) and design reasoning, not unit tests;
  full click-through happens in the browser during Phase 5b/verification.
- **Not done yet (Phase 5 remaining):** patient view (selected keeps or honest no-match-within-
  distance message; typed/spoken questions through the qa.py gate), theming/styling, guided-tour
  streamlit_app.py per §8 beats, data/demo_seed/ subset + Community Cloud deploy, full evaluation
  run with dates/commits.

## 2026-12-15 — Phase 5a flaw verification (empirical) + regression locks; Phase 5b patient view

### Flaw verification (owner request: "check and verify the two flaws noted")

- **Flaw 1 (StopIteration on empty anchors) - REAL, reproduced.** Git history (commit
  1656527, lines 192-195) shows the unguarded `next(iter(sorted(anchors)))`; a reproduction
  script raised StopIteration with empty anchors exactly as predicted. Fix verified: the guard
  is safe on empty anchors and still appends a missing anchor when one exists. Made permanent:
  the decision was extracted into pure `_anchor_candidates()` (no streamlit calls) and locked by
  three unit tests in tests/test_clinician_app_internals.py (module imported via importlib;
  main() is __main__-guarded so bare-mode import is safe).
- **Flaw 2 (results vanished on any rerun) - REAL, structural evidence confirmed.** Git history
  shows `_run_analysis` was called only inside the Run-click branch in the Phase 3c structure.
  Fix verified behaviorally: AppTest supports session_state writes, so tests now pre-seed a fake
  persisted analysis, render it, trigger an unrelated widget interaction (number_input change),
  re-run, and assert the ranking table + five selection checkboxes survive - the old structure
  would have wiped them. A second behavioral test drives the selection workflow itself: three
  keeps honored through the UI path, a fourth blocked by the append guard even if a disabled
  widget is forced, unchecking removes (the only removal path, so widget state and the kept list
  cannot desynchronize).
- **Hygiene fix found while verifying:** streamlit 1.68 deprecates `use_container_width`
  (removal date already passed); replaced all three occurrences with `width="stretch"`.

### Phase 5b: patient view (same session by design)

- **Built into scripts/clinician_app.py** (docstring updated; the guided-tour streamlit_app.py in
  Phase 5d will wrap this flow per §8): sidebar View radio (Clinician | Patient). Keeps live in
  this browser session's state, so a separate patient app could not see them without a persistence
  layer v1 does not have - same-session is the honest design for the demo.
- **Patient view contents:** kept trials (or an empty state that says "No match results to show"
  and explicitly refuses to imply a distance filter that does not exist yet - ranking matches on
  diagnosis only until the town-coordinate decision below); per-trial "Explain this trial" button
  running label_trial + explain_match live with the session's clinician confirmations, disclosing
  measured reading grade (band 6-8) and model-generated status; gated Q&A - typed or dictated
  (st.audio_input -> speech.transcribe) questions answered through qa.answer_question with
  KeepGateError refusals shown honestly as design behavior, not failures. Patient config probe
  checks chat + store only (embeddings are irrelevant to this view).
- **Tests:** +3 render-level AppTest tests (honest empty state incl. the "diagnosis only" caption;
  kept trials render from session state with explanation button offered; custom-note patient mode
  guides back to the Clinician view instead of crashing). 174 green. Network paths (explain, ask)
  stay manual/browser-verified - their library behavior is already locked by the qa/explain/
  labeling suites. Headless launch re-checked: health HTTP 200, clean log.

### Open decision for the owner (not built unilaterally)

"Within chosen distance" needs a center point and v1 has no town coordinates. Options:
(a) small committed town table for vignette towns, fail-loud on unknown - recommended for v1
determinism; (b) runtime geocoding dependency - nondeterministic, network-dependent; (c) per-
vignette coordinates in the answer keys - cleanest provenance but a schema change that ripples
through validation tests and re-adjudication. Awaiting owner choice before implementing.

## 2026-12-15 — Distance search shipped per owner spec (profile town center, slider to 2000 mi)

- **Owner decision:** distance based on a central point from the profile's City+State; selectable
  distance via slider up to a maximum of 2000 miles; straight-line measurement from patient
  city+state to trial sites with the nearest site selected per trial. Implemented as specified.
- **Coordinate provenance:** the Census street-address endpoint rejected bare city names (all ten
  NO MATCH - documented attempt), so coordinates were retrieved from OpenStreetMap Nominatim place
  lookups (one request per town, rate-limited per their policy) and committed as a static table in
  `src/closer2home/geo.py`. Every display name was verified against its county/state at build time
  (e.g., Mexico MO resolved to Audrain County - not another state's Mexico). No runtime geocoding
  dependency; demos stay deterministic. A consistency test fails loudly if a future vignette town
  is missing from the table.
- **Data-driven slider default:** probed all ten adjudicated anchors' nearest-site distances from
  their town centers: 70 mi (Sebring FL) to 508 mi (Burney CA -> NCT07229339). Default set to 550 -
  the smallest round value covering every anchor out of the box; rationale in a code comment.
- **Critical wiring catch (pre-flight, not live):** the app's trial rows never carried site data,
  so enabling radius filtering would have silently excluded EVERY trial (no coordinates to measure).
  Fixed by attaching coordinate-bearing sites from the store before filtering - exactly the silent
  degradation class this project exists to prevent, caught in review before it shipped.
- **Anchor semantics:** `_anchor_candidates` evolved into radius-aware `_anchor_visibility` (pure,
  unit-locked): an anchor within radius but past the candidate cap is appended so expectation-vs-live
  stays visible; an anchor beyond the selected radius is REPORTED via st.info with its distance,
  never smuggled past the filter. The flaw-1 StopIteration lock carries over - iterating a mapping
  cannot raise it by construction.
- **Unknown towns fail loud:** unresolvable profile location appends a visible problem (run disabled)
  naming geo.py as the fix path; no silent diagnosis-only fallback.
- **UI honesty updates:** ranking table gained a nearest-site-miles column; disclosure footer states
  the search parameters and that coordinate-less trials are excluded when a radius is set; the
  patient-view empty-state caption's "pending increment" wording was removed (it would have been
  false) and now describes the shipped behavior plus the last run's search context.
- **Tests:** 182 green (+5 geo incl. the vignette-table consistency lock, internals suite rewritten
  for _anchor_visibility with 5 locks, +1 slider spec test; fixture/caption updates). Headless
  launch re-checked: health HTTP 200, clean log. Live click-through of radius filtering remains
  browser work (network path); distance semantics themselves are library-tested since Phase 3a and
  the anchor probe ran against real store data offline.

## 2026-12-15 — Phase 5 optimization batch: demo login gate, location override, live slider, distance map

- **Owner request (verbatim intent):** manual city/state selection for custom notes or when a note lacks
  location; slider changes trigger out-of-distance warnings without re-running labeling; a map of the patient
  town + trial points with the distance radius shown; demo logins (PROVIDER/Provider1 sees all patients or
  enters his own; PATIENT01../Patient1.. see only their own data and selected trials) - "lets start here before
  making other changes." All four implemented.
- **Handoff continuation:** the previous agent session ran out of context mid-build, leaving uncommitted
  geo/auth/test patches at `5 failed, 10 passed`. Diagnosed on resume: (1) `geo.resolve_town_coords` folded state
  codes to lowercase per repo convention (`schema._STATES` stores 'al') while TOWN_COORDS keys are uppercase -
  every lookup returned None; fixed with `.upper()` on the resolved code. (2) `auth.verify_credentials` did not
  strip password whitespace despite its docstring promising it. Both fixed; auth+geo green at 15/15 before the
  app was touched.
- **Auth (`src/closer2home/auth.py`, new):** DEMO_ACCOUNTS built programmatically (PROVIDER + PATIENT01..10 ->
  C2H-01..10); `verify_credentials` exact-match, surrounding whitespace stripped, returns a record WITHOUT the
  password. Honesty disclosure lives on the login screen: hardcoded synthetic credentials, no hashing/rate
  limiting/real security, must never guard real patient data.
- **App restructure (`scripts/clinician_app.py`):** session `auth` gate before any app content; logout wipes ALL
  session keys (leakage lock in tests); patient logins render only their own case's gold profile and keeps with
  zero clinician controls (test-locked). Keeps moved from a single `kept_trials` list to `keeps_by_patient` keyed
  by vignette id or "custom"; keep/confirm/explain widget keys scoped accordingly - this also fixed a latent leak
  where confirmation checkboxes were shared across patients in one session.
- **Location override:** `_location_override()` renders search-center city/state inputs (keys scoped per patient,
  prefilled from the profile); state accepts full names or postal codes; overrides move the search center only and
  never mutate the stored profile; a visible "overridden by clinician" caption appears when they differ.
- **Live slider:** `_render_analysis` compares the live `radius_slider` value against the persisted run radius -
  narrower marks beyond trials in the ranking table, blocks new keeps past the current radius, and warns; wider
  shows an info prompting a re-rank. Zero network: everything renders from session state (test-locked at 350 mi
  against a 1000-mi run).
- **Map:** ranked entries now persist `nearest_lat`/`nearest_lon` (inline min over attached sites via
  `store.haversine_miles`; rank.py's tested API untouched) plus analysis-level `center_lat`/`center_lon`.
  `_render_distance_map` draws a PolygonLayer ring at the CURRENT slider radius (`geo.circle_polygon`, spherical
  Earth R=3958.7611 matching store), and a ScatterplotLayer with town + nearest sites colored green/red in/out of
  radius; zoom banded by radius. Analyses without coordinates show a visible "map unavailable" caption instead of
  an empty misleading map. No new dependencies (pydeck ships with streamlit).
- **Tests:** 201 green (182 before the batch: +7 auth, +3 geo state-folding/circle, net +9 app tests - login gate
  block/unlock/reject/logout-wipe, per-patient keep scoping, patient isolation, location-override prefill and
  resolvability, narrow/widen slider feedback). Headless launch re-checked: health HTTP 200, clean log. Live
  browser click-through of the map canvas remains manual work (pydeck does not render under AppTest).

## 2026-12-16 — Education-mode Q&A approved and shipped (feasibility memo items 1-5)

- **Owner question:** can the patient-side model answer concept questions absent from trial data
  (e.g., "what does CAR-T mean?" under NCT06096038)? Feasibility memo delivered first, nothing implemented;
  owner then approved items 1-5 including the explicit-intent checkbox.
- **Design:** grounded-only Q&A stays the default. The checkbox routes a question to education mode:
  deterministic scope refusal before any network call (personal treatment decisions, dosing, urgent
  symptoms), concept-only prompt at grade 6-8 with no citations, one bounded correction attempt against a
  directive-advice guard backstop, downward-only readability rewriting bounded by explain.MAX_REWRITES.
- **Provenance discipline:** education answers always carry the disclosure badge plus measured reading
  grade; grounded answers keep citation captions. The two answer types are never blended or unlabeled.
- **Honesty caveat recorded in ARCHITECTURE §12 item 18:** model medical knowledge can be wrong or
  outdated; mitigations reduce but do not eliminate hallucination risk in patient-facing text.
- **Tests:** test_qa.py +8 (pre-network refusal with zero client calls, scope pass-through, prompt rules,
  clean first try, one-correction path, surviving-violation raise, bounded rewrite count, disclosure string);
  AppTest lock for the scoped default-off checkbox. Full suite green at commit time.

## 2026-12-16 — Community Cloud deploy readiness: secrets bridge, live CT.gov store, dep manifest

- **Owner goal:** a live Streamlit Community Cloud app reaching ClinicalTrials.gov up to the minute,
  tunable after deployment. Feasibility verified against current docs first: private repos ARE supported
  (read-only deploy key; repo-admin permission required), secrets paste into Advanced settings and read
  via st.secrets, dependency file priority is uv.lock > ... > requirements.txt.
- **Dependency decision:** runtime deps moved from the `app` extra to main `[project.dependencies]`.
  SCC's uv sync does not guarantee optional extras; an extra would deploy an app missing streamlit/
  pypdf/docx/folium. Library core still imports stdlib-only (tests' importorskip guards unchanged).
- **Secrets bridge:** cloud.apply_secrets copies st.secrets into os.environ for keys not already set
  (existing env wins; blanks skipped); llm/embeddings/speech already read environ first, so no library
  loader changed. Pure + unit-tested with explicit environ dicts.
- **Live store layer:** _ensure_trial_store refreshes from the CT.gov v2 API when missing/stale
  (15-min TTL via file mtime), capped at 400 studies for cold start, then harvest_by_ids upserts every
  adjudicated anchor by id - misses reported as warnings. Offline opt-out env var; autouse conftest
  fixture keeps the whole suite off-network. Stale-continuation and no-store paths both fail loud.
- **Verification:** live API proof run (5-study walk, anchor NCT07229339 upserted by id with true title);
  suite green at commit time; headless launch re-checked offline.

## 2026-12-16 — Owner correction of agent model attribution; living docs updated

- **Owner correction (verbatim intent):** the "(model: Claude)" self-attribution in earlier log
  entries and in data/README.md is incorrect. The agent sessions on this repo run through the LM
  Studio Bionic agent using Qwen4 35B A3B UD - Q8_K_XL with reasoning on, inference local on an
  Apple MacBook Pro M5 Max (128 GB unified memory).
- **Action taken:** correction notice added at the top of this log; ARCHITECTURE §11 now states the
  standing agent configuration; data/README.md provenance line corrected. Past entries were NOT
  edited - the append-only protocol stands, and the notice supersedes their model attributions.
- **Going forward:** every new entry in this session series records the accurate tool/model line.

## 2026-12-16 — Dark-mode paint pins, toggle switch widget, self-healing store freshness

- **Owner reports (deployed Community Cloud):** dark mode left the app shell white while inputs
  and tables took dark tokens + cream text (white-on-white washout); Theme control should be a
  slider-style toggle, not radio dots; anchor warning persisted with "(Store path this session:
  no live refresh ran this session)".
- **Dark-mode root cause:** deployed Streamlit builds can ignore the bare :root variable for the
  app shell (version drift vs local 1.68). Fix pins concrete selectors ([data-testid="stApp"],
  stAppViewContainer, stMain, section.main) with !important per mode; zebra rows switched from a
  translucent alpha to the solid token (alpha washed cream text out); widget-label color guards
  added. Test locks the pins in both modes.
- **Toggle:** native header now uses st.toggle ("Dark mode") writing the same session key; radio
  dots removed per owner spec. Tests updated to at.toggle.
- **Store self-heal:** freshness now considers usability, not just mtime - a partial/empty store
  from an earlier failed harvest forces a refresh attempt on every visit until anchors are present
  (the exact failure mode behind the persistent anchor warning); complete+fresh stores still skip
  network. Diagnostics caption/summary populated on every path so deployed failures stay legible.
- **Tests:** 244 green (+3: toggle behavior, react-fallback via toggle, self-heal refresh/skip
  paths with live-mode opt-out of the offline fixture; +1 CSS pin lock).

## 2026-12-16 (night) — Phase 5 styling batch complete; dark-mode saga closed; session summary

- **Tool:** LM Studio Bionic agent (Qwen4 35B A3B UD - Q8_K_XL, reasoning on), local inference
  on MacBook Pro M5 Max 128GB, per the correction notice at the top of this log.
- **Shipped and verified this session:** brand-guide palette + light/dark theming (tokens in
  `src/closer2home/theme.py`, WCAG contrast locks); verdict icon boxes both views; button-gated
  criterion labels; folium OSM distance maps (clinician + patient views) after pydeck TileLayer
  proved unimplemented in the installed bundle; React branded header bar (opt-in via
  `CLOSER2HOME_REACT_HEADER=1`) with native Streamlit bar as default after SCC could not fetch
  component assets; education-mode Q&A with provenance badges and scope refusals; Community Cloud
  deploy readiness (secrets bridge, live CT.gov refresh with anchor self-heal, streamlit pinned to
  the tested 1.68.0); build-stamp footer/sidebar for deploy-freshness confirmation.
- **Dark-mode saga - root causes found in order:** (1) toggle desync: header read mode before
  writing it on the click run; fixed with an on_change callback committing state pre-render.
  (2) `?theme=` seeding placed after the auth gate, so logged-out pages never seeded. (3) The
  verification gap that let four rounds of blind CSS fixes fail: AppTest cannot see cascade
  outcomes and headless --dump-dom cannot see client-rendered DOM; closed by committing
  `scripts/render_check.py` (real browser session via Playwright + Chrome, probes style nodes,
  injected primary token, computed body/stApp backgrounds per mode). (4) Version drift: pyproject
  allowed streamlit>=1.68 so SCC could resolve untested builds; pinned ==1.68.0 - deploy what we
  verify. Owner confirmed dark mode working on the deployed app at build i.
- **Open issue carried to tomorrow (owner-reported, not yet diagnosed):** flipping the theme
  toggle while a ranking/labeling run is in flight interrupts that run. First investigation step:
  extend render_check's logged-in scenario to click the toggle mid-run and observe; candidate
  fixes include disabling the toggle while an analysis run is active or queueing the mode change
  until the run completes. Recorded in ARCHITECTURE §12 Open items.
- **Suite state at session end:** 248 tests green; CI success on every commit pushed tonight.

## 2026-12-21 — Demo logins dropdown + cost-safety documentation and caps

- **Tool:** LM Studio Bionic agent (Qwen4 35B A3B UD - Q8_K_XL, reasoning on), local inference
  on MacBook Pro M5 Max 128GB, per the correction notice at the top of this log.
- **Owner request:** README to include the demo logins with assurance that other people using them
  cannot inflict monetary charges; sign-in page to carry a "Demo Logins" section dropdown with
  PROVIDER and the PATIENT accounts.
- **Cost analysis (stated plainly in README):** CT.gov is free/keyless; Groq and Gemini bill
  nothing on free tiers without a payment method, so the no-charge guarantee is conditional on the
  deployment's secrets holding free-tier, billing-disabled keys - a configuration fact code cannot
  verify remotely. Owner checklist included (separate demo keys, no card on file, dashboards).
- **Implementation:** `src/closer2home/usage.py` budgets (40/session, 1500/day/container, visible
  loud pauses) wired into every chat closure and both voice-transcription sites via
  `_guarded_chat_client`; sign-in page restructured - "Demo Logins" expander above the credential
  fields, dropdown fills username/password inline on change (widget on_change callbacks never fire
  under AppTest or offline runs, so inline fill is the testable path); selecting the default
  PROVIDER also fills (seed-and-fill), because seed-without-fill made the default a no-op.
- **Findings worth keeping:** DEMO_ACCOUNTS records carry password/role only - the username is the
  mapping KEY (first fill attempt raised KeyError); AppTest set_value is unreliable when repeated
  on the same widget in one instance, so dropdown tests use one fresh instance per selection.
- **Tests:** 256 green (+5: budget caps/day isolation/README lock, dropdown listing, provider and
  patient fills incl. full sign-in through the filled credentials).

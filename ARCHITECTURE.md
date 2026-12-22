# closer2home — Architecture Plan

Status: draft v2 · December 14, 2026 · Author: Cameron Wilson (solo)
Repo: github.com/cgwilson29/closer2home (private for now; designed to be safe to make public)
Context: **personal portfolio project.** The CAI 5724 AI Design Project Guidelines are used as
the quality bar, not as deadlines or course constraints. No collaborators, no imported history.

---

## 1. What this project is

A prescreening assistant for community and rural oncology practice: given one synthetic
patient profile and a frozen snapshot of recruiting U.S. cancer trials, closer2home ranks
trials, labels every eligibility criterion met / not met / uncertain with visible evidence,
explains results in plain language (target Flesch-Kincaid grade 6-8 band), and answers
patient questions once a clinician has kept between one and three matching trials (owner
product direction, P4 review 2026-12-15). It is a prescreening aid — never an eligibility
determination.

Blank-slate solo rebuild. Nothing is copied from the group project; its failures are treated
as requirements here (single branch with CI from day one, fail-loud model config, evaluation
before interface polish, tight scope). As portfolio work, the repo itself is part of the
deliverable: clean history, honest docs, reproducible demo.

## 2. Requirements → design mapping

Guideline components, adapted to a self-paced portfolio build:

| Guideline component | How closer2home meets it |
|---|---|
| Functional AI prototype addressing a real health problem, clearly motivated | Matching + honesty kernel + plain-language explanation; problem framed from rural/community trial-search burden (manual chart review, unreadable summaries) |
| All user-created files on GitHub; recreatable from the repo | This repo is the single source of truth; CI runs tests on every push; uv lockfile; quickstart tested on a clean clone; demo store regenerates from committed seed data or `scripts/harvest.py` |
| Interactive demo: self-contained, publicly accessible web app, ~10 minutes, explains background/significance, encourages exploration | Streamlit guided-tour mode (§8) deployed free on **Streamlit Community Cloud** as a public app; local quickstart for anyone who clones |
| Presentation-quality narrative and AI design rationale | This document + per-module docstrings are the source of truth for explaining the build to reviewers; README carries the 2-minute version |
| Final report structure (Abstract, Introduction, Methods, Results, Discussion, Responsible Deployment Plan, AI Teaming Log, contributions) | Each section maps to a repo artifact: README+eval summary → Abstract; docs/problem-statement.md → Introduction; this file + data provenance → Methods; evaluation run outputs → Results; limitations/next steps → Discussion; docs/deployment.md → Responsible Deployment Plan; docs/ai-teaming-log.md → AI Teaming Log; contributions → solo line ("all work by Cameron Wilson, AI-assisted per log") |
| Milestone discipline (60% of course grade) | Self-imposed phase gates (§10): every phase ends in a working, tested, documented artifact — the same cadence without the deadlines |
| GitHub hygiene: no large datasets or sensitive files; access directions instead | Trial store never committed; small synthetic demo seed is committed (text format); secrets blocked by .gitignore from day one; `data/README.md` gives regeneration directions |
| AI assistance documented; author responsible for all content | AI Teaming Log protocol (§11), maintained from the first session onward |
| Responsible data use: public/de-identified/synthetic only; provenance documented | ClinicalTrials.gov API v2 (public) + freshly authored synthetic vignettes; no PHI, no workplace data; provenance in `data/README.md` and report Methods |

## 3. Scope discipline

**In v1:** trial harvest + local store · intake extraction from notes/forms · deterministic
honesty kernel · ranking with criterion-level labels · plain-language explanation with a
readability check · keep-gated text Q&A with citations · evaluation harness against answer
keys · Streamlit demo tutorial · CI · docs.

**Deferred out of v1 (each traces to a group-project lesson):**

| Deferred | Why |
|---|---|
| Patient/provider logins, multi-patient records store | Auth complexity without clinical payoff for a solo prescreen demo; revisit only if the narrative needs two views |
| Voice input/output (Web Speech) | Partial in the group build; stretch goal after v1 evaluates clean |
| FHIR / C-CDA parsing, pill-bottle photos | Classic scope creep — diluted effort in the group build |
| Expanded-access suggestions | Needs a public listing source and its own honesty rules; next-steps material |
| Vector database (Qdrant etc.) | SQLite + embeddings is sufficient at this scale |

## 4. Architecture

```
ClinicalTrials.gov API v2
        │  scripts/harvest.py (paginated, retrieval-date stamped)
        ▼
SQLite trial store ────────────── regenerated; never committed in full
        ▲                        (public demo seeds from committed subset, §8)
        │
rank.py: prefilter (status/type/radius) → statement-embedding similarity
         → numeric honesty kernel → criterion labeling (met/not met/uncertain)
        ▲
intake.py: notes or form → structured profile (unstated fields stay blank)
        │
        ▼
Streamlit app ── explain.py (plain language, F-K band 6-8 check)
             └── qa.py (after a clinician keeps 1-3 trials; citations required)
```

| Module | Responsibility | Hard rule | Tests first? |
|---|---|---|---|
| config.py | Provider/model/embedding settings from env or secrets file | Fail loud at startup if unconfigured — no silent mock fallback | yes |
| harvest.py | CT.gov API v2 → SQLite; stamps retrieval date per record | Frozen snapshot per evaluation run | yes (mock HTTP) |
| store.py | Queries: diagnosis, radius/distance, pagination | Straight-line miles documented as such | yes |
| intake.py | Free text/form → profile via LLM prompting | Unstated fields stay blank; no imputation | yes |
| kernel.py | Deterministic numeric + evidence rules (§6) | Pure Python; never calls a model | yes — before any LLM code exists |
| rank.py | Prefilter, similarity, labeling pipeline | Similarity can never flip a failed cutoff to met | yes |
| explain.py | Plain-language rewrite of match results | Flesch-Kincaid band 6-8; downward-only bounded rewrite loop; below-band flagged honestly, never forced upward | yes |
| qa.py | Answers about the clinician-kept trials (1-3) only | Refuses outside one-to-three keeps; cites sources ([trial:<nct>] / [profile:<field>]); blocks "you qualify" claims | yes |
| speech.py | Voice-to-text for dictation and patient questions (Groq whisper, owner-approved) | Fail loud on empty transcript; key never in errors; injectable opener | yes |
| geo.py | Town-center coordinates for distance search (owner spec Dec 15) | Committed static table with provenance; unknown towns fail loud in-app; no runtime geocoding dependency | yes |

**Stack:** Python 3.12+ (Community Cloud deploys on its offered version and cannot change it
later — target 3.12 compatibility) · uv (lockfile committed) · Streamlit · SQLite · pytest +
GitHub Actions · **provider-agnostic OpenAI-compatible client pointed at public online model
APIs** (decision December 14: no university/NaviGator-style services; specific provider and
models to be chosen later — §12).

## 5. Data plan and responsible use

- **Trials:** ClinicalTrials.gov API v2, public. Query: condition `cancer`, RECRUITING, US,
  pageSize 100, paginated. Every record carries its retrieval date; each evaluation run
  freezes one snapshot and records the date in results. The full store is never committed —
  `data/README.md` gives regeneration directions (guideline requirement).
- **Patients:** freshly authored synthetic vignettes for this project only — decision
  December 14: no adaptation of the group project's vignettes, clean solo provenance. Each
  vignette = input (clinician narrative, structured form, or first-person description) +
  gold profile + answer key with criterion labels and expected behaviors, including at least
  two no-eligible-trial cases. Authoring method and any AI assistance are logged (§11).
  No PHI, no workplace data, ever.
- **Secrets:** API keys via environment variables or `.streamlit/secrets.toml` — both
  git-ignored from the first commit; on Community Cloud they live in the dashboard Secrets
  field, never in the repo.

## 6. Honesty kernel specification (non-negotiable)

| Situation | Output |
|---|---|
| Field missing from input | stays blank / uncertain — never imputed |
| Fact not confirmed by a clinician | uncertain |
| Conflicting values | every span kept, status uncertain until resolved; resolution keeps original evidence + new fact |
| Unit mismatch between value and cutoff | uncertain (no silent conversion) |
| Failed numeric cutoff | **not met** — similarity or LLM judgment can never override |
| Prose criterion without labeled evidence | uncertain |

The kernel is deterministic, pure Python, and lands in the repo with its test suite before
any model-calling code exists. This ordering is deliberate: it was the group project's one
fully-successful design decision, and this rebuild keeps it first.

## 7. Evaluation plan

Answer-key scoring over the vignette set, reporting only from actual runs (date + commit):

- **Field-level extraction:** correct / correct-blank / missed / added-unstated / invented
- **Criterion-level:** agreement with answer keys; wrongly-favorable rate (the safety metric)
- **Ranking:** recall of reference trials in top-k
- **Honesty cases as automated tests:** missing field, conflict, failed cutoff, empty result
  list, no expanded-access list

No precision/recall/F1 numbers appear anywhere until a real run produces them. For portfolio
credibility, fewer numbers with provenance beats impressive numbers without it.

## 8. Demo tutorial (~10 minutes) and hosting

| Min | Beat |
|---|---|
| 0:00–1:30 | Problem and significance (rural/community gap; unreadable summaries) |
| 1:30–3:00 | How the system works; why the honesty kernel is the design's center |
| 3:00–5:30 | Live run on a preset vignette: profile → ranked trials → criterion flags |
| 5:30–7:00 | Show a failed numeric cutoff staying not met; show an uncertain field |
| 7:00–8:30 | Exploration beat: change one supported input, re-run, compare |
| 8:30–9:30 | Plain-language explanation + keep-gated question with citations |
| 9:30–10:00 | Limitations and next steps — said out loud, not buried |

**Hosting decision (December 14, verified against current docs):**

- **Live app → Streamlit Community Cloud** (share.streamlit.io). Free; connects to GitHub
  repos public *or* private; unlimited free **public** apps (one private app allowed);
  auto-redeploys on push; secrets pasted into the dashboard. Limits: ~0.078–2 CPU cores,
  690 MB–2.7 GB RAM, sleeps after 12 h without traffic (wakes in seconds — fine for
  portfolio traffic), US hosting, `streamlit.app` subdomain. Python version is fixed at
  first deploy → target 3.12 compatibility.
- **Public demo data:** the app seeds its SQLite store at startup from a small committed
  synthetic subset (`data/demo_seed/`, text format — diffable and reviewable), so the public
  demo is instant, deterministic, and within free-tier memory. Full harvest stays a local /
  evaluation-time operation via `scripts/harvest.py`.
- **Personal portfolio site → GitHub Pages** (simplest: same account, static, free) with an
  optional upgrade path to **Cloudflare Pages** later for a custom domain and faster global
  CDN. The site links the live demo, embeds screenshots/GIFs, and carries project write-ups.
- **Rejected options (as of Nov 2026):** Hugging Face Spaces — built-in Streamlit SDK
  deprecated for new free personal accounts; Docker Spaces require PRO ($9/mo). Render free
  web service — works but sleeps after 15 idle min (~1 min cold start) and its ephemeral
  filesystem fights the SQLite design. Railway/Fly.io — effectively paid now. AWS (Amplify,
  App Runner, EC2, Lightsail) — cost-management overhead with no free-tier advantage for a
  static site + one Streamlit app; revisit only if the project grows a real backend.

## 9. Repository layout

```
closer2home/
├── README.md              # problem, quickstart, recreate-from-repo directions, demo link
├── ARCHITECTURE.md        # this plan
├── pyproject.toml / uv.lock
├── .github/workflows/ci.yml    # pytest on every push
├── src/closer2home/       # config harvest store intake kernel rank explain qa
├── data/
│   ├── README.md          # provenance + regeneration directions (no large files)
│   ├── demo_seed/         # small synthetic trial subset for the public demo (committed, text)
│   └── vignettes/         # fresh synthetic inputs, gold profiles, answer keys (committed)
├── scripts/               # harvest.py evaluate.py seed_demo.py
├── tests/                 # kernel + honesty cases first; then intake/rank/explain/qa
├── streamlit_app.py       # the demo tutorial itself
└── docs/                  # ai-teaming-log.md deployment.md evaluation-report.md problem-statement.md
```

## 10. Phases (self-imposed quality gates)

| Phase | Deliverable | Portfolio hook |
|---|---|---|
| 0 — done | Repo, scaffold, this plan, CI skeleton | clean history from commit one |
| 1 | Harvest + store + kernel + tests green in CI | "works without errors"; appropriate complexity |
| 2 | Fresh vignettes + answer keys + intake extraction + eval harness v1 | preliminary results with provenance |
| 3 | Ranking + criterion labels + clinician view in Streamlit | tag a v0.5 release — visible improvement arc |
| 4 | Plain-language explanation + keep-gated Q&A | both sides of the problem addressed |
| 5 | Demo tutorial polish + Community Cloud deploy + full evaluation run | public, accessible demo; results with dates/commits |
| 6 | Report-style writeup from artifacts; Teaming Log finalized; portfolio site page | every report section maps to a repo artifact (§2) |

No external deadlines; each phase still ends in something runnable, tested, and documented.

**Owner product direction (Cameron Wilson, P4 review, 2026-12-15):**
- Patient-facing simplification targets the Flesch-Kincaid **grade 6-8 band** (implemented).
- Clinician selects **up to three** matching or closely-matching trials; the patient side shows
  the selected one-to-three trials, or an honest "no match results within the selected distance"
  message. The library gate is updated now (qa.py accepts one-to-three keeps); the selection
  workflow and patient view land in Phase 5's demo tutorial unless pulled earlier by owner request.
- Clinician intake accepts **clinical note upload for text scraping** (the intake.py path exists;
  file-parsing UI is Phase 5; formats decided December 15: plain text + PDF + DOC/docx, legacy .doc
  pending assessment) and **voice input** Dragonfly-style - Groq whisper approved by owner sign-off
  December 15 (§12 item 14); speech.py transport shipped and live-proven, UI wiring in Phase 5.
- Patient side offers **typed or spoken questions** answered about the selected trials (qa.py is
  ready; speech-to-text rides the same whisper decision).

## 11. AI Teaming Log protocol

Every agent-assisted session gets one entry in `docs/ai-teaming-log.md`: date, tool/model,
task requested, what was verified by hand afterward, what was rejected and why. The log is
written during the work, not reconstructed — it feeds the writeup's AI Teaming Log section
and the project's honesty story directly. This rebuild is agent-assisted; the log starts
with the December 14 planning sessions.

Standing agent configuration per owner (corrected 2026-12-16): LM Studio Bionic agent; model
Qwen4 35B A3B UD - Q8_K_XL with reasoning on; inference local on an Apple MacBook Pro M5 Max,
128 GB unified memory. Earlier log entries' "(model: Claude)" self-attributions were incorrect
and are superseded by the correction notice at the top of `docs/ai-teaming-log.md`; those past
entries remain unedited per the append-only protocol.

## 12. Decisions log and open items

**Resolved December 14:**
1. Personal portfolio context — guidelines as quality bar, no course deadlines (§1, §10).
2. Model access: public online model APIs only; no university/NaviGator-style services (§4).
3. Vignettes: freshly authored for this project; no adaptation of group vignettes (§5).
4. Hosting: Streamlit Community Cloud (public app) + GitHub Pages portfolio site, with
   Cloudflare Pages as the custom-domain upgrade path; AWS not now (§8).

**Resolved December 14 (evening), after the first live Groq run:**
5. Provider selected: **Groq**, model `openai/gpt-oss-120b` (qualified IDs required — bare
   names 404). OpenRouter stays wired as a fallback; keys live in git-ignored `.env`.
6. Prompt contract tightened (`intake.CONTRACT_RULES`): bare values only, canonical sex
   terms, controlled `cancer_type` vocabulary, stage/diagnosis conventions.
7. `cancer_type` = primary site/organ system for all major cancers; the clinical hierarchy
   stays spread across `diagnosis` (histology), `biomarkers` (subtype), `stage` (§5).
8. Sex alias normalization approved (`schema.SEX_ALIASES`: f/F → female, m/M → male) and
   comparison rules R1–R6 defined in `evaluate.py` + `data/README.md`. No rule converts
   units, imputes missing data, or resolves conflicts.

**Resolved December 15 (round 2):**
9. List-field phrase normalization implemented as comparison rule R6 (assay annotations and
   descriptor words stripped; negations collapsed); disease_status precedence adjudicated
   (metastatic > recurrent > progressive > newly diagnosed > stable) and stated in the prompt
   contract; C2H-09 granularity confirmed (single minimal entity; narrative context is not a
   status term). Details and residual limits: `data/README.md`.
10. disease_status nodal clarification adjudicated and implemented (round 3, December 15): nodal
    involvement alone = recurrent; "metastatic" reserved for stated distant spread.
11. Embedding provider selected December 15: **Google Gemini `gemini-embedding-001`** (free tier,
    no card) over local sentence-transformers (~2GB dependency) and other free cloud options.
    Accepted limitations, documented in docs/ai-teaming-log.md: free-tier data-use policy; opaque
    per-project quotas (visible only in AI Studio); model-deprecation risk (pinned default plus
    CLOSER2HOME_EMBED_MODEL override); vectors are provider-specific but regenerable by design.
    Phase 3a ships the client and ranker with fake-embedder tests; live smoke runs when the owner
    adds GEMINI_API_KEY to .env.
12. Explanation/Q&A model (December 15): v1 wires both to the same Groq client as intake
    (gpt-oss-120b) - one provider, one key, free tier covers demo scale; clients are
    injectable and config-swappable, so a different model stays a one-line change.
13. P4 owner review (December 15): patient-facing readability targets the Flesch-Kincaid
    grade 6-8 band with downward-only bounded correction (below-band results are flagged,
    never forced upward); the keep gate relaxed from exactly-one to clinician-selected
    one-to-three trials. Both implemented in explain.py/qa.py and tested.
14. Voice input provider (December 15, owner sign-off "go for launch"): Groq whisper on the
    project key - `whisper-large-v3` default, `CLOSER2HOME_SPEECH_MODEL` override (e.g.,
    `-turbo` for latency-sensitive use). Library client shipped in speech.py with fake-opener
    tests and a live transcription proof; UI wiring (st.audio_input dictation) lands in Phase 5.
15. Note-upload formats (December 15, owner decision): plain text + PDF + DOC/docx. Legacy .doc is
    flagged for Phase 5 assessment - the binary format needs a converter or dedicated dependency;
    v1 targets .txt/.pdf/.docx with .doc explicitly pending that assessment.
16. Distance search (December 15, owner spec): center = profile city+state resolved through a
    committed town-coordinate table (`src/closer2home/geo.py`; values retrieved from OpenStreetMap
    Nominatim on 2026-12-15, every display name verified against its county/state at build time);
    selectable radius slider up to MAX_RADIUS_MILES=2000 (default 550 - covers all ten adjudicated
    vignette anchors; max observed anchor distance 508 mi, Burney CA -> NCT07229339); measurement =
    straight-line miles from town center to each trial's nearest coordinate-bearing site
    (rank.py/store.py haversine, tested since Phase 3a). Trials without coordinates are excluded
    when a radius is set - disclosed in the UI footer. Unknown towns fail loud with an actionable
    message and disable the run path; anchors beyond the selected radius are reported via st.info,
    never smuggled past the filter (`_anchor_visibility`, unit-locked).

17. Phase 5 optimization batch (December 15, owner request "lets start here before making other changes"):
    four features shipped together. (a) Demo login gate (`src/closer2home/auth.py`): PROVIDER/Provider1 and
    PATIENT01..10/Patient1..10 mapped to adjudicated cases C2H-01..10; DEMO-GRADE ONLY - hardcoded synthetic
    credentials, no hashing or rate limiting, disclosed as such on the login screen itself; logout wipes ALL
    session state (cross-patient leakage lock in tests); provider keeps the Clinician|Patient view radio,
    patient logins go straight to their own case with zero clinician controls. (b) Clinician location override:
    search-center city/state inputs prefilled from the profile (full state names accepted via schema.STATE_ALIASES
    folding); overrides move the SEARCH CENTER only and never mutate the stored profile; a visible note appears
    when they differ. (c) Live slider feedback with zero network: narrowing marks beyond-radius trials ("beyond
    current radius"), blocks new keeps past it, and warns honestly; widening prompts a re-rank - all rendered from
    persisted analysis, no re-querying. (d) Distance map via st.pydeck_chart (pydeck 0.9.4, an existing streamlit
    dependency): town marker, trial nearest sites colored in/out of the current radius, and a radius ring at the
    slider value (`geo.circle_polygon`, geodesic approximation, test-locked). Per-patient keeps/confirmations are
    scoped by vignette id ("custom" for notes), which also fixed a latent cross-patient widget-state leak.

18. Education-mode Q&A (December 16, owner approval of the feasibility memo items 1-5): the patient
    question box gains an explicit-intent checkbox ("Explain general terms/concepts"); default off keeps
    grounded trial-only Q&A the default. Checked, the question routes to `qa.answer_general_question`:
    deterministic pre-network refusal for personal treatment/dosing/urgent questions (EducationScopeError),
    concept-only prompt at F-K 6-8 with no citations, one bounded correction attempt against a directive-advice
    guard, and downward-only readability rewriting bounded by explain.MAX_REWRITES. Every education answer
    carries its provenance badge ("not from trial documents, not medical advice") plus the measured grade;
    grounded answers keep their citation caption. Residual risk stated plainly: model medical knowledge can be
    wrong or outdated - mitigations are scope limits + guard + disclosure, never zero hallucination risk.

19. Community Cloud deploy readiness (December 16, owner goal: live app on Streamlit reaching
    ClinicalTrials.gov up to the minute): runtime deps moved from the `app` extra into main
    `[project.dependencies]` because SCC syncs with uv and does not guarantee extras; uv.lock
    regenerated. Secrets bridge (`cloud.apply_secrets`) copies st.secrets into os.environ for
    keys not already set - llm/embeddings/speech all read environ first, so zero library changes.
    Live trial store (`_ensure_trial_store`): refresh from the CT.gov v2 API when the sqlite is
    missing or older than LIVE_STORE_TTL_MINUTES=15 (file-mtime freshness, disclosed in a caption),
    capped at LIVE_MAX_STUDIES=400 for cold-start budget, then `harvest.harvest_by_ids` upserts every
    adjudicated anchor by id so vignette expectations never depend on the capped walk; API misses are
    reported as warnings, never swallowed. CLOSER2HOME_LIVE_STORE=0 forces offline snapshots (tests use
    it via an autouse conftest fixture). A failed refresh with an existing store continues on it with a
    loud error + staleness disclosure; no store and no refresh disables everything visibly. Verified
    end-to-end against the live API on 2026-12-16 (5-study walk + anchor upsert by id).

20. Demo cost safety (December 21, owner request): the public deployment accepts shared synthetic
    logins (sign-in page "Demo Logins" dropdown fills the credential fields). The no-monetary-charge
    guarantee is stated conditionally and honestly: ClinicalTrials.gov is free/keyless; Groq and
    Gemini bill nothing on free tiers with no payment method on the account, so the guarantee rests
    on the deployment's secrets holding free-tier keys with billing disabled - code cannot inspect a
    remote account's billing status, and the README says so with an owner checklist (separate demo
    keys, no card on file, dashboard glances). Code-side backstop in `src/closer2home/usage.py`:
    40 model calls per session and 1,500 per day per deployment container (best-effort, resets on
    redeploy); cap hits pause model features with a visible disclosed reason, never a silent
    fallback. Caps protect quota and bound exposure; they are not the primary guarantee.

**Open:**
- Theme toggle interrupts an in-flight ranking/labeling run (owner-reported Dec 16 night; dark
  mode itself confirmed working on deployed build i). Investigate with render_check's logged-in
  scenario clicking the toggle mid-run; candidate fixes: disable the toggle while an analysis run
  is active, or queue the mode change until the run completes. Do not guess-fix without a repro.
- Custom domain for the portfolio site: yes/no, and name.
- Repo visibility flip date: repo is designed public-safe (reference docs and secrets are
  git-ignored); flip when Phase 1 lands something worth showing.

# closer2home

Clinical trial matching and patient education prototype.

Solo rebuild, started fresh December 2026. See [ARCHITECTURE.md](ARCHITECTURE.md) for the
plan and [docs/ai-teaming-log.md](docs/ai-teaming-log.md) for how AI assistance was used.

## Status

Phase 1: ClinicalTrials.gov harvest, SQLite store, deterministic honesty kernel — with
tests green in CI. No model calls yet; by design, the kernel lands before any LLM code
exists (ARCHITECTURE.md §6).

## Quickstart (development)

    uv sync                                          # environment from uv.lock (Python >= 3.12)
    uv run pytest                                    # test suite
    uv run python scripts/harvest.py --db data/store/trials.sqlite --limit 200
    uv run streamlit run scripts/clinician_app.py          # clinician view (Phase 3c)

Harvested databases are local artifacts and are never committed; every record carries its
retrieval date, and re-running the harvest upserts by NCT id. The Streamlit app carries both views (clinician ranking/selection and patient keeps/questions) in one session; it reads the adjudicated vignettes from `data/vignettes/` plus the local store and
needs Gemini/Groq keys in `.env`; it is a prescreening demonstration on synthetic data, not
medical advice. Streamlit ships as an optional extra (`app`) - the library core stays
stdlib-only; `uv sync` includes it via the dev group so CI runs the UI smoke tests.

## Demo logins & cost safety

The deployed app (Streamlit Community Cloud) accepts shared synthetic logins so anyone can
try it. Selecting one on the sign-in page's **Demo Logins** dropdown fills the fields:

| Login | Password | Sees |
|---|---|---|
| `PROVIDER` | `Provider1` | clinician view; any vignette patient or a custom note |
| `PATIENT01` … `PATIENT10` | `Patient1` … `Patient10` | only their own case (C2H-01 … C2H-10) and its kept trials |

These are demonstration credentials: no hashing, no real security, synthetic data only. They
must never guard real patient data.

### Why using the demo cannot inflict monetary charges

The app's external dependencies and their cost model:

- **ClinicalTrials.gov API v2** - public, keyless, never billed. $0 always.
- **Groq** (criteria labeling, explanations, Q&A, voice dictation) and **Gemini** (embeddings)
  - the owner's API keys, configured in the deployment's secrets. On the **free tiers** these
    services do not auto-bill: with no billing/payment method on the account, usage is
    rate- and quota-bound and costs $0 no matter how much the demo is exercised.

The no-charge guarantee therefore rests on one configuration condition, stated plainly
because code cannot inspect a remote account's billing status: **the API keys held in the
deployment's secrets must be free-tier keys with no billing or payment method enabled on
those accounts.** The owner checklist that keeps the guarantee true:

1. Keep the demo deployment's keys separate from any personal or paid keys.
2. Confirm no card/payment method is on file for those Groq and Gemini accounts.
3. Glance at the providers' usage dashboards occasionally; the caps below bound exposure.

### Defense in depth (code-side caps)

`src/closer2home/usage.py` caps model calls at **40 per browser session** and **1,500 per day
per deployment container** (best-effort; the counter resets on redeploy). Hitting a cap pauses
model features with a visible, disclosed reason - never a silent fallback, never an unbounded
charge path. These caps protect the free-tier quota from exhaustion and bound exposure should
billing ever be enabled; they are a backstop, not the primary guarantee.

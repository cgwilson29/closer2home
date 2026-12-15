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

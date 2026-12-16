"""Community Cloud deployment helpers (owner decision Dec 16). Pure and testable.

Two jobs, both about the gap between local dev (.env + harvested sqlite) and the cloud
(no .env file; ephemeral filesystem): secrets bridging from st.secrets into the
environment the library loaders already read first, and store freshness decisions for
the live ClinicalTrials.gov refresh layer.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# Keys the app layer bridges; llm/embeddings/speech all check os.environ before .env.
SECRET_KEYS = (
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "CLOSER2HOME_LLM_PROVIDER",
    "CLOSER2HOME_LLM_MODEL",
    "CLOSER2HOME_SPEECH_MODEL",
)


def apply_secrets(secrets: dict, environ: dict | None = None) -> list[str]:
    """Copy st.secrets values into the environment for keys not already set.

    Returns the keys actually applied (visible provenance for logs/tests). Existing
    environment entries always win - a local .env or shell export is never overridden
    by a stale cloud secret. Blank values are skipped, not bridged as empty strings.
    """
    env = os.environ if environ is None else environ
    applied: list[str] = []
    for key in SECRET_KEYS:
        value = secrets.get(key)
        if key not in env and value is not None and str(value).strip():
            env[key] = str(value)
            applied.append(key)
    return applied


def store_needs_refresh(db_path: str | Path, ttl_minutes: float, now: float | None = None) -> bool:
    """True when the sqlite store is missing or older than the TTL (file mtime).

    The store stamps per-row retrieved_on values; file mtime is the honest whole-store
    freshness signal for cache decisions and is what the UI discloses as "last write".
    """
    p = Path(db_path)
    if not p.exists():
        return True
    now = time.time() if now is None else now
    return (now - p.stat().st_mtime) > ttl_minutes * 60.0

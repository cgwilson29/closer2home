"""Embedding client for public model APIs - Google Gemini's OpenAI-compatible endpoint.

Same discipline as llm.py: keys come from the environment or a git-ignored .env,
configuration fails loud, and errors never contain the key. The embedder is injectable
so tests and offline runs use fakes; vectors are stored per snapshot because vectors
from different models are not comparable - switching providers means re-embedding.

Gemini free-tier limitations (documented 2026-12-15, see docs/ai-teaming-log.md):
free-tier prompts may be used to improve Google products; per-project quotas are only
visible in AI Studio; the provider can deprecate model IDs, so the model is pinned here
and overridable via CLOSER2HOME_EMBED_MODEL.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .llm import read_env_file  # one .env parser for the whole project

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-embedding-001"
KEY_VAR = "GEMINI_API_KEY"


class EmbeddingNotConfigured(RuntimeError):
    """No usable embedding key/model configuration was found."""


class EmbeddingError(RuntimeError):
    """The API returned an error or an unusable response. Never contains the key."""


@dataclass(frozen=True)
class EmbeddingSettings:
    base_url: str
    key: str
    model: str


def load_settings(env_file: str | Path = ".env") -> EmbeddingSettings:
    file_values = read_env_file(env_file)

    def get(name: str) -> str | None:
        v = os.environ.get(name) or file_values.get(name) or ""
        return v.strip() or None

    key = get(KEY_VAR)
    if not key:
        raise EmbeddingNotConfigured(
            f"{KEY_VAR} is required for Gemini embeddings. Create a free key at "
            "aistudio.google.com (no card needed) and put it in .env."
        )
    base_url = (get("CLOSER2HOME_EMBED_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    model = get("CLOSER2HOME_EMBED_MODEL") or DEFAULT_MODEL
    return EmbeddingSettings(base_url=base_url, key=key, model=model)


def embed(
    settings: EmbeddingSettings,
    texts: list[str],
    *,
    timeout: int = 90,
    opener=urllib.request.urlopen,
    max_retries: int = 3,
    retry_wait: float = 15.0,
    sleeper=time.sleep,
) -> list[list[float]]:
    """One OpenAI-compatible /embeddings call; returns vectors in input order."""
    if not texts:
        return []
    url = settings.base_url + "/embeddings"
    payload = {"model": settings.model, "input": list(texts)}
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.key}",
            "User-Agent": "closer2home/0.1 (personal portfolio project)",
        },
        method="POST",
    )
    body = ""
    for attempt in range(max_retries + 1):
        try:
            with opener(request, timeout=timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < max_retries:  # free tiers rate-limit
                sleeper(retry_wait * (attempt + 1))
                continue
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            raise EmbeddingError(f"HTTP {exc.code} from gemini embeddings: {detail}") from None
        except urllib.error.URLError as exc:
            raise EmbeddingError(
                f"network error talking to gemini embeddings: {exc.reason}"
            ) from None

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise EmbeddingError("gemini embeddings returned non-JSON response") from None
    if isinstance(data, dict) and data.get("error"):
        err = data["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise EmbeddingError(f"gemini embeddings API error: {msg}")
    try:
        items = sorted(data["data"], key=lambda d: d.get("index", 0))
        vectors = [d["embedding"] for d in items]
    except (KeyError, IndexError, TypeError):
        raise EmbeddingError(
            f"unexpected response shape from gemini embeddings: {body[:200]}"
        ) from None
    if len(vectors) != len(texts):
        raise EmbeddingError(
            f"gemini embeddings returned {len(vectors)} vectors for {len(texts)} inputs"
        )
    return vectors


class GeminiEmbedder:
    """Concrete embedder for rank.Embedder, wrapping the Gemini client.

    Construct with explicit settings (tests) or let it load from .env (scripts).
    """

    def __init__(self, settings: EmbeddingSettings | None = None, env_file: str | Path = ".env"):
        self._settings = settings if settings is not None else load_settings(env_file)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return embed(self._settings, texts)

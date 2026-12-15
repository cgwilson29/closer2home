"""OpenAI-compatible chat client for public model APIs (Groq, OpenRouter, ...).

Keys are read from real environment variables first, then from a local .env file
(git-ignored; never committed, never printed). Configuration fails loud: an
unconfigured run raises instead of silently falling back to anything.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


class LlmNotConfigured(RuntimeError):
    """No usable provider/key/model configuration was found."""


class LlmError(RuntimeError):
    """The API returned an error or an unusable response. Never contains the key."""


PROVIDERS: dict[str, dict] = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_var": "GROQ_API_KEY",
        # Groq requires fully-qualified model IDs (verified live 2026-12-14:
        # bare "gpt-oss-120b" returns HTTP 404 model_not_found).
        "default_model": "openai/gpt-oss-120b",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_var": "OPENROUTER_API_KEY",
        "default_model": None,  # OpenRouter model IDs rotate; require an explicit choice
    },
}


@dataclass(frozen=True)
class LlmSettings:
    provider: str
    base_url: str
    key: str
    model: str


def read_env_file(path: str | Path = ".env") -> dict[str, str]:
    """Minimal KEY=VALUE parser: skips blanks and # comments, strips one layer of
    matching quotes. Not a full dotenv - just enough for our two keys."""
    values: dict[str, str] = {}
    p = Path(path)
    if not p.exists():
        return values
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _lookup(name: str, file_values: dict[str, str]) -> str | None:
    v = os.environ.get(name) or file_values.get(name) or ""
    return v.strip() or None


def load_settings(provider: str | None = None, env_file: str | Path = ".env") -> LlmSettings:
    """Resolve provider/key/model.

    Provider order: explicit argument > CLOSER2HOME_LLM_PROVIDER > auto-detect when
    exactly one provider key is present (zero or several-without-a-choice both raise).
    Model order: CLOSER2HOME_LLM_MODEL > provider default; OpenRouter has no default
    because its free model IDs rotate, so it must be chosen explicitly.
    """
    file_values = read_env_file(env_file)

    def get(name: str) -> str | None:
        return _lookup(name, file_values)

    if provider is None:
        provider = get("CLOSER2HOME_LLM_PROVIDER")
    if provider is not None:
        provider = provider.strip().lower()
        if provider not in PROVIDERS:
            raise LlmNotConfigured(
                f"unknown provider {provider!r}; known: {', '.join(sorted(PROVIDERS))}"
            )
    else:
        present = [p for p, cfg in PROVIDERS.items() if get(cfg["key_var"])]
        if len(present) == 1:
            provider = present[0]
        elif not present:
            raise LlmNotConfigured(
                "no model API key found. Put GROQ_API_KEY=... (or OPENROUTER_API_KEY=...) "
                "in .env or the environment, then retry."
            )
        else:
            raise LlmNotConfigured(
                f"keys found for {', '.join(sorted(present))} but no choice made; set "
                "CLOSER2HOME_LLM_PROVIDER=groq|openrouter (or pass provider=...)."
            )

    cfg = PROVIDERS[provider]
    key = get(cfg["key_var"])
    if not key:
        raise LlmNotConfigured(f"{cfg['key_var']} is required for provider {provider!r}.")

    model = get("CLOSER2HOME_LLM_MODEL") or cfg["default_model"]
    if not model:
        raise LlmNotConfigured(
            f"provider {provider!r} has no default model; set CLOSER2HOME_LLM_MODEL "
            "(OpenRouter free-tier IDs end in :free)."
        )

    base_url = get("CLOSER2HOME_LLM_BASE_URL") or cfg["base_url"]
    return LlmSettings(provider=provider, base_url=base_url.rstrip("/"), key=key, model=model)


def chat(
    settings: LlmSettings,
    messages: list[dict],
    *,
    temperature: float | None = 0.0,
    timeout: int = 90,
    max_tokens: int | None = 8192,
    opener=urllib.request.urlopen,
    max_retries: int = 3,
    retry_wait: float = 15.0,
    sleeper=time.sleep,
) -> str:
    """One OpenAI-compatible /chat/completions call; returns the assistant text.

    `opener` is injectable for tests; production code never passes it. Errors raise
    LlmError with status and a truncated body - the key is never included anywhere.
    """
    url = settings.base_url + "/chat/completions"
    payload: dict = {"model": settings.model, "messages": messages}
    if temperature is not None:
        payload["temperature"] = temperature
    if max_tokens is not None:
        # Reasoning models (gpt-oss) can spend the whole default budget on
        # chain-of-thought and return empty content; verified live 2026-12-15.
        payload["max_tokens"] = max_tokens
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
            # Free tiers rate-limit; back off and retry rather than lose a run.
            if exc.code == 429 and attempt < max_retries:
                sleeper(retry_wait * (attempt + 1))
                continue
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            raise LlmError(f"HTTP {exc.code} from {settings.provider}: {detail}") from None
        except urllib.error.URLError as exc:
            raise LlmError(f"network error talking to {settings.provider}: {exc.reason}") from None

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise LlmError(f"{settings.provider} returned non-JSON response") from None
    if isinstance(data, dict) and data.get("error"):
        err = data["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise LlmError(f"{settings.provider} API error: {msg}")
    try:
        choice = data["choices"][0]
    except (KeyError, IndexError, TypeError):
        raise LlmError(
            f"unexpected response shape from {settings.provider}: {body[:200]}"
        ) from None
    content = (choice.get("message") or {}).get("content")
    if not content:
        # Empty content is a failure, not an answer - surface it with the reason.
        raise LlmError(
            f"{settings.provider} returned no content "
            f"(finish_reason={choice.get('finish_reason')!r}); if finish_reason is "
            "'length', raise max_tokens"
        )
    return content

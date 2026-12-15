"""Voice-to-text for clinician dictation and patient questions (owner-approved December 15).

Provider decision (§12 item 14): Groq whisper on the project key - `whisper-large-v3`
default, overridable via CLOSER2HOME_SPEECH_MODEL (e.g., `whisper-large-v3-turbo` for
latency-sensitive use). Same discipline as llm.py/embeddings.py: keys come from env/.env,
configuration fails loud, the opener is injectable so tests never touch the network, and
errors never contain key material.

Empty transcripts raise - silence is not an answer. This module is transport only; the UI
wiring (browser mic capture via st.audio_input) lands in Phase 5 per the product direction
block in ARCHITECTURE.md §10.
"""

from __future__ import annotations

import json
import os
import secrets
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .llm import LlmNotConfigured, load_settings as _load_chat_settings, read_env_file

DEFAULT_SPEECH_MODEL = "whisper-large-v3"
MODEL_VAR = "CLOSER2HOME_SPEECH_MODEL"


class SpeechNotConfigured(RuntimeError):
    """No usable speech key/model configuration was found."""


class SpeechTranscriptionError(RuntimeError):
    """The API returned an error or an unusable transcript. Never contains the key."""


@dataclass(frozen=True)
class SpeechSettings:
    base_url: str
    key: str
    model: str


def load_speech_settings(env_file: str | Path = ".env") -> SpeechSettings:
    """Reuse the chat provider resolution (one Groq key/endpooint for everything), then
    overlay the speech model default/override."""
    try:
        chat = _load_chat_settings(env_file=env_file)  # keyword: llm's first positional is provider
    except LlmNotConfigured as exc:
        raise SpeechNotConfigured(
            f"speech settings require the same provider key as chat: {exc}"
        ) from exc
    file_values = read_env_file(env_file)
    override = (os.environ.get(MODEL_VAR) or file_values.get(MODEL_VAR) or "").strip()
    return SpeechSettings(
        base_url=chat.base_url, key=chat.key, model=override or DEFAULT_SPEECH_MODEL
    )


def _encode_multipart(
    fields: dict[str, str], filename: str, audio: bytes, content_type: str
) -> tuple[bytes, str]:
    """Minimal multipart/form-data encoder (stdlib only)."""
    boundary = f"----closer2home{secrets.token_hex(16)}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
            f"{value}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8")
        + audio
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def transcribe(
    settings: SpeechSettings,
    audio: bytes,
    *,
    filename: str = "audio.wav",
    content_type: str = "audio/wav",
    language: str | None = None,
    timeout: int = 120,
    opener=urllib.request.urlopen,
    max_retries: int = 3,
    retry_wait: float = 15.0,
    sleeper=time.sleep,
) -> str:
    """One OpenAI-compatible /audio/transcriptions call; returns the transcript text."""
    if not audio:
        raise ValueError("no audio bytes supplied")

    fields = {"model": settings.model, "response_format": "json"}
    if language:
        fields["language"] = language
    body, multipart_type = _encode_multipart(fields, filename, audio, content_type)

    url = settings.base_url + "/audio/transcriptions"
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": multipart_type,
            "Authorization": f"Bearer {settings.key}",
            "User-Agent": "closer2home/0.1 (personal portfolio project)",
        },
        method="POST",
    )

    response_body = ""
    for attempt in range(max_retries + 1):
        try:
            with opener(request, timeout=timeout) as response:
                response_body = response.read().decode("utf-8", errors="replace")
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
            raise SpeechTranscriptionError(
                f"HTTP {exc.code} from groq speech: {detail}"
            ) from None
        except urllib.error.URLError as exc:
            raise SpeechTranscriptionError(
                f"network error talking to groq speech: {exc.reason}"
            ) from None

    try:
        data = json.loads(response_body)
    except json.JSONDecodeError:
        raise SpeechTranscriptionError("groq speech returned non-JSON response") from None
    if isinstance(data, dict) and data.get("error"):
        err = data["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise SpeechTranscriptionError(f"groq speech API error: {msg}")

    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise SpeechTranscriptionError(
            "transcript empty or missing - silence is not an answer; check the audio capture"
        )
    return text.strip()

"""Groq whisper transcription client (Phase 4/5 voice plumbing) - fakes only, no network."""

import io
import json
import urllib.error

import pytest

from closer2home import speech


def write_env(tmp_path, text):
    p = tmp_path / ".env"
    p.write_text(text)
    return p


class FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode() if not isinstance(payload, bytes) else payload

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_missing_key_fails_loud(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(speech.SpeechNotConfigured):
        speech.load_speech_settings(env_file=tmp_path / "empty.env")


def test_settings_reuse_chat_key_and_default_model(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "CLOSER2HOME_SPEECH_MODEL"):
        monkeypatch.delenv(var, raising=False)
    s = speech.load_speech_settings(env_file=write_env(tmp_path, "GROQ_API_KEY=gtest\n"))
    assert s.key == "gtest"
    assert s.model == "whisper-large-v3"
    assert s.base_url.startswith("https://api.groq.com")


def test_model_override_from_env(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "CLOSER2HOME_SPEECH_MODEL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("CLOSER2HOME_SPEECH_MODEL", "whisper-large-v3-turbo")
    s = speech.load_speech_settings(env_file=write_env(tmp_path, "GROQ_API_KEY=gtest\n"))
    assert s.model == "whisper-large-v3-turbo"


def test_transcribe_posts_multipart_and_returns_text():
    captured = {}

    def fake_opener(request, timeout=None):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        captured["ctype"] = request.get_header("Content-type")
        captured["body"] = request.data
        return FakeResponse({"text": "  dictated note text  "})

    settings = speech.SpeechSettings(
        base_url="https://x/v1", key="SECRETKEY", model="whisper-large-v3"
    )
    out = speech.transcribe(settings, b"RIFFfakeaudiobytes", opener=fake_opener)
    assert out == "dictated note text"                       # stripped
    assert captured["url"].endswith("/audio/transcriptions")
    assert captured["auth"] == "Bearer SECRETKEY"
    assert captured["ctype"].startswith("multipart/form-data; boundary=")
    assert b'name="model"' in captured["body"]
    assert b"whisper-large-v3" in captured["body"]
    assert b"RIFFfakeaudiobytes" in captured["body"]
    assert b"SECRETKEY" not in captured["body"]              # key travels only in the header


def test_empty_transcript_fails_loud():
    def fake_opener(request, timeout=None):
        return FakeResponse({"text": "   "})

    settings = speech.SpeechSettings(base_url="https://x", key="k", model="m")
    with pytest.raises(speech.SpeechTranscriptionError):
        speech.transcribe(settings, b"audio", opener=fake_opener)


def test_no_audio_bytes_fails_before_network():
    def boom(request, timeout=None):
        raise AssertionError("must not call the network without audio")

    settings = speech.SpeechSettings(base_url="https://x", key="k", model="m")
    with pytest.raises(ValueError):
        speech.transcribe(settings, b"", opener=boom)


def test_errors_never_leak_key():
    def fake_opener(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"bad key"}}')
        )

    settings = speech.SpeechSettings(base_url="https://x", key="SECRETKEY", model="m")
    with pytest.raises(speech.SpeechTranscriptionError) as excinfo:
        speech.transcribe(settings, b"audio", opener=fake_opener)
    assert "401" in str(excinfo.value)
    assert "SECRETKEY" not in str(excinfo.value)


def test_retries_on_429_then_succeeds():
    calls = {"n": 0}
    sleeps = []

    def fake_opener(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(
                request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"{}")
            )
        return FakeResponse({"text": "ok"})

    settings = speech.SpeechSettings(base_url="https://x", key="k", model="m")
    out = speech.transcribe(settings, b"audio", opener=fake_opener, sleeper=sleeps.append, retry_wait=0.5)
    assert out == "ok" and calls["n"] == 2 and sleeps == [0.5]


def test_language_field_included_when_given():
    captured = {}

    def fake_opener(request, timeout=None):
        captured["body"] = request.data
        return FakeResponse({"text": "ok"})

    settings = speech.SpeechSettings(base_url="https://x", key="k", model="m")
    speech.transcribe(settings, b"audio", language="en", opener=fake_opener)
    assert b'name="language"' in captured["body"] and b"en" in captured["body"]

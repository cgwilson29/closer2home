"""LLM client + settings resolution - fakes only, no network, no real keys."""

import io
import json
import urllib.error

import pytest

from closer2home import llm


def write_env(tmp_path, text):
    p = tmp_path / ".env"
    p.write_text(text)
    return p


class FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode() if isinstance(payload, dict) else str(payload).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_read_env_file_parses_comments_quotes_blanks(tmp_path):
    p = write_env(
        tmp_path,
        "# comment\n\nGROQ_API_KEY=gsk_abc123\nOPENROUTER_API_KEY='sk-or-xyz'\nBAD_LINE_NO_EQUALS\n",
    )
    assert llm.read_env_file(p) == {"GROQ_API_KEY": "gsk_abc123", "OPENROUTER_API_KEY": "sk-or-xyz"}


def test_missing_env_file_is_empty(tmp_path):
    assert llm.read_env_file(tmp_path / "nope.env") == {}


def test_single_key_autodetects_provider(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    s = llm.load_settings(env_file=write_env(tmp_path, "GROQ_API_KEY=gsk_test\n"))
    assert s.provider == "groq"
    assert s.model == "openai/gpt-oss-120b"  # Groq requires the qualified ID
    assert s.base_url == "https://api.groq.com/openai/v1"
    assert s.key == "gsk_test"


def test_no_keys_fails_loud(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(llm.LlmNotConfigured):
        llm.load_settings(env_file=tmp_path / "empty.env")


def test_multiple_keys_without_choice_fails_loud(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(llm.LlmNotConfigured):
        llm.load_settings(env_file=write_env(tmp_path, "GROQ_API_KEY=a\nOPENROUTER_API_KEY=b\n"))


def test_openrouter_requires_explicit_model(tmp_path, monkeypatch):
    for var in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    p = write_env(tmp_path, "OPENROUTER_API_KEY=sk-or-test\n")
    with pytest.raises(llm.LlmNotConfigured):  # auto-detects openrouter but has no default model
        llm.load_settings(env_file=p)
    monkeypatch.setenv("CLOSER2HOME_LLM_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    s = llm.load_settings(env_file=p)
    assert s.provider == "openrouter" and s.model.endswith(":free")


def test_environment_beats_env_file(tmp_path, monkeypatch):
    p = write_env(tmp_path, "GROQ_API_KEY=from_file\n")
    monkeypatch.setenv("GROQ_API_KEY", "from_env")
    assert llm.load_settings(env_file=p).key == "from_env"


def test_chat_posts_openai_shape_and_returns_text():
    captured = {}

    def fake_opener(request, timeout=None):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data.decode())
        return FakeResponse({"choices": [{"message": {"content": "hello"}}]})

    settings = llm.LlmSettings(
        provider="groq", base_url="https://api.groq.com/openai/v1", key="gsk_x", model="gpt-oss-120b"
    )
    out = llm.chat(settings, [{"role": "user", "content": "hi"}], opener=fake_opener)
    assert out == "hello"
    assert captured["url"].endswith("/chat/completions")
    assert captured["auth"] == "Bearer gsk_x"
    assert captured["body"]["model"] == "gpt-oss-120b"


def test_chat_raises_on_http_status_without_leaking_key():
    def fake_opener(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"bad key"}}')
        )

    settings = llm.LlmSettings(provider="groq", base_url="https://x", key="gsk_SECRET", model="m")
    with pytest.raises(llm.LlmError) as excinfo:
        llm.chat(settings, [], opener=fake_opener)
    assert "401" in str(excinfo.value)
    assert "gsk_SECRET" not in str(excinfo.value)


def test_chat_retries_on_429_then_succeeds():
    calls = {"n": 0}
    sleeps = []

    def fake_opener(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(
                request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b'{"error":{"message":"rate limit"}}')
            )
        return FakeResponse({"choices": [{"message": {"content": "ok"}}]})

    settings = llm.LlmSettings(provider="groq", base_url="https://x", key="k", model="m")
    out = llm.chat(settings, [], opener=fake_opener, sleeper=sleeps.append, retry_wait=0.5)
    assert out == "ok" and calls["n"] == 2 and sleeps == [0.5]


def test_chat_gives_up_after_max_retries():
    def always_429(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b'{"error":{"message":"rate limit"}}')
        )

    settings = llm.LlmSettings(provider="groq", base_url="https://x", key="k", model="m")
    with pytest.raises(llm.LlmError) as excinfo:
        llm.chat(settings, [], opener=always_429, sleeper=lambda s: None, max_retries=1)
    assert "429" in str(excinfo.value)


def test_chat_sends_max_tokens_by_default():
    captured = {}

    def fake_opener(request, timeout=None):
        captured["body"] = json.loads(request.data.decode())
        return FakeResponse({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})

    settings = llm.LlmSettings(provider="groq", base_url="https://x", key="k", model="m")
    out = llm.chat(settings, [], opener=fake_opener)
    assert out == "ok" and captured["body"]["max_tokens"] == 8192


def test_chat_raises_loudly_on_empty_content_with_finish_reason():
    def fake_opener(request, timeout=None):
        return FakeResponse({"choices": [{"message": {"content": ""}, "finish_reason": "length"}]})

    settings = llm.LlmSettings(provider="groq", base_url="https://x", key="k", model="m")
    with pytest.raises(llm.LlmError) as excinfo:
        llm.chat(settings, [], opener=fake_opener)
    assert "length" in str(excinfo.value) and "max_tokens" in str(excinfo.value)


def test_chat_raises_on_unexpected_shape():
    def fake_opener(request, timeout=None):
        return FakeResponse({"unexpected": True})

    settings = llm.LlmSettings(provider="groq", base_url="https://x", key="k", model="m")
    with pytest.raises(llm.LlmError):
        llm.chat(settings, [], opener=fake_opener)

"""Gemini embeddings client - fakes only, no network, no real keys."""

import io
import json
import urllib.error

import pytest

from closer2home import embeddings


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
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(embeddings.EmbeddingNotConfigured):
        embeddings.load_settings(env_file=tmp_path / "empty.env")


def test_settings_from_env_file_with_defaults(tmp_path, monkeypatch):
    for var in ("GEMINI_API_KEY", "CLOSER2HOME_EMBED_BASE_URL", "CLOSER2HOME_EMBED_MODEL"):
        monkeypatch.delenv(var, raising=False)
    s = embeddings.load_settings(env_file=write_env(tmp_path, "GEMINI_API_KEY=gtest\n"))
    assert s.key == "gtest"
    assert s.model == "gemini-embedding-001"
    assert s.base_url.startswith("https://generativelanguage.googleapis.com")


def test_embed_posts_openai_shape_and_restores_order():
    captured = {}

    def fake_opener(request, timeout=None):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data.decode())
        # deliberately out-of-order data to prove index sorting works
        return FakeResponse({"data": [
            {"index": 1, "embedding": [0.5, 0.5]},
            {"index": 0, "embedding": [1.0, 0.0]},
        ]})

    settings = embeddings.EmbeddingSettings(base_url="https://x/v1", key="SECRETKEY", model="m")
    vectors = embeddings.embed(settings, ["a", "b"], opener=fake_opener)
    assert vectors == [[1.0, 0.0], [0.5, 0.5]]     # index order restored
    assert captured["url"].endswith("/embeddings")
    assert captured["auth"] == "Bearer SECRETKEY"
    assert captured["body"]["input"] == ["a", "b"]


def test_embed_retries_on_429_then_succeeds():
    calls = {"n": 0}
    sleeps = []

    def fake_opener(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(
                request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b"{}")
            )
        return FakeResponse({"data": [{"index": 0, "embedding": [1.0]}]})

    settings = embeddings.EmbeddingSettings(base_url="https://x", key="k", model="m")
    out = embeddings.embed(settings, ["a"], opener=fake_opener, sleeper=sleeps.append, retry_wait=0.5)
    assert out == [[1.0]] and calls["n"] == 2 and sleeps == [0.5]


def test_embed_errors_never_leak_key():
    def fake_opener(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"bad key"}}')
        )

    settings = embeddings.EmbeddingSettings(base_url="https://x", key="SECRETKEY", model="m")
    with pytest.raises(embeddings.EmbeddingError) as excinfo:
        embeddings.embed(settings, ["a"], opener=fake_opener)
    assert "401" in str(excinfo.value)
    assert "SECRETKEY" not in str(excinfo.value)


def test_embed_rejects_vector_count_mismatch():
    def fake_opener(request, timeout=None):
        return FakeResponse({"data": [{"index": 0, "embedding": [1.0]}]})

    settings = embeddings.EmbeddingSettings(base_url="https://x", key="k", model="m")
    with pytest.raises(embeddings.EmbeddingError):
        embeddings.embed(settings, ["a", "b"], opener=fake_opener)


def test_embed_empty_texts_short_circuits():
    def boom(request, timeout=None):
        raise AssertionError("must not call the network for empty input")

    settings = embeddings.EmbeddingSettings(base_url="https://x", key="k", model="m")
    assert embeddings.embed(settings, [], opener=boom) == []


def test_gemini_embedder_wraps_settings_and_client(monkeypatch):
    calls = {}

    def fake_embed(settings, texts, **kw):
        calls["settings"] = settings
        calls["texts"] = texts
        return [[0.1, 0.2] for _ in texts]

    monkeypatch.setattr(embeddings, "embed", fake_embed)
    s = embeddings.EmbeddingSettings(base_url="https://x", key="k", model="m")
    emb = embeddings.GeminiEmbedder(settings=s)
    assert emb.embed(["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]
    assert calls["texts"] == ["a", "b"] and calls["settings"] is s

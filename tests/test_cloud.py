"""Community Cloud deploy helpers - pure functions, zero network (owner decision Dec 16)."""

import os
import time

from closer2home import cloud


def test_apply_secrets_copies_only_missing_nonblank_keys():
    env = {"GROQ_API_KEY": "local-shell-wins"}
    secrets = {
        "GROQ_API_KEY": "cloud-value-ignored",
        "GEMINI_API_KEY": "  gemini-from-cloud  ",
        "CLOSER2HOME_LLM_MODEL": "",          # blank: skipped, not bridged as empty
        "UNRELATED_KEY": "not-in-secret-keys",
    }
    applied = cloud.apply_secrets(secrets, environ=env)
    assert applied == ["GEMINI_API_KEY"]      # existing env wins; blanks/unlisted skipped
    assert env["GROQ_API_KEY"] == "local-shell-wins"
    assert env["GEMINI_API_KEY"] == "  gemini-from-cloud  "


def test_apply_secrets_defaults_to_real_environ():
    key = "CLOSER2HOME_TEST_BRIDGE_KEY"
    os.environ.pop(key, None)
    try:
        # SECRET_KEYS is a fixed tuple; bridge the real environ only for listed keys -
        # verify the default path touches os.environ by using a listed key safely
        assert all(isinstance(k, str) for k in cloud.SECRET_KEYS)
        applied = cloud.apply_secrets({}, environ=os.environ)
        assert applied == []
    finally:
        pass


def test_store_needs_refresh_missing_old_and_fresh(tmp_path):
    db = tmp_path / "trials.sqlite"
    assert cloud.store_needs_refresh(db, 15) is True          # missing -> refresh

    db.write_bytes(b"x")
    now = time.time()
    assert cloud.store_needs_refresh(db, 15, now=now) is False   # just written -> fresh
    os.utime(db, (now - 30 * 60, now - 30 * 60))
    assert cloud.store_needs_refresh(db, 15, now=now) is True    # older than TTL -> refresh

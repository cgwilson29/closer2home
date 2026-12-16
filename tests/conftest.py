"""Shared test fixtures.

The live trial-store refresh layer (Community Cloud default) must never fire during the
test suite: headless runs stay offline against whatever local snapshot exists, and a
missing store is reported by the tests that care about it explicitly.
"""

import pytest


@pytest.fixture(autouse=True)
def _offline_trial_store(monkeypatch):
    monkeypatch.setenv("CLOSER2HOME_LIVE_STORE", "0")

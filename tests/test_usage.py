"""Demo call-budget locks (owner cost-safety request, Dec 21).

The no-monetary-charge guarantee is primarily configuration (free-tier keys, no billing);
these caps are the code-side backstop. They must fail visible and loud - a paused model
feature is disclosed with its reason, never silently skipped.
"""

import pytest

from closer2home import usage


@pytest.fixture(autouse=True)
def _clean_globals():
    usage.reset_global_caps()
    yield
    usage.reset_global_caps()


def test_session_budget_blocks_after_cap_with_disclosure():
    session: dict = {}
    for _ in range(usage.SESSION_CALL_BUDGET):
        assert usage.consume_model_call(session, "chat", today="2026-12-21") is True
    assert session["model_calls"] == usage.SESSION_CALL_BUDGET
    with pytest.raises(usage.BudgetExceeded) as exc:
        usage.consume_model_call(session, "chat", today="2026-12-21")
    assert "paused" in str(exc.value) and "fresh session" in str(exc.value)


def test_global_daily_cap_blocks_with_disclosure():
    usage._global_used["2026-12-21"] = usage.GLOBAL_DAILY_CAP
    with pytest.raises(usage.BudgetExceeded) as exc:
        usage.consume_model_call({}, "chat", today="2026-12-21")
    assert "daily model-call cap" in str(exc.value)


def test_caps_are_isolated_per_day():
    usage._global_used["2026-12-21"] = usage.GLOBAL_DAILY_CAP
    # next day: fresh budget, same session dict untouched by yesterday's cap
    assert usage.consume_model_call({}, "chat", today="2026-12-22") is True


def test_purpose_is_recorded_in_session_counter_only():
    session: dict = {}
    usage.consume_model_call(session, "speech", today="2026-12-21")
    usage.consume_model_call(session, "chat", today="2026-12-21")
    assert session["model_calls"] == 2


def test_readme_documents_demo_logins_and_cost_condition():
    readme = (usage.__file__.replace("closer2home/usage.py", "") + "../README.md")
    import pathlib
    text = pathlib.Path(__file__).resolve().parents[1].joinpath("README.md").read_text()
    assert "## Demo logins & cost safety" in text
    assert "`PROVIDER` | `Provider1`" in text
    assert "`PATIENT01`" in text and "`PATIENT10`" in text
    # the guarantee's configuration condition must be stated, not implied
    assert "free-tier keys with no billing or payment method" in text

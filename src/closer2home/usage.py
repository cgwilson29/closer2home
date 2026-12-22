"""Model-call budgets - defense-in-depth for the public demo (owner request, Dec 21).

Cost-safety layering (README "Demo logins & cost safety"): the primary guarantee that
demo usage never inflicts monetary charges is configuration - the deployed instance
holds free-tier API keys with no billing or payment method on the account, so usage is
quota-bound and $0. This module is the code-side backstop: per-session and per-day caps
that protect that quota and bound exposure should billing ever be enabled.

Caps fail visible and loud: a paused model feature is disclosed with its reason, never
silently degraded - the project's honesty discipline applied to cost, not just data.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone

SESSION_CALL_BUDGET = 40     # model calls per browser session
GLOBAL_DAILY_CAP = 1500      # best-effort per container per UTC day (shared demo container)


class BudgetExceeded(RuntimeError):
    """Raised when a model call would exceed a budget; the message is user-facing."""


_lock = threading.Lock()
_global_used: dict[str, int] = {}


def _today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).date().isoformat()


def consume_model_call(session_state: dict, purpose: str, today: str | None = None) -> bool:
    """Register one model call against the session and global caps.

    Returns True when the call may proceed; raises BudgetExceeded with the disclosure
    otherwise. `session_state` is st.session_state-like; `today` is injectable for tests.
    """
    day = today or _today()
    with _lock:
        used = _global_used.get(day, 0)
        if used >= GLOBAL_DAILY_CAP:
            raise BudgetExceeded(
                f"Public demo daily model-call cap ({GLOBAL_DAILY_CAP}) reached for {day}; "
                "model features are paused to protect the owner's API quota. Try again tomorrow."
            )
        session_n = int(session_state.get("model_calls", 0))
        if session_n >= SESSION_CALL_BUDGET:
            raise BudgetExceeded(
                f"This session has used its {SESSION_CALL_BUDGET} model calls; model features "
                "are paused for it. Start a fresh session or try again tomorrow."
            )
        _global_used[day] = used + 1
    session_state["model_calls"] = session_n + 1
    return True


def reset_global_caps() -> None:
    """Test hook: clear the process-global counters."""
    with _lock:
        _global_used.clear()

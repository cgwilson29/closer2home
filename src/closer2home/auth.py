"""Demo authentication for the Phase 5 visit app (owner-specified December 15).

DEMO-GRADE ONLY - stated plainly because this project's identity is honesty about
limits: credentials are hardcoded in source and compared exactly. There is no hashing,
no rate limiting, no session security, and nothing here may ever guard real patient
data or be presented as real authentication. It exists to gate synthetic-data
demonstrations behind role-appropriate views per owner direction.

Owner spec: PROVIDER/Provider1 sees all patients or enters his own; PATIENT01..nn log
in with Patient1..nn and see only their own data and selected trials. Each demo patient
maps to an adjudicated vignette (PATIENT01 -> C2H-01, ...).
"""

from __future__ import annotations

DEMO_PATIENT_COUNT = 10   # one per adjudicated vignette C2H-01..C2H-10


def _build_accounts() -> dict[str, dict]:
    accounts: dict[str, dict] = {
        "PROVIDER": {"password": "Provider1", "role": "provider"},
    }
    for i in range(1, DEMO_PATIENT_COUNT + 1):
        accounts[f"PATIENT{i:02d}"] = {
            "password": f"Patient{i}",
            "role": "patient",
            "patient_id": f"C2H-{i:02d}",
        }
    return accounts


DEMO_ACCOUNTS = _build_accounts()


def verify_credentials(username: str, password: str) -> dict | None:
    """Exact-match demo credential check; returns a session record or None.

    Surrounding whitespace is stripped; case must match exactly (owner spec). The
    returned record never contains the password.
    """
    acct = DEMO_ACCOUNTS.get((username or "").strip())
    if acct is None:
        return None
    if (password or "").strip() != acct["password"]:
        return None
    record: dict = {"role": acct["role"], "username": (username or "").strip()}
    if acct.get("patient_id"):
        record["patient_id"] = acct["patient_id"]
    return record


def patient_vignette_ids() -> list[str]:
    """Vignette ids in demo-patient order (PATIENT01 -> C2H-01, ...)."""
    return [f"C2H-{i:02d}" for i in range(1, DEMO_PATIENT_COUNT + 1)]

"""Demo authentication (owner-specified December 15) - pure logic, no app runtime."""

from closer2home.auth import (
    DEMO_ACCOUNTS,
    DEMO_PATIENT_COUNT,
    patient_vignette_ids,
    verify_credentials,
)


def test_provider_credentials():
    record = verify_credentials("PROVIDER", "Provider1")
    assert record == {"role": "provider", "username": "PROVIDER"}   # no password in record


def test_patient_credentials_map_to_vignettes():
    for i in range(1, DEMO_PATIENT_COUNT + 1):
        record = verify_credentials(f"PATIENT{i:02d}", f"Patient{i}")
        assert record is not None and record["role"] == "patient"
        assert record["patient_id"] == f"C2H-{i:02d}"


def test_wrong_password_rejected():
    assert verify_credentials("PROVIDER", "provider1") is None      # case matters
    assert verify_credentials("PATIENT01", "Provider1") is None     # cross-role creds fail
    assert verify_credentials("PROVIDER", "") is None


def test_unknown_user_rejected():
    assert verify_credentials("ADMIN", "anything") is None
    assert verify_credentials("", "") is None


def test_surrounding_whitespace_tolerated():
    assert verify_credentials("  PROVIDER ", "Provider1 ") is not None


def test_patient_vignette_ids_complete_and_ordered():
    ids = patient_vignette_ids()
    assert ids == [f"C2H-{i:02d}" for i in range(1, DEMO_PATIENT_COUNT + 1)]
    # every demo patient maps to a real account
    for i in range(1, DEMO_PATIENT_COUNT + 1):
        assert f"PATIENT{i:02d}" in DEMO_ACCOUNTS


def test_accounts_never_expose_passwords_in_records():
    for username in DEMO_ACCOUNTS:
        record = verify_credentials(username, DEMO_ACCOUNTS[username]["password"])
        assert record is not None and "password" not in record

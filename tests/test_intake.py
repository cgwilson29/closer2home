"""Intake skeleton — prompt contract, fail-loud parsing, schema validation."""

import json

from closer2home.intake import (
    build_prompt,
    extract_profile,
    parse_extraction,
    validate_profile,
)
from closer2home.schema import PROFILE_FIELDS


def test_prompt_lists_every_field_and_guardrails():
    p = build_prompt("67 y/o F with lung cancer.")
    for f in PROFILE_FIELDS:
        assert f'"{f}"' in p
    assert "record only facts the text states" in p.lower()
    assert "ICD-10" in p


def test_parse_plain_json():
    out = parse_extraction(json.dumps({"age": 67, "sex": "Female", "biomarkers": ["EGFR"]}))
    assert out["age"] == 67
    assert out["biomarkers"] == ["EGFR"]


def test_parse_tolerates_one_fenced_block():
    out = parse_extraction('```json\n{"age": 58}\n```')
    assert out == {"age": 58}


def test_parse_fails_loud_on_garbage():
    for bad in ["not json", "[1,2,3]", '{"age": }']:
        try:
            parse_extraction(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"should have raised: {bad!r}")


def test_validate_coerces_and_preserves_unknowns():
    data = {"biomarkers": "EGFR exon 19 del", "age": "67", "icd_10_cm": "C34.90"}
    out = validate_profile(data)
    assert out["biomarkers"] == ["EGFR exon 19 del"]  # string coerced to list
    assert out["age"] == "67"                          # scalar kept as-is
    assert out["icd_10_cm"] == "C34.90"                # unknown key preserved for auditing


def test_validate_rejects_scalar_for_list_field():
    try:
        validate_profile({"biomarkers": 5})
    except ValueError:
        pass
    else:
        raise AssertionError("scalar for a list field must raise")


def test_extract_profile_end_to_end_with_fake_client():
    def fake_client(prompt):
        assert "Patient note" in prompt
        return json.dumps({"age": 67, "sex": "Female"})

    out = extract_profile("67 y/o F with lung cancer.", fake_client)
    assert out == {"age": 67, "sex": "Female"}


def test_prompt_carries_tightened_contract():
    p = build_prompt("67 y/o F with lung cancer.")
    assert "bare values only" in p.lower()
    assert '"sex" must be exactly "male" or "female"' in p
    assert "one of: lung, breast" in p  # controlled vocabulary rendered into the prompt
    assert "omit parenthetical annotations" in p.lower()
    assert "nodal/lymph-node involvement alone means recurrent" in p.lower()

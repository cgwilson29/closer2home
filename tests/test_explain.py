"""Plain-language explanation (Phase 4) - readability math and the honest rewrite loop."""

import pytest

from closer2home.explain import (
    Explanation,
    count_syllables,
    explain_match,
    readability,
)
from closer2home.kernel import Finding

SIMPLE = "The cat sat on the mat. The dog ran fast."
MEDICAL = (
    "The patient demonstrates histologically confirmed non-small cell lung carcinoma "
    "with epidermal growth factor receptor exon nineteen deletion."
)


def finding(status, cid="criterion", reason="because"):
    return Finding(cid, status, reason)


# ---------- readability math ----------

def test_syllable_counting_heuristic():
    assert count_syllables("cat") == 1
    assert count_syllables("sentence") == 2
    assert count_syllables("elephant") == 3
    assert count_syllables("make") == 1        # silent e
    assert count_syllables("little") == 2      # -le ending kept


def test_readability_simple_text_is_low_grade():
    r = readability(SIMPLE)
    assert r.grade <= 8 and r.words > 0


def test_readability_medical_jargon_exceeds_target():
    r = readability(MEDICAL)
    assert r.grade > 8          # jargon must measure above the plain-language target
    assert r.grade < 30         # heuristic sanity bound


def test_readability_empty_text_is_zero_not_passing():
    r = readability("")
    assert r.words == 0 and r.grade == 0.0


# ---------- explain_match behavior with fake clients ----------

class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return self.responses.pop(0) if self.responses else self.responses_default()

    def responses_default(self):
        raise AssertionError("fake client ran out of scripted responses")


def test_explain_match_passes_clean_first_draft():
    client = FakeClient([SIMPLE])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert isinstance(result, Explanation)
    assert result.meets_target and result.rewrites_used == 0
    assert len(client.prompts) == 1


def test_explain_match_rewrites_until_target_met():
    client = FakeClient([MEDICAL, SIMPLE])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert result.meets_target and result.rewrites_used == 1
    assert len(client.prompts) == 2
    assert "CORRECTION REQUIRED" in client.prompts[1]


def test_explain_match_flags_honestly_when_target_unreachable():
    client = FakeClient([MEDICAL, MEDICAL, MEDICAL])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert not result.meets_target                 # flagged, never silently passed
    assert result.rewrites_used == 2               # bounded budget respected
    assert result.readability.grade > 8


def test_explain_match_empty_output_fails_loud():
    client = FakeClient([""])
    with pytest.raises(ValueError):
        explain_match("A Trial", [finding("met")], "age: 63", client)


def test_prompt_carries_verdicts_and_honesty_rules():
    client = FakeClient([SIMPLE])
    explain_match(
        "Zipalertinib Trial",
        [finding("not_met", "ECOG 0 or 1", "value 2 fails <= 1"), finding("uncertain")],
        "age: 63\ncancer_type: lung",
        client,
    )
    prompt = client.prompts[0]
    assert "Zipalertinib Trial" in prompt
    assert "not_met=1" in prompt and "uncertain=1" in prompt
    assert "ECOG 0 or 1" in prompt
    assert "Never claim the patient qualifies" in prompt

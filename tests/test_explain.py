"""Plain-language explanation (Phase 4, P4-review band semantics) - readability math,
the downward-only rewrite loop, and honest below-band flagging."""

import pytest

from closer2home.explain import (
    Explanation,
    count_syllables,
    explain_match,
    readability,
)
from closer2home.kernel import Finding

SIMPLE = "The cat sat on the mat. The dog ran fast."          # measured grade ~ -1.8
IN_BAND = (                                                     # measured grade ~ 7.8
    "Doctors will review your health information to decide whether this trial could be a "
    "good fit for you."
)
MEDICAL = (                                                     # measured grade > 8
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


def test_fixtures_land_where_the_tests_claim():
    # self-validating fixtures: if the heuristic drifts, these fail loudly first
    assert readability(SIMPLE).grade < 6.0
    assert 6.0 <= readability(IN_BAND).grade <= 8.0
    assert readability(MEDICAL).grade > 8.0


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
        if not self.responses:
            raise AssertionError("fake client ran out of scripted responses")
        return self.responses.pop(0)


def test_explain_match_passes_clean_in_band_first_draft():
    client = FakeClient([IN_BAND])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert isinstance(result, Explanation)
    assert result.in_band and result.rewrites_used == 0
    assert len(client.prompts) == 1


def test_explain_match_rewrites_downward_until_in_band():
    client = FakeClient([MEDICAL, IN_BAND])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert result.in_band and result.rewrites_used == 1
    assert len(client.prompts) == 2
    assert "CORRECTION REQUIRED" in client.prompts[1]


def test_explain_match_flags_honestly_when_band_unreachable_above():
    client = FakeClient([MEDICAL, MEDICAL, MEDICAL])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert not result.in_band                    # flagged, never silently passed
    assert result.rewrites_used == 2             # bounded budget respected
    assert result.readability.grade > 8.0


def test_below_band_is_flagged_not_forced_upward():
    # P4 review design decision: simplification is the approved direction; complexity is
    # never forced upward to hit the band - that would be gaming the metric.
    client = FakeClient([SIMPLE])
    result = explain_match("A Trial", [finding("met")], "age: 63", client)
    assert not result.in_band
    assert result.rewrites_used == 0             # exactly one call, no upward correction
    assert len(client.prompts) == 1


def test_explain_match_empty_output_fails_loud():
    client = FakeClient([""])
    with pytest.raises(ValueError):
        explain_match("A Trial", [finding("met")], "age: 63", client)


def test_prompt_carries_verdicts_band_and_honesty_rules():
    client = FakeClient([IN_BAND])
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
    assert "target reading grade 6-8" in prompt
    assert "Never claim the patient qualifies" in prompt

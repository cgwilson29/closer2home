"""Keep-gated Q&A (Phase 4) - gate, guards, and bounded correction, all fake-tested."""

import pytest

from closer2home.qa import (
    KeptTrial,
    KeepGateError,
    QaGuardError,
    answer_question,
    contains_eligibility_claim,
    require_single_keep,
)

KEPT = KeptTrial("NCT07229339", "Zipalertinib Trial", "Inclusion: adults >= 18 years.")
CLEAN_ANSWER = (
    "This trial studies a drug for lung cancer [trial]. It asks patients to be at least "
    "18 years old [profile:age]. The trial site and your doctor make the final decision."
)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.responses:
            raise AssertionError("fake client ran out of scripted responses")
        return self.responses.pop(0)


# ---------- the keep gate ----------

def test_gate_refuses_before_any_keep():
    with pytest.raises(KeepGateError):
        require_single_keep([])


def test_gate_refuses_with_multiple_keeps():
    with pytest.raises(KeepGateError):
        require_single_keep(["NCT1", "NCT2"])


def test_gate_passes_with_exactly_one_keep():
    assert require_single_keep(["NCT07229339"]) == "NCT07229339"


def test_question_before_keep_never_reaches_the_client():
    client = FakeClient([CLEAN_ANSWER])
    with pytest.raises(KeepGateError):
        answer_question([], "Am I eligible?", KEPT, "age: 63", client)
    assert client.prompts == []          # deterministic refusal precedes any network


def test_question_about_wrong_trial_is_refused():
    other = KeptTrial("NCT99999999", "Other Trial", "text")
    with pytest.raises(ValueError):
        answer_question(["NCT07229339"], "question?", other, "age: 63", FakeClient([CLEAN_ANSWER]))


# ---------- eligibility-claim guard ----------

def test_eligibility_claims_are_detected():
    assert contains_eligibility_claim("You qualify for this trial.")
    assert contains_eligibility_claim("you're eligible based on your age")
    assert contains_eligibility_claim("Guaranteed access is likely")
    assert not contains_eligibility_claim(CLEAN_ANSWER)


def test_answer_without_citations_gets_one_correction_then_passes():
    client = FakeClient(["No citations here at all.", CLEAN_ANSWER])
    out = answer_question([KEPT.nct_id], "What is this?", KEPT, "age: 63", client)
    assert out == CLEAN_ANSWER
    assert len(client.prompts) == 2 and "CORRECTION REQUIRED" in client.prompts[1]


def test_eligibility_claim_surviving_correction_raises():
    bad = "You qualify! [trial]"
    client = FakeClient([bad, bad])
    with pytest.raises(QaGuardError):
        answer_question([KEPT.nct_id], "Am I eligible?", KEPT, "age: 63", client)


def test_clean_cited_answer_passes_first_try():
    client = FakeClient([CLEAN_ANSWER])
    out = answer_question([KEPT.nct_id], "What is this?", KEPT, "age: 63", client)
    assert out == CLEAN_ANSWER and len(client.prompts) == 1


def test_prompt_restricts_sources_and_forbids_claims():
    client = FakeClient([CLEAN_ANSWER])
    answer_question([KEPT.nct_id], "What is this?", KEPT, "age: 63", client)
    prompt = client.prompts[0]
    assert "NCT07229339" in prompt and "ONLY the sources below" in prompt
    assert "Never say or imply the patient qualifies" in prompt

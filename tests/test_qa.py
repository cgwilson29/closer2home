"""Keep-gated Q&A (Phase 4, P4-review one-to-three semantics) - gate, guards, bounded
correction; all fake-tested, zero network."""

import pytest

from closer2home.qa import (
    KeptTrial,
    KeepGateError,
    QaGuardError,
    answer_question,
    contains_eligibility_claim,
    require_kept_selection,
)

KEPT = KeptTrial("NCT07229339", "Zipalertinib Trial", "Inclusion: adults >= 18 years.")
KEPT_2 = KeptTrial("NCT04789681", "Canakinumab Prevention Trial", "Inclusion: adults >= 18 years, smoker history.")
CLEAN_ANSWER = (
    "This trial studies a drug for lung cancer [trial:NCT07229339]. It asks patients to be "
    "at least 18 years old [profile:age]. The trial site and your doctor make the final decision."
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


# ---------- the keep gate (one to three) ----------

def test_gate_refuses_before_any_keep():
    with pytest.raises(KeepGateError):
        require_kept_selection([])


def test_gate_refuses_beyond_three_keeps():
    with pytest.raises(KeepGateError):
        require_kept_selection(["NCT1", "NCT2", "NCT3", "NCT4"])


def test_gate_passes_with_one_through_three_keeps():
    assert require_kept_selection(["NCT07229339"]) == ["NCT07229339"]
    assert require_kept_selection(["NCT2", "NCT1"]) == ["NCT1", "NCT2"]   # sorted, deduped
    assert len(require_kept_selection(["NCT1", "NCT2", "NCT3"])) == 3


def test_question_before_keep_never_reaches_the_client():
    client = FakeClient([CLEAN_ANSWER])
    with pytest.raises(KeepGateError):
        answer_question([], "Am I eligible?", "age: 63", client)
    assert client.prompts == []          # deterministic refusal precedes any network


def test_beyond_three_keeps_never_reaches_the_client():
    client = FakeClient([CLEAN_ANSWER])
    four = [KeptTrial(f"NCT{i:08d}", f"T{i}", "text") for i in range(4)]
    with pytest.raises(KeepGateError):
        answer_question(four, "question?", "age: 63", client)
    assert client.prompts == []


# ---------- eligibility-claim guard ----------

def test_eligibility_claims_are_detected():
    assert contains_eligibility_claim("You qualify for this trial.")
    assert contains_eligibility_claim("you're eligible based on your age")
    assert contains_eligibility_claim("Guaranteed access is likely")
    assert not contains_eligibility_claim(CLEAN_ANSWER)


def test_answer_without_citations_gets_one_correction_then_passes():
    client = FakeClient(["No citations here at all.", CLEAN_ANSWER])
    out = answer_question([KEPT], "What is this?", "age: 63", client)
    assert out == CLEAN_ANSWER
    assert len(client.prompts) == 2 and "CORRECTION REQUIRED" in client.prompts[1]


def test_eligibility_claim_surviving_correction_raises():
    bad = "You qualify! [trial]"
    client = FakeClient([bad, bad])
    with pytest.raises(QaGuardError):
        answer_question([KEPT], "Am I eligible?", "age: 63", client)


def test_clean_cited_answer_passes_first_try():
    client = FakeClient([CLEAN_ANSWER])
    out = answer_question([KEPT], "What is this?", "age: 63", client)
    assert out == CLEAN_ANSWER and len(client.prompts) == 1


# ---------- multi-trial selection (P4 review direction) ----------

def test_prompt_lists_every_kept_trial():
    client = FakeClient([CLEAN_ANSWER])
    answer_question([KEPT, KEPT_2], "What is this?", "age: 63", client)
    prompt = client.prompts[0]
    assert "NCT07229339" in prompt and "NCT04789681" in prompt
    assert "Kept trial 1:" in prompt and "Kept trial 2:" in prompt


def test_prompt_restricts_sources_and_forbids_claims():
    client = FakeClient([CLEAN_ANSWER])
    answer_question([KEPT], "What is this?", "age: 63", client)
    prompt = client.prompts[0]
    assert "ONLY the sources below" in prompt
    assert "Never say or imply the patient qualifies" in prompt

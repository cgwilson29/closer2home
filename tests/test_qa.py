"""Keep-gated Q&A (Phase 4, P4-review one-to-three semantics) - gate, guards, bounded
correction; all fake-tested, zero network."""

import pytest

from closer2home import explain

from closer2home.qa import (
    EducationScopeError,
    KeptTrial,
    KeepGateError,
    QaGuardError,
    answer_general_question,
    answer_question,
    build_general_qa_prompt,
    check_education_scope,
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


# ---------- education mode (owner decision Dec 16: approved feasibility items 1-5) ----------

SIMPLE_ANSWER = (
    "CAR-T is a type of treatment. Doctors take blood cells from you. "
    "They change the cells in a lab. The new cells go back into your body. "
    "They help fight cancer."
)


def test_education_scope_refuses_personal_questions_before_network():
    client = FakeClient([SIMPLE_ANSWER])
    with pytest.raises(EducationScopeError):
        answer_general_question("should I take my dose tomorrow?", client)
    assert client.prompts == []          # refusal fires before any network call


def test_education_scope_allows_concept_questions():
    check_education_scope("what does CAR-T mean?")     # no raise = pass


def test_general_prompt_forbids_citations_and_sets_grade_band():
    prompt = build_general_qa_prompt("what does CAR-T mean?")
    assert "grade 6-8" in prompt and "No citations" in prompt


def test_general_answer_passes_clean_first_try():
    client = FakeClient([SIMPLE_ANSWER])
    answer, measure = answer_general_question("what does CAR-T mean?", client)
    assert answer == SIMPLE_ANSWER
    assert len(client.prompts) == 1                    # no correction, no rewrite needed
    assert isinstance(measure, explain.Readability)


def test_directive_advice_gets_one_correction_then_passes():
    directive = "CAR-T is a therapy. You should take 5mg daily with food."
    client = FakeClient([directive, SIMPLE_ANSWER])
    answer, _ = answer_general_question("what does CAR-T mean?", client)
    assert answer == SIMPLE_ANSWER
    assert len(client.prompts) == 2                    # exactly one correction attempt


def test_directive_advice_surviving_correction_raises():
    directive = "You should take 5mg daily. Your dose is fine."
    client = FakeClient([directive, directive])
    with pytest.raises(QaGuardError):
        answer_general_question("what does CAR-T mean?", client)


def test_above_band_draft_is_rewritten_downward_bounded():
    complex_text = (
        "Chimeric antigen receptor T-cell immunotherapy constitutes an autologous cellular "
        "therapeutic modality wherein patient lymphocytes are genetically engineered ex vivo "
        "to express chimeric antigen receptors targeting malignant surface antigens."
    )
    client = FakeClient([complex_text] * (1 + explain.MAX_REWRITES))
    answer, measure = answer_general_question("what does CAR-T mean?", client)
    assert len(client.prompts) == 1 + explain.MAX_REWRITES   # bounded, never unbounded
    assert isinstance(measure.grade, float)


def test_disclosure_string_states_provenance_and_limits():
    from closer2home.qa import GENERAL_MODE_DISCLOSURE

    assert "not from trial documents" in GENERAL_MODE_DISCLOSURE
    assert "not medical advice" in GENERAL_MODE_DISCLOSURE

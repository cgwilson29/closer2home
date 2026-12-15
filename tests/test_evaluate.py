"""Evaluation harness v1 — one test per scoring category plus the summary math."""

from closer2home.evaluate import (
    ADDED_UNSTATED,
    CORRECT,
    CORRECT_BLANK,
    INVENTED,
    MISSED,
    WRONG,
    score_extraction,
    summarize,
)

GOLD = {"age": 67, "sex": "Female", "location_city": "Glasgow", "stage": None}


def test_correct_with_normalization():
    v = score_extraction(GOLD, {"age": 67, "sex": "female ", "location_city": "GLASGOW"})
    statuses = {x.field: x.status for x in v}
    assert statuses["age"] == CORRECT
    assert statuses["sex"] == CORRECT
    assert statuses["location_city"] == CORRECT


def test_missed_and_correct_blank():
    v = score_extraction(GOLD, {"age": None})
    statuses = {x.field: x.status for x in v}
    assert statuses["age"] == MISSED
    assert statuses["sex"] == MISSED
    assert statuses["location_city"] == MISSED
    assert statuses["stage"] == CORRECT_BLANK  # gold null, extraction blank


def test_wrong_carries_detail():
    v = score_extraction(GOLD, {"age": 71})
    statuses = {x.field: x.status for x in v}
    assert statuses == {
        "age": WRONG, "sex": MISSED, "location_city": MISSED, "stage": CORRECT_BLANK,
    }
    detail = next(x.detail for x in v if x.status == WRONG)
    assert "67" in detail and "71" in detail


def test_added_unstated_vs_invented():
    gold = {"stage": None}
    extracted = {"stage": "IVB", "icd_10_cm": "C34.90"}
    statuses = {x.field: x.status for x in score_extraction(gold, extracted)}
    assert statuses == {"stage": ADDED_UNSTATED, "icd_10_cm": INVENTED}


def test_out_of_schema_blank_is_not_judged():
    v = score_extraction({"age": 67}, {"age": 67, "unknown_field": None})
    assert [x.field for x in v] == ["age"]


def test_list_order_and_duplicates_do_not_matter():
    gold = {"biomarkers": ["EGFR exon 19 deletion", "KRAS G12C"]}
    extracted = {
        "biomarkers": ["kras g12c", "egfr exon 19 deletion", "EGFR exon 19 deletion"]
    }
    v = score_extraction(gold, extracted)
    assert len(v) == 1 and v[0].status == CORRECT


def test_summarize_counts():
    gold = {"age": 67, "sex": None, "stage": "IVB"}
    extracted = {"age": 67, "sex": "Female", "biomarkers": ["x"]}
    s = summarize(score_extraction(gold, extracted))
    assert s[CORRECT] == 1
    assert s[ADDED_UNSTATED] == 1
    assert s[INVENTED] == 1
    assert s[MISSED] == 1
    assert s["checked"] == 4 and s["correct"] == 1
    assert s["pct_correct"] == 25.0


def test_summarize_includes_correct_blank_breakdown():
    s = summarize(score_extraction({"age": 67, "stage": None}, {"age": 67}))
    assert s["correct"] == 2          # combined headline (correct + correct_blank)
    assert s["correct_blank"] == 1    # breakdown key must survive into the summary
    assert s["checked"] == 2


def test_summarize_empty_run_is_none_not_zero():
    s = summarize([])
    assert s["checked"] == 0
    assert s["pct_correct"] is None


def test_stage_rule_strips_parentheticals_and_prefixes():
    v = score_extraction({"stage": "IIIB"}, {"stage": "iiib (n2)"})
    assert [x.status for x in v] == [CORRECT]
    v = score_extraction({"stage": "IIIC"}, {"stage": "FIGO Stage IIIC"})
    assert [x.status for x in v] == [CORRECT]


def test_diagnosis_rule_allows_token_containment():
    gold_dx = "pancreatic ductal adenocarcinoma"
    v = score_extraction(
        {"diagnosis": gold_dx},
        {"diagnosis": "pathology confirmed pancreatic ductal adenocarcinoma"},
    )
    assert [x.status for x in v] == [CORRECT]  # gold tokens subset of extracted
    v = score_extraction({"diagnosis": gold_dx}, {"diagnosis": "non-squamous nsclc"})
    assert [x.status for x in v] == [WRONG]  # unrelated vocabulary stays wrong


def test_sex_alias_makes_f_equal_female():
    v = score_extraction({"sex": "Female"}, {"sex": "f"})
    assert [x.status for x in v] == [CORRECT]


def test_list_phrase_rules_strip_descriptors_and_assay_annotations():
    v = score_extraction({"biomarkers": ["KRAS G12V mutation"]}, {"biomarkers": ["kras g12v"]})
    assert [x.status for x in v] == [CORRECT]
    v = score_extraction({"biomarkers": ["TP53 wild-type by NGS"]}, {"biomarkers": ["tp53 wild-type"]})
    assert [x.status for x in v] == [CORRECT]


def test_list_phrase_rules_collapse_negations():
    v = score_extraction({"biomarkers": ["no del(17p)"]}, {"biomarkers": ["del(17p) negative"]})
    assert [x.status for x in v] == [CORRECT]
    v = score_extraction({"biomarkers": ["no exon 20 insertion"]}, {"biomarkers": ["exon 20 insertion not detected"]})
    assert [x.status for x in v] == [CORRECT]


def test_list_item_phrase_is_pure_and_idempotent():
    from closer2home.evaluate import list_item_phrase
    assert list_item_phrase(3.5) == 3.5                      # non-strings pass through
    once = list_item_phrase("No Del(17p) Mutation")
    assert list_item_phrase(once) == once                    # idempotent

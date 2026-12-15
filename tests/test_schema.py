"""Schema normalization — the comparison layer every verdict depends on."""

from closer2home.schema import LIST_FIELDS, PROFILE_FIELDS, normalize


def test_normalize_strings():
    assert normalize("  Glasgow, MT ") == "glasgow, mt"
    assert normalize("") is None
    assert normalize("   ") is None


def test_normalize_numbers_and_numeric_strings_fold():
    assert normalize(67) == 67.0
    assert normalize("67") == 67.0  # numeric strings fold to floats
    assert normalize("-3.5") == -3.5
    assert normalize("stage ivb") == "stage ivb"


def test_normalize_lists_are_order_insensitive_and_deduped():
    a = normalize(["EGFR exon 19 del", "KRAS G12C"])
    b = normalize(["kras g12c", "egfr exon 19 del", "EGFR exon 19 del"])
    assert a == b
    assert normalize([]) is None
    assert normalize(["a", 1]) is not None  # mixed types must not crash sorting


def test_normalize_rejects_bools_and_dicts():
    for bad in (True, False, {"a": 1}):
        try:
            normalize(bad)
        except TypeError:
            pass
        else:
            raise AssertionError(f"{bad!r} must raise TypeError")


def test_schema_shape():
    assert "age" in PROFILE_FIELDS and "biomarkers" in LIST_FIELDS
    assert LIST_FIELDS <= set(PROFILE_FIELDS)


def test_sex_aliases_fold():
    assert normalize("f") == "female"
    assert normalize("F") == "female"
    assert normalize("m") == "male"
    assert normalize(" Male ") == "male"


def test_cancer_types_vocabulary_sane():
    from closer2home.schema import CANCER_TYPES
    assert len(CANCER_TYPES) == len(set(CANCER_TYPES))
    for term in CANCER_TYPES:
        assert term == term.lower().strip()


def test_state_aliases_fold_to_postal():
    assert normalize("North Dakota") == "nd"
    assert normalize("NEW MEXICO") == "nm"
    assert normalize("Va") == "va"
    assert normalize("nd") == "nd"


def test_state_alias_never_touches_free_text():
    # exact full-string matches only - a state name inside longer text stays put
    assert normalize("lung cancer in north dakota") == "lung cancer in north dakota"


def test_explicit_none_items_fold_to_empty_in_lists():
    assert normalize(["none yet"]) is None
    assert normalize(["nil", "n/a"]) is None
    assert normalize(["EGFR exon 19 del", "nil"]) == ("egfr exon 19 del",)

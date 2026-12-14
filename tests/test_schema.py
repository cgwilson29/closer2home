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

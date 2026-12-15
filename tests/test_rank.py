"""Ranking pipeline v1 - deterministic pieces tested with fake embedders, no network."""

import pytest

from closer2home import rank


def trial(nct, title, condition="Non-Small Cell Lung Cancer", sites=None):
    return {"nct_id": nct, "title": title, "condition": condition, "sites": sites or []}


GAINESESITE = {"lat": 29.6516, "lon": -82.3248, "city": "Gainesville", "state": "FL"}
SEATTLESITE = {"lat": 47.6062, "lon": -122.3321, "city": "Seattle", "state": "WA"}


class FakeEmbedder:
    """Maps exact texts to fixed vectors; unknown texts raise so tests stay explicit."""

    def __init__(self, mapping):
        self.mapping = mapping
        self.calls = []

    def embed(self, texts):
        self.calls.append(list(texts))
        return [self.mapping[t] for t in texts]


def test_cosine_similarity_known_values():
    assert rank.cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert rank.cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert rank.cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)


def test_cosine_rejects_mismatch_and_zero_vectors():
    with pytest.raises(ValueError):
        rank.cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])
    with pytest.raises(ValueError):
        rank.cosine_similarity([0.0, 0.0], [1.0, 0.0])


def test_profile_text_is_deterministic_and_skips_unstated():
    p = {"cancer_type": "lung", "age": 63, "sex": None, "biomarkers": ["EGFR exon 19 deletion"]}
    text = rank.profile_text(p)
    lines = text.split("\n")
    assert lines[0] == "age: 63"                        # schema order, not dict order
    assert any(l.startswith("biomarkers:") for l in lines)
    assert not any(l.startswith("sex:") for l in lines)  # unstated skipped
    # the same content in a different dict order renders identically
    assert rank.profile_text(dict(reversed(list(p.items())))) == text


def test_prefilter_diagnosis_uses_store_token_rule():
    trials = [
        trial("NCT1", "Advanced NSCLC Study"),
        trial("NCT2", "Metastatic Colorectal Trial", condition="Colorectal Cancer"),
    ]
    kept = rank.prefilter(trials, "non-small cell lung cancer")
    assert [t["nct_id"] for t in kept] == ["NCT1"]


def test_prefilter_radius_excludes_far_and_uncoordinated():
    trials = [
        trial("NCT1", "Near Trial", sites=[GAINESESITE]),
        trial("NCT2", "Far Trial", sites=[SEATTLESITE]),
        trial("NCT3", "No Coords Trial"),
    ]
    kept = rank.prefilter(trials, lat=29.65, lon=-82.32, radius_miles=100)
    assert [t["nct_id"] for t in kept] == ["NCT1"]


def test_prefilter_radius_without_center_fails_loud():
    with pytest.raises(ValueError):
        rank.prefilter([], radius_miles=100)


def test_rank_trials_orders_by_similarity_with_one_batched_call():
    trials = [trial("NCT1", "Alpha"), trial("NCT2", "Beta"), trial("NCT3", "Gamma")]
    profile = {"cancer_type": "lung"}
    ptext = rank.profile_text(profile)
    mapping = {
        ptext: [1.0, 0.0],
        rank.trial_text(trials[0]): [0.0, 1.0],   # orthogonal - least similar
        rank.trial_text(trials[1]): [0.9, 0.1],   # most similar
        rank.trial_text(trials[2]): [0.5, 0.5],   # middle
    }
    embedder = FakeEmbedder(mapping)
    ranked = rank.rank_trials(profile, trials, embedder)
    assert [r.nct_id for r in ranked] == ["NCT2", "NCT3", "NCT1"]
    assert len(embedder.calls) == 1               # one batched call, not N+1
    assert ranked[0].similarity > ranked[-1].similarity


def test_rank_trials_empty_prefilter_short_circuits():
    embedder = FakeEmbedder({})
    assert rank.rank_trials({"cancer_type": "lung"}, [], embedder) == []
    assert embedder.calls == []                   # no embedding work for empty candidates


def test_rank_trials_rejects_vector_count_mismatch():
    class ShortEmbedder:
        def embed(self, texts):
            return [[1.0]]  # one vector for two texts

    with pytest.raises(ValueError):
        rank.rank_trials({"cancer_type": "lung"}, [trial("NCT1", "Alpha")], ShortEmbedder())

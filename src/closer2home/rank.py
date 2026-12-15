"""Trial ranking pipeline v1 (Phase 3a): deterministic prefilter + similarity scoring.

ARCHITECTURE.md section 4 places the numeric honesty kernel and criterion labeling after
similarity; those need structured criteria, which arrive with the labeling increment
(Phase 3b). This module deliberately stops at what is deterministic and testable now:

    prefilter (diagnosis tokens + straight-line radius) -> batch embedding
    -> cosine similarity -> ranked list

The embedder is a required argument - there is no lexical fallback path, because a silent
downgrade would be exactly the "live run that was not live" this project exists to prevent.
Ties keep prefilter order (stable sort), which is documented rather than invented.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from .schema import PROFILE_FIELDS
from .store import haversine_miles, matches_diagnosis


class Embedder(Protocol):
    """Anything that turns texts into vectors (embeddings.embed wraps Gemini)."""

    def embed(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True)
class RankedTrial:
    nct_id: str
    title: str
    similarity: float


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Pure math. Raises ValueError on length mismatch or zero vectors - a silent
    0.0 would masquerade as "not similar"."""
    if len(a) != len(b):
        raise ValueError(f"vector length mismatch: {len(a)} vs {len(b)}")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        raise ValueError("zero vector has no direction; similarity undefined")
    return dot / (norm_a * norm_b)


def profile_text(profile: dict) -> str:
    """Deterministic rendering of a profile for embedding: 'field: value' lines in
    schema order, unstated fields skipped. The same renderer serves gold and extracted
    profiles so similarity never depends on dict ordering."""
    lines = []
    for field in PROFILE_FIELDS:
        value = profile.get(field)
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            value = "; ".join(str(v) for v in value)
        lines.append(f"{field}: {value}")
    return "\n".join(lines)


def trial_text(trial: dict) -> str:
    """Deterministic rendering of a trial record for embedding. v1 uses title +
    condition; statement-level embeddings arrive with the labeling increment."""
    parts = [trial.get("title") or "", trial.get("condition") or ""]
    return "\n".join(p for p in parts if p.strip())


def nearest_site_distance(trial: dict, lat: float, lon: float) -> float | None:
    """Straight-line miles to the trial's closest coordinate-bearing site, or None."""
    best = None
    for site in trial.get("sites") or []:
        slat, slon = site.get("lat"), site.get("lon")
        if slat is None or slon is None:
            continue
        d = haversine_miles(lat, lon, float(slat), float(slon))
        if best is None or d < best:
            best = d
    return best


def prefilter(
    trials: list[dict],
    diagnosis: str | None = None,
    *,
    lat: float | None = None,
    lon: float | None = None,
    radius_miles: float | None = None,
) -> list[dict]:
    """Deterministic first pass. Diagnosis matching reuses the store's token rule; a
    radius requires a center point and excludes trials without coordinates - documented
    behavior, never silent."""
    if radius_miles is not None and (lat is None or lon is None):
        raise ValueError("radius_miles requires lat and lon")
    kept = []
    for trial in trials:
        if diagnosis and not matches_diagnosis(trial, diagnosis):
            continue
        if radius_miles is not None:
            d = nearest_site_distance(trial, lat, lon)
            if d is None or d > radius_miles:
                continue
        kept.append(trial)
    return kept


def rank_trials(
    profile: dict,
    trials: list[dict],
    embedder: Embedder,
    *,
    diagnosis: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_miles: float | None = None,
) -> list[RankedTrial]:
    """Full v1 pipeline. One batched embedding call per run - never N+1."""
    candidates = prefilter(trials, diagnosis, lat=lat, lon=lon, radius_miles=radius_miles)
    if not candidates:
        return []
    texts = [profile_text(profile)] + [trial_text(t) for t in candidates]
    vectors = embedder.embed(texts)
    if len(vectors) != len(texts):
        raise ValueError(f"embedder returned {len(vectors)} vectors for {len(texts)} texts")
    profile_vec = vectors[0]
    scored = [
        (cosine_similarity(profile_vec, vec), trial)
        for trial, vec in zip(candidates, vectors[1:])
    ]
    scored.sort(key=lambda pair: -pair[0])  # stable: ties keep prefilter order
    return [
        RankedTrial(nct_id=t.get("nct_id", ""), title=t.get("title", ""), similarity=s)
        for s, t in scored
    ]

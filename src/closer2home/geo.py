"""Town-center coordinates for distance-based trial search (owner decision, December 15).

Distance spec from the owner's product direction: straight-line miles from the patient
profile's city+state to each trial's nearest coordinate-bearing site, with a selectable
radius up to MAX_RADIUS_MILES. This module supplies the center point; rank.py and
store.py already implement the straight-line measurement and nearest-site selection
(tested since Phase 3a).

Provenance: coordinates retrieved 2026-12-15 from OpenStreetMap Nominatim place lookups
(one request per town, rate-limited per their policy; every display name verified against
its county/state at build time) and committed here as a static table - no runtime geocoding
dependency, deterministic demos. Precision is ~4 decimals (~10 m); demo-scale distances do
not depend on finer values. Extend the table for new towns: unknown towns fail loud in the
app (visible reason, run disabled) rather than silently dropping distance filtering.
"""

from __future__ import annotations

import math

from .schema import STATE_ALIASES

MAX_RADIUS_MILES = 2000   # owner spec: slider maximum

# Case-insensitive state lookup over the schema's adjudicated aliases (names AND codes).
_STATE_LOOKUP = {str(k).lower(): v for k, v in STATE_ALIASES.items()}

# (city lowercased/whitespace-collapsed, state as stored) -> (lat, lon)
TOWN_COORDS: dict[tuple[str, str], tuple[float, float]] = {
    ("burney", "CA"): (40.8884, -121.6728),
    ("sebring", "FL"): (27.4957, -81.4410),
    ("devils lake", "ND"): (48.1128, -98.8651),
    ("salina", "KS"): (38.8403, -97.6114),
    ("cumberland", "MD"): (39.6526, -78.7624),
    ("ruidoso", "NM"): (33.3316, -105.6731),
    ("selma", "AL"): (32.4079, -87.0207),
    ("mexico", "MO"): (39.1698, -91.8829),
    ("abingdon", "VA"): (36.7104, -81.9752),
    ("murray", "KY"): (36.6106, -88.3021),
}


def resolve_town_coords(city: str | None, state: str | None) -> tuple[float, float] | None:
    """Center point for a profile's city+state, or None when not in the table.

    Case/whitespace-insensitive on both sides; states compare as stored (profiles carry
    two-letter codes after schema normalization).
    """
    if not city or not state:
        return None
    st_in = str(state).strip()
    # schema.STATE_ALIASES stores lowercase codes (repo convention); TOWN_COORDS
    # keys use postal uppercase, so fold here.
    code = _STATE_LOOKUP.get(st_in.lower(), st_in.upper()).upper()
    key = (" ".join(str(city).split()).lower(), code)
    return TOWN_COORDS.get(key)


def circle_polygon(
    lat: float, lon: float, radius_miles: float, n_points: int = 72
) -> list[list[float]]:
    """Geodesic-circle approximation as [lon, lat] pairs (pydeck PolygonLayer order).

    Closed ring (first point repeated last). Pure math on a spherical Earth; demo-scale
    precision is ample for a radius overlay. Locked by tests/test_geo.py.
    """
    if radius_miles <= 0:
        raise ValueError("radius must be positive")
    r_earth = 3958.7611  # mean Earth radius in miles (matches store.haversine_miles)
    delta = radius_miles / r_earth
    phi1, lam1 = math.radians(lat), math.radians(lon)
    ring: list[list[float]] = []
    for i in range(n_points + 1):
        theta = 2 * math.pi * i / n_points
        phi2 = math.asin(
            math.sin(phi1) * math.cos(delta)
            + math.cos(phi1) * math.sin(delta) * math.cos(theta)
        )
        lam2 = lam1 + math.atan2(
            math.sin(theta) * math.sin(delta) * math.cos(phi1),
            math.cos(delta) - math.sin(phi1) * math.sin(phi2),
        )
        ring.append([math.degrees(lam2), math.degrees(phi2)])
    return ring

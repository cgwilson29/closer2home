"""Distance map rendering - folium/Leaflet over OpenStreetMap raster tiles.

Why not pydeck TileLayer: the installed pydeck (0.9.4) ships no TileLayer implementation
for the deck.gl frontend Streamlit bundles, so tile layers render silently empty while
other layers draw - verified against the package contents on 2026-12-16. Folium's Leaflet
map is zoomable/pannable out of the box, defaults to OSM tiles (no API key), and carries
the required attribution itself.

Honesty notes: markers are CircleMarkers (no external icon CDN dependency); the radius
ring is a true geodesic circle in meters; site colors stay semantic (green within / red
beyond the current slider radius) - chrome never restyles data meaning.
"""

from __future__ import annotations

import folium

MILES_TO_METERS = 1609.344

# brand tokens for map chrome (semantic verdict colors live at their call sites)
RING_COLOR = "#69AAA1"        # sea glass
TOWN_COLOR = "#E98978"        # salmon
WITHIN_COLOR = "#2E7D32"      # green - within current radius
BEYOND_COLOR = "#C62828"      # red - beyond current radius


def distance_map_html(
    center_lat: float,
    center_lon: float,
    radius_miles: float,
    points: list[dict],
    center_label: str,
) -> str:
    """Self-contained Leaflet HTML: basemap + radius ring + town + trial sites.

    points entries need keys name/lat/lon/miles (miles may be None)/within (bool).
    Initial view fits the radius circle so the viewer sees roughly where they are.
    """
    m = folium.Map(location=[center_lat, center_lon], tiles="OpenStreetMap", zoom_start=6)
    ring = folium.Circle(
        [center_lat, center_lon],
        radius=float(radius_miles) * MILES_TO_METERS,
        color=RING_COLOR, weight=2, fill=True, fill_color=RING_COLOR, fill_opacity=0.08,
    )
    ring.add_to(m)
    m.fit_bounds(ring.get_bounds())

    folium.CircleMarker(
        [center_lat, center_lon], radius=9, color=TOWN_COLOR, weight=2,
        fill=True, fill_color=TOWN_COLOR, fill_opacity=0.95,
        popup=f"Search center: {center_label}", tooltip=center_label,
    ).add_to(m)

    for pt in points:
        color = WITHIN_COLOR if pt.get("within") else BEYOND_COLOR
        miles = pt.get("miles")
        label = f'{pt["name"]} · ~{miles} mi' if miles is not None else str(pt["name"])
        folium.CircleMarker(
            [float(pt["lat"]), float(pt["lon"])], radius=6, color=color, weight=1,
            fill=True, fill_color=color, fill_opacity=0.9, popup=label, tooltip=label,
        ).add_to(m)

    return m.get_root().render()

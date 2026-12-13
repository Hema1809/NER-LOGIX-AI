"""Geodesy helpers (no heavy GIS dependency) + NE India reference data.

State capital coordinates here are the *seed* values; scripts/validate_capitals.py cross-checks them
against Open-Meteo geocoding / OSM Nominatim and reports disagreement (they are never blindly trusted)."""
from __future__ import annotations

import math

EARTH_R_KM = 6371.0088

NE_STATES = ["Assam", "Arunachal Pradesh", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Sikkim", "Tripura"]

# (id, name, state, lat, lon) - seed coordinates of the 8 state capitals; elevation fetched live.
STATE_CAPITALS = [
    ("dispur", "Dispur", "Assam", 26.1433, 91.7898),
    ("itanagar", "Itanagar", "Arunachal Pradesh", 27.0844, 93.6053),
    ("imphal", "Imphal", "Manipur", 24.8170, 93.9368),
    ("shillong", "Shillong", "Meghalaya", 25.5788, 91.8933),
    ("aizawl", "Aizawl", "Mizoram", 23.7271, 92.7176),
    ("kohima", "Kohima", "Nagaland", 25.6751, 94.1086),
    ("gangtok", "Gangtok", "Sikkim", 27.3389, 88.6065),
    ("agartala", "Agartala", "Tripura", 23.8315, 91.2868),
]

# Bounding box of NE India (generous) - used for input validation of coordinates.
NE_BBOX = (21.9, 29.5, 85.9, 97.5)  # min_lat, max_lat, min_lon, max_lon


def in_ne_bbox(lat: float, lon: float) -> bool:
    return NE_BBOX[0] <= lat <= NE_BBOX[1] and NE_BBOX[2] <= lon <= NE_BBOX[3]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R_KM * math.asin(min(1.0, math.sqrt(a)))


def point_segment_distance_km(plat: float, plon: float, a: tuple, b: tuple) -> tuple[float, float]:
    """Distance (km) from point to segment a-b (lat,lon), via local equirectangular projection.
    Returns (distance_km, t) where t in [0,1] is the projection parameter along a->b."""
    lat0 = math.radians(plat)
    kx = 111.320 * math.cos(lat0)
    ky = 110.574
    ax, ay = (a[1] - plon) * kx, (a[0] - plat) * ky
    bx, by = (b[1] - plon) * kx, (b[0] - plat) * ky
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(ax, ay), 0.0
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
    return math.hypot(ax + t * dx, ay + t * dy), t


def polyline_length_km(coords: list[tuple]) -> float:
    return sum(haversine_km(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1]) for i in range(len(coords) - 1))


def point_polyline_distance_km(lat: float, lon: float, coords: list[tuple]) -> float:
    if len(coords) == 1:
        return haversine_km(lat, lon, coords[0][0], coords[0][1])
    return min(point_segment_distance_km(lat, lon, coords[i], coords[i + 1])[0] for i in range(len(coords) - 1))


def slope_deg(dz_m: float, run_m: float) -> float:
    return math.degrees(math.atan2(abs(dz_m), run_m)) if run_m > 0 else 0.0

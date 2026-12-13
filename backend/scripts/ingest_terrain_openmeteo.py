"""Elevation + slope samples from the Open-Meteo Elevation API (Copernicus DEM GLO-90, ~90 m) - no GDAL/rasterio needed.
For each sample point we query elevation at the centre and 4 neighbours (+/- STEP deg) and compute slope by central differences.
Samples: villages, road-segment midpoints (--roads N, every Nth segment), state capitals, or a --grid S W N E STEP_DEG.
Usage: python scripts/ingest_terrain_openmeteo.py --capitals --villages --roads 10
Not verified in the sandbox (no network). Slope from a 90 m DEM understates local road-cut slopes - see documentation/DOCUMENTATION.md (section 15)."""
import argparse
import math
import time
from datetime import datetime, timezone

import _common
import httpx

from app.config import get_settings
from app.gis.geo import STATE_CAPITALS, haversine_km
from app.repositories import repo
from app.utils.helpers import with_location

STEP = 0.001  # ~111 m


def elevations(points):
    s = get_settings(); out = []
    with httpx.Client(timeout=s.http_timeout_s) as c:
        for i in range(0, len(points), 100):
            chunk = points[i:i + 100]
            r = c.get(s.open_meteo_elevation_url, params={"latitude": ",".join(f"{p[0]:.5f}" for p in chunk), "longitude": ",".join(f"{p[1]:.5f}" for p in chunk)})
            r.raise_for_status(); out += r.json()["elevation"]; time.sleep(0.5)
    return out


def sample(points):
    pts = []
    for la, lo in points:
        pts += [(la, lo), (la + STEP, lo), (la - STEP, lo), (la, lo + STEP), (la, lo - STEP)]
    el = elevations(pts); rows = []
    for i, (la, lo) in enumerate(points):
        c, n, s, e, w = el[i * 5:i * 5 + 5]
        if any(v is None for v in (c, n, s, e, w)):
            continue
        dy = haversine_km(la + STEP, lo, la - STEP, lo) * 1000; dx = haversine_km(la, lo + STEP, la, lo - STEP) * 1000
        slope = math.degrees(math.atan(math.hypot((e - w) / dx, (n - s) / dy)))
        rows.append((la, lo, float(c), round(slope, 2)))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capitals", action="store_true"); ap.add_argument("--villages", action="store_true"); ap.add_argument("--roads", type=int, default=0)
    ap.add_argument("--grid", nargs=5, type=float, metavar=("S", "W", "N", "E", "STEP"))
    a = ap.parse_args(); pts = []
    if a.capitals: pts += [(c[3], c[4]) for c in STATE_CAPITALS]
    if a.villages: pts += [(v["lat"], v["lon"]) for v in repo("villages").find({}, limit=100000)]
    if a.roads: pts += [(s["lat"], s["lon"]) for i, s in enumerate(repo("road_segments").find({}, limit=500000)) if i % a.roads == 0]
    if a.grid:
        S, W, N, E, st = a.grid; la = S
        while la <= N:
            lo = W
            while lo <= E: pts.append((la, lo)); lo += st
            la += st
    print(f"{len(pts)} points -> {len(pts) * 5} elevation lookups")
    n = 0
    for la, lo, z, sl in sample(pts):
        if repo("terrain_features").find_one({"lat": round(la, 5), "lon": round(lo, 5)}):
            continue
        repo("terrain_features").insert(with_location({"elevation_m": z, "slope_deg": sl, "source": "Copernicus DEM GLO-90 via Open-Meteo elevation API", "resolution_m": 90,
                                                       "retrieved_at": datetime.now(timezone.utc)}, round(la, 5), round(lo, 5))); n += 1
    repo("data_sources").upsert({"name": "Copernicus DEM (Open-Meteo elevation API)"}, {"name": "Copernicus DEM (Open-Meteo elevation API)", "url": "https://open-meteo.com/en/docs/elevation-api",
                                "licence": "Copernicus DEM: free and open; Open-Meteo CC BY 4.0", "retrieved_at": datetime.now(timezone.utc), "coverage": "global 90 m",
                                "processing": "slope = central differences over +/-0.001 deg", "limitations": "90 m grid; point samples only; slope smoothed."})
    print("inserted", n)


main()

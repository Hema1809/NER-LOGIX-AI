"""State + district boundaries for the 8 NE states from geoBoundaries (gbOpen, CC BY 4.0).
Writes data/boundaries/ne_state.geojson and ne_district.geojson and loads district names into MongoDB (`districts`).
Needs internet. NOT verified in the development sandbox (no network) - the API shape below follows geoBoundaries' public docs.
Usage: python scripts/ingest_boundaries.py
Fallback: download IND ADM1/ADM2 GeoJSON manually from https://www.geoboundaries.org/ and pass --adm1 FILE --adm2 FILE."""
import argparse
import json
import sys
from datetime import datetime, timezone

import _common
import httpx

from app.gis.geo import NE_STATES

API = "https://www.geoboundaries.org/api/current/gbOpen/IND/{lvl}/"


def fetch(lvl):
    meta = httpx.get(API.format(lvl=lvl), timeout=60, follow_redirects=True).json()
    meta = meta[0] if isinstance(meta, list) else meta
    url = meta.get("gjDownloadURL") or meta.get("simplifiedGeometryGeoJSON")
    data = httpx.get(url, timeout=300, follow_redirects=True).json()
    return data, meta


def name_of(props):
    return props.get("shapeName") or props.get("NAME_1") or props.get("NAME_2") or props.get("name")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adm1"); ap.add_argument("--adm2")
    a = ap.parse_args()
    out = {}
    for lvl, path in (("ADM1", a.adm1), ("ADM2", a.adm2)):
        if path:
            data, meta = json.load(open(path, encoding="utf-8")), {"buildDate": "manual file", "license": "see source"}
        else:
            try:
                data, meta = fetch(lvl)
            except Exception as e:
                print(f"FAILED to download {lvl}: {e}\nDownload manually and re-run with --adm1/--adm2."); sys.exit(1)
        out[lvl] = (data, meta)
    ne_lower = {s.lower() for s in NE_STATES}
    st = [f for f in out["ADM1"][0]["features"] if (name_of(f["properties"]) or "").lower() in ne_lower]
    (_common.BACKEND.parent / "data" / "boundaries" / "ne_state.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": st}), encoding="utf-8")
    print(f"states written: {len(st)} (expected 8)")
    # districts: keep those whose representative point falls in a NE state bbox
    dist = []
    for f in out["ADM2"][0]["features"]:
        g = f["geometry"]; pts = g["coordinates"][0][0] if g["type"] == "MultiPolygon" else g["coordinates"][0]
        lon, lat = pts[0][0], pts[0][1]
        for s, (S, W, N, E) in _common.NE_BBOXES.items():
            if S <= lat <= N and W <= lon <= E:
                f["properties"]["state_guess"] = s; dist.append(f); break
    (_common.BACKEND.parent / "data" / "boundaries" / "ne_district.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": dist}), encoding="utf-8")
    print(f"districts written: {len(dist)} (state assignment is a bbox heuristic - verify)")
    from app.repositories import repo
    for f in dist:
        nm = name_of(f["properties"])
        if nm and not repo("districts").find_one({"name": nm, "state": f["properties"]["state_guess"]}):
            repo("districts").insert({"name": nm, "state": f["properties"]["state_guess"], "source": "geoBoundaries gbOpen", "weather_site": False})
    repo("data_sources").upsert({"name": "geoBoundaries"}, {"name": "geoBoundaries", "url": "https://www.geoboundaries.org/", "licence": "CC BY 4.0", "retrieved_at": datetime.now(timezone.utc),
                                                           "coverage": "India ADM1/ADM2 filtered to NE", "limitations": "State assignment heuristic; boundary generalisation; district HQ not included."})


main()

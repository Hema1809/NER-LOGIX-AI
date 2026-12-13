"""Import OSM roads + POIs for a bounding box into MongoDB (also used by scripts/ingest_osm.py).
Not executed in the development sandbox (no access to the Overpass API) - see documentation/TEST_RESULTS.md."""
from __future__ import annotations

from app.gis import osm
from app.repositories import repo
from app.security.audit import audit
from app.services import roads
from app.utils.helpers import utcnow


def _bulk(col: str, docs: list[dict], key: str) -> int:
    n = 0
    r = repo(col)
    for d in docs:
        if r.find_one({key: d[key]}):
            continue
        if "_id" not in d:
            d = {**d}
        r.insert(d)
        n += 1
    return n


async def import_bbox(south: float, west: float, north: float, east: float, user: dict | None = None, what: str = "all") -> dict:
    if (north - south) * (east - west) > 1.0:
        raise ValueError("Bounding box too large for the public Overpass API (max 1 square degree). Split it into tiles.")
    out = {"bbox": [south, west, north, east], "retrieved_at": utcnow().isoformat(), "source": "OpenStreetMap via Overpass API (ODbL)"}
    if what in ("all", "roads"):
        segs = osm.parse_overpass_roads(await osm.overpass(osm.roads_query(south, west, north, east)))
        out["road_segments_new"] = _bulk("road_segments", segs, "_id")
        out["road_segments_parsed"] = len(segs)
        roads.invalidate()
    if what in ("all", "pois"):
        p = osm.parse_overpass_pois(await osm.overpass(osm.pois_query(south, west, north, east)))
        out["hospitals_new"] = _bulk("hospitals", p["hospitals"], "osm_id")
        out["fuel_new"] = _bulk("fuel_facilities", p["fuel"], "osm_id")
        out["ev_new"] = _bulk("ev_facilities", p["ev"], "osm_id")
        out["settlements_found"] = len(p["settlements"])
        new_v = 0
        for s in p["settlements"]:
            if s["place"] in ("village", "hamlet") and s.get("name") and not repo("villages").find_one({"osm_id": s["osm_id"]}):
                repo("villages").insert({"name": s["name"], "lat": s["lat"], "lon": s["lon"], "location": s["location"], "osm_id": s["osm_id"], "state": None, "district": None,
                                         "population": s.get("population"), "population_source": s.get("population_source"), "source": "OpenStreetMap", "settlement_type": s["place"]})
                new_v += 1
        out["villages_new"] = new_v
    repo("data_sources").upsert({"name": "OpenStreetMap (Overpass)"}, {"name": "OpenStreetMap (Overpass)", "url": "https://overpass-api.de/api/interpreter", "licence": "ODbL 1.0",
                                                                    "retrieved_at": utcnow(), "coverage": f"bbox {out['bbox']}", "limitations": "Mapped != passable; facility availability unknown; population often missing."})
    audit(user, "osm.import", "system", "", out)
    return out

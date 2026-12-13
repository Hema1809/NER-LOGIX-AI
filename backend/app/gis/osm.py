"""OpenStreetMap ingestion: Overpass queries + pure parsers.

Data (c) OpenStreetMap contributors, ODbL 1.0. https://www.openstreetmap.org/copyright
Be polite to the public Overpass API: small bounding boxes, one request at a time, descriptive User-Agent.
Mapped != passable and mapped fuel stations != fuel available - these flags are carried into the data model."""
from __future__ import annotations

import re
from collections import Counter

from app.config import get_settings
from app.gis.geo import haversine_km

ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "service", "track", "path",
                "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}
USER_AGENT = "NER-LOGIX-AI/1.0 (academic decision-support prototype)"
MAX_CHUNK_M = 500.0


def roads_query(south: float, west: float, north: float, east: float, classes: str = "motorway|trunk|primary|secondary|tertiary|unclassified|track") -> str:
    return (f'[out:json][timeout:120];(way["highway"~"^({classes})$"]({south},{west},{north},{east}););out body;>;out skel qt;')


def pois_query(south: float, west: float, north: float, east: float) -> str:
    b = f"({south},{west},{north},{east})"
    return ("[out:json][timeout:120];("
            f'nwr["amenity"="hospital"]{b};nwr["amenity"="clinic"]{b};nwr["healthcare"="hospital"]{b};'
            f'nwr["amenity"="fuel"]{b};nwr["amenity"="charging_station"]{b};'
            f'node["place"~"^(village|hamlet|town|city)$"]{b};'
            ");out center tags;")


async def overpass(query: str, client=None) -> dict:
    import httpx

    s = get_settings()
    own = client is None
    client = client or httpx.AsyncClient(timeout=max(s.http_timeout_s, 120.0), headers={"User-Agent": USER_AGENT})
    try:
        r = await client.post(s.overpass_url, data={"data": query})
        r.raise_for_status()
        return r.json()
    finally:
        if own:
            await client.aclose()


def _maxspeed(v: str | None) -> float | None:
    if not v:
        return None
    m = re.match(r"^\s*(\d+)\s*(mph)?", v)
    if not m:
        return None
    n = float(m.group(1))
    return round(n * 1.609, 0) if m.group(2) else n


def parse_overpass_roads(payload: dict, max_chunk_m: float = MAX_CHUNK_M) -> list[dict]:
    """Overpass JSON -> `road_segments` documents. Each OSM way is split at junction nodes (nodes shared with another
    way) and at most every `max_chunk_m`, so connectivity is preserved and each segment is short enough for precise
    incident association. `u`/`v` are OSM node ids as strings."""
    nodes = {e["id"]: (e["lat"], e["lon"]) for e in payload.get("elements", []) if e["type"] == "node" and "lat" in e}
    ways = [e for e in payload.get("elements", []) if e["type"] == "way" and (e.get("tags") or {}).get("highway") in ROAD_CLASSES]
    use = Counter(n for w in ways for n in set(w.get("nodes", [])))
    segs = []
    for w in ways:
        tags = w["tags"]
        wn = [n for n in w.get("nodes", []) if n in nodes]
        if len(wn) < 2:
            continue
        hw = tags["highway"]
        start, acc, coords, idx = 0, 0.0, [nodes[wn[0]]], 0
        for i in range(1, len(wn)):
            acc += haversine_km(*nodes[wn[i - 1]], *nodes[wn[i]]) * 1000
            coords.append(nodes[wn[i]])
            is_end = i == len(wn) - 1
            if is_end or use[wn[i]] > 1 or acc >= max_chunk_m:
                u, v = wn[start], wn[i]
                if u != v:
                    mid = coords[len(coords) // 2]
                    segs.append({
                        "_id": f"osm{w['id']}-{idx}", "osm_way_id": w["id"], "u": str(u), "v": str(v), "name": tags.get("name") or tags.get("ref"),
                        "road_class": hw.replace("_link", "") if hw.endswith("_link") else hw, "surface": tags.get("surface"),
                        "maxspeed_kmh": _maxspeed(tags.get("maxspeed")), "oneway": tags.get("oneway") in ("yes", "true", "1"),
                        "bridge": tags.get("bridge") in ("yes", "viaduct"), "length_m": round(acc, 1),
                        "geometry": {"type": "LineString", "coordinates": [[c[1], c[0]] for c in coords]},
                        "lat": mid[0], "lon": mid[1], "location": {"type": "Point", "coordinates": [mid[1], mid[0]]},
                        "status": "unknown", "source": "OpenStreetMap", "restrictions": {},
                    })
                    idx += 1
                start, acc, coords = i, 0.0, [nodes[wn[i]]]
    return segs


def parse_overpass_pois(payload: dict) -> dict:
    """-> {'hospitals': [...], 'fuel': [...], 'ev': [...], 'settlements': [...]} (all provenance 'mapped')."""
    out = {"hospitals": [], "fuel": [], "ev": [], "settlements": []}
    for e in payload.get("elements", []):
        tags = e.get("tags") or {}
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        base = {"osm_id": f"{e['type'][0]}{e['id']}", "name": tags.get("name"), "lat": lat, "lon": lon,
                "location": {"type": "Point", "coordinates": [lon, lat]}, "source": "OpenStreetMap"}
        am = tags.get("amenity")
        if am in ("hospital", "clinic") or tags.get("healthcare") == "hospital":
            out["hospitals"].append({**base, "facility_type": am or "hospital", "beds": tags.get("beds")})
        elif am == "fuel":
            out["fuel"].append({**base, "kind": "fuel", "provenance": "mapped", "brand": tags.get("brand"),
                                "availability": {"status": "unknown"}})
        elif am == "charging_station":
            out["ev"].append({**base, "kind": "ev", "provenance": "mapped", "capacity": tags.get("capacity"), "operator": tags.get("operator"),
                              "availability": {"status": "unknown"}})
        elif tags.get("place") in ("village", "hamlet", "town", "city"):
            pop = tags.get("population")
            out["settlements"].append({**base, "place": tags["place"],
                                       "population": int(pop) if pop and pop.isdigit() else None,
                                       "population_source": "OSM population tag" if pop and pop.isdigit() else None})
    return out

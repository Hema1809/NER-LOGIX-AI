"""SIMULATION / DEMONSTRATION dataset for the end-to-end scenario.

Everything created here is flagged `is_simulation: true`, named with a 'DEMO-' prefix, and shown with a
SIMULATION badge in the UI. It is a small synthetic grid road network with fictional villages placed in an
empty-of-meaning area; it does NOT represent real roads, villages, populations, stock or vehicles.
Real data comes from the ingestion scripts (OSM, NASA, DEM, Open-Meteo)."""
from __future__ import annotations

from app.gis.geo import haversine_km
from app.repositories import repo
from app.security.audit import audit
from app.services import masterdata, roads
from app.utils.helpers import utcnow, with_location

LAT0, LON0, STEP = 25.60, 91.85, 0.03
N = 4
TAG = {"is_simulation": True, "data_label": "SIMULATION / DEMONSTRATION DATA"}


def _n(r, c):
    return (LAT0 + STEP * r, LON0 + STEP * c)


def _seg(i, a, b, ra, ca, rb, cb, cls, grad):
    (la, oa), (lb, ob) = _n(ra, ca), _n(rb, cb)
    mid = ((la + lb) / 2, (oa + ob) / 2)
    return {"_id": f"demo-s{i}", "u": a, "v": b, "name": f"DEMO-road-{i}", "road_class": cls, "surface": "asphalt", "gradient_pct": grad,
            "length_m": haversine_km(la, oa, lb, ob) * 1000, "geometry": {"type": "LineString", "coordinates": [[oa, la], [ob, lb]]},
            "lat": mid[0], "lon": mid[1], "location": {"type": "Point", "coordinates": [mid[1], mid[0]]}, "status": "unknown",
            "restrictions": {}, "source": "SIMULATION", **TAG}


def is_loaded() -> bool:
    return repo("villages").count({"is_simulation": True}) > 0


def load_demo(user: dict) -> dict:
    if is_loaded():
        return {"loaded": False, "note": "demonstration data already present"}
    segs, i = [], 0
    for r in range(N):
        for c in range(N):
            if c + 1 < N:
                i += 1
                segs.append(_seg(i, f"d{r}{c}", f"d{r}{c + 1}", r, c, r, c + 1, "secondary" if r == 0 else "tertiary", 14.0 if (r, c) == (2, 1) else 6.0))
            if r + 1 < N:
                i += 1
                segs.append(_seg(i, f"d{r}{c}", f"d{r + 1}{c}", r, c, r + 1, c, "tertiary" if c == 0 else "unclassified", 8.0))
    for s in segs:
        repo("road_segments").insert(s)
    vil = [("DEMO-Village Alpha", 3, 3, 420, True), ("DEMO-Village Beta", 3, 0, None, False), ("DEMO-Village Gamma", 1, 3, 150, False)]
    ids = {}
    for name, r, c, pop, hf in vil:
        la, lo = _n(r, c)
        d = {"name": name, "state": "Meghalaya", "district": "DEMO-District", "lat": la + 0.002, "lon": lo + 0.002, "has_health_facility": hf,
             "has_alternative_access": None, **TAG}
        if pop:
            d.update(population=pop, population_source="SIMULATION value (not real)")
        ids[name] = masterdata.save_village(user, d)["_id"]
    la, lo = _n(2, 2)
    repo("hospitals").insert({"name": "DEMO-Hospital", "lat": la, "lon": lo, "location": {"type": "Point", "coordinates": [lo, la]}, "facility_type": "hospital", **TAG})
    for kind, col, (r, c) in (("fuel", "fuel_facilities", (1, 1)), ("ev", "ev_facilities", (2, 3))):
        la, lo = _n(r, c)
        repo(col).insert({"name": f"DEMO-{kind}-station", "lat": la, "lon": lo, "location": {"type": "Point", "coordinates": [lo, la]}, "kind": kind,
                          "provenance": "mapped", "availability": {"status": "unknown"}, **TAG})
    needs = [("DEMO-Village Alpha", "medicine", 30, 5), ("DEMO-Village Alpha", "food", 60, 3), ("DEMO-Village Beta", "food", 80, 3),
             ("DEMO-Village Beta", "drinking_water", 40, 4), ("DEMO-Village Gamma", "food", 40, 2)]
    for vn, ct, q, u in needs:
        masterdata.save_need(user, {"village_id": ids[vn], "cargo_type": ct, "quantity": q, "urgency": u, **TAG})
    for ct, q, w in (("food", 200, 10), ("medicine", 60, 2), ("drinking_water", 100, 20)):
        masterdata.save_cargo(user, {"cargo_type": ct, "available_quantity": q, "unit_weight_kg": w, "divisible": False, **TAG})
    la, lo = _n(0, 0)
    for code, vt, cap, rng, lvl in (("DEMO-PK1", "pickup_4x4", 900, 450, 80), ("DEMO-MT1", "mini_truck", 1500, 600, 90), ("DEMO-TR1", "truck", 3000, 700, 70)):
        masterdata.save_vehicle(user, {"vehicle_code": code, "vehicle_type": vt, "capacity_kg": cap, "range_km_full": rng, "energy_level_pct": lvl, "fuel_type": "diesel",
                                       "lat": la, "lon": lo, "base_name": "DEMO-Depot", **TAG})
    roads.invalidate()
    audit(user, "demo.load", "system", "", {"segments": len(segs)})
    return {"loaded": True, "segments": len(segs), "villages": ids, "depot": {"lat": la, "lon": lo, "name": "DEMO-Depot"}, "label": TAG["data_label"]}


def clear_demo(user: dict) -> dict:
    n = {}
    for col in ("road_segments", "villages", "village_needs", "cargo_inventory", "vehicles", "hospitals", "fuel_facilities", "ev_facilities",
                "incidents", "field_reports", "delivery_plans", "alerts"):
        n[col] = repo(col).delete_many({"is_simulation": True})
    roads.invalidate()
    audit(user, "demo.clear", "system", "", n)
    return n

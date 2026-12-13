"""GIS Live Map data feed (Module 2). Each layer is GeoJSON with a `kind` property so the UI can use distinct symbols for
predicted / historical / reported / verified events. Vehicle positions are included ONLY if a live tracking source exists
(none is integrated), so that layer is always empty here and says why."""
from __future__ import annotations

import json
from pathlib import Path

from app.config import get_settings
from app.gis.geo import STATE_CAPITALS
from app.repositories import repo
from app.services import risk, roads, weather_service

VERIFIED = {"VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED"}


def _fc(features, **extra):
    return {"type": "FeatureCollection", "features": features, **extra}


def _pt(doc, props):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [doc["lon"], doc["lat"]]}, "properties": props}


def boundaries(level: str) -> dict:
    p = Path(get_settings().data_dir) / "boundaries" / f"ne_{level}.geojson"
    if not p.exists():
        return {"available": False, "reason": f"{p.name} not found. Run scripts/ingest_boundaries.py (geoBoundaries, CC BY 4.0).", **_fc([])}
    return {"available": True, **json.loads(p.read_text(encoding="utf-8"))}


def layer(name: str, state: str | None = None, district: str | None = None, limit: int = 5000) -> dict:
    flt: dict = {}
    if state:
        flt["state"] = state
    if district:
        flt["district"] = district
    if name == "capitals":
        return _fc([_pt({"lat": c[3], "lon": c[4]}, {"kind": "state_capital", "name": c[1], "state": c[2]}) for c in STATE_CAPITALS if not state or c[2] == state])
    if name == "district_hq":
        return _fc([_pt(d, {"kind": "district_hq", "name": d["name"], "state": d["state"]}) for d in repo("districts").find(flt, limit=limit) if d.get("lat") is not None])
    if name == "villages":
        return _fc([_pt(v, {"kind": "village", "id": v["_id"], "name": v["name"], "state": v.get("state"), "district": v.get("district"), "population": v.get("population"),
                            "population_source": v.get("population_source"), "simulation": bool(v.get("is_simulation"))}) for v in repo("villages").find(flt, limit=limit)])
    if name == "hospitals":
        return _fc([_pt(h, {"kind": "hospital", "name": h.get("name"), "type": h.get("facility_type"), "source": h.get("source"), "simulation": bool(h.get("is_simulation"))})
                    for h in repo("hospitals").find({}, limit=limit)])
    if name in ("fuel", "ev"):
        col = "fuel_facilities" if name == "fuel" else "ev_facilities"
        return _fc([_pt(f, {"kind": name, "id": f["_id"], "name": f.get("name"), "provenance": f.get("provenance"), "availability": (f.get("availability") or {}).get("status", "unknown"),
                            "note": "Mapped facility: current fuel/charger availability is unknown unless verified.", "simulation": bool(f.get("is_simulation"))})
                    for f in repo(col).find({}, limit=limit)])
    if name == "weather":
        return _fc([_pt(r, {"kind": "weather", "name": r["name"], "status": r["status"], "temperature_c": r.get("temperature_c"), "rain_past_24h_mm": r.get("rain_past_24h_mm"),
                            "rain_next_24h_mm": r.get("rain_next_24h_mm"), "risk": r["risk"]["level"], "last_success_at": str(r.get("last_success_at") or "never")})
                    for r in weather_service.all_readings() if not state or r["state"] == state])
    if name == "historical":
        return risk.historical_events(limit, state)
    if name in ("incidents", "predicted", "reported", "verified"):
        feats = []
        for i in repo("incidents").find(flt, limit=limit):
            st = i["status"]
            kind = "predicted" if st == "PREDICTED" else "verified" if st in VERIFIED else "reported" if st in ("REPORTED", "UNDER_REVIEW", "UNVERIFIED") else "closed_or_rejected"
            if name != "incidents" and kind != name:
                continue
            feats.append(_pt(i, {"kind": kind, "id": i["_id"], "status": st, "type": i["incident_type"], "severity": i.get("severity"), "description": i.get("description"),
                                 "simulation": bool(i.get("is_simulation")), "source": i.get("source")}))
        return _fc(feats)
    if name == "reports":
        return _fc([_pt(r, {"kind": "report", "id": r["_id"], "type": r["report_type"], "severity": r["severity"], "review_status": r["review_status"], "simulation": bool(r.get("is_simulation"))})
                    for r in repo("field_reports").find(flt, limit=limit)])
    if name == "roads":
        return roads.segment_geojson(limit=min(limit, 8000))
    if name == "routes":
        feats = []
        for p in repo("delivery_plans").find({"status": {"$in": ["APPROVED", "IN_PROGRESS", "PENDING_APPROVAL", "REPLAN_REQUIRED", "STOPPED_FOR_REVIEW"]}}, limit=50):
            for r in p["routes"]:
                for leg in r["legs"]:
                    if leg.get("coordinates"):
                        feats.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[c[1], c[0]] for c in leg["coordinates"]]},
                                      "properties": {"kind": "delivery_route", "plan_id": p["_id"], "status": p["status"], "vehicle": r["vehicle_code"], "risk": leg.get("risk_level"),
                                                     "simulation": bool(p.get("is_simulation"))}})
        return _fc(feats)
    if name == "vehicles":
        return _fc([], note="No live vehicle tracking source is integrated, so no vehicle positions are shown (base locations are not live positions).")
    if name == "terrain":
        return risk.terrain_geojson(limit)
    return _fc([], error=f"unknown layer {name}")


LAYERS = ["capitals", "district_hq", "villages", "hospitals", "fuel", "ev", "weather", "historical", "predicted", "reported", "verified", "reports", "roads", "routes", "vehicles", "terrain"]


def search(q: str, limit: int = 15) -> list[dict]:
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    out = []
    for c in STATE_CAPITALS:
        if q in c[1].lower() or q in c[2].lower():
            out.append({"type": "state_capital", "name": f"{c[1]} ({c[2]})", "lat": c[3], "lon": c[4]})
    for col, t in (("villages", "village"), ("districts", "district"), ("hospitals", "hospital")):
        for d in repo(col).find({"name": {"$regex": q, "$options": "i"}}, limit=limit):
            if d.get("lat") is not None:
                out.append({"type": t, "name": d["name"], "lat": d["lat"], "lon": d["lon"], "state": d.get("state")})
    return out[:limit]

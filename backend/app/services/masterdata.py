"""Villages, needs, cargo inventory, vehicles, fuel/EV facilities (Modules 10-13). Validation + CRUD + derived facts."""
from __future__ import annotations

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.gis.geo import NE_STATES, haversine_km, in_ne_bbox
from app.logistics.fuel import facility_reliability
from app.logistics.priority import rank_villages
from app.logistics.vehicles import VEHICLE_TYPES
from app.repositories import geo_near_filter, repo
from app.security.audit import audit
from app.utils.helpers import utcnow, with_location

CARGO_TYPES = ["medicine", "medicine_cold", "vaccine", "food", "drinking_water", "emergency_supplies", "construction_materials", "agri_supplies",
               "fuel", "chemicals", "fertilizer", "other"]
NEED_STATUS = ["open", "partially_fulfilled", "fulfilled", "cancelled"]


def _need(d: dict, keys: list[str]) -> None:
    missing = [k for k in keys if d.get(k) in (None, "")]
    if missing:
        raise ValidationFailed("missing required fields: " + ", ".join(missing))


# ---------------------------- villages -------------------------------------------------
def save_village(user: dict, data: dict, village_id: str | None = None) -> dict:
    d = dict(data)
    if village_id is None:
        _need(d, ["name", "state", "lat", "lon"])
    if d.get("state") and d["state"] not in NE_STATES:
        raise ValidationFailed(f"state must be one of {NE_STATES}")
    if d.get("lat") is not None and not in_ne_bbox(float(d["lat"]), float(d["lon"])):
        raise ValidationFailed("coordinates outside NE region")
    if d.get("population") is not None:
        if int(d["population"]) < 0:
            raise ValidationFailed("population cannot be negative")
        if not d.get("population_source"):
            raise ValidationFailed("population_source (e.g. 'Census 2011', 'District office letter 12/3') is required whenever population is given; leave both empty if unknown")
        d["population"] = int(d["population"])
    allowed = {"name", "state", "district", "lat", "lon", "population", "population_source", "has_health_facility", "has_alternative_access", "facilities",
               "notes", "is_simulation", "access_notes"}
    doc = {k: v for k, v in d.items() if k in allowed}
    if "lat" in doc:
        with_location(doc, float(doc["lat"]), float(doc["lon"]))
    if village_id:
        out = repo("villages").update(village_id, doc)
        audit(user, "village.update", "village", village_id, {k: v for k, v in doc.items() if k != "location"})
    else:
        out = repo("villages").insert(doc)
        audit(user, "village.create", "village", out["_id"], {"name": doc["name"]})
    return out


def village_access_status(v: dict) -> str:
    segs = [s for s in repo("road_segments").find(geo_near_filter(v["lat"], v["lon"], 3.0), limit=200)
            if haversine_km(v["lat"], v["lon"], s.get("lat", 0), s.get("lon", 0)) <= 3.0]
    if not segs:
        return "unknown"
    st = {s.get("status", "unknown") for s in segs}
    if st == {"closed"}:
        return "closed"
    if "open" in st and "closed" not in st:
        return "open" if "restricted" not in st else "restricted"
    if "restricted" in st or "closed" in st:
        return "restricted"
    return "unknown"


def nearest_hospital_km(v: dict) -> float | None:
    hs = repo("hospitals").find(geo_near_filter(v["lat"], v["lon"], 120.0), limit=500)
    return round(min(haversine_km(v["lat"], v["lon"], h["lat"], h["lon"]) for h in hs), 1) if hs else None


def village_priorities(state: str | None = None, limit: int = 200) -> list[dict]:
    from app.services.weather_service import nearest_weather_level
    f = {"state": state} if state else {}
    vs = repo("villages").find(f, limit=limit)
    needs = {}
    for n in repo("village_needs").find({"status": {"$in": ["open", "partially_fulfilled"]}}, limit=5000):
        needs.setdefault(n["village_id"], []).append(n)
    weather, access = {}, {}
    for v in vs:
        v["distance_to_nearest_hospital_km"] = nearest_hospital_km(v)
        weather[v["_id"]] = nearest_weather_level(v["lat"], v["lon"])
        access[v["_id"]] = village_access_status(v)
    ranked = rank_villages(vs, needs, weather, access)
    for r in ranked:
        r["access_status"] = access.get(r["village_id"])
        r["weather_level"] = weather.get(r["village_id"])
    return ranked


def save_need(user: dict, data: dict, need_id: str | None = None) -> dict:
    d = dict(data)
    if need_id is None:
        _need(d, ["village_id", "cargo_type", "quantity", "urgency"])
        repo("villages").get(d["village_id"], required=True)
    if d.get("cargo_type") and d["cargo_type"] not in CARGO_TYPES:
        raise ValidationFailed(f"cargo_type must be one of {CARGO_TYPES}")
    if d.get("urgency") is not None and not (1 <= int(d["urgency"]) <= 5):
        raise ValidationFailed("urgency must be 1..5")
    if d.get("quantity") is not None and float(d["quantity"]) <= 0:
        raise ValidationFailed("quantity must be > 0")
    if d.get("status") and d["status"] not in NEED_STATUS:
        raise ValidationFailed(f"status must be one of {NEED_STATUS}")
    doc = {k: v for k, v in d.items() if k in {"village_id", "cargo_type", "quantity", "urgency", "status", "notes", "deadline", "source", "is_simulation"}}
    doc.setdefault("status", "open")
    if need_id:
        out = repo("village_needs").update(need_id, doc)
    else:
        doc["delivered_quantity"] = 0
        out = repo("village_needs").insert(doc)
    audit(user, "need.save", "village_need", out["_id"], {k: v for k, v in doc.items() if k != "deadline"})
    return out


# ---------------------------- inventory ------------------------------------------------
def save_cargo(user: dict, data: dict, cargo_id: str | None = None) -> dict:
    d = dict(data)
    if cargo_id is None:
        _need(d, ["cargo_type", "available_quantity", "unit_weight_kg"])
    if d.get("cargo_type") and d["cargo_type"] not in CARGO_TYPES:
        raise ValidationFailed(f"cargo_type must be one of {CARGO_TYPES}")
    if d.get("available_quantity") is not None and float(d["available_quantity"]) < 0:
        raise ValidationFailed("available_quantity cannot be negative")
    if d.get("unit_weight_kg") is not None and float(d["unit_weight_kg"]) <= 0:
        raise ValidationFailed("unit_weight_kg must be > 0")
    doc = {k: v for k, v in d.items() if k in {"cargo_type", "label", "available_quantity", "unit", "unit_weight_kg", "priority", "destination_village_id", "delivery_deadline",
                                              "storage_requirements", "cold_chain_required", "divisible", "location_note", "is_simulation"}}
    if "available_quantity" in doc:
        doc["available_quantity"] = float(doc["available_quantity"])
    if cargo_id:
        out = repo("cargo_inventory").update(cargo_id, doc)
    else:
        doc.setdefault("priority", "normal")
        out = repo("cargo_inventory").insert(doc)
        out = repo("cargo_inventory").update(out["_id"], {"cargo_code": "CG-" + out["_id"][:6].upper()})
    audit(user, "cargo.save", "cargo", out["_id"], {k: v for k, v in doc.items() if k != "delivery_deadline"})
    return out


# ---------------------------- vehicles -------------------------------------------------
def save_vehicle(user: dict, data: dict, vehicle_id: str | None = None) -> dict:
    d = dict(data)
    if vehicle_id is None:
        _need(d, ["vehicle_code", "vehicle_type", "capacity_kg"])
    if d.get("vehicle_type") and d["vehicle_type"] not in VEHICLE_TYPES:
        raise ValidationFailed(f"vehicle_type must be one of {sorted(VEHICLE_TYPES)}")
    if d.get("capacity_kg") is not None and float(d["capacity_kg"]) <= 0:
        raise ValidationFailed("capacity_kg must be > 0")
    if d.get("energy_level_pct") is not None and not (0 <= float(d["energy_level_pct"]) <= 100):
        raise ValidationFailed("energy_level_pct must be 0..100")
    if d.get("fuel_type") and d["fuel_type"] not in ("petrol", "diesel", "ev", "electric", "cng", "none"):
        raise ValidationFailed("fuel_type must be petrol|diesel|ev|cng|none")
    if d.get("status") and d["status"] not in ("available", "assigned", "on_delivery", "maintenance", "unavailable"):
        raise ValidationFailed("invalid vehicle status")
    doc = {k: v for k, v in d.items() if k in {"vehicle_code", "vehicle_type", "capacity_kg", "gross_weight_t", "fuel_type", "energy_level_pct", "range_km_full",
                                              "road_restrictions", "status", "availability", "cold_chain", "lat", "lon", "base_name", "is_simulation", "notes"}}
    if doc.get("lat") is not None:
        with_location(doc, float(doc["lat"]), float(doc["lon"]))
        doc["location_source"] = "manual_base_location"  # NOT live tracking; no GPS tracking feed is integrated
    if vehicle_id:
        out = repo("vehicles").update(vehicle_id, doc)
    else:
        doc.setdefault("status", "available")
        out = repo("vehicles").insert(doc)
    audit(user, "vehicle.save", "vehicle", out["_id"], {"code": out.get("vehicle_code")})
    return out


# ---------------------------- facilities -----------------------------------------------
def list_facilities(kind: str | None = None, near: tuple | None = None, radius_km: float = 50, limit: int = 500) -> list[dict]:
    cols = [("fuel_facilities", "fuel"), ("ev_facilities", "ev")] if kind is None else [("fuel_facilities" if kind == "fuel" else "ev_facilities", kind)]
    out = []
    for col, k in cols:
        f = geo_near_filter(near[0], near[1], radius_km) if near else {}
        for fac in repo(col).find(f, limit=limit):
            fac["kind"] = k
            fac["reliability"] = facility_reliability(fac)
            out.append(fac)
    return out


def record_facility_availability(user: dict, kind: str, facility_id: str, status: str, note: str | None = None, verified: bool = False) -> dict:
    """User-reported availability (provenance 'user_reported'); `verified=True` needs facility.manage and promotes provenance to 'verified'."""
    from app.security.permissions import has_perm
    if status not in ("available", "unavailable", "limited"):
        raise ValidationFailed("status must be available|unavailable|limited")
    col = "fuel_facilities" if kind == "fuel" else "ev_facilities" if kind == "ev" else None
    if not col:
        raise ValidationFailed("kind must be fuel|ev")
    fac = repo(col).get(facility_id, required=True)
    if verified and not has_perm(user["role"], "facility.manage"):
        raise Forbidden("Only users with facility.manage can mark availability as verified.")
    if not has_perm(user["role"], "facility.manage") and not has_perm(user["role"], "report.create"):
        raise Forbidden("not allowed to report facility availability")
    now = utcnow()
    repo("facility_availability").insert({"facility_id": facility_id, "kind": kind, "status": status, "note": note, "reported_at": now,
                                          "reported_by": user["_id"], "provenance": "verified" if verified else "user_reported"})
    av = {"status": status, "note": note, "reported_at": now, "verified_at": now if verified else (fac.get("availability") or {}).get("verified_at")}
    patch = {"availability": av}
    if verified:
        patch["provenance"] = "verified"
    elif fac.get("provenance") == "mapped":
        patch["provenance"] = "user_reported"
    out = repo(col).update(facility_id, patch)
    audit(user, "facility.availability", col, facility_id, {"status": status, "verified": verified})
    return out

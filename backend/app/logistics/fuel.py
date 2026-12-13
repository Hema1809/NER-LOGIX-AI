"""Fuel / EV range feasibility (ALGORITHM 15).

Principles from the brief:
  * An OSM-mapped station is NOT assumed to have fuel or working chargers.
  * Facility provenance: mapped | user_reported | verified. Availability: unknown | available | unavailable.
  * A plan is 'feasible' on its own onboard range; refuelling stops are only counted when the facility is
    VERIFIED available within the last `max_verification_age_h` hours. Otherwise they are listed as 'candidates'."""
from __future__ import annotations

from datetime import timedelta

from app.gis.geo import haversine_km
from app.utils.helpers import as_aware, utcnow

RESERVE_FRACTION = 0.20  # keep 20 % of range as safety reserve
TERRAIN_RANGE_PENALTY = {"plain_valley": 1.0, "plateau_valley": 1.0, "rolling": 1.1, "hilly": 1.25, "steep_mountain": 1.4,
                         "very_steep_mountain": 1.6, "unknown": 1.25}


def usable_range_km(vehicle: dict, terrain_class: str = "unknown", cargo_fraction: float = 0.0) -> dict:
    """Range left, after terrain & load penalties and the safety reserve. None if level unknown."""
    full = vehicle.get("range_km_full")
    level = vehicle.get("energy_level_pct")  # fuel % or battery %
    if full is None or level is None:
        return {"known": False, "usable_km": None, "reason": "vehicle range or fuel/battery level not recorded"}
    nominal = float(full) * float(level) / 100.0
    terr = TERRAIN_RANGE_PENALTY.get(terrain_class, 1.25)
    load = 1.0 + 0.15 * max(0.0, min(1.0, cargo_fraction))
    eff = nominal / (terr * load)
    return {"known": True, "nominal_km": round(nominal, 1), "terrain_factor": terr, "load_factor": round(load, 2),
            "effective_km": round(eff, 1), "usable_km": round(eff * (1 - RESERVE_FRACTION), 1)}


def facility_reliability(fac: dict, now=None, max_age_h: float = 24.0) -> str:
    """verified_available | verified_unavailable | unknown (mapped/user-reported only)."""
    now = now or utcnow()
    av = fac.get("availability") or {}
    if fac.get("provenance") == "verified" and av.get("status") in ("available", "unavailable"):
        t = as_aware(av.get("verified_at"))
        if t and now - t <= timedelta(hours=max_age_h):
            return "verified_available" if av["status"] == "available" else "verified_unavailable"
        return "unknown"  # verification too old
    return "unknown"


def check_range_feasibility(vehicle: dict, trip_km: float, return_km: float = 0.0, terrain_class: str = "unknown",
                            cargo_fraction: float = 0.0, facilities_en_route: list[dict] | None = None, now=None) -> dict:
    need = trip_km + return_km
    ur = usable_range_km(vehicle, terrain_class, cargo_fraction)
    facilities_en_route = facilities_en_route or []
    verified = [f for f in facilities_en_route if facility_reliability(f, now) == "verified_available"]
    candidates = [f for f in facilities_en_route if facility_reliability(f, now) == "unknown"]
    out = {"required_km": round(need, 1), "range": ur, "relied_on_facilities": [f.get("_id") for f in verified],
           "unverified_candidate_facilities": [f.get("_id") for f in candidates], "warnings": []}
    if not ur["known"]:
        out.update(feasible=None, status="unknown", warnings=[ur["reason"] + " - feasibility cannot be confirmed."])
        return out
    if need <= ur["usable_km"]:
        out.update(feasible=True, status="feasible_on_board_range", margin_km=round(ur["usable_km"] - need, 1))
    elif verified and need <= ur["usable_km"] + (vehicle.get("range_km_full") or 0) * (1 - RESERVE_FRACTION) / (TERRAIN_RANGE_PENALTY.get(terrain_class, 1.25)):
        out.update(feasible=True, status="feasible_with_verified_refuel", margin_km=None)
        out["warnings"].append("Feasible only by refuelling/recharging at a facility verified recently; re-confirm before dispatch.")
    else:
        out.update(feasible=False, status="insufficient_range", shortfall_km=round(need - ur["usable_km"], 1))
        if candidates:
            out["warnings"].append(f"{len(candidates)} mapped facilities exist en route but their fuel/charger availability is UNKNOWN; not counted.")
    if vehicle.get("fuel_type") in ("ev", "electric") and not any(f.get("kind") == "ev" for f in facilities_en_route):
        out["warnings"].append("EV: no charging facility known en route.")
    return out


def facilities_near_route(coords: list[list], facilities: list[dict], max_km: float = 5.0, kind: str | None = None) -> list[dict]:
    """Facilities within max_km of any route vertex (coarse; vertices are dense for OSM geometry)."""
    out = []
    for f in facilities:
        if kind and f.get("kind") != kind:
            continue
        if any(haversine_km(f["lat"], f["lon"], c[0], c[1]) <= max_km for c in coords):
            out.append(f)
    return out

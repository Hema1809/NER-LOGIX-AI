"""Multimodal assessment (Module 14): road | road + porter last mile | configured alternative | air-support candidate.

This is an ASSESSMENT aid. It never certifies helicopter landing zones or trekking routes - those require
authoritative verification, and every output says so."""
from __future__ import annotations

PORTER_KG_PER_PERSON = 20.0
PORTER_KM_PER_DAY = 12.0
VERIFY_NOTE = ("Helicopter landing sites and trekking/porter routes are NOT certified by this system; they must be "
               "verified by authorised personnel (e.g. district administration / aviation authority).")


def assess_modes(cargo_weight_kg: float, urgency: int, road_result: dict | None, last_mile_km: float | None,
                 terrain_class: str = "unknown", porters_available: int | None = None, alt_modes: list[dict] | None = None,
                 road_vehicle_suitable: bool | None = None, air_support_configured: bool = False) -> dict:
    """road_result: summarise_route() dict for the best road route to the road-head (or None if none)."""
    opts = []
    if road_result and road_result.get("found") and road_vehicle_suitable is not False:
        opts.append({"mode": "road", "feasible": True, "time_h": road_result.get("time_h"),
                     "risk": road_result.get("risk_level"), "warnings": road_result.get("warnings", []),
                     "reason": "A passable mapped route exists for the selected vehicle (passability not guaranteed)."})
    else:
        opts.append({"mode": "road", "feasible": False, "reason": (road_result or {}).get("reason", "no passable road route / vehicle unsuitable")})

    # road + porter: needs road-head distance (last_mile_km) and porters count
    if last_mile_km is not None:
        need_porters = max(1, int(-(-cargo_weight_kg // PORTER_KG_PER_PERSON)))
        days = last_mile_km / PORTER_KM_PER_DAY
        feas = porters_available is not None and porters_available >= need_porters and terrain_class != "unknown"
        w = []
        if porters_available is None:
            w.append("Porter availability not recorded - cannot confirm.")
        if terrain_class == "unknown":
            w.append("Terrain class unknown for last mile.")
        w.append(VERIFY_NOTE)
        opts.append({"mode": "road_plus_porter", "feasible": bool(feas), "porters_required": need_porters,
                     "porters_available": porters_available, "last_mile_km": last_mile_km, "est_last_mile_days": round(days, 2),
                     "warnings": w, "reason": f"{need_porters} porters needed at {PORTER_KG_PER_PERSON:.0f} kg each (planning assumption)."})
    else:
        opts.append({"mode": "road_plus_porter", "feasible": False, "reason": "last-mile distance from road-head not provided"})

    for m in alt_modes or []:
        ok = bool(m.get("available")) and cargo_weight_kg <= float(m.get("capacity_kg", 0))
        opts.append({"mode": f"configured:{m.get('name')}", "feasible": ok, "reason": "operator-configured resource (capacity/availability as entered, not verified)",
                     "warnings": [] if ok else ["unavailable or capacity exceeded"]})

    air_candidate = urgency >= 4 and not any(o["feasible"] for o in opts if o["mode"] in ("road", "road_plus_porter")) and terrain_class in ("steep_mountain", "very_steep_mountain", "unknown", "hilly")
    opts.append({"mode": "air_support_candidate", "feasible": None, "candidate": bool(air_candidate), "configured": air_support_configured,
                 "reason": ("Candidate: high urgency and no feasible surface option found." if air_candidate
                            else "Not indicated: surface option feasible or urgency below 4."),
                 "warnings": [VERIFY_NOTE, "Feasibility of any landing site is unknown/unverified."]})
    feasible = [o for o in opts if o.get("feasible")]
    pref = "road" if any(o["mode"] == "road" and o["feasible"] for o in opts) else (feasible[0]["mode"] if feasible else ("air_support_candidate (needs authority verification)" if air_candidate else None))
    return {"options": opts, "suggested": pref, "disclaimer": VERIFY_NOTE}

"""Delivery feasibility (ALGORITHM 16) and dynamic replanning core (ALGORITHM 17).

Replanning is a pure function: given the previous plan and the *current* world state it produces a revised
plan plus a diff and reasons. Persistence/approval lives in services/replanning.py."""
from __future__ import annotations

from app.logistics.allocation import allocate
from app.logistics.fuel import check_range_feasibility
from app.logistics.priority import rank_villages


def delivery_feasibility(route_summary: dict | None, vehicle: dict, load_kg: float, deadline_h: float | None = None,
                         range_check: dict | None = None) -> dict:
    issues, warnings = [], []
    if not route_summary or not route_summary.get("found"):
        issues.append("no passable route")
    else:
        if deadline_h is not None and route_summary.get("time_h", 0) > deadline_h:
            issues.append(f"estimated {route_summary['time_h']} h exceeds deadline {deadline_h} h")
        warnings += route_summary.get("warnings", [])
    if load_kg > float(vehicle.get("capacity_kg", 0)):
        issues.append("load exceeds vehicle capacity")
    if range_check:
        if range_check.get("feasible") is False:
            issues.append("insufficient range")
        elif range_check.get("feasible") is None:
            warnings.append("range feasibility unknown")
    return {"feasible": not issues, "issues": issues, "warnings": warnings}


def affected_plan_stops(plan: dict, closed_or_restricted_segment_ids: set) -> list[dict]:
    """Which legs/stops of a plan use now-affected segments (plan['routes'][vehicle_id][stop_village_id] = [seg ids])."""
    hits = []
    for vid, legs in (plan.get("route_segments") or {}).items():
        for leg_key, seg_ids in legs.items():
            bad = sorted(set(seg_ids) & closed_or_restricted_segment_ids)
            if bad:
                hits.append({"vehicle_id": vid, "leg": leg_key, "affected_segments": bad})
    return hits


def replan(previous_plan: dict, demands_builder, inventory: list[dict], vehicles: list[dict], village_xy: dict, leg_fn,
           depot_xy, affected_legs: list[dict], delivered_loads: list[dict] | None = None, **alloc_kw) -> dict:
    """Recompute allocation with up-to-date leg feasibility (leg_fn already reflects new closures).

    delivered_loads: loads already delivered (excluded from demand and from stock)."""
    delivered = delivered_loads or []
    done = {}
    for l in delivered:
        done[(l["village_id"], l["cargo_type"])] = done.get((l["village_id"], l["cargo_type"]), 0) + l["quantity"]
    demands = []
    for d in demands_builder():
        rem = d["quantity"] - done.get((d["village_id"], d["cargo_type"]), 0)
        if rem > 1e-9:
            demands.append({**d, "quantity": rem})
    # `inventory` must already reflect stock consumed by deliveries made so far (the service decrements on dispatch).
    new_alloc = allocate(demands, inventory, vehicles, village_xy, leg_fn, depot_xy, **alloc_kw)
    prev_vehicles = {v["vehicle_id"]: v for v in (previous_plan.get("allocation") or {}).get("vehicles", [])}
    changes = []
    for v in new_alloc["vehicles"]:
        p = prev_vehicles.get(v["vehicle_id"])
        if not p:
            changes.append({"type": "vehicle_added", "vehicle": v["vehicle_code"], "reason": "needed to serve re-planned demand"})
        elif p["stops"] != v["stops"]:
            changes.append({"type": "stops_changed", "vehicle": v["vehicle_code"], "from": p["stops"], "to": v["stops"], "reason": "route/feasibility changed"})
    for pid, p in prev_vehicles.items():
        if pid not in {v["vehicle_id"] for v in new_alloc["vehicles"]}:
            changes.append({"type": "vehicle_released", "vehicle": p.get("vehicle_code"), "reason": "no feasible assignment after disruption"})
    for h in affected_legs:
        changes.append({"type": "disruption", "detail": h, "reason": "leg uses segment now closed/restricted"})
    return {"allocation": new_alloc, "changes": changes, "had_unmet": bool(new_alloc["unmet"])}

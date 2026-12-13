"""Delivery planning, approval and execution (Modules 9-15 integration).

Pipeline for create_plan():
  village priorities (weather, access, needs)  ->  demands  ->  allocation (stock, capacity, compatibility, route + range feasibility)
  -> per-vehicle routes (risk-aware) -> fuel/EV feasibility -> multimodal options for unmet demand -> PENDING_APPROVAL.

Status machine:
  PENDING_APPROVAL -> APPROVED | REJECTED
  APPROVED -> IN_PROGRESS | CANCELLED | REPLAN_REQUIRED
  IN_PROGRESS -> COMPLETED | STOPPED_FOR_REVIEW
  REPLAN_REQUIRED / STOPPED_FOR_REVIEW -> SUPERSEDED (by a revised plan) | CANCELLED
  COMPLETED -> CLOSED
Dispatch needs a human approval by someone other than the plan creator."""
from __future__ import annotations

import math

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.gis.terrain import classify_terrain
from app.logistics.allocation import allocate
from app.logistics.fuel import check_range_feasibility, facilities_near_route
from app.logistics.multimodal import assess_modes
from app.repositories import repo
from app.routing.engine import CostConfig, search, summarise_route
from app.security.audit import audit
from app.services import alerts, masterdata, roads
from app.utils.helpers import utcnow

ACTIVE_STATUSES = ["PENDING_APPROVAL", "APPROVED", "IN_PROGRESS", "REPLAN_REQUIRED", "STOPPED_FOR_REVIEW"]


def _event(plan_id: str, user: dict | None, action: str, detail: dict | None = None) -> None:
    repo("delivery_plans").update(plan_id, push={"history": {"at": utcnow(), "by": (user or {}).get("username"), "by_role": (user or {}).get("role"),
                                                              "action": action, "detail": detail or {}}})


def make_leg_fn(graph, cfg: CostConfig):
    cache: dict = {}

    def leg(vehicle, a, b):
        key = (vehicle.get("_id"), round(a[0], 4), round(a[1], 4), round(b[0], 4), round(b[1], 4))
        if key in cache:
            return cache[key]
        s, sd = graph.nearest_node(*a)
        d, dd = graph.nearest_node(*b)
        if s is None or d is None:
            res = {"feasible": False, "reason": "location is not within 25 km of the mapped road network"}
        elif s == d:
            res = {"feasible": True, "km": 0.0, "segs": [], "summary": None}
        else:
            r = search(graph, s, d, "risk", cfg, vehicle)
            if not r.found:
                res = {"feasible": False, "reason": r.reason}
            else:
                sm = summarise_route(graph, r, cfg, vehicle)
                res = {"feasible": True, "km": sm["distance_km"] + sd + dd, "segs": sm["segment_ids"], "summary": sm}
        cache[key] = res
        return res

    return leg


def build_demands(village_ids: list[str] | None = None) -> tuple[list[dict], list[dict], dict]:
    prios = masterdata.village_priorities(limit=2000)
    by_v = {p["village_id"]: p for p in prios}
    demands = []
    for n in repo("village_needs").find({"status": {"$in": ["open", "partially_fulfilled"]}}, limit=5000):
        if village_ids and n["village_id"] not in village_ids:
            continue
        p = by_v.get(n["village_id"])
        v = repo("villages").get(n["village_id"])
        if not p or not v:
            continue
        rem = float(n["quantity"]) - float(n.get("delivered_quantity", 0))
        if rem <= 1e-9:
            continue
        demands.append({"need_id": n["_id"], "village_id": v["_id"], "village_name": v["name"], "cargo_type": n["cargo_type"], "quantity": rem,
                        "priority_score": p["score"], "urgency": int(n.get("urgency", 3)), "is_simulation": bool(v.get("is_simulation"))})
    return demands, prios, by_v


def _terrain_from_edges(graph, seg_ids: list[str]) -> str:
    gr = [graph.edges[s].gradient_pct for s in seg_ids if s in graph.edges and graph.edges[s].gradient_pct is not None]
    if not gr:
        return "unknown"
    mean_pct = sum(gr) / len(gr)
    return classify_terrain(0.0, math.degrees(math.atan(mean_pct / 100.0)))


def _assemble(alloc: dict, graph, cfg, vehicles: list[dict], depot: dict, demands: list[dict], leg_fn) -> dict:
    vmap = {v["_id"]: v for v in vehicles}
    fac = masterdata.list_facilities()
    routes, route_segments, warnings = [], {}, []
    depot_xy = (depot["lat"], depot["lon"])
    for vo in alloc["vehicles"]:
        v = vmap[vo["vehicle_id"]]
        origin = depot_xy if depot else (v["lat"], v["lon"])
        stops = []
        for vid in vo["stops"]:
            vv = repo("villages").get(vid)
            stops.append({"village_id": vid, "name": vv["name"], "xy": (vv["lat"], vv["lon"])})
        pts = [("depot", origin)] + [(s["village_id"], s["xy"]) for s in stops] + [("depot", origin)]
        legs, all_segs, total_km, total_h, coords = [], [], 0.0, 0.0, []
        for (ka, a), (kb, b) in zip(pts, pts[1:]):
            lg = leg_fn(v, a, b)
            sm = lg.get("summary") or {}
            legs.append({"from": ka, "to": kb, "km": round(lg.get("km", 0), 2), "time_h": sm.get("time_h", 0), "risk_level": sm.get("risk_level"),
                         "segment_ids": lg.get("segs", []), "warnings": sm.get("warnings", []), "coordinates": sm.get("coordinates", [])})
            route_segments.setdefault(v["_id"], {})[f"{ka}->{kb}"] = lg.get("segs", [])
            all_segs += lg.get("segs", [])
            total_km += lg.get("km", 0)
            total_h += sm.get("time_h", 0)
            coords += sm.get("coordinates", [])
            for w in sm.get("warnings", []):
                if w not in warnings:
                    warnings.append(w)
        terrain = _terrain_from_edges(graph, all_segs)
        near = facilities_near_route(coords, fac, 5.0) if coords else []
        load_kg = vo["load_kg"]
        rng = check_range_feasibility(v, total_km, 0.0, terrain, load_kg / max(1.0, float(v.get("capacity_kg", 1))), near)
        for w in rng.get("warnings", []):
            warnings.append(f"{v.get('vehicle_code')}: {w}")
        routes.append({"vehicle_id": v["_id"], "vehicle_code": v.get("vehicle_code"), "vehicle_type": v.get("vehicle_type"), "stops": stops_out(stops),
                       "legs": legs, "total_km": round(total_km, 1), "total_time_h": round(total_h, 2), "terrain_class": terrain, "range_check": rng,
                       "loads": vo["loads"], "load_kg": load_kg, "capacity_kg": vo["capacity_kg"]})
    multimodal = []
    for u in alloc["unmet"]:
        inv = repo("cargo_inventory").find_one({"cargo_type": u["cargo_type"]}) or {}
        w_kg = u["unmet"] * float(inv.get("unit_weight_kg") or 0)
        vv = repo("villages").get(u["village_id"]) or {}
        road_failed = {"found": False, "reason": "; ".join(u.get("reasons", [])) or "no feasible road allocation"}
        multimodal.append({"village_id": u["village_id"], "village_name": u["village_name"], "cargo_type": u["cargo_type"], "unmet": u["unmet"],
                           "assessment": assess_modes(w_kg, int(u.get("urgency") or 3), road_failed, None, "unknown", None, None, None, False)})
    if any(d.get("is_simulation") for d in demands):
        warnings.insert(0, "SIMULATION / DEMONSTRATION DATA is included in this plan. It does not represent real operations.")
    return {"routes": routes, "route_segments": route_segments, "multimodal": multimodal, "warnings": warnings}


def stops_out(stops):
    return [{"village_id": s["village_id"], "name": s["name"], "lat": s["xy"][0], "lon": s["xy"][1]} for s in stops]


def _candidate_vehicles(vehicle_ids):
    if vehicle_ids:
        vs = [repo("vehicles").get(i, required=True) for i in vehicle_ids]
    else:
        vs = repo("vehicles").find({"status": "available"}, limit=500)
    return [v for v in vs if v.get("availability", True) is not False]


def create_plan(user: dict, village_ids: list[str] | None = None, vehicle_ids: list[str] | None = None, depot: dict | None = None,
                note: str | None = None, cost_overrides: dict | None = None) -> dict:
    vehicles = _candidate_vehicles(vehicle_ids)
    if not vehicles:
        raise ValidationFailed("No available vehicles. Add vehicles (status 'available') first.")
    if depot is None:
        v0 = next((v for v in vehicles if v.get("lat") is not None), None)
        if not v0:
            raise ValidationFailed("Provide a depot (lat, lon) or give vehicles a base location.")
        depot = {"lat": v0["lat"], "lon": v0["lon"], "name": v0.get("base_name") or "vehicle base"}
    demands, prios, _ = build_demands(village_ids)
    if not demands:
        raise ValidationFailed("No open village needs to plan for.")
    inventory = repo("cargo_inventory").find({}, limit=1000)
    graph = roads.get_graph()
    if not graph.edges:
        raise ValidationFailed("No road network loaded. Run the OSM road ingestion script or load the demo scenario.")
    cfg = CostConfig(**{k: v for k, v in (cost_overrides or {}).items() if k in CostConfig.__dataclass_fields__})
    leg_fn = make_leg_fn(graph, cfg)
    village_xy = {d["village_id"]: (repo("villages").get(d["village_id"])["lat"], repo("villages").get(d["village_id"])["lon"]) for d in demands}
    alloc = allocate(demands, inventory, vehicles, village_xy, leg_fn, depot_xy=(depot["lat"], depot["lon"]))
    asm = _assemble(alloc, graph, cfg, vehicles, depot, demands, leg_fn)
    plan = repo("delivery_plans").insert({
        "status": "PENDING_APPROVAL", "version": 1, "previous_plan_id": None, "depot": depot, "allocation": alloc, **asm,
        "priorities": prios[:25], "created_by": user["_id"], "created_by_username": user["username"], "note": note,
        "is_simulation": any(d.get("is_simulation") for d in demands), "history": [], "progress": {"delivered": []}, "disruption": None,
        "cost_config": cfg.__dict__, "inventory_dispatched": [],
    })
    repo("delivery_plans").update(plan["_id"], {"root_plan_id": plan["_id"]})
    _event(plan["_id"], user, "created", {"vehicles": len(alloc["vehicles"]), "fulfilment_pct": alloc["fulfilment_pct"], "unmet_lines": len(alloc["unmet"])})
    audit(user, "plan.create", "delivery_plan", plan["_id"], {"fulfilment_pct": alloc["fulfilment_pct"]})
    if alloc["unmet"]:
        alerts.raise_alert("warning", "vehicle_allocation", "Plan has unmet demand",
                           f"{len(alloc['unmet'])} need line(s) not fully allocated; see multimodal options.", "planner", f"unmet:{plan['_id']}", {"plan_id": plan["_id"]}, plan["is_simulation"])
    return repo("delivery_plans").get(plan["_id"])


# ------------------------------------ approval & execution -------------------------------------
def approve_plan(user: dict, plan_id: str, approve: bool, remarks: str | None = None) -> dict:
    from app.security.permissions import has_perm
    if not has_perm(user["role"], "plan.approve"):
        raise Forbidden("plan.approve permission required")
    plan = repo("delivery_plans").get(plan_id, required=True)
    if plan["status"] != "PENDING_APPROVAL":
        raise Conflict(f"plan is {plan['status']}, not PENDING_APPROVAL")
    if plan["created_by"] == user["_id"]:
        raise Forbidden("Separation of duties: the plan creator cannot approve their own plan.")
    if not approve and not (remarks or "").strip():
        raise ValidationFailed("remarks are required when rejecting a plan")
    new = "APPROVED" if approve else "REJECTED"
    repo("approvals").insert({"entity_type": "delivery_plan", "entity_id": plan_id, "decision": "approved" if approve else "rejected", "remarks": remarks,
                              "by": user["_id"], "by_username": user["username"], "plan_version": plan["version"], "at": utcnow()})
    out = repo("delivery_plans").update(plan_id, {"status": new, "approved_by": user["username"] if approve else None, "approved_at": utcnow() if approve else None})
    _event(plan_id, user, new.lower(), {"remarks": remarks})
    audit(user, f"plan.{new.lower()}", "delivery_plan", plan_id, {"remarks": remarks})
    if approve:
        alerts.resolve_by_key(f"replan:{plan['root_plan_id']}", "revised plan approved") if plan["version"] > 1 else None
    return out


def _plan_blocked_segments(plan: dict) -> list[str]:
    bad = []
    for legs in (plan.get("route_segments") or {}).values():
        for ids in legs.values():
            for sid in ids:
                s = repo("road_segments").get(sid)
                if s and s.get("status") == "closed":
                    bad.append(sid)
    return sorted(set(bad))


def dispatch_plan(user: dict, plan_id: str) -> dict:
    from app.security.permissions import has_perm
    if not (has_perm(user["role"], "plan.create") or has_perm(user["role"], "plan.approve")):
        raise Forbidden("plan.create or plan.approve permission required")
    plan = repo("delivery_plans").get(plan_id, required=True)
    if plan["status"] != "APPROVED":
        raise Conflict(f"only APPROVED plans can be dispatched (plan is {plan['status']})")
    blocked = _plan_blocked_segments(plan)
    if blocked:
        from app.services import replanning
        replanning.flag_affected_plans(set(blocked), "pre-dispatch check")
        raise Conflict(f"Route uses {len(blocked)} segment(s) now CLOSED ({', '.join(blocked[:5])}). Plan moved to REPLAN_REQUIRED.")
    dispatched = []
    for r in plan["routes"]:
        for l in r["loads"]:
            inv = repo("cargo_inventory").find_one({"cargo_type": l["cargo_type"]})
            if not inv or inv["available_quantity"] < l["quantity"] - 1e-9:
                raise Conflict(f"stock for {l['cargo_type']} is no longer sufficient; re-plan required")
    for r in plan["routes"]:
        for l in r["loads"]:
            inv = repo("cargo_inventory").find_one({"cargo_type": l["cargo_type"]})
            repo("cargo_inventory").update(inv["_id"], {"available_quantity": inv["available_quantity"] - l["quantity"]})
            dispatched.append({"cargo_type": l["cargo_type"], "quantity": l["quantity"], "village_id": l["village_id"], "vehicle_id": r["vehicle_id"], "need_id": l.get("need_id")})
        repo("vehicles").update(r["vehicle_id"], {"status": "on_delivery", "current_plan_id": plan_id})
    out = repo("delivery_plans").update(plan_id, {"status": "IN_PROGRESS", "dispatched_at": utcnow(), "inventory_dispatched": dispatched})
    _event(plan_id, user, "dispatched" if plan["version"] == 1 else "resumed", {"version": plan["version"]})
    audit(user, "plan.dispatch", "delivery_plan", plan_id, {"version": plan["version"]})
    return out


def record_delivery(user: dict, plan_id: str, vehicle_id: str, village_id: str, delivered: list[dict] | None = None, note: str | None = None) -> dict:
    """Record a completed stop. `delivered` = [{cargo_type, quantity}] actually handed over; default = planned loads for that stop."""
    from app.security.permissions import has_perm
    if not (has_perm(user["role"], "plan.create") or has_perm(user["role"], "plan.approve")):
        raise Forbidden("plan.create or plan.approve permission required")
    plan = repo("delivery_plans").get(plan_id, required=True)
    if plan["status"] != "IN_PROGRESS":
        raise Conflict(f"plan is {plan['status']}; deliveries can only be recorded while IN_PROGRESS")
    route = next((r for r in plan["routes"] if r["vehicle_id"] == vehicle_id), None)
    if not route or village_id not in [s["village_id"] for s in route["stops"]]:
        raise NotFound("vehicle/village is not part of this plan")
    if any(d["vehicle_id"] == vehicle_id and d["village_id"] == village_id for d in plan["progress"]["delivered"]):
        raise Conflict("this stop was already recorded")
    planned = [l for l in route["loads"] if l["village_id"] == village_id]
    actual = delivered if delivered is not None else [{"cargo_type": l["cargo_type"], "quantity": l["quantity"], "need_id": l.get("need_id")} for l in planned]
    rec = {"vehicle_id": vehicle_id, "village_id": village_id, "at": utcnow(), "by": user["username"], "note": note, "loads": actual}
    plan["progress"]["delivered"].append(rec)
    for l in planned:
        got = next((a["quantity"] for a in actual if a["cargo_type"] == l["cargo_type"]), 0)
        if l.get("need_id"):
            n = repo("village_needs").get(l["need_id"])
            if n:
                dq = float(n.get("delivered_quantity", 0)) + float(got)
                repo("village_needs").update(n["_id"], {"delivered_quantity": dq, "status": "fulfilled" if dq >= float(n["quantity"]) - 1e-9 else "partially_fulfilled"})
        short = l["quantity"] - got
        if short > 1e-9:  # undelivered part returns to stock
            inv = repo("cargo_inventory").find_one({"cargo_type": l["cargo_type"]})
            if inv:
                repo("cargo_inventory").update(inv["_id"], {"available_quantity": inv["available_quantity"] + short})
    v = repo("villages").get(village_id)
    repo("villages").update(village_id, {"last_supply_at": utcnow()}, push={"supply_history": {"at": utcnow(), "plan_id": plan_id, "loads": actual}})
    repo("delivery_plans").update(plan_id, {"progress": plan["progress"]})
    _event(plan_id, user, "stop_delivered", {"village": v["name"], "vehicle_id": vehicle_id})
    done = {(d["vehicle_id"], d["village_id"]) for d in plan["progress"]["delivered"]}
    want = {(r["vehicle_id"], s["village_id"]) for r in plan["routes"] for s in r["stops"]}
    if want <= done:
        _complete(user, plan_id)
    return repo("delivery_plans").get(plan_id)


def _complete(user: dict, plan_id: str) -> None:
    plan = repo("delivery_plans").get(plan_id)
    for r in plan["routes"]:
        repo("vehicles").update(r["vehicle_id"], {"status": "available", "current_plan_id": None})
    repo("delivery_plans").update(plan_id, {"status": "COMPLETED", "completed_at": utcnow()})
    _event(plan_id, user, "completed")
    for key in (f"unmet:{plan_id}", f"replan:{plan.get('root_plan_id')}"):
        alerts.resolve_by_key(key, "plan completed")


def close_plan(user: dict, plan_id: str, outcome: str) -> dict:
    from app.security.permissions import has_perm
    if not (has_perm(user["role"], "plan.create") or has_perm(user["role"], "plan.approve")):
        raise Forbidden("plan.create or plan.approve permission required")
    plan = repo("delivery_plans").get(plan_id, required=True)
    if plan["status"] != "COMPLETED":
        raise Conflict("only COMPLETED plans can be closed")
    if len((outcome or "").strip()) < 5:
        raise ValidationFailed("a short outcome summary is required")
    planned = sum(l["quantity"] for r in plan["routes"] for l in r["loads"])
    delivered = sum(l["quantity"] for d in plan["progress"]["delivered"] for l in d["loads"])
    summary = {"planned_quantity": planned, "delivered_quantity": delivered, "stops": len(plan["progress"]["delivered"]), "outcome": outcome,
               "started_at": plan.get("dispatched_at"), "completed_at": plan.get("completed_at"), "closed_at": utcnow()}
    out = repo("delivery_plans").update(plan_id, {"status": "CLOSED", "final_outcome": summary})
    _event(plan_id, user, "closed", summary | {"closed_at": str(summary["closed_at"])})
    audit(user, "plan.close", "delivery_plan", plan_id, {"outcome": outcome})
    return out


def cancel_plan(user: dict, plan_id: str, reason: str) -> dict:
    from app.security.permissions import has_perm
    if not (has_perm(user["role"], "plan.create") or has_perm(user["role"], "plan.approve")):
        raise Forbidden("plan.create or plan.approve permission required")
    plan = repo("delivery_plans").get(plan_id, required=True)
    if plan["status"] in ("COMPLETED", "CLOSED", "CANCELLED", "SUPERSEDED", "REJECTED"):
        raise Conflict(f"plan already {plan['status']}")
    if not (reason or "").strip():
        raise ValidationFailed("reason required")
    if plan["status"] in ("IN_PROGRESS", "STOPPED_FOR_REVIEW"):
        _release_undelivered(plan)
    for r in plan["routes"]:
        v = repo("vehicles").get(r["vehicle_id"])
        if v and v.get("current_plan_id") == plan_id:
            repo("vehicles").update(r["vehicle_id"], {"status": "available", "current_plan_id": None})
    out = repo("delivery_plans").update(plan_id, {"status": "CANCELLED", "cancel_reason": reason})
    _event(plan_id, user, "cancelled", {"reason": reason})
    audit(user, "plan.cancel", "delivery_plan", plan_id, {"reason": reason})
    return out


def _release_undelivered(plan: dict) -> None:
    done = {}
    for d in plan["progress"]["delivered"]:
        for l in d["loads"]:
            k = (d["vehicle_id"], d["village_id"], l["cargo_type"])
            done[k] = done.get(k, 0) + l["quantity"]
    for item in plan.get("inventory_dispatched", []):
        rem = item["quantity"] - done.get((item["vehicle_id"], item["village_id"], item["cargo_type"]), 0)
        if rem > 1e-9:
            inv = repo("cargo_inventory").find_one({"cargo_type": item["cargo_type"]})
            if inv:
                repo("cargo_inventory").update(inv["_id"], {"available_quantity": inv["available_quantity"] + rem})
    repo("delivery_plans").update(plan["_id"], {"inventory_dispatched": []})


def list_plans(status: str | None = None, limit: int = 100) -> list[dict]:
    f = {"status": {"$in": status.split(",")}} if status else {}
    return repo("delivery_plans").find(f, sort=[("created_at", -1)], limit=limit)

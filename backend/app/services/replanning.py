"""Dynamic replanning (Module 15).

DETECT -> REPORT -> VERIFY -> ASSESS -> ALERT -> STOP/REVIEW -> REROUTE -> RESUME -> CLOSE

The first five happen in the incident workflow; flag_affected_plans() is the ASSESS/ALERT/STOP step:
it finds plans whose route uses a now-affected segment. run_replan() REROUTES (new allocation + routes against
the current network, previous plan preserved as SUPERSEDED). The revised plan must be approved again (RESUME)."""
from __future__ import annotations

from app.core.errors import Conflict, Forbidden
from app.logistics.allocation import allocate
from app.logistics.delivery import affected_plan_stops, replan as core_replan
from app.repositories import repo
from app.routing.engine import CostConfig
from app.security.audit import audit
from app.security.permissions import has_perm
from app.services import alerts, masterdata, plans, roads
from app.utils.helpers import utcnow


def flag_affected_plans(segment_ids: set, cause: str) -> list[str]:
    flagged = []
    for p in repo("delivery_plans").find({"status": {"$in": ["APPROVED", "IN_PROGRESS", "PENDING_APPROVAL"]}}, limit=500):
        hits = affected_plan_stops(p, set(segment_ids))
        if not hits:
            continue
        new_status = "STOPPED_FOR_REVIEW" if p["status"] == "IN_PROGRESS" else "REPLAN_REQUIRED"
        repo("delivery_plans").update(p["_id"], {"status": new_status, "prior_status": p["status"],
                                                 "disruption": {"cause": cause, "segments": sorted({s for h in hits for s in h["affected_segments"]}), "hits": hits,
                                                                "detected_at": utcnow(), "cause_cleared": False}})
        plans._event(p["_id"], None, "disruption_detected", {"cause": cause, "status": new_status, "legs": [h["leg"] for h in hits]})
        sev = "critical" if p["status"] == "IN_PROGRESS" else "high"
        alerts.raise_alert(sev, "replanning_required", f"Delivery plan affected by road disruption ({new_status.replace('_', ' ').lower()})",
                           f"Plan {p['_id'][:8]} uses {len(hits)} affected leg(s). Review and re-plan.", "replanning_engine", f"replan:{p.get('root_plan_id', p['_id'])}",
                           {"plan_id": p["_id"]}, p.get("is_simulation", False))
        flagged.append(p["_id"])
    return flagged


def on_incident_cleared(inc: dict) -> None:
    """If the cause was cleared, tell the operator the original route might be usable again. Never auto-resumes."""
    segs = set(inc.get("road_segment_ids", []))
    for p in repo("delivery_plans").find({"status": {"$in": ["REPLAN_REQUIRED", "STOPPED_FOR_REVIEW"]}}, limit=200):
        d = p.get("disruption") or {}
        if segs & set(d.get("segments", [])):
            d["cause_cleared"] = True
            repo("delivery_plans").update(p["_id"], {"disruption": d})
            plans._event(p["_id"], None, "cause_cleared", {"incident_id": inc["_id"]})
            alerts.raise_alert("info", "replanning_required", "Disruption cleared - re-assess plan",
                               "The incident behind this plan's disruption was cleared. Re-plan to confirm the best route; no automatic resume.",
                               "replanning_engine", f"cleared:{p['_id']}", {"plan_id": p["_id"]}, p.get("is_simulation", False))


def run_replan(user: dict, plan_id: str, reason: str | None = None) -> dict:
    if not has_perm(user["role"], "replan.run"):
        raise Forbidden("replan.run permission required")
    old = repo("delivery_plans").get(plan_id, required=True)
    if old["status"] not in ("REPLAN_REQUIRED", "STOPPED_FOR_REVIEW"):
        raise Conflict(f"plan is {old['status']}; only REPLAN_REQUIRED or STOPPED_FOR_REVIEW plans can be re-planned")
    was_running = old.get("prior_status") == "IN_PROGRESS" or old["status"] == "STOPPED_FOR_REVIEW"
    if was_running:
        plans._release_undelivered(old)  # stock that left the depot but was not delivered becomes plannable again
    graph = roads.get_graph(force=True)  # includes the new closures
    cfg = CostConfig(**{k: v for k, v in (old.get("cost_config") or {}).items() if k in CostConfig.__dataclass_fields__})
    leg_fn = plans.make_leg_fn(graph, cfg)
    # candidate vehicles: free ones + those that were on the old plan (alternative vehicles are evaluated automatically)
    vehicles = [v for v in repo("vehicles").find({}, limit=500) if v.get("status") == "available" or v.get("current_plan_id") == plan_id]
    moved = []
    for v in vehicles:  # in-progress vehicles restart from their last confirmed stop (no live tracking exists)
        last = [d for d in old["progress"]["delivered"] if d["vehicle_id"] == v["_id"]]
        if last:
            vv = repo("villages").get(last[-1]["village_id"])
            v = v | {"lat": vv["lat"], "lon": vv["lon"]}
        moved.append(v)
    vehicles = moved
    demands, prios, _ = plans.build_demands(None)  # recalculated village priorities (weather/access changed)
    inventory = repo("cargo_inventory").find({}, limit=1000)
    village_xy = {d["village_id"]: (repo("villages").get(d["village_id"])["lat"], repo("villages").get(d["village_id"])["lon"]) for d in demands}
    depot = old["depot"]
    res = core_replan({"allocation": old["allocation"]}, lambda: demands, inventory, vehicles, village_xy, leg_fn, (depot["lat"], depot["lon"]),
                      (old.get("disruption") or {}).get("hits", []))
    asm = plans._assemble(res["allocation"], graph, cfg, vehicles, depot, demands, leg_fn)
    new = repo("delivery_plans").insert({
        "status": "PENDING_APPROVAL", "version": old["version"] + 1, "previous_plan_id": old["_id"], "root_plan_id": old.get("root_plan_id", old["_id"]), "depot": depot,
        "allocation": res["allocation"], **asm, "priorities": prios[:25], "created_by": user["_id"], "created_by_username": user["username"],
        "note": f"Revised plan. Reason: {reason or (old.get('disruption') or {}).get('cause')}", "is_simulation": old.get("is_simulation", False),
        "history": [], "progress": {"delivered": []}, "disruption": None, "cost_config": cfg.__dict__, "inventory_dispatched": [],
        "changes_from_previous": res["changes"], "replan_reason": reason or (old.get("disruption") or {}).get("cause"),
    })
    repo("delivery_plans").update(old["_id"], {"status": "SUPERSEDED", "superseded_by": new["_id"]})
    for r in old["routes"]:
        v = repo("vehicles").get(r["vehicle_id"])
        if v and v.get("current_plan_id") == plan_id:
            repo("vehicles").update(r["vehicle_id"], {"status": "available", "current_plan_id": None})
    plans._event(old["_id"], user, "superseded", {"by": new["_id"], "reason": reason})
    plans._event(new["_id"], user, "created_by_replan", {"previous": old["_id"], "changes": len(res["changes"]), "unmet": len(res["allocation"]["unmet"])})
    audit(user, "plan.replan", "delivery_plan", new["_id"], {"previous": old["_id"], "reason": reason})
    alerts.resolve_by_key(f"cleared:{old['_id']}", "re-planned")
    return repo("delivery_plans").get(new["_id"])


def plan_lineage(plan_id: str) -> list[dict]:
    """All versions of a plan (previous plan, revised plan, reasons, approvals) - the replanning audit trail."""
    p = repo("delivery_plans").get(plan_id, required=True)
    root = p.get("root_plan_id", plan_id)
    versions = sorted(repo("delivery_plans").find({"root_plan_id": root}, limit=100), key=lambda x: x["version"])
    out = []
    for v in versions:
        approvals = repo("approvals").find({"entity_id": v["_id"]}, sort=[("at", 1)], limit=50)
        out.append({"plan_id": v["_id"], "version": v["version"], "status": v["status"], "previous_plan_id": v.get("previous_plan_id"),
                    "reason": v.get("replan_reason"), "changes": v.get("changes_from_previous", []), "approvals": approvals,
                    "fulfilment_pct": (v.get("allocation") or {}).get("fulfilment_pct"), "created_at": v.get("created_at"), "history": v.get("history", [])})
    return out

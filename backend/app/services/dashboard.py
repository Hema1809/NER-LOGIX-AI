"""Command Center (Module 1). Every number is computed from database records at request time. Zero is shown only when the
count is genuinely zero; unavailable sources are reported as such."""
from __future__ import annotations

from app.gis.geo import NE_STATES
from app.repositories import repo
from app.services import alerts, roads, weather_service
from app.services.masterdata import village_priorities


def command_center() -> dict:
    R = repo
    readings = weather_service.all_readings()
    wx = {"fresh": 0, "stale": 0, "unavailable": 0}
    for r in readings:
        wx[r["status"]] += 1
    prios = village_priorities(limit=2000)
    open_alerts = alerts.list_alerts(status="open", limit=50)
    incidents_by_status, incidents_by_type = {}, {}
    for i in R("incidents").find({}, limit=20000):
        incidents_by_status[i["status"]] = incidents_by_status.get(i["status"], 0) + 1
        if i["status"] in ("VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED", "REPORTED", "UNDER_REVIEW"):
            incidents_by_type[i["incident_type"]] = incidents_by_type.get(i["incident_type"], 0) + 1
    plans_by_status = {}
    for p in R("delivery_plans").find({}, limit=5000):
        plans_by_status[p["status"]] = plans_by_status.get(p["status"], 0) + 1
    rs = roads.stats()
    sims = {c: R(c).count({"is_simulation": True}) for c in ("villages", "vehicles", "incidents", "delivery_plans", "road_segments")}
    recent = [{"at": h["at"], "kind": "incident", "text": f"{h.get('from_status') or 'new'} -> {h['to_status']}", "by": h.get("by_username"), "incident_id": h["incident_id"]}
              for h in R("incident_history").find({}, sort=[("at", -1)], limit=8)]
    recent += [{"at": a["at"], "kind": "audit", "text": a["action"], "by": a.get("actor_username")} for a in R("audit_logs").find({}, sort=[("at", -1)], limit=8)]
    recent.sort(key=lambda x: str(x["at"]), reverse=True)
    return {
        "kpis": {
            "states_covered": len(NE_STATES), "districts": R("districts").count(),
            "weather_observations": R("weather_snapshots").count(), "weather_locations": len(readings), "weather_status": wx,
            "active_incidents": R("incidents").count({"status": {"$in": ["VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED"]}}),
            "unverified_reports": R("field_reports").count({"review_status": {"$in": ["pending", "under_review", "unverified"]}}),
            "verified_disruptions": sum(1 for i in R("incidents").find({"status": {"$in": ["VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED"]}}, limit=5000)
                                        if i.get("road_segment_ids")),
            "at_risk_road_segments": rs["closed"] + rs["restricted"], "road_segments_total": rs["total"],
            "pending_deliveries": sum(plans_by_status.get(s, 0) for s in ("PENDING_APPROVAL", "APPROVED", "IN_PROGRESS", "REPLAN_REQUIRED", "STOPPED_FOR_REVIEW")),
            "completed_deliveries": plans_by_status.get("COMPLETED", 0) + plans_by_status.get("CLOSED", 0),
            "vehicles_available": R("vehicles").count({"status": "available"}), "vehicles_total": R("vehicles").count(),
            "critical_village_needs": sum(1 for p in prios if p["level"] == "critical"), "open_alerts": R("alerts").count({"status": "open"}),
        },
        "charts": {"incidents_by_status": incidents_by_status, "open_incidents_by_type": incidents_by_type, "plans_by_status": plans_by_status,
                   "road_status": {k: rs[k] for k in ("open", "restricted", "closed", "unknown")},
                   "rainfall_24h": [{"name": r["name"], "past": r.get("rain_past_24h_mm"), "next": r.get("rain_next_24h_mm"), "status": r["status"]} for r in readings]},
        "alerts": open_alerts[:10], "recent_activity": recent[:12], "top_villages": prios[:5],
        "simulation_records": sims, "has_simulation_data": any(sims.values()),
    }

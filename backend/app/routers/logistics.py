"""Villages, needs, cargo, vehicles, facilities, multimodal, plans, replanning, alerts, dashboard, analytics."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.repositories import repo
from app.schemas.models import (AlertStatusIn, ApprovalIn, CargoIn, DeliveryIn, FacilityAvailabilityIn, FacilityIn, MultimodalIn, NeedIn, OutcomeIn, PlanCreateIn,
                                ReasonIn, VehicleIn, VillageIn)
from app.security.audit import audit
from app.security.deps import current_user, require
from app.services import alerts, analytics, dashboard, masterdata, plans, replanning, routing_service
from app.utils.helpers import to_public, with_location

router = APIRouter()


def _d(m):
    return m.model_dump(exclude_unset=True)


# ---------------------------------- villages & needs -------------------------------------------------------
@router.get("/villages", tags=["villages"])
def villages(state: str | None = None, limit: int = 500, skip: int = 0, user: dict = Depends(require("view"))):
    return to_public(repo("villages").find({"state": state} if state else {}, sort=[("name", 1)], limit=min(limit, 2000), skip=skip))


@router.get("/villages/priorities", tags=["villages"])
def village_priorities(state: str | None = None, user: dict = Depends(require("view"))):
    return to_public(masterdata.village_priorities(state))


@router.post("/villages", tags=["villages"])
def village_create(body: VillageIn, user: dict = Depends(require("village.manage"))):
    return to_public(masterdata.save_village(user, _d(body)))


@router.patch("/villages/{village_id}", tags=["villages"])
def village_update(village_id: str, body: VillageIn, user: dict = Depends(require("village.manage"))):
    return to_public(masterdata.save_village(user, _d(body), village_id))


@router.get("/needs", tags=["villages"])
def needs(village_id: str | None = None, status: str | None = None, user: dict = Depends(require("view"))):
    f = {k: v for k, v in (("village_id", village_id), ("status", status)) if v}
    return to_public(repo("village_needs").find(f, sort=[("created_at", -1)], limit=1000))


@router.post("/needs", tags=["villages"])
def need_create(body: NeedIn, user: dict = Depends(require("village.manage"))):
    return to_public(masterdata.save_need(user, _d(body)))


@router.patch("/needs/{need_id}", tags=["villages"])
def need_update(need_id: str, body: NeedIn, user: dict = Depends(require("village.manage"))):
    return to_public(masterdata.save_need(user, _d(body), need_id))


# ---------------------------------- cargo -------------------------------------------------------------------
@router.get("/cargo", tags=["cargo"])
def cargo(user: dict = Depends(require("view"))):
    return to_public({"items": repo("cargo_inventory").find({}, sort=[("cargo_type", 1)], limit=1000), "types": masterdata.CARGO_TYPES})


@router.post("/cargo", tags=["cargo"])
def cargo_create(body: CargoIn, user: dict = Depends(require("cargo.manage"))):
    return to_public(masterdata.save_cargo(user, _d(body)))


@router.patch("/cargo/{cargo_id}", tags=["cargo"])
def cargo_update(cargo_id: str, body: CargoIn, user: dict = Depends(require("cargo.manage"))):
    return to_public(masterdata.save_cargo(user, _d(body), cargo_id))


# ---------------------------------- vehicles ----------------------------------------------------------------
@router.get("/vehicles", tags=["vehicles"])
def vehicles(user: dict = Depends(require("view"))):
    from app.logistics.vehicles import VEHICLE_TYPES
    return to_public({"items": repo("vehicles").find({}, sort=[("vehicle_code", 1)], limit=1000), "types": {k: v for k, v in VEHICLE_TYPES.items()}})


@router.post("/vehicles", tags=["vehicles"])
def vehicle_create(body: VehicleIn, user: dict = Depends(require("vehicle.manage"))):
    return to_public(masterdata.save_vehicle(user, _d(body)))


@router.patch("/vehicles/{vehicle_id}", tags=["vehicles"])
def vehicle_update(vehicle_id: str, body: VehicleIn, user: dict = Depends(require("vehicle.manage"))):
    return to_public(masterdata.save_vehicle(user, _d(body), vehicle_id))


# ---------------------------------- facilities --------------------------------------------------------------
@router.get("/facilities", tags=["facilities"])
def facilities(kind: str | None = None, user: dict = Depends(require("view"))):
    return to_public(masterdata.list_facilities(kind))


@router.post("/facilities", tags=["facilities"])
def facility_create(body: FacilityIn, user: dict = Depends(require("facility.manage"))):
    col = "fuel_facilities" if body.kind == "fuel" else "ev_facilities"
    doc = with_location({"name": body.name, "kind": body.kind, "provenance": "user_reported", "availability": {"status": "unknown"}, "capacity": body.capacity}, body.lat, body.lon)
    out = repo(col).insert(doc)
    audit(user, "facility.create", col, out["_id"], {"name": body.name})
    return to_public(out)


@router.post("/facilities/{facility_id}/availability", tags=["facilities"])
def facility_availability(facility_id: str, body: FacilityAvailabilityIn, user: dict = Depends(current_user)):
    return to_public(masterdata.record_facility_availability(user, body.kind, facility_id, body.status, body.note, body.verified))


@router.post("/multimodal/assess", tags=["multimodal"])
def multimodal(body: MultimodalIn, user: dict = Depends(require("route.plan"))):
    return to_public(routing_service.multimodal(body.model_dump()))


# ---------------------------------- plans -----------------------------------------------------------------------
@router.get("/plans", tags=["plans"])
def list_plans(status: str | None = None, limit: int = 100, user: dict = Depends(require("view"))):
    items = plans.list_plans(status, min(limit, 500))
    return to_public([{k: p.get(k) for k in ("_id", "status", "version", "created_by_username", "created_at", "note", "is_simulation", "previous_plan_id", "root_plan_id")}
                      | {"fulfilment_pct": (p.get("allocation") or {}).get("fulfilment_pct"), "vehicles": len(p.get("routes", [])), "unmet_lines": len((p.get("allocation") or {}).get("unmet", []))}
                      for p in items])


@router.get("/plans/{plan_id}", tags=["plans"])
def get_plan(plan_id: str, user: dict = Depends(require("view"))):
    return to_public(repo("delivery_plans").get(plan_id, required=True))


@router.post("/plans", tags=["plans"])
def create_plan(body: PlanCreateIn, user: dict = Depends(require("plan.create"))):
    return to_public(plans.create_plan(user, body.village_ids, body.vehicle_ids, body.depot.model_dump() if body.depot else None, body.note, body.cost_overrides))


@router.post("/plans/{plan_id}/approve", tags=["plans"])
def approve_plan(plan_id: str, body: ApprovalIn, user: dict = Depends(require("plan.approve"))):
    return to_public(plans.approve_plan(user, plan_id, body.approve, body.remarks))


@router.post("/plans/{plan_id}/dispatch", tags=["plans"])
def dispatch_plan(plan_id: str, user: dict = Depends(current_user)):
    return to_public(plans.dispatch_plan(user, plan_id))


@router.post("/plans/{plan_id}/deliver", tags=["plans"])
def deliver(plan_id: str, body: DeliveryIn, user: dict = Depends(current_user)):
    return to_public(plans.record_delivery(user, plan_id, body.vehicle_id, body.village_id, body.delivered, body.note))


@router.post("/plans/{plan_id}/close", tags=["plans"])
def close_plan(plan_id: str, body: OutcomeIn, user: dict = Depends(current_user)):
    return to_public(plans.close_plan(user, plan_id, body.outcome))


@router.post("/plans/{plan_id}/cancel", tags=["plans"])
def cancel_plan(plan_id: str, body: ReasonIn, user: dict = Depends(current_user)):
    return to_public(plans.cancel_plan(user, plan_id, body.reason))


@router.post("/plans/{plan_id}/replan", tags=["replanning"])
def replan(plan_id: str, body: ReasonIn, user: dict = Depends(require("replan.run"))):
    return to_public(replanning.run_replan(user, plan_id, body.reason))


@router.get("/plans/{plan_id}/lineage", tags=["replanning"])
def lineage(plan_id: str, user: dict = Depends(require("view"))):
    return to_public(replanning.plan_lineage(plan_id))


@router.get("/replanning/pending", tags=["replanning"])
def pending_replans(user: dict = Depends(require("view"))):
    return to_public(plans.list_plans("REPLAN_REQUIRED,STOPPED_FOR_REVIEW"))


# ---------------------------------- alerts / dashboard / analytics -------------------------------------------
@router.get("/alerts", tags=["alerts"])
def list_alerts(status: str | None = None, severity: str | None = None, user: dict = Depends(require("view"))):
    return to_public({"items": alerts.list_alerts(status, severity), "channels": "in-app only; no SMS/e-mail/push provider is integrated"})


@router.post("/alerts/{alert_id}/status", tags=["alerts"])
def alert_status(alert_id: str, body: AlertStatusIn, user: dict = Depends(require("alert.manage"))):
    return to_public(alerts.set_status(user, alert_id, body.status, body.note))


@router.get("/dashboard", tags=["dashboard"])
def command_center(user: dict = Depends(require("view"))):
    return to_public(dashboard.command_center())


@router.get("/analytics", tags=["analytics"])
def analytics_list(user: dict = Depends(require("view"))):
    return {"reports": sorted(analytics.DATASETS)}


@router.get("/analytics/{name}", tags=["analytics"])
def analytics_get(name: str, user: dict = Depends(require("view"))):
    return analytics.get(name)


@router.get("/analytics/{name}/csv", tags=["analytics"])
def analytics_csv(name: str, user: dict = Depends(require("export"))):
    audit(user, "export.csv", "analytics", name)
    return Response(analytics.to_csv(name), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="ner-logix-{name}.csv"'})


@router.get("/analytics/{name}/pdf", tags=["analytics"])
def analytics_pdf(name: str, user: dict = Depends(require("export"))):
    audit(user, "export.pdf", "analytics", name)
    return Response(analytics.to_pdf(name), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="ner-logix-{name}.pdf"'})

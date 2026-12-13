"""Weather, terrain, ML risk, field reports, incidents, roads, routing, map."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.config import get_settings
from app.core.errors import NotFound
from app.repositories import repo
from app.schemas.models import (OsmImportIn, ReportIn, RoadAssociationIn, RoadRestrictionsIn, RoadStatusIn, RoutePlanIn, TrainIn, TransitionIn)
from app.security.deps import current_user, require
from app.services import incidents, maplayers, osm_import, risk, roads, routing_service, weather_service
from app.utils.helpers import to_public

router = APIRouter()


# ---------------------------------- weather ----------------------------------------------------
@router.get("/weather", tags=["weather"])
def weather(user: dict = Depends(require("view"))):
    return to_public({"items": weather_service.all_readings(), "generated_at": weather_service.utcnow()})


@router.get("/weather/{loc_id}", tags=["weather"])
def weather_one(loc_id: str, user: dict = Depends(require("view"))):
    return to_public(weather_service.get_reading(loc_id))


@router.post("/weather/refresh", tags=["weather"])
async def weather_refresh(force: bool = True, user: dict = Depends(require("weather.refresh"))):
    return await weather_service.refresh_all(force)


@router.get("/weather/{loc_id}/history", tags=["weather"])
async def weather_history(loc_id: str, days: int = 30, user: dict = Depends(require("view"))):
    return to_public(await weather_service.historical(loc_id, days))


# ---------------------------------- terrain & ML ---------------------------------------------------
@router.get("/terrain/summary", tags=["terrain"])
def terrain_summary(user: dict = Depends(require("view"))):
    return risk.terrain_summary()


@router.get("/terrain/geojson", tags=["terrain"])
def terrain_geojson(limit: int = 3000, user: dict = Depends(require("view"))):
    return risk.terrain_geojson(min(limit, 20000))


@router.get("/terrain/point", tags=["terrain"])
def terrain_point(lat: float, lon: float, user: dict = Depends(require("view"))):
    return risk.terrain_at(lat, lon, 5.0)


@router.get("/risk/overview", tags=["risk"])
def risk_overview(user: dict = Depends(require("view"))):
    return to_public(risk.risk_overview())


@router.post("/risk/scan", tags=["risk"])
def risk_scan(user: dict = Depends(require("incident.manage"))):
    return risk.scan_and_flag(user)


@router.get("/risk/model", tags=["risk"])
def risk_model(user: dict = Depends(require("view"))):
    return to_public(risk.model_evaluation())


@router.get("/risk/models", tags=["risk"])
def risk_models(user: dict = Depends(require("view"))):
    return to_public([{k: m.get(k) for k in ("_id", "model_id", "status", "algorithm", "created_at", "registered_by")} for m in risk.list_models()])


@router.post("/risk/models/train", tags=["risk"])
def risk_train(body: TrainIn, user: dict = Depends(require("ml.train"))):
    return to_public(risk.train_from_csv(user, body.csv_path))


@router.get("/risk/historical", tags=["risk"])
def risk_historical(limit: int = 3000, state: str | None = None, user: dict = Depends(require("view"))):
    return risk.historical_events(min(limit, 20000), state)


# ---------------------------------- field reports ---------------------------------------------------
@router.post("/reports", tags=["reports"])
def create_report(body: ReportIn, user: dict = Depends(require("report.create"))):
    return to_public(incidents.create_report(user, body.model_dump()))


@router.get("/reports", tags=["reports"])
def list_reports(status: str | None = None, mine: bool = False, limit: int = 200, skip: int = 0, user: dict = Depends(require("view"))):
    return to_public(incidents.list_reports(user, status, mine, min(limit, 1000), skip))


@router.get("/photos/{photo_id}", tags=["reports"])
def photo(photo_id: str, user: dict = Depends(require("view"))):
    d = Path(get_settings().upload_dir)
    safe = "".join(ch for ch in photo_id if ch.isalnum())
    for ext in ("jpg", "png", "webp"):
        p = d / f"{safe}.{ext}"
        if p.exists():
            return FileResponse(p)
    raise NotFound("photo not found")


# ---------------------------------- incidents ----------------------------------------------------------
@router.get("/incidents", tags=["incidents"])
def list_incidents(status: str | None = None, state: str | None = None, type: str | None = None, limit: int = 200, skip: int = 0, user: dict = Depends(require("view"))):
    return to_public(incidents.list_incidents(status, state, type, min(limit, 1000), skip))


@router.get("/incidents/{incident_id}", tags=["incidents"])
def get_incident(incident_id: str, user: dict = Depends(require("view"))):
    inc = repo("incidents").get(incident_id, required=True)
    reports = repo("field_reports").find({"_id": {"$in": inc.get("report_ids", [])}}, limit=100)
    return to_public({"incident": inc, "reports": reports, "history": incidents.history(incident_id)})


@router.post("/incidents/{incident_id}/transition", tags=["incidents"])
def transition(incident_id: str, body: TransitionIn, user: dict = Depends(current_user)):
    return to_public(incidents.transition(user, incident_id, body.to_status, body.remarks, body.evidence_photo_ids))


@router.post("/incidents/{incident_id}/road-association", tags=["incidents"])
def road_association(incident_id: str, body: RoadAssociationIn, user: dict = Depends(current_user)):
    return to_public(incidents.confirm_road_association(user, incident_id, body.segment_ids, body.blocks_road, body.remarks))


# ---------------------------------- roads ---------------------------------------------------------------
@router.get("/roads/geojson", tags=["roads"])
def roads_geojson(limit: int = 5000, status: str | None = None, lat: float | None = None, lon: float | None = None, radius_km: float = 30, user: dict = Depends(require("view"))):
    return roads.segment_geojson(min(limit, 20000), status, (lat, lon) if lat is not None and lon is not None else None, radius_km)


@router.get("/roads/stats", tags=["roads"])
def roads_stats(user: dict = Depends(require("view"))):
    return {"stats": roads.stats(), "connectivity": roads.connectivity_report()}


@router.post("/roads/{segment_id}/status", tags=["roads"])
def road_status(segment_id: str, body: RoadStatusIn, user: dict = Depends(require("road.manage"))):
    return to_public(roads.set_manual_status(user, segment_id, body.status, body.reason))


@router.post("/roads/{segment_id}/restrictions", tags=["roads"])
def road_restrictions(segment_id: str, body: RoadRestrictionsIn, user: dict = Depends(require("road.manage"))):
    return to_public(roads.set_restrictions(user, segment_id, body.restrictions))


@router.post("/roads/import-osm", tags=["roads"])
async def import_osm(body: OsmImportIn, user: dict = Depends(require("road.manage"))):
    return await osm_import.import_bbox(body.south, body.west, body.north, body.east, user)

@router.post("/routes/plan", tags=["routing"])
def route_plan(body: RoutePlanIn, user: dict = Depends(require("route.plan"))):
    return to_public(routing_service.plan_route(body.model_dump()))


# ---------------------------------- map ------------------------------------------------------------------
@router.get("/map/layers", tags=["map"])
def map_layers(user: dict = Depends(require("view"))):
    return {"layers": maplayers.LAYERS}


@router.get("/map/layer/{name}", tags=["map"])
def map_layer(name: str, state: str | None = None, district: str | None = None, limit: int = 5000, user: dict = Depends(require("view"))):
    return to_public(maplayers.layer(name, state, district, min(limit, 20000)))


@router.get("/map/boundaries/{level}", tags=["map"])
def map_boundaries(level: str, user: dict = Depends(require("view"))):
    return maplayers.boundaries("state" if level == "state" else "district")


@router.get("/map/search", tags=["map"])
def map_search(q: str, user: dict = Depends(require("view"))):
    return to_public(maplayers.search(q))

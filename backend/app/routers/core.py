"""Health, auth, users, audit, settings, data sources, admin."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.core.errors import ValidationFailed
from app.database import client as db
from app.database.init_db import init_database
from app.repositories import repo
from app.schemas.models import (LoginIn, PasswordChangeIn, SettingIn, SetupIn, UserCreateIn, UserUpdateIn)
from app.security.audit import audit
from app.security.deps import current_user, require
from app.services import auth, demo
from app.utils.helpers import to_public, utcnow

router = APIRouter()


@router.get("/health", tags=["health"])
def health():
    return {"status": "ok", "time": utcnow().isoformat(), "service": "NER-LOGIX AI API"}


@router.get("/health/ready", tags=["health"])
def ready():
    s = get_settings()
    d = db.ping()
    return {"status": "ready" if d["ok"] else "degraded", "database": d, "jwt_configured": len(s.jwt_secret) >= 32, "setup_token_configured": bool(s.setup_token),
            "external": {"open_meteo": s.open_meteo_url, "overpass": s.overpass_url, "osrm": s.osrm_url, "note": "Reachability of external services is not probed here."}}


# ---------------------------------- auth ---------------------------------------------------
@router.get("/auth/setup-status", tags=["auth"])
def setup_status():
    return auth.setup_status()


@router.post("/auth/setup", tags=["auth"])
def setup(body: SetupIn):
    return auth.initial_admin_setup(body.setup_token, body.username, body.password, body.full_name)


@router.post("/auth/login", tags=["auth"])
def login(body: LoginIn):
    return to_public(auth.login(body.username, body.password))


@router.post("/auth/logout", tags=["auth"])
def logout(user: dict = Depends(current_user)):
    auth.logout(user)
    return {"ok": True}


@router.get("/auth/me", tags=["auth"])
def me(user: dict = Depends(current_user)):
    return to_public(auth.public_user(user))


@router.post("/auth/change-password", tags=["auth"])
def change_password(body: PasswordChangeIn, user: dict = Depends(current_user)):
    auth.change_own_password(user, body.old_password, body.new_password)
    return {"ok": True, "note": "All sessions were revoked; sign in again."}


# ---------------------------------- users / audit -------------------------------------------
@router.get("/users", tags=["users"])
def list_users(user: dict = Depends(require("user.manage"))):
    return to_public(auth.list_users())


@router.post("/users", tags=["users"])
def create_user(body: UserCreateIn, user: dict = Depends(require("user.manage"))):
    return to_public(auth.create_user(user, body.username, body.password, body.role, body.full_name, body.email, body.organisation))


@router.patch("/users/{user_id}", tags=["users"])
def update_user(user_id: str, body: UserUpdateIn, user: dict = Depends(require("user.manage"))):
    return to_public(auth.update_user(user, user_id, body.role, body.active, body.full_name, body.new_password))


@router.get("/audit-logs", tags=["users"])
def audit_logs(limit: int = 200, skip: int = 0, action: str | None = None, user: dict = Depends(require("audit.view"))):
    f = {"action": {"$regex": action, "$options": "i"}} if action else {}
    return to_public({"items": repo("audit_logs").find(f, sort=[("at", -1)], limit=min(limit, 1000), skip=skip), "total": repo("audit_logs").count(f)})


# ---------------------------------- settings / data sources / admin ----------------------------------
ALLOWED_SETTINGS = {"risk_weights", "route_cost_weights", "priority_weights", "language", "weather_refresh_minutes"}


@router.get("/settings", tags=["settings"])
def get_settings_api(user: dict = Depends(require("view"))):
    s = get_settings()
    stored = {d["key"]: d["value"] for d in repo("app_settings").find({}, limit=100)}
    return {"stored": stored, "runtime": {"weather_cache_ttl_s": s.weather_cache_ttl_s, "weather_stale_after_s": s.weather_stale_after_s, "weather_auto_refresh_s": s.weather_auto_refresh_s,
                                          "app_env": s.app_env}, "editable_keys": sorted(ALLOWED_SETTINGS)}


@router.put("/settings/{key}", tags=["settings"])
def put_setting(key: str, body: SettingIn, user: dict = Depends(require("settings.manage"))):
    if key not in ALLOWED_SETTINGS:
        raise ValidationFailed(f"unknown setting; allowed: {sorted(ALLOWED_SETTINGS)}")
    repo("app_settings").upsert({"key": key}, {"key": key, "value": body.value, "updated_by": user["username"]})
    audit(user, "settings.update", "setting", key, {"value": body.value})
    return {"ok": True}


@router.get("/data-sources", tags=["settings"])
def data_sources(user: dict = Depends(require("view"))):
    return to_public({"registry": repo("data_sources").find({}, limit=100), "static": STATIC_SOURCES})


@router.post("/admin/init-db", tags=["admin"])
def init_db(user: dict = Depends(require("settings.manage"))):
    return init_database()


@router.post("/admin/demo/load", tags=["admin"])
def demo_load(user: dict = Depends(require("settings.manage"))):
    return to_public(demo.load_demo(user))


@router.post("/admin/demo/clear", tags=["admin"])
def demo_clear(user: dict = Depends(require("settings.manage"))):
    return demo.clear_demo(user)


STATIC_SOURCES = [
    {"name": "Open-Meteo", "url": "https://open-meteo.com/", "licence": "CC BY 4.0 (non-commercial free tier)", "use": "current/forecast/historical weather", "limitations": "Model data, not station observations; free API fair-use limits."},
    {"name": "OpenStreetMap", "url": "https://www.openstreetmap.org/copyright", "licence": "ODbL 1.0", "use": "roads, villages, hospitals, fuel/EV, tiles", "limitations": "Completeness varies in NE India; mapped is not passable."},
    {"name": "NASA Global Landslide Catalog", "url": "https://data.nasa.gov/dataset/global-landslide-catalog-export", "licence": "NASA open data", "use": "historical landslide events, ML labels", "limitations": "Reported/media-biased; location accuracy varies; no true negatives."},
    {"name": "Geological Survey of India (GSI)", "url": "https://bhukosh.gsi.gov.in/", "licence": "Portal-specific terms", "use": "geological context if lawfully downloaded", "limitations": "Many layers are restricted; nothing is bundled."},
    {"name": "Copernicus DEM GLO-90 / SRTM", "url": "https://spacedata.copernicus.eu/", "licence": "Copernicus: free & open; SRTM: public domain", "use": "elevation, slope", "limitations": "30-90 m resolution; slope at road scale is approximate."},
    {"name": "geoBoundaries", "url": "https://www.geoboundaries.org/", "licence": "CC BY 4.0", "use": "state/district boundaries", "limitations": "Boundary generalisation; check disputed borders."},
]

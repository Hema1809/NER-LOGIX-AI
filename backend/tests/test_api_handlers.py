"""Route-handler tests.

If real FastAPI is installed these still work (they call handler functions directly). If it is not, a tiny TEST-ONLY shim
(tests/_fastapi_shim) is used so the router modules can be imported and the handler bodies executed against the real
services and permission guards. This verifies wiring, permissions and error handling; it does NOT verify HTTP serialisation.
Real HTTP tests live in test_http_live.py and are skipped unless FastAPI + httpx are installed."""
import asyncio
import inspect
import sys
from pathlib import Path

import pytest

try:
    import fastapi  # noqa: F401
    REAL = True
except ImportError:
    sys.path.insert(0, str(Path(__file__).parent / "_fastapi_shim"))
    REAL = False

from app.core.errors import AppError, Forbidden, Unauthorized  # noqa: E402
from app.repositories import repo  # noqa: E402
from app.schemas import models as M  # noqa: E402
from app.services import auth, demo  # noqa: E402

PUBLIC = {"/health", "/health/ready", "/auth/setup-status", "/auth/setup", "/auth/login"}


@pytest.fixture
def routers():
    from app.routers import core, hazards, logistics
    return {"core": core.router, "hazards": hazards.router, "logistics": logistics.router}


def all_routes(routers):
    return [r for rt in routers.values() for r in rt.routes] if not REAL else [
        {"method": list(r.methods)[0], "path": r.path, "fn": r.endpoint} for rt in routers.values() for r in rt.routes]


def resolve(fn, user, **kw):
    """Mini dependency resolver: runs the REAL permission guards."""
    from app.security import deps
    args = dict(kw)
    for name, p in inspect.signature(fn).parameters.items():
        d = p.default
        if hasattr(d, "dependency"):
            dep = d.dependency
            args[name] = user if dep is deps.current_user else dep(user=user)
    out = fn(**args)
    return asyncio.run(out) if inspect.iscoroutine(out) else out


def mk(username, role):
    return repo("users").get(auth.create_user(None, username, "StrongPass123", role)["id"])


@pytest.fixture
def users():
    return {r: mk(r, r) for r in ("admin", "operations_manager", "field_officer", "incident_verifier", "logistics_coordinator", "viewer")}


def test_every_non_public_route_requires_authentication(routers):
    from app.security import deps
    open_routes = []
    for r in all_routes(routers):
        path = r["path"]
        if path in PUBLIC:
            continue
        deps_found = [p.default.dependency for p in inspect.signature(r["fn"]).parameters.values() if hasattr(p.default, "dependency")]
        if not deps_found:
            open_routes.append(path)
    assert open_routes == [], f"routes without auth dependency: {open_routes}"


def test_route_inventory_covers_all_modules(routers):
    paths = {r["path"] for r in all_routes(routers)}
    for need in ("/weather", "/risk/overview", "/reports", "/incidents/{incident_id}/transition", "/roads/geojson", "/routes/plan", "/villages/priorities", "/cargo",
                 "/vehicles", "/facilities", "/multimodal/assess", "/plans/{plan_id}/replan", "/alerts", "/dashboard", "/analytics/{name}/pdf", "/users", "/audit-logs",
                 "/map/layer/{name}", "/auth/login", "/settings"):
        assert need in paths, need
    assert len(paths) >= 60


def test_permission_guards_on_sensitive_routes(routers, users):
    from app.routers import core, hazards, logistics
    with pytest.raises(Forbidden):
        resolve(core.list_users, users["viewer"])
    with pytest.raises(Forbidden):
        resolve(core.audit_logs, users["field_officer"])
    with pytest.raises(Forbidden):
        resolve(logistics.cargo_create, users["field_officer"], body=M.CargoIn(cargo_type="food", available_quantity=1, unit_weight_kg=1))
    with pytest.raises(Forbidden):
        resolve(logistics.approve_plan, users["logistics_coordinator"], plan_id="x", body=M.ApprovalIn(approve=True))
    with pytest.raises(Forbidden):
        resolve(hazards.create_report, users["viewer"], body=M.ReportIn(report_type="landslide", lat=25.6, lon=91.9, description="valid text"))
    with pytest.raises(Forbidden):
        resolve(hazards.road_status, users["field_officer"], segment_id="x", body=M.RoadStatusIn(status="closed", reason="test"))
    with pytest.raises(Forbidden):
        resolve(core.demo_load, users["operations_manager"])
    assert resolve(core.list_users, users["admin"])


def test_auth_flow_and_setup_token(users):
    from app.routers import core
    repo("users").delete_many({})
    assert core.setup_status()["needs_setup"] is True
    with pytest.raises(Forbidden):
        core.setup(M.SetupIn(setup_token="wrong-token-value", username="boss", password="StrongPass123"))
    core.setup(M.SetupIn(setup_token="test-setup-token", username="boss", password="StrongPass123"))
    assert core.setup_status()["needs_setup"] is False
    with pytest.raises(Forbidden):  # setup is one-time
        core.setup(M.SetupIn(setup_token="test-setup-token", username="boss2", password="StrongPass123"))
    tok = core.login(M.LoginIn(username="boss", password="StrongPass123"))
    assert tok["access_token"] and tok["user"]["role"] == "admin" and "password_hash" not in str(tok)
    with pytest.raises(Unauthorized):
        core.login(M.LoginIn(username="boss", password="bad-password"))
    from app.security.tokens import decode_token, revoke
    claims = decode_token(tok["access_token"])
    revoke(claims["jti"])
    with pytest.raises(Unauthorized):
        decode_token(tok["access_token"])  # logged-out token is dead


def test_account_lockout_after_repeated_failures(users):
    from app.routers import core
    for _ in range(5):
        with pytest.raises(Unauthorized):
            core.login(M.LoginIn(username="viewer", password="nope"))
    with pytest.raises(Unauthorized):
        core.login(M.LoginIn(username="viewer", password="StrongPass123"))  # locked even with the right password


def test_role_change_revokes_sessions(users):
    from app.routers import core
    t = core.login(M.LoginIn(username="field_officer", password="StrongPass123"))
    from app.security.tokens import decode_token
    decode_token(t["access_token"])
    resolve(core.update_user, users["admin"], user_id=users["field_officer"]["_id"], body=M.UserUpdateIn(role="viewer"))
    with pytest.raises(Unauthorized):
        decode_token(t["access_token"])


def test_admin_cannot_demote_or_deactivate_self(users):
    from app.core.errors import ValidationFailed
    from app.routers import core
    with pytest.raises(ValidationFailed):
        resolve(core.update_user, users["admin"], user_id=users["admin"]["_id"], body=M.UserUpdateIn(role="viewer"))
    with pytest.raises(ValidationFailed):
        resolve(core.update_user, users["admin"], user_id=users["admin"]["_id"], body=M.UserUpdateIn(active=False))


def test_handlers_end_to_end_on_demo_data(users):
    from app.routers import core, hazards, logistics
    resolve(core.demo_load, users["admin"])
    assert resolve(logistics.villages, users["viewer"])
    pr = resolve(logistics.village_priorities, users["viewer"])
    assert pr and pr[0]["score"] >= pr[-1]["score"]
    depot = {"lat": 25.6, "lon": 91.85, "name": "DEMO-Depot"}
    plan = resolve(logistics.create_plan, users["logistics_coordinator"], body=M.PlanCreateIn(depot=M.DepotIn(**depot)))
    assert plan["status"] == "PENDING_APPROVAL"
    assert resolve(logistics.list_plans, users["viewer"])[0]["fulfilment_pct"] > 0
    r = resolve(hazards.route_plan, users["field_officer"], body=M.RoutePlanIn(origin_lat=25.6, origin_lon=91.85, dest_lat=25.69, dest_lon=91.94))
    assert r["found"] and r["disclaimer"] and r["explanation"]
    fc = resolve(hazards.map_layer, users["viewer"], name="roads")
    assert fc["type"] == "FeatureCollection" and fc["features"]
    veh = resolve(hazards.map_layer, users["viewer"], name="vehicles")
    assert veh["features"] == [] and "No live vehicle tracking" in veh["note"]
    dash = resolve(logistics.command_center, users["viewer"])
    assert dash["has_simulation_data"] and dash["kpis"]["vehicles_total"] == 3
    for name in logistics.analytics.DATASETS:
        assert resolve(logistics.analytics_get, users["viewer"], name=name)["title"]
    pdf = resolve(logistics.analytics_pdf, users["viewer"], name="village_priority")
    assert pdf.body[:5] == b"%PDF-" and pdf.media_type == "application/pdf"
    csv_ = resolve(logistics.analytics_csv, users["viewer"], name="village_priority")
    assert b"DEMO-Village" in csv_.body
    with pytest.raises(AppError):
        resolve(logistics.analytics_get, users["viewer"], name="nope")


def test_weather_handler_missing_data_is_unavailable_not_zero(users):
    from app.routers import hazards
    out = resolve(hazards.weather, users["viewer"])
    assert len(out["items"]) == 8
    for it in out["items"]:
        assert it["status"] == "unavailable" and it["temperature_c"] is None and it["rain_past_24h_mm"] is None
        assert it["risk"]["level"] == "unknown"  # unavailable is never presented as safe


def test_model_evaluation_empty_when_no_model(users):
    from app.routers import hazards
    m = resolve(hazards.risk_model, users["viewer"])
    assert m["available"] is False and "No trained model" in m["reason"]
    ov = resolve(hazards.risk_overview, users["viewer"])
    assert all(o["ml"]["available"] is False for o in ov)

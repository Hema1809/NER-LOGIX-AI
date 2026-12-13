"""End-to-end service-level scenario (brief PART 12) on the clearly-labelled SIMULATION dataset.
No network, no web framework: exercises services + algorithms + memory DB. Weather is injected as a stored reading."""
import pytest

from app.core.errors import Conflict, Forbidden, ValidationFailed
from app.repositories import repo
from app.services import alerts, auth, demo, incidents, masterdata, plans, replanning, roads
from app.utils.helpers import utcnow


def mk(username, role):
    return auth.create_user(None, username, "StrongPass123", role)


@pytest.fixture
def world():
    admin = repo("users").get(mk("admin1", "admin")["id"])
    u = {r: repo("users").get(mk(r, r)["id"]) for r in ("operations_manager", "field_officer", "incident_verifier", "logistics_coordinator", "viewer")}
    u["admin"] = admin
    info = demo.load_demo(admin)
    return u, info


def _segment_near(village_name):
    v = repo("villages").find_one({"name": village_name})
    return v, roads.candidate_segments_for(v["lat"], v["lon"], "landslide")


def test_full_workflow(world):
    u, info = world
    depot = info["depot"]
    # --- seed weather reading (rule-engine input) -> alert -----------------------------------
    repo("weather_latest").insert({"_id": "shillong", "location_id": "shillong", "name": "Shillong", "state": "Meghalaya", "lat": 25.5788, "lon": 91.8933,
                                    "status": "fresh", "last_success_at": utcnow(), "rain_past_24h_mm": 140.0, "rain_next_24h_mm": 90.0, "precip_now_mm": 5.0,
                                    "temperature_c": 18.0, "humidity_pct": 95.0, "wind_kmh": 12.0, "rain_prob_max_next_24h_pct": 95, "forecast_series": []})
    from app.services import weather_service
    weather_service.evaluate_alerts()
    assert any(a["category"] == "heavy_rainfall" and a["severity"] in ("high", "critical") for a in alerts.list_alerts(status="open"))

    # --- plan #1 (before any incident) --------------------------------------------------------
    plan1 = plans.create_plan(u["logistics_coordinator"], depot=depot)
    assert plan1["status"] == "PENDING_APPROVAL" and plan1["allocation"]["vehicles"]
    assert plan1["is_simulation"] and plan1["warnings"][0].startswith("SIMULATION")
    assert plan1["allocation"]["fulfilment_pct"] > 0
    # separation of duties + role checks
    with pytest.raises(Forbidden):
        plans.approve_plan(u["logistics_coordinator"], plan1["_id"], True)  # lacks plan.approve
    with pytest.raises(Forbidden):
        plans.dispatch_plan(u["viewer"], plan1["_id"])
    with pytest.raises(Conflict):
        plans.dispatch_plan(u["logistics_coordinator"], plan1["_id"])  # not approved yet
    plan1 = plans.approve_plan(u["operations_manager"], plan1["_id"], True, "ok")
    assert plan1["status"] == "APPROVED"

    # --- field report -> incident (REPORTED); unverified report does not close any road --------------
    seg_id = next(s for r in plan1["routes"] for leg in r["legs"] for s in leg["segment_ids"])
    seg = repo("road_segments").get(seg_id)
    res = incidents.create_report(u["field_officer"], {"report_type": "landslide", "severity": "high", "lat": seg["lat"], "lon": seg["lon"],
                                                        "description": "Landslide debris across carriageway", "road_blocked": True, "state": "Meghalaya",
                                                        "client_id": "c-1"}, is_simulation=True)
    inc = res["incident"]
    assert inc["status"] == "REPORTED" and inc["severity"] >= 3
    assert repo("road_segments").get(seg_id)["status"] != "closed"
    # idempotent offline sync
    again = incidents.create_report(u["field_officer"], {"report_type": "landslide", "severity": "high", "lat": seg["lat"], "lon": seg["lon"],
                                                          "description": "Landslide debris across carriageway", "client_id": "c-1"})
    assert again["duplicate_of_client_id"] and repo("field_reports").count() == 1
    # a second nearby report of the same type attaches to the same incident (duplicate detection)
    r2 = incidents.create_report(u["field_officer"], {"report_type": "landslide", "severity": "medium", "lat": seg["lat"] + 0.0003, "lon": seg["lon"],
                                                       "description": "Second photo of same slide"}, is_simulation=True)
    assert r2["incident"]["_id"] == inc["_id"] and r2["possible_duplicates"]

    # --- verification rules --------------------------------------------------------------------
    with pytest.raises(Forbidden):
        incidents.transition(u["field_officer"], inc["_id"], "VERIFIED", "x")  # no incident.verify permission
    with pytest.raises(ValidationFailed):
        incidents.transition(u["incident_verifier"], inc["_id"], "VERIFIED", "skip review")  # REPORTED -> VERIFIED illegal
    incidents.transition(u["incident_verifier"], inc["_id"], "UNDER_REVIEW", "reviewing")
    with pytest.raises(Forbidden):
        incidents.transition(u["field_officer"], inc["_id"], "VERIFIED", "self")
    with pytest.raises(ValidationFailed):
        incidents.transition(u["incident_verifier"], inc["_id"], "VERIFIED", "")  # remarks required
    incidents.transition(u["incident_verifier"], inc["_id"], "VERIFIED", "photo evidence matches site")
    # verified but no confirmed road link -> routing still unaffected, warning alert raised
    assert repo("road_segments").get(seg_id)["status"] != "closed"
    assert any(a["dedup_key"] == f"assoc:{inc['_id']}" for a in alerts.list_alerts(status="open"))

    # --- human confirms road association -> road closed, plan flagged ------------------------------
    incidents.confirm_road_association(u["incident_verifier"], inc["_id"], [seg_id], True, "segment confirmed on site")
    assert repo("road_segments").get(seg_id)["status"] == "closed"
    p1 = repo("delivery_plans").get(plan1["_id"])
    assert p1["status"] == "REPLAN_REQUIRED" and p1["disruption"]["segments"] == [seg_id]
    with pytest.raises(Conflict):
        plans.dispatch_plan(u["logistics_coordinator"], p1["_id"])

    # --- replan -> revised plan avoids the closed segment ---------------------------------------------
    with pytest.raises(Forbidden):
        replanning.run_replan(u["viewer"], p1["_id"])
    plan2 = replanning.run_replan(u["logistics_coordinator"], p1["_id"], "verified landslide closure")
    assert plan2["version"] == 2 and plan2["previous_plan_id"] == p1["_id"] and plan2["status"] == "PENDING_APPROVAL"
    used = {s for r in plan2["routes"] for leg in r["legs"] for s in leg["segment_ids"]}
    assert seg_id not in used
    assert repo("delivery_plans").get(p1["_id"])["status"] == "SUPERSEDED"
    plan2 = plans.approve_plan(u["operations_manager"], plan2["_id"], True, "revised route accepted")

    # --- dispatch, deliver stop(s) ----------------------------------------------------------------------
    stock_before = {i["cargo_type"]: i["available_quantity"] for i in repo("cargo_inventory").find({})}
    plans.dispatch_plan(u["logistics_coordinator"], plan2["_id"])
    stock_after = {i["cargo_type"]: i["available_quantity"] for i in repo("cargo_inventory").find({})}
    assert any(stock_after[k] < stock_before[k] for k in stock_before)
    r0 = plan2["routes"][0]
    plans.record_delivery(u["logistics_coordinator"], plan2["_id"], r0["vehicle_id"], r0["stops"][0]["village_id"])
    with pytest.raises(Conflict):
        plans.record_delivery(u["logistics_coordinator"], plan2["_id"], r0["vehicle_id"], r0["stops"][0]["village_id"])  # no double-record

    # --- clear original incident, history recorded -------------------------------------------------------------------
    incidents.transition(u["incident_verifier"], inc["_id"], "ACTIVE", None)
    incidents.transition(u["incident_verifier"], inc["_id"], "CLEARED", "debris removed, road reopened")
    assert repo("road_segments").get(seg_id)["status"] == "open"
    hist = [h["to_status"] for h in incidents.history(inc["_id"])]
    assert hist == ["REPORTED", "UNDER_REVIEW", "VERIFIED", "VERIFIED", "ACTIVE", "CLEARED"]
    assert repo("audit_logs").count({"action": "incident.verified"}) >= 1
    lineage = replanning.plan_lineage(plan2["_id"])
    assert [l["version"] for l in lineage] == [1, 2] and lineage[1]["approvals"]


def test_rejected_report_never_closes_road(world):
    u, _ = world
    seg = repo("road_segments").find({})[0]
    res = incidents.create_report(u["field_officer"], {"report_type": "road_blockage", "severity": "critical", "lat": seg["lat"], "lon": seg["lon"],
                                                        "description": "Road blocked - unverified claim", "road_blocked": True}, is_simulation=True)
    iid = res["incident"]["_id"]
    incidents.transition(u["incident_verifier"], iid, "UNDER_REVIEW", None)
    incidents.transition(u["incident_verifier"], iid, "REJECTED", "photo is of a different location")
    with pytest.raises(ValidationFailed):  # confirm association would still not close: status REJECTED not road-affecting
        incidents.transition(u["incident_verifier"], iid, "VERIFIED", "x")
    incidents.confirm_road_association(u["incident_verifier"], iid, [seg["_id"]], True)
    assert roads.refresh_segment_statuses([seg["_id"]]) == [] or repo("road_segments").get(seg["_id"])["status"] != "closed"
    assert repo("road_segments").get(seg["_id"])["status"] != "closed"


def test_reporter_cannot_verify_own_report(world):
    u, _ = world
    seg = repo("road_segments").find({})[0]
    res = incidents.create_report(u["incident_verifier"], {"report_type": "landslide", "severity": "low", "lat": seg["lat"], "lon": seg["lon"],
                                                            "description": "Verifier reported this themselves"}, is_simulation=True)
    iid = res["incident"]["_id"]
    incidents.transition(u["incident_verifier"], iid, "UNDER_REVIEW", None)
    with pytest.raises(Forbidden):
        incidents.transition(u["incident_verifier"], iid, "VERIFIED", "own report")
    incidents.transition(u["admin"], iid, "VERIFIED", "independent admin verification")  # someone else can


def test_report_validation(world):
    u, _ = world
    base = {"report_type": "landslide", "severity": "high", "lat": 25.6, "lon": 91.85, "description": "valid description"}
    for bad in ({"lat": 10.0, "lon": 80.0}, {"report_type": "ufo"}, {"description": "x"}, {"severity": "extreme"}, {"lat": None}):
        with pytest.raises(ValidationFailed):
            incidents.create_report(u["field_officer"], {**base, **bad})


def test_plan_requires_inputs_and_data(world):
    u, _ = world
    demo.clear_demo(u["admin"])
    with pytest.raises(ValidationFailed):
        plans.create_plan(u["logistics_coordinator"])  # no vehicles


def test_demo_data_is_labelled_and_removable(world):
    u, _ = world
    for col in ("villages", "vehicles", "cargo_inventory", "road_segments", "village_needs"):
        assert all(d.get("is_simulation") for d in repo(col).find({}, limit=1000)), col
    assert all(v["name"].startswith("DEMO-") for v in repo("villages").find({}))
    demo.clear_demo(u["admin"])
    assert repo("villages").count() == 0 and repo("road_segments").count() == 0


def test_population_requires_source(world):
    u, _ = world
    with pytest.raises(ValidationFailed):
        masterdata.save_village(u["admin"], {"name": "X", "state": "Assam", "lat": 26.1, "lon": 91.7, "population": 500})


def _close_segment_via_workflow(u, seg_id, itype="flood"):
    """Realistic path: report -> review -> verify -> human-confirmed road association (blocks road)."""
    s = repo("road_segments").get(seg_id)
    inc = incidents.create_report(u["field_officer"], {"report_type": itype, "severity": "high", "lat": s["lat"], "lon": s["lon"],
                                                        "description": "Road section impassable", "road_blocked": True}, is_simulation=True)["incident"]
    incidents.transition(u["incident_verifier"], inc["_id"], "UNDER_REVIEW", None)
    incidents.transition(u["incident_verifier"], inc["_id"], "VERIFIED", "verified with local contact and photo")
    incidents.confirm_road_association(u["incident_verifier"], inc["_id"], [seg_id], True, "confirmed")
    return inc


def test_disruption_during_delivery_stop_replan_resume_close(world):
    u, info = world
    plan = plans.create_plan(u["logistics_coordinator"], depot=info["depot"])
    plan = plans.approve_plan(u["operations_manager"], plan["_id"], True, "ok")
    plans.dispatch_plan(u["logistics_coordinator"], plan["_id"])
    route = plan["routes"][0]
    assert len(route["stops"]) >= 2
    first, second = route["stops"][0], route["stops"][1]
    plans.record_delivery(u["logistics_coordinator"], plan["_id"], route["vehicle_id"], first["village_id"])
    # a segment on a leg that has NOT been driven yet gets verified-closed
    target = next(sid for leg in route["legs"][1:] for sid in leg["segment_ids"])
    _close_segment_via_workflow(u, target)
    stopped = repo("delivery_plans").get(plan["_id"])
    assert stopped["status"] == "STOPPED_FOR_REVIEW" and target in stopped["disruption"]["segments"]
    assert any(a["category"] == "replanning_required" and a["severity"] == "critical" for a in alerts.list_alerts(status="open"))
    assert any(h["action"] == "disruption_detected" for h in stopped["history"])
    # undelivered stock is back in inventory when we re-plan; delivered quantity is not re-planned
    new = replanning.run_replan(u["logistics_coordinator"], plan["_id"], "flood closure")
    assert new["version"] == 2 and new["status"] == "PENDING_APPROVAL"
    planned_villages = {l["village_id"] for r in new["routes"] for l in r["loads"]}
    assert first["village_id"] not in planned_villages or all(
        l["cargo_type"] not in {x["cargo_type"] for r in route["loads"] for x in [l] if x["village_id"] == first["village_id"]}
        for r in new["routes"] for l in r["loads"] if l["village_id"] == first["village_id"])
    assert second["village_id"] in planned_villages
    used = {sid for r in new["routes"] for leg in r["legs"] for sid in leg["segment_ids"]}
    assert target not in used
    assert new["changes_from_previous"]
    # revised plan needs fresh approval by a different person, then RESUME
    with pytest.raises(Conflict):
        plans.dispatch_plan(u["logistics_coordinator"], new["_id"])
    plans.approve_plan(u["operations_manager"], new["_id"], True, "revised plan reviewed")
    plans.dispatch_plan(u["logistics_coordinator"], new["_id"])
    cur = repo("delivery_plans").get(new["_id"])
    assert cur["status"] == "IN_PROGRESS" and any(h["action"] == "resumed" or h["action"] == "dispatched" for h in cur["history"])
    for r in cur["routes"]:
        for st in r["stops"]:
            plans.record_delivery(u["logistics_coordinator"], new["_id"], r["vehicle_id"], st["village_id"])
    done = repo("delivery_plans").get(new["_id"])
    assert done["status"] == "COMPLETED"
    closed = plans.close_plan(u["logistics_coordinator"], new["_id"], "All remaining stops delivered after re-route")
    assert closed["status"] == "CLOSED" and closed["final_outcome"]["delivered_quantity"] > 0
    # vehicles released, needs fulfilled, supply history recorded
    assert all(v["status"] == "available" for v in repo("vehicles").find({}))
    assert all(n["status"] == "fulfilled" for n in repo("village_needs").find({}))
    assert all(repo("villages").get(r["village_id"]).get("supply_history") for r in [{"village_id": first["village_id"]}, {"village_id": second["village_id"]}])
    # complete lineage retained: previous plan, revised plan, reason and approvals
    lin = replanning.plan_lineage(new["_id"])
    assert [l["version"] for l in lin] == [1, 2] and lin[1]["reason"] == "flood closure" and lin[0]["status"] == "SUPERSEDED"
    # stock conservation: delivered + remaining == initial
    inv = {i["cargo_type"]: i["available_quantity"] for i in repo("cargo_inventory").find({})}
    assert inv["food"] == 200 - 180 and inv["medicine"] == 60 - 30 and inv["drinking_water"] == 100 - 40


def test_cancel_returns_stock(world):
    u, info = world
    plan = plans.create_plan(u["logistics_coordinator"], depot=info["depot"])
    plan = plans.approve_plan(u["operations_manager"], plan["_id"], True, "ok")
    before = {i["cargo_type"]: i["available_quantity"] for i in repo("cargo_inventory").find({})}
    plans.dispatch_plan(u["logistics_coordinator"], plan["_id"])
    plans.cancel_plan(u["logistics_coordinator"], plan["_id"], "operation postponed")
    after = {i["cargo_type"]: i["available_quantity"] for i in repo("cargo_inventory").find({})}
    assert after == before
    assert all(v["status"] == "available" for v in repo("vehicles").find({}))


def test_creator_cannot_approve_own_plan(world):
    u, info = world
    admin_plan = plans.create_plan(u["operations_manager"], depot=info["depot"])
    with pytest.raises(Forbidden):
        plans.approve_plan(u["operations_manager"], admin_plan["_id"], True, "self-approve")
    plans.approve_plan(u["admin"], admin_plan["_id"], True, "independent approval")

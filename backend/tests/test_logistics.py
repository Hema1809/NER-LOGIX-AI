from datetime import datetime, timedelta, timezone

from app.logistics.allocation import allocate
from app.logistics.delivery import delivery_feasibility, replan
from app.logistics.fuel import check_range_feasibility, facility_reliability, usable_range_km
from app.logistics.multimodal import assess_modes
from app.logistics.priority import rank_villages, score_village
from app.logistics.vehicles import assess_vehicle_suitability

NOW = datetime(2026, 7, 10, tzinfo=timezone.utc)


def veh(i, cap=1000, vt="pickup_4x4", **kw):
    return {"_id": f"v{i}", "vehicle_code": f"V{i}", "vehicle_type": vt, "capacity_kg": cap, "status": "available",
            "lat": 25.0, "lon": 91.0, "range_km_full": 500, "energy_level_pct": 100, **kw}


def leg_ok(v, a, b):
    return {"feasible": True, "km": 10.0}


XY = {"V1": (25.1, 91.1), "V2": (25.2, 91.2), "V3": (25.3, 91.3)}
INV = [{"cargo_type": "food", "available_quantity": 100, "unit_weight_kg": 10},
       {"cargo_type": "medicine", "available_quantity": 20, "unit_weight_kg": 2}]


def dem(vid, ct, q, prio, urg=3):
    return {"need_id": f"n-{vid}-{ct}", "village_id": vid, "village_name": vid, "cargo_type": ct, "quantity": q, "priority_score": prio, "urgency": urg}


# ---- priority ------------------------------------------------------------------
def test_priority_unknown_population_not_invented():
    v = {"_id": "a", "name": "A"}
    r = score_village(v, [{"cargo_type": "food", "urgency": 3, "status": "open"}], now=NOW)
    assert "population" in r["unknown_components"]
    pop = [b for b in r["breakdown"] if b["component"] == "population"][0]
    assert pop["value"] is None and pop["contribution"] is None


def test_priority_medical_and_urgent_rank_higher():
    a = {"_id": "a", "name": "A", "population": 300, "distance_to_nearest_hospital_km": 50}
    b = {"_id": "b", "name": "B", "population": 300, "distance_to_nearest_hospital_km": 50}
    needs = {"a": [{"cargo_type": "medicine", "urgency": 5, "status": "open"}], "b": [{"cargo_type": "agri_supplies", "urgency": 2, "status": "open"}]}
    ranked = rank_villages([b, a], needs)
    assert ranked[0]["village_id"] == "a" and ranked[0]["score"] > ranked[1]["score"]
    assert ranked[0]["score"] >= 70  # urgency-5 floor


def test_priority_no_open_needs_low():
    r = score_village({"_id": "x"}, [], now=NOW)
    assert r["score"] < 30


def test_time_since_supply_increases_score():
    needs = [{"cargo_type": "food", "urgency": 3, "status": "open"}]
    old = score_village({"_id": "x", "last_supply_at": NOW - timedelta(days=40)}, needs, now=NOW)["score"]
    new = score_village({"_id": "x", "last_supply_at": NOW - timedelta(days=1)}, needs, now=NOW)["score"]
    assert old > new


# ---- allocation ------------------------------------------------------------------
def test_allocation_respects_capacity_and_splits_across_vehicles():
    res = allocate([dem("V1", "food", 100, 80)], INV, [veh(1, 500), veh(2, 500)], XY, leg_ok, depot_xy=(25.0, 91.0))
    delivered = sum(l["quantity"] for v in res["vehicles"] for l in v["loads"])
    assert delivered == 100 and len(res["vehicles"]) == 2
    assert all(v["load_kg"] <= v["capacity_kg"] for v in res["vehicles"])


def test_allocation_partial_when_capacity_short_not_nothing():
    res = allocate([dem("V1", "food", 100, 80)], INV, [veh(1, 300)], XY, leg_ok, depot_xy=(25.0, 91.0))
    delivered = sum(l["quantity"] for v in res["vehicles"] for l in v["loads"])
    assert delivered == 30  # 300 kg / 10 kg
    assert res["unmet"] and res["unmet"][0]["unmet"] == 70 and res["unmet"][0]["reasons"]


def test_allocation_higher_priority_served_first_when_stock_short():
    inv = [{"cargo_type": "food", "available_quantity": 40, "unit_weight_kg": 10}]
    res = allocate([dem("V1", "food", 40, 20), dem("V2", "food", 40, 90)], inv, [veh(1, 5000)], XY, leg_ok, depot_xy=(25.0, 91.0))
    got = {l["village_id"]: l["quantity"] for v in res["vehicles"] for l in v["loads"]}
    assert got == {"V2": 40}
    assert {u["village_id"] for u in res["unmet"]} == {"V1"}


def test_allocation_reports_stock_and_penalty():
    res = allocate([dem("V1", "food", 10, 50)], INV, [veh(1, 5000)], XY, leg_ok, depot_xy=(25.0, 91.0))
    assert res["fulfilment_pct"] == 100.0 and res["unmet_penalty"] == 0
    assert res["stock_remaining"]["food"] == 90


def test_allocation_cargo_compatibility():
    inv = INV + [{"cargo_type": "fuel", "available_quantity": 10, "unit_weight_kg": 10}]
    res = allocate([dem("V1", "food", 5, 50), dem("V1", "fuel", 5, 40)], inv, [veh(1, 5000)], XY, leg_ok, depot_xy=(25.0, 91.0))
    loaded = {l["cargo_type"] for v in res["vehicles"] for l in v["loads"]}
    assert loaded == {"food"}  # fuel must not share with food and there is no second vehicle
    assert any(u["cargo_type"] == "fuel" for u in res["unmet"])


def test_allocation_cold_chain_requires_cold_vehicle():
    inv = [{"cargo_type": "vaccine", "available_quantity": 5, "unit_weight_kg": 1, "cold_chain_required": True}]
    res = allocate([dem("V1", "vaccine", 5, 90, 5)], inv, [veh(1, 100)], XY, leg_ok, depot_xy=(25.0, 91.0))
    assert not res["vehicles"] and res["unmet"]
    res2 = allocate([dem("V1", "vaccine", 5, 90, 5)], inv, [veh(1, 100, cold_chain=True)], XY, leg_ok, depot_xy=(25.0, 91.0))
    assert res2["vehicles"]


def test_allocation_vehicle_restricted_road_not_assigned():
    def leg(v, a, b):
        return {"feasible": False, "reason": "road gradient too steep"} if v["vehicle_type"] == "truck" else {"feasible": True, "km": 10}
    res = allocate([dem("V1", "food", 10, 50)], INV, [veh(1, 5000, "truck"), veh(2, 500, "pickup_4x4")], XY, leg, depot_xy=(25.0, 91.0))
    assert [v["vehicle_code"] for v in res["vehicles"]] == ["V2"]


def test_allocation_range_limit():
    short = veh(1, 5000, range_km_full=30, energy_level_pct=100)  # usable ~ 30/1.25*0.8 = 19 km < 20 km tour
    res = allocate([dem("V1", "food", 10, 50)], INV, [short], XY, leg_ok, depot_xy=(25.0, 91.0))
    assert not res["vehicles"] and "range" in res["unmet"][0]["reasons"][0] or res["unmet"]


def test_allocation_unknown_range_not_assumed_feasible():
    v = veh(1, 5000)
    v["range_km_full"] = None
    res = allocate([dem("V1", "food", 10, 50)], INV, [v], XY, leg_ok, depot_xy=(25.0, 91.0))
    assert not res["vehicles"]


def test_allocation_empty_inputs():
    res = allocate([], [], [], {}, leg_ok)
    assert res["vehicles"] == [] and res["fulfilment_pct"] is None


# ---- vehicle suitability / fuel ---------------------------------------------------
def test_vehicle_suitability_capacity_and_status():
    ok = assess_vehicle_suitability(veh(1, 500), 300)
    assert ok["suitable"]
    assert not assess_vehicle_suitability(veh(1, 200), 300)["suitable"]
    assert not assess_vehicle_suitability({**veh(1), "status": "maintenance"}, 10)["suitable"]
    assert not assess_vehicle_suitability(veh(1), 10, need_cold_chain=True)["suitable"]


def test_range_unknown_gives_unknown_not_true():
    v = veh(1)
    v["energy_level_pct"] = None
    out = check_range_feasibility(v, 50)
    assert out["feasible"] is None and out["status"] == "unknown"


def test_range_feasible_and_insufficient():
    assert check_range_feasibility(veh(1), 100, 100)["feasible"] is True
    bad = check_range_feasibility(veh(1, range_km_full=100, energy_level_pct=50), 80, 80)
    assert bad["feasible"] is False and bad["shortfall_km"] > 0


def test_mapped_station_not_relied_on():
    fac = [{"_id": "f1", "provenance": "mapped", "kind": "fuel"}]
    v = veh(1, range_km_full=100, energy_level_pct=50)
    out = check_range_feasibility(v, 80, 0, facilities_en_route=fac, now=NOW)
    assert out["feasible"] is False and out["unverified_candidate_facilities"] == ["f1"] and out["relied_on_facilities"] == []


def test_verified_recent_facility_counts_but_old_does_not():
    fresh = {"_id": "f", "provenance": "verified", "availability": {"status": "available", "verified_at": NOW - timedelta(hours=2)}}
    old = {"_id": "g", "provenance": "verified", "availability": {"status": "available", "verified_at": NOW - timedelta(hours=100)}}
    assert facility_reliability(fresh, NOW) == "verified_available"
    assert facility_reliability(old, NOW) == "unknown"
    v = veh(1, range_km_full=100, energy_level_pct=50)
    out = check_range_feasibility(v, 60, 0, facilities_en_route=[fresh], now=NOW)
    assert out["feasible"] is True and out["status"] == "feasible_with_verified_refuel"


def test_usable_range_has_reserve_and_terrain_penalty():
    plain = usable_range_km(veh(1), "plain_valley")["usable_km"]
    steep = usable_range_km(veh(1), "steep_mountain")["usable_km"]
    assert plain == 400.0 and steep < plain


# ---- multimodal / delivery / replan ------------------------------------------------
def test_multimodal_never_certifies_air_or_trek():
    out = assess_modes(200, 5, None, last_mile_km=8, terrain_class="steep_mountain", porters_available=None)
    modes = {o["mode"]: o for o in out["options"]}
    assert modes["road"]["feasible"] is False
    assert modes["road_plus_porter"]["feasible"] is False  # porter availability unknown
    assert modes["air_support_candidate"]["candidate"] is True and modes["air_support_candidate"]["feasible"] is None
    assert "NOT certified" in out["disclaimer"]


def test_multimodal_prefers_road_when_feasible():
    out = assess_modes(50, 3, {"found": True, "time_h": 2, "risk_level": "low-to-moderate", "warnings": []}, None)
    assert out["suggested"] == "road"


def test_delivery_feasibility():
    r = {"found": True, "time_h": 6, "warnings": ["w"]}
    assert not delivery_feasibility(r, veh(1), 10, deadline_h=3)["feasible"]
    assert delivery_feasibility(r, veh(1), 10, deadline_h=10)["feasible"]
    assert not delivery_feasibility(None, veh(1), 10)["feasible"]


def test_replan_after_vehicle_route_blocked():
    demands = lambda: [dem("V1", "food", 10, 80), dem("V2", "food", 10, 60)]
    prev = allocate(demands(), INV, [veh(1, 5000, "truck")], XY, leg_ok, depot_xy=(25.0, 91.0))
    assert prev["vehicles"][0]["vehicle_code"] == "V1"

    def leg_after(v, a, b):  # truck can no longer pass after disruption; pickup can
        return {"feasible": False, "reason": "closed"} if v["vehicle_type"] == "truck" else {"feasible": True, "km": 15}
    out = replan({"allocation": prev}, demands, INV, [veh(1, 5000, "truck"), veh(2, 5000, "pickup_4x4")], XY, leg_after, (25.0, 91.0),
                 affected_legs=[{"vehicle_id": "v1", "leg": "V1", "affected_segments": ["s9"]}])
    codes = [v["vehicle_code"] for v in out["allocation"]["vehicles"]]
    assert codes == ["V2"] and out["allocation"]["fulfilment_pct"] == 100.0
    kinds = {c["type"] for c in out["changes"]}
    assert {"vehicle_added", "vehicle_released", "disruption"} <= kinds


def test_replan_excludes_already_delivered():
    demands = lambda: [dem("V1", "food", 10, 80)]
    out = replan({"allocation": {"vehicles": []}}, demands, INV, [veh(1, 5000)], XY, leg_ok, (25.0, 91.0), [],
                 delivered_loads=[{"village_id": "V1", "cargo_type": "food", "quantity": 10}])
    assert out["allocation"]["vehicles"] == [] and not out["had_unmet"]

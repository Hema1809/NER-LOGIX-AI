from app.routing.engine import CostConfig, alternatives, plan_routes, search, summarise_route
from app.routing.graph import RoadGraph
from conftest import grid_segments, seg


def test_shortest_uses_direct_south_road(graph):
    r = search(graph, "A", "C", "shortest")
    assert r.found and r.nodes == ["A", "B", "C"]


def test_astar_matches_dijkstra_cost(graph):
    d = search(graph, "A", "C", "risk", algorithm="dijkstra")
    a = search(graph, "A", "C", "risk", algorithm="astar")
    assert abs(d.cost - a.cost) < 1e-6 and d.nodes == a.nodes


def test_closed_edge_is_avoided_and_detour_used():
    segs = grid_segments()
    segs[1]["status"] = "closed"  # B-C closed (verified)
    g = RoadGraph.from_segments(segs)
    r = search(g, "A", "C", "risk")
    assert r.found and r.nodes == ["A", "D", "E", "C"]


def test_no_route_when_all_paths_closed():
    segs = grid_segments()
    segs[1]["status"] = "closed"
    segs[4]["status"] = "closed"
    g = RoadGraph.from_segments(segs)
    r = search(g, "A", "C", "risk")
    assert not r.found
    s = summarise_route(g, r)
    assert s["found"] is False and "disclaimer" in s


def test_weather_risk_shifts_choice_to_longer_safer_route():
    segs = grid_segments()
    segs[0]["weather_risk"] = 1.0
    segs[1]["weather_risk"] = 1.0
    segs[1]["predicted_risk"] = 0.9
    for s in (segs[2], segs[3], segs[4]):
        s["weather_risk"] = 0.0
    g = RoadGraph.from_segments(segs)
    short = search(g, "A", "C", "shortest")
    risk = search(g, "A", "C", "risk", CostConfig(w_weather=3.0, w_predicted=3.0))
    assert short.nodes == ["A", "B", "C"]
    assert risk.nodes == ["A", "D", "E", "C"]


def test_unverified_reports_penalise_but_do_not_close():
    segs = grid_segments()
    segs[1]["unverified_report_count"] = 3
    g = RoadGraph.from_segments(segs)
    r = search(g, "A", "C", "shortest")
    assert r.found  # still passable in shortest mode
    s = summarise_route(g, r)
    assert any("unverified" in w for w in s["warnings"])


def test_unknown_status_gives_warning_not_safe_claim(graph):
    segs = grid_segments()
    segs[0]["status"] = "unknown"
    g = RoadGraph.from_segments(segs)
    s = summarise_route(g, search(g, "A", "C", "risk"))
    assert s["found"]
    # Route may or may not use the unknown edge, but disclaimer must always be there
    assert "does not guarantee safety" in s["disclaimer"]


def test_vehicle_restriction_blocks_steep_road():
    segs = grid_segments()
    segs[1]["gradient_pct"] = 25.0  # too steep for a truck (12 %)
    g = RoadGraph.from_segments(segs)
    truck = {"vehicle_type": "truck"}
    r = search(g, "A", "C", "risk", vehicle=truck)
    assert r.found and r.nodes == ["A", "D", "E", "C"]
    pickup = {"vehicle_type": "pickup_4x4"}
    r2 = search(g, "A", "C", "shortest", vehicle=pickup)
    assert r2.nodes == ["A", "B", "C"]


def test_vehicle_weight_limit_restriction():
    segs = grid_segments()
    segs[0]["restrictions"] = {"max_weight_t": 5}
    g = RoadGraph.from_segments(segs)
    heavy = {"vehicle_type": "mini_truck", "gross_weight_t": 8}
    r = search(g, "A", "C", "shortest", vehicle=heavy)
    assert r.nodes == ["A", "D", "E", "C"]


def test_alternatives_are_distinct(graph):
    alts = alternatives(graph, "A", "C", k=3, max_cost_ratio=5.0)
    assert len(alts) == 2
    assert alts[0].nodes != alts[1].nodes


def test_alternatives_reject_absurd_detours_by_default(graph):
    # northern detour costs ~3.2x the direct road, above the default 2.5x cap
    alts = alternatives(graph, "A", "C", k=3)
    assert len(alts) == 1 and alts[0].nodes == ["A", "B", "C"]


def test_plan_routes_explains_and_warns(graph):
    out = plan_routes(graph, (25.0, 91.0), (25.0, 91.02))
    assert out["found"] and out["recommended"] == "risk_aware"
    assert out["explanation"] and out["disclaimer"]
    assert out["routes"]["shortest"]["distance_km"] > 0


def test_plan_routes_far_from_network():
    g = RoadGraph.from_segments(grid_segments())
    out = plan_routes(g, (10.0, 80.0), (25.0, 91.02))
    assert out["found"] is False


def test_open_components_shows_fragmentation():
    segs = grid_segments()
    segs[1]["status"] = "closed"
    segs[4]["status"] = "closed"
    g = RoadGraph.from_segments(segs)
    assert len(g.components()) == 1
    assert len(g.open_components()) == 2

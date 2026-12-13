"""Risk-aware routing (ALGORITHMS 8, 9, 10).

Edge cost (seconds-equivalent):
    cost = travel_time_s * (1 + sum_i w_i * risk_i) + unknown_status_penalty_s
with risk_i in [0,1]: weather, verified-incident (restricted), unverified reports, ML-predicted, terrain,
data-uncertainty (unknown status / stale weather).  `closed` edges are impassable (verified closure).
`mode='shortest'` uses length only, `mode='fastest'` uses time only, `mode='risk'` uses the cost above.

A* uses haversine / V_MAX as heuristic. Since every cost >= travel_time >= length / V_MAX it is admissible
and consistent, so A* returns the same optimum as Dijkstra (verified in tests).

NOTHING here guarantees a route is safe: the output always carries warnings and a disclaimer."""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

from app.gis.geo import haversine_km
from app.logistics.vehicles import vehicle_can_use_edge, vehicle_rules
from app.routing.graph import Edge, RoadGraph

DEFAULT_SPEED_KMH = {"motorway": 60, "trunk": 50, "primary": 40, "secondary": 32, "tertiary": 26,
                     "unclassified": 20, "residential": 20, "service": 15, "track": 10, "path": 4}
V_MAX_MS = 60 / 3.6  # fastest speed ever used (m/s); admissibility bound for A*

DISCLAIMER = ("Route is a decision-support estimate from mapped data. It does not guarantee safety or passability; "
              "confirm current conditions with local authorities/drivers before dispatch.")


@dataclass
class CostConfig:
    w_weather: float = 1.2
    w_incident: float = 2.0       # edges with VERIFIED incident but status 'restricted'
    w_unverified: float = 0.6     # per-report ramp, capped at 1.0 risk
    w_predicted: float = 1.0
    w_terrain: float = 0.5
    w_uncertainty: float = 0.4
    unknown_status_penalty_s: float = 30.0
    restricted_speed_factor: float = 0.5
    rain_speed_factor_at_full_risk: float = 0.6  # weather risk 1.0 slows travel to 60 %
    avoid_unknown: bool = False


@dataclass
class RouteResult:
    found: bool
    mode: str
    algorithm: str
    nodes: list = field(default_factory=list)
    edges: list = field(default_factory=list)
    distance_km: float = 0.0
    time_h: float = 0.0
    cost: float = 0.0
    reason: str | None = None


def edge_speed_kmh(e: Edge, cfg: CostConfig, vehicle: dict | None) -> float:
    v = e.maxspeed_kmh or DEFAULT_SPEED_KMH.get(e.road_class.replace("_link", ""), 20)
    v = min(v, 60)
    if e.status == "restricted":
        v *= cfg.restricted_speed_factor
    if e.weather_risk:
        v *= 1 - (1 - cfg.rain_speed_factor_at_full_risk) * min(1.0, e.weather_risk)
    if vehicle:
        v *= vehicle_rules(vehicle).get("speed_factor", 1.0)
    return max(v, 1.0)


def edge_risk_components(e: Edge, cfg: CostConfig) -> dict:
    unverified = min(1.0, e.unverified_report_count * cfg.w_unverified * 0.5) if e.unverified_report_count else 0.0
    unc = 0.0
    if e.status == "unknown":
        unc += 0.5
    if e.weather_stale:
        unc += 0.3
    if e.weather_risk is None:
        unc += 0.2  # weather exposure unknown for this segment
    return {
        "weather": e.weather_risk or 0.0,
        "incident": 1.0 if (e.status == "restricted" or e.verified_incident_ids) else 0.0,
        "unverified": unverified,
        "predicted": e.predicted_risk or 0.0,
        "terrain": e.terrain_vulnerability or 0.0,
        "uncertainty": min(1.0, unc),
    }


def edge_cost(e: Edge, mode: str, cfg: CostConfig, vehicle: dict | None, penalties: dict | None = None) -> float | None:
    """Return cost or None if impassable."""
    if e.status == "closed":
        return None
    if vehicle:
        ok, _, _ = vehicle_can_use_edge(vehicle, e)
        if not ok:
            return None
    if cfg.avoid_unknown and e.status == "unknown":
        return None
    pen = (penalties or {}).get(e.seg_id, 1.0)
    if mode == "shortest":
        return e.length_m * pen
    t = e.length_m / (edge_speed_kmh(e, cfg, vehicle) / 3.6)
    if mode == "fastest":
        return t * pen
    r = edge_risk_components(e, cfg)
    mult = 1 + (cfg.w_weather * r["weather"] + cfg.w_incident * r["incident"] + cfg.w_unverified * r["unverified"]
                + cfg.w_predicted * r["predicted"] + cfg.w_terrain * r["terrain"] + cfg.w_uncertainty * r["uncertainty"])
    extra = cfg.unknown_status_penalty_s if e.status == "unknown" else 0.0
    return (t * mult + extra) * pen


def _heuristic(g: RoadGraph, n: str, goal: str, mode: str) -> float:
    (a, b), (c, d) = g.nodes[n], g.nodes[goal]
    km = haversine_km(a, b, c, d)
    return km * 1000 if mode == "shortest" else (km * 1000) / V_MAX_MS


def search(g: RoadGraph, src: str, dst: str, mode: str = "risk", cfg: CostConfig | None = None,
           vehicle: dict | None = None, algorithm: str = "dijkstra", penalties: dict | None = None) -> RouteResult:
    cfg = cfg or CostConfig()
    if src not in g.nodes or dst not in g.nodes:
        return RouteResult(False, mode, algorithm, reason="origin or destination not on road graph")
    use_astar = algorithm == "astar"
    dist = {src: 0.0}
    prev: dict[str, tuple[str, Edge]] = {}
    pq = [((_heuristic(g, src, dst, mode) if use_astar else 0.0), 0.0, src)]
    done = set()
    while pq:
        _, d, u = heapq.heappop(pq)
        if u in done:
            continue
        done.add(u)
        if u == dst:
            break
        for v, e in g.adj.get(u, ()):
            if v in done:
                continue
            c = edge_cost(e, mode, cfg, vehicle, penalties)
            if c is None:
                continue
            nd = d + c
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = (u, e)
                heapq.heappush(pq, (nd + (_heuristic(g, v, dst, mode) if use_astar else 0.0), nd, v))
    if dst not in done:
        return RouteResult(False, mode, algorithm, reason="no passable route (closures/vehicle restrictions/disconnected network)")
    nodes, edges, cur = [dst], [], dst
    while cur != src:
        p, e = prev[cur]
        edges.append(e)
        nodes.append(p)
        cur = p
    nodes.reverse()
    edges.reverse()
    dist_km = sum(e.length_m for e in edges) / 1000
    time_h = sum(e.length_m / (edge_speed_kmh(e, cfg, vehicle) / 3.6) for e in edges) / 3600
    return RouteResult(True, mode, algorithm, nodes, edges, dist_km, time_h, dist[dst])


def summarise_route(g: RoadGraph, r: RouteResult, cfg: CostConfig | None = None, vehicle: dict | None = None) -> dict:
    cfg = cfg or CostConfig()
    if not r.found:
        return {"found": False, "mode": r.mode, "reason": r.reason, "blocked_for_vehicle": bool(vehicle), "warnings": [r.reason or "no route"], "disclaimer": DISCLAIMER}
    comps = [edge_risk_components(e, cfg) for e in r.edges]
    L = [e.length_m for e in r.edges]
    tot = sum(L) or 1.0

    def wavg(key):
        return sum(c[key] * l for c, l in zip(comps, L)) / tot

    warnings, uncertain = [], 0
    n_unknown = sum(1 for e in r.edges if e.status == "unknown")
    n_restricted = sum(1 for e in r.edges if e.status == "restricted")
    n_unver = sum(1 for e in r.edges if e.unverified_report_count)
    n_stale = sum(1 for e in r.edges if e.weather_stale)
    n_noweather = sum(1 for e in r.edges if e.weather_risk is None)
    if n_unknown:
        warnings.append(f"{n_unknown} of {len(r.edges)} segments have unknown accessibility status (mapped, not verified passable).")
    if n_restricted:
        warnings.append(f"{n_restricted} segments are RESTRICTED (verified partial disruption).")
    if n_unver:
        warnings.append(f"{n_unver} segments have unverified field reports nearby.")
    if n_stale:
        warnings.append(f"Weather data is STALE for {n_stale} segments.")
    if n_noweather:
        warnings.append(f"Weather exposure unavailable for {n_noweather} segments (not assumed safe).")
    if vehicle:
        for e in r.edges:
            ok, _, unc = vehicle_can_use_edge(vehicle, e)
            uncertain += 1 if unc else 0
        if uncertain:
            warnings.append(f"{uncertain} segments lack surface/gradient data for vehicle-suitability check.")
    mean_risk = min(1.0, wavg("weather") * 0.3 + wavg("incident") * 0.3 + wavg("unverified") * 0.1 + wavg("predicted") * 0.2 + wavg("terrain") * 0.1)
    level = "high" if mean_risk >= 0.5 else "moderate" if mean_risk >= 0.25 else "low-to-moderate"
    return {
        "found": True, "mode": r.mode, "algorithm": r.algorithm,
        "distance_km": round(r.distance_km, 2), "time_h": round(r.time_h, 2), "cost": round(r.cost, 1),
        "segments": len(r.edges), "mean_risk": round(mean_risk, 3), "risk_level": level,
        "risk_components": {k: round(wavg(k), 3) for k in ("weather", "incident", "unverified", "predicted", "terrain", "uncertainty")},
        "restricted_segments": n_restricted, "unknown_segments": n_unknown, "uncertain_edges": uncertain,
        "segment_ids": [e.seg_id for e in r.edges],
        "coordinates": [list(g.nodes[n]) for n in r.nodes],
        "road_classes": sorted({e.road_class for e in r.edges}),
        "warnings": warnings, "disclaimer": DISCLAIMER,
    }


def alternatives(g: RoadGraph, src: str, dst: str, k: int = 3, cfg: CostConfig | None = None, vehicle: dict | None = None,
                 mode: str = "risk", penalty: float = 2.0, max_overlap: float = 0.85, max_cost_ratio: float = 2.5) -> list[RouteResult]:
    """Penalty method: repeatedly find the best route, then multiply the cost of its edges so the next
    search prefers different roads. Keep routes that are distinct (edge overlap < max_overlap, by length)
    and not absurdly worse than the best (cost computed WITHOUT penalties)."""
    cfg = cfg or CostConfig()
    penalties: dict = {}
    out: list[RouteResult] = []
    best_cost = None
    for _ in range(k * 3):
        r = search(g, src, dst, mode, cfg, vehicle, "dijkstra", penalties)
        if not r.found:
            break
        true_cost = sum(edge_cost(e, mode, cfg, vehicle) or 0 for e in r.edges)
        r.cost = true_cost
        if best_cost is None:
            best_cost = true_cost
        ids = {e.seg_id: e.length_m for e in r.edges}
        distinct = True
        for o in out:
            oids = {e.seg_id: e.length_m for e in o.edges}
            shared = sum(l for s, l in ids.items() if s in oids)
            if shared / max(1.0, min(sum(ids.values()), sum(oids.values()))) >= max_overlap:
                distinct = False
                break
        if distinct and true_cost <= best_cost * max_cost_ratio:
            out.append(r)
        for e in r.edges:
            penalties[e.seg_id] = penalties.get(e.seg_id, 1.0) * penalty
        if len(out) >= k:
            break
    return out


def plan_routes(g: RoadGraph, src_xy: tuple, dst_xy: tuple, vehicle: dict | None = None, cfg: CostConfig | None = None,
                k_alternatives: int = 3, algorithm: str = "dijkstra") -> dict:
    """High-level: snap endpoints, compute shortest, fastest, risk-aware and alternatives; explain the choice."""
    cfg = cfg or CostConfig()
    s, sd = g.nearest_node(*src_xy)
    d, dd = g.nearest_node(*dst_xy)
    if s is None or d is None:
        return {"found": False, "reason": "origin or destination is not within 25 km of the loaded road network", "disclaimer": DISCLAIMER}
    shortest = search(g, s, d, "shortest", cfg, vehicle, algorithm)
    fastest = search(g, s, d, "fastest", cfg, vehicle, algorithm)
    risk = search(g, s, d, "risk", cfg, vehicle, algorithm)
    alts = alternatives(g, s, d, k_alternatives, cfg, vehicle)
    S = {"shortest": summarise_route(g, shortest, cfg, vehicle), "fastest": summarise_route(g, fastest, cfg, vehicle),
         "risk_aware": summarise_route(g, risk, cfg, vehicle)}
    alt_sum = [summarise_route(g, a, cfg, vehicle) for a in alts]
    for i, a in enumerate(alt_sum):
        a["label"] = f"alternative {i + 1}"
    explanation = []
    if not risk.found:
        explanation.append("No passable route exists given verified closures and vehicle restrictions.")
    else:
        explanation.append(f"Recommended route minimises a risk-weighted cost (time x (1 + weighted risks)) - {S['risk_aware']['distance_km']} km, ~{S['risk_aware']['time_h']} h.")
        if shortest.found and [e.seg_id for e in shortest.edges] != [e.seg_id for e in risk.edges]:
            ds = S["risk_aware"]["distance_km"] - S["shortest"]["distance_km"]
            explanation.append(f"It differs from the shortest route: {ds:+.1f} km, risk {S['shortest']['mean_risk']} -> {S['risk_aware']['mean_risk']}.")
        else:
            explanation.append("It coincides with the shortest route (no lower-risk detour was available).")
        for w in S["risk_aware"].get("warnings", []):
            explanation.append("Caution: " + w)
    return {"found": risk.found or shortest.found or fastest.found, "snap": {"origin_node": s, "origin_snap_km": round(sd, 2), "destination_node": d, "destination_snap_km": round(dd, 2)},
            "routes": S, "alternatives": alt_sum, "explanation": explanation, "recommended": "risk_aware" if risk.found else None,
            "cost_config": cfg.__dict__, "disclaimer": DISCLAIMER}

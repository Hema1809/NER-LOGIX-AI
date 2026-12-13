"""Vehicle model, road-usability rules and suitability assessment (ALGORITHM 11).

Restrictions are *known* ones stored on the vehicle record. Unknown road properties (e.g. surface not
mapped) are treated cautiously: they produce warnings, and are only excluded when the vehicle rule is strict."""
from __future__ import annotations

VEHICLE_TYPES = {
    # type: default (min road classes allowed rank, max gradient %, requires paved?, ground clearance class)
    "truck": {"max_gradient_pct": 12, "needs_paved": True, "min_class": "tertiary", "speed_factor": 0.8},
    "mini_truck": {"max_gradient_pct": 16, "needs_paved": False, "min_class": "unclassified", "speed_factor": 0.9},
    "pickup_4x4": {"max_gradient_pct": 30, "needs_paved": False, "min_class": "track", "speed_factor": 1.0},
    "van": {"max_gradient_pct": 14, "needs_paved": True, "min_class": "unclassified", "speed_factor": 1.0},
    "ambulance_4x4": {"max_gradient_pct": 28, "needs_paved": False, "min_class": "track", "speed_factor": 1.1},
    "motorcycle": {"max_gradient_pct": 35, "needs_paved": False, "min_class": "track", "speed_factor": 1.0},
    "ev_van": {"max_gradient_pct": 14, "needs_paved": True, "min_class": "unclassified", "speed_factor": 1.0},
    "porter": {"max_gradient_pct": 100, "needs_paved": False, "min_class": "path", "speed_factor": 0.15},
}

# road class rank: higher = better road
CLASS_RANK = {"motorway": 9, "trunk": 8, "primary": 7, "secondary": 6, "tertiary": 5, "unclassified": 4,
              "residential": 4, "service": 3, "track": 2, "path": 1}
PAVED = {"asphalt", "paved", "concrete", "paving_stones", "bitumen"}


def class_rank(c: str | None) -> int:
    return CLASS_RANK.get((c or "unclassified").replace("_link", ""), 4)


def vehicle_rules(vehicle: dict | None) -> dict:
    if not vehicle:
        return {}
    base = dict(VEHICLE_TYPES.get(vehicle.get("vehicle_type", ""), {}))
    # explicit per-vehicle restrictions override type defaults
    for k, v in (vehicle.get("road_restrictions") or {}).items():
        base[k] = v
    return base


def vehicle_can_use_edge(vehicle: dict | None, edge) -> tuple[bool, str | None, bool]:
    """Returns (allowed, reason_if_not, uncertain). `uncertain` flags unknown surface/gradient data."""
    if not vehicle:
        return True, None, False
    rules = vehicle_rules(vehicle)
    uncertain = False
    if class_rank(edge.road_class) < class_rank(rules.get("min_class", "path")):
        return False, f"road class '{edge.road_class}' below vehicle minimum '{rules.get('min_class')}'", False
    if edge.gradient_pct is not None and edge.gradient_pct > rules.get("max_gradient_pct", 100):
        return False, f"gradient {edge.gradient_pct:.0f}% exceeds vehicle limit {rules.get('max_gradient_pct')}%", False
    if edge.gradient_pct is None:
        uncertain = True
    if rules.get("needs_paved"):
        if edge.surface is None:
            uncertain = True
        elif edge.surface not in PAVED and edge.road_class in ("track", "path", "unclassified"):
            return False, f"surface '{edge.surface}' unsuitable for {vehicle.get('vehicle_type')}", False
    r = edge.restrictions or {}
    if "max_weight_t" in r and vehicle.get("gross_weight_t") and vehicle["gross_weight_t"] > r["max_weight_t"]:
        return False, f"vehicle {vehicle['gross_weight_t']} t exceeds road limit {r['max_weight_t']} t", False
    if vehicle.get("vehicle_type") in (r.get("no_vehicle_types") or []):
        return False, f"{vehicle.get('vehicle_type')} prohibited on this segment", False
    return True, None, uncertain


def assess_vehicle_suitability(vehicle: dict, cargo_weight_kg: float, route_summary: dict | None = None,
                               need_cold_chain: bool = False) -> dict:
    """Score 0..1 (higher=better) plus hard-fail reasons and warnings. Explainable."""
    reasons, warnings, fails = [], [], []
    if vehicle.get("status") not in (None, "available"):
        fails.append(f"vehicle status is '{vehicle.get('status')}'")
    if vehicle.get("availability") is False:
        fails.append("vehicle marked unavailable")
    cap = float(vehicle.get("capacity_kg") or 0)
    if cargo_weight_kg > cap:
        fails.append(f"cargo {cargo_weight_kg:.0f} kg exceeds capacity {cap:.0f} kg")
    if need_cold_chain and not vehicle.get("cold_chain"):
        fails.append("cargo needs cold chain; vehicle has none")
    score = 1.0
    if cap > 0 and cargo_weight_kg <= cap:
        util = cargo_weight_kg / cap
        reasons.append(f"capacity utilisation {util:.0%}")
        score -= 0.25 * (1 - util)  # mild preference for well-filled vehicles
    if route_summary:
        if route_summary.get("blocked_for_vehicle"):
            fails.append("no usable route for this vehicle")
        if route_summary.get("uncertain_edges", 0):
            warnings.append(f"{route_summary['uncertain_edges']} segments have unknown surface/gradient")
            score -= 0.1
        score -= 0.2 * float(route_summary.get("mean_risk", 0) or 0)
    rules = vehicle_rules(vehicle)
    reasons.append(f"type {vehicle.get('vehicle_type')} (max gradient {rules.get('max_gradient_pct', '?')}%)")
    return {"suitable": not fails, "score": round(max(0.0, score), 3) if not fails else 0.0,
            "fail_reasons": fails, "warnings": warnings, "reasons": reasons}

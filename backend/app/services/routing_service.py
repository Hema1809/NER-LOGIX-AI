"""Route planning and multimodal assessment API logic (Modules 9, 14)."""
from __future__ import annotations

from app.core.errors import ValidationFailed
from app.logistics.multimodal import assess_modes
from app.logistics.vehicles import assess_vehicle_suitability
from app.repositories import repo
from app.routing.engine import CostConfig, plan_routes, search, summarise_route
from app.services import roads


def plan_route(data: dict) -> dict:
    g = roads.get_graph()
    if not g.edges:
        raise ValidationFailed("No road network loaded. Run the OSM road ingestion script or load the demonstration scenario (Settings).")
    vehicle = repo("vehicles").get(data["vehicle_id"], required=True) if data.get("vehicle_id") else None
    cfg = CostConfig(**{k: v for k, v in (data.get("weights") or {}).items() if k in CostConfig.__dataclass_fields__})
    cfg.avoid_unknown = bool(data.get("avoid_unknown"))
    out = plan_routes(g, (data["origin_lat"], data["origin_lon"]), (data["dest_lat"], data["dest_lon"]), vehicle, cfg, int(data.get("alternatives", 3)),
                      data.get("algorithm", "dijkstra"))
    out["vehicle"] = {"id": vehicle["_id"], "code": vehicle.get("vehicle_code"), "type": vehicle.get("vehicle_type")} if vehicle else None
    out["network"] = {"segments": len(g.edges), "nodes": len(g.nodes)}
    return out


def multimodal(data: dict) -> dict:
    vehicle = repo("vehicles").get(data["vehicle_id"], required=True) if data.get("vehicle_id") else None
    road = None
    if data.get("village_id") and data.get("origin_lat") is not None:
        v = repo("villages").get(data["village_id"], required=True)
        g = roads.get_graph()
        cfg = CostConfig()
        s, _ = g.nearest_node(data["origin_lat"], data["origin_lon"])
        d, _ = g.nearest_node(v["lat"], v["lon"])
        road = summarise_route(g, search(g, s, d, "risk", cfg, vehicle), cfg, vehicle) if s and d else {"found": False, "reason": "endpoint not near mapped roads"}
    suit = assess_vehicle_suitability(vehicle, data["cargo_weight_kg"], road if road and road.get("found") else None) if vehicle else None
    out = assess_modes(data["cargo_weight_kg"], data["urgency"], road, data.get("last_mile_km"), data.get("terrain_class", "unknown"), data.get("porters_available"),
                       data.get("alt_modes"), suit["suitable"] if suit else None, data.get("air_support_configured", False))
    out["road_route"] = road
    out["vehicle_suitability"] = suit
    return out

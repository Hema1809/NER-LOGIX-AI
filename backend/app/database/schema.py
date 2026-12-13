"""Collection definitions: validators ($jsonSchema, moderate level) and indexes.

Used by database/init_db.py. Relationships are by string ids (e.g. incident.report_ids)."""
from __future__ import annotations

ROLES = ["admin", "operations_manager", "field_officer", "incident_verifier", "logistics_coordinator", "viewer"]
INCIDENT_STATUSES = [
    "PREDICTED", "REPORTED", "UNDER_REVIEW", "VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "CLEARED",
    "ARCHIVED", "REJECTED", "DUPLICATE", "UNVERIFIED", "REOPENED",
]

GEO = "2dsphere"

# name -> dict(required=[...], enums={field: [...]}, indexes=[(keys, options)])
COLLECTIONS: dict = {
    "users": dict(required=["username", "password_hash", "role", "active"], enums={"role": ROLES},
                  indexes=[([("username", 1)], {"unique": True})]),
    "sessions": dict(required=["user_id", "jti"], indexes=[([("jti", 1)], {"unique": True}), ([("user_id", 1)], {})]),
    "districts": dict(required=["name", "state"], indexes=[([("state", 1), ("name", 1)], {}), ([("location", GEO)], {})]),
    "villages": dict(required=["name", "state"], indexes=[([("location", GEO)], {}), ([("state", 1), ("district", 1)], {}), ([("name", 1)], {})]),
    "road_segments": dict(required=["geometry", "length_m", "status"],
                          enums={"status": ["open", "restricted", "closed", "unknown"]},
                          indexes=[([("geometry", GEO)], {}), ([("osm_way_id", 1)], {}), ([("status", 1)], {})]),
    "field_reports": dict(required=["report_type", "lat", "lon", "reporter_id", "review_status"],
                          indexes=[([("location", GEO)], {}), ([("created_at", -1)], {}), ([("client_id", 1)], {"unique": True, "sparse": True}), ([("review_status", 1)], {})]),
    "incidents": dict(required=["status", "incident_type", "lat", "lon"], enums={"status": INCIDENT_STATUSES},
                      indexes=[([("location", GEO)], {}), ([("status", 1)], {}), ([("created_at", -1)], {})]),
    "incident_history": dict(required=["incident_id", "to_status"], indexes=[([("incident_id", 1), ("at", 1)], {})]),
    "weather_snapshots": dict(required=["location_id", "status"], indexes=[([("location_id", 1), ("fetched_at", -1)], {}), ([("location", GEO)], {})]),
    "weather_latest": dict(required=["location_id", "status"], indexes=[([("location", GEO)], {})]),
    "historical_weather": dict(required=["location_id", "date"], indexes=[([("location_id", 1), ("date", 1)], {"unique": True})]),
    "terrain_features": dict(required=["lat", "lon"], indexes=[([("location", GEO)], {})]),
    "historical_landslides": dict(required=["lat", "lon", "source"], indexes=[([("location", GEO)], {}), ([("event_date", 1)], {}), ([("source_event_id", 1)], {"unique": True, "sparse": True})]),
    "predictions": dict(required=["lat", "lon", "kind"], indexes=[([("location", GEO)], {}), ([("created_at", -1)], {})]),
    "vehicles": dict(required=["vehicle_code", "vehicle_type", "capacity_kg"], indexes=[([("vehicle_code", 1)], {"unique": True}), ([("location", GEO)], {"sparse": True})]),
    "cargo_inventory": dict(required=["cargo_type", "available_quantity", "unit_weight_kg"], indexes=[([("cargo_type", 1)], {})]),
    "village_needs": dict(required=["village_id", "cargo_type", "quantity", "urgency"], indexes=[([("village_id", 1)], {}), ([("status", 1)], {})]),
    "delivery_plans": dict(required=["status", "version"], indexes=[([("status", 1)], {}), ([("created_at", -1)], {})]),
    "route_recommendations": dict(required=["origin", "destination"], indexes=[([("created_at", -1)], {})]),
    "allocations": dict(required=["created_at"], indexes=[([("created_at", -1)], {})]),
    "fuel_facilities": dict(required=["lat", "lon", "provenance"], indexes=[([("location", GEO)], {}), ([("osm_id", 1)], {"sparse": True})]),
    "ev_facilities": dict(required=["lat", "lon", "provenance"], indexes=[([("location", GEO)], {}), ([("osm_id", 1)], {"sparse": True})]),
    "facility_availability": dict(required=["facility_id", "status"], indexes=[([("facility_id", 1), ("reported_at", -1)], {})]),
    "hospitals": dict(required=["lat", "lon"], indexes=[([("location", GEO)], {}), ([("osm_id", 1)], {"sparse": True})]),
    "alerts": dict(required=["severity", "category", "status", "dedup_key"], enums={"severity": ["info", "warning", "high", "critical"], "status": ["open", "acknowledged", "resolved"]},
                   indexes=[([("status", 1), ("severity", 1)], {}), ([("dedup_key", 1)], {})]),
    "notifications": dict(required=["user_id"], indexes=[([("user_id", 1), ("created_at", -1)], {})]),
    "approvals": dict(required=["entity_type", "entity_id", "decision"], indexes=[([("entity_id", 1)], {})]),
    "audit_logs": dict(required=["action", "at"], indexes=[([("at", -1)], {}), ([("actor_id", 1)], {})]),
    "model_registry": dict(required=["model_id", "status"], indexes=[([("model_id", 1)], {"unique": True})]),
    "app_settings": dict(required=["key"], indexes=[([("key", 1)], {"unique": True})]),
    "data_sources": dict(required=["name"], indexes=[([("name", 1)], {"unique": True})]),
}

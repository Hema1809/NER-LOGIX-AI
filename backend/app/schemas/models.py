"""Pydantic request schemas (input validation at the API boundary; business rules are re-checked in services)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

Role = Literal["admin", "operations_manager", "field_officer", "incident_verifier", "logistics_coordinator", "viewer"]


class SetupIn(BaseModel):
    setup_token: str
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=10, max_length=128)
    full_name: Optional[str] = None


class LoginIn(BaseModel):
    username: str
    password: str


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=10, max_length=128)
    role: Role
    full_name: Optional[str] = None
    email: Optional[str] = None
    organisation: Optional[str] = None


class UserUpdateIn(BaseModel):
    role: Optional[Role] = None
    active: Optional[bool] = None
    full_name: Optional[str] = None
    new_password: Optional[str] = Field(default=None, min_length=10, max_length=128)


class PasswordChangeIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=10, max_length=128)


class ReportIn(BaseModel):
    report_type: str
    severity: str = "medium"
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    description: str = Field(min_length=5, max_length=2000)
    state: Optional[str] = None
    district: Optional[str] = None
    observed_at: Optional[datetime] = None
    gps_accuracy_m: Optional[float] = Field(default=None, ge=0)
    road_name: Optional[str] = None
    road_blocked: Optional[bool] = None
    reporter_contact: Optional[str] = None
    photos: list[str] = Field(default_factory=list, max_length=4, description="base64 / data-URL images (JPEG, PNG, WebP)")
    client_id: Optional[str] = Field(default=None, max_length=64, description="client-generated id; makes offline sync idempotent")
    submitted_offline: bool = False


class TransitionIn(BaseModel):
    to_status: str
    remarks: Optional[str] = Field(default=None, max_length=2000)
    evidence_photo_ids: list[str] = Field(default_factory=list)


class RoadAssociationIn(BaseModel):
    segment_ids: list[str] = Field(min_length=1)
    blocks_road: bool
    remarks: Optional[str] = None


class RoadStatusIn(BaseModel):
    status: Literal["open", "closed", "restricted", "unknown"]
    reason: str = Field(min_length=3)


class RoadRestrictionsIn(BaseModel):
    restrictions: dict[str, Any]


class OsmImportIn(BaseModel):
    south: float
    west: float
    north: float
    east: float


class RoutePlanIn(BaseModel):
    origin_lat: float
    origin_lon: float
    dest_lat: float
    dest_lon: float
    vehicle_id: Optional[str] = None
    algorithm: Literal["dijkstra", "astar"] = "dijkstra"
    alternatives: int = Field(default=3, ge=0, le=5)
    weights: dict[str, float] = Field(default_factory=dict, description="override CostConfig weights, e.g. w_weather")
    avoid_unknown: bool = False


class VillageIn(BaseModel):
    name: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    population: Optional[int] = Field(default=None, ge=0)
    population_source: Optional[str] = None
    has_health_facility: Optional[bool] = None
    has_alternative_access: Optional[bool] = None
    facilities: Optional[list[str]] = None
    notes: Optional[str] = None


class NeedIn(BaseModel):
    village_id: Optional[str] = None
    cargo_type: Optional[str] = None
    quantity: Optional[float] = Field(default=None, gt=0)
    urgency: Optional[int] = Field(default=None, ge=1, le=5)
    status: Optional[str] = None
    notes: Optional[str] = None
    deadline: Optional[datetime] = None


class CargoIn(BaseModel):
    cargo_type: Optional[str] = None
    label: Optional[str] = None
    available_quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = None
    unit_weight_kg: Optional[float] = Field(default=None, gt=0)
    priority: Optional[str] = None
    destination_village_id: Optional[str] = None
    delivery_deadline: Optional[datetime] = None
    storage_requirements: Optional[str] = None
    cold_chain_required: Optional[bool] = None
    divisible: Optional[bool] = None


class VehicleIn(BaseModel):
    vehicle_code: Optional[str] = None
    vehicle_type: Optional[str] = None
    capacity_kg: Optional[float] = Field(default=None, gt=0)
    gross_weight_t: Optional[float] = Field(default=None, gt=0)
    fuel_type: Optional[str] = None
    energy_level_pct: Optional[float] = Field(default=None, ge=0, le=100)
    range_km_full: Optional[float] = Field(default=None, gt=0)
    road_restrictions: Optional[dict[str, Any]] = None
    status: Optional[str] = None
    availability: Optional[bool] = None
    cold_chain: Optional[bool] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    base_name: Optional[str] = None
    notes: Optional[str] = None


class FacilityIn(BaseModel):
    kind: Literal["fuel", "ev"]
    name: Optional[str] = None
    lat: float
    lon: float
    capacity: Optional[str] = None


class FacilityAvailabilityIn(BaseModel):
    kind: Literal["fuel", "ev"]
    status: Literal["available", "unavailable", "limited"]
    note: Optional[str] = None
    verified: bool = False


class MultimodalIn(BaseModel):
    cargo_weight_kg: float = Field(gt=0)
    urgency: int = Field(ge=1, le=5)
    origin_lat: Optional[float] = None
    origin_lon: Optional[float] = None
    village_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    last_mile_km: Optional[float] = Field(default=None, ge=0)
    terrain_class: str = "unknown"
    porters_available: Optional[int] = Field(default=None, ge=0)
    alt_modes: list[dict[str, Any]] = Field(default_factory=list)
    air_support_configured: bool = False


class DepotIn(BaseModel):
    lat: float
    lon: float
    name: str = "depot"


class PlanCreateIn(BaseModel):
    village_ids: Optional[list[str]] = None
    vehicle_ids: Optional[list[str]] = None
    depot: Optional[DepotIn] = None
    note: Optional[str] = None
    cost_overrides: dict[str, float] = Field(default_factory=dict)


class ApprovalIn(BaseModel):
    approve: bool
    remarks: Optional[str] = None


class DeliveryIn(BaseModel):
    vehicle_id: str
    village_id: str
    delivered: Optional[list[dict[str, Any]]] = None
    note: Optional[str] = None


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3)


class OutcomeIn(BaseModel):
    outcome: str = Field(min_length=5)


class AlertStatusIn(BaseModel):
    status: Literal["acknowledged", "resolved", "open"]
    note: Optional[str] = None


class TrainIn(BaseModel):
    csv_path: str = Field(description="path to the dataset built by scripts/build_ml_dataset.py (server-side file)")


class SettingIn(BaseModel):
    value: Any

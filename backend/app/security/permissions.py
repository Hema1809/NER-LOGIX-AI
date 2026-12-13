"""Role -> permission matrix. Backend checks are authoritative; the frontend mirrors it only for navigation."""
from __future__ import annotations

ALL_PERMS = [
    "view", "report.create", "report.review", "incident.verify", "incident.manage",
    "road.manage", "route.plan", "village.manage", "cargo.manage", "vehicle.manage",
    "facility.manage", "plan.create", "plan.approve", "replan.run", "alert.manage",
    "ml.train", "weather.refresh", "export", "user.manage", "settings.manage", "audit.view",
]

ROLE_PERMS: dict[str, set[str]] = {
    "admin": set(ALL_PERMS),
    "operations_manager": {
        "view", "report.create", "report.review", "incident.manage", "road.manage", "route.plan", "village.manage",
        "cargo.manage", "vehicle.manage", "facility.manage", "plan.create", "plan.approve", "replan.run",
        "alert.manage", "weather.refresh", "export", "audit.view",
    },
    "field_officer": {"view", "report.create", "route.plan"},
    "incident_verifier": {"view", "report.create", "report.review", "incident.verify", "incident.manage", "road.manage", "alert.manage", "route.plan"},
    "logistics_coordinator": {
        "view", "route.plan", "village.manage", "cargo.manage", "vehicle.manage", "facility.manage",
        "plan.create", "replan.run", "export",
    },
    "viewer": {"view", "export"},
}

ROLE_LABELS = {
    "admin": "Administrator",
    "operations_manager": "Operations Manager",
    "field_officer": "Field Officer",
    "incident_verifier": "Incident Verifier",
    "logistics_coordinator": "Logistics Coordinator",
    "viewer": "Viewer / Analyst",
}


def has_perm(role: str, perm: str) -> bool:
    return perm in ROLE_PERMS.get(role, set())


def perms_for(role: str) -> list[str]:
    return sorted(ROLE_PERMS.get(role, set()))

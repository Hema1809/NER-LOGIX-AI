"""In-app alerts (Module 16). No SMS/e-mail/push is sent - `notifications` rows are in-app only."""
from __future__ import annotations

from app.core.errors import ValidationFailed
from app.repositories import repo
from app.security.audit import audit
from app.utils.helpers import utcnow

CATEGORIES = {"heavy_rainfall", "landslide_risk", "road_disruption", "critical_incident", "delivery_delay", "high_priority_village",
              "vehicle_allocation", "replanning_required", "data_quality", "system"}
SEV_ORDER = ["info", "warning", "high", "critical"]


def raise_alert(severity: str, category: str, title: str, message: str, source: str, dedup_key: str, entity: dict | None = None,
                is_simulation: bool = False) -> dict:
    """Create an alert unless an OPEN/ACKNOWLEDGED alert with the same dedup_key already exists (then refresh it)."""
    assert severity in SEV_ORDER and category in CATEGORIES, (severity, category)
    existing = repo("alerts").find_one({"dedup_key": dedup_key, "status": {"$in": ["open", "acknowledged"]}})
    if existing:
        patch = {"message": message, "last_seen_at": utcnow(), "title": title}
        if SEV_ORDER.index(severity) > SEV_ORDER.index(existing["severity"]):
            patch["severity"] = severity
        return repo("alerts").update(existing["_id"], patch, inc={"occurrences": 1})
    return repo("alerts").insert({"severity": severity, "category": category, "title": title, "message": message, "source": source,
                                  "status": "open", "dedup_key": dedup_key, "entity": entity or {}, "occurrences": 1,
                                  "last_seen_at": utcnow(), "is_simulation": is_simulation, "channel": "in_app"})


def resolve_by_key(dedup_key: str, note: str = "condition cleared") -> int:
    n = 0
    for a in repo("alerts").find({"dedup_key": dedup_key, "status": {"$in": ["open", "acknowledged"]}}):
        repo("alerts").update(a["_id"], {"status": "resolved", "resolved_at": utcnow(), "resolution_note": note})
        n += 1
    return n


def set_status(actor: dict, alert_id: str, status: str, note: str | None = None) -> dict:
    if status not in ("acknowledged", "resolved", "open"):
        raise ValidationFailed("invalid status")
    patch = {"status": status, "status_by": actor["_id"], "status_note": note}
    if status == "acknowledged":
        patch["acknowledged_at"] = utcnow()
    if status == "resolved":
        patch["resolved_at"] = utcnow()
    out = repo("alerts").update(alert_id, patch)
    audit(actor, f"alert.{status}", "alert", alert_id, {"note": note})
    return out


def list_alerts(status: str | None = None, severity: str | None = None, limit: int = 200) -> list[dict]:
    f: dict = {}
    if status:
        f["status"] = status
    if severity:
        f["severity"] = severity
    items = repo("alerts").find(f, sort=[("created_at", -1)], limit=limit)
    return sorted(items, key=lambda a: (-SEV_ORDER.index(a["severity"]), 0 if a["status"] == "open" else 1))

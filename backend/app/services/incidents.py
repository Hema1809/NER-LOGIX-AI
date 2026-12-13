"""Incident verification and lifecycle (Module 7) + field reports (Module 6).

Key guarantees:
  * Only users with incident.verify can move an incident to
    VERIFIED / REJECTED / DUPLICATE / UNVERIFIED.
  * A reporter cannot verify an incident built from their own report.
  * Unverified and reported incidents never close roads.
  * Only human-confirmed road associations on VERIFIED+ incidents
    can affect road accessibility.
  * Every transition is recorded in incident_history and audit_logs.
"""
from __future__ import annotations

import base64
from pathlib import Path

from app.algorithms.severity import assess_incident_severity
from app.config import get_settings
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.gis.geo import haversine_km, in_ne_bbox, NE_STATES
from app.repositories import geo_near_filter, repo
from app.security.audit import audit
from app.security.permissions import has_perm
from app.services import alerts
from app.utils.helpers import new_id, utcnow, with_location

REPORT_TYPES = [
    "landslide", "flood", "road_blockage", "road_damage",
    "heavy_rainfall", "accessibility_problem", "infrastructure_damage"
]
SEVERITIES = ["low", "medium", "high", "critical"]

TRANSITIONS: dict[str, set] = {
    "PREDICTED": {"UNDER_REVIEW", "REJECTED", "ARCHIVED"},
    "REPORTED": {"UNDER_REVIEW", "REJECTED", "DUPLICATE", "UNVERIFIED"},
    "UNDER_REVIEW": {"VERIFIED", "REJECTED", "DUPLICATE", "UNVERIFIED"},
    "UNVERIFIED": {"UNDER_REVIEW", "REJECTED", "ARCHIVED"},

    # Correction path added:
    # An incorrectly verified incident can be reclassified as UNVERIFIED.
    "VERIFIED": {"UNVERIFIED", "ACTIVE", "PARTIALLY_OPEN", "CLEARED"},

    "ACTIVE": {"PARTIALLY_OPEN", "CLEARED"},
    "PARTIALLY_OPEN": {"ACTIVE", "CLEARED"},
    "CLEARED": {"ARCHIVED", "REOPENED"},
    "REOPENED": {"ACTIVE", "PARTIALLY_OPEN", "CLEARED"},
    "REJECTED": {"UNDER_REVIEW", "ARCHIVED"},
    "DUPLICATE": {"UNDER_REVIEW", "ARCHIVED"},
    "ARCHIVED": set(),
}

VERIFY_TARGETS = {
    "VERIFIED", "REJECTED", "DUPLICATE", "UNVERIFIED"
}

OPERATIONAL_TARGETS = {
    "ACTIVE", "PARTIALLY_OPEN", "CLEARED", "ARCHIVED", "REOPENED"
}

REMARK_REQUIRED = {
    "VERIFIED", "REJECTED", "DUPLICATE",
    "UNVERIFIED", "CLEARED", "REOPENED"
}

ROAD_AFFECTING = {
    "VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED"
}

DUP_RADIUS_KM, DUP_WINDOW_H = 0.3, 6


# ------------------------------- photos -----------------------------------

def _sniff(b: bytes) -> str | None:
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    return None


def save_photos(photos_b64: list[str]) -> list[dict]:
    s = get_settings()
    out = []

    for p in (photos_b64 or [])[:4]:
        raw = base64.b64decode(p.split(",", 1)[-1], validate=False)

        if len(raw) > s.max_upload_bytes:
            raise ValidationFailed(
                f"photo larger than {s.max_upload_bytes} bytes"
            )

        ext = _sniff(raw)

        if not ext:
            raise ValidationFailed(
                "photo must be a JPEG, PNG or WebP image"
            )

        pid = new_id()
        Path(s.upload_dir).mkdir(parents=True, exist_ok=True)
        (Path(s.upload_dir) / f"{pid}.{ext}").write_bytes(raw)

        out.append({
            "photo_id": pid,
            "ext": ext,
            "bytes": len(raw)
        })

    return out


# ------------------------------- reports ----------------------------------

def create_report(user: dict, data: dict, is_simulation: bool = False) -> dict:
    """Create a field report and link/create an incident."""

    cid = data.get("client_id")

    if cid:
        ex = repo("field_reports").find_one({"client_id": cid})

        if ex:
            inc = repo("incidents").find_one({"report_ids": ex["_id"]})
            return {
                "report": ex,
                "incident": inc,
                "duplicate_of_client_id": True
            }

    t = data.get("report_type")
    sev = data.get("severity", "medium")

    if t not in REPORT_TYPES:
        raise ValidationFailed(
            f"report_type must be one of {REPORT_TYPES}"
        )

    if sev not in SEVERITIES:
        raise ValidationFailed(
            f"severity must be one of {SEVERITIES}"
        )

    lat, lon = data.get("lat"), data.get("lon")

    if (
        lat is None
        or lon is None
        or not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180)
    ):
        raise ValidationFailed(
            "valid GPS coordinates (lat, lon) are required"
        )

    if not in_ne_bbox(float(lat), float(lon)):
        raise ValidationFailed(
            "coordinates fall outside the North Eastern Region coverage area"
        )

    if data.get("state") and data["state"] not in NE_STATES:
        raise ValidationFailed(
            f"state must be one of {NE_STATES}"
        )

    desc = (data.get("description") or "").strip()

    if len(desc) < 5:
        raise ValidationFailed(
            "description (min 5 characters) is required"
        )

    lat, lon = float(lat), float(lon)
    photos = save_photos(data.get("photos") or [])
    observed = data.get("observed_at") or utcnow()
    now = utcnow()

    # Duplicate detection: flag possible duplicates, never auto-reject.
    dups = []

    for r in repo("field_reports").find(
        geo_near_filter(lat, lon, DUP_RADIUS_KM),
        limit=200
    ):
        if (
            r.get("report_type") == t
            and haversine_km(lat, lon, r["lat"], r["lon"]) <= DUP_RADIUS_KM
            and r.get("review_status") not in ("rejected",)
        ):
            age = (
                (now - r["created_at"]).total_seconds() / 3600
                if r.get("created_at")
                else 1e9
            )

            if age <= DUP_WINDOW_H:
                dups.append(r["_id"])

    doc = with_location({
        "report_type": t,
        "severity": sev,
        "description": desc,
        "state": data.get("state"),
        "district": data.get("district"),
        "observed_at": observed,
        "reporter_id": user["_id"],
        "reporter_name": user.get("full_name") or user["username"],
        "reporter_contact": data.get("reporter_contact"),
        "gps_accuracy_m": data.get("gps_accuracy_m"),
        "road_name": data.get("road_name"),
        "road_blocked": data.get("road_blocked"),
        "photos": photos,
        "client_id": cid,
        "review_status": "pending",
        "possible_duplicate_of": dups,
        "is_simulation": bool(is_simulation),
        "submitted_offline": bool(data.get("submitted_offline")),
    }, lat, lon)

    report = repo("field_reports").insert(doc)

    audit(
        user,
        "report.create",
        "field_report",
        report["_id"],
        {"type": t, "duplicates": dups}
    )

    # Attach to a nearby open incident of the same type.
    inc = None

    for i in repo("incidents").find(
        geo_near_filter(lat, lon, DUP_RADIUS_KM),
        limit=200
    ):
        if (
            i.get("incident_type") == t
            and i["status"] in (
                "REPORTED", "UNDER_REVIEW", "VERIFIED",
                "ACTIVE", "PARTIALLY_OPEN", "REOPENED", "UNVERIFIED"
            )
            and haversine_km(lat, lon, i["lat"], i["lon"]) <= DUP_RADIUS_KM
        ):
            inc = repo("incidents").update(
                i["_id"],
                {"report_count": len(i.get("report_ids", [])) + 1},
                push={"report_ids": report["_id"]}
            )
            break

    if inc is None:
        inc = _create_incident_from_report(user, report)

    repo("field_reports").update(
        report["_id"],
        {"incident_id": inc["_id"]}
    )

    return {
        "report": repo("field_reports").get(report["_id"]),
        "incident": inc,
        "possible_duplicates": dups
    }


def _weather_level_near(lat: float, lon: float) -> str | None:
    from app.services.weather_service import nearest_weather_level

    try:
        return nearest_weather_level(lat, lon)
    except Exception:  # noqa: BLE001
        return None


def _create_incident_from_report(user: dict, report: dict) -> dict:
    sev = assess_incident_severity(
        report["report_type"],
        report["severity"],
        road_blocked=report.get("road_blocked"),
        rainfall_risk_level=_weather_level_near(
            report["lat"], report["lon"]
        )
    )

    from app.services.roads import candidate_segments_for

    assoc = candidate_segments_for(
        report["lat"],
        report["lon"],
        report["report_type"],
        report.get("gps_accuracy_m"),
        report.get("road_name")
    )

    inc = with_location({
        "status": "REPORTED",
        "incident_type": report["report_type"],
        "source": "field_report",
        "report_ids": [report["_id"]],
        "report_count": 1,
        "state": report.get("state"),
        "district": report.get("district"),
        "severity": sev["severity"],
        "severity_label": sev["label"],
        "severity_explanation": sev["explanation"],
        "road_candidates": assoc["candidates"],
        "road_association_note": assoc["note"],
        "needs_road_review": assoc["needs_human_review"],
        "road_segment_ids": [],
        "blocks_road": bool(report.get("road_blocked")),
        "description": report["description"],
        "is_simulation": report.get("is_simulation", False),
        "remarks": None,
    }, report["lat"], report["lon"])

    inc = repo("incidents").insert(inc)

    _history(
        inc["_id"],
        None,
        "REPORTED",
        user,
        "Created from field report " + report["_id"]
    )

    if inc["severity"] >= 4:
        alerts.raise_alert(
            "high" if inc["severity"] == 4 else "critical",
            "critical_incident",
            f"Severity-{inc['severity']} {report['report_type']} reported",
            (
                f"Unverified report awaiting review near "
                f"({report['lat']:.3f}, {report['lon']:.3f})."
            ),
            "field_report",
            f"incident:{inc['_id']}",
            {"incident_id": inc["_id"]},
            inc["is_simulation"]
        )

    return inc


def create_predicted_incident(
    lat: float,
    lon: float,
    incident_type: str,
    basis: dict,
    kind: str,
    is_simulation: bool = False
) -> dict:
    """Create a predicted placeholder, never a verified incident."""

    inc = with_location({
        "status": "PREDICTED",
        "incident_type": incident_type,
        "source": kind,
        "report_ids": [],
        "report_count": 0,
        "severity": None,
        "basis": basis,
        "road_segment_ids": [],
        "blocks_road": False,
        "is_simulation": is_simulation,
        "description": (
            "Predicted potential hazard (model/rule output), "
            "not an observed event."
        ),
    }, lat, lon)

    inc = repo("incidents").insert(inc)

    _history(
        inc["_id"],
        None,
        "PREDICTED",
        None,
        f"Generated by {kind}"
    )

    return inc


# ------------------------------- lifecycle --------------------------------

def _history(
    incident_id: str,
    frm: str | None,
    to: str,
    user: dict | None,
    remarks: str | None,
    extra: dict | None = None
) -> None:
    repo("incident_history").insert({
        "incident_id": incident_id,
        "from_status": frm,
        "to_status": to,
        "at": utcnow(),
        "by_id": (user or {}).get("_id"),
        "by_username": (user or {}).get("username"),
        "by_role": (user or {}).get("role"),
        "remarks": remarks,
        **(extra or {})
    })


def transition(
    user: dict,
    incident_id: str,
    to_status: str,
    remarks: str | None = None,
    evidence_photo_ids: list | None = None,
    road_segment_ids: list | None = None,
    blocks_road: bool | None = None
) -> dict:
    inc = repo("incidents").get(incident_id, required=True)
    frm = inc["status"]

    if to_status not in TRANSITIONS:
        raise ValidationFailed(f"unknown status {to_status}")

    need = (
        "incident.verify"
        if to_status in VERIFY_TARGETS
        else "incident.manage"
        if to_status in OPERATIONAL_TARGETS
        else "report.review"
    )

    if not has_perm(user["role"], need):
        audit(
            user,
            "incident.transition_denied",
            "incident",
            incident_id,
            {"to": to_status, "needs": need}
        )
        raise Forbidden(
            f"Moving an incident to {to_status} requires "
            f"the '{need}' permission (role: {user['role']})."
        )

    if to_status not in TRANSITIONS[frm]:
        raise ValidationFailed(
            f"illegal transition {frm} -> {to_status}; "
            f"allowed: {sorted(TRANSITIONS[frm]) or 'none (terminal)'}"
        )

    if to_status == "VERIFIED":
        own = [
            r for r in repo("field_reports").find({
                "_id": {"$in": inc.get("report_ids", [])}
            })
            if r.get("reporter_id") == user["_id"]
        ]

        if own:
            raise Forbidden(
                "Separation of duties: you cannot verify an incident "
                "that includes your own report."
            )

        if inc["status"] == "PREDICTED" or not inc.get("report_ids"):
            raise ValidationFailed(
                "Only an incident backed by at least one field report "
                "can be VERIFIED."
            )

    if to_status in REMARK_REQUIRED and not (remarks or "").strip():
        raise ValidationFailed(
            f"remarks are required when moving to {to_status}"
        )

    patch: dict = {
        "status": to_status,
        "remarks": remarks or inc.get("remarks")
    }

    if to_status == "VERIFIED":
        patch.update(
            verified_by=user["_id"],
            verified_by_username=user["username"],
            verified_at=utcnow()
        )

    # Remove verification metadata when correcting a mistaken verification.
    if to_status == "UNVERIFIED" and frm == "VERIFIED":
        patch.update(
            verified_by=None,
            verified_by_username=None,
            verified_at=None
        )

    if to_status == "CLEARED":
        patch["cleared_at"] = utcnow()

    if to_status == "REOPENED":
        patch["reopened_at"] = utcnow()

    if evidence_photo_ids:
        patch["evidence_photo_ids"] = list(
            set(inc.get("evidence_photo_ids", []) + evidence_photo_ids)
        )

    if road_segment_ids is not None:
        patch["road_segment_ids"] = road_segment_ids

    if blocks_road is not None:
        patch["blocks_road"] = blocks_road

    prev_segments = list(inc.get("road_segment_ids", []))

    out = repo("incidents").update(incident_id, patch)

    _history(
        incident_id,
        frm,
        to_status,
        user,
        remarks,
        {"evidence_photo_ids": evidence_photo_ids or []}
    )

    audit(
        user,
        f"incident.{to_status.lower()}",
        "incident",
        incident_id,
        {"from": frm, "remarks": remarks}
    )

    # Mirror the incident review status to linked field reports.
    rs = {
        "UNDER_REVIEW": "under_review",
        "VERIFIED": "verified",
        "REJECTED": "rejected",
        "DUPLICATE": "duplicate",
        "UNVERIFIED": "unverified",
        "CLEARED": "closed",
        "ARCHIVED": "closed"
    }.get(to_status)

    if rs:
        for rid in inc.get("report_ids", []):
            repo("field_reports").update(
                rid,
                {
                    "review_status": rs,
                    "reviewed_by": user["_id"],
                    "reviewed_at": utcnow()
                }
            )

    _after_change(
        out,
        frm,
        set(prev_segments) | set(out.get("road_segment_ids", []))
    )

    return out


def confirm_road_association(
    user: dict,
    incident_id: str,
    segment_ids: list[str],
    blocks_road: bool,
    remarks: str | None = None
) -> dict:
    """Human confirmation of which mapped road segments an incident affects."""

    if not (
        has_perm(user["role"], "road.manage")
        or has_perm(user["role"], "incident.verify")
    ):
        raise Forbidden(
            "Confirming road association requires road.manage or incident.verify."
        )

    inc = repo("incidents").get(incident_id, required=True)

    for sid in segment_ids:
        if not repo("road_segments").get(sid):
            raise NotFound(f"road segment {sid} not found")

    prev = set(inc.get("road_segment_ids", []))

    out = repo("incidents").update(
        incident_id,
        {
            "road_segment_ids": segment_ids,
            "blocks_road": blocks_road,
            "needs_road_review": False,
            "road_association_confirmed_by": user["_id"],
            "road_association_confirmed_at": utcnow()
        }
    )

    _history(
        incident_id,
        inc["status"],
        inc["status"],
        user,
        remarks or "Road association confirmed",
        {"segments": segment_ids, "blocks_road": blocks_road}
    )

    audit(
        user,
        "incident.road_association",
        "incident",
        incident_id,
        {"segments": segment_ids, "blocks_road": blocks_road}
    )

    _after_change(
        out,
        inc["status"],
        prev | set(segment_ids)
    )

    return out


def _after_change(
    inc: dict,
    previous_status: str,
    segment_ids: set
) -> None:
    from app.services import replanning, roads

    # Always refresh affected segments after a status or association change.
    if segment_ids:
        roads.refresh_segment_statuses(list(segment_ids))

    if inc["status"] in ROAD_AFFECTING and inc.get("road_segment_ids"):
        alerts.raise_alert(
            "high",
            "road_disruption",
            f"Road affected by verified {inc['incident_type']}",
            (
                f"{len(inc['road_segment_ids'])} mapped segment(s) "
                "affected; routes recalculated."
            ),
            "incident_workflow",
            f"road:{inc['_id']}",
            {"incident_id": inc["_id"]},
            inc.get("is_simulation", False)
        )

        replanning.flag_affected_plans(
            set(inc["road_segment_ids"]),
            inc["_id"]
        )

    elif inc["status"] in ("VERIFIED", "ACTIVE") and not inc.get("road_segment_ids"):
        alerts.raise_alert(
            "warning",
            "road_disruption",
            "Verified incident has no road association",
            (
                "A reviewer should link affected road segments; "
                "routing is NOT yet affected."
            ),
            "incident_workflow",
            f"assoc:{inc['_id']}",
            {"incident_id": inc["_id"]},
            inc.get("is_simulation", False)
        )

    # Resolve stale alerts when an incident is no longer verified/active.
    if inc["status"] in (
        "UNVERIFIED", "CLEARED", "ARCHIVED", "REJECTED", "DUPLICATE"
    ):
        alerts.resolve_by_key(
            f"road:{inc['_id']}",
            f"incident {inc['status']}"
        )
        alerts.resolve_by_key(
            f"incident:{inc['_id']}",
            f"incident {inc['status']}"
        )
        alerts.resolve_by_key(
            f"assoc:{inc['_id']}",
            f"incident {inc['status']}"
        )

        if inc["status"] in (
            "CLEARED", "ARCHIVED", "REJECTED", "DUPLICATE"
        ):
            replanning.on_incident_cleared(inc)


def history(incident_id: str) -> list[dict]:
    return repo("incident_history").find(
        {"incident_id": incident_id},
        sort=[("at", 1)],
        limit=500
    )


def list_incidents(
    status: str | None = None,
    state: str | None = None,
    incident_type: str | None = None,
    limit: int = 200,
    skip: int = 0
) -> list[dict]:
    f: dict = {}

    if status:
        f["status"] = {"$in": status.split(",")}

    if state:
        f["state"] = state

    if incident_type:
        f["incident_type"] = incident_type

    return repo("incidents").find(
        f,
        sort=[("created_at", -1)],
        limit=limit,
        skip=skip
    )


def list_reports(
    user: dict,
    status: str | None = None,
    mine: bool = False,
    limit: int = 200,
    skip: int = 0
) -> list[dict]:
    f: dict = {}

    if status:
        f["review_status"] = status

    if mine or not has_perm(user["role"], "report.review"):
        f["reporter_id"] = user["_id"]

    return repo("field_reports").find(
        f,
        sort=[("created_at", -1)],
        limit=limit,
        skip=skip
    )

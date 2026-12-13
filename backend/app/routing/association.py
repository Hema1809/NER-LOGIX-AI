"""Incident-to-road association (ALGORITHM 6) and road accessibility assessment (ALGORITHM 7).

Association NEVER auto-closes a road. It returns candidate segments with a confidence; only a
high-confidence match is flagged `auto_suggest`, and every association still needs reviewer confirmation
(status change is a human action). Low/ambiguous matches are routed to human review."""
from __future__ import annotations

from app.gis.geo import point_polyline_distance_km

HIGH_M, MED_M, MAX_M = 40.0, 120.0, 300.0
CLASS_TYPES_BLOCKING = {"landslide", "flood", "road_blockage", "road_damage", "infrastructure_damage"}


def associate_incident(lat: float, lon: float, incident_type: str, segments: list[dict], gps_accuracy_m: float | None = None,
                       reported_name: str | None = None, max_candidates: int = 5) -> dict:
    cands = []
    for s in segments:
        coords = [(c[1], c[0]) for c in (s.get("geometry") or {}).get("coordinates", [])]
        if len(coords) < 2:
            continue
        d_m = point_polyline_distance_km(lat, lon, coords) * 1000
        eff = max(0.0, d_m - (gps_accuracy_m or 0) * 0.5)  # discount part of GPS error
        if eff > MAX_M:
            continue
        conf = 1.0 if eff <= HIGH_M else 0.6 if eff <= MED_M else 0.3
        if reported_name and s.get("name") and reported_name.strip().lower() == s["name"].strip().lower():
            conf = min(1.0, conf + 0.25)
        cands.append({"segment_id": s["_id"], "name": s.get("name"), "road_class": s.get("road_class"),
                      "distance_m": round(d_m, 1), "confidence": round(conf, 2)})
    cands.sort(key=lambda c: (-c["confidence"], c["distance_m"]))
    cands = cands[:max_candidates]
    if not cands:
        return {"candidates": [], "needs_human_review": True, "auto_suggest": None,
                "note": "No mapped road within 300 m; road impact unknown - manual review required."}
    top = cands[0]
    ambiguous = len(cands) > 1 and cands[1]["confidence"] >= top["confidence"] and abs(cands[1]["distance_m"] - top["distance_m"]) < 25
    auto = top["segment_id"] if top["confidence"] >= 0.9 and not ambiguous and incident_type in CLASS_TYPES_BLOCKING else None
    return {"candidates": cands, "needs_human_review": True if (ambiguous or top["confidence"] < 0.9) else False,
            "auto_suggest": auto, "ambiguous": ambiguous,
            "note": "Suggested association only. A reviewer must confirm before any road status changes."}


def assess_road_accessibility(segment: dict, verified_incidents: list[dict], unverified_reports: list[dict]) -> dict:
    """Derive a segment's accessibility from linked records.

    - REJECTED / DUPLICATE incidents are ignored (they never close roads).
    - Only VERIFIED/ACTIVE/PARTIALLY_OPEN/REOPENED incidents drive status.
    - Unverified reports only raise a caution flag; they never close a road."""
    active = [i for i in verified_incidents if i.get("status") in ("VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED")]
    reasons = []
    if any(i["status"] != "PARTIALLY_OPEN" and i.get("blocks_road", True) for i in active):
        status = "closed"
        reasons = [f"verified incident {i['_id']} ({i['incident_type']}) status {i['status']}" for i in active if i["status"] != "PARTIALLY_OPEN"]
    elif active:
        status = "restricted"
        reasons = [f"partially open due to incident {i['_id']}" for i in active]
    elif segment.get("manual_status") in ("closed", "restricted"):
        status = segment["manual_status"]
        reasons = [f"manual road status set by reviewer: {segment['manual_status']}"]
    elif segment.get("status") == "unknown" and not segment.get("status_verified_at"):
        status = "unknown"
        reasons = ["mapped road; current passability never verified"]
    else:
        status = "open"
        reasons = ["no active verified incident; last status open (does not guarantee safety)"]
    return {"status": status, "reasons": reasons, "caution": bool(unverified_reports),
            "unverified_report_ids": [r["_id"] for r in unverified_reports]}

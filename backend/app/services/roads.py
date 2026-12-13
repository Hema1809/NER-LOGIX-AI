"""Road network intelligence (Module 8): graph with live overlays, segment status management, connectivity."""
from __future__ import annotations

import time

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.gis.geo import haversine_km
from app.repositories import geo_near_filter, repo
from app.routing.association import assess_road_accessibility, associate_incident
from app.routing.graph import RoadGraph
from app.security.audit import audit
from app.security.permissions import has_perm
from app.utils.helpers import utcnow
from app.weather.risk import RISK_ORDER

_cache: dict = {"graph": None, "built": 0.0, "version": 0}
GRAPH_TTL_S = 60
ACTIVE = ("VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED")
UNVERIFIED = ("REPORTED", "UNDER_REVIEW", "UNVERIFIED")


def invalidate() -> None:
    _cache["graph"] = None
    _cache["version"] += 1


def candidate_segments_for(lat: float, lon: float, incident_type: str, acc: float | None = None, name: str | None = None) -> dict:
    segs = repo("road_segments").find(geo_near_filter(lat, lon, 1.0), limit=500)
    return associate_incident(lat, lon, incident_type, segs, acc, name)


def refresh_segment_statuses(segment_ids: list[str]) -> list[dict]:
    """Recompute stored status of segments from the incidents that reference them (human-confirmed links only)."""
    changed = []
    for sid in segment_ids:
        seg = repo("road_segments").get(sid)
        if not seg:
            continue
        inc = repo("incidents").find({"road_segment_ids": sid, "status": {"$in": list(ACTIVE)}}, limit=100)
        for i in inc:
            i.setdefault("blocks_road", True)
        unv = [r for r in repo("incidents").find({"status": {"$in": list(UNVERIFIED)}}, limit=1000)
               if any(c["segment_id"] == sid and c["confidence"] >= 0.6 for c in r.get("road_candidates", []))]
        a = assess_road_accessibility(seg, inc, unv)
        patch = {"status_reason": a["reasons"], "unverified_report_count": len(unv), "verified_incident_ids": [i["_id"] for i in inc]}
        new = a["status"]
        if new == "open" and seg.get("status") in ("closed", "restricted"):
            patch["status_verified_at"] = utcnow()  # reopened through the verified workflow
        if new != seg.get("status"):
            patch["status"] = new
            changed.append({"segment_id": sid, "from": seg.get("status"), "to": new})
        elif "status" not in patch:
            patch["status"] = new
        repo("road_segments").update(sid, patch)
    invalidate()
    return changed


def set_manual_status(user: dict, segment_id: str, status: str, reason: str) -> dict:
    if not has_perm(user["role"], "road.manage"):
        raise Forbidden("road.manage permission required")
    if status not in ("open", "closed", "restricted", "unknown"):
        raise ValidationFailed("status must be open|closed|restricted|unknown")
    if not (reason or "").strip():
        raise ValidationFailed("a reason is required")
    seg = repo("road_segments").get(segment_id, required=True)
    patch = {"status": status, "manual_status": status if status in ("closed", "restricted") else None, "status_reason": [f"manual: {reason}"],
             "status_verified_at": utcnow() if status != "unknown" else None, "status_set_by": user["_id"]}
    out = repo("road_segments").update(segment_id, patch)
    audit(user, "road.manual_status", "road_segment", segment_id, {"from": seg.get("status"), "to": status, "reason": reason})
    invalidate()
    from app.services import replanning
    if status in ("closed", "restricted"):
        replanning.flag_affected_plans({segment_id}, f"manual:{segment_id}")
    return out


def set_restrictions(user: dict, segment_id: str, restrictions: dict) -> dict:
    if not has_perm(user["role"], "road.manage"):
        raise Forbidden("road.manage permission required")
    allowed = {"max_weight_t", "no_vehicle_types", "max_height_m", "note"}
    bad = set(restrictions) - allowed
    if bad:
        raise ValidationFailed(f"unsupported restriction keys {sorted(bad)}")
    out = repo("road_segments").update(segment_id, {"restrictions": restrictions})
    audit(user, "road.restrictions", "road_segment", segment_id, restrictions)
    invalidate()
    return out


def _weather_overlay() -> list[dict]:
    from app.services.weather_service import latest_readings_with_risk
    return latest_readings_with_risk()


def get_graph(force: bool = False) -> RoadGraph:
    if not force and _cache["graph"] is not None and time.time() - _cache["built"] < GRAPH_TTL_S:
        return _cache["graph"]
    segs = repo("road_segments").find({}, limit=300000)
    w = [x for x in _weather_overlay() if x.get("risk", {}).get("level") not in (None, "unknown")]
    for s in segs:
        if w:
            near = min(w, key=lambda x: haversine_km(s.get("lat", 0), s.get("lon", 0), x["lat"], x["lon"]))
            d = haversine_km(s.get("lat", 0), s.get("lon", 0), near["lat"], near["lon"])
            if d <= 60:  # only borrow a reading from a reasonably close location
                s["weather_risk"] = RISK_ORDER.index(near["risk"]["level"]) / (len(RISK_ORDER) - 1)
                s["weather_stale"] = near.get("status") == "stale"
    g = RoadGraph.from_segments(segs)
    _cache.update(graph=g, built=time.time())
    return g


def segment_geojson(limit: int = 5000, status: str | None = None, near: tuple | None = None, radius_km: float = 30) -> dict:
    f: dict = {}
    if status:
        f["status"] = status
    if near:
        f.update(geo_near_filter(near[0], near[1], radius_km))
    segs = repo("road_segments").find(f, limit=limit)
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": s["geometry"], "properties": {k: s.get(k) for k in ("_id", "name", "road_class", "status", "status_reason", "length_m", "surface", "unverified_report_count", "verified_incident_ids", "restrictions")}}
        for s in segs]}


def connectivity_report() -> dict:
    g = get_graph()
    comps, open_comps = g.components(), g.open_components()
    closed = [e.seg_id for e in g.edges.values() if e.status == "closed"]
    restricted = [e.seg_id for e in g.edges.values() if e.status == "restricted"]
    return {"nodes": len(g.nodes), "segments": len(g.edges), "components_mapped": len(comps), "components_after_closures": len(open_comps),
            "largest_component_nodes": len(comps[0]) if comps else 0, "closed_segments": len(closed), "restricted_segments": len(restricted),
            "unknown_status_segments": sum(1 for e in g.edges.values() if e.status == "unknown"),
            "fragmentation_caused_by_closures": len(open_comps) - len(comps),
            "note": "Components describe mapped topology only. A mapped road is not necessarily passable."}


def stats() -> dict:
    return {"total": repo("road_segments").count(), "closed": repo("road_segments").count({"status": "closed"}),
            "restricted": repo("road_segments").count({"status": "restricted"}), "unknown": repo("road_segments").count({"status": "unknown"}),
            "open": repo("road_segments").count({"status": "open"})}

"""Explainable village priority score (ALGORITHM 12).

Score in 0..100 = weighted mean of component scores (each 0..1) over components whose data are KNOWN.
Unknown components are listed, excluded, and the remaining weights renormalised - values are never
invented (e.g. an unknown population does not become 0 or an average)."""
from __future__ import annotations

import math
from datetime import datetime

from app.utils.helpers import as_aware, utcnow
from app.weather.risk import RISK_ORDER

DEFAULT_WEIGHTS = {"urgency": 0.28, "population": 0.12, "medical": 0.18, "isolation": 0.12, "accessibility": 0.10,
                   "weather": 0.08, "time_since_supply": 0.08, "no_alternative": 0.04}
MEDICAL_TYPES = {"medicine", "medical", "emergency_supplies"}


def _pop_score(p):
    return None if p is None else min(1.0, math.log10(max(p, 1)) / math.log10(5000))  # 5000+ people -> 1.0


def score_village(village: dict, needs: list[dict], weather_level: str | None = None, access_status: str | None = None,
                  weights: dict | None = None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    w = dict(DEFAULT_WEIGHTS)
    w.update(weights or {})
    open_needs = [n for n in needs if n.get("status", "open") in ("open", "partially_fulfilled")]
    comp: dict[str, float | None] = {}
    note: dict[str, str] = {}

    if open_needs:
        u = max(int(n.get("urgency", 3)) for n in open_needs)
        comp["urgency"] = (min(5, max(1, u)) - 1) / 4
        note["urgency"] = f"highest open-need urgency {u}/5"
    else:
        comp["urgency"] = 0.0
        note["urgency"] = "no open needs"

    pop = village.get("population")
    comp["population"] = _pop_score(pop)
    note["population"] = f"population {pop} ({village.get('population_source', 'source not recorded')})" if pop is not None else "population unknown (not estimated)"

    med = [n for n in open_needs if n.get("cargo_type") in MEDICAL_TYPES]
    comp["medical"] = 0.0 if not open_needs else (min(1.0, 0.6 + 0.1 * max(int(n.get("urgency", 3)) for n in med)) if med else 0.0)
    note["medical"] = f"{len(med)} open medical/emergency need(s)" if med else "no open medical need"
    if village.get("has_health_facility") is False and med:
        comp["medical"] = min(1.0, comp["medical"] + 0.2)
        note["medical"] += "; no health facility in village"

    iso = village.get("distance_to_nearest_hospital_km")
    comp["isolation"] = None if iso is None else min(1.0, iso / 60.0)
    note["isolation"] = f"{iso:.0f} km to nearest mapped hospital" if iso is not None else "distance to hospital unknown"

    acc_map = {"open": 0.1, "restricted": 0.6, "closed": 1.0, "unknown": None}
    a = acc_map.get(access_status or village.get("access_status") or "unknown")
    comp["accessibility"] = a
    note["accessibility"] = f"road access {access_status or village.get('access_status') or 'unknown'} (worse access = greater need to plan)"

    if weather_level and weather_level != "unknown":
        comp["weather"] = RISK_ORDER.index(weather_level) / (len(RISK_ORDER) - 1)
        note["weather"] = f"weather risk {weather_level}"
    else:
        comp["weather"] = None
        note["weather"] = "weather exposure unavailable"

    last = as_aware(village.get("last_supply_at"))
    if last:
        days = (now - last).days
        comp["time_since_supply"] = min(1.0, days / 30)
        note["time_since_supply"] = f"{days} days since last recorded supply"
    else:
        comp["time_since_supply"] = None
        note["time_since_supply"] = "no supply history recorded"

    alt = village.get("has_alternative_access")
    comp["no_alternative"] = None if alt is None else (0.0 if alt else 1.0)
    note["no_alternative"] = {None: "alternative access unknown", True: "an alternative access exists", False: "no alternative access"}[alt]

    known = {k: v for k, v in comp.items() if v is not None}
    wsum = sum(w[k] for k in known) or 1.0
    score = 100 * sum(w[k] * v for k, v in known.items()) / wsum
    # an open critical need guarantees a floor so unknown data cannot bury an emergency
    if open_needs and max(int(n.get("urgency", 3)) for n in open_needs) >= 5:
        score = max(score, 70.0)
        note["floor"] = "urgency 5 need: priority floor 70 applied"
    breakdown = [{"component": k, "value": None if v is None else round(v, 3), "weight": w[k],
                  "contribution": None if v is None else round(100 * w[k] * v / wsum, 1), "note": note.get(k)} for k, v in comp.items()]
    level = "critical" if score >= 70 else "high" if score >= 50 else "medium" if score >= 30 else "low"
    return {"village_id": village.get("_id"), "score": round(score, 1), "level": level, "breakdown": breakdown,
            "unknown_components": [k for k, v in comp.items() if v is None], "open_need_count": len(open_needs)}


def rank_villages(villages: list[dict], needs_by_village: dict, weather_by_village: dict | None = None,
                  access_by_village: dict | None = None, weights: dict | None = None) -> list[dict]:
    out = []
    for v in villages:
        s = score_village(v, needs_by_village.get(v["_id"], []), (weather_by_village or {}).get(v["_id"]),
                          (access_by_village or {}).get(v["_id"]), weights)
        s.update({"name": v.get("name"), "state": v.get("state"), "district": v.get("district")})
        out.append(s)
    return sorted(out, key=lambda r: -r["score"])

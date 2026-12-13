"""Incident severity assessment (ALGORITHM 5). Rule-based, explainable. Returns 1..5."""
from __future__ import annotations

TYPE_BASE = {"landslide": 3, "flood": 3, "road_blockage": 2, "road_damage": 2, "heavy_rainfall": 1,
             "accessibility_problem": 2, "infrastructure_damage": 2}
REPORTED_SEV = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def assess_incident_severity(incident_type: str, reported_severity: str = "medium", road_class: str | None = None,
                             road_blocked: bool | None = None, population_affected: int | None = None,
                             rainfall_risk_level: str | None = None, alternative_exists: bool | None = None,
                             casualties_reported: bool = False) -> dict:
    score = TYPE_BASE.get(incident_type, 2)
    why = [f"base {score} for type '{incident_type}'"]
    bump = REPORTED_SEV.get(reported_severity, 1) - 1  # -1..+2 relative to medium
    if bump:
        score += bump
        why.append(f"reporter severity '{reported_severity}' ({bump:+d})")
    if road_blocked:
        score += 1
        why.append("road reported blocked (+1)")
        if road_class in ("motorway", "trunk", "primary"):
            score += 1
            why.append(f"important road class '{road_class}' (+1)")
        if alternative_exists is False:
            score += 1
            why.append("no known alternative road (+1)")
    if rainfall_risk_level in ("high", "critical"):
        score += 1
        why.append(f"weather risk {rainfall_risk_level} - conditions may worsen (+1)")
    if population_affected and population_affected >= 1000:
        score += 1
        why.append("large population affected (+1)")
    if casualties_reported:
        score += 1
        why.append("casualties/injuries reported (+1)")
    score = max(1, min(5, score))
    label = {1: "minor", 2: "low", 3: "moderate", 4: "major", 5: "critical"}[score]
    return {"severity": score, "label": label, "explanation": why}

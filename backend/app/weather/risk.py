"""Weather-based risk assessment (ALGORITHM 1). RULE-BASED - not an ML prediction.

Thresholds follow common IMD-style daily rainfall categories (heavy 64.5-115.5 mm/24h,
very heavy 115.6-204.4, extremely heavy >204.4) and are configurable. Antecedent (past 24h) rainfall
matters most for rainfall-triggered landslides; forecast contributes with lower weight.

Missing inputs are NEVER treated as zero or as safe: the result is 'unknown' with reasons."""
from __future__ import annotations

from dataclasses import dataclass, field

HEAVY, VERY_HEAVY, EXTREME = 64.5, 115.6, 204.5


@dataclass
class RiskConfig:
    past_weight: float = 0.6
    next_weight: float = 0.4
    heavy: float = HEAVY
    very_heavy: float = VERY_HEAVY
    extreme: float = EXTREME


def rainfall_category(mm_24h: float | None) -> str:
    if mm_24h is None:
        return "unknown"
    if mm_24h >= EXTREME:
        return "extremely_heavy"
    if mm_24h >= VERY_HEAVY:
        return "very_heavy"
    if mm_24h >= HEAVY:
        return "heavy"
    if mm_24h >= 15.6:
        return "moderate"
    if mm_24h >= 2.5:
        return "light"
    return "negligible"


def assess_weather_risk(past24: float | None, next24: float | None, current_precip: float | None = None,
                        cfg: RiskConfig | None = None, stale: bool = False, rain_prob_max: float | None = None) -> dict:
    cfg = cfg or RiskConfig()
    reasons: list[str] = []
    if past24 is None and next24 is None:
        return {"level": "unknown", "score": None, "reasons": ["No rainfall data available - cannot assess (not treated as safe)."], "stale": stale}
    if past24 is None:
        reasons.append("Past-24h rainfall unavailable; assessment uses forecast only.")
    if next24 is None:
        reasons.append("Next-24h forecast unavailable; assessment uses observed rainfall only.")
    # Weighted effective rainfall, renormalising weights over the available values.
    parts, ws = [], []
    if past24 is not None:
        parts.append(past24 * cfg.past_weight); ws.append(cfg.past_weight)
    if next24 is not None:
        parts.append(next24 * cfg.next_weight); ws.append(cfg.next_weight)
    eff = sum(parts) / sum(ws)
    peak = max(v for v in (past24, next24) if v is not None)
    score = min(1.0, eff / cfg.very_heavy)
    if peak >= cfg.extreme or eff >= cfg.very_heavy:
        level = "critical"
    elif peak >= cfg.very_heavy or eff >= cfg.heavy:
        level = "high"
    elif peak >= cfg.heavy or eff >= 30:
        level = "elevated"
    elif eff >= 10:
        level = "guarded"
    else:
        level = "low"
    if past24 is not None:
        reasons.append(f"Past 24h rainfall {past24:.1f} mm ({rainfall_category(past24)}).")
    if next24 is not None:
        reasons.append(f"Forecast next 24h rainfall {next24:.1f} mm ({rainfall_category(next24)}).")
    if rain_prob_max is not None:
        reasons.append(f"Max forecast rain probability {rain_prob_max:.0f}%.")
        if rain_prob_max >= 80 and level in ("low", "guarded"):
            level = "elevated" if (next24 or 0) >= 15 else level
    if current_precip is not None and current_precip >= 7.6:
        reasons.append(f"Currently heavy precipitation ({current_precip:.1f} mm/h).")
    if stale:
        reasons.append("WARNING: weather data is STALE - risk may be out of date.")
    return {"level": level, "score": round(score, 3), "effective_rain_mm": round(eff, 1), "reasons": reasons, "stale": stale, "method": "rule_based_v1"}


RISK_ORDER = ["unknown", "low", "guarded", "elevated", "high", "critical"]


def risk_rank(level: str) -> int:
    return RISK_ORDER.index(level) if level in RISK_ORDER else 0

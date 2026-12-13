"""Feature definitions for the landslide-likelihood model.

TARGET (documented honestly): "a rainfall-triggered landslide was REPORTED in the NASA Global Landslide
Catalog within `radius_km` of this location on this day" vs. background (pseudo-absence) location-days.
Because the catalog has no true negatives and is biased towards reported/media-covered events, outputs are
RELATIVE REPORTED-EVENT LIKELIHOOD, not calibrated physical probabilities. Models never see rule-based risk
scores as labels."""
from __future__ import annotations

import math

FEATURES = [
    "rain_1d", "rain_3d", "rain_7d", "rain_14d", "rain_30d",  # antecedent rainfall (mm), ending on the target day
    "rain_forecast_24h",  # forecast/actual rainfall of the target day window (mm)
    "elevation_m", "slope_deg",
    "month_sin", "month_cos",
    "hist_events_25km",  # count of PRIOR catalog events within 25 km (strictly before the target day; leakage-safe)
]
REQUIRED_NONNULL = FEATURES  # a row with any missing feature is rejected, never zero-filled


def month_features(month: int) -> dict:
    a = 2 * math.pi * (month - 1) / 12
    return {"month_sin": math.sin(a), "month_cos": math.cos(a)}


def validate_row(row: dict) -> list[str]:
    """Return list of problems (empty if usable). Missing/NaN features are problems, not zeros."""
    bad = []
    for f in FEATURES:
        v = row.get(f)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            bad.append(f"missing {f}")
        elif f.startswith("rain") and v < 0:
            bad.append(f"negative {f}")
        elif f == "slope_deg" and not (0 <= v <= 90):
            bad.append("slope out of range")
    return bad

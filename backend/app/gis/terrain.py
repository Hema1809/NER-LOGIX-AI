"""Terrain feature extraction from a DEM grid (ALGORITHM 2: terrain & slope feature extraction).

Works on a plain numpy elevation grid so it is testable without rasterio. scripts/process_dem.py
reads real SRTM/Copernicus GeoTIFFs (rasterio) and feeds grids into these functions.

Slope uses Horn's method (3x3 weighted finite differences), as used by GDAL/ArcGIS."""
from __future__ import annotations

import math

import numpy as np

STEEP_DEG = 25.0
VERY_STEEP_DEG = 35.0


def horn_slope_deg(dem: np.ndarray, cell_x_m: float, cell_y_m: float) -> np.ndarray:
    """Return slope (degrees) for each interior cell; border cells are NaN."""
    z = np.asarray(dem, dtype=float)
    out = np.full(z.shape, np.nan)
    if z.shape[0] < 3 or z.shape[1] < 3:
        return out
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dzdx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * cell_x_m)
    dzdy = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * cell_y_m)
    out[1:-1, 1:-1] = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    return out


def cell_size_m(lat: float, res_deg: float) -> tuple[float, float]:
    return res_deg * 111_320.0 * math.cos(math.radians(lat)), res_deg * 110_574.0


def classify_terrain(elevation_m: float | None, slope: float | None) -> str:
    """Simple, documented classes. Returns 'unknown' when inputs are missing (never guessed)."""
    if elevation_m is None or slope is None or (isinstance(slope, float) and math.isnan(slope)):
        return "unknown"
    if slope >= VERY_STEEP_DEG:
        return "very_steep_mountain"
    if slope >= STEEP_DEG:
        return "steep_mountain"
    if slope >= 12:
        return "hilly"
    if slope >= 5:
        return "rolling"
    return "plain_valley" if elevation_m < 600 else "plateau_valley"


def terrain_vulnerability(slope: float | None, elevation_m: float | None = None, geology: str | None = None) -> dict:
    """Heuristic terrain vulnerability indicator 0..1 (RULE-BASED, not an ML output)."""
    if slope is None or (isinstance(slope, float) and math.isnan(slope)):
        return {"score": None, "level": "unknown", "basis": "slope unavailable"}
    s = min(1.0, max(0.0, (slope - 10) / 30))  # 10deg ->0, 40deg ->1
    basis = [f"slope {slope:.1f} deg"]
    geo_w = {"unconsolidated": 0.15, "weathered": 0.10, "sedimentary_soft": 0.08}.get((geology or "").lower(), 0.0)
    if geo_w:
        basis.append(f"geology {geology} (+{geo_w})")
    score = min(1.0, s + geo_w)
    level = "high" if score >= 0.66 else "moderate" if score >= 0.33 else "low"
    return {"score": round(score, 3), "level": level, "basis": "; ".join(basis)}


def road_gradient_pct(elev_a: float | None, elev_b: float | None, length_m: float) -> float | None:
    if elev_a is None or elev_b is None or length_m <= 0:
        return None
    return abs(elev_b - elev_a) / length_m * 100.0


def grid_summary(dem: np.ndarray, cell_x_m: float, cell_y_m: float) -> dict:
    slope = horn_slope_deg(dem, cell_x_m, cell_y_m)
    valid = slope[~np.isnan(slope)]
    if valid.size == 0:
        return {"valid_cells": 0}
    return {
        "valid_cells": int(valid.size),
        "elev_min": float(np.nanmin(dem)), "elev_max": float(np.nanmax(dem)),
        "slope_mean": float(valid.mean()), "slope_p90": float(np.percentile(valid, 90)),
        "steep_fraction": float((valid >= STEEP_DEG).mean()),
    }

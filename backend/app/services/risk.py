
"""Terrain + landslide risk intelligence (Modules 4 and 5).

Four DISTINCT things are never mixed:

  historical_event  - catalog record (NASA GLC / GSI)
                      -> historical_landslides

  incident          - field report / verified incident
                      -> incidents

  rule_based        - weather + terrain heuristics
                      -> source 'rule_based'

  ml_prediction     - persisted model output, only if a valid model
                      AND complete valid features exist.

ML rainfall features are assembled from:
  1. historical_weather archive records
  2. recent daily_precip records from weather_latest

Missing dates are never filled with zero.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from app.config import get_settings
from app.core.errors import Forbidden, NotFound
from app.gis.geo import haversine_km
from app.gis.terrain import classify_terrain, terrain_vulnerability
from app.ml import predict as ml_predict
from app.ml.features import month_features
from app.repositories import geo_near_filter, repo
from app.security.audit import audit
from app.security.permissions import has_perm
from app.services import alerts, incidents
from app.utils.helpers import utcnow
from app.weather.risk import assess_weather_risk


GSI_NOTE = (
    "GSI landslide inventories / susceptibility maps (e.g. Bhukosh "
    "portal) are only partially public and have licence conditions; "
    "this app only uses GSI data you have lawfully downloaded and "
    "placed in data/raw/gsi (see documentation). No GSI data is "
    "bundled or assumed."
)


# ---------------------------------------------------------------------
# TERRAIN
# ---------------------------------------------------------------------

def terrain_at(
    lat: float,
    lon: float,
    max_km: float = 3.0
) -> dict:

    rows = repo("terrain_features").find(
        geo_near_filter(lat, lon, max_km),
        limit=200,
    )

    rows = [
        r for r in rows
        if haversine_km(
            lat,
            lon,
            r["lat"],
            r["lon"],
        ) <= max_km
    ]

    if not rows:

        return {
            "available": False,
            "reason": (
                f"no DEM-derived terrain sample within {max_km} km "
                "(run scripts/process_dem.py or "
                "ingest_terrain_openmeteo.py)"
            ),
        }

    row = min(
        rows,
        key=lambda x: haversine_km(
            lat,
            lon,
            x["lat"],
            x["lon"],
        ),
    )

    terrain_class = classify_terrain(
        row.get("elevation_m"),
        row.get("slope_deg"),
    )

    return {
        "available": True,
        "elevation_m": row.get("elevation_m"),
        "slope_deg": row.get("slope_deg"),
        "terrain_class": terrain_class,
        "vulnerability": terrain_vulnerability(
            row.get("slope_deg"),
            row.get("elevation_m"),
            row.get("geology"),
        ),
        "distance_to_sample_km": round(
            haversine_km(
                lat,
                lon,
                row["lat"],
                row["lon"],
            ),
            2,
        ),
        "source": row.get("source"),
        "resolution_m": row.get("resolution_m"),
        "note": (
            "Point value from the nearest DEM sample - NOT a "
            "district-wide value. Slope at a road may differ."
        ),
    }


def terrain_geojson(limit: int = 3000) -> dict:

    rows = repo("terrain_features").find(
        {},
        limit=limit,
    )

    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": row["location"],
                "properties": {
                    "elevation_m": row.get("elevation_m"),
                    "slope_deg": row.get("slope_deg"),
                    "terrain_class": classify_terrain(
                        row.get("elevation_m"),
                        row.get("slope_deg"),
                    ),
                    "steep": (
                        row.get("slope_deg") or 0
                    ) >= 25,
                    "source": row.get("source"),
                },
            }
            for row in rows
        ],
    }


def terrain_summary() -> dict:

    rows = repo("terrain_features").find(
        {},
        limit=50000,
    )

    if not rows:
        return {
            "samples": 0,
            "note": "No terrain samples loaded.",
        }

    slopes = [
        r["slope_deg"]
        for r in rows
        if r.get("slope_deg") is not None
    ]

    by_class = {}

    for row in rows:

        terrain_class = classify_terrain(
            row.get("elevation_m"),
            row.get("slope_deg"),
        )

        by_class[terrain_class] = (
            by_class.get(terrain_class, 0) + 1
        )

    return {
        "samples": len(rows),
        "classes": by_class,
        "steep_share": (
            round(
                sum(1 for s in slopes if s >= 25) / len(slopes),
                3,
            )
            if slopes
            else None
        ),
        "sources": sorted({
            r.get("source")
            for r in rows
            if r.get("source")
        }),
        "gsi": GSI_NOTE,
    }


# ---------------------------------------------------------------------
# HISTORICAL RAINFALL FEATURES
# ---------------------------------------------------------------------

def _combined_daily_precip(
    loc: dict,
    reading: dict
) -> list[dict]:
    """Combine archive rainfall and recent weather rainfall.

    Historical archive records contain:
        date
        precip_mm

    Recent weather records contain:
        date
        mm

    Recent weather records take precedence when dates overlap.

    Missing dates remain missing.
    """

    today = date.today()

    # Retrieve enough records to cover the required 30 complete
    # days before today, including a small buffer.
    start_date = (
        today - timedelta(days=31)
    ).isoformat()

    end_date = (
        today - timedelta(days=1)
    ).isoformat()

    combined = {}

    location_id = loc.get("location_id")

    # -------------------------------------------------------------
    # 1. READ CACHED HISTORICAL ARCHIVE FROM MONGODB
    # -------------------------------------------------------------

    try:

        archive_rows = repo("historical_weather").find(
            {
                "location_id": location_id,
                "date": {
                    "$gte": start_date,
                    "$lte": end_date,
                },
            },
            sort=[("date", 1)],
            limit=100,
        )

        for row in archive_rows:

            timestamp = row.get("date")
            rainfall = row.get("precip_mm")

            if timestamp is None or rainfall is None:
                continue

            combined[str(timestamp)] = {
                "date": str(timestamp),
                "mm": float(rainfall),
            }

    except Exception:  # noqa: BLE001

        # Archive unavailable? Continue with recent weather records.
        pass

    # -------------------------------------------------------------
    # 2. MERGE RECENT WEATHER RECORDS
    # -------------------------------------------------------------

    for row in reading.get("daily_precip") or []:

        timestamp = row.get("date")

        if timestamp is None:
            continue

        rainfall = row.get("mm")

        if rainfall is None:
            continue

        # Recent weather reading takes precedence over archive.
        combined[str(timestamp)] = {
            "date": str(timestamp),
            "mm": float(rainfall),
        }

    return [
        combined[k]
        for k in sorted(combined)
    ]


def _rain_days(
    reading: dict,
    n: int
) -> float | None:
    """Sum exactly n complete UTC days before today.

    Required dates:
        n=1  -> yesterday
        n=3  -> previous three complete days
        n=7  -> previous seven complete days
        n=14 -> previous fourteen complete days
        n=30 -> previous thirty complete days

    Returns None if any expected date is missing.
    """

    today = date.today()

    expected_dates = [
        (today - timedelta(days=offset)).isoformat()
        for offset in range(n, 0, -1)
    ]

    available = {
        str(row["date"]): row.get("mm")
        for row in reading.get("daily_precip") or []
        if row.get("date") is not None
    }

    # Never treat missing dates as zero rainfall.
    if any(
        timestamp not in available
        or available[timestamp] is None
        for timestamp in expected_dates
    ):
        return None

    total = sum(
        float(available[timestamp])
        for timestamp in expected_dates
    )

    return round(total, 2)


# ---------------------------------------------------------------------
# BUILD ML FEATURES
# ---------------------------------------------------------------------

def build_features(
    loc: dict,
    reading: dict
) -> tuple[dict | None, list[str]]:

    problems = []

    # -------------------------------------------------------------
    # 1. TERRAIN FEATURES
    # -------------------------------------------------------------

    terrain = terrain_at(
        loc["lat"],
        loc["lon"],
        5.0,
    )

    if not terrain["available"]:

        problems.append(
            "terrain (elevation/slope) unavailable"
        )

    # -------------------------------------------------------------
    # 2. WEATHER FRESHNESS
    # -------------------------------------------------------------

    if reading.get("status") != "fresh":

        problems.append(
            f"weather is {reading.get('status')}"
        )

    # -------------------------------------------------------------
    # 3. COMBINE HISTORICAL AND RECENT RAINFALL
    # -------------------------------------------------------------

    daily_precip = _combined_daily_precip(
        loc,
        reading,
    )

    feature_reading = {
        **reading,
        "daily_precip": daily_precip,
    }

    rain_1d = _rain_days(feature_reading, 1)
    rain_3d = _rain_days(feature_reading, 3)
    rain_7d = _rain_days(feature_reading, 7)
    rain_14d = _rain_days(feature_reading, 14)
    rain_30d = _rain_days(feature_reading, 30)

    # -------------------------------------------------------------
    # 4. CREATE FEATURE DICTIONARY
    # -------------------------------------------------------------

    features = {
        "rain_1d": rain_1d,
        "rain_3d": rain_3d,
        "rain_7d": rain_7d,
        "rain_14d": rain_14d,
        "rain_30d": rain_30d,

        "rain_forecast_24h": reading.get(
            "rain_next_24h_mm"
        ),

        "elevation_m": terrain.get(
            "elevation_m"
        ),

        "slope_deg": terrain.get(
            "slope_deg"
        ),

        **month_features(date.today().month),
    }

    # -------------------------------------------------------------
    # 5. HISTORICAL LANDSLIDE COUNT
    # -------------------------------------------------------------

    try:

        catalog_count = repo(
            "historical_landslides"
        ).count()

        if catalog_count > 0:

            prior = [
                event
                for event in repo(
                    "historical_landslides"
                ).find(
                    geo_near_filter(
                        loc["lat"],
                        loc["lon"],
                        25.0,
                    ),
                    limit=2000,
                )
                if haversine_km(
                    loc["lat"],
                    loc["lon"],
                    event["lat"],
                    event["lon"],
                ) <= 25.0
            ]

            features["hist_events_25km"] = len(prior)

        else:

            features["hist_events_25km"] = None

    except Exception as e:  # noqa: BLE001

        features["hist_events_25km"] = None

        problems.append(
            "historical landslide catalog unavailable: "
            f"{type(e).__name__}"
        )

    # -------------------------------------------------------------
    # 6. VALIDATE ALL FEATURES
    # -------------------------------------------------------------

    for key, value in features.items():

        if value is None:

            problems.append(
                f"missing {key}"
            )

    # Remove duplicate messages while preserving order.
    problems = list(dict.fromkeys(problems))

    if problems:

        return None, problems

    return features, []


# ---------------------------------------------------------------------
# MODEL REGISTRY
# ---------------------------------------------------------------------

def active_model() -> dict | None:

    return repo("model_registry").find_one({
        "status": "active"
    })


def list_models() -> list[dict]:

    return repo("model_registry").find(
        {},
        sort=[("created_at", -1)],
        limit=50,
    )


def register_model(
    user: dict,
    meta_path: str
) -> dict:

    import json

    if not has_perm(
        user["role"],
        "ml.train",
    ):
        raise Forbidden(
            "ml.train permission required"
        )

    meta = json.loads(
        Path(meta_path).read_text()
    )

    joblib_path = str(
        Path(meta_path).with_name(
            meta["model_id"] + ".joblib"
        )
    )

    if not Path(joblib_path).exists():

        raise NotFound(
            f"model file missing: {joblib_path}"
        )

    repo("model_registry").col.update_many(
        {"status": "active"},
        {"$set": {"status": "retired"}},
    )

    document = repo("model_registry").insert({
        "model_id": meta["model_id"],
        "status": "active",
        "algorithm": meta["algorithm"],
        "path": joblib_path,
        "metrics": meta["test_metrics"],
        "comparison": meta["comparison"],
        "splits": meta["splits"],
        "caveats": meta["caveats"],
        "provenance": meta.get("provenance"),
        "spatial_group_cv": meta.get("spatial_group_cv"),
        "feature_importance": meta.get("feature_importance"),
        "registered_by": user["username"],
    })

    audit(
        user,
        "ml.register",
        "model",
        document["_id"],
        {
            "model_id": meta["model_id"]
        },
    )

    return document


def train_from_csv(
    user: dict,
    csv_path: str,
    out_dir: str | None = None
) -> dict:

    import pandas as pd

    from app.ml.train import train_and_evaluate

    if not has_perm(
        user["role"],
        "ml.train",
    ):
        raise Forbidden(
            "ml.train permission required"
        )

    df = pd.read_csv(
        csv_path,
        parse_dates=["event_day"],
    )

    output_dir = Path(
        out_dir
        or (get_settings().data_dir / "models")
    )

    meta = train_and_evaluate(
        df,
        output_dir,
        data_provenance={
            "dataset_csv": str(csv_path),
            "rows": int(len(df)),
        },
    )

    registered = register_model(
        user,
        str(
            output_dir
            / (meta["model_id"] + ".metrics.json")
        ),
    )

    return {
        "model": registered["model_id"],
        "test_metrics": meta["test_metrics"],
    }


# ---------------------------------------------------------------------
# LOCATION RISK ASSESSMENT
# ---------------------------------------------------------------------

def assess_location(
    loc: dict,
    reading: dict
) -> dict:

    weather_risk = assess_weather_risk(
        reading.get("rain_past_24h_mm"),
        reading.get("rain_next_24h_mm"),
        reading.get("precip_now_mm"),
        stale=reading.get("status") != "fresh",
        rain_prob_max=reading.get(
            "rain_prob_max_next_24h_pct"
        ),
    )

    terrain = terrain_at(
        loc["lat"],
        loc["lon"],
        5.0,
    )

    output = {
        "location_id": loc["location_id"],
        "name": loc["name"],
        "state": loc["state"],
        "lat": loc["lat"],
        "lon": loc["lon"],
        "weather_status": reading.get("status"),
        "last_success_at": reading.get("last_success_at"),

        "rule_based": {
            "kind": "rule_based_assessment",
            "weather": weather_risk,
            "terrain": (
                terrain.get("vulnerability")
                if terrain["available"]
                else {
                    "level": "unknown",
                    "basis": terrain["reason"],
                }
            ),
        },

        "ml": None,
    }

    # -------------------------------------------------------------
    # 1. CHECK REGISTERED MODEL
    # -------------------------------------------------------------

    model = active_model()

    if not model:

        output["ml"] = {
            "available": False,
            "reason": (
                "No trained model registered. Train one with "
                "scripts/train_model.py after building the dataset; "
                "nothing is fabricated."
            ),
        }

        return output

    # -------------------------------------------------------------
    # 2. BUILD COMPLETE INPUT FEATURES
    # -------------------------------------------------------------

    features, problems = build_features(
        loc,
        reading,
    )

    if features is None:

        output["ml"] = {
            "available": False,
            "reason": (
                "Input features incomplete or unreliable: "
                + "; ".join(problems)
            ),
            "model_id": model["model_id"],
        }

        return output

    # -------------------------------------------------------------
    # 3. RUN MODEL
    # -------------------------------------------------------------

    try:

        bundle = ml_predict.load_bundle(
            model["path"]
        )

        prediction = ml_predict.predict_row(
            bundle,
            features,
        )

        output["ml"] = {
            "available": True,
            **prediction,
            "features": features,
        }

        # Persist actual model output only.
        repo("predictions").insert({
            "kind": "ml",
            "lat": loc["lat"],
            "lon": loc["lon"],
            "location": {
                "type": "Point",
                "coordinates": [
                    loc["lon"],
                    loc["lat"],
                ],
            },
            "model_id": model["model_id"],
            "probability": output["ml"]["probability"],
            "flag": output["ml"]["flag"],
            "location_id": loc["location_id"],
        })

    except Exception as e:  # noqa: BLE001

        output["ml"] = {
            "available": False,
            "reason": (
                f"{type(e).__name__}: {str(e)[:200]}"
            ),
            "model_id": model["model_id"],
        }

    return output


# ---------------------------------------------------------------------
# RISK OVERVIEW
# ---------------------------------------------------------------------

def risk_overview() -> list[dict]:

    from app.services.weather_service import all_readings

    items = []

    for reading in all_readings():

        location = {
            k: reading[k]
            for k in (
                "location_id",
                "name",
                "state",
                "lat",
                "lon",
            )
        }

        items.append(
            assess_location(
                location,
                reading,
            )
        )

    return items


# ---------------------------------------------------------------------
# SCAN AND FLAG POTENTIAL INCIDENTS
# ---------------------------------------------------------------------

def scan_and_flag(
    user: dict | None = None
) -> dict:
    """Create PREDICTED incidents when risk thresholds are met.

    PREDICTED incidents are never treated as verified incidents.
    """

    created = 0

    for item in risk_overview():

        ml_flag = bool(
            item["ml"]
            and item["ml"].get("available")
            and item["ml"].get("flag")
        )

        rule_high = (
            item["rule_based"]["weather"]["level"]
            in ("high", "critical")
            and item["rule_based"]["terrain"].get("level")
            in ("high", "moderate")
        )

        if not (ml_flag or rule_high):
            continue

        kind = (
            "ml_model"
            if ml_flag
            else "rule_based"
        )

        duplicates = [
            incident
            for incident in repo("incidents").find(
                {"status": "PREDICTED"},
                limit=500,
            )
            if haversine_km(
                item["lat"],
                item["lon"],
                incident["lat"],
                incident["lon"],
            ) < 5
        ]

        if not duplicates:

            incidents.create_predicted_incident(
                item["lat"],
                item["lon"],
                "landslide",
                {
                    "weather": item["rule_based"]["weather"],
                    "ml": item["ml"],
                },
                kind,
            )

            created += 1

        alerts.raise_alert(
            "high",
            "landslide_risk",
            (
                f"Potential landslide risk near "
                f"{item['name']} "
                f"({kind.replace('_', ' ')})"
            ),
            (
                "Predicted/rule-based hazard - NOT a verified "
                "incident. Field confirmation recommended."
            ),
            kind,
            f"lsrisk:{item['location_id']}",
            {
                "location_id": item["location_id"]
            },
        )

    return {
        "predicted_incidents_created": created
    }


# ---------------------------------------------------------------------
# MODEL EVALUATION
# ---------------------------------------------------------------------

def model_evaluation() -> dict:

    model = active_model()

    if not model:

        return {
            "available": False,
            "reason": (
                "No trained model registered. "
                "No metrics are shown because none exist."
            ),
        }

    return {
        "available": True,
        **{
            key: model.get(key)
            for key in (
                "model_id",
                "algorithm",
                "metrics",
                "comparison",
                "splits",
                "caveats",
                "provenance",
                "spatial_group_cv",
                "feature_importance",
            )
        },
    }


# ---------------------------------------------------------------------
# HISTORICAL LANDSLIDE EVENTS
# ---------------------------------------------------------------------

def historical_events(
    limit: int = 3000,
    state: str | None = None
) -> dict:

    rows = repo("historical_landslides").find(
        {"state": state}
        if state
        else {},
        limit=limit,
    )

    return {
        "type": "FeatureCollection",

        "features": [
            {
                "type": "Feature",
                "geometry": row["location"],
                "properties": {
                    "kind": "historical_event",
                    "date": row.get("event_date"),
                    "trigger": row.get("trigger"),
                    "size": row.get("size"),
                    "fatalities": row.get("fatalities"),
                    "source": row.get("source"),
                    "location_accuracy": row.get(
                        "location_accuracy"
                    ),
                    "title": row.get("title"),
                },
            }
            for row in rows
        ],

        "note": (
            "Reported events only. Absence of an event here does "
            "not mean no landslide occurred (reporting bias)."
        ),
    }

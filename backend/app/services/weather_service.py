
"""Weather intelligence service (Module 3): fetch, cache, persist, freshness, alerts, history.

Collections:
    weather_latest       - one document per location
    weather_snapshots    - history of every successful fetch
    historical_weather   - daily archive values

Reliability:
    - Failed fetches never become zero-valued weather.
    - Previous successful readings are retained but marked stale.
    - Failed locations have a retry cooldown to prevent API rate limiting.
    - Weather freshness is evaluated using the last successful fetch.
"""

from __future__ import annotations

import asyncio
import logging

from datetime import date, datetime, timedelta

from app.config import get_settings
from app.core.errors import NotFound
from app.gis.geo import STATE_CAPITALS, haversine_km
from app.repositories import repo
from app.services import alerts
from app.utils.helpers import as_aware, utcnow, with_location
from app.weather import open_meteo as om
from app.weather.risk import assess_weather_risk

log = logging.getLogger("ner.weather.svc")


# ---------------------------------------------------------------------
# LOCATIONS
# ---------------------------------------------------------------------

def locations() -> list[dict]:
    """Return eight state capitals and configured district headquarters."""

    out = [
        {
            "id": c[0],
            "name": c[1],
            "state": c[2],
            "lat": c[3],
            "lon": c[4],
            "kind": "state_capital",
        }
        for c in STATE_CAPITALS
    ]

    try:
        for d in repo("districts").find(
            {"weather_site": True},
            limit=200
        ):
            if d.get("lat") is not None:
                out.append({
                    "id": d["_id"],
                    "name": d["name"],
                    "state": d["state"],
                    "lat": d["lat"],
                    "lon": d["lon"],
                    "kind": "district_hq",
                })

    except Exception:  # noqa: BLE001
        # If the database is unavailable, retain the eight capitals.
        pass

    return out


# ---------------------------------------------------------------------
# WEATHER FRESHNESS
# ---------------------------------------------------------------------

def effective_status(
    reading: dict | None,
    now: datetime | None = None
) -> str:
    """Return fresh, stale or unavailable."""

    if not reading or not reading.get("last_success_at"):
        return "unavailable"

    # A failed latest attempt remains stale until a successful fetch.
    if reading.get("status") == "stale":
        return "stale"

    return om.freshness(
        as_aware(reading["last_success_at"]),
        get_settings().weather_stale_after_s,
        now,
    )


# ---------------------------------------------------------------------
# REFRESH ONE LOCATION
# ---------------------------------------------------------------------

async def refresh_location(
    loc: dict,
    force: bool = False,
    client=None
) -> dict:

    settings = get_settings()

    previous = repo("weather_latest").get(loc["id"])
    now = utcnow()

    # -------------------------------------------------------------
    # 1. REUSE RECENT SUCCESSFUL DATA
    # -------------------------------------------------------------

    if (
        previous
        and previous.get("last_success_at")
        and previous.get("status") == "fresh"
    ):
        age = (
            now - as_aware(previous["last_success_at"])
        ).total_seconds()

        if age < settings.weather_cache_ttl_s:
            return {
                **previous,
                "from_cache": True,
            }

    # -------------------------------------------------------------
    # 2. FAILURE COOLDOWN
    # -------------------------------------------------------------

    # If the previous attempt failed, wait five minutes before
    # attempting the same location again.
    #
    # Manual force refresh also respects this cooldown so that
    # repeated clicks cannot overwhelm the external API.

    if (
        previous
        and previous.get("last_attempt_at")
        and previous.get("error")
    ):
        last_attempt = as_aware(previous["last_attempt_at"])

        elapsed = (
            now - last_attempt
        ).total_seconds()

        cooldown_seconds = 300

        if elapsed < cooldown_seconds:
            remaining = int(cooldown_seconds - elapsed)

            log.info(
                "Skipping weather request for %s. "
                "Retry available in %s seconds.",
                loc["name"],
                remaining,
            )

            return {
                **previous,
                "from_cache": True,
                "retry_after_seconds": remaining,
            }

    # -------------------------------------------------------------
    # 3. FETCH WEATHER
    # -------------------------------------------------------------

    new_reading = None
    error = None

    try:
        payload = await om.fetch_weather(
            loc["lat"],
            loc["lon"],
            client,
        )

        new_reading = om.parse_forecast(
            payload,
            now,
        )

    except Exception as e:  # noqa: BLE001

        error = (
            f"{type(e).__name__}: {str(e)[:200]}"
        )

        log.warning(
            "Weather fetch failed for %s: %s",
            loc["name"],
            error,
        )

    # -------------------------------------------------------------
    # 4. RESOLVE SUCCESS / FAILURE
    # -------------------------------------------------------------

    record = om.resolve_reading(
        new_reading,
        error,
        previous,
        settings.weather_stale_after_s,
        now,
    )

    record = {
        **record,
        "location_id": loc["id"],
        "name": loc["name"],
        "state": loc["state"],
        "kind": loc.get("kind"),
        "last_attempt_at": now,
        "source": (
            "Open-Meteo (open-meteo.com), CC BY 4.0"
        ),
    }

    with_location(
        record,
        loc["lat"],
        loc["lon"],
    )

    # -------------------------------------------------------------
    # 5. SAVE TO MONGODB
    # -------------------------------------------------------------

    try:
        _save_latest(
            loc["id"],
            record,
        )

        # Only successful readings become weather snapshots.
        if new_reading is not None:

            snapshot = {
                k: v
                for k, v in record.items()
                if k not in ("forecast_series", "_id")
            }

            repo("weather_snapshots").insert(
                snapshot
            )

    except Exception as e:  # noqa: BLE001

        record["persist_error"] = str(e)[:200]

        log.error(
            "Could not persist weather for %s: %s",
            loc["name"],
            e,
        )

    return record


# ---------------------------------------------------------------------
# SAVE LATEST WEATHER
# ---------------------------------------------------------------------

def _save_latest(
    loc_id: str,
    record: dict
) -> None:

    collection = repo("weather_latest")

    existing = collection.get(loc_id)

    if existing:

        collection.update(
            loc_id,
            {
                k: v
                for k, v in record.items()
                if k != "_id"
            },
        )

    else:

        collection.insert({
            "_id": loc_id,
            **record,
        })


# ---------------------------------------------------------------------
# REFRESH ALL LOCATIONS
# ---------------------------------------------------------------------

async def refresh_all(
    force: bool = False
) -> dict:

    import httpx

    locs = locations()

    results = []

    # Sequential requests reduce the chance of triggering
    # Open-Meteo rate limits.
    #
    # A one-second interval is maintained between locations.

    async with httpx.AsyncClient(
        timeout=get_settings().http_timeout_s
    ) as client:

        for index, loc in enumerate(locs):

            if index > 0:
                await asyncio.sleep(1)

            try:

                result = await refresh_location(
                    loc,
                    force,
                    client,
                )

                results.append(result)

            except Exception as e:  # noqa: BLE001

                log.exception(
                    "Unexpected weather refresh error for %s",
                    loc["name"],
                )

                results.append(e)

    # -------------------------------------------------------------
    # 6. BUILD REFRESH SUMMARY
    # -------------------------------------------------------------

    summary = {
        "fresh": 0,
        "stale": 0,
        "unavailable": 0,
        "errors": 0,
    }

    for result in results:

        if isinstance(result, Exception):

            summary["errors"] += 1

        else:

            status = effective_status(result)

            summary[status] += 1

    # -------------------------------------------------------------
    # 7. UPDATE WEATHER ALERTS
    # -------------------------------------------------------------

    evaluate_alerts()

    return {
        "locations": len(locs),
        **summary,
        "refreshed_at": utcnow().isoformat(),
    }


# ---------------------------------------------------------------------
# GET ONE LOCATION READING
# ---------------------------------------------------------------------

def get_reading(
    loc_id: str
) -> dict:

    reading = repo("weather_latest").get(loc_id)

    if not reading:

        loc = next(
            (
                l for l in locations()
                if l["id"] == loc_id
            ),
            None,
        )

        if not loc:
            raise NotFound("unknown weather location")

        return {
            "location_id": loc_id,
            "name": loc["name"],
            "state": loc["state"],
            "lat": loc["lat"],
            "lon": loc["lon"],
            "status": "unavailable",
            "last_success_at": None,
            "temperature_c": None,
            "humidity_pct": None,
            "wind_kmh": None,
            "precip_now_mm": None,
            "rain_past_24h_mm": None,
            "rain_next_24h_mm": None,
            "rain_prob_max_next_24h_pct": None,
            "forecast_series": [],
            "risk": assess_weather_risk(None, None),
            "note": (
                "No successful fetch yet. "
                "Not treated as safe weather."
            ),
        }

    reading["status"] = effective_status(reading)

    reading["risk"] = assess_weather_risk(
        reading.get("rain_past_24h_mm"),
        reading.get("rain_next_24h_mm"),
        reading.get("precip_now_mm"),
        stale=reading["status"] != "fresh",
        rain_prob_max=reading.get(
            "rain_prob_max_next_24h_pct"
        ),
    )

    return reading


# ---------------------------------------------------------------------
# GET ALL LOCATION READINGS
# ---------------------------------------------------------------------

def all_readings(
    include_series: bool = False
) -> list[dict]:

    output = []

    for loc in locations():

        reading = get_reading(loc["id"])

        reading.setdefault("lat", loc["lat"])
        reading.setdefault("lon", loc["lon"])
        reading.setdefault("kind", loc["kind"])

        if not include_series:
            reading = {
                k: v
                for k, v in reading.items()
                if k != "forecast_series"
            }

        output.append(reading)

    return output


# ---------------------------------------------------------------------
# READINGS WITH RISK
# ---------------------------------------------------------------------

def latest_readings_with_risk() -> list[dict]:

    try:
        return all_readings()

    except Exception:  # noqa: BLE001

        log.exception(
            "Could not load latest weather readings"
        )

        return []


# ---------------------------------------------------------------------
# NEAREST WEATHER RISK
# ---------------------------------------------------------------------

def nearest_weather_level(
    lat: float,
    lon: float,
    max_km: float = 80
) -> str | None:

    best = None
    best_distance = 1e9

    for reading in latest_readings_with_risk():

        distance = haversine_km(
            lat,
            lon,
            reading["lat"],
            reading["lon"],
        )

        if (
            distance < best_distance
            and reading["risk"]["level"] != "unknown"
        ):

            best = reading["risk"]["level"]
            best_distance = distance

    return (
        best
        if best_distance <= max_km
        else None
    )


# ---------------------------------------------------------------------
# WEATHER ALERTS
# ---------------------------------------------------------------------

def evaluate_alerts() -> None:
    """Create rainfall and data-quality alerts."""

    for reading in latest_readings_with_risk():

        level = reading["risk"]["level"]

        rainfall_key = (
            f"rain:{reading['location_id']}"
        )

        if level in ("high", "critical"):

            alerts.raise_alert(
                "critical" if level == "critical" else "high",
                "heavy_rainfall",
                (
                    f"{level.title()} rainfall risk - "
                    f"{reading['name']}"
                ),
                " ".join(
                    reading["risk"]["reasons"][:3]
                ),
                "weather_rule_engine (Open-Meteo)",
                rainfall_key,
                {
                    "location_id": reading["location_id"]
                },
            )

        else:

            alerts.resolve_by_key(
                rainfall_key,
                f"rainfall risk now {level}",
            )

        # Data-quality alert.
        data_quality_key = (
            f"wx_dq:{reading['location_id']}"
        )

        if reading["status"] in (
            "stale",
            "unavailable",
        ):

            alerts.raise_alert(
                "warning",
                "data_quality",
                (
                    f"Weather data {reading['status']} - "
                    f"{reading['name']}"
                ),
                (
                    "Last successful update: "
                    f"{reading.get('last_success_at') or 'never'}. "
                    "Risk for this area is not assumed to be low."
                ),
                "weather_service",
                data_quality_key,
                {
                    "location_id": reading["location_id"]
                },
            )

        else:

            alerts.resolve_by_key(
                data_quality_key,
                "weather data fresh again",
            )


# ---------------------------------------------------------------------
# HISTORICAL WEATHER ARCHIVE
# ---------------------------------------------------------------------

async def historical(
    loc_id: str,
    days: int = 30
) -> dict:
    """Fetch and cache daily historical rainfall and temperature."""

    loc = next(
        (
            l for l in locations()
            if l["id"] == loc_id
        ),
        None,
    )

    if not loc:
        raise NotFound("unknown weather location")

    days = max(
        1,
        min(days, 365),
    )

    # Open-Meteo archive data may lag by approximately two days.
    end = date.today() - timedelta(days=2)

    start = end - timedelta(
        days=days - 1
    )

    cached = {
        d["date"]: d
        for d in repo("historical_weather").find(
            {
                "location_id": loc_id,
                "date": {
                    "$gte": start.isoformat(),
                    "$lte": end.isoformat(),
                },
            },
            limit=1000,
        )
    }

    error = None

    if len(cached) < days:

        try:

            payload = await om.fetch_history(
                loc["lat"],
                loc["lon"],
                start.isoformat(),
                end.isoformat(),
            )

            daily = payload.get("daily", {})

            for timestamp, precipitation, temperature in zip(
                daily.get("time", []),
                daily.get("precipitation_sum", []),
                daily.get("temperature_2m_mean", []),
            ):

                if timestamp in cached:
                    continue

                document = {
                    "location_id": loc_id,
                    "date": timestamp,
                    "precip_mm": precipitation,
                    "temp_mean_c": temperature,
                    "source": "Open-Meteo archive",
                }

                try:

                    cached[timestamp] = (
                        repo("historical_weather").insert(
                            document
                        )
                    )

                except Exception:  # noqa: BLE001

                    cached[timestamp] = document

        except Exception as e:  # noqa: BLE001

            error = (
                f"{type(e).__name__}: {str(e)[:160]}"
            )

            log.warning(
                "Historical weather fetch failed for %s: %s",
                loc["name"],
                error,
            )

    series = [
        {
            "date": timestamp,
            "precip_mm": value.get("precip_mm"),
            "temp_mean_c": value.get("temp_mean_c"),
        }
        for timestamp, value in sorted(cached.items())
    ]

    return {
        "location": loc,
        "series": series,
        "requested_days": days,
        "available_days": len(series),
        "error": error,
        "note": (
            "Missing days are left out, never filled with zero."
            if len(series) < days
            else None
        ),
        "source": "Open-Meteo historical archive",
    }

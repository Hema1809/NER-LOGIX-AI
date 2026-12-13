
"""Open-Meteo client + pure parsing/freshness logic."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings
from app.utils.helpers import utcnow

log = logging.getLogger("ner.weather")

HOURLY = "temperature_2m,relative_humidity_2m,precipitation,precipitation_probability,wind_speed_10m"
CURRENT = "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m"


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _sum_ignoring_none(values: list) -> tuple[float | None, int]:
    nums = [float(v) for v in values if isinstance(v, (int, float))]
    return (round(sum(nums), 2) if nums else None), len(nums)


def parse_forecast(payload: dict, now: datetime | None = None) -> dict:
    now = (now or utcnow()).astimezone(timezone.utc)
    cur = payload.get("current") or {}
    h = payload.get("hourly") or {}

    times = [
        datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
        for t in h.get("time", [])
    ]

    prec = h.get("precipitation", [])
    prob = h.get("precipitation_probability", [])
    hour_floor = now.replace(minute=0, second=0, microsecond=0)

    past_idx = [
        i for i, t in enumerate(times)
        if hour_floor - timedelta(hours=24) < t <= hour_floor
    ]
    next_idx = [
        i for i, t in enumerate(times)
        if hour_floor < t <= hour_floor + timedelta(hours=24)
    ]

    past_sum, past_n = _sum_ignoring_none(
        [prec[i] for i in past_idx if i < len(prec)]
    )
    next_sum, next_n = _sum_ignoring_none(
        [prec[i] for i in next_idx if i < len(prec)]
    )

    probs = [
        prob[i] for i in next_idx
        if i < len(prob) and isinstance(prob[i], (int, float))
    ]

    warnings = []

    if past_n < 18:
        if past_sum is not None:
            warnings.append(
                f"Only {past_n}/24 hourly past values present; past-24h total withheld."
            )
        past_sum = None

    if next_n < 18:
        if next_sum is not None:
            warnings.append(
                f"Only {next_n}/24 hourly forecast values present; next-24h total withheld."
            )
        next_sum = None

    forecast_series = [
        {
            "time": times[i].isoformat(),
            "precip_mm": _num(prec[i]) if i < len(prec) else None,
            "prob_pct": _num(prob[i]) if i < len(prob) else None,
            "temp_c": _num(h.get("temperature_2m", [])[i])
            if i < len(h.get("temperature_2m", [])) else None,
        }
        for i in range(len(times))
        if hour_floor <= times[i] <= hour_floor + timedelta(hours=48)
    ]

    daily = payload.get("daily") or {}
    today = now.date().isoformat()

    daily_precip = [
        {"date": t, "mm": _num(v)}
        for t, v in zip(
            daily.get("time", []),
            daily.get("precipitation_sum", [])
        )
        if t < today
    ]

    return {
        "daily_precip": daily_precip,
        "temperature_c": _num(cur.get("temperature_2m")),
        "humidity_pct": _num(cur.get("relative_humidity_2m")),
        "wind_kmh": _num(cur.get("wind_speed_10m")),
        "precip_now_mm": _num(cur.get("precipitation")),
        "rain_past_24h_mm": past_sum,
        "rain_next_24h_mm": next_sum,
        "rain_prob_max_next_24h_pct": max(probs) if probs else None,
        "observed_at": cur.get("time"),
        "forecast_series": forecast_series,
        "elevation_m": _num(payload.get("elevation")),
        "warnings": warnings,
    }


async def fetch_weather(lat: float, lon: float, client=None) -> dict:
    """Fetch current weather, short forecast and daily rainfall history."""
    import httpx

    s = get_settings()

    params = {
        "latitude": lat,
        "longitude": lon,
        "current": CURRENT,
        "hourly": HOURLY,
        "past_days": 2,
        "forecast_days": 3,
        "timezone": "UTC",
        "wind_speed_unit": "kmh",
        "daily": "precipitation_sum",
    }

    own = client is None
    client = client or httpx.AsyncClient(timeout=s.http_timeout_s)

    try:
        for attempt in range(3):
            try:
                response = await client.get(s.open_meteo_url, params=params)

                if response.status_code == 429:
                    delay = 15 * (attempt + 1)
                    log.warning(
                        "Open-Meteo rate limit for %.4f, %.4f. Waiting %s seconds.",
                        lat, lon, delay
                    )
                    if attempt < 2:
                        await asyncio.sleep(delay)
                        continue

                response.raise_for_status()
                return response.json()

            except httpx.HTTPStatusError:
                raise

        raise RuntimeError("Open-Meteo request failed after retries")

    finally:
        if own:
            await client.aclose()


async def fetch_history(
    lat: float, lon: float, start: str, end: str, client=None
) -> dict:
    import httpx

    s = get_settings()

    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start,
        "end_date": end,
        "daily": "precipitation_sum,temperature_2m_mean",
        "timezone": "UTC",
    }

    own = client is None
    client = client or httpx.AsyncClient(timeout=s.http_timeout_s)

    try:
        response = await client.get(s.open_meteo_archive_url, params=params)
        response.raise_for_status()
        return response.json()
    finally:
        if own:
            await client.aclose()


def freshness(
    fetched_at: datetime | None,
    stale_after_s: int,
    now: datetime | None = None
) -> str:
    if fetched_at is None:
        return "unavailable"

    now = now or utcnow()

    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=timezone.utc)

    return (
        "fresh"
        if (now - fetched_at).total_seconds() <= stale_after_s
        else "stale"
    )


def resolve_reading(
    new_reading: dict | None,
    error: str | None,
    previous: dict | None,
    stale_after_s: int,
    now: datetime | None = None
) -> dict:
    now = now or utcnow()

    if new_reading is not None:
        return {
            **new_reading,
            "status": "fresh",
            "fetched_at": now,
            "last_success_at": now,
            "error": None,
        }

    if previous and previous.get("last_success_at"):
        last = previous["last_success_at"]
        out = {
            k: v for k, v in previous.items()
            if k != "_id"
        }
        out.update({
            "status": "stale",
            "error": error,
            "fetched_at": last,
            "last_success_at": last,
            "last_attempt_at": now,
        })
        return out

    return {
        "status": "unavailable",
        "fetched_at": None,
        "last_success_at": None,
        "last_attempt_at": now,
        "error": error,
        "temperature_c": None,
        "humidity_pct": None,
        "wind_kmh": None,
        "precip_now_mm": None,
        "rain_past_24h_mm": None,
        "rain_next_24h_mm": None,
        "rain_prob_max_next_24h_pct": None,
        "forecast_series": [],
    }

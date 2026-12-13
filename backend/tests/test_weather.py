import json
from datetime import datetime, timedelta, timezone

from app.weather.open_meteo import freshness, parse_forecast, resolve_reading
from app.weather.risk import assess_weather_risk, rainfall_category

NOW = datetime(2026, 7, 10, 12, 30, tzinfo=timezone.utc)


def _payload(past_missing=0, next_missing=0, start=None):
    start = start or datetime(2026, 7, 9, 0)
    times = [(start + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(24 * 3)]
    prec = [1.0] * len(times)  # 1 mm per hour
    prob = [50] * len(times)
    for i in range(past_missing):
        prec[12 + i] = None
    for i in range(next_missing):
        prec[40 + i] = None
    return {"elevation": 1496.0, "current": {"time": "2026-07-10T12:15", "temperature_2m": 19.2, "relative_humidity_2m": 90,
                                              "precipitation": 0.0, "wind_speed_10m": 7.1},
            "hourly": {"time": times, "precipitation": prec, "precipitation_probability": prob, "temperature_2m": [18.0] * len(times)}}


def test_parse_sums_24h_windows():
    r = parse_forecast(_payload(), NOW)
    assert r["rain_past_24h_mm"] == 24.0 and r["rain_next_24h_mm"] == 24.0
    assert r["precip_now_mm"] == 0.0  # genuine zero stays zero
    assert r["rain_prob_max_next_24h_pct"] == 50


def test_missing_hourly_values_withhold_total_not_zero():
    r = parse_forecast(_payload(past_missing=10), NOW)
    assert r["rain_past_24h_mm"] is None
    assert r["warnings"]


def test_missing_current_values_are_none_not_zero():
    p = _payload()
    p["current"] = {}
    r = parse_forecast(p, NOW)
    assert r["temperature_c"] is None and r["humidity_pct"] is None and r["precip_now_mm"] is None


def test_unavailable_when_no_previous_reading():
    out = resolve_reading(None, "timeout", None, 3600, NOW)
    assert out["status"] == "unavailable"
    assert out["temperature_c"] is None and out["rain_past_24h_mm"] is None
    assert out["fetched_at"] is None


def test_stale_when_previous_reading_exists():
    prev = {"temperature_c": 20.0, "rain_past_24h_mm": 5.0, "last_success_at": NOW - timedelta(hours=5), "fetched_at": NOW - timedelta(hours=5)}
    out = resolve_reading(None, "HTTP 503", prev, 3600, NOW)
    assert out["status"] == "stale" and out["temperature_c"] == 20.0
    assert out["last_success_at"] == NOW - timedelta(hours=5)
    assert out["error"] == "HTTP 503"


def test_fresh_on_success():
    out = resolve_reading({"temperature_c": 1.0}, None, None, 3600, NOW)
    assert out["status"] == "fresh" and out["last_success_at"] == NOW


def test_freshness_thresholds():
    assert freshness(None, 100, NOW) == "unavailable"
    assert freshness(NOW - timedelta(seconds=50), 100, NOW) == "fresh"
    assert freshness(NOW - timedelta(seconds=500), 100, NOW) == "stale"


def test_unavailable_weather_is_not_safe():
    r = assess_weather_risk(None, None)
    assert r["level"] == "unknown" and r["score"] is None


def test_partial_data_is_flagged_not_zero_filled():
    r = assess_weather_risk(None, 130.0)
    assert r["level"] in ("high", "critical")
    assert any("unavailable" in x for x in r["reasons"])


def test_levels_and_stale_warning():
    assert assess_weather_risk(2.0, 3.0)["level"] == "low"
    assert assess_weather_risk(210.0, 10.0)["level"] == "critical"
    s = assess_weather_risk(70.0, 70.0, stale=True)
    assert s["stale"] and any("STALE" in x for x in s["reasons"])
    assert rainfall_category(120) == "very_heavy" and rainfall_category(None) == "unknown"


def test_daily_precip_parsed_for_complete_days_only():
    p = _payload()
    p["daily"] = {"time": ["2026-07-08", "2026-07-09", "2026-07-10", "2026-07-11"], "precipitation_sum": [5.0, None, 7.0, 9.0]}
    r = parse_forecast(p, NOW)
    assert [d["date"] for d in r["daily_precip"]] == ["2026-07-08", "2026-07-09"]  # today and future excluded
    assert r["daily_precip"][1]["mm"] is None  # missing stays None, not 0

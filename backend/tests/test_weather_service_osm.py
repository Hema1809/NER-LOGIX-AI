import asyncio
from datetime import timedelta

import pytest

from app.gis import osm
from app.repositories import repo
from app.services import alerts, weather_service as ws
from app.utils.helpers import utcnow
from app.weather import open_meteo as om
from test_weather import _payload

LOC = {"id": "shillong", "name": "Shillong", "state": "Meghalaya", "lat": 25.5788, "lon": 91.8933, "kind": "state_capital"}


def live_payload():
    """Payload anchored on the real current time so the past/next 24 h windows overlap `now`."""
    from datetime import timezone
    start = (utcnow().astimezone(timezone.utc) - timedelta(hours=36)).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    return _payload(start=start)


def run(c):
    return asyncio.run(c)


def test_timeout_without_prior_reading_is_unavailable(monkeypatch):
    async def boom(*a, **k):
        raise TimeoutError("simulated timeout")
    monkeypatch.setattr(om, "fetch_weather", boom)
    rec = run(ws.refresh_location(LOC, force=True))
    assert rec["status"] == "unavailable" and rec["temperature_c"] is None and "TimeoutError" in rec["error"]
    assert repo("weather_snapshots").count() == 0  # failures are not stored as observations
    r = ws.get_reading("shillong")
    assert r["status"] == "unavailable" and r["risk"]["level"] == "unknown"


def test_success_then_failure_becomes_stale_and_keeps_last_values(monkeypatch):
    async def ok(*a, **k):
        return live_payload()
    monkeypatch.setattr(om, "fetch_weather", ok)
    good = run(ws.refresh_location(LOC, force=True))
    assert good["status"] == "fresh" and repo("weather_snapshots").count() == 1
    async def boom(*a, **k):
        raise ConnectionError("network down")
    monkeypatch.setattr(om, "fetch_weather", boom)
    bad = run(ws.refresh_location(LOC, force=True))
    assert bad["status"] == "stale" and bad["temperature_c"] == good["temperature_c"]
    assert bad["last_success_at"] == good["last_success_at"] and "ConnectionError" in bad["error"]
    assert repo("weather_snapshots").count() == 1
    assert ws.get_reading("shillong")["status"] == "stale"


def test_old_reading_is_stale_even_without_a_failed_fetch():
    repo("weather_latest").insert({"_id": "shillong", "location_id": "shillong", "name": "Shillong", "state": "Meghalaya", "lat": 25.5, "lon": 91.8, "status": "fresh",
                                    "last_success_at": utcnow() - timedelta(hours=30), "rain_past_24h_mm": 5.0, "rain_next_24h_mm": 1.0, "forecast_series": []})
    r = ws.get_reading("shillong")
    assert r["status"] == "stale" and r["risk"]["stale"] is True


def test_cache_ttl_prevents_refetch(monkeypatch):
    calls = {"n": 0}
    async def ok(*a, **k):
        calls["n"] += 1
        return live_payload()
    monkeypatch.setattr(om, "fetch_weather", ok)
    run(ws.refresh_location(LOC, force=True))
    again = run(ws.refresh_location(LOC, force=False))
    assert calls["n"] == 1 and again["from_cache"] is True
    run(ws.refresh_location(LOC, force=True))
    assert calls["n"] == 2


def test_alerts_raised_for_heavy_rain_and_for_missing_data(monkeypatch):
    async def ok(*a, **k):
        p = live_payload()
        p["hourly"]["precipitation"] = [6.0] * len(p["hourly"]["time"])  # 144 mm per 24h
        return p
    monkeypatch.setattr(om, "fetch_weather", ok)
    run(ws.refresh_location(LOC, force=True))
    ws.evaluate_alerts()
    open_ = alerts.list_alerts(status="open")
    assert any(a["category"] == "heavy_rainfall" and "Shillong" in a["title"] for a in open_)
    assert any(a["category"] == "data_quality" for a in open_)  # the 7 other capitals have no data
    # alert de-duplication: re-evaluating does not duplicate
    n = len(open_)
    ws.evaluate_alerts()
    assert len(alerts.list_alerts(status="open")) == n


def test_nearest_weather_level_ignores_unknown(monkeypatch):
    assert ws.nearest_weather_level(25.5, 91.9) is None


def test_history_failure_returns_empty_series_not_zeros(monkeypatch):
    async def boom(*a, **k):
        raise TimeoutError("x")
    monkeypatch.setattr(om, "fetch_history", boom)
    out = run(ws.historical("shillong", 10))
    assert out["series"] == [] and out["error"] and out["available_days"] == 0


# ------------------------------- OSM parsing ----------------------------------------------------------
OVERPASS = {"elements": [
    {"type": "node", "id": 1, "lat": 25.0, "lon": 91.000}, {"type": "node", "id": 2, "lat": 25.0, "lon": 91.001},
    {"type": "node", "id": 3, "lat": 25.0, "lon": 91.002}, {"type": "node", "id": 4, "lat": 25.001, "lon": 91.001},
    {"type": "node", "id": 5, "lat": 25.0, "lon": 91.030},
    {"type": "way", "id": 100, "nodes": [1, 2, 3, 5], "tags": {"highway": "secondary", "name": "Main Rd", "surface": "asphalt", "maxspeed": "40"}},
    {"type": "way", "id": 101, "nodes": [2, 4], "tags": {"highway": "track"}},
    {"type": "way", "id": 102, "nodes": [1, 3], "tags": {"highway": "footway"}},
    {"type": "node", "id": 9, "lat": 25.1, "lon": 91.1, "tags": {"place": "village", "name": "Testpur", "population": "250"}},
    {"type": "node", "id": 10, "lat": 25.2, "lon": 91.2, "tags": {"amenity": "fuel", "name": "Test Fuel"}},
    {"type": "node", "id": 11, "lat": 25.3, "lon": 91.3, "tags": {"amenity": "charging_station"}},
    {"type": "way", "id": 12, "center": {"lat": 25.4, "lon": 91.4}, "tags": {"amenity": "hospital", "name": "Test Hospital"}, "nodes": []},
]}


def test_osm_roads_split_at_junctions_and_skip_footways():
    segs = osm.parse_overpass_roads(OVERPASS)
    assert not any(s["osm_way_id"] == 102 for s in segs)  # footway ignored
    way100 = sorted((s for s in segs if s["osm_way_id"] == 100), key=lambda s: s["_id"])
    # node 2 is shared with way 101 -> junction -> way 100 is split there; segments connect end-to-start
    assert [(s["u"], s["v"]) for s in way100][0] == ("1", "2")
    assert way100[-1]["v"] == "5" and way100[0]["maxspeed_kmh"] == 40.0 and way100[0]["status"] == "unknown"
    assert all(s["length_m"] > 0 and s["geometry"]["type"] == "LineString" for s in segs)


def test_osm_long_ways_are_chunked_and_graph_stays_connected():
    from app.routing.engine import search
    from app.routing.graph import RoadGraph
    segs = osm.parse_overpass_roads(OVERPASS, max_chunk_m=500)
    g = RoadGraph.from_segments(segs)
    assert search(g, "1", "5", "shortest").found  # connectivity preserved through chunking/junction splits
    assert search(g, "4", "5", "shortest").found


def test_osm_pois_parsed_with_unknown_availability():
    p = osm.parse_overpass_pois(OVERPASS)
    assert p["hospitals"][0]["name"] == "Test Hospital" and p["hospitals"][0]["lat"] == 25.4
    assert p["fuel"][0]["provenance"] == "mapped" and p["fuel"][0]["availability"]["status"] == "unknown"
    assert p["ev"][0]["availability"]["status"] == "unknown"
    assert p["settlements"][0]["population"] == 250 and p["settlements"][0]["population_source"] == "OSM population tag"


def test_overpass_queries_are_bboxed():
    assert "(25.0,91.0,25.5,91.5)" in osm.roads_query(25.0, 91.0, 25.5, 91.5)
    assert "charging_station" in osm.pois_query(25.0, 91.0, 25.5, 91.5)

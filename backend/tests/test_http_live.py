"""Real HTTP-layer tests (serialisation, status codes, auth headers, validation). They need the real FastAPI + httpx
(`pip install -r requirements.txt`) and are SKIPPED otherwise. The author's build sandbox had neither, so these were
NOT executed there - run them on your machine: `pytest tests/test_http_live.py -v`."""
import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


def _admin(client):
    r = client.post("/api/auth/setup", json={"setup_token": "test-setup-token", "username": "admin1", "password": "correct-horse-battery"})
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/login", json={"username": "admin1", "password": "correct-horse-battery"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_protected_routes_reject_anonymous(client):
    for path in ("/api/dashboard", "/api/incidents", "/api/weather", "/api/users", "/api/plans"):
        assert client.get(path).status_code == 401, path


def test_setup_wrong_token_rejected(client):
    r = client.post("/api/auth/setup", json={"setup_token": "wrong", "username": "mallory", "password": "correct-horse-battery"})
    assert r.status_code in (401, 403)


def test_login_and_me(client):
    h = _admin(client)
    me = client.get("/api/auth/me", headers=h)
    assert me.status_code == 200 and me.json()["role"] == "admin" and "password_hash" not in me.text


def test_validation_error_is_422(client):
    h = _admin(client)
    r = client.post("/api/reports", headers=h, json={"report_type": "landslide", "lat": 999, "lon": 0, "description": "x"})
    assert r.status_code == 422


def test_weather_without_data_is_unavailable_not_zero(client):
    h = _admin(client)
    items = client.get("/api/weather", headers=h).json()["items"]
    assert items and all(i["status"] == "unavailable" and i["rain_past_24h_mm"] is None for i in items)


def test_dashboard_and_analytics_after_demo(client):
    h = _admin(client)
    assert client.post("/api/admin/demo/load", headers=h).status_code == 200
    d = client.get("/api/dashboard", headers=h).json()
    assert d["has_simulation_data"] is True
    assert client.get("/api/analytics/village_priority/csv", headers=h).status_code == 200
    pdf = client.get("/api/analytics/village_priority/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")


def test_viewer_cannot_verify_or_approve(client):
    h = _admin(client)
    client.post("/api/users", headers=h, json={"username": "viewer1", "password": "another-long-password", "role": "viewer"})
    t = client.post("/api/auth/login", json={"username": "viewer1", "password": "another-long-password"}).json()["access_token"]
    v = {"Authorization": "Bearer " + t}
    assert client.post("/api/plans/x/approve", headers=v, json={"approve": True}).status_code == 403
    assert client.post("/api/reports", headers=v, json={"report_type": "landslide", "lat": 26, "lon": 92, "description": "valid text"}).status_code == 403

"""Test fixtures. Tests use the in-memory DB backend; NO external network calls are made.
All data created here is TEST DATA and is never shipped as application data."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_BACKEND"] = "memory"
os.environ["JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["SETUP_TOKEN"] = "test-setup-token"
os.environ["APP_ENV"] = "test"

import pytest  # noqa: E402

from app.database import client  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    client.reset_for_tests()
    from app.config import get_settings
    get_settings.cache_clear()
    yield


def seg(i, u, v, ulat, ulon, vlat, vlon, road_class="secondary", status="open", **kw):
    from app.gis.geo import haversine_km
    return {"_id": f"s{i}", "u": u, "v": v, "road_class": road_class, "status": status,
            "length_m": haversine_km(ulat, ulon, vlat, vlon) * 1000,
            "geometry": {"type": "LineString", "coordinates": [[ulon, ulat], [vlon, vlat]]}, "surface": kw.pop("surface", "asphalt"),
            "gradient_pct": kw.pop("gradient_pct", 5.0), **kw}


def grid_segments():
    """A-B-C along the south (short), A-D-E-C along the north (longer detour), plus B-E cross link.

        D(0.02,0)---E(0.02,0.02)
        |            |
        A(0,0)--B(0,0.01)--C(0,0.02)      (B-E link not present: keep it simple)
    """
    return [
        seg(1, "A", "B", 25.0, 91.00, 25.0, 91.01),
        seg(2, "B", "C", 25.0, 91.01, 25.0, 91.02),
        seg(3, "A", "D", 25.0, 91.00, 25.02, 91.00),
        seg(4, "D", "E", 25.02, 91.00, 25.02, 91.02),
        seg(5, "E", "C", 25.02, 91.02, 25.0, 91.02),
    ]


@pytest.fixture
def graph():
    from app.routing.graph import RoadGraph
    return RoadGraph.from_segments(grid_segments())

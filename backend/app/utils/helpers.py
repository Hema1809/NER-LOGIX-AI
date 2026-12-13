"""Small shared helpers: ids, time, GeoJSON points, serialisation."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return as_aware(value)
    try:
        return as_aware(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def point(lat: float, lon: float) -> dict:
    """GeoJSON Point (note: GeoJSON order is [lon, lat])."""
    return {"type": "Point", "coordinates": [float(lon), float(lat)]}


def with_location(doc: dict, lat: float, lon: float) -> dict:
    doc["lat"] = float(lat)
    doc["lon"] = float(lon)
    doc["location"] = point(lat, lon)
    return doc


def to_public(obj: Any) -> Any:
    """Convert a DB document into JSON-safe form: _id -> id, datetimes -> ISO strings."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "_id":
                out["id"] = to_public(v)
            elif k in ("password_hash",):
                continue
            else:
                out[k] = to_public(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [to_public(v) for v in obj]
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return obj

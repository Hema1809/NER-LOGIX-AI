"""Generic repository over a collection. Services never touch collections directly."""
from __future__ import annotations

import math
from typing import Any

from app.core.errors import Conflict, NotFound
from app.database.client import get_db, guard, is_mongo
from app.utils.helpers import new_id, utcnow


def geo_near_filter(lat: float, lon: float, radius_km: float, field: str = "location") -> dict:
    """Proximity pre-filter. MongoDB: $geoWithin/$centerSphere on the 2dsphere index.
    Memory backend: lat/lon bounding box. Callers must still post-filter with haversine."""
    if is_mongo():
        return {field: {"$geoWithin": {"$centerSphere": [[lon, lat], radius_km / 6378.1]}}}
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(0.1, math.cos(math.radians(lat))))
    return {"lat": {"$gte": lat - dlat, "$lte": lat + dlat}, "lon": {"$gte": lon - dlon, "$lte": lon + dlon}}


class Repository:
    def __init__(self, name: str):
        self.name = name

    @property
    def col(self):
        return get_db()[self.name]

    @guard
    def insert(self, doc: dict) -> dict:
        doc = dict(doc)
        doc.setdefault("_id", new_id())
        now = utcnow()
        doc.setdefault("created_at", now)
        doc["updated_at"] = now
        try:
            self.col.insert_one(doc)
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "DuplicateKeyError":
                raise Conflict(f"Duplicate record in {self.name}") from e
            raise
        return doc

    @guard
    def get(self, _id: str, required: bool = False) -> dict | None:
        d = self.col.find_one({"_id": _id})
        if d is None and required:
            raise NotFound(f"{self.name} record '{_id}' not found")
        return d

    @guard
    def find_one(self, filt: dict | None = None, sort: list | None = None) -> dict | None:
        return self.col.find_one(filt or {}, sort=sort) if sort else self.col.find_one(filt or {})

    @guard
    def find(self, filt: dict | None = None, sort: list | None = None, skip: int = 0, limit: int = 200) -> list[dict]:
        cur = self.col.find(filt or {})
        if sort:
            cur = cur.sort(sort)
        if skip:
            cur = cur.skip(skip)
        if limit:
            cur = cur.limit(limit)
        return list(cur)

    @guard
    def count(self, filt: dict | None = None) -> int:
        return self.col.count_documents(filt or {})

    @guard
    def update(self, _id: str, patch: dict | None = None, *, push: dict | None = None, inc: dict | None = None, unset: list | None = None) -> dict:
        upd: dict[str, Any] = {"$set": {**(patch or {}), "updated_at": utcnow()}}
        if push:
            upd["$push"] = push
        if inc:
            upd["$inc"] = inc
        if unset:
            upd["$unset"] = {k: "" for k in unset}
        r = self.col.update_one({"_id": _id}, upd)
        if r.matched_count == 0:
            raise NotFound(f"{self.name} record '{_id}' not found")
        return self.col.find_one({"_id": _id})

    @guard
    def upsert(self, filt: dict, doc: dict) -> None:
        now = utcnow()
        self.col.update_one(filt, {"$set": {**doc, "updated_at": now}, "$setOnInsert": {"_id": new_id(), "created_at": now}}, upsert=True)

    @guard
    def delete(self, _id: str) -> bool:
        return self.col.delete_one({"_id": _id}).deleted_count > 0

    @guard
    def delete_many(self, filt: dict) -> int:
        return self.col.delete_many(filt).deleted_count

    @guard
    def distinct(self, key: str, filt: dict | None = None) -> list:
        return self.col.distinct(key, filt or {})


def repo(name: str) -> Repository:
    return Repository(name)

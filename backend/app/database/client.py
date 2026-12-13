"""Database access. MongoDB is the primary backend; 'memory' is for tests/demo only.

There is deliberately NO silent fallback from MongoDB to memory: if MongoDB is down the API
answers 503 so the operator knows data is not being persisted."""
from __future__ import annotations

import logging
from typing import Any

from app.config import get_settings
from app.core.errors import DatabaseUnavailable
from app.database.memory import MemoryDatabase

log = logging.getLogger("ner.db")
_client: Any = None
_memory: MemoryDatabase | None = None


def get_db():
    global _client, _memory
    s = get_settings()
    if s.db_backend == "memory":
        if _memory is None:
            _memory = MemoryDatabase()
        return _memory
    if _client is None:
        try:
            from pymongo import MongoClient
        except ImportError as e:  # pragma: no cover
            raise DatabaseUnavailable("pymongo is not installed") from e
        _client = MongoClient(s.mongo_uri, serverSelectionTimeoutMS=s.mongo_timeout_ms, tz_aware=True)
    return _client[s.mongo_db]


def is_mongo() -> bool:
    return get_settings().db_backend != "memory"


def reset_for_tests() -> None:
    global _client, _memory
    _client = None
    _memory = MemoryDatabase()


def ping() -> dict:
    s = get_settings()
    if s.db_backend == "memory":
        return {"ok": True, "backend": "memory", "note": "in-memory store (not persistent)"}
    try:
        get_db().command("ping")
        return {"ok": True, "backend": "mongodb", "database": s.mongo_db}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "backend": "mongodb", "error": str(e)[:300]}


def guard(fn):
    """Decorator: translate pymongo connectivity failures into DatabaseUnavailable."""
    from functools import wraps

    @wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa: BLE001
            name = type(e).__name__
            if name in ("ServerSelectionTimeoutError", "AutoReconnect", "NetworkTimeout", "ConnectionFailure"):
                log.error("MongoDB unavailable: %s", e)
                raise DatabaseUnavailable("MongoDB is not reachable. Is the MongoDB service running?") from e
            raise

    return wrapper

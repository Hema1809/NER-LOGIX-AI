"""Application settings, read from environment variables (and an optional .env file).

No secret has a hard-coded default. JWT_SECRET and SETUP_TOKEN must be provided by the
operator (see scripts/generate_env.py)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # python-dotenv optional at import time
        return
    for p in (BACKEND_DIR / ".env", PROJECT_DIR / ".env"):
        if p.exists():
            load_dotenv(p, override=False)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_env: str
    db_backend: str  # "mongo" (default) or "memory" (tests / offline demo only)
    mongo_uri: str
    mongo_db: str
    mongo_timeout_ms: int
    jwt_secret: str
    jwt_expire_minutes: int
    setup_token: str
    cors_origins: tuple
    open_meteo_url: str
    open_meteo_archive_url: str
    open_meteo_elevation_url: str
    overpass_url: str
    osrm_url: str
    http_timeout_s: float
    weather_cache_ttl_s: int
    weather_stale_after_s: int
    weather_auto_refresh_s: int
    upload_dir: Path
    data_dir: Path
    max_upload_bytes: int


@lru_cache
def get_settings() -> Settings:
    _load_dotenv()
    g = os.environ.get
    return Settings(
        app_env=g("APP_ENV", "development"),
        db_backend=g("DB_BACKEND", "mongo").lower(),
        mongo_uri=g("MONGO_URI", "mongodb://localhost:27017"),
        mongo_db=g("MONGO_DB", "ner_logix"),
        mongo_timeout_ms=_int("MONGO_TIMEOUT_MS", 3000),
        jwt_secret=g("JWT_SECRET", ""),
        jwt_expire_minutes=_int("JWT_EXPIRE_MINUTES", 480),
        setup_token=g("SETUP_TOKEN", ""),
        cors_origins=tuple(
            o.strip() for o in g("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()
        ),
        open_meteo_url=g("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast"),
        open_meteo_archive_url=g("OPEN_METEO_ARCHIVE_URL", "https://archive-api.open-meteo.com/v1/archive"),
        open_meteo_elevation_url=g("OPEN_METEO_ELEVATION_URL", "https://api.open-meteo.com/v1/elevation"),
        overpass_url=g("OVERPASS_URL", "https://overpass-api.de/api/interpreter"),
        osrm_url=g("OSRM_URL", "https://router.project-osrm.org"),
        http_timeout_s=_float("HTTP_TIMEOUT_S", 15.0),
        weather_cache_ttl_s=_int("WEATHER_CACHE_TTL_S", 900),
        weather_stale_after_s=_int("WEATHER_STALE_AFTER_S", 10800),
        weather_auto_refresh_s=_int("WEATHER_AUTO_REFRESH_S", 900),
        upload_dir=Path(g("UPLOAD_DIR", str(BACKEND_DIR.parent / "data" / "uploads"))),
        data_dir=Path(g("DATA_DIR", str(BACKEND_DIR.parent / "data"))),
        max_upload_bytes=_int("MAX_UPLOAD_BYTES", 4_000_000),
    )

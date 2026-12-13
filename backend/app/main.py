"""NER-LOGIX AI - FastAPI application entry point.

Run (from backend/):   uvicorn app.main:app --reload --port 8000
Docs:                   http://localhost:8000/docs"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.core.errors import AppError
from app.routers import core, hazards, logistics

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ner")


async def _weather_loop():
    """Automatic weather refresh. Failures are logged and retried next cycle; they never stop the server."""
    from app.services import weather_service
    s = get_settings()
    await asyncio.sleep(5)
    while True:
        try:
            r = await weather_service.refresh_all(False)
            log.info("weather auto-refresh: %s", r)
        except Exception as e:  # noqa: BLE001
            log.warning("weather auto-refresh failed: %s", e)
        await asyncio.sleep(max(60, s.weather_auto_refresh_s))


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if len(s.jwt_secret) < 32:
        log.error("JWT_SECRET is missing/short (<32 chars). Login will be refused until it is set in .env (run scripts/generate_env.py).")
    task = asyncio.create_task(_weather_loop()) if s.app_env != "test" else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="NER-LOGIX AI API", version="1.0.0", lifespan=lifespan,
              description="AI-powered smart logistics & accessibility intelligence platform for North Eastern Region of India - academic decision-support prototype. "
                          "Not an official government system; not connected to any control room.")
app.add_middleware(CORSMiddleware, allow_origins=list(get_settings().cors_origins), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    name = type(exc).__name__
    if name in ("ServerSelectionTimeoutError", "AutoReconnect", "NetworkTimeout", "ConnectionFailure"):
        return JSONResponse(status_code=503, content={"error": {"code": "database_unavailable", "message": "MongoDB is not reachable. Is the MongoDB service running?"}})
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "Unexpected server error (see server log)."}})


for r in (core.router, hazards.router, logistics.router):
    app.include_router(r, prefix="/api")

# tests/

The automated tests live next to the code they test, so that `pytest` finds them with no configuration:

* **Backend** - `backend/tests/` (run from `backend/`: `python -m pytest -q`)
  * `test_routing.py`, `test_logistics.py`, `test_weather.py`, `test_weather_service_osm.py`, `test_gis_ml_security.py`
  * `test_scenario_e2e.py` - the end-to-end workflow (report → verify → route → allocate → approve → deliver → disruption → replan → resume → close) at service level
  * `test_api_handlers.py` - every route handler, permission guard and error path (uses a tiny test-only FastAPI shim if FastAPI is not installed)
  * `test_http_live.py` - **real HTTP** tests through FastAPI's `TestClient`; skipped automatically unless FastAPI and httpx are installed
* **Frontend** - `frontend/scripts/check-syntax.mjs` (`npm run check`) parses every source file; `npm run build` is the production build check.

Run everything with `scripts/run-tests.ps1`. See `documentation/TEST_RESULTS.md` for what was actually executed, and what was not.

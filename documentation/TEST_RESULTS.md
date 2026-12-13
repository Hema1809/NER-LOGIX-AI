# Test results (actually executed) - 2026-12-10

Everything below was run in the authoring sandbox: Linux, Python 3.13, Node 22, **no internet, no MongoDB, no FastAPI/httpx/pymongo installed, no PowerShell**.
Nothing here is a claim about a test that was not run. Section C lists what was **not** run.

## A. Backend - `python -m pytest -q` (from `backend/`)
```
108 passed, 1 skipped in ~12 s
```
The one skip is `tests/test_http_live.py` ("could not import 'httpx'") - the real-HTTP test file, which is written but **was not executed**.

| File | Tests | Covers |
|---|---:|---|
| `test_routing.py` | 14 | Dijkstra, A* (same cost as Dijkstra), shortest/fastest/risk-aware, closed edges impassable, vehicle weight/height restrictions, alternatives (distinctness, cost cap), unknown-status handling, fragmentation after closures, plan_routes explanation/warnings, route far from network |
| `test_weather.py` | 11 | Open-Meteo payload parsing, 24 h totals withheld below 18/24 hours, missing values stay `None` (never 0), fresh/stale/unavailable resolution, rule-based risk returns `unknown` on no data |
| `test_weather_service_osm.py` | 11 | Timeout → unavailable (no prior) or stale (prior), old reading becomes stale, TTL cache, alerts for heavy rain / missing data, history failure returns empty series (not zeros), Overpass parsing (junction/500 m splitting, POIs) |
| `test_logistics.py` | 25 | Village priority (unknown excluded, population needs source, urgency-5 floor), allocation (partial fulfilment, stock, capacity, cold chain, range, unmet reasons), fuel/EV feasibility (20 % reserve, unverified stations not relied on), vehicle suitability, multimodal never certifies air/trek, replanning arithmetic |
| `test_gis_ml_security.py` | 27 | Haversine/slope (Horn)/terrain classes (unknown not guessed), incident severity, incident→road association (never automatic; rejected/duplicate never close roads), NASA cleaning + pseudo-absence sampling, leakage-safe features and temporal split, training refuses with too little data, predict refuses on missing features, live features use complete calendar days only, password hashing/policy, permission matrix + separation of duties, repository CRUD and in-memory query operators, spatial nearest-node vs brute force |
| `test_scenario_e2e.py` | 10 | The workflow at service level: report → duplicate detection → review → verify (separation of duties) → road association (human-confirmed) → routing recalculation → priorities → allocation → plan approval (creator cannot self-approve) → dispatch → delivery → disruption → stop → replan (stock conserved) → approve → resume → complete → close; cancel returns stock; rejected/unverified incidents never close roads |
| `test_api_handlers.py` | 10 | Every route handler through its permission dependency: all non-public routes require auth, role guards (403), one-time setup token, lockout after 5 failures, session revocation on role change, admin cannot demote self, demo load end-to-end, weather unavailable ≠ zero, ML "no model" response |
| **Total** | **108** | |

Not covered by an automated test (checked by hand once, or not at all): CSV formula-injection neutralisation, DB index/validator creation on a real server, upload magic-byte sniffing beyond the handler path.

Additional checks run by hand (not in pytest): all 10 analytics datasets produce valid CSV and `%PDF-` output (also with an empty database); `py_compile` of every script in `backend/scripts/`; `generate_env.py` produces a 64-char JWT secret and 24-char setup token and does not overwrite an existing `.env`.

**Important limitation of the handler tests:** without real FastAPI, `test_api_handlers.py` uses a tiny test-only shim (`tests/_fastapi_shim/`) so route functions can be called directly. This verifies wiring, permissions, validation models and error mapping, **not** HTTP serialisation, status codes on the wire, header parsing or OpenAPI generation. If FastAPI is installed the shim is not used.

## B. Frontend - what was executed
* All 34 source files (`.js`/`.jsx`) parse with esbuild's JSX loader (`npm run check` equivalent) - **0 failures**.
* The app entry (`src/main.jsx`) bundles with esbuild (`--packages=external`): all relative imports and named exports between project files resolve. (Third-party packages were not resolved, because they are not installed.)

## C. NOT executed - please run these yourself
| Item | Why not | How to verify |
|---|---|---|
| `npm install`, `npm run dev`, **`npm run build` (Vite production build)** | npm registry unreachable | `cd frontend; npm install; npm run build` |
| Any browser rendering / click-through of the UI | no browser run against the app | follow `SCENARIO_WALKTHROUGH.md` |
| Real FastAPI HTTP layer (`tests/test_http_live.py`) | fastapi/httpx not installed | `pip install -r requirements.txt; python -m pytest -q` (the file then runs) |
| Real MongoDB (validators, 2dsphere indexes, `$geoWithin`) | no MongoDB | `python scripts\init_db.py`, then use the app; inspect in Compass |
| Open-Meteo live calls | no network | open Weather → Refresh now |
| Overpass/OSM import, geoBoundaries, NASA GLC download/ingest, Open-Meteo elevation, geocoder validation | no network | run the scripts in README §6 |
| ML training on real data, any model metrics | no real data; none fabricated | build dataset → `train_model.py` |
| DEM processing (`process_dem.py`, needs rasterio + a DEM file) | not installed / no DEM | optional |
| GSI ingestion | no GSI files (restricted data) | supply your own licensed files |
| PowerShell helper scripts (`scripts/*.ps1`) | no PowerShell | run them on Windows; the README also lists plain commands |
| Windows-specific behaviour (paths, services) | Linux sandbox | README §1-§5 |
| Performance with whole-state road networks | no data | tile by district |
| OSRM | not integrated | - |

Bugs found and fixed during development by these tests are summarised in the project history; the final state is the green run above.

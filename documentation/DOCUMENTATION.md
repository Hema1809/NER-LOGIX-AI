# NER-LOGIX AI - Technical Documentation

Version 1.0 · Academic decision-support prototype. Sections follow the project brief (1-24). "Implemented" always means code that exists in this repository; where something could not be executed in the build environment it says so (details: `TEST_RESULTS.md`).

## 1. README
See the root `README.md` (Windows PowerShell setup, two-terminal workflow, URLs, troubleshooting).

## 2. Project overview
NER-LOGIX AI helps planners and field teams in India's eight North-Eastern states see where access is degrading (rain, terrain, reported and verified disruptions), decide which villages most urgently need supplies, and produce a *reviewable* delivery plan (cargo → vehicles → routes) that is re-planned when a disruption is verified. Workflow: **MONITOR → PREDICT → REPORT → VERIFY → ASSESS → PRIORITISE → ALLOCATE → ROUTE → APPROVE → DELIVER → REPLAN → RESUME → CLOSE.**
It is a prototype for academic demonstration. It is not an official system, is not deployed by any government body and is not connected to any control room.

## 3. Problem statement
Hill terrain, intense monsoon rainfall, frequent landslides and sparse, low-capacity roads repeatedly cut remote villages off. Decisions about *what* to send, *where* first and *by which road* are often made with fragmented information: weather in one place, reports in chat groups, road status by phone. Stale or unverified information is easily mistaken for current fact.

## 4. Objectives
Monitor weather · visualise infrastructure · analyse terrain · study historical landslides · estimate risk with an explainable model · collect GPS field reports · verify incidents · map incidents to road segments (human-confirmed) · assess accessibility · generate and compare risk-aware routes · prioritise villages · manage cargo/vehicles/fuel/EV · assess multimodal options · replan interrupted deliveries · raise in-app alerts · keep complete, auditable histories.

## 5. Existing-system limitations (motivation)
General-purpose navigation apps optimise time, not landslide exposure, and know nothing about village needs or cargo. Weather portals do not link to roads. Incident chat threads lack verification state and history. Relief logistics are commonly planned manually without explicit unmet-demand accounting or replanning lineage. *(This is a qualitative motivation, not a survey; no statistics are claimed.)*

## 6. Proposed system
One integrated platform in which each module consumes the output of the previous one, with explicit data-quality states (fresh / stale / unavailable; predicted / reported / verified) carried all the way into routing and allocation warnings.

## 7. System architecture
```
Browser (React SPA, Leaflet, Recharts)  ──/api (JWT)──►  FastAPI (routers → services → repositories)
                                                           │            │             │
                                              algorithms (routing, logistics, ml)   security   external clients (httpx)
                                                           │                                      Open-Meteo · Overpass
                                                       MongoDB (PyMongo, 2dsphere)
```
Layers: `routers/` (HTTP + permission dependency only) → `services/` (business rules, audit, state machines) → `repositories/` (generic collection access) → `database/` (Mongo client, schema, validators, indexes). Pure algorithm packages (`routing/`, `logistics/`, `ml/`, `gis/`, `weather/`, `algorithms/`) have no HTTP or DB dependence and are unit-tested directly.
`DB_BACKEND=mongo` (default) uses MongoDB. `DB_BACKEND=memory` is an in-process PyMongo-subset used **only** for tests/demos; there is no silent fallback from Mongo to memory - if Mongo is down the API answers `503 database_unavailable`.

## 8. Technology stack
React 18, Vite 5, React Router 6, Leaflet / React-Leaflet, Recharts, lucide-react, plain CSS (light theme) · Python 3.12-compatible, FastAPI, Pydantic v2, HTTPX, Uvicorn · MongoDB + PyMongo · NetworkX/custom Dijkstra & A* · pandas, NumPy, scikit-learn, joblib, matplotlib · PyJWT, scrypt (stdlib) · ReportLab (PDF). GeoPandas/Shapely/OSMnx/rasterio are *optional* extras (`requirements-gis.txt`); core features do not need them. XGBoost is not used: three scikit-learn models suffice for the data volume, and adding it would not be justified.

## 9. Module descriptions (all 20; sidebar pages = frontend/src/pages)
| # | Module | Backend | Frontend page |
|---|---|---|---|
| 1 | Command Center | `services/dashboard.py` | CommandCenter |
| 2 | GIS Live Map | `services/maplayers.py` | LiveMap (16 layers, filter, search, legend, clustering, distinct symbols) |
| 3 | Weather | `weather/open_meteo.py`, `services/weather_service.py` | Weather |
| 4 | Terrain | `gis/terrain.py`, `services/risk.py`, `scripts/process_dem.py` | Terrain |
| 5 | AI/ML Risk | `ml/*`, `services/risk.py` | Risk |
| 6 | Field Reporting | `services/incidents.py` | Reports (GPS, photos, offline) |
| 7 | Incident lifecycle | `services/incidents.py` (state machine) | Incidents |
| 8 | Road network | `routing/graph.py`, `services/roads.py`, `gis/osm.py` | Roads |
| 9 | Risk-aware routing | `routing/engine.py` | Routing |
| 10 | Village prioritisation | `logistics/priority.py` | Villages |
| 11 | Cargo | `logistics/allocation.py`, masterdata | Cargo |
| 12 | Vehicles | `logistics/vehicles.py` | Vehicles |
| 13 | Fuel / EV | `logistics/fuel.py` | FuelEv |
| 14 | Multimodal | `logistics/multimodal.py` | Multimodal |
| 15 | Dynamic replanning | `services/replanning.py`, `logistics/delivery.py` | Plans |
| 16 | Alerts | `services/alerts.py` | Alerts |
| 17 | Roles & security | `security/*`, `services/auth.py` | Auth, Users |
| 18 | Offline reporting | idempotent `client_id` in `POST /reports` | `lib/offline.js`, Reports |
| 19 | Multilingual | - | `lib/i18n.js` (English only; see §22) |
| 20 | Analytics, CSV/PDF | `services/analytics.py` | Analytics |
Sidebar (19 items): Command Center, GIS Live Map, Weather, Terrain, AI/ML Risk, Field Reports, Incidents, Road Network, Route Planner, Villages & Needs, Cargo, Vehicles, Fuel & EV, Multimodal, Delivery Plans (incl. replanning), Alerts, Analytics & Export, Users & Audit, Settings & Data. Items are hidden when the role lacks the permission, and the backend re-checks on every call.

## 10. Database architecture
MongoDB database `ner_logix` (configurable). 31 collections defined in `backend/app/database/schema.py`: the 26 requested (users, districts, villages, road_segments, field_reports, incidents, incident_history, weather_snapshots, historical_weather, terrain_features, historical_landslides, predictions, vehicles, cargo_inventory, village_needs, delivery_plans, route_recommendations, allocations, fuel_facilities, ev_facilities, facility_availability, alerts, notifications, approvals, audit_logs, model_registry) plus `sessions` (JWT revocation), `weather_latest`, `hospitals`, `app_settings`, `data_sources`.
`scripts/init_db.py` (or Settings → Initialise database) is idempotent: creates collections with JSON-schema validators (`validationLevel: moderate`), unique indexes (e.g. `users.username`, `field_reports.client_id`), time indexes, and **2dsphere** indexes on every collection with a `location` GeoJSON Point/LineString. Relationships are by string `_id`. Every document has `created_at`/`updated_at` (UTC). Geo queries use `$geoWithin/$centerSphere`. **Not verified against a real MongoDB in the build environment** (see TEST_RESULTS).

## 11. API documentation
Interactive OpenAPI docs at `http://localhost:8000/docs`. 83 routes under `/api`; only `health`, `health/ready`, `auth/setup-status`, `auth/setup`, `auth/login` are public (enforced by a test that inspects every route). Groups: auth, users, audit-logs, settings, data-sources, admin (init-db, demo load/clear), weather, terrain, risk (overview, scan, model, train, historical), reports, photos, incidents (+transition, +road-association), roads (geojson, stats, status, restrictions, import-osm), routes/plan, map (layers, layer, boundaries, search), villages, needs, cargo, vehicles, facilities, multimodal/assess, plans (create, approve, dispatch, deliver, close, cancel, replan, lineage), replanning/pending, alerts, dashboard, analytics (+csv, +pdf).
Errors use one JSON shape (`{"error": {"code","message"}}`, `detail` for validation); 401 unauthenticated, 403 forbidden, 404, 409 conflict, 422 validation, 503 database unavailable.

## 12. External data sources
| Source | Used for | Licence / access | Retrieval | Limitations |
|---|---|---|---|---|
| Open-Meteo forecast + archive | weather, 24 h rain, history | CC BY 4.0, free non-commercial tier | live, timestamped per reading | model data, not gauges; rate limits |
| OpenStreetMap (Overpass, tiles) | roads, villages, hospitals, fuel, EV | ODbL | `ingest_osm.py`, Roads → Import | completeness varies; mapped ≠ passable; facility availability unknown |
| NASA Global Landslide Catalog | historical events, ML labels | NASA open data | manual CSV download → `ingest_nasa_glc.py` | media-reported; location uncertainty; no true negatives; reporting bias |
| Copernicus DEM GLO-90 via Open-Meteo elevation / SRTM / Copernicus GLO-30 | elevation, slope | open / public domain | `ingest_terrain_openmeteo.py`, `process_dem.py` | 30-90 m: understates road-cut slope |
| geoBoundaries (gbOpen) | state & district boundaries | CC BY 4.0 | `ingest_boundaries.py` | generalised borders |
| GSI (Bhukosh etc.) | geological context | portal terms; **many layers restricted** | only user-supplied files via `ingest_gsi.py` | **nothing bundled; not pretended public** |
Each ingestion writes a `data_sources` record (source, URL, retrieval date, rows, notes). Settings → Data sources shows the registry. No script was *executed against the live service* in the build environment (no network) - first-run results on your machine are the real test.

## 13. GIS methodology
GeoJSON everywhere (`[lon, lat]`); routing coordinates are `[lat, lon]` internally and converted at the map boundary. OSM ways are split at junction nodes and at most every 500 m so that incidents map to short segments rather than whole highways. Great-circle (haversine) distances. Layers are served as GeoJSON with a `kind` property so the UI draws a distinct symbol for state capital, district HQ, village, hospital, fuel, EV, weather, historical, predicted, reported, verified, report. Marker clustering uses a zoom-dependent grid (no plugin dependency). Vehicle layer is empty by design: no tracking feed exists.

## 14. Weather methodology
Request: current temperature/humidity/wind/precipitation, hourly precipitation + probability, `daily=precipitation_sum`, `past_days=31`. Past/next 24 h totals are computed from hourly series and **withheld unless ≥ 18 of 24 hourly values exist**. Each location has a stored reading with status `fresh` (successful fetch within `WEATHER_STALE_AFTER_S`), `stale` (last good values kept, with the timestamp of the last success; a failed fetch keeps the reading stale until a fetch succeeds; age-based staleness is re-evaluated at read time) or `unavailable` (all values `null`). TTL cache, background refresh loop, snapshots stored in `weather_snapshots`. Rule-based risk applies IMD-style 24 h rainfall bands (heavy / very heavy / extremely heavy) to a weighted blend of observed and forecast rain; missing data → `unknown`, never `low`. These are *screening thresholds, not IMD warnings*.

## 15. Terrain methodology
Elevation samples (Open-Meteo/Copernicus GLO-90 or a local DEM). Slope by Horn's 3×3 method (`gis/terrain.py`, `process_dem.py`); API-sample slope uses central differences over ±0.001° (≈100 m) offsets. Classes: plains / foothills / hilly / mountainous / steep-mountainous from elevation + slope. A vulnerability indicator combines slope and class and is **point-based**: a district average is never applied to every road. Resolution (≈30-90 m) cannot resolve cut slopes or small gullies - slope is an *approximate indicator*. GSI susceptibility is used only if you legitimately supply it.

## 16. ML methodology
**Target:** relative likelihood of a *reported* rainfall-triggered landslide at a location in the next 24 h.
**Labels:** real NASA GLC events (cleaned: NE bounding box, rainfall-trigger, location accuracy ≤ 25 km, valid dates). **Negatives:** pseudo-absences sampled in space/time away from events - *not* verified non-events; this limitation is stored in the model metadata and shown in the UI.
**Features** (`ml/features.py`): rain 1/3/7/14/30-day complete-calendar-day sums, next-24 h forecast rain, elevation, slope, month sin/cos, historical events within 25 km (computed leakage-safe: only events *before* the sample date). Live features are built the same way from the same forecast call; any missing feature → no prediction (never zero-filled).
**Protocol:** temporal split 65/15/20 by date; spatial group cross-validation; candidates LogisticRegression, RandomForest, GradientBoosting; selection by validation PR-AUC; decision threshold chosen by F1 on validation; metrics on the held-out test set: precision, recall, F1, PR-AUC, confusion matrix, calibration; joblib persistence + `model_registry` record. Training **raises `InsufficientData`** with fewer than 60 positives or fewer than 8 in validation/test.
**Actual results:** *none*. No real data was available in the build environment, so no model was trained or shipped and no accuracy is claimed. The code was exercised in unit tests on synthetic data only (never registered or shipped). Output is labelled a relative likelihood, not a calibrated probability of an incident.

## 17. Routing algorithms
Graph from road segments (nodes = junctions). Edge cost = `time × (1 + w_weather·r_weather + w_incident·r_incident + w_unverified·r_unverified + w_predicted·r_predicted + w_terrain·r_terrain + w_uncertainty·r_uncertainty)` (+ penalty for unknown-status edges, speed reductions for restricted edges and heavy rain). Defaults in `CostConfig`; overridable per request. **Closed edges and edges violating vehicle limits (weight, height, width, road-class) are impassable.** Dijkstra and A* (admissible heuristic: haversine ÷ max speed) are both implemented and tested to agree. Modes: shortest, fastest, risk-aware. Alternatives by the penalty method (edge penalties between searches), kept only if sufficiently distinct (< 85 % overlap) and ≤ 2.5× best cost. Every result lists warnings (unknown segments, stale weather, restricted segments, missing data) and a non-guarantee disclaimer. Nearest-node lookup uses a grid index (verified against brute force). OSRM is **not integrated**; the NetworkX-style custom engine is used.
Incident → road: candidates are *suggested* by proximity; a human confirms segments. Only verified-or-later incidents with confirmed segments change road status; rejected/duplicate/unverified never close a road.

## 18. Logistics allocation methodology
**Priority score** (0-100): urgency .28, population .12 (log-scaled; only with a recorded source), medical need .18, isolation .12, accessibility .10, weather exposure .08, time since last supply .08, no alternative access .04. Unknown components are excluded and weights renormalised; an urgency-5 need floors the score at 70. The breakdown is returned for explanation.
**Allocation:** needs sorted by priority; greedy with two passes (first fill, then partial/top-up). Checks per line: stock, vehicle capacity (kg), cargo compatibility (cold chain), divisibility, vehicle range with 20 % reserve (terrain and load penalties), route feasibility. Output: per-vehicle loads and stops, **unmet lines with reasons**, fulfilment %, an unmet-demand penalty, and a text explanation. Unmet lines get a multimodal assessment (road + porter, configured alternative, air-support *candidate*). The algorithm never "delivers nothing" if any feasible partial load exists.
**Fuel/EV:** mapped stations are never relied on; only facilities with recent verified availability count toward range feasibility.
**Replanning:** disruption → affected plans identified via segment overlap → plan `REPLAN_REQUIRED`/`STOPPED_FOR_REVIEW` → new version computed with delivered stock deducted and vehicles' current positions → `PENDING_APPROVAL` (fresh approval mandatory) → resume → complete → close. Previous versions, reasons, changes and approvals are kept (lineage).

## 19. Authentication and security
Passwords: scrypt with per-user salt (stdlib). JWT (HS256, PyJWT) with `jti`; server-side `sessions` allow revocation (logout, password change, role change, deactivation). Account lockout after 5 failed logins. Secrets only from environment; server refuses to issue tokens if `JWT_SECRET` < 32 chars. First administrator only through `POST /auth/setup` with the one-time `SETUP_TOKEN`, and only while no admin exists. Permission matrix (`security/permissions.py`) checked in a dependency on every protected route; services re-check for state transitions. Authorisation precedes state-legality checks (no state-machine leakage). Separation of duties: reporters cannot verify their own incident; plan creators cannot approve their own plan; admins cannot demote/deactivate themselves. Audit log is append-only (no update/delete API). Uploads: size limit, magic-byte sniffing (JPEG/PNG/WebP). CSV export neutralises formula injection. CORS restricted to `CORS_ORIGINS`. The JWT is kept in `sessionStorage` (cleared when the tab closes) - a trade-off versus httpOnly cookies, noted as a limitation. **No HTTPS/rate limiting/security headers are configured**: put a reverse proxy in front for any real deployment.

## 20. Testing methodology
Pure-algorithm unit tests; service-level tests with the in-memory DB; a deterministic end-to-end scenario test; handler-level tests that call every route function through its permission dependency; failure-injection tests (timeouts, partial payloads, empty datasets, invalid inputs, permission violations; MongoDB-down handling exists in code as a 503 mapping but was not exercised against a real stopped server); a large-graph spatial-index test. HTTP-layer tests exist (`test_http_live.py`) but need FastAPI+httpx. No test uses the network.

## 21. Actual test results
See `TEST_RESULTS.md` (generated from real runs, including the explicit list of what could **not** be run).

## 22. Limitations
* ML: no trained model shipped; labels are reported events + pseudo-absences; calibration unproven; reporting bias in NE India (remote events under-reported).
* Weather: model data; free API limits; capital seed points only (add locations as needed).
* Terrain: 30-90 m DEM; GSI data not bundled.
* Road network: depends on OSM completeness; speeds are class-based defaults, not measured; "open" is only set by human/verified action, otherwise "unknown".
* Villages: populations are user-entered with source; none bundled.
* Vehicle tracking, fuel/charger availability, SMS/e-mail/push: **not integrated** (in-app alerts only).
* OSRM not integrated. Helicopter landing sites and trekking routes are never certified.
* Languages: English only. Assamese, Bengali, Hindi, Manipuri, Khasi, Mizo, Nepali, etc. must be added by qualified translators (`lib/i18n.js`); machine translation must not be used for emergency instructions.
* Offline mode queues report drafts; it is not a full offline-first app (no offline map tiles).
* Security: see §19 last lines. Performance: tested on ≤ 20 000-node graphs; whole-state road graphs should be tiled/loaded per region.
* The frontend was not built or run in the authoring environment (see TEST_RESULTS).

## 23. Future enhancements
OSRM/Valhalla integration for turn-by-turn routing · live vehicle telemetry · SMS/WhatsApp gateways via an approved provider · officially licensed GSI susceptibility layers · IMD station/warning integration · offline map tiles & service-worker PWA · multilingual UI with community-reviewed translations · XGBoost/ spatial CV benchmarking once ≥ several hundred real events are ingested · multi-objective (VRP) optimiser · httpOnly-cookie sessions and CSRF protection · rate limiting and HTTPS deployment guide.

## 24. References
* Open-Meteo API documentation - https://open-meteo.com/en/docs
* OpenStreetMap & Overpass API - https://wiki.openstreetmap.org/wiki/Overpass_API
* Kirschbaum, D. B., Adler, R., Hong, Y., Hill, S., Lerner-Lam, A. (2010). A global landslide catalog for hazard applications. *Natural Hazards* 52, 561-575. NASA Global Landslide Catalog - https://data.nasa.gov/
* Horn, B. K. P. (1981). Hill shading and the reflectance map. *Proc. IEEE* 69(1), 14-47.
* Copernicus DEM - https://spacedata.copernicus.eu/ ; SRTM - https://www.usgs.gov/centers/eros/science/usgs-eros-archive-digital-elevation-shuttle-radar-topography-mission-srtm
* geoBoundaries - Runfola et al. (2020), *PLoS ONE* 15(4): e0231866.
* Dijkstra, E. W. (1959). A note on two problems in connexion with graphs. *Numerische Mathematik* 1, 269-271. Hart, Nilsson, Raphael (1968). A* - *IEEE Trans. SSC* 4(2), 100-107.
* Saito, T., Rehmsmeier, M. (2015). The precision-recall plot is more informative than the ROC plot on imbalanced datasets. *PLoS ONE* 10(3).
* Geological Survey of India, Bhukosh - https://bhukosh.gsi.gov.in/ (access terms apply)
* India Meteorological Department rainfall categories - https://mausam.imd.gov.in/ (the thresholds in code are screening bands inspired by these categories).

# NER-LOGIX AI
**AI-Powered Smart Logistics and Accessibility Intelligence Platform for the North Eastern Region of India**
(Assam · Arunachal Pradesh · Manipur · Meghalaya · Mizoram · Nagaland · Sikkim · Tripura)

A full-stack **decision-support prototype** (React + FastAPI + MongoDB) covering weather monitoring, GIS, terrain, ML landslide-risk
screening, field reporting, incident verification, road-network intelligence, risk-aware routing, village prioritisation, cargo/vehicle/fuel
management, multimodal assessment, dynamic replanning, alerts, role-based access and analytics.

> **Read this first - honesty notes**
> * This is an academic prototype. It is **not** an official/government system and is not connected to any control room.
> * Predictions are **not** verified incidents. No road or route is ever certified "safe".
> * Unavailable data is shown as *Unavailable*, stale data as *Stale* - never as zero or as current.
> * No ML model is shipped. You train one from real downloaded data (NASA catalogue); until then only rule-based risk is shown.
> * Demo data is clearly labelled **SIMULATION** and can be removed with one click.
> * What was and was **not** tested in the build environment is listed in [`documentation/TEST_RESULTS.md`](documentation/TEST_RESULTS.md).

Full documentation (24 sections): [`documentation/DOCUMENTATION.md`](documentation/DOCUMENTATION.md) ·
Step-by-step demo of the 22-step scenario: [`documentation/SCENARIO_WALKTHROUGH.md`](documentation/SCENARIO_WALKTHROUGH.md)

---

## 1. Install the prerequisites (once)

| Tool | Version | Download |
|---|---|---|
| Python | **3.12** (3.11-3.13 should work) | https://www.python.org/downloads/ - tick **"Add python.exe to PATH"** |
| Node.js | **20 LTS or 22 LTS** | https://nodejs.org/ |
| MongoDB Community Server | 7.x or 8.x | https://www.mongodb.com/try/download/community - choose *"Install MongoDB as a Service"* |
| MongoDB Compass (optional GUI) | latest | included in the MongoDB installer |
| VS Code | latest | https://code.visualstudio.com/ |

Check in a **new** PowerShell window:
```powershell
python --version      # Python 3.12.x
node --version        # v20.x or v22.x
npm --version
Get-Service MongoDB   # Status should be Running
```
If MongoDB is not running: `Start-Service MongoDB` (PowerShell as Administrator).

## 2. Extract and open the project
```powershell
cd $HOME\Downloads
Expand-Archive .\NER-LOGIX-AI-COMPLETE.zip -DestinationPath $HOME\Projects -Force
cd $HOME\Projects\NER-LOGIX-AI
code .
```
In VS Code open two terminals (**Terminal → New Terminal**, then the **+** icon). Below: **Terminal 1 = backend**, **Terminal 2 = frontend**.

If PowerShell refuses to run `.ps1` files: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` (affects only that window).

## 3. TERMINAL 1 - Backend (API)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

# create .env with random secrets (prints your one-time SETUP_TOKEN - copy it!)
python scripts\generate_env.py

# create MongoDB collections, validators and geospatial indexes
python scripts\init_db.py

# start the API
uvicorn app.main:app --reload --port 8000
```
Leave it running. Check **http://localhost:8000/docs** (interactive API docs) and **http://localhost:8000/api/health**.
Shortcut for all of the above: `.\scripts\setup-backend.ps1` then `.\scripts\run-backend.ps1` (from the project root).

Settings live in `backend\.env` (never commit it). `backend\.env.example` documents every variable. The default `MONGO_URI` is `mongodb://localhost:27017`.
Optional GIS extras (only for DEM processing / OSMnx experiments): `pip install -r requirements-gis.txt` (needs a C toolchain or wheels; not required for the app).

## 4. TERMINAL 2 - Frontend (web app)
```powershell
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173**. The dev server forwards `/api/*` to `http://localhost:8000`, so no CORS setup is needed.
Shortcut: `.\scripts\run-frontend.ps1`.

## 5. First run
1. Open http://localhost:5173 - you will see **First-time setup**.
2. Enter the `SETUP_TOKEN` printed by `generate_env.py` (also inside `backend\.env`), choose an administrator username and a password of ≥ 10 characters. There are **no default accounts**.
3. Sign in. Go to **Settings & Data → Load SIMULATION demo data** to see the whole workflow with clearly labelled demo records, or ingest real data (next section).
4. Create the other users in **Users & Audit** (Operations Manager, Field Officer, Incident Verifier, Logistics Coordinator, Viewer).
   Separation of duties is enforced: you cannot verify your own report or approve your own plan - use two accounts for the full demo.

## 6. Loading real data (optional; needs internet) - run in Terminal 1 (venv active, inside `backend`)
```powershell
python scripts\validate_capitals.py                       # cross-check the 8 capital coordinates against a geocoder
python scripts\ingest_boundaries.py                       # state + district boundaries (geoBoundaries)
python scripts\ingest_osm.py --bbox 25.45 91.80 25.70 92.00   # OSM roads/hospitals/fuel/EV/villages for ONE small box (south west north east)
python scripts\ingest_terrain_openmeteo.py --capitals --villages --roads 10
python scripts\ingest_weather_history.py --days 365
# NASA Global Landslide Catalog: download the CSV from the NASA portal yourself, then:
python scripts\ingest_nasa_glc.py --file ..\data\raw\nasa\Global_Landslide_Catalog_Export.csv
python scripts\build_ml_dataset.py                        # real events + sampled pseudo-absences + real historical rainfall
python scripts\train_model.py --register                  # trains LR / RF / GB, picks by PR-AUC, registers the winner
```
Weather itself needs no script: the backend fetches Open-Meteo on start-up and then every `WEATHER_AUTO_REFRESH_S` seconds (default 15 min).
Each script says at the top what it does and what could not be verified. See `documentation/DOCUMENTATION.md` §12 for sources, licences and limitations.
Model training **refuses** (with an explanation) if there are too few real events - it never fabricates a model.

## 7. Tests and production build
```powershell
# Terminal 1 (backend, venv active)
python -m pytest -q
# Terminal 2 (frontend)
npm run check        # parses every source file
npm run build        # production build -> frontend\dist
```
Or from the project root: `.\scripts\run-tests.ps1` and `.\scripts\build-frontend.ps1`.

## 8. Troubleshooting
| Symptom | Fix |
|---|---|
| `python` not recognised | Re-install Python with **Add to PATH**; open a *new* PowerShell. |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` then activate again. |
| API starts but pages say *"Database unavailable"* / `/api/health/ready` shows degraded | MongoDB is not running: `Start-Service MongoDB` (admin). Check `MONGO_URI` in `backend\.env`. |
| `JWT_SECRET must be at least 32 characters` | Run `python scripts\generate_env.py` (it does not overwrite an existing `.env`; delete a broken `.env` first). |
| Setup screen says *SETUP_TOKEN is not configured* | Same: generate `.env`, then restart uvicorn. |
| Browser: "Cannot reach the server" | Terminal 1 must be running on port 8000. |
| Port 8000 / 5173 busy | `uvicorn app.main:app --port 8001` and set `VITE_PROXY_TARGET=http://localhost:8001` before `npm run dev`. |
| Weather cards say *Unavailable* | No internet or Open-Meteo unreachable. This is expected behaviour - it is never shown as 0 mm. Use **Weather → Refresh now** later. |
| Map is grey | OSM tile server unreachable (offline). Data layers still draw. |
| `npm install` fails | Check Node version (`node --version` ≥ 20); delete `node_modules` and `package-lock.json`, retry. |
| `pip install` fails on a package | Use Python 3.12 (wheels exist for all core packages). The GIS extras are optional. |

## 9. Project layout
```
NER-LOGIX-AI/
├── backend/            FastAPI app (app/), scripts/ (ingestion, training), tests/, requirements*.txt, .env.example
├── frontend/           React + Vite single-page app (src/pages = 19 modules)
├── data/               runtime / downloaded data (empty by default) - see data/README.md
├── documentation/      DOCUMENTATION.md (24 sections), TEST_RESULTS.md, SCENARIO_WALKTHROUGH.md, FILE_MANIFEST.md
├── scripts/            PowerShell helpers (setup / run / test / build)
├── tests/              pointer to the test suites (they live beside the code)
├── .env.example        copy of backend/.env.example
├── .gitignore
└── README.md
```

## 10. Licence / attribution notes
Map data © OpenStreetMap contributors (ODbL). Weather: Open-Meteo. Landslide events: NASA Global Landslide Catalog. Boundaries: geoBoundaries (CC BY 4.0).
Check each provider's terms before any non-academic use. This repository's own code has no licence file yet - add one before publishing.

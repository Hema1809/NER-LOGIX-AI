# data/

Runtime and downloaded data live here. **Nothing in this folder is shipped pre-filled**: the project does not bundle bulk datasets
and does not contain fabricated production data. Everything is reproducible with the scripts in `backend/scripts/`.

| Folder | Filled by | Contents |
|---|---|---|
| `raw/` | you / ingestion scripts | Files you download by hand, e.g. `raw/nasa/Global_Landslide_Catalog_Export.csv`, `raw/dem/*.tif`, `raw/gsi/*` |
| `boundaries/` | `ingest_boundaries.py` | `ne_state.geojson`, `ne_district.geojson` (geoBoundaries, CC BY 4.0) |
| `processed/` | `build_ml_dataset.py` | `ml_dataset.csv` built from real downloaded data |
| `models/` | `train_model.py` | Trained model files (`.joblib`) + metadata JSON. **Empty until you train one.** |
| `cache/` | scripts | Download caches |
| `uploads/` | the API | Field-report photos (only if `UPLOAD_DIR` is left at its default) |

## Test data
Automated tests build tiny synthetic fixtures **in memory** (`backend/tests/`). They are never written here and never shipped as application data.

## Demonstration data
`Settings → Load SIMULATION demo data` (or `python backend/scripts/load_demo.py`) creates a small synthetic 4×4 road grid, a few `DEMO-` villages and vehicles.
Every record carries `is_simulation = true`, the UI shows a SIMULATION badge on it, and `Remove simulation data` deletes exactly those records.

## What is NOT included, and why
* **NASA Global Landslide Catalog** - download it yourself (portal URLs change); then `ingest_nasa_glc.py --file ...`.
* **GSI landslide susceptibility / inventories** - several GSI products are restricted. Nothing is bundled and nothing is pretended to be public. If you hold a licence, place the file in `raw/gsi/` and run `ingest_gsi.py`.
* **DEM tiles** - large. Either use `ingest_terrain_openmeteo.py` (small API samples) or download SRTM / Copernicus tiles into `raw/dem/` and run `process_dem.py`.
* **OSM extracts, village populations, fuel availability, vehicle positions** - never invented. Population requires a recorded source.

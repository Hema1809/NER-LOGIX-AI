"""Slope/elevation from a local DEM GeoTIFF (SRTM 1-arcsec or Copernicus GLO-30/90) using Horn's method.
Needs the OPTIONAL GIS stack:  pip install -r requirements-gis.txt   (rasterio).
Download tiles yourself: SRTM from https://earthexplorer.usgs.gov/ (login) or Copernicus GLO-30 from https://spacedata.copernicus.eu/ (free registration)
or AWS open data 'copernicus-dem-30m'. Put .tif files in data/raw/dem/.
Usage: python scripts/process_dem.py --stride 10      # keeps every 10th cell as a terrain sample (~300 m for 30 m DEM)"""
import argparse
from datetime import datetime, timezone

import _common
import numpy as np

from app.gis.terrain import cell_size_m, horn_slope_deg
from app.repositories import repo
from app.utils.helpers import with_location


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--stride", type=int, default=10); ap.add_argument("--source", default="DEM GeoTIFF (user supplied)")
    a = ap.parse_args()
    try:
        import rasterio
    except ImportError:
        raise SystemExit("rasterio is not installed. Run: pip install -r requirements-gis.txt")
    files = sorted((_common.RAW / "dem").glob("*.tif"))
    if not files:
        raise SystemExit(f"No .tif files in {_common.RAW / 'dem'}")
    total = 0
    for f in files:
        with rasterio.open(f) as ds:
            z = ds.read(1).astype(float); nod = ds.nodata
            if nod is not None: z[z == nod] = np.nan
            res = abs(ds.transform.a); lat_mid = (ds.bounds.top + ds.bounds.bottom) / 2
            cx, cy = cell_size_m(lat_mid, res)
            slope = horn_slope_deg(z, cx, cy)
            for r in range(1, z.shape[0] - 1, a.stride):
                for c in range(1, z.shape[1] - 1, a.stride):
                    if np.isnan(slope[r, c]) or np.isnan(z[r, c]): continue
                    lon, lat = ds.xy(r, c)
                    repo("terrain_features").insert(with_location({"elevation_m": float(z[r, c]), "slope_deg": float(slope[r, c]), "source": f"{a.source}: {f.name}",
                                                                   "resolution_m": round(cx), "retrieved_at": datetime.now(timezone.utc)}, lat, lon)); total += 1
        print(f.name, "done")
    print("terrain samples inserted:", total)


main()

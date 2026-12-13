"""Build the ML training CSV from REAL downloaded data (no fabrication):
  1. cleaned NASA GLC events (run ingest_nasa_glc.py first -> data/processed/glc_ne_clean.csv)
  2. pseudo-absence background location-days (documented, see app/ml/features.py)
  3. for every sample: daily rainfall for the 30 days before + target day from the Open-Meteo ARCHIVE API
  4. elevation + slope from the Open-Meteo elevation API (Copernicus DEM GLO-90) at the sample location
Features are defined EXACTLY as at prediction time: rain_Nd = sum of the N complete UTC days before the target day;
rain_forecast_24h = precipitation of the target day (observed archive value stands in for the forecast; inference uses the forecast).
Responses are cached in data/cache so the script can be resumed. Needs internet and time (~2 requests per sample, throttled).
Output: data/processed/ml_dataset.csv
Usage: python scripts/build_ml_dataset.py [--absences-per-event 3] [--limit 0]"""
import argparse
import json
import math
import time
from datetime import timedelta

import _common
import httpx
import pandas as pd

from app.config import get_settings
from app.gis.geo import haversine_km
from app.ml.dataset import add_prior_event_counts, build_labelled_frame, sample_pseudo_absences
from app.ml.features import FEATURES, month_features

CACHE = _common.BACKEND.parent / "data" / "cache"
STEP = 0.001


def cached(key, fn):
    p = CACHE / (key.replace("/", "_").replace(",", "_") + ".json")
    if p.exists():
        return json.loads(p.read_text())
    v = fn(); p.write_text(json.dumps(v)); time.sleep(0.4); return v


def rain(client, lat, lon, day):
    s = get_settings(); end = day; start = day - timedelta(days=30)
    def go():
        r = client.get(s.open_meteo_archive_url, params={"latitude": round(lat, 3), "longitude": round(lon, 3), "start_date": start.date().isoformat(), "end_date": end.date().isoformat(),
                                                            "daily": "precipitation_sum", "timezone": "UTC"}); r.raise_for_status(); return r.json()["daily"]
    return cached(f"rain_{lat:.3f}_{lon:.3f}_{day.date()}", go)


def terrain(client, lat, lon):
    s = get_settings()
    def go():
        pts = [(lat, lon), (lat + STEP, lon), (lat - STEP, lon), (lat, lon + STEP), (lat, lon - STEP)]
        r = client.get(s.open_meteo_elevation_url, params={"latitude": ",".join(f"{p[0]:.5f}" for p in pts), "longitude": ",".join(f"{p[1]:.5f}" for p in pts)}); r.raise_for_status()
        return r.json()["elevation"]
    c, n, so, e, w = cached(f"elev_{lat:.3f}_{lon:.3f}", go)
    dy = haversine_km(lat + STEP, lon, lat - STEP, lon) * 1000; dx = haversine_km(lat, lon + STEP, lat, lon - STEP) * 1000
    return c, math.degrees(math.atan(math.hypot((e - w) / dx, (n - so) / dy)))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--absences-per-event", type=int, default=3); ap.add_argument("--limit", type=int, default=0); a = ap.parse_args()
    ev = pd.read_csv(_common.PROCESSED / "glc_ne_clean.csv", parse_dates=["event_day"])
    ev = ev[ev.event_day >= "2005-01-01"].reset_index(drop=True)  # archive is complete; also catalog is sparse earlier
    if a.limit: ev = ev.head(a.limit)
    print("positive events:", len(ev))
    ab = sample_pseudo_absences(ev, a.absences_per_event)
    fr = add_prior_event_counts(build_labelled_frame(ev, ab), ev)
    rows = []
    with httpx.Client(timeout=get_settings().http_timeout_s) as c:
        for i, r in fr.iterrows():
            try:
                d = rain(c, r.latitude, r.longitude, r.event_day); z, sl = terrain(c, r.latitude, r.longitude)
                pr = dict(zip(d["time"], d["precipitation_sum"])); day = r.event_day
                def total(n):
                    vals = [pr.get((day - timedelta(days=k)).date().isoformat()) for k in range(1, n + 1)]
                    return None if any(v is None for v in vals) else sum(vals)
                row = {"rain_1d": total(1), "rain_3d": total(3), "rain_7d": total(7), "rain_14d": total(14), "rain_30d": total(30),
                       "rain_forecast_24h": pr.get(day.date().isoformat()), "elevation_m": z, "slope_deg": sl, **month_features(day.month), "hist_events_25km": r.hist_events_25km}
                rows.append({**row, "label": r.label, "latitude": r.latitude, "longitude": r.longitude, "event_day": day})
            except Exception as e:
                print("skip sample", i, type(e).__name__, str(e)[:80])
            if i % 50 == 0: print(f"{i}/{len(fr)}")
    out = pd.DataFrame(rows)
    out.to_csv(_common.PROCESSED / "ml_dataset.csv", index=False)
    complete = out.dropna(subset=FEATURES)
    print(f"samples: {len(out)}  complete: {len(complete)}  positives: {int(complete.label.sum())}")
    print("Next: python scripts/train_model.py")


main()

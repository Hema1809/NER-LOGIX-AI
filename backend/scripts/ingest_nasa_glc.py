"""NASA Global Landslide Catalog -> cleaned NE-India rainfall-triggered events -> MongoDB `historical_landslides`.
The catalog is published on the NASA open data portal (search 'Global Landslide Catalog Export'): https://data.nasa.gov/dataset/global-landslide-catalog-export
Portal resource URLs have changed over time, so this script does NOT hard-code one. Provide either:
   --file path/to/Global_Landslide_Catalog_Export.csv        (download it manually - most reliable)
   --url  <direct CSV URL copied from the portal>
Outputs: data/processed/glc_ne_clean.csv, data/processed/glc_clean_report.json (every dropped row is counted).
LIMITATIONS: media/report-based, location-accuracy varies, no true negatives (absence of a record is not absence of a landslide)."""
import argparse
import json
import sys
from datetime import datetime, timezone

import _common
import pandas as pd

from app.ml.dataset import clean_nasa_glc


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--file"); ap.add_argument("--url"); ap.add_argument("--max-accuracy-km", type=float, default=25.0)
    a = ap.parse_args()
    if a.file:
        df = pd.read_csv(a.file); origin = a.file
    elif a.url:
        df = pd.read_csv(a.url); origin = a.url
    else:
        print(__doc__); sys.exit(2)
    clean, rep = clean_nasa_glc(df, max_location_accuracy_km=a.max_accuracy_km)
    rep.update(source="NASA Global Landslide Catalog", origin=origin, retrieved_at=datetime.now(timezone.utc).isoformat())
    clean.to_csv(_common.PROCESSED / "glc_ne_clean.csv", index=False)
    (_common.PROCESSED / "glc_clean_report.json").write_text(json.dumps(rep, indent=2, default=str))
    print(json.dumps(rep, indent=2, default=str))
    from app.repositories import repo
    from app.utils.helpers import with_location
    n = 0
    for i, r in clean.iterrows():
        sid = str(r.get("event_id") or f"glc-{r.latitude:.4f}-{r.longitude:.4f}-{r.event_day.date()}")
        if repo("historical_landslides").find_one({"source_event_id": sid}):
            continue
        repo("historical_landslides").insert(with_location({
            "source": "NASA GLC", "source_event_id": sid, "event_date": r.event_day.to_pydatetime(), "trigger": r.get("landslide_trigger"), "size": r.get("landslide_size"),
            "title": r.get("event_title"), "fatalities": None if pd.isna(r.get("fatality_count")) else int(r.get("fatality_count")),
            "location_accuracy": r.get("location_accuracy"), "state": r.get("admin_division_name"), "district": None}, float(r.latitude), float(r.longitude)))
        n += 1
    repo("data_sources").upsert({"name": "NASA Global Landslide Catalog"}, {"name": "NASA Global Landslide Catalog", "url": origin, "licence": "NASA open data", "retrieved_at": datetime.now(timezone.utc),
                                                                         "coverage": "NE India bbox, rainfall-triggered, accuracy<=%gkm" % a.max_accuracy_km, "processing": rep,
                                                                         "limitations": "Reporting bias; no true negatives; location accuracy varies."})
    print(f"inserted {n} historical events")


main()

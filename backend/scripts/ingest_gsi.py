"""GSI (Geological Survey of India) data - HONEST LIMITATION.
GSI publishes some landslide-related layers via the Bhukosh portal (https://bhukosh.gsi.gov.in/) and the National Landslide
Susceptibility Mapping programme, but access is portal/registration based, many layers are not downloadable, and licence terms
apply. This project therefore does NOT bundle or scrape GSI data.
If you have LAWFULLY downloaded GSI point inventories as GeoJSON/CSV (columns lat, lon, optional date/type), put them in
data/raw/gsi/ and run this script to load them into `historical_landslides` with source='GSI (user supplied)'."""
import csv
import json
from datetime import datetime, timezone

import _common
from app.repositories import repo
from app.utils.helpers import with_location

d = _common.RAW / "gsi"; d.mkdir(exist_ok=True)
files = list(d.glob("*.geojson")) + list(d.glob("*.csv"))
if not files:
    print(__doc__); print(f"\nNo files found in {d}. Nothing loaded (this is expected unless you added GSI data yourself).")
    raise SystemExit(0)
n = 0
for f in files:
    rows = []
    if f.suffix == ".geojson":
        for ft in json.load(open(f, encoding="utf-8"))["features"]:
            if ft["geometry"]["type"] == "Point":
                lo, la = ft["geometry"]["coordinates"][:2]; rows.append((la, lo, ft["properties"]))
    else:
        for r in csv.DictReader(open(f, encoding="utf-8")):
            rows.append((float(r["lat"]), float(r["lon"]), r))
    for la, lo, p in rows:
        sid = f"gsi-{f.stem}-{la:.5f}-{lo:.5f}"
        if repo("historical_landslides").find_one({"source_event_id": sid}): continue
        repo("historical_landslides").insert(with_location({"source": f"GSI (user supplied: {f.name})", "source_event_id": sid, "event_date": None, "trigger": p.get("trigger"),
                                                            "title": p.get("name") or p.get("type")}, la, lo)); n += 1
repo("data_sources").upsert({"name": "GSI (user supplied)"}, {"name": "GSI (user supplied)", "url": "https://bhukosh.gsi.gov.in/", "retrieved_at": datetime.now(timezone.utc),
                                                              "licence": "As per the portal terms you accepted", "limitations": "Coverage and dates depend entirely on the files you supplied."})
print("loaded", n)

"""Download OSM roads, hospitals, fuel, EV, villages into MongoDB (Overpass API; ODbL).
Usage:
  python scripts/ingest_osm.py --bbox 25.45 91.80 25.70 92.00           # one small box (south west north east)
  python scripts/ingest_osm.py --state Sikkim --tile 0.5                 # tiles a state, ONE request at a time, polite delay
  python scripts/ingest_osm.py --bbox ... --what pois                    # only hospitals/fuel/EV/villages
Not verified in the sandbox (no network). Keep boxes small; the public Overpass server rate-limits heavy use."""
import argparse
import asyncio
import time

import _common
from app.services import osm_import


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", nargs=4, type=float, metavar=("S", "W", "N", "E"))
    ap.add_argument("--state"); ap.add_argument("--tile", type=float, default=0.5)
    ap.add_argument("--what", default="all", choices=["all", "roads", "pois"])
    ap.add_argument("--delay", type=float, default=15.0)
    a = ap.parse_args()
    boxes = []
    if a.bbox:
        boxes = [tuple(a.bbox)]
    elif a.state:
        S, W, N, E = _common.NE_BBOXES[a.state]
        s = S
        while s < N:
            w = W
            while w < E:
                boxes.append((s, w, min(s + a.tile, N), min(w + a.tile, E))); w += a.tile
            s += a.tile
    else:
        ap.error("give --bbox or --state")
    for i, b in enumerate(boxes, 1):
        print(f"[{i}/{len(boxes)}] {b}")
        try:
            print(await osm_import.import_bbox(*b, what=a.what))
        except Exception as e:
            print("  FAILED:", type(e).__name__, str(e)[:200])
        time.sleep(a.delay)


asyncio.run(main())

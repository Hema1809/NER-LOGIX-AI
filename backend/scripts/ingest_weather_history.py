"""Fetch daily historical weather (Open-Meteo archive, ERA5-based) for the weather locations into `historical_weather`.
Usage: python scripts/ingest_weather_history.py --days 365      (needs internet; not verified in the sandbox)"""
import argparse
import asyncio

import _common
from app.services import weather_service as ws


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=365); a = ap.parse_args()
    for loc in ws.locations():
        r = await ws.historical(loc["id"], a.days)
        print(f"{loc['name']:<12} days={r['available_days']}/{r['requested_days']} {('ERROR ' + r['error']) if r['error'] else ''}")
        await asyncio.sleep(1.0)


asyncio.run(main())

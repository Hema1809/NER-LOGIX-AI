"""Cross-check the seed coordinates of the 8 state capitals against Open-Meteo's geocoder (GeoNames) and report disagreement.
Coordinates are never trusted blindly: anything > 10 km away is flagged for manual review.   (needs internet; not run in the sandbox)"""
import _common
import httpx

from app.gis.geo import STATE_CAPITALS, haversine_km

bad = 0
for cid, name, state, lat, lon in STATE_CAPITALS:
    try:
        r = httpx.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": name, "count": 10, "country_code": "IN"}, timeout=20).json().get("results", [])
        c = [x for x in r if state.lower() in (x.get("admin1", "") or "").lower()] or r
        if not c:
            print(f"{name:<10} NO GEOCODER MATCH - verify manually"); bad += 1; continue
        d = min(haversine_km(lat, lon, x["latitude"], x["longitude"]) for x in c)
        flag = "OK " if d <= 10 else "CHECK"
        bad += d > 10
        print(f"{flag} {name:<10} seed=({lat},{lon}) nearest geocoder match {d:.1f} km away")
    except Exception as e:
        print(f"{name:<10} geocoder error: {e}"); bad += 1
print("All capitals validated." if not bad else f"{bad} capital(s) need manual review.")

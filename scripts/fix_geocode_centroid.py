#!/usr/bin/env python3
"""
fix_geocode_centroid.py — repair restaurants whose coordinates fell back to the
default Chicago centroid (41.8781, -87.6298) because their address failed to
geocode at import. These pile up as a fake stack of pins at city center and
send users to the wrong place.

For each, re-geocode the address (Nominatim) and update lat/lng if the result
is a valid Chicagoland coordinate. Skips anything that re-geocodes to the
centroid or lands outside the metro (logged, left untouched).

  python3 fix_geocode_centroid.py            # dry-run
  python3 fix_geocode_centroid.py --apply    # write fixes
Backup of originals -> centroid_coords_backup.json
"""
from __future__ import annotations
import os, sys, json, time, requests
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv

CENTROID = (41.8781, -87.6298)
# Greater Chicago sanity box
LAT_RANGE = (41.3, 42.6); LNG_RANGE = (-88.6, -87.0)

def geocode(addr):
    try:
        g = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": addr, "format": "json", "limit": 1},
                         headers={"User-Agent": "HalalFind/1.0 (apeera786@gmail.com)"},
                         timeout=20).json()
        if not g:
            return None
        return float(g[0]["lat"]), float(g[0]["lon"])
    except Exception as e:
        print(f"      geocode error: {e}")
        return None

def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR, params={
        "select": "id,name,address,latitude,longitude",
        "latitude": f"eq.{CENTROID[0]}", "longitude": f"eq.{CENTROID[1]}", "limit": "300"
    }, timeout=30).json()
    print(f"{len(rows)} restaurants at the default centroid | {'APPLY' if APPLY else 'DRY-RUN'}\n", flush=True)

    with open(os.path.join(HERE, "centroid_coords_backup.json"), "w") as f:
        json.dump(rows, f, indent=2)

    fixed = skipped = 0
    for i, r in enumerate(rows, 1):
        addr = (r.get("address") or "").strip()
        if not addr:
            print(f"  [{i}/{len(rows)}] {r['name'][:30]:30} no address — skip"); skipped += 1; continue
        geo = geocode(addr); time.sleep(1.1)
        if not geo:
            print(f"  [{i}/{len(rows)}] {r['name'][:30]:30} GEOCODE FAILED — skip"); skipped += 1; continue
        lat, lon = geo
        # reject if it just returned the centroid again, or is outside metro
        near_centroid = abs(lat - CENTROID[0]) < 0.0005 and abs(lon - CENTROID[1]) < 0.0005
        in_box = LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LNG_RANGE[0] <= lon <= LNG_RANGE[1]
        if near_centroid or not in_box:
            print(f"  [{i}/{len(rows)}] {r['name'][:30]:30} bad result ({lat:.3f},{lon:.3f}) — skip"); skipped += 1; continue
        print(f"  [{i}/{len(rows)}] {r['name'][:30]:30} -> {lat:.4f},{lon:.4f}")
        if APPLY:
            requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                           json={"latitude": lat, "longitude": lon}, timeout=20)
        fixed += 1
    print(f"\n=== {'APPLIED' if APPLY else 'DRY-RUN'} | fixed={fixed} skipped={skipped} ===")
    if not APPLY: print("re-run with --apply to write.")

if __name__ == "__main__":
    main()

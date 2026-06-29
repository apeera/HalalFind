#!/usr/bin/env python3
"""
backfill_websites.py — fill in missing restaurant website links via Google Places API (v1).
Prefers the stored google_place_id (accurate, 1 call); falls back to a text search by
name+address. Only fills rows where website is currently empty.

  python3 backfill_websites.py            # dry-run (prints what it would set)
  python3 backfill_websites.py --apply    # write websites
"""
from __future__ import annotations
import os, sys, threading, requests
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
GKEY = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_PLACES_API_KEY")
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
WORKERS = 8

def website_by_id(pid):
    r = requests.get(f"https://places.googleapis.com/v1/places/{pid}",
                     headers={"X-Goog-Api-Key": GKEY, "X-Goog-FieldMask": "websiteUri"}, timeout=20)
    return r.json().get("websiteUri") if r.status_code < 300 else None

def website_by_search(name, addr):
    r = requests.post("https://places.googleapis.com/v1/places:searchText",
                      headers={"X-Goog-Api-Key": GKEY, "X-Goog-FieldMask": "places.websiteUri,places.formattedAddress", "Content-Type": "application/json"},
                      json={"textQuery": f"{name}, {addr}"}, timeout=20)
    if r.status_code >= 300: return None
    places = r.json().get("places", [])
    return places[0].get("websiteUri") if places else None

def main():
    if not GKEY:
        print("no Google API key"); return
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR, params={
        "select": "id,name,address,google_place_id,website",
        "halal_status": "in.(fully_halal,partial_halal)", "limit": "2000"}, timeout=40).json()
    todo = [r for r in rows if not r.get("website")]
    print(f"published={len(rows)} | missing website={len(todo)} | {'APPLY' if APPLY else 'DRY-RUN'}", flush=True)
    lock = threading.Lock(); stats = {"filled": 0, "none": 0}

    def work(r):
        site = None
        if r.get("google_place_id"):
            try: site = website_by_id(r["google_place_id"])
            except Exception: site = None
        if not site:
            try: site = website_by_search(r["name"], r.get("address") or "")
            except Exception: site = None
        with lock:
            if site:
                stats["filled"] += 1
                if APPLY:
                    requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW, json={"website": site}, timeout=20)
            else:
                stats["none"] += 1
            n = stats["filled"] + stats["none"]
            if n % 40 == 0: print(f"  {n}/{len(todo)} ... {stats}", flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, todo))
    print(f"=== {'APPLIED' if APPLY else 'DRY-RUN'} | filled={stats['filled']} no-website-found={stats['none']} ===", flush=True)

if __name__ == "__main__":
    main()

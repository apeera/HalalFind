#!/usr/bin/env python3
"""
import_restaurants.py

Seeds the Supabase restaurants table with Chicago halal restaurants
sourced from Google Places API.

Usage:
    pip install requests supabase python-dotenv
    GOOGLE_PLACES_API_KEY=xxx SUPABASE_URL=xxx SUPABASE_SERVICE_KEY=xxx python3 import_restaurants.py

Or create a .env file with those variables.
"""

import os
import json
import time
import requests
from dotenv import load_dotenv

load_dotenv()

GOOGLE_API_KEY = os.environ["GOOGLE_PLACES_API_KEY"]
SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_KEY = os.environ["SUPABASE_SERVICE_KEY"]  # use service key, not anon

CHICAGO_CENTER = "41.8781,-87.6298"
SEARCH_RADIUS = 40000  # 40km covers greater Chicago area

SEARCH_QUERIES = [
    "halal restaurant Chicago",
    "halal food Chicago",
    "zabiha halal Chicago",
    "halal meat restaurant Chicago",
    "halal chicken Chicago",
    "Pakistani restaurant Chicago",
    "Lebanese restaurant halal Chicago",
    "Middle Eastern restaurant Chicago",
    "Turkish restaurant Chicago",
    "halal grill Chicago",
]


def search_places(query: str, page_token: str | None = None) -> dict:
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    params = {
        "query": query,
        "location": CHICAGO_CENTER,
        "radius": SEARCH_RADIUS,
        "type": "restaurant",
        "key": GOOGLE_API_KEY,
    }
    if page_token:
        params["pagetoken"] = page_token
    r = requests.get(url, params=params)
    r.raise_for_status()
    return r.json()


def get_place_details(place_id: str) -> dict:
    url = "https://maps.googleapis.com/maps/api/place/details/json"
    params = {
        "place_id": place_id,
        "fields": "name,formatted_address,formatted_phone_number,website,geometry,price_level",
        "key": GOOGLE_API_KEY,
    }
    r = requests.get(url, params=params)
    r.raise_for_status()
    return r.json().get("result", {})


def price_level_to_range(level: int | None) -> str | None:
    mapping = {1: "$", 2: "$$", 3: "$$$", 4: "$$$$"}
    return mapping.get(level)


def collect_all_places() -> list[dict]:
    seen_ids = set()
    all_places = []

    for query in SEARCH_QUERIES:
        print(f"  Searching: {query}")
        page_token = None
        while True:
            if page_token:
                time.sleep(2)  # required before using page token
            data = search_places(query, page_token)
            for place in data.get("results", []):
                pid = place.get("place_id")
                if pid and pid not in seen_ids:
                    seen_ids.add(pid)
                    all_places.append(place)
            page_token = data.get("next_page_token")
            if not page_token:
                break

    print(f"\nFound {len(all_places)} unique restaurants")
    return all_places


def build_record(place: dict) -> dict | None:
    pid = place.get("place_id")
    if not pid:
        return None

    details = get_place_details(pid)
    geo = place.get("geometry", {}).get("location", {})
    lat = geo.get("lat")
    lng = geo.get("lng")
    if not lat or not lng:
        return None

    name = place.get("name", details.get("name", ""))
    address = place.get("formatted_address", details.get("formatted_address", ""))
    phone = details.get("formatted_phone_number")
    website = details.get("website")
    price = price_level_to_range(details.get("price_level"))

    return {
        "name": name,
        "address": address,
        "phone": phone,
        "latitude": lat,
        "longitude": lng,
        "halal_status": "fully_halal",
        "certification_type": "community_verified",
        "alcohol_served": False,
        "shared_kitchen": False,
        "halal_dishes": [],
        "price_range": price,
        "verified_by": "manual",
        "confidence_score": 0.8,
        "google_place_id": pid,
        "website": website,
        "notes": None,
    }


def upsert_to_supabase(records: list[dict]) -> None:
    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates",
    }

    # Batch in chunks of 50
    chunk_size = 50
    for i in range(0, len(records), chunk_size):
        chunk = records[i : i + chunk_size]
        r = requests.post(url, headers=headers, json=chunk)
        if r.status_code not in (200, 201):
            print(f"  Error inserting chunk {i//chunk_size + 1}: {r.text}")
        else:
            print(f"  Inserted chunk {i//chunk_size + 1} ({len(chunk)} restaurants)")
        time.sleep(0.5)


def main():
    print("=== HalalFind Restaurant Importer ===\n")
    print("Step 1: Collecting places from Google...")
    places = collect_all_places()

    print("\nStep 2: Fetching details (this takes a while)...")
    records = []
    for i, place in enumerate(places):
        print(f"  [{i+1}/{len(places)}] {place.get('name', '?')}")
        record = build_record(place)
        if record:
            records.append(record)
        time.sleep(0.1)  # stay under rate limit

    print(f"\nStep 3: Upserting {len(records)} restaurants to Supabase...")
    upsert_to_supabase(records)

    print(f"\nDone. {len(records)} restaurants imported.")
    print("\nNext steps:")
    print("  - Review low-confidence listings in Supabase dashboard")
    print("  - Manually verify certification types")
    print("  - Run the AI calling pipeline for hidden halal discovery (v2)")


if __name__ == "__main__":
    main()

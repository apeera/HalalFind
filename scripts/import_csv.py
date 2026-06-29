#!/usr/bin/env python3
"""
import_csv.py

Bulk-import community-sourced restaurants into Supabase from a CSV file.
No Google Places API key required — pure community data entry.

CSV format (see template.csv):
  name, address, halal_status, cuisine_type, halal_dishes, notes, phone, price_range

Usage:
    pip3 install requests python-dotenv
    python3 import_csv.py restaurants.csv
    python3 import_csv.py restaurants.csv --dry-run   # preview without inserting
    python3 import_csv.py --template                  # print a blank CSV template
"""

import csv
import json
import os
import sys
import requests
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")

VALID_HALAL_STATUSES = {"fully_halal", "partial_halal", "unverified"}
VALID_PRICE_RANGES   = {"$", "$$", "$$$", "$$$$", ""}

TEMPLATE_CSV = """\
name,address,halal_status,cuisine_type,halal_dishes,notes,phone,price_range
Al Bawadi Grill,7216 W 87th St Bridgeview IL 60455,fully_halal,Middle Eastern,"","One of Chicagoland's most popular halal restaurants",(708) 599-1999,$$
Ocean Prime,87 E Wacker Dr Chicago IL 60601,partial_halal,Steakhouse,"8oz Filet Mignon (halal-sourced),12oz NY Strip (halal-sourced)","Manager confirmed halal beef for select cuts. Call ahead.",(312) 496-1908,$$$
"""

# ── Geocoding via Nominatim (free, no key required) ───────────────────────────

def geocode(address: str) -> Optional[tuple[float, float]]:
    """Returns (lat, lng) or None. Uses OpenStreetMap Nominatim — free, no key."""
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": address, "format": "json", "limit": 1},
            headers={"User-Agent": "HalalFind/1.0 (community import)"},
            timeout=5,
        )
        results = r.json()
        if results:
            return float(results[0]["lat"]), float(results[0]["lon"])
    except Exception as e:
        print(f"    Geocode error for '{address}': {e}")
    return None


# ── Row validation ─────────────────────────────────────────────────────────────

def validate_row(row: dict, line: int) -> list[str]:
    errors = []
    if not row.get("name", "").strip():
        errors.append(f"  Line {line}: 'name' is required")
    halal = row.get("halal_status", "").strip().lower()
    if halal not in VALID_HALAL_STATUSES:
        errors.append(f"  Line {line}: halal_status '{halal}' must be one of {VALID_HALAL_STATUSES}")
    price = row.get("price_range", "").strip()
    if price not in VALID_PRICE_RANGES:
        errors.append(f"  Line {line}: price_range '{price}' must be one of {VALID_PRICE_RANGES}")
    return errors


# ── Build Supabase record ─────────────────────────────────────────────────────

def build_record(row: dict, lat: Optional[float], lng: Optional[float]) -> dict:
    halal_dishes_raw = row.get("halal_dishes", "").strip()
    # Support both comma-separated string and JSON array
    if halal_dishes_raw.startswith("["):
        try:
            halal_dishes = json.loads(halal_dishes_raw)
        except Exception:
            halal_dishes = [halal_dishes_raw]
    elif halal_dishes_raw:
        halal_dishes = [d.strip() for d in halal_dishes_raw.split(",") if d.strip()]
    else:
        halal_dishes = []

    halal_status = row.get("halal_status", "unverified").strip().lower()

    return {
        "name":               row.get("name", "").strip(),
        "address":            row.get("address", "").strip() or None,
        "phone":              row.get("phone", "").strip() or None,
        "latitude":           lat or 41.8781,   # Chicago centroid fallback
        "longitude":          lng or -87.6298,
        "halal_status":       halal_status,
        "certification_type": "community_verified",
        "alcohol_served":     False,
        "shared_kitchen":     halal_status == "partial_halal",
        "halal_dishes":       halal_dishes,
        "cuisine_type":       row.get("cuisine_type", "").strip() or None,
        "price_range":        row.get("price_range", "").strip() or None,
        "verified_by":        "community",
        "confidence_score":   0.75 if halal_status == "fully_halal" else 0.6,
        "notes":              row.get("notes", "").strip() or None,
    }


# ── Supabase upsert ───────────────────────────────────────────────────────────

def upsert_records(records: list) -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("\nSUPABASE_URL or SUPABASE_SERVICE_KEY not set in .env — skipping upload.")
        print("Set them in scripts/.env and re-run.")
        return

    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {
        "apikey":        SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type":  "application/json",
        "Prefer":        "resolution=ignore-duplicates,return=minimal",
    }
    chunk_size = 25
    for i in range(0, len(records), chunk_size):
        chunk = records[i: i + chunk_size]
        r = requests.post(url, headers=headers, json=chunk)
        if r.status_code in (200, 201):
            print(f"  ✅ Inserted chunk {i // chunk_size + 1} ({len(chunk)} restaurants)")
        else:
            print(f"  ❌ Error chunk {i // chunk_size + 1}: {r.status_code} {r.text[:200]}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    if "--template" in sys.argv:
        print(TEMPLATE_CSV)
        return

    if len(sys.argv) < 2 or sys.argv[1].startswith("--"):
        print(__doc__)
        sys.exit(1)

    csv_path = sys.argv[1]
    dry_run  = "--dry-run" in sys.argv

    if not os.path.exists(csv_path):
        print(f"File not found: {csv_path}")
        sys.exit(1)

    print(f"=== HalalFind CSV Importer ===")
    print(f"File:    {csv_path}")
    print(f"Mode:    {'DRY RUN' if dry_run else 'LIVE (will write to Supabase)'}\n")

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # Validate all rows first
    all_errors = []
    for i, row in enumerate(rows, start=2):
        all_errors.extend(validate_row(row, i))

    if all_errors:
        print("Validation errors — fix before importing:\n")
        for e in all_errors:
            print(e)
        sys.exit(1)

    print(f"Validated {len(rows)} rows. Geocoding addresses...\n")

    records = []
    for i, row in enumerate(rows, start=1):
        name    = row.get("name", "").strip()
        address = row.get("address", "").strip()
        print(f"  [{i}/{len(rows)}] {name}", end="", flush=True)

        lat, lng = None, None
        if address:
            coords = geocode(address)
            if coords:
                lat, lng = coords
                print(f" → {lat:.4f}, {lng:.4f}")
            else:
                print(f" → geocode failed, using Chicago centroid")
        else:
            print(f" → no address, using Chicago centroid")

        records.append(build_record(row, lat, lng))

    print(f"\n{'─' * 50}")
    print(f"Ready to import {len(records)} restaurants:\n")
    for r in records:
        dishes = f" | dishes: {', '.join(r['halal_dishes'])}" if r["halal_dishes"] else ""
        print(f"  {r['halal_status']:14s}  {r['name']}{dishes}")

    if dry_run:
        print("\n[DRY RUN] No data written. Remove --dry-run to upload.")
        return

    print(f"\nUploading to Supabase...")
    upsert_records(records)
    print(f"\nDone. {len(records)} restaurants processed.")
    print("Next: run import_csv.py again with new data any time community members share more spots.")


if __name__ == "__main__":
    main()

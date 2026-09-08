#!/usr/bin/env python3
"""Build ONE current, callable verification sheet from the scattered call sheets.

Why this exists: scripts/ accumulated 13 call_sheet*.csv files from different
pipelines and dates, with no way to tell which was live. The authoritative one is
call_sheet_full_audit.csv (the 2026-07-04 full audit), plus call_sheet_dishes.csv
for hidden-halal listings that never got their dishes named. Both predate the
current DB, and most rows carry no phone number - which made them unusable for
the one thing they exist for.

This script merges those two, drops entries already resolved in the live DB,
looks up missing phone numbers via Google Places, and writes a single sheet
ordered by priority: scripts/CALL_SHEET_CURRENT.csv

Read-only against the database. Nothing here writes to Supabase.

Usage:
    python3 build_call_sheet.py
    python3 build_call_sheet.py --no-lookup     # skip Places (no API spend)

Requires in scripts/.env: SUPABASE_URL, SUPABASE_SERVICE_KEY, GOOGLE_PLACES_API_KEY
"""
import argparse
import csv
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES = [
    ("call_sheet_full_audit.csv", "audit"),
    ("call_sheet_dishes.csv", "dishes"),
]
OUT = os.path.join(HERE, "CALL_SHEET_CURRENT.csv")


def load_env():
    env = {}
    path = os.path.join(HERE, ".env")
    if not os.path.exists(path):
        sys.exit("missing scripts/.env")
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def norm(s):
    """Fold to ascii-alphanumeric so mojibake and curly quotes still match.

    The source CSVs contain both ("Complimentary CafÃ©", "Atino's" with a curly
    apostrophe) while the DB was later cleaned, so naive matching misses rows.
    """
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = s.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def http_json(url, data=None, headers=None, timeout=30):
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers or {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def fetch_live(env):
    key = env["SUPABASE_SERVICE_KEY"]
    return http_json(
        f"{env['SUPABASE_URL']}/rest/v1/restaurants"
        "?select=id,name,address,phone,website,halal_status,halal_dishes,last_verified_date",
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
    )


def lookup_phone(api_key, name, address):
    """Google Places text search -> national phone number. None on any failure."""
    try:
        data = http_json(
            "https://places.googleapis.com/v1/places:searchText",
            data={"textQuery": f"{name} {address}"},
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask":
                    "places.displayName,places.nationalPhoneNumber,places.formattedAddress",
            },
        )
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
        return None
    places = data.get("places") or []
    if not places:
        return None
    # Only trust the hit if the name actually corresponds - a text search will
    # happily return a nearby different business otherwise, and calling the wrong
    # restaurant to ask about halal is worse than having no number.
    got = norm(places[0].get("displayName", {}).get("text", ""))
    want = norm(name)
    if not (got.startswith(want[:10]) or want.startswith(got[:10])):
        return None
    return places[0].get("nationalPhoneNumber")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--no-lookup", action="store_true",
                   help="skip Google Places phone lookup")
    args = p.parse_args()
    env = load_env()

    live = fetch_live(env)
    by_name = {}
    for r in live:
        by_name.setdefault(norm(r["name"]), []).append(r)

    entries, seen = [], set()
    for fname, kind in SOURCES:
        path = os.path.join(HERE, fname)
        if not os.path.exists(path):
            print(f"  (skipping missing {fname})")
            continue
        for row in csv.DictReader(open(path)):
            name = row.get("name") or row.get("restaurant") or ""
            if not name:
                continue
            key = norm(name)
            if key in seen:
                continue
            seen.add(key)
            match = by_name.get(key)
            if not match:
                continue                     # gone from the DB -> nothing to verify
            db = match[0]
            dishes = db.get("halal_dishes") or []
            # A dishes-sheet row is resolved once someone named the halal dishes.
            if kind == "dishes" and isinstance(dishes, list) and dishes:
                continue
            entries.append({
                "priority": row.get("priority") or ("high" if kind == "dishes" else "normal"),
                "name": db["name"],
                "status": db["halal_status"],
                "phone": db.get("phone") or "",
                "address": db.get("address") or "",
                "website": db.get("website") or "",
                "ask": row.get("reason") or row.get("note") or
                      "hidden-halal listing with no dishes named - ask which items are halal",
                "source": fname,
            })

    missing = [e for e in entries if not e["phone"]]
    if missing and not args.no_lookup:
        print(f"looking up {len(missing)} missing phone numbers via Google Places...")
        for e in missing:
            got = lookup_phone(env["GOOGLE_PLACES_API_KEY"], e["name"], e["address"])
            if got:
                e["phone"] = got
                e["phone_source"] = "google_places"
            print(f"   {e['name'][:38]:40} {got or 'NOT FOUND'}")

    order = {"high": 0, "normal": 1}
    entries.sort(key=lambda e: (order.get(e["priority"], 2), e["name"]))

    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["called", "priority", "name", "phone", "status",
                    "what_to_ask", "address", "website", "source"])
        for e in entries:
            w.writerow(["", e["priority"], e["name"], e["phone"], e["status"],
                        e["ask"][:150], e["address"], e["website"], e["source"]])

    have = sum(1 for e in entries if e["phone"])
    high = sum(1 for e in entries if e["priority"] == "high")
    print(f"\nwrote {OUT}")
    print(f"  entries      : {len(entries)}  ({high} high priority)")
    print(f"  with a phone : {have}/{len(entries)}")
    print("\nRead-only: nothing was written to the database.")


if __name__ == "__main__":
    main()

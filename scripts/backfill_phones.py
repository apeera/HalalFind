#!/usr/bin/env python3
"""Backfill missing restaurant phone numbers from Google Places.

Only ~49% of listings had a phone, so the detail page's Call button was
missing on half the app. Looks up each phone-less row via Places text search
(name + address), applies the same name-match guard as build_call_sheet.py -
a wrong number is worse than none - and PATCHes only the phone field.

Touches NOTHING but `phone`. Never halal_status, never notes.

Usage:
    python3 backfill_phones.py --dry-run      # look up, print, write nothing
    python3 backfill_phones.py --apply        # write found numbers
    python3 backfill_phones.py --apply --limit 20

Cost: one Places text search per phone-less row (~$0.03 each).
Requires in scripts/.env: GOOGLE_PLACES_API_KEY, SUPABASE_URL, SUPABASE_SERVICE_KEY
"""
import argparse
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def load_env():
    env = {}
    for line in open(os.path.join(HERE, ".env")):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = s.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def http_json(url, data=None, headers=None, method=None, timeout=30):
    req = urllib.request.Request(
        url, data=json.dumps(data).encode() if data is not None else None,
        headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return json.loads(body) if body else None


def lookup_phone(api_key, name, address):
    try:
        data = http_json(
            "https://places.googleapis.com/v1/places:searchText",
            data={"textQuery": f"{name} {address}"},
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask":
                    "places.displayName,places.nationalPhoneNumber",
            })
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
        return None
    places = (data or {}).get("places") or []
    if not places:
        return None
    got, want = norm(places[0].get("displayName", {}).get("text", "")), norm(name)
    # Name-match guard: a confidently wrong phone number is worse than none.
    if not (got.startswith(want[:10]) or want.startswith(got[:10])):
        return None
    return places[0].get("nationalPhoneNumber")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args()
    if not (args.apply or args.dry_run):
        sys.exit("pass --dry-run or --apply")
    env = load_env()
    key = env["SUPABASE_SERVICE_KEY"]
    sb = {"apikey": key, "Authorization": f"Bearer {key}"}

    rows = http_json(
        f"{env['SUPABASE_URL']}/rest/v1/restaurants"
        "?select=id,name,address&phone=is.null&order=name", headers=sb)
    if args.limit:
        rows = rows[:args.limit]
    print(f"{len(rows)} listings missing a phone")

    found = failed = 0
    for i, r in enumerate(rows, 1):
        phone = lookup_phone(env["GOOGLE_PLACES_API_KEY"], r["name"], r["address"])
        if phone:
            found += 1
            if args.apply:
                http_json(
                    f"{env['SUPABASE_URL']}/rest/v1/restaurants?id=eq.{r['id']}",
                    data={"phone": phone}, method="PATCH",
                    headers={**sb, "Content-Type": "application/json",
                             "Prefer": "return=minimal"})
        else:
            failed += 1
        if i % 25 == 0 or i == len(rows):
            print(f"  {i}/{len(rows)}  found={found} no-match={failed}")

    print(f"\n{'WROTE' if args.apply else 'DRY RUN (nothing written)'}: "
          f"{found} numbers, {failed} unresolved")


if __name__ == "__main__":
    main()

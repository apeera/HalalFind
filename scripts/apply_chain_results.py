#!/usr/bin/env python3
"""
apply_chain_results.py

Applies the verified results from chain_inference.csv back to the Supabase
restaurants table. These restaurants are ALREADY in the DB (they came out of it
as 'unverified') — so this UPDATES their halal_status / alcohol_served, it does
NOT insert new rows. (Use import_csv.py only for brand-new restaurants.)

Human-in-the-loop: by default it only applies rows you've marked approved=yes in
the CSV. Use --auto-approve to also apply high-confidence rows automatically.

Usage:
    python3 apply_chain_results.py                      # dry run, approved=yes rows only
    python3 apply_chain_results.py --apply              # actually write to Supabase
    python3 apply_chain_results.py --auto-approve 0.9   # also apply conf>=0.9 confirmed rows
    python3 apply_chain_results.py --auto-approve 0.9 --apply

Matching: by exact name + address prefix (these came from the DB, so names match).
Only updates rows whose this_location_halal is yes/likely — never pushes a 'no'.
"""

import os
import csv
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
CSV_FILE = os.path.join(os.path.dirname(__file__), "chain_inference.csv")


def fetch_db_restaurants():
    """Map of name.lower() -> list of {id, name, address, halal_status}."""
    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
    out = {}
    offset = 0
    while True:
        r = requests.get(url, headers=headers, params={
            "select": "id,name,address,halal_status", "order": "name",
            "limit": 1000, "offset": offset}, timeout=30)
        r.raise_for_status()
        batch = r.json()
        for row in batch:
            out.setdefault(row["name"].strip().lower(), []).append(row)
        if len(batch) < 1000:
            break
        offset += 1000
    return out


def find_match(lead, db_by_name):
    """Match a CSV lead to the exact DB row by name (+ address prefix tiebreak)."""
    cands = db_by_name.get(lead["name"].strip().lower(), [])
    if len(cands) == 1:
        return cands[0]
    if not cands:
        return None
    # multiple same-name rows → disambiguate by address prefix
    addr = (lead.get("address") or "").lower()[:15]
    for c in cands:
        if addr and addr in (c.get("address") or "").lower():
            return c
    return cands[0]  # fall back to first


def to_bool(v):
    return str(v).strip().lower() in ("true", "1", "yes")


def main():
    do_apply = "--apply" in sys.argv
    auto = None
    if "--auto-approve" in sys.argv:
        try:
            auto = float(sys.argv[sys.argv.index("--auto-approve") + 1])
        except (IndexError, ValueError):
            auto = 0.9
    # --exclude "Name One,Name Two" : hold specific rows for manual review
    exclude = set()
    if "--exclude" in sys.argv:
        try:
            exclude = {n.strip().lower() for n in sys.argv[sys.argv.index("--exclude") + 1].split(",")}
        except IndexError:
            pass

    if not SUPABASE_URL or not SUPABASE_KEY:
        print("Error: SUPABASE_URL / SUPABASE_SERVICE_KEY not set in .env")
        return
    if not os.path.exists(CSV_FILE):
        print(f"Error: {CSV_FILE} not found — run infer_chains.py first.")
        return

    mode = "APPLY (writing to Supabase)" if do_apply else "DRY RUN (use --apply to write)"
    print(f"=== Apply Chain Results — {mode} ===")
    if auto is not None:
        print(f"Auto-approving confirmed rows with confidence >= {auto}")
    print()

    rows = list(csv.DictReader(open(CSV_FILE)))
    db_by_name = fetch_db_restaurants()

    updated = skipped = not_found = held = 0
    for lead in rows:
        if lead["name"].strip().lower() in exclude:
            print(f"  ⏸️  held for manual review: {lead['name']}")
            held += 1
            continue
        try:
            conf = float(lead.get("confidence") or 0)
        except ValueError:
            conf = 0.0
        loc = (lead.get("this_location_halal") or "").lower()
        approved = to_bool(lead.get("approved"))
        auto_ok = auto is not None and conf >= auto and loc in ("yes", "likely")

        # Decide whether to apply this row
        if not (approved or auto_ok):
            skipped += 1
            continue
        if loc not in ("yes", "likely"):
            skipped += 1   # never push a "no"/"unknown"
            continue

        match = find_match(lead, db_by_name)
        if not match:
            print(f"  ⚠️  no DB match: {lead['name']}")
            not_found += 1
            continue

        new_status = lead.get("halal_status", "unverified")
        if new_status == match["halal_status"]:
            skipped += 1
            continue

        patch = {
            "halal_status": new_status,
            "alcohol_served": to_bool(lead.get("alcohol_served")),
            "verified_by": "community",
            "confidence_score": min(1.0, max(0.0, conf)),
            "notes": (lead.get("reasoning") or "")[:500],
        }
        tag = "AUTO" if (auto_ok and not approved) else "approved"
        print(f"  {match['halal_status']:10} → {new_status:12} [{tag}] {lead['name'][:40]}")

        if do_apply:
            r = requests.patch(
                f"{SUPABASE_URL}/rest/v1/restaurants",
                headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}",
                         "Content-Type": "application/json", "Prefer": "return=minimal"},
                params={"id": f"eq.{match['id']}"}, json=patch, timeout=20,
            )
            if r.status_code not in (200, 204):
                print(f"      ✗ update failed: {r.text[:120]}")
                continue
        updated += 1

    print(f"\n{'Updated' if do_apply else 'Would update'}: {updated}  |  "
          f"skipped (not approved / no change): {skipped}  |  held: {held}  |  no DB match: {not_found}")
    if not do_apply and updated:
        print("Re-run with --apply to write these changes to Supabase.")


if __name__ == "__main__":
    main()

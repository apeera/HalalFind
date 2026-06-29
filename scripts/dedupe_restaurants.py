#!/usr/bin/env python3
"""
dedupe_restaurants.py — collapse duplicate restaurant rows in Supabase.

Repeated seed runs (import_restaurants / import_csv / MockData pushes) inserted the
SAME restaurant multiple times. This stacks pins on the map and inflates every
status count. This script finds groups of rows that are the SAME place (same
normalized name + same street-number/street-start) and keeps ONE survivor,
deleting the rest.

SAFETY:
  - ALWAYS writes a full backup of every row to restaurants_backup_<n>.json first.
  - Dry-run by default. Prints exactly what it would delete. Use --apply to write.
  - Survivor choice (deterministic):
      1. best status: fully_halal > partial_halal > unverified
         (so a verified copy always beats an unverified stale dupe)
      2. richest row: most non-empty fields
      3. lowest id (stable tiebreak)
  - Groups that mix fully_halal AND partial_halal (a real classification question,
    not pure redundancy) are HELD by default and listed for manual review — pass
    --resolve-mixed to let the status-priority rule pick (keeps fully_halal).

USAGE:
    python3 dedupe_restaurants.py                  # dry run + backup
    python3 dedupe_restaurants.py --apply          # delete redundant rows
    python3 dedupe_restaurants.py --apply --resolve-mixed
"""
from __future__ import annotations
import os, re, sys, json, requests
from collections import defaultdict
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
URL = os.environ["SUPABASE_URL"]
KEY = os.environ["SUPABASE_SERVICE_KEY"]
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}

STATUS_RANK = {"fully_halal": 3, "partial_halal": 2, "unverified": 1, None: 0, "": 0}


def norm_name(n: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (n or "").lower())


def norm_addr(a: str) -> str:
    a = (a or "").lower()
    a = re.sub(r",?\s*usa$", "", a)
    a = re.sub(r"[^a-z0-9]", "", a)
    return a[:18]   # street# + street start — robust to ", Chicago, IL" vs "Chicago IL"


def richness(row: dict) -> int:
    return sum(1 for v in row.values() if v not in (None, "", [], {}))


def fetch_all() -> list:
    rows, offset = [], 0
    while True:
        r = requests.get(f"{URL}/rest/v1/restaurants", headers=H,
                         params={"select": "*", "limit": 1000, "offset": offset}, timeout=60)
        r.raise_for_status()
        batch = r.json()
        rows += batch
        if len(batch) < 1000:
            break
        offset += 1000
    return rows


def next_backup_path() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    i = 1
    while os.path.exists(os.path.join(here, f"restaurants_backup_{i}.json")):
        i += 1
    return os.path.join(here, f"restaurants_backup_{i}.json")


def pick_survivor(group: list) -> dict:
    return sorted(group, key=lambda r: (
        -STATUS_RANK.get(r.get("halal_status"), 0),
        -richness(r),
        str(r.get("id")),
    ))[0]


def main():
    do_apply = "--apply" in sys.argv
    resolve_mixed = "--resolve-mixed" in sys.argv

    rows = fetch_all()
    print(f"Fetched {len(rows)} rows.")

    # Always back up before doing anything.
    bpath = next_backup_path()
    with open(bpath, "w") as f:
        json.dump(rows, f, indent=2, default=str)
    print(f"Backup written: {os.path.basename(bpath)}\n")

    groups = defaultdict(list)
    for r in rows:
        groups[(norm_name(r.get("name")), norm_addr(r.get("address")))].append(r)
    dups = {k: v for k, v in groups.items() if len(v) > 1}

    to_delete, held = [], []
    for k, g in sorted(dups.items(), key=lambda x: -len(x[1])):
        statuses = {r.get("halal_status") for r in g}
        is_mixed_verified = "fully_halal" in statuses and "partial_halal" in statuses
        if is_mixed_verified and not resolve_mixed:
            held.append(g)
            continue
        survivor = pick_survivor(g)
        losers = [r for r in g if r["id"] != survivor["id"]]
        to_delete.extend(losers)
        tag = "MIXED→keep-fully" if is_mixed_verified else ""
        print(f"  {len(g)}x {survivor['name'][:34]:34} keep[{survivor['halal_status']}] "
              f"del {len(losers)} {tag}")

    print(f"\nDuplicate groups: {len(dups)} | rows to delete: {len(to_delete)} | "
          f"held (mixed fully/partial): {len(held)}")
    if held:
        print("\nHELD for manual review (fully_halal vs partial_halal — your call):")
        for g in held:
            locs = ", ".join(f"[{r['halal_status']}]" for r in g)
            print(f"  - {g[0]['name']}  {locs}  (--resolve-mixed keeps fully_halal)")

    if not do_apply:
        print(f"\nDRY RUN. Re-run with --apply to delete {len(to_delete)} rows. "
              f"Backup already saved to {os.path.basename(bpath)}.")
        return

    deleted = 0
    for r in to_delete:
        resp = requests.delete(f"{URL}/rest/v1/restaurants", headers=H,
                              params={"id": f"eq.{r['id']}"}, timeout=20)
        if resp.status_code in (200, 204):
            deleted += 1
        else:
            print(f"  ✗ delete failed for {r['name']}: {resp.status_code} {resp.text[:80]}")
    print(f"\nDeleted {deleted}/{len(to_delete)} redundant rows. "
          f"Restore from {os.path.basename(bpath)} if needed.")


if __name__ == "__main__":
    main()

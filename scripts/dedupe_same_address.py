#!/usr/bin/env python3
"""
dedupe_same_address.py — merge rows that share the SAME address AND are clearly
the same restaurant (name variants, or a junk row literally named after its
address). Rows at the same address with genuinely DIFFERENT names are HELD for
manual review (could be real co-located businesses or a geocode collision).

  python3 dedupe_same_address.py            # dry-run
  python3 dedupe_same_address.py --apply    # delete the redundant variant rows
Backup of deleted rows -> dedupe_same_address_backup.json
"""
from __future__ import annotations
import os, re, sys, json, requests
from collections import defaultdict
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
RANK = {"fully_halal": 3, "partial_halal": 2, "unverified": 1, None: 0, "": 0}

def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())
def naddr(a):
    a = (a or "").lower().replace(", usa", "")
    a = re.sub(r"\b(chicago|il|illinois|usa)\b", "", a)
    return re.sub(r"[^a-z0-9]", "", a)
def firstword(n): return norm((n or "").split()[0]) if (n or "").split() else ""
def richness(r): return sum(1 for v in r.values() if v not in (None, "", [], {}))

def is_junk(r, addr_norm):
    n = norm(r["name"])
    return len(n) >= 6 and addr_norm.startswith(n)  # name IS the address

def are_variants(reals):
    base = min((norm(r["name"]) for r in reals), key=len)
    for r in reals:
        n = norm(r["name"])
        fw_ok = len(firstword(r["name"])) >= 4 and firstword(r["name"]) == firstword(min(reals, key=lambda x: len(norm(x["name"])))["name"])
        if not (n.startswith(base) or base.startswith(n) or base in n or n in base or fw_ok):
            return False
    return True

def survivor(cands):
    return sorted(cands, key=lambda r: (-RANK.get(r.get("halal_status"), 0), -richness(r)))[0]

def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                        params={"select": "*", "limit": "2000"}, timeout=40).json()
    groups = defaultdict(list)
    for r in rows:
        if naddr(r["address"]): groups[naddr(r["address"])].append(r)
    dupes = {k: v for k, v in groups.items() if len(v) > 1}

    deleted, held = [], []
    for addr_norm, members in dupes.items():
        junk = [m for m in members if is_junk(m, addr_norm)]
        real = [m for m in members if m not in junk]
        if len(real) <= 1:
            keep = (real or members)[0]
            drop = [m for m in members if m["id"] != keep["id"]]
        elif are_variants(real):
            keep = survivor(real)
            drop = [m for m in members if m["id"] != keep["id"]]
        else:
            held.append(members); continue
        # keep the best DATA row, but rename it to the cleanest variant name
        cand_names = [m["name"] for m in (real if real else members)]
        clean_name = min(cand_names, key=lambda n: (("(" in n or " - " in n), len(n)))
        rename = clean_name if clean_name != keep["name"] else None
        print(f"  MERGE  {clean_name[:34]:34} <- drop {len(drop)}  ({keep['address'][:32]})"
              + (f"  [rename from '{keep['name']}']" if rename else ""))
        for d in drop:
            print(f"           x {d['name']}")
            deleted.append(d)
            if APPLY:
                requests.delete(f"{URL}/rest/v1/restaurants?id=eq.{d['id']}", headers=HW, timeout=20)
        if APPLY and rename:
            requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{keep['id']}", headers=HW,
                           json={"name": clean_name}, timeout=20)

    if deleted:
        with open(os.path.join(HERE, "dedupe_same_address_backup.json"), "w") as f:
            json.dump(deleted, f, indent=2, default=str)
    print(f"\n  --- HELD (different names, same address — manual review) ---")
    for g in held:
        print(f"   {g[0]['address'][:38]}: " + " | ".join(f"{m['name']}" for m in g))
    print(f"\n=== {'APPLIED' if APPLY else 'DRY-RUN'} | merged_groups deleted {len(deleted)} rows | held {len(held)} ===")
    if not APPLY: print("re-run with --apply to delete (backup -> dedupe_same_address_backup.json).")

if __name__ == "__main__":
    main()

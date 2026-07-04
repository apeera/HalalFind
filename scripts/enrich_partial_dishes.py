#!/usr/bin/env python3
"""
enrich_partial_dishes.py — name the halal dishes on dish-less partial listings.

The anti-hedge rule: a Hidden Halal listing must say WHICH dishes are halal.
For every partial_halal row with empty halal_dishes, run the v3 verifier and
populate halal_dishes from the GROUNDED halal_item (never from cuisine priors).

Scope guard: status is NEVER changed here — these rows were just audited
(2026-07-04) as genuinely partial. If the verifier finds a fully_halal verdict,
it's logged to enrich_upgrade_candidates.csv for a later 2nd-opinion pass, not
applied. If nothing grounded is found, the row goes on the call sheet for a
dish-confirmation call.

DRY-RUN unless --apply. Resumable via note stamp.
"""
from __future__ import annotations
import os, sys, csv, time, requests
from datetime import date
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import verify_halal_v3 as v3

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
TODAY = date.today().isoformat()
STAMP = f"Dish enrichment {TODAY}"
CALLS = "call_sheet_dishes.csv"
UPGRADES = "enrich_upgrade_candidates.csv"


def dishes_from(item):
    if not item:
        return []
    txt = str(item)
    if txt.strip().lower() in ("none", "none found", "whole menu", "unknown", "n/a"):
        return []
    parts = [p.strip(" .") for chunk in txt.split(";") for p in chunk.split(" | ")]
    return [p for p in parts if 3 <= len(p) <= 90][:4]


def call_row(name, addr, reason):
    new = not os.path.exists(CALLS)
    with open(CALLS, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["name", "address", "reason"])
        w.writerow([name, addr, reason])


def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                        params={"select": "id,name,address,halal_status,halal_dishes,notes",
                                "halal_status": "eq.partial_halal", "limit": "500"},
                        timeout=30).json()
    todo = [r for r in rows if not (r.get("halal_dishes") or [])
            and STAMP not in (r.get("notes") or "")]
    print(f"dish-less partials to enrich: {len(todo)}  ({'APPLY' if APPLY else 'DRY-RUN'})")

    enriched = called = upgrades = 0
    for i, r in enumerate(todo, 1):
        res = v3.verify(r["name"], r.get("address", ""))
        facts = res.get("facts") or {}
        dishes = dishes_from(facts.get("halal_item"))
        verdict = res["status"]
        if verdict == "fully_halal":
            upgrades += 1
            new = not os.path.exists(UPGRADES)
            with open(UPGRADES, "a", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["id", "name", "why", "quote"])
                w.writerow([r["id"], r["name"], res.get("why", ""),
                            (facts.get("halal_quote") or "")[:200]])
        if dishes:
            enriched += 1
            body = {"halal_dishes": dishes,
                    "notes": (f"{STAMP}: dishes named from grounded evidence "
                              f"({facts.get('evidence')}). | {r.get('notes') or ''}")[:1800]}
            print(f"[{i}/{len(todo)}] {r['name'][:34]:34} DISHES: {', '.join(dishes)[:70]}")
            if APPLY:
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}",
                               headers=HW, json=body, timeout=20)
        else:
            called += 1
            print(f"[{i}/{len(todo)}] {r['name'][:34]:34} no grounded dishes -> call sheet")
            call_row(r["name"], r.get("address", ""), f"partial with no named dishes; verdict={verdict}")
            if APPLY:
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                               json={"notes": (f"{STAMP}: no grounded dishes found online -> "
                                               f"call sheet. | {r.get('notes') or ''}")[:1800]}, timeout=20)
        time.sleep(2)

    print(f"\nenriched={enriched}  call-sheet={called}  upgrade-candidates={upgrades}")
    print(f"call sheet: scripts/{CALLS} | upgrade candidates: scripts/{UPGRADES}")


if __name__ == "__main__":
    main()

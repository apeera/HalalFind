#!/usr/bin/env python3
"""
apply_audit_fixes.py — enact the HUMAN-REVIEWED full-DB audit outcome (2026-07-04).

Inputs: audit_final_actions.csv + reverify_evidence.json (second opinions) +
founder decision (Ocean Prime & Serai: no firsthand knowledge -> call list).

Review rules applied:
  - 2 runs AGREE           -> enact
  - 2 runs DISAGREE        -> 3rd tiebreak run, majority wins (Deccan/Turquoise/Nile)
  - false-pork w/ cert     -> keep fully, cite certification (Tahoora, HMS)
  - Seven Bar exception    -> first-party menu names halal items, pork=none:
                              keep partial + name dishes + call sheet (human call)
  - every downgrade/keep-partial names its halal dishes where grounded (anti-hedge)
DRY-RUN unless --apply. Never deletes. Idempotent via note stamp.
"""
from __future__ import annotations
import os, sys, csv, json, time, requests
from datetime import date
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import verify_halal_v3 as v3

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
TODAY = date.today().isoformat()
STAMP = f"Full-DB audit {TODAY} (v3 x2 + review)"
CALLS = "call_sheet_full_audit.csv"

EV = {e["name"]: e for e in json.load(open("reverify_evidence.json"))}

UNPUBLISH = {  # name: (call priority, reason)
    "Gold Coast Hot Dog": ("normal", "pork-centric (Polish/Italian sausage); halal shawarma claim ungrounded"),
    "Serai": ("normal", "PORK ON MENU (BBQ pork noodle soup, bacon-wrapped shrimp) — May scrape false positive"),
    "Blaze N Grill": ("high", "halal burgers/gyro listed on Zabihah but bacon add-on present; confirm by phone"),
    "Ocean Prime": ("high", "flagship hidden-halal claim; no grounded evidence online (expected for hidden) — founder: no firsthand"),
    "Calvetti Meats": ("normal", "butcher sells halal cuts AND custom pork chops; halal claim needs direct confirmation"),
    "Cafe Pyala": ("high", "Pakistani (likely halal) but no online grounding; quick call"),
    "Complimentary CafÃ©": ("normal", "halal empanada is verbal/upon-request evidence only"),
    "Protein Bar": ("normal", "bacon burrito on menu; no halal evidence found"),
    "Lilac Tiger": ("normal", "no halal evidence found either run"),
    "Giordano's (Des Plaines)": ("high", "halal sausage/pepperoni deep dish signals (ethos.market); famous if confirmed"),
    "Atino’s Pizza & Mediterranean Cuisine": ("normal", "whole-menu claim from delivery menu only; unreplicated"),
    "Yalla Meat": ("high", "first-party site claims whole-menu halal; pork-typical(BBQ) cap — confirm by phone"),
}
DOWNGRADES = {  # name: dishes (may be empty -> also call sheet)
    "The Qahwa": [],
    "Matari Coffee Co.": ["Halal croissant sandwiches (turkey and more)"],
}
KEEP_ENRICH = {  # keep current status, add grounded dishes
    "Seven Bar & Restaurant": ["Halal Pepperoni Pizza", "Halal Bacon / Sausage / Pepperoni Pizza"],
    "Alwatan Bakery": ["Halal meat pies"],
}
KEEP_FULLY_CERT = {"Tahoora Sweet & Bakery": "HMS-certified (hmsusa.org certified-detail/tahoora-sweet-bakery)"}
UPGRADE = {"MOTW Coffee and Pastries": "whole-menu halal, verified twice (specialty coffee + Arabic pastries)"}
TIEBREAK = ["Deccan Spice", "Turquoise CafÃ©", "The Nile of Hyde Park"]


def rows_by_name():
    out = {}
    for r in requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                          params={"select": "id,name,address,halal_status,notes,halal_dishes",
                                  "limit": "2000"}, timeout=30).json():
        out.setdefault(r["name"], []).append(r)
    return out


def patch(row, body, label):
    if STAMP.split(" (")[0] in (row.get("notes") or ""):
        print(f"  SKIP (already stamped) {row['name']}")
        return
    if not APPLY:
        print(f"  DRY {label}")
        return
    r = requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{row['id']}", headers=HW, json=body, timeout=20)
    print(f"  {label} -> {'OK' if r.status_code in (200,204) else f'HTTP {r.status_code}: {r.text[:100]}'}")


def note(row, line):
    return (f"{STAMP}: {line} | {row.get('notes') or ''}").strip(" |")[:1800]


def call_row(name, addr, pri, reason):
    new = not os.path.exists(CALLS)
    with open(CALLS, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["priority", "name", "address", "reason"])
        w.writerow([pri, name, addr, reason])


def main():
    db = rows_by_name()
    mode = "APPLY" if APPLY else "DRY-RUN"
    print(f"=== apply reviewed audit ({mode}) ===")

    for name, (pri, why) in UNPUBLISH.items():
        for row in db.get(name, []):
            if row["halal_status"] == "unverified":
                continue
            patch(row, {"halal_status": "unverified", "notes": note(row, f"unpublished -> call list. {why}")},
                  f"UNPUB {name[:34]:34} {row['halal_status']} -> unverified")
            call_row(name, row["address"], pri, why)

    for name, dishes in DOWNGRADES.items():
        for row in db.get(name, []):
            if row["halal_status"] != "fully_halal":
                continue
            body = {"halal_status": "partial_halal", "last_verified_date": TODAY,
                    "notes": note(row, "downgraded fully->partial: halal items grounded, whole menu NOT established")}
            if dishes:
                body["halal_dishes"] = dishes
            else:
                call_row(name, row["address"], "normal", "downgraded to partial; dishes unknown — confirm by phone")
            patch(row, body, f"DOWN  {name[:34]:34} fully -> partial")

    for name, dishes in KEEP_ENRICH.items():
        for row in db.get(name, []):
            patch(row, {"halal_dishes": dishes, "last_verified_date": TODAY,
                        "notes": note(row, "kept: first-party/grounded halal items named (see dishes)")},
                  f"DISH  {name[:34]:34} named dishes, status kept")
            if name == "Seven Bar & Restaurant":
                call_row(name, row["address"], "high", "menu shows all-halal-labeled meats; confirm whole menu -> possible fully_halal upgrade")

    for name, cert in KEEP_FULLY_CERT.items():
        for row in db.get(name, []):
            patch(row, {"last_verified_date": TODAY, "notes": note(row, f"kept FULLY halal — {cert}; first-run pork claim NOT replicated")},
                  f"CERT  {name[:34]:34} fully confirmed (certification)")

    for name, why in UPGRADE.items():
        for row in db.get(name, []):
            if row["halal_status"] != "partial_halal":
                continue
            patch(row, {"halal_status": "fully_halal", "last_verified_date": TODAY,
                        "notes": note(row, f"UPGRADED partial->fully: {why}")},
                  f"UP    {name[:34]:34} partial -> fully")

    print(f"\n=== tiebreak runs (best of 3) ===")
    for name in TIEBREAK:
        rows = db.get(name, [])
        if not rows:
            print(f"  {name}: not found"); continue
        row = rows[0]
        res = v3.verify(name, row.get("address", ""))
        third = res["status"]
        ev = EV.get(name, {})
        votes = [ev.get("first_verdict"), ev.get("second_verdict"), third]
        fully = votes.count("fully_halal")
        print(f"  {name[:30]:30} votes={votes}")
        if fully >= 2:
            patch(row, {"last_verified_date": TODAY,
                        "notes": note(row, f"kept FULLY halal — 2-of-3 verifier runs confirm whole-menu halal ({votes})")},
                  f"KEEP  {name[:34]:34} fully (majority)")
        else:
            patch(row, {"halal_status": "unverified",
                        "notes": note(row, f"conflicting verifier runs ({votes}) -> call to resolve")},
                  f"UNPUB {name[:34]:34} -> unverified (no majority)")
            call_row(name, row["address"], "high", f"verifier runs conflict {votes}; phone to resolve")
        time.sleep(2)

    print(f"\nmode={mode} | call sheet: scripts/{CALLS}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
apply_partial_fixes.py — enact the reviewed Hidden-Halal corrections (2026-07-03).

Sources: sweep_partial_review.csv + partial_fix_review.csv (v3-verified, human-reviewed).

Phase A (deterministic, evidence already grounded):
  - FLIP 6 confirmed rows partial_halal -> fully_halal
  - ENRICH genuine partials with their NAMED halal dishes (the anti-hedge rule:
    a partial listing must say WHICH dishes are halal)
  - Cafe Istanbul: contradictory evidence (staff "all meat halal" vs pork item
    found) -> keep partial, route to call sheet

Phase B: RETRY the rows whose first verify returned "no facts" — a consecutive
  failure streak (rows 12-33) = API/tooling failure, NOT evidence. Safety guard:
  if the retry batch itself mostly fails, ABORT unpublishing (tooling failure
  must never unpublish — same rule as audit_db.py). Genuine no-evidence after a
  healthy retry -> unverified + call sheet (publish-only-KNOWN rule).

Phase C: report remaining partials whose notes blame ALCOHOL — the legacy
  mislabel (status is about FOOD; alcohol never makes a place partial).

DRY-RUN unless --apply. Never deletes a row.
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
STAMP = f"Partial-label audit {TODAY} (v3 verifier)"
CALLS = "call_sheet_partial_fix.csv"
LOG = "apply_partial_fixes_log.csv"

# ---- Phase A: grounded verdicts from partial_fix_review.csv ----
FLIPS = {  # id: evidence quote (from the verifier run)
    "bec8aca5-8954-445a-9877-8f40aec4587c": "All meat is halal — HalalRun listing",
    "dd4e46e8-a0f4-4619-9c40-f0036c9c03e0": "HMS USA certified; '100% zabiha halal meat' (reviews)",
    "83fb9431-1416-4da7-8a8b-a63eaef06063": "Site: 'fine Zabiha Halal Mediterranean Cuisine'",
    "8f84570e-3f23-40b6-8066-9749eb580833": "Owner: 'Everything we make is 100% zabiha halal!'",
    "88d533ab-8704-498a-9181-b5dbf33b625b": "'100% Halal' — menu items explicitly labeled halal",
    "a5d9ed90-0bc7-408b-b0fa-4c3f8a799393": "HMS certified Rayan's Halal Market (Oct 2024)",
}
ENRICH = {  # id: (dishes list, note)
    "95053630-e0ee-4a06-95b5-b046a8603b3e": (
        ["Beef Kebab Wrap", "Lamb Curry Wrap / Bowl"],
        "Staff: beef and lamb are halal; CHICKEN IS NOT halal."),
    "4adc9c49-19d2-4b0c-a54e-51ec3bfa4d32": (
        ["Halal Crispy Chicken Tenders (third-party certified)"],
        "Naf Naf: menu offers BOTH halal-certified and non-halal options; "
        "tenders certified (Halal Transactions of Omaha)."),
    "03fc2cd0-38f7-4656-9094-6fdf2ffe350c": (
        ["Halal Crispy Chicken Tenders (third-party certified)"],
        "Naf Naf: menu offers BOTH halal-certified and non-halal options; "
        "tenders certified (Halal Transactions of Omaha). Branch verified v3 2026-06-27."),
    "a35f1a9a-8fe2-4588-b3d9-bb5f3946a4c5": (
        ["Soujouk Scramble (halal beef sausage)"],
        "Staff/manager confirmed the soujouk is halal; whole menu not established."),
}
CAFE_ISTANBUL = "27902c2a-ba9b-443b-9f03-f98ac1dec2e3"  # contradictory -> call sheet, keep partial

log_rows = []


def patch(rid, body, label):
    log_rows.append([rid, label, str(body)])
    if not APPLY:
        print(f"  DRY {label}")
        return
    r = requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{rid}", headers=HW, json=body, timeout=20)
    ok = "OK" if r.status_code in (200, 204) else f"HTTP {r.status_code}: {r.text[:120]}"
    print(f"  {label} -> {ok}")


def call_row(name, addr, reason):
    new = not os.path.exists(CALLS)
    with open(CALLS, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["name", "address", "reason"])
        w.writerow([name, addr, reason])


def note_for(old_notes, line):
    txt = f"{line} | {old_notes or ''}".strip(" |")
    return txt[:1800]


def fetch(rid):
    r = requests.get(f"{URL}/rest/v1/restaurants?id=eq.{rid}",
                     headers=HR, params={"select": "id,name,address,halal_status,notes"}, timeout=20)
    rows = r.json()
    return rows[0] if rows else None


def main():
    mode = "APPLY" if APPLY else "DRY-RUN"
    print(f"=== Phase A: grounded fixes ({mode}) ===")
    for rid, ev in FLIPS.items():
        row = fetch(rid)
        if not row or row["halal_status"] != "partial_halal":
            print(f"  SKIP {rid} (missing or already changed)")
            continue
        patch(rid, {"halal_status": "fully_halal",
                    "last_verified_date": TODAY,
                    "notes": note_for(row["notes"], f"{STAMP}: confirmed FULLY halal — {ev}")},
              f"FLIP  {row['name']:<32} partial -> fully")

    for rid, (dishes, note) in ENRICH.items():
        row = fetch(rid)
        if not row or "Partial-label audit" in (row["notes"] or ""):
            continue  # already enriched on a prior run
        patch(rid, {"halal_dishes": dishes,
                    "last_verified_date": TODAY,
                    "notes": note_for(row["notes"], f"{STAMP}: {note}")},
              f"DISH  {row['name']:<32} named halal dishes")

    row = fetch(CAFE_ISTANBUL)
    if row and "Partial-label audit" not in (row["notes"] or ""):
        call_row(row["name"], row["address"], "contradictory: staff say all meat halal, pork item also found")
        patch(CAFE_ISTANBUL,
              {"notes": note_for(row["notes"], f"{STAMP}: contradictory evidence — on call sheet to confirm dishes")},
              f"CALL? {row['name']:<32} keep partial, call sheet")

    # ---- Phase B: retry the no-facts rows ----
    print(f"\n=== Phase B: retry 'no facts' rows ({mode}) ===")
    with open("partial_fix_review.csv") as f:
        staged = list(csv.DictReader(f))
    with open("sweep_partial_review.csv") as f:
        addr_by_id = {r["id"]: r.get("address", "") for r in csv.DictReader(f)}
    retry = [r for r in staged if r["why"] == "no facts"]
    # Beity's reject had ev=none — thin; give it one retry too
    retry += [r for r in staged if r["verdict"] == "reject"]

    results, failures = [], 0
    for i, t in enumerate(retry, 1):
        res = v3.verify(t["name"], addr_by_id.get(t["id"], ""))
        got_facts = res.get("facts") is not None
        failures += (0 if got_facts else 1)
        results.append((t, res))
        print(f"  [{i}/{len(retry)}] {t['name']:<34} -> {res['status']:<14} "
              f"{'(facts)' if got_facts else '(NO FACTS again)'}")
        time.sleep(3)

    if failures > len(retry) * 0.6:
        print(f"\n  !! {failures}/{len(retry)} retries still returned no facts — API is unhealthy.")
        print("  !! ABORTING Phase B changes (tooling failure must never unpublish). Re-run later.")
    else:
        for t, res in results:
            row = fetch(t["id"])
            if not row or row["halal_status"] != "partial_halal":
                continue
            v, facts = res["status"], res.get("facts") or {}
            why = (res.get("why") or "")[:140]
            if v == "fully_halal":
                patch(t["id"], {"halal_status": "fully_halal", "last_verified_date": TODAY,
                                "notes": note_for(row["notes"], f"{STAMP}: confirmed FULLY halal — {why}")},
                      f"FLIP  {row['name']:<32} partial -> fully")
            elif v == "partial_halal":
                dishes = [d.strip() for d in str(facts.get("halal_item") or "").split(";")
                          if d.strip() and d.strip().lower() not in ("whole menu", "none found")]
                body = {"last_verified_date": TODAY,
                        "notes": note_for(row["notes"], f"{STAMP}: genuine partial — {why}")}
                if dishes:
                    body["halal_dishes"] = dishes[:4]
                patch(t["id"], body, f"KEEP  {row['name']:<32} genuine partial")
            else:  # call / reject / still no facts -> unpublish per publish-only-KNOWN
                patch(t["id"], {"halal_status": "unverified",
                                "notes": note_for(row["notes"], f"{STAMP}: unconfirmed online -> call to verify. {why}")},
                      f"UNPUB {row['name']:<32} partial -> unverified (call list)")
                call_row(row["name"], row["address"], f"was partial_halal with no evidence; verdict={v}. {why}")

    # ---- Phase C: alcohol-as-reason report (read-only) ----
    print("\n=== Phase C: legacy alcohol-mislabel report (read-only) ===")
    r = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                     params={"select": "id,name,notes,halal_dishes",
                             "halal_status": "eq.partial_halal", "limit": "500"}, timeout=30)
    suspects = [x for x in r.json()
                if "alcohol" in (x.get("notes") or "").lower()
                and "doesn't change" not in (x.get("notes") or "").lower()]
    print(f"  partial_halal rows whose notes mention alcohol: {len(suspects)}")
    for x in suspects[:20]:
        print(f"   • {x['name']}  (dishes: {len(x.get('halal_dishes') or [])})")

    with open(LOG, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "action", "body"])
        w.writerows(log_rows)
    print(f"\nLog: scripts/{LOG}  |  Call sheet: scripts/{CALLS}  |  mode={mode}")


if __name__ == "__main__":
    main()

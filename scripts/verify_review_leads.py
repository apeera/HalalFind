#!/usr/bin/env python3
"""
verify_review_leads.py — web-verify the NEW needs_manual_review social leads, then
route them: confirmed→import, denied→known_not_halal, unknown→leave for call.

Reuses discover_social.verify_halal_online (Claude web search) and the Google-resolved
lat/long already in social_discoveries.csv (no re-geocode). Resumable: each verdict is
appended to verify_review_results.csv, and a place already verified is skipped on re-run.
"""
from __future__ import annotations
import csv, re, os, json, requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import discover_social as d

URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
HW = {"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "Prefer": "return=minimal"}
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
RESULTS = "verify_review_results.csv"
KNOWN_NOT = "known_not_halal.csv"


def nn(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())
def na(s):
    s = (s or "").lower(); s = re.sub(r",?\s*usa$", "", s); return re.sub(r"[^a-z0-9]", "", s)[:14]


def main():
    db = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                      params={"select": "name,address", "limit": "2000"}, timeout=30).json()
    db_names = {nn(r["name"]) for r in db}; db_keys = {(nn(r["name"]), na(r["address"])) for r in db}

    rows = [r for r in csv.DictReader(open("social_discoveries.csv")) if r["flag"] == "needs_manual_review"]
    def usable(r):
        a = r.get("address", "") or ""
        return r.get("name") and (", IL " in a or a.endswith("IL")) and r.get("latitude") and r.get("longitude")
    seen = set(); cand = []
    for r in rows:
        if not usable(r): continue
        k = (nn(r["name"]), na(r["address"]))
        if k in seen or k in db_keys or nn(r["name"]) in db_names: continue
        seen.add(k); cand.append(r)

    done = set()
    if os.path.exists(RESULTS):
        done = {nn(x["name"]) for x in csv.DictReader(open(RESULTS))}
    cand = [r for r in cand if nn(r["name"]) not in done]
    print(f"{len(cand)} candidates to verify (resumable; already done: {len(done)}).\n")

    fields = ["name", "address", "confirmed", "halal_status", "alcohol_served", "confidence", "reasoning", "action"]
    new_results = not os.path.exists(RESULTS)
    rf = open(RESULTS, "a", newline=""); rw = csv.DictWriter(rf, fieldnames=fields)
    if new_results: rw.writeheader()

    imported = denied = unknown = 0
    for i, r in enumerate(cand):
        v = d.verify_halal_online(r["name"], r["address"])
        if not v:
            print(f"  [{i+1}/{len(cand)}] {r['name'][:34]}: verify returned None (no API?) — skip"); continue
        conf = v.get("confirmed", "unknown")
        status = v.get("halal_status", "unverified")
        action = "hold"
        if conf == "yes" and status in ("fully_halal", "partial_halal"):
            payload = {"name": r["name"], "address": r["address"], "halal_status": status,
                       "latitude": float(r["latitude"]), "longitude": float(r["longitude"]),
                       "verified_by": "community", "certification_type": "ai_verified",
                       "confidence_score": min(max(float(v.get("confidence") or 0.7), 0), 1),
                       "alcohol_served": (v.get("alcohol_served") is True),
                       "google_place_id": r.get("place_id") or None,
                       "notes": f"Social discovery + web-verified 2026-06. {v.get('reasoning','')[:200]}"}
            resp = requests.post(f"{URL}/rest/v1/restaurants", headers=HW, json=payload, timeout=20)
            action = "IMPORTED" if resp.status_code in (200,201,204) else f"import_fail_{resp.status_code}"
            if resp.status_code in (200,201,204): imported += 1
        elif conf == "no":
            with open(KNOWN_NOT, "a") as kf:
                kf.write(f'"{r["name"]}","{r["address"]}",Web-verified NOT halal 2026-06: {v.get("reasoning","")[:120]},web_verify,2026-06-19\n')
            action = "known_not_halal"; denied += 1
        else:
            action = "needs_call"; unknown += 1
        rw.writerow({"name": r["name"], "address": r["address"], "confirmed": conf, "halal_status": status,
                     "alcohol_served": v.get("alcohol_served"), "confidence": v.get("confidence"),
                     "reasoning": (v.get("reasoning") or "")[:200], "action": action})
        rf.flush()
        print(f"  [{i+1}/{len(cand)}] {conf:7} {status:13} {action:16} {r['name'][:36]}")

    rf.close()
    print(f"\nDONE. imported {imported} | denied(not halal) {denied} | unknown(needs call) {unknown}")
    if d.USAGE:
        total, ws, _ = d.cost_summary()
        print(f"Claude cost: ${total:.3f} ({ws} web searches).")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
import_firsthand.py — batch-import the spots you confirm IN PERSON.

Fill scripts/firsthand.csv (one line per spot, see its header), then run this.
For each row it: geocodes the address, checks for an existing record, and either
INSERTs a new firsthand-verified row or UPGRADEs a matching call-list/unverified
row in place. Everything is tagged verified_by='manual' with a firsthand note —
this is the highest-trust tier, so it publishes directly (no AI verifier needed).

  python3 import_firsthand.py            # dry-run: shows what it WOULD do
  python3 import_firsthand.py --apply    # actually write to the DB

Resumable: rows already imported are logged to firsthand_done.txt and skipped,
so you can keep appending to firsthand.csv and re-run safely.
"""
from __future__ import annotations
import os, re, csv, sys, time, requests
from datetime import date
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json", "Prefer": "return=representation"}

CSV_PATH  = os.path.join(HERE, "firsthand.csv")
DONE_PATH = os.path.join(HERE, "firsthand_done.txt")
APPLY = "--apply" in sys.argv
TODAY = date.today().isoformat()

def norm(s):  # loose key for dedup / done-tracking
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())

def street_no(addr):
    m = re.match(r"\s*(\d+)", addr or "")
    return m.group(1) if m else None

def status_of(raw):
    r = (raw or "").strip().lower()
    if r in ("full", "fully", "fully_halal", "green"): return "fully_halal"
    if r in ("partial", "partial_halal", "hidden", "orange"): return "partial_halal"
    return None  # invalid -> row skipped with a warning

def geocode(addr):
    g = requests.get("https://nominatim.openstreetmap.org/search",
                     params={"q": addr, "format": "json", "limit": 1},
                     headers={"User-Agent": "HalalFind/1.0 (apeera786@gmail.com)"},
                     timeout=20).json()
    if not g: return None
    return float(g[0]["lat"]), float(g[0]["lon"])

def find_existing(name, addr):
    cands = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                         params={"select": "id,name,address,halal_status",
                                 "name": f"ilike.*{name.split()[0]}*", "limit": "25"}, timeout=20).json()
    sn = street_no(addr); nk = norm(name)
    for c in cands:
        if street_no(c["address"]) == sn and sn is not None:
            return c
        if norm(c["name"]) == nk:
            return c
    return None

def load_done():
    if not os.path.exists(DONE_PATH): return set()
    return {l.strip() for l in open(DONE_PATH) if l.strip()}

def mark_done(key):
    with open(DONE_PATH, "a") as f:
        f.write(key + "\n")

def main():
    if not os.path.exists(CSV_PATH):
        print(f"no {CSV_PATH} — nothing to import"); return
    done = load_done()
    rows = []
    with open(CSV_PATH, newline="") as f:
        for r in csv.DictReader(f):
            nm = (r.get("name") or "").strip()
            if not nm or nm.startswith("#"): continue   # skip blanks + comment lines
            rows.append(r)

    print(f"{len(rows)} data row(s) in firsthand.csv | {'APPLY' if APPLY else 'DRY-RUN'}\n", flush=True)
    ins = upd = skip = 0
    for r in rows:
        nm = r["name"].strip(); addr = (r.get("address") or "").strip()
        key = f"{norm(nm)}|{street_no(addr)}"
        if key in done:
            print(f"  · {nm[:34]:34} already imported — skip"); skip += 1; continue
        st = status_of(r.get("status"))
        if not st:
            print(f"  ! {nm[:34]:34} bad/blank status '{r.get('status')}' — skip"); skip += 1; continue
        if not addr:
            print(f"  ! {nm[:34]:34} no address — skip"); skip += 1; continue

        dishes = [d.strip() for d in re.split(r"[;|]", r.get("halal_dishes") or "") if d.strip()]
        alc_raw = (r.get("alcohol") or "").strip().lower()
        alcohol = True if alc_raw in ("yes", "y", "true") else False
        cert = (r.get("cert") or "").strip().lower() or None
        if cert not in (None, "zabiha", "certified", "owner_claimed", "ai_verified", "community_verified"):
            cert = None
        extra = (r.get("notes") or "").strip()
        note = f"Firsthand confirmed by founder {TODAY}." + (f" {extra}" if extra else "")

        existing = find_existing(nm, addr)
        payload = {"halal_status": st, "verified_by": "manual", "notes": note}
        if dishes:            payload["halal_dishes"] = dishes
        if alc_raw:           payload["alcohol_served"] = alcohol
        if cert:              payload["certification_type"] = cert
        if r.get("cuisine"):  payload["cuisine_type"] = r["cuisine"].strip()

        if existing:
            print(f"  ↑ UPGRADE {nm[:30]:30} [{existing['halal_status']} -> {st}]  {addr[:32]}")
            if APPLY:
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{existing['id']}", headers=HW, json=payload, timeout=20)
                mark_done(key)
            upd += 1
        else:
            geo = geocode(addr); time.sleep(1.1)  # Nominatim: <=1 req/sec
            if not geo:
                print(f"  ! {nm[:34]:34} geocode FAILED for '{addr}' — skip"); skip += 1; continue
            payload.update({"name": nm, "address": addr, "latitude": geo[0], "longitude": geo[1]})
            if r.get("phone"): payload["phone"] = r["phone"].strip()
            print(f"  + INSERT  {nm[:30]:30} [{st}]  {addr[:32]}  @{geo[0]:.4f},{geo[1]:.4f}")
            if APPLY:
                resp = requests.post(f"{URL}/rest/v1/restaurants", headers=HW, json=payload, timeout=20)
                if resp.status_code >= 300:
                    print(f"      INSERT ERROR {resp.status_code}: {resp.text[:160]}"); skip += 1; continue
                mark_done(key)
            ins += 1

    print(f"\n=== {'APPLIED' if APPLY else 'DRY-RUN'} | insert={ins} upgrade={upd} skip={skip} ===")
    if not APPLY:
        print("re-run with --apply to write to the DB.")

if __name__ == "__main__":
    main()

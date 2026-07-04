#!/usr/bin/env python3
"""
reverify_changes.py — second-opinion pass on the audit's proposed CHANGES only,
capturing FULL evidence (pork item + source + halal items) before anything is
applied. The audit CSV truncates `why`, so downgrades of classic halal spots
(Tahoora, Turquoise, Deccan) can't be enacted without seeing the pork evidence.

Reads audit_final_actions.csv (non-keep rows) + the 2 upgrade candidates.
Writes reverify_evidence.json + a readable table. READ-ONLY — applies nothing.
"""
from __future__ import annotations
import os, csv, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import verify_halal_v3 as v3

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}

UPGRADES = ["MOTW Coffee and Pastries", "Alwatan Bakery"]

rows = [r for r in csv.DictReader(open("audit_final_actions.csv"))
        if not r["action"].startswith("keep")]
live = {r["id"]: r for r in requests.get(
    f"{URL}/rest/v1/restaurants", headers=HR,
    params={"select": "id,name,address,halal_status,notes,verified_by", "limit": "2000"},
    timeout=30).json()}
# add upgrade candidates by name
for lr in live.values():
    if lr["name"] in UPGRADES:
        rows.append({"id": lr["id"], "name": lr["name"], "cur_status": lr["halal_status"],
                     "verdict": "fully_halal", "action": "UPGRADE->fully", "why": "audit verdict fully"})

out = []
for i, r in enumerate(rows, 1):
    lr = live.get(r["id"], {})
    res = v3.verify(r["name"], lr.get("address", ""))
    facts = res.get("facts") or {}
    out.append({
        "id": r["id"], "name": r["name"], "cur_status": lr.get("halal_status"),
        "proposed": r["action"], "first_verdict": r["verdict"],
        "second_verdict": res["status"], "second_why": res.get("why", ""),
        "pork_item": facts.get("pork_item"), "halal_item": facts.get("halal_item"),
        "halal_quote": facts.get("halal_quote"), "evidence": facts.get("evidence"),
        "source": facts.get("source"), "provenance_notes": (lr.get("notes") or "")[:200],
    })
    agree = "AGREE" if res["status"] == r["verdict"] else "DISAGREE"
    print(f"[{i}/{len(rows)}] {r['name'][:32]:32} 1st={r['verdict']:14} 2nd={res['status']:14} {agree}")
    print(f"      pork={facts.get('pork_item')} | halal={str(facts.get('halal_item'))[:60]} | src={facts.get('source')}")

with open("reverify_evidence.json", "w") as f:
    json.dump(out, f, indent=2)
print("\nwrote reverify_evidence.json (read-only pass — nothing applied)")

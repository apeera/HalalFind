#!/usr/bin/env python3
"""
verify_call_list.py — re-verify the unpublished call-list with v3.1 and RE-PUBLISH the
ones that now have grounded halal evidence. The inverse of audit_db: that pulls bad rows
OFF the map; this brings genuinely-halal rows BACK.

Targets status='unverified' rows (the call list: 127 weak-signal + 12 inference + others).
For each: run v3.1. If it returns a grounded fully/partial -> re-publish. Otherwise leave
it unverified (stays on the call list for a phone check). Extraction failure (no facts /
API error / out of credits) -> leave unverified, never publishes on a tooling failure.

  python3 verify_call_list.py              # dry-run, prints what it would publish
  python3 verify_call_list.py --apply      # re-publish confirmed rows
  python3 verify_call_list.py --apply --shard=I/N   # parallel workers
Resumable: skips rows already in republish_verdicts.csv.
"""
from __future__ import annotations
import os, sys, csv, re, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import verify_halal_v3 as v3

URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
# blocklist: human-confirmed not-halal. NEVER re-publish these no matter what the verifier says.
def _nn(s): return re.sub(r'[^a-z0-9]', '', (s or '').lower())
KNOWN_NOT = set()
if os.path.exists("known_not_halal.csv"):
    KNOWN_NOT = {_nn(r["name"]) for r in csv.DictReader(open("known_not_halal.csv"))}
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
OUT = "republish_verdicts.csv"
APPLY = "--apply" in sys.argv
SHARD = next((a.split("=")[1] for a in sys.argv if a.startswith("--shard=")), None)
SI, SN = (int(SHARD.split("/")[0]), int(SHARD.split("/")[1])) if SHARD else (0, 1)
LIMIT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--limit=")), None)

def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                        params={"select": "id,name,address,halal_status,notes", "halal_status": "eq.unverified", "limit": "2000"}, timeout=30).json()
    done = set()
    if os.path.exists(OUT):
        done = {r["id"] for r in csv.DictReader(open(OUT))}
    todo = [r for r in rows if r["id"] not in done]
    todo.sort(key=lambda r: r["id"])
    todo = [r for i, r in enumerate(todo) if i % SN == SI]
    if LIMIT: todo = todo[:LIMIT]
    out_path = OUT if SN == 1 else OUT.replace(".csv", f"_shard{SI}.csv")
    print(f"call-list unverified={len(rows)} | done={len(done)} | this shard={len(todo)} | {'APPLY' if APPLY else 'DRY-RUN'}\n", flush=True)

    newf = not os.path.exists(out_path)
    f = open(out_path, "a", newline=""); w = csv.writer(f)
    if newf: w.writerow(["id", "name", "verdict", "action", "why"])
    pub = 0
    for i, r in enumerate(todo, 1):
        nm = r["name"]
        k = _nn(nm)
        # NEVER re-publish a human-blocklisted not-halal place, regardless of verifier output
        if any(b and (b in k or k in b) for b in KNOWN_NOT):
            print(f"  [{i}/{len(todo)}] {nm[:32]:32} -> BLOCKLISTED [stay-call-list]", flush=True)
            w.writerow([r["id"], nm, "blocklisted", "stay-call-list", "on known_not_halal — never publish"]); f.flush()
            continue
        res = v3.verify(nm, r.get("address", "") or "")
        v = res["status"]
        # only re-publish on a GROUNDED positive; tooling failure (facts None) never publishes
        if res.get("facts") is not None and v in ("fully_halal", "partial_halal"):
            act = "REPUBLISH"; pub += 1
        else:
            act = "stay-call-list"
        why = (res.get("why") or "")[:120]
        print(f"  [{i}/{len(todo)}] {nm[:32]:32} -> {v:13} [{act}]", flush=True)
        w.writerow([r["id"], nm, v, act, why]); f.flush()
        if APPLY and act == "REPUBLISH":
            requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                           json={"halal_status": v, "notes": f"Re-verified + re-published 2026-06-21 (v3.1 grounded): {why}"}, timeout=20)
    f.close()
    print(f"\n=== shard done | re-publish: {pub}/{len(todo)} ===", flush=True)
    if not APPLY: print("DRY-RUN — re-run with --apply to re-publish.", flush=True)

if __name__ == "__main__":
    main()

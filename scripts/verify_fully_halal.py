#!/usr/bin/env python3
"""
verify_fully_halal.py — make "Fully Halal" mean GUARANTEED.

Runs the zero-FP verifier (verify_halal_v3) on every fully_halal row and:
  - status fully_halal (grounded)  -> KEEP
  - status partial_halal           -> downgrade to partial_halal (hidden halal)
  - status call / reject           -> downgrade to unverified (call list)
  - extraction/tooling failure     -> KEEP (never downgrade on a tooling failure)
  - verified_by == 'manual'        -> KEEP (founder firsthand, already guaranteed)

Concurrent (ThreadPool). Resumable via fully_verdicts.csv. Backs up all
fully_halal rows to fully_halal_backup.json before any change.

  python3 verify_fully_halal.py            # dry-run (verdicts only, no DB writes)
  python3 verify_fully_halal.py --apply    # apply downgrades
"""
from __future__ import annotations
import os, sys, csv, json, threading, requests
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
import budget          # shared spend ledger — v3 reserves/charges through it
import verify_halal_v3 as v3

URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
WORKERS = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--workers=")), "8"))
OUT = os.path.join(HERE, "fully_verdicts.csv")
TODAY = date.today().isoformat()

def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
        params={"select": "id,name,address,verified_by", "halal_status": "eq.fully_halal", "limit": "2000"}, timeout=40).json()
    json.dump(rows, open(os.path.join(HERE, "fully_halal_backup.json"), "w"), indent=2, default=str)
    done = {r["id"] for r in csv.DictReader(open(OUT))} if os.path.exists(OUT) else set()
    todo = [r for r in rows if r["id"] not in done and r.get("verified_by") != "manual"]
    print(f"fully_halal={len(rows)} | already done={len(done)} | to verify={len(todo)} | {'APPLY' if APPLY else 'DRY-RUN'} | workers={WORKERS}", flush=True)

    newf = not os.path.exists(OUT)
    f = open(OUT, "a", newline=""); w = csv.writer(f)
    if newf: w.writerow(["id", "name", "status", "action", "why"])
    lock = threading.Lock()
    tally = {}
    stop = {"budget": None}     # shared flag: once the cap is hit, stop reserving

    def work(r):
        # The ThreadPool has already queued every row; without this flag each remaining
        # row would burn its own failed reserve() and a log line. First BudgetExceeded
        # wins and the rest return immediately.
        if stop["budget"]:
            with lock:
                tally["budget-stop"] = tally.get("budget-stop", 0) + 1
            return "budget-stop"
        try:
            res = v3.verify(r["name"], r.get("address") or "")
        except budget.BudgetExceeded as e:
            with lock:
                stop["budget"] = str(e)
                tally["budget-stop"] = tally.get("budget-stop", 0) + 1
            print(f"  budget cap reached — stopping: {e}", flush=True)
            return "budget-stop"
        except Exception as e:
            res = {"status": None, "facts": None, "why": f"error: {e}"}
        status = res.get("status"); facts = res.get("facts"); why = (res.get("why") or "")[:140]
        if facts is None:
            action, newstatus = "keep-toolfail", None
        elif status == "fully_halal":
            action, newstatus = "keep", None
        elif status == "partial_halal":
            action, newstatus = "downgrade-partial", "partial_halal"
        else:
            action, newstatus = "downgrade-unverified", "unverified"
        if APPLY and newstatus:
            note = f"Auto-verify {TODAY} (v3): downgraded from fully_halal -> {newstatus}. {why}"
            requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                           json={"halal_status": newstatus, "notes": note}, timeout=25)
        with lock:
            w.writerow([r["id"], r["name"], status, action, why]); f.flush()
            tally[action] = tally.get(action, 0) + 1
            n = sum(tally.values())
            if n % 20 == 0: print(f"  {n}/{len(todo)} ... {tally}", flush=True)
        return action

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, todo))
    f.close()
    print(f"\n=== {'APPLIED' if APPLY else 'DRY-RUN'} DONE | {tally} ===", flush=True)
    print(budget.format_summary(), flush=True)
    if stop["budget"]:
        print(f"stopped early: {stop['budget']}", flush=True)

if __name__ == "__main__":
    main()

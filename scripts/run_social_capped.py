#!/usr/bin/env python3
"""One capped discover_social run: fresh $CAP window, Apify reconciled to billed truth after."""
import os, sys, subprocess, json, time
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import budget
cap = float(sys.argv[1]); args = sys.argv[2:]
tok = os.environ.get("APIFY_TOKEN", "")
before = budget.apify_usage_usd(tok)
print(f"[runner] apify monthly used BEFORE: {before}")
budget.begin_run(cap)
print(f"[runner] begin_run({cap}); spent now {budget.spent():.4f}")
t0 = time.time()
rc = subprocess.call([sys.executable, "discover_social.py", *args])
print(f"\n[runner] discover_social exit={rc} in {time.time()-t0:.0f}s")
after = budget.apify_usage_usd(tok)
print(f"[runner] apify monthly used AFTER: {after}")
if before and after:
    delta = round(after["used"] - before["used"], 4)
    print(f"[runner] apify billed delta this run: ${delta:.4f} (ledger estimate was ${budget.spent('apify'):.4f})")
    budget.replace_source("apify", max(delta, 0.0), "Apify billed delta")
print("[runner] ledger:", json.dumps({s: round(budget.spent(s), 4) for s in ("apify", "places", "claude")}), "total", round(budget.spent(), 4), "cap", budget.cap())
sys.exit(rc)

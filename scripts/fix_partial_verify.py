#!/usr/bin/env python3
"""
fix_partial_verify.py — verify the LIKELY-mislabeled Hidden Halal listings and
STAGE corrections for human review. DRY-RUN by default: writes nothing to the DB.

Reads the LIKELY_FULLY rows from sweep_partial_review.csv, runs the zero-false-
positive verifier (verify_halal_v3) on each, and proposes a before/after action:
  verdict fully_halal   -> FLIP partial_halal -> fully_halal
  verdict partial_halal -> KEEP partial (but it needs its dishes named)
  verdict call          -> UNPUBLISH -> call list (unsure; never auto-publish)
  verdict reject         -> REMOVE (verifier found it's NOT halal — safety catch)

Resumable (skips ids already in the output). Human reviews partial_fix_review.csv
before anything is applied.

Run:  python3 fix_partial_verify.py [--limit=N]
"""
from __future__ import annotations
import os, sys, csv, json
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import verify_halal_v3 as v3

SRC = "sweep_partial_review.csv"
OUT = "partial_fix_review.csv"
LIMIT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--limit=")), None)

ACTION = {
    "fully_halal":   "FLIP  partial->fully",
    "partial_halal": "KEEP  partial (name dishes)",
    "call":          "UNPUBLISH -> call list",
    "reject":        "REMOVE (not halal!)",
}
HEADER = ["id", "name", "cuisine", "cur_status", "verdict", "action",
          "why", "halal_item", "evidence", "halal_quote"]


def load_targets():
    with open(SRC) as f:
        return [r for r in csv.DictReader(f) if r["bucket"] == "LIKELY_FULLY"]


def done_ids():
    if not os.path.exists(OUT):
        return set()
    with open(OUT) as f:
        return {r["id"] for r in csv.DictReader(f)}


def main():
    targets = load_targets()
    if LIMIT:
        targets = targets[:LIMIT]
    done = done_ids()
    # duplicate-name detection across the full LIKELY_FULLY set
    names = [t["name"] for t in load_targets()]
    dupes = {n for n in names if names.count(n) > 1}

    new_file = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(HEADER)
        for i, t in enumerate(targets, 1):
            if t["id"] in done:
                continue
            res = v3.verify(t["name"], t.get("address", ""))
            vs = res["status"]
            facts = res.get("facts") or {}
            w.writerow([t["id"], t["name"], t.get("cuisine"), "partial_halal", vs,
                        ACTION.get(vs, "review"), res.get("why", ""),
                        facts.get("halal_item"), facts.get("evidence"),
                        (facts.get("halal_quote") or "")[:120]])
            f.flush()
            dup = "  ⚠DUPLICATE" if t["name"] in dupes else ""
            print(f"[{i}/{len(targets)}] {t['name']:<34} {vs:<14} {ACTION.get(vs,'')}{dup}")

    # summary
    with open(OUT) as f:
        rows = list(csv.DictReader(f))
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print("\n=== STAGED (dry-run, nothing written to DB) ===")
    for v in ("fully_halal", "partial_halal", "call", "reject"):
        if counts.get(v):
            print(f"  {ACTION[v]:<26} {counts[v]}")
    if dupes:
        print(f"  duplicate names to merge: {', '.join(sorted(dupes))}")
    print(f"\nReview: scripts/{OUT}")


if __name__ == "__main__":
    main()

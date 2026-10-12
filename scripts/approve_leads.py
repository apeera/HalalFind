#!/usr/bin/env python3
"""
approve_leads.py — mark social_discoveries.csv rows approved=yes by name, from the
terminal, instead of hand-editing a 1,500-row CSV.

    python3 approve_leads.py --list                 # today's candidates (ready + manual review)
    python3 approve_leads.py --list --last 80       # look further back
    python3 approve_leads.py "Seedo" "Sah El Nom"   # approve rows whose name contains these
    python3 approve_leads.py --unapprove "NYC HALAL" # undo

Matching is case-insensitive substring on the name, limited to rows flagged
ready / needs_manual_review (never needs_call — those go through the call sheet).
Then: python3 import_csv.py social_discoveries.csv --dry-run
"""
from __future__ import annotations
import csv, os, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_FILE = os.path.join(HERE, "social_discoveries.csv")
APPROVABLE = {"ready", "needs_manual_review"}


def load():
    with open(CSV_FILE, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        return r.fieldnames or [], list(r)


def save(fieldnames, rows):
    tmp = CSV_FILE + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, CSV_FILE)


def list_candidates(rows, last_n: int):
    cands = [(i, r) for i, r in enumerate(rows) if (r.get("flag") or "") in APPROVABLE]
    cands = cands[-last_n:]
    print(f"Last {len(cands)} approvable rows (flag ready / needs_manual_review):\n")
    for i, r in cands:
        mark = "✔" if (r.get("approved") or "").strip().lower() in {"yes", "y", "true", "1"} else " "
        print(f"  [{mark}] row {i+2:5d}  {r.get('flag','')[:19]:19s}  {r.get('halal_status','')[:13]:13s}  "
              f"conf {r.get('confidence','')[:4]:4s}  {r.get('name','')[:40]}")
        if r.get("address"):
            print(f"              {r['address'][:70]}")
    print("\nApprove with: python3 approve_leads.py \"Name A\" \"Name B\"")


def set_approved(rows, needles, value: str):
    hit = []
    for r in rows:
        if (r.get("flag") or "") not in APPROVABLE:
            continue
        name = (r.get("name") or "").lower()
        if any(n.lower() in name for n in needles):
            r["approved"] = value
            hit.append(r)
    return hit


def main():
    args = sys.argv[1:]
    if not os.path.exists(CSV_FILE):
        sys.exit(f"{CSV_FILE} not found — run discover_social.py first")
    fieldnames, rows = load()
    if "approved" not in fieldnames:
        sys.exit("CSV has no 'approved' column — not a review-queue file")

    if "--list" in args or not args:
        n = 40
        if "--last" in args:
            n = int(args[args.index("--last") + 1])
        list_candidates(rows, n)
        return

    value = "yes"
    if "--unapprove" in args:
        value = ""
        args.remove("--unapprove")
    needles = [a for a in args if not a.startswith("--")]
    if not needles:
        sys.exit("give one or more name fragments to approve")
    hit = set_approved(rows, needles, value)
    if not hit:
        sys.exit("no approvable rows matched (only flag=ready / needs_manual_review rows can be approved)")
    save(fieldnames, rows)
    verb = "Approved" if value else "Un-approved"
    print(f"{verb} {len(hit)} row(s):")
    for r in hit:
        print(f"  {r.get('flag',''):19s}  {r.get('name','')}")
    print("\nNext: python3 import_csv.py social_discoveries.csv --dry-run")


if __name__ == "__main__":
    main()

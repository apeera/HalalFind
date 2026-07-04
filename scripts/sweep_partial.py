#!/usr/bin/env python3
"""
sweep_partial.py — READ-ONLY structural audit of "Hidden Halal" (partial_halal) labels.

No writes, no LLM, no API cost. Pulls the live restaurants table and flags
partial_halal listings that are likely MIS-labeled, using the project's own
priors (CLAUDE.md): a place with 'halal' in its name, or a Middle-Eastern /
South-Asian cuisine, is almost always FULLY halal — the opposite of "hidden."
The tell for an unfounded hedge is partial_halal with NO halal_dishes named
(genuine hidden-halal always names the specific dishes, e.g. RPM Steak's cuts).

Output: sweep_partial_review.csv (a human-review queue — nothing is changed).
Run:    python3 sweep_partial.py
"""
from __future__ import annotations
import os, re, csv, sys, requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
URL = os.environ["SUPABASE_URL"]
KEY = os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}

# Same priors the audit pipeline uses.
NAME_HALAL = re.compile(r"\bhalal\b", re.I)
SAFE_CUISINE = re.compile(
    r"\b(mediterranean|middle\s*eastern|lebanese|syrian|turkish|egyptian|palestin|"
    r"jordan|yemeni|arab|persian|iranian|afghan|pakistan|indian|bangladesh|bengali|"
    r"desi|south\s*asian|halal|shawarma|kebab|kabob|biryani|tandoor|uyghur|uzbek|"
    r"somali|moroccan|falafel)\b", re.I)
STRONG_PROV = re.compile(
    r"(manager confirmed|owner confirmed|firsthand|user-confirmed|called and|"
    r"certified|certification|zabiha[- ]?certified|entire menu (is )?halal|"
    r"all meats? (are )?halal|100% halal|fully halal|clearly labeled|halal[- ]certified)", re.I)

COLS = ("id,name,address,cuisine_type,halal_status,halal_dishes,alcohol_served,"
        "notes,verified_by,confidence_score,last_verified_date,phone,website")


def fetch_all():
    rows, offset, page = [], 0, 1000
    while True:
        r = requests.get(f"{URL}/rest/v1/restaurants",
                         headers={**HR, "Range-Unit": "items",
                                  "Range": f"{offset}-{offset+page-1}"},
                         params={"select": COLS}, timeout=30)
        r.raise_for_status()
        batch = r.json()
        rows.extend(batch)
        if len(batch) < page:
            break
        offset += page
    return rows


def dishes_of(r):
    d = r.get("halal_dishes")
    if not d:
        return []
    return [x for x in d if str(x).strip()] if isinstance(d, list) else [d]


def classify(r):
    name = r.get("name") or ""
    cuisine = r.get("cuisine_type") or ""
    notes = r.get("notes") or ""
    no_dishes = len(dishes_of(r)) == 0
    reasons = []
    if no_dishes:
        reasons.append("no dishes named")
    if NAME_HALAL.search(name):
        reasons.append("'halal' in name")
    if SAFE_CUISINE.search(cuisine):
        reasons.append(f"fully-halal cuisine prior ({cuisine})")
    if STRONG_PROV.search(notes):
        reasons.append("notes claim full/certified halal")
    positive_prior = (NAME_HALAL.search(name) or SAFE_CUISINE.search(cuisine)
                      or STRONG_PROV.search(notes))
    if no_dishes and positive_prior:
        bucket = "LIKELY_FULLY"      # strong candidate to reclassify (after verify)
    elif no_dishes:
        bucket = "WEAK_PARTIAL"      # unfounded hedge — needs dishes or a call
    else:
        bucket = "OK_PARTIAL"        # names dishes — looks like real hidden-halal
    return bucket, "; ".join(reasons)


def main():
    rows = fetch_all()
    by_status = {}
    for r in rows:
        by_status[r["halal_status"]] = by_status.get(r["halal_status"], 0) + 1

    partials = [r for r in rows if r["halal_status"] == "partial_halal"]
    buckets = {"LIKELY_FULLY": [], "WEAK_PARTIAL": [], "OK_PARTIAL": []}
    for r in partials:
        b, why = classify(r)
        buckets[b].append((r, why))

    out = "sweep_partial_review.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bucket", "name", "cuisine", "address", "alcohol",
                    "verified_by", "why_suspicious", "id"])
        for b in ("LIKELY_FULLY", "WEAK_PARTIAL", "OK_PARTIAL"):
            for r, why in buckets[b]:
                w.writerow([b, r.get("name"), r.get("cuisine_type"),
                            r.get("address"), r.get("alcohol_served"),
                            r.get("verified_by"), why, r.get("id")])

    print(f"Total restaurants in live DB: {len(rows)}")
    print("By status:")
    for st, n in sorted(by_status.items(), key=lambda x: -x[1]):
        print(f"  {st:16} {n}")
    print(f"\nHidden Halal (partial_halal): {len(partials)}")
    print(f"  LIKELY_FULLY  (mislabeled — name/cuisine says fully halal, no dishes): "
          f"{len(buckets['LIKELY_FULLY'])}")
    print(f"  WEAK_PARTIAL  (unfounded hedge — no dishes, no positive prior):        "
          f"{len(buckets['WEAK_PARTIAL'])}")
    print(f"  OK_PARTIAL    (names specific dishes — looks like real hidden-halal):  "
          f"{len(buckets['OK_PARTIAL'])}")
    print(f"\nReview queue written: scripts/{out}")
    print("\nTop LIKELY_FULLY (should probably be Fully Halal, pending verify):")
    for r, why in buckets["LIKELY_FULLY"][:15]:
        print(f"  • {r.get('name')}  [{r.get('cuisine_type') or '—'}]  — {why}")


if __name__ == "__main__":
    main()

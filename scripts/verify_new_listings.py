#!/usr/bin/env python3
"""
verify_new_listings.py — run the zero-false-positive verifier on rows that arrived
UNVERIFIED since the last pull, and publish ONLY grounded verdicts.

Sources of unverified rows: import_restaurants.py --new-only (Google Places re-seed),
community submissions promoted by hand, older 'call list' rows. The publish-only-KNOWN
rule (CLAUDE.md) applies: a keyword, a cuisine, or a user saying "it's halal" is a
lead, not a fact.

Per row → verify_halal_v3.verify(name, address):
  fully_halal / partial_halal → PUBLISH (verified_by=community, certification=ai_verified,
                                last_verified_date=today, halal_dishes from the named item)
  call                        → stays hidden; appended to call_sheet_new.csv
  reject                      → stays hidden; appended to known_not_halal.csv
  tooling failure (no facts)  → untouched, retried next run

Budgeted (≈$0.15–0.30 per row, stops at the shared cap). Resumable via
verify_new_done.txt. DRY-RUN unless --apply.

  python3 verify_new_listings.py                       # dry-run: rows created in last 45 days
  python3 verify_new_listings.py --apply --since=2026-07-19
  python3 verify_new_listings.py --apply --limit=25 --workers=4
"""
from __future__ import annotations
import os, re, sys, csv, json, datetime, threading, requests
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
import budget
import verify_halal_v3 as v3

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
LIMIT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--limit=")), None)
WORKERS = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--workers=")), "4"))
SINCE = next((a.split("=")[1] for a in sys.argv if a.startswith("--since=")), None) or \
    (datetime.date.today() - datetime.timedelta(days=45)).isoformat()
TODAY = datetime.date.today().isoformat()
DONE = os.path.join(HERE, "verify_new_done.txt")
CALLS = os.path.join(HERE, "call_sheet_new.csv")
KNOWN = os.path.join(HERE, "known_not_halal.csv")
VERDICTS = os.path.join(HERE, f"verify_new_{TODAY}.csv")
_lock = threading.Lock()


def nn(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def is_grocery(name):
    n = (name or "").lower()
    return any(w in n for w in ("grocer", "supermarket", "produce", "meat market", "banquet",
                                "catering", "wholesale", "butcher"))


def load_known_not() -> set:
    out = set()
    if os.path.exists(KNOWN):
        for r in csv.DictReader(open(KNOWN)):
            if r.get("name"):
                out.add(nn(r["name"]))
    return out


def fetch_candidates() -> list:
    r = requests.get(f"{URL}/rest/v1/restaurants", headers=HR, params={
        "select": "id,name,address,cuisine_type,notes,created_at,verified_by,halal_dishes",
        "halal_status": "eq.unverified", "created_at": f"gte.{SINCE}",
        "order": "created_at.desc", "limit": "1000"}, timeout=40)
    r.raise_for_status()
    return r.json()


def publish_patch(row: dict, res: dict) -> dict:
    facts = res.get("facts") or {}
    item = (facts.get("halal_item") or "").strip()
    dishes = list(row.get("halal_dishes") or [])
    if res["status"] == "partial_halal" and item and item.lower() not in ("whole menu", "none", "none found"):
        if item not in dishes:
            dishes.append(item[:80])
    alc = facts.get("serves_alcohol")
    patch = {
        "halal_status": res["status"],
        "verified_by": "community",
        "certification_type": "ai_verified",
        "confidence_score": min(max(float(facts.get("confidence") or 0.8), 0.0), 1.0),
        "halal_dishes": dishes,
        "last_verified_date": TODAY,
        "notes": f"Web-verified {TODAY} (v3 grounded): {res.get('why', '')[:160]}"
                 + (f" src={facts.get('source')}" if facts.get("source") else ""),
    }
    if alc in ("yes", "no"):
        patch["alcohol_served"] = alc == "yes"
    if not row.get("cuisine_type") and facts.get("cuisine"):
        patch["cuisine_type"] = str(facts["cuisine"]).strip().title()[:40]
    return patch


def note_patch(text: str) -> dict:
    return {"notes": text[:500]}


def handle(row: dict, stats: dict, writer):
    name, addr = row["name"], row.get("address") or ""
    try:
        res = v3.verify(name, addr)
    except budget.BudgetExceeded as e:
        with _lock:
            stats["budget_stop"] = str(e)
        return
    status = res.get("status")
    facts = res.get("facts")
    with _lock:
        writer.writerow([TODAY, row["id"], name, addr, status, res.get("why", ""),
                         (facts or {}).get("halal_item", ""), (facts or {}).get("source", "")])
        if facts is None:
            stats["tooling_fail"] += 1
            print(f"  ?? {name}: no facts (tooling) — will retry next run")
            return   # not marked done
        if status in ("fully_halal", "partial_halal"):
            stats["published"] += 1
            print(f"  ✅ PUBLISH {status}: {name} — {res.get('why', '')[:80]}")
            if APPLY:
                pr = requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{row['id']}", headers=HW,
                                    json=publish_patch(row, res), timeout=25)
                if pr.status_code not in (200, 204):
                    stats["failed"] += 1; print(f"    !! patch {pr.status_code}: {pr.text[:120]}")
        elif status == "reject":
            stats["rejected"] += 1
            print(f"  ❌ NOT halal: {name} — {res.get('why', '')[:80]}")
            if APPLY:
                with open(KNOWN, "a") as f:
                    f.write(f'"{name}","{addr}","web-verified not halal {TODAY}: {res.get("why", "")[:80]}",web_verify,{TODAY}\n')
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{row['id']}", headers=HW,
                               json=note_patch(f"Web-verified NOT halal {TODAY}: {res.get('why', '')}"), timeout=25)
        else:  # call
            stats["call"] += 1
            print(f"  📞 CALL: {name} — {res.get('why', '')[:80]}")
            if APPLY:
                newf = not os.path.exists(CALLS)
                with open(CALLS, "a", newline="") as f:
                    w = csv.writer(f)
                    if newf:
                        w.writerow(["priority", "name", "address", "reason"])
                    w.writerow(["MED (new listing, web unconfirmed)", name, addr, res.get("why", "")[:160]])
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{row['id']}", headers=HW,
                               json=note_patch(f"Call list {TODAY}: {res.get('why', '')}"), timeout=25)
        if APPLY:
            with open(DONE, "a") as f:
                f.write(row["id"] + "\n")


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY missing in scripts/.env"); sys.exit(2)
    rows = fetch_candidates()
    done = {l.strip() for l in open(DONE)} if os.path.exists(DONE) else set()
    known = load_known_not()
    todo = [r for r in rows if r["id"] not in done and not is_grocery(r["name"])
            and nn(r["name"]) not in known]
    if LIMIT:
        todo = todo[:LIMIT]
    est = len(todo) * budget.V3_VERIFY_EST
    affordable = int(budget.remaining() // budget.V3_VERIFY_EST) if budget.V3_VERIFY_EST else len(todo)
    print(f"unverified since {SINCE}: {len(rows)} | to verify: {len(todo)} | est ≤${est:.2f} "
          f"| budget allows ~{affordable} | {'APPLY' if APPLY else 'DRY-RUN'}")
    if affordable < len(todo):
        print(f"  trimming to {affordable} rows to respect the cap (rest next run)")
        todo = todo[:max(affordable, 0)]
    if not todo:
        print("nothing to verify"); return

    stats = {"published": 0, "call": 0, "rejected": 0, "tooling_fail": 0, "failed": 0}
    newf = not os.path.exists(VERDICTS)
    with open(VERDICTS, "a", newline="") as fv:
        writer = csv.writer(fv)
        if newf:
            writer.writerow(["date", "id", "name", "address", "verdict", "why", "halal_item", "source"])
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            for r in todo:
                if stats.get("budget_stop"):
                    break
                ex.submit(handle, r, stats, writer)
    print(f"\n{json.dumps(stats)}\nverdicts: {VERDICTS}")
    print(budget.format_summary())
    if stats.get("budget_stop"):
        print(f"stopped early: {stats['budget_stop']}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
refresh_places_details.py — keep every PUBLISHED listing current in ONE Places call per row.

Per row, Place Details (Enterprise SKU, ~$0.020 — regularOpeningHours/websiteUri/
nationalPhoneNumber are Enterprise fields) with a single field mask gives us:
  * businessStatus     → CLOSED_PERMANENTLY flags `is_closed=true` (app hides it; the row,
                         its favorites, and its halal verdict are preserved). OPERATIONAL
                         clears a stale flag. CLOSED_TEMPORARILY is noted, not hidden.
  * primaryType/types  → fills a MISSING cuisine_type (the cuisine filter hides rows
                         without one — 61% of the DB at launch). Never overwrites a
                         human-set cuisine.
  * regularOpeningHours→ refreshes `hours` (they drift; Open Now must not lie).
  * websiteUri/phone   → fills MISSING website / phone only.

Guardrail (CLAUDE.md): NOTHING here touches halal_status, halal_dishes, alcohol_served,
verified_by or confidence. Freshness of facts, not of verdicts.

Budgeted through budget.py (stops cleanly at the cap). Resumable: rows refreshed
today are skipped on re-run (places_refresh_done.txt). DRY-RUN unless --apply.

  python3 refresh_places_details.py                 # dry-run, published rows
  python3 refresh_places_details.py --apply         # write
  python3 refresh_places_details.py --apply --all   # include unverified rows too
  python3 refresh_places_details.py --limit=50 --force   # ignore today's done-file

Requires supabase/add_is_closed.sql to have been run once (else is_closed is skipped
with a warning and everything else still refreshes).
"""
from __future__ import annotations
import os, sys, csv, json, time, datetime, requests
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
import budget

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
GK = os.environ.get("GOOGLE_PLACES_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
ALL = "--all" in sys.argv
FORCE = "--force" in sys.argv
LIMIT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--limit=")), None)
TODAY = datetime.date.today().isoformat()
DONE = os.path.join(HERE, "places_refresh_done.txt")
OUT = os.path.join(HERE, f"places_refresh_{TODAY}.csv")
FIELD_MASK = "businessStatus,primaryType,types,regularOpeningHours,websiteUri,nationalPhoneNumber"

# cuisine detection reuses the seed importer's type map + name rules (single source of truth)
try:
    from import_restaurants import detect_cuisine
except Exception:  # pragma: no cover — importer needs the same env; fall back to no-op
    def detect_cuisine(primary_type, name):
        return None


def _retry(fn, tries=3):
    for attempt in range(tries):
        try:
            return fn()
        except requests.RequestException:
            if attempt == tries - 1:
                return None
            time.sleep(3 * (attempt + 1))
    return None


def fetch_rows(with_closed: bool) -> list:
    cols = "id,name,address,google_place_id,cuisine_type,website,phone,hours"
    if with_closed:
        cols += ",is_closed"
    rows, offset, page = [], 0, 1000
    while True:
        # Paged with a STABLE order (id) — an unordered/unpaged 2000-row cap silently
        # truncated the DB once it grew past it.
        params = {"select": cols, "order": "id", "limit": str(page), "offset": str(offset)}
        if not ALL:
            params["halal_status"] = "in.(fully_halal,partial_halal)"
        r = requests.get(f"{URL}/rest/v1/restaurants", headers=HR, params=params, timeout=40)
        if r.status_code == 400 and with_closed:
            return None   # column missing → caller retries without it
        r.raise_for_status()
        batch = r.json()
        rows += batch
        if len(batch) < page:
            return rows
        offset += page


def find_place_id(name, address):
    """ID-only field mask = free SKU."""
    r = _retry(lambda: requests.post(
        "https://places.googleapis.com/v1/places:searchText",
        headers={"X-Goog-Api-Key": GK, "X-Goog-FieldMask": "places.id", "Content-Type": "application/json"},
        json={"textQuery": f"{name}, {address}", "maxResultCount": 1}, timeout=30))
    if r is None or r.status_code != 200:
        return None
    places = (r.json() or {}).get("places") or []
    return places[0]["id"] if places else None


def place_details(pid):
    # FIELD_MASK carries regularOpeningHours/websiteUri/nationalPhoneNumber → Enterprise SKU.
    budget.reserve("places", budget.PRICES["places_details_enterprise"])
    r = _retry(lambda: requests.get(f"https://places.googleapis.com/v1/places/{pid}",
                                    headers={"X-Goog-Api-Key": GK, "X-Goog-FieldMask": FIELD_MASK},
                                    timeout=30))
    budget.charge("places", budget.PRICES["places_details_enterprise"], f"refresh {pid[:20]}", enforce=False)
    if r is None:
        return None
    if r.status_code == 404:
        return {"_gone": True}
    return r.json() if r.status_code == 200 else None


def norm_periods(periods) -> list:
    """Places API (New) is proto3 JSON: default-valued fields are OMITTED, so an opening
    point can arrive as {"hour": 9} with day/minute missing. The iOS decoder requires
    day/hour/minute ints and ONE bad row fails decoding of the whole restaurants array,
    so fill the defaults back in here. Periods without an "open" are undecodable → dropped."""
    out = []
    for p in periods or []:
        if not isinstance(p, dict):
            continue
        op = p.get("open")
        if not isinstance(op, dict):
            continue
        norm = {"open": {k: int(op.get(k, 0) or 0) for k in ("day", "hour", "minute")}}
        cl = p.get("close")
        if isinstance(cl, dict):
            norm["close"] = {k: int(cl.get(k, 0) or 0) for k in ("day", "hour", "minute")}
        out.append(norm)
    return out


def build_patch(row: dict, det: dict, has_closed_col: bool) -> tuple[dict, list]:
    """Pure: decide what changes. Returns (patch, human-readable change list)."""
    patch, changes = {}, []
    if det.get("_gone"):
        # Google no longer knows the place id at all — strong closed signal, but not
        # certain (ids get re-issued). Flag for a human, do NOT auto-hide.
        changes.append("place-id-gone(review)")
        return patch, changes

    status = det.get("businessStatus")
    if has_closed_col:
        cur = bool(row.get("is_closed"))
        if status == "CLOSED_PERMANENTLY" and not cur:
            patch["is_closed"] = True; changes.append("CLOSED→hidden")
        elif status == "OPERATIONAL" and cur:
            patch["is_closed"] = False; changes.append("reopened→visible")
        elif status == "CLOSED_TEMPORARILY":
            changes.append("temp-closed(kept)")
        if status:
            patch["closed_checked_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

    if not row.get("cuisine_type"):
        cuisine = detect_cuisine(det.get("primaryType"), row.get("name", ""))
        if not cuisine:
            for t in det.get("types") or []:
                cuisine = detect_cuisine(t, "")
                if cuisine:
                    break
        if cuisine:
            patch["cuisine_type"] = cuisine; changes.append(f"cuisine={cuisine}")

    hrs = det.get("regularOpeningHours")
    if hrs and hrs.get("periods"):
        new_hours = {"periods": norm_periods(hrs.get("periods")),
                     "weekdayDescriptions": hrs.get("weekdayDescriptions", [])}
        # Compare the NORMALISED structure with what is stored — a row stored before
        # normalisation differs and gets repaired.
        if new_hours["periods"] and new_hours != (row.get("hours") or {}):
            patch["hours"] = new_hours; changes.append("hours")

    if not row.get("website") and det.get("websiteUri"):
        patch["website"] = det["websiteUri"]; changes.append("website")
    if not row.get("phone") and det.get("nationalPhoneNumber"):
        patch["phone"] = det["nationalPhoneNumber"]; changes.append("phone")
    return patch, changes


def main():
    if not GK:
        print("GOOGLE_PLACES_API_KEY missing in scripts/.env"); sys.exit(2)
    rows = fetch_rows(with_closed=True)
    has_closed_col = rows is not None
    if not has_closed_col:
        print("WARNING: restaurants.is_closed not found — run supabase/add_is_closed.sql. "
              "Continuing WITHOUT closed-business flags.")
        rows = fetch_rows(with_closed=False)
    done = set()
    if os.path.exists(DONE) and not FORCE:
        done = {l.strip() for l in open(DONE) if l.startswith(TODAY)}
    todo = [r for r in rows if f"{TODAY} {r['id']}" not in done]
    if LIMIT:
        todo = todo[:LIMIT]
    est = len(todo) * budget.PRICES["places_details_enterprise"]
    print(f"{len(rows)} rows | {len(todo)} to refresh | est ${est:.2f} | "
          f"{'APPLY' if APPLY else 'DRY-RUN'} | {budget.format_summary().splitlines()[0]}")

    stats = {"patched": 0, "closed": 0, "reopened": 0, "cuisine": 0, "hours": 0, "nochange": 0,
             "failed": 0, "review": 0}
    newf = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as fout:
        w = csv.writer(fout)
        if newf:
            w.writerow(["date", "id", "name", "changes", "business_status"])
        for i, r in enumerate(todo, 1):
            pid = r.get("google_place_id") or find_place_id(r["name"], r["address"])
            if not pid:
                stats["failed"] += 1
                print(f"[{i}/{len(todo)}] {r['name'][:36]:36} NO PLACE MATCH"); continue
            try:
                det = place_details(pid)
            except budget.BudgetExceeded as e:
                print(f"\nBUDGET STOP: {e}"); break
            if det is None:
                stats["failed"] += 1
                print(f"[{i}/{len(todo)}] {r['name'][:36]:36} details failed"); continue
            if not r.get("google_place_id") and not det.get("_gone"):
                det_patch_pid = pid
            else:
                det_patch_pid = None
            patch, changes = build_patch(r, det, has_closed_col)
            if det_patch_pid:
                patch["google_place_id"] = det_patch_pid; changes.append("place_id")
            label = ", ".join(changes) or "no change"
            print(f"[{i}/{len(todo)}] {r['name'][:36]:36} {label}")
            w.writerow([TODAY, r["id"], r["name"], label, det.get("businessStatus", "")]); fout.flush()
            if "place-id-gone(review)" in changes:
                stats["review"] += 1
            if "CLOSED→hidden" in changes: stats["closed"] += 1
            if "reopened→visible" in changes: stats["reopened"] += 1
            if any(c.startswith("cuisine=") for c in changes): stats["cuisine"] += 1
            if "hours" in changes: stats["hours"] += 1
            settled = False   # only a finished row may be marked done
            if not patch:
                stats["nochange"] += 1
                settled = True
            elif APPLY:
                pr = requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                                    json=patch, timeout=20)
                if pr.status_code in (200, 204):
                    stats["patched"] += 1
                    settled = True
                else:
                    stats["failed"] += 1; print(f"    !! patch {pr.status_code}: {pr.text[:120]}")
            # A DRY-RUN must never write the done-file (it would make the follow-up
            # --apply run a silent no-op), and neither may a FAILED patch.
            if APPLY and settled:
                with open(DONE, "a") as f:
                    f.write(f"{TODAY} {r['id']}\n")
            time.sleep(0.12)

    print(f"\n{json.dumps(stats)}\nlog: {OUT}")
    print(budget.format_summary())
    if stats["review"]:
        print(f"{stats['review']} place ids vanished from Google — check them by hand (see log).")


if __name__ == "__main__":
    main()

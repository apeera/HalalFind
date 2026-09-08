#!/usr/bin/env python3
"""
backfill_hours_photos.py — hours + one hero photo for every PUBLISHED listing.

Google Places API (New, v1) per published restaurant:
  1. missing google_place_id -> searchText with an id-only field mask (free tier)
  2. Place Details, fieldMask = regularOpeningHours,photos (regularOpeningHours is an
     Enterprise-SKU field → billed at the Enterprise rate, ~$0.020)
  3. first photo -> media (maxWidthPx=800) -> RE-HOSTED in the Supabase
     'restaurant-photos' bucket. The app must never load Google photo-media
     URLs directly (they embed the API key); we store OUR public URL +
     the required attribution string.

Guardrail (CLAUDE.md): photos are credibility/polish — they NEVER carry or
imply halal status. Nothing here touches halal_status.

Resumable: rows that already have `hours` are skipped. DRY-RUN unless --apply.
  python3 backfill_hours_photos.py --apply [--limit=N]
"""
from __future__ import annotations
import os, sys, json, time, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import budget   # shared spend ledger + hard cap (see budget.py)

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
GK = os.environ["GOOGLE_PLACES_API_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv
LIMIT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--limit=")), None)
BUCKET = "restaurant-photos"


def _retry(fn, tries=3):
    """One transient timeout must never kill a 400-row run."""
    for attempt in range(tries):
        try:
            return fn()
        except requests.RequestException:
            if attempt == tries - 1:
                return None
            time.sleep(3 * (attempt + 1))
    return None


def find_place_id(name, address):
    # ID-only field mask -> Text Search Essentials, billed at $0 (recorded for the call count).
    budget.charge("places", budget.PRICES["places_text_search_id_only"],
                  f"search-id {name[:36]}", enforce=False)
    r = _retry(lambda: requests.post(
        "https://places.googleapis.com/v1/places:searchText",
        headers={"X-Goog-Api-Key": GK, "X-Goog-FieldMask": "places.id",
                 "Content-Type": "application/json"},
        json={"textQuery": f"{name}, {address}", "maxResultCount": 1}, timeout=30))
    if r is None:
        return None
    places = (r.json() or {}).get("places") or []
    return places[0]["id"] if places else None


def place_details(place_id):
    budget.reserve("places", budget.PRICES["places_details_enterprise"])  # regularOpeningHours = Enterprise SKU
    r = _retry(lambda: requests.get(
        f"https://places.googleapis.com/v1/places/{place_id}",
        headers={"X-Goog-Api-Key": GK,
                 "X-Goog-FieldMask": "regularOpeningHours,photos"}, timeout=30))
    budget.charge("places", budget.PRICES["places_details_enterprise"],
                  f"details {place_id[:20]}", enforce=False)
    return r.json() if r is not None and r.status_code == 200 else None


def rehost_photo(row_id, photo):
    """Download one Places photo and upload it to our public bucket."""
    budget.reserve("places", budget.PRICES["places_photo"])
    media = _retry(lambda: requests.get(
        f"https://places.googleapis.com/v1/{photo['name']}/media",
        params={"key": GK, "maxWidthPx": 800}, timeout=45))
    budget.charge("places", budget.PRICES["places_photo"], f"photo {row_id}", enforce=False)
    if media is None or media.status_code != 200 or not media.content:
        return None
    path = f"{row_id}.jpg"
    up = requests.post(
        f"{URL}/storage/v1/object/{BUCKET}/{path}",
        headers={**HR, "Content-Type": "image/jpeg", "x-upsert": "true"},
        data=media.content, timeout=30)
    if up.status_code not in (200, 201):
        return None
    return f"{URL}/storage/v1/object/public/{BUCKET}/{path}"


def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                        params={"select": "id,name,address,google_place_id,hours,photo_url",
                                "halal_status": "in.(fully_halal,partial_halal)",
                                "limit": "1000"}, timeout=30).json()
    todo = [r for r in rows if not r.get("hours")]
    if LIMIT:
        todo = todo[:LIMIT]
    print(f"published without hours: {len(todo)}  ({'APPLY' if APPLY else 'DRY-RUN'})")

    done = failed = photos = 0
    stopped = None
    for i, r in enumerate(todo, 1):
        try:
            pid = r.get("google_place_id")
            if not pid:
                pid = find_place_id(r["name"], r["address"])
                if not pid:
                    failed += 1
                    print(f"[{i}/{len(todo)}] {r['name'][:36]:36} NO PLACE MATCH")
                    continue
            det = place_details(pid)
        except budget.BudgetExceeded as e:
            # Row NOT patched and NOT counted as done — it is picked up by the next funded run.
            stopped = str(e)
            print(f"\nBUDGET STOP after {i-1} rows: {e}")
            break
        if det is None:
            failed += 1
            print(f"[{i}/{len(todo)}] {r['name'][:36]:36} details failed")
            continue
        body = {"google_place_id": pid}
        hours = det.get("regularOpeningHours")
        if hours:
            body["hours"] = {
                "periods": hours.get("periods", []),
                "weekdayDescriptions": hours.get("weekdayDescriptions", []),
            }
        pl = det.get("photos") or []
        if pl and not r.get("photo_url") and APPLY:
            try:
                url = rehost_photo(r["id"], pl[0])
            except budget.BudgetExceeded as e:
                stopped = str(e)
                print(f"\nBUDGET STOP after {i-1} rows: {e}")
                break
            if url:
                photos += 1
                body["photo_url"] = url
                attr = (pl[0].get("authorAttributions") or [{}])[0].get("displayName", "")
                body["photo_attribution"] = f"Photo: {attr} via Google" if attr else "Photo via Google"
        status = f"hours={'Y' if hours else '-'} photo={'Y' if body.get('photo_url') else '-'}"
        print(f"[{i}/{len(todo)}] {r['name'][:36]:36} {status}")
        if APPLY and (body.get("hours") or body.get("photo_url")):
            pr = requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}",
                                headers=HW, json=body, timeout=20)
            if pr.status_code in (200, 204):
                done += 1
            else:
                failed += 1
                print(f"    !! patch {pr.status_code}: {pr.text[:100]}")
        time.sleep(0.15)  # stay well under Places QPS limits

    print(f"\npatched={done} photos={photos} failed={failed}")
    print(budget.format_summary())
    if stopped:
        print(f"stopped early (budget): {stopped}")


if __name__ == "__main__":
    main()

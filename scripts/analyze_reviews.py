#!/usr/bin/env python3
"""
analyze_reviews.py

For restaurants already in Supabase, fetches their Google Reviews and uses
keyword NLP to find hidden halal mentions ("got the halal steak", "they have
halal chicken", etc.). Flags restaurants for review and can upgrade them from
unverified → partial_halal if strong signals are found.

This is the most powerful tool for finding "hidden halal" places — people
write about it in reviews even when restaurants don't advertise it.

Setup:
    - Uses existing GOOGLE_PLACES_API_KEY from scripts/.env
    - pip install requests python-dotenv
    - python3 analyze_reviews.py [--update] [--limit 50]

Flags:
    --update    Actually update halal_status in Supabase (default: dry run)
    --limit N   Process only N restaurants (default: all)

Output: scripts/review_analysis.csv — all findings for audit trail.
"""

import os
import csv
import sys
import time
import requests
from dotenv import load_dotenv

load_dotenv()

import budget   # shared spend ledger + hard cap (see budget.py)

GOOGLE_API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")

OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "review_analysis.csv")

# Strong positive signals — high confidence
STRONG_HALAL_SIGNALS = [
    "zabiha", "zabihah", "halal certified", "100% halal", "fully halal",
    "all halal", "halal only", "no pork", "no alcohol", "hand slaughtered",
]

# Moderate signals — review needed
MODERATE_HALAL_SIGNALS = [
    "halal meat", "halal chicken", "halal beef", "halal lamb",
    "halal option", "halal dish", "halal steak", "halal food",
    "they have halal", "serves halal", "offer halal", "asked if halal",
    "confirmed halal", "got the halal",
]

# Negative signals — downgrade confidence
NEGATIVE_SIGNALS = [
    "not halal", "pork", "bacon", "ham", "prosciutto", "lard",
    "wine sauce", "beer battered", "alcohol", "not muslim friendly",
]


def fetch_all_restaurants(limit) -> list[dict]:
    """Fetch restaurants from Supabase that have a google_place_id."""
    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {
        "apikey": SUPABASE_SERVICE_KEY or ANON_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY or ANON_KEY}",
    }
    params = {
        "select": "id,name,halal_status,google_place_id,confidence_score",
        "google_place_id": "not.is.null",
        "order": "name",
    }
    if limit:
        params["limit"] = limit

    r = requests.get(url, headers=headers, params=params)
    r.raise_for_status()
    return r.json()


def fetch_google_reviews(place_id: str) -> list[str]:
    """Fetch up to 5 Google reviews for a place (Places API max without elevation)."""
    url = "https://maps.googleapis.com/maps/api/place/details/json"
    params = {
        "place_id": place_id,
        "fields": "reviews",
        "key": GOOGLE_API_KEY,
    }
    budget.reserve("places", budget.PRICES["places_details_enterprise"])   # reviews = Enterprise SKU
    r = requests.get(url, params=params)
    budget.charge("places", budget.PRICES["places_details_enterprise"],
                  f"reviews {place_id[:20]}", enforce=False)
    r.raise_for_status()
    result = r.json().get("result", {})
    reviews = result.get("reviews", [])
    return [rev.get("text", "") for rev in reviews]


def analyze_reviews(reviews: list[str]) -> dict:
    """Score reviews for halal signals. Returns analysis dict."""
    all_text = " ".join(reviews).lower()

    strong_hits = [kw for kw in STRONG_HALAL_SIGNALS if kw in all_text]
    moderate_hits = [kw for kw in MODERATE_HALAL_SIGNALS if kw in all_text]
    negative_hits = [kw for kw in NEGATIVE_SIGNALS if kw in all_text]

    # Build confidence score
    score = 0.0
    if strong_hits:
        score = min(0.95, 0.7 + len(strong_hits) * 0.1)
    elif moderate_hits:
        score = min(0.75, 0.5 + len(moderate_hits) * 0.08)

    # Negative signals reduce confidence
    if negative_hits:
        score = max(0.1, score - len(negative_hits) * 0.2)

    # Suggest status upgrade
    suggested_status = None
    if score >= 0.7 and strong_hits:
        suggested_status = "fully_halal"
    elif score >= 0.5 and (strong_hits or moderate_hits) and not negative_hits:
        suggested_status = "partial_halal"

    return {
        "strong_signals": ", ".join(strong_hits),
        "moderate_signals": ", ".join(moderate_hits),
        "negative_signals": ", ".join(negative_hits),
        "confidence_score": round(score, 2),
        "suggested_status": suggested_status,
        "review_count": len(reviews),
    }


def update_restaurant_supabase(restaurant_id: str, status: str, score: float) -> None:
    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    params = {"id": f"eq.{restaurant_id}"}
    payload = {
        "halal_status": status,
        "confidence_score": score,
        "verified_by": "community",
        "notes": f"Status updated via Google Reviews NLP (confidence: {score})",
    }
    r = requests.patch(url, headers=headers, params=params, json=payload)
    if r.status_code not in (200, 201, 204):
        print(f"  Update failed: {r.text}")


def main():
    do_update = "--update" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        idx = sys.argv.index("--limit")
        try:
            limit = int(sys.argv[idx + 1])
        except (IndexError, ValueError):
            pass

    if not GOOGLE_API_KEY:
        print("Error: GOOGLE_PLACES_API_KEY not set in .env")
        return

    mode = "LIVE UPDATE" if do_update else "DRY RUN (use --update to apply changes)"
    print(f"=== HalalFind — Google Reviews NLP Analysis ({mode}) ===\n")

    print("Fetching restaurants from Supabase...")
    restaurants = fetch_all_restaurants(limit)
    print(f"Processing {len(restaurants)} restaurants with Google Place IDs\n")

    findings = []
    upgraded = 0
    analyzed = 0
    budget_stop = None

    for i, restaurant in enumerate(restaurants):
        name = restaurant["name"]
        place_id = restaurant.get("google_place_id")
        current_status = restaurant["halal_status"]

        print(f"[{i+1}/{len(restaurants)}] {name} ({current_status})", end=" ")

        if not place_id:
            print("— no place ID, skip")
            continue

        try:
            reviews = fetch_google_reviews(place_id)
            analyzed += 1
            time.sleep(0.15)  # stay under rate limit

            if not reviews:
                print("— no reviews")
                continue

            analysis = analyze_reviews(reviews)
            suggested = analysis["suggested_status"]

            if suggested and suggested != current_status:
                print(f"→ UPGRADE to {suggested} (confidence: {analysis['confidence_score']})")
                if do_update:
                    update_restaurant_supabase(
                        restaurant["id"], suggested, analysis["confidence_score"]
                    )
                    upgraded += 1
            else:
                print(f"— no change (score: {analysis['confidence_score']})")

            if analysis["strong_signals"] or analysis["moderate_signals"]:
                findings.append({
                    "name": name,
                    "current_status": current_status,
                    "suggested_status": suggested or current_status,
                    "confidence_score": analysis["confidence_score"],
                    "strong_signals": analysis["strong_signals"],
                    "moderate_signals": analysis["moderate_signals"],
                    "negative_signals": analysis["negative_signals"],
                    "review_count": analysis["review_count"],
                    "place_id": place_id,
                })

        except budget.BudgetExceeded as e:
            # Nothing was written for this restaurant — it is simply re-analyzed next run.
            budget_stop = str(e)
            print(f"\nBUDGET STOP after {analyzed} restaurants: {e}")
            break
        except Exception as e:
            print(f"— error: {e}")

    # Write findings CSV
    if findings:
        fieldnames = [
            "name", "current_status", "suggested_status", "confidence_score",
            "strong_signals", "moderate_signals", "negative_signals",
            "review_count", "place_id",
        ]
        with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(findings)
        print(f"\nWrote {len(findings)} findings to {OUTPUT_FILE}")

    print(f"\nSummary:")
    print(f"  Restaurants analyzed: {analyzed} of {len(restaurants)}")
    print(f"  With halal signals: {len(findings)}")
    if do_update:
        print(f"  Status upgrades applied: {upgraded}")
    else:
        print(f"  Potential upgrades: {sum(1 for f in findings if f['suggested_status'] != f['current_status'])}")
        print(f"\nRun with --update to apply changes to Supabase.")

    print(f"\n{budget.format_summary()}")
    if budget_stop:
        print(f"stopped early (budget): {budget_stop} — re-run after raising the cap to finish.")


if __name__ == "__main__":
    main()

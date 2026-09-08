#!/usr/bin/env python3
"""
import_restaurants.py

Seeds the Supabase restaurants table with Chicago halal restaurants
sourced from Google Places API v1.

Verification approach (layered confidence):
  1. Google place type "halal_restaurant" → highest confidence (Google's own classification)
  2. Zabiha/certified/100% halal keywords in name/reviews/summaries → strong signal
  3. Plain "halal" keyword with sentence-scoped negation guard → moderate signal
  4. servesBeer/servesWine/servesCocktails structured booleans → reliable alcohol flag
  5. Pork/bar keywords in reviews → additional not-halal signal
  6. Conflicting signals → downgraded to unverified, flagged for manual review

Usage:
    pip3 install requests python-dotenv
    python3 import_restaurants.py                # legacy full seed (upserts EVERY place — see warning)
    python3 import_restaurants.py --new-only     # refresh mode: only places NOT yet in the DB
    python3 import_restaurants.py --reset --i-am-sure   # wipe + reseed (destructive)

--new-only (the mode refresh_data.py uses):
  * searches as usual (cheap), then drops every place already in the DB — by
    google_place_id AND by normalised (name, address), which catches the CSV/firsthand
    rows that have no place id — BEFORE paying for Place Details, so a monthly re-run
    costs ~$3, not ~$15.
  * inserts with `resolution=ignore-duplicates` — it can NEVER overwrite a row that
    a human/verifier already judged (the legacy merge-duplicates upsert did exactly
    that: it would have reset audited verdicts back to keyword guesses).
  * every new row lands as halal_status='unverified' (hidden from the app) with the
    keyword signal preserved in `notes`. verify_new_listings.py then runs the
    zero-false-positive verifier and publishes only grounded verdicts
    (publish-only-KNOWN rule).
"""

import os
import re
import csv
import sys
import time
import requests
from typing import Optional
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import budget   # shared spend ledger + hard cap

GOOGLE_API_KEY = os.environ["GOOGLE_PLACES_API_KEY"]
SUPABASE_URL   = os.environ["SUPABASE_URL"]
SUPABASE_KEY   = os.environ["SUPABASE_SERVICE_KEY"]

PLACES_BASE   = "https://places.googleapis.com/v1/places"
CHICAGO_LAT   = 41.8781
CHICAGO_LNG   = -87.6298
SEARCH_RADIUS = 40000  # meters

SEARCH_QUERIES = [
    "halal restaurant Chicago",
    "halal food Chicago",
    "zabiha halal Chicago",
    "halal meat restaurant Chicago",
    "halal chicken Chicago",
    "Pakistani restaurant Chicago",
    "Lebanese restaurant halal Chicago",
    "Middle Eastern restaurant Chicago",
    "Turkish restaurant Chicago",
    "halal grill Chicago",
]


# ── NLP patterns (council-approved) ──────────────────────────────────────────

HALAL_STRONG_RE = re.compile(
    r"zabiha|zabeeha|dhab[i]?h|zabihah?"
    r"|halal[\s-]certif\w*|certif\w+[\s-]halal"
    r"|\bifanca\b|\bisna[\s-]certif"
    r"|hand[\s-]slaughtered"
    r"|strictly\s+halal|fully\s+halal|completely\s+halal"
    r"|100\s*%\s*halal"
    r"|no\s+pork\s+(and|or)\s+no\s+alcohol"
    r"|pork[\s-]free\s+and\s+alcohol[\s-]free"
    r"|ذبيحة|\bpakka\s+halal\b|\bpukka\s+halal\b",
    re.I,
)

HALAL_WEAK_RE = re.compile(
    r"\bhalal\b|\bhalaal\b|حلال"
    r"|\bno\s+pork\b|\bpork[\s-]free\b"
    r"|\bno\s+alcohol\b|\balcohol[\s-]free\b"
    r"|\bno\s+lard\b|\bmuslim[\s-]owned\b"
    r"|\bas\s+a\s+muslim\b|\bfor\s+(us\s+)?muslims?\b"
    r"|\bbismillah\b|\btayyib\b",
    re.I,
)

NOT_HALAL_STRONG_RE = re.compile(
    r"\bfull\s+bar\b|\bopen\s+bar\b|\bhappy\s+hour\b"
    r"|\bcocktail\s+(menu|lounge|bar)\b"
    r"|\bwine\s+(list|selection|cellar|pairing)\b"
    r"|\bcraft\s+beer\b|\bbeer\s+on\s+tap\b"
    r"|\bwhiskey\b|\bwhisky\b|\bspirits\b|\bbooze\b"
    r"|\bbacon\b|\bprosciutto\b|\bpancetta\b"
    r"|\bpork\s+(belly|chop|ribs|rind|broth|stock|fat)\b"
    r"|\blard\b",
    re.I,
)

FALSE_POSITIVE_RE = re.compile(
    r"halal\s+option"
    r"|some\s+(items?|dishes?|meat)\s+(are|is)\s+halal"
    r"|(claim|claims|supposedly|allegedly|apparently)\s+(to\s+be\s+)?halal"
    r"|not\s+sure\s+(if\s+)?halal|halal\s+on\s+request"
    r"|(used\s+to|was)\s+halal\s+but",
    re.I,
)

_SENTENCE_RE  = re.compile(r'(?<=[.!?])\s+(?=[A-Z])')
_NEGATION_RE  = re.compile(
    r"\b(not|never|cannot|can't|don't|doesn't|without|lacks?)\b", re.I
)
_BUT_RE = re.compile(r'\bbut\b', re.I)


def _sentence_has_keyword(sentence: str, pattern) -> bool:
    if not pattern.search(sentence):
        return False
    # But-reversal: "was halal but now serves alcohol"
    parts = _BUT_RE.split(sentence)
    if len(parts) > 1 and NOT_HALAL_STRONG_RE.search(" ".join(parts[1:])):
        return False
    # Local negation (80-char pre-keyword window within same sentence)
    for m in pattern.finditer(sentence):
        pre = sentence[max(0, m.start() - 80): m.start()]
        if not _NEGATION_RE.search(pre):
            return True
    return False


def halal_in_text(text: str) -> tuple:
    """Returns (strong_halal, weak_halal) using sentence-scoped analysis."""
    sentences = _SENTENCE_RE.split(text.strip()) or [text]
    strong = weak = False
    for sent in sentences:
        if not strong and _sentence_has_keyword(sent, HALAL_STRONG_RE):
            strong = True
        if not weak and _sentence_has_keyword(sent, HALAL_WEAK_RE):
            weak = True
        if strong and weak:
            break
    return strong, weak


def false_positive_penalty(text: str) -> float:
    return min(len(FALSE_POSITIVE_RE.findall(text)) * 0.12, 0.40)


# ── Google Places API v1 ──────────────────────────────────────────────────────

SEARCH_FIELD_MASK = "places.id,places.displayName,places.formattedAddress,places.location,places.types,places.primaryType"

DETAIL_FIELD_MASK = ",".join([
    "id", "displayName", "formattedAddress", "nationalPhoneNumber",
    "websiteUri", "location", "priceLevel",
    "reviews", "editorialSummary", "reviewSummary", "generativeSummary",
    "servesBeer", "servesWine", "servesCocktails",
    "types", "primaryType",
])


def search_places_v1(query: str, page_token: Optional[str] = None,
                     included_type: Optional[str] = None) -> dict:
    headers = {
        "Content-Type":     "application/json",
        "X-Goog-Api-Key":   GOOGLE_API_KEY,
        "X-Goog-FieldMask": SEARCH_FIELD_MASK,
    }
    body = {
        "textQuery": query,
        "locationBias": {
            "circle": {
                "center": {"latitude": CHICAGO_LAT, "longitude": CHICAGO_LNG},
                "radius": float(SEARCH_RADIUS),
            }
        },
        "pageSize": 20,
    }
    if included_type:
        body["includedType"] = included_type
    if page_token:
        body["pageToken"] = page_token

    budget.reserve("places", budget.PRICES["places_text_search_pro"])
    r = requests.post(f"{PLACES_BASE}:searchText", headers=headers, json=body)
    budget.charge("places", budget.PRICES["places_text_search_pro"], f"search {query[:40]}", enforce=False)
    r.raise_for_status()
    return r.json()


def get_place_details_v1(place_id: str) -> dict:
    headers = {
        "X-Goog-Api-Key":   GOOGLE_API_KEY,
        "X-Goog-FieldMask": DETAIL_FIELD_MASK,
    }
    budget.reserve("places", budget.PRICES["places_details_enterprise"])   # reviews+summaries = Enterprise SKU
    r = requests.get(f"{PLACES_BASE}/{place_id}", headers=headers)
    budget.charge("places", budget.PRICES["places_details_enterprise"], f"details {place_id[:20]}", enforce=False)
    r.raise_for_status()
    return r.json()


def extract_text(obj) -> str:
    """Unwrap a plain string or a LocalizedText dict {"text": "...", "languageCode": "..."}."""
    if isinstance(obj, dict):
        return obj.get("text", "")
    return obj or ""


def clean_address(addr: str) -> Optional[str]:
    """Normalize address: replace underscores with spaces (v2 API artifact)."""
    if not addr:
        return None
    return addr.replace("_", " ").strip()


def price_level_to_range(level: Optional[str]) -> Optional[str]:
    return {
        "PRICE_LEVEL_FREE":           "$",
        "PRICE_LEVEL_INEXPENSIVE":    "$",
        "PRICE_LEVEL_MODERATE":       "$$",
        "PRICE_LEVEL_EXPENSIVE":      "$$$",
        "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
    }.get(level) if level else None


# ── Cuisine detection ─────────────────────────────────────────────────────────

_PRIMARY_TYPE_MAP = {
    # South Asian
    "pakistani_restaurant":       "Pakistani",
    "indian_restaurant":          "Indian",
    "bangladeshi_restaurant":     "Indian",
    "nepalese_restaurant":        "Indian",
    # Levantine / Arab
    "lebanese_restaurant":        "Lebanese",
    "syrian_restaurant":          "Middle Eastern",
    "jordanian_restaurant":       "Middle Eastern",
    "yemeni_restaurant":          "Middle Eastern",
    "iraqi_restaurant":           "Middle Eastern",
    "egyptian_restaurant":        "Middle Eastern",
    "middle_eastern_restaurant":  "Middle Eastern",
    "arab_restaurant":            "Middle Eastern",
    "shawarma_restaurant":        "Middle Eastern",
    "falafel_restaurant":         "Middle Eastern",
    "kebab_restaurant":           "Middle Eastern",
    # Turkish / Central Asian
    "turkish_restaurant":         "Turkish",
    "afghan_restaurant":          "Middle Eastern",
    "persian_restaurant":         "Middle Eastern",
    "iranian_restaurant":         "Middle Eastern",
    # Mediterranean
    "mediterranean_restaurant":   "Mediterranean",
    "greek_restaurant":           "Mediterranean",
    # American / Fast food
    "american_restaurant":        "American",
    "fast_food_restaurant":       "American",
    "hamburger_restaurant":       "American",
    "chicken_wings_restaurant":   "American",
    "soul_food_restaurant":       "American",
    "sandwich_shop":              "American",
    "pizza_restaurant":           "American",
    # African
    "african_restaurant":         "African",
    "ethiopian_restaurant":       "African",
    "somali_restaurant":          "African",
    "west_african_restaurant":    "African",
    # Mexican / Latin
    "mexican_restaurant":         "Mexican",
    "latin_american_restaurant":  "Mexican",
    # Asian
    "chinese_restaurant":         "Asian",
    "thai_restaurant":            "Asian",
    "vietnamese_restaurant":      "Asian",
    "malaysian_restaurant":       "Asian",
    "indonesian_restaurant":      "Asian",
    "asian_restaurant":           "Asian",
}

_NAME_KEYWORD_RULES = [
    (re.compile(r"\b(pak[iy]?stan|karachi|lahore|islamabad|biryani|nihari|haleem|chapli|peshwari|desi)\b", re.I), "Pakistani"),
    (re.compile(r"\b(india[n]?|mughal|tandoor|curry|tikka|dal\b|naan|punjabi|hyderabad)\b", re.I), "Indian"),
    (re.compile(r"\b(leban[ea]?[sn]|beirut|hummus\b|tabbouleh|fattoush)\b", re.I), "Lebanese"),
    (re.compile(r"\b(shawarma|kebab|kofta|falafel|gyro|arabic|arab|yemeni|iraqi|syrian|jordan|egypt|mandi|nihari\b)\b", re.I), "Middle Eastern"),
    (re.compile(r"\b(turkish|doner|ottoman|bosphorus|istanbul|ankara|baklava)\b", re.I), "Turkish"),
    (re.compile(r"\b(mediterran|greek|pita\b)\b", re.I), "Mediterranean"),
    (re.compile(r"\b(somali|ethiopian|eritrean|senegal|nigerian|ghana|west\s*african|african\b)\b", re.I), "African"),
    (re.compile(r"\b(burger|wings|bbq|soul\s*food|fried\s*chicken|pizza\b|sub\b|hoagie|smash)\b", re.I), "American"),
    (re.compile(r"\b(mexic|taco|burrito|tamale|carnitas|taqueria|birria)\b", re.I), "Mexican"),
    (re.compile(r"\b(chinese|thai|vietnam|malay|indonesian|asian\b|wok|noodle)\b", re.I), "Asian"),
]


def detect_cuisine(primary_type: Optional[str], name: str) -> Optional[str]:
    if primary_type:
        cuisine = _PRIMARY_TYPE_MAP.get(primary_type.lower())
        if cuisine:
            return cuisine
    for pattern, cuisine in _NAME_KEYWORD_RULES:
        if pattern.search(name):
            return cuisine
    return None


# ── Suburb search centers ─────────────────────────────────────────────────────

SUBURB_CENTERS = [
    {
        "label":   "Bridgeview/Burbank",
        "lat":     41.7400, "lng": -87.8300, "radius": 6000,
        "queries": [
            "halal restaurant Bridgeview",
            "halal restaurant Burbank Illinois",
            "Arab restaurant Bridgeview",
            "Middle Eastern restaurant Bridgeview",
        ],
    },
    {
        "label":   "Skokie",
        "lat":     42.0334, "lng": -87.7337, "radius": 5000,
        "queries": [
            "halal restaurant Skokie",
            "Pakistani restaurant Skokie",
            "zabiha Skokie",
        ],
    },
    {
        "label":   "Niles/Morton Grove",
        "lat":     42.0170, "lng": -87.8126, "radius": 5000,
        "queries": [
            "halal restaurant Niles Illinois",
            "halal restaurant Morton Grove",
            "Pakistani restaurant Niles Illinois",
        ],
    },
    {
        "label":   "Lombard/Villa Park",
        "lat":     41.8800, "lng": -88.0070, "radius": 6000,
        "queries": [
            "halal restaurant Lombard Illinois",
            "Pakistani restaurant Lombard",
        ],
    },
    {
        "label":   "Schaumburg",
        "lat":     42.0334, "lng": -88.0834, "radius": 7000,
        "queries": [
            "halal restaurant Schaumburg Illinois",
            "zabiha halal Schaumburg",
        ],
    },
    {
        "label":   "Elgin",
        "lat":     42.0354, "lng": -88.2826, "radius": 6000,
        "queries": [
            "halal restaurant Elgin Illinois",
            "Pakistani restaurant Elgin Illinois",
        ],
    },
    {
        "label":   "Oak Park/Berwyn",
        "lat":     41.8850, "lng": -87.7845, "radius": 5000,
        "queries": [
            "halal restaurant Oak Park Illinois",
            "halal restaurant Berwyn Illinois",
        ],
    },
]


def _search_suburb(query: str, lat: float, lng: float, radius: float,
                   page_token: Optional[str] = None) -> dict:
    headers = {
        "Content-Type":     "application/json",
        "X-Goog-Api-Key":   GOOGLE_API_KEY,
        "X-Goog-FieldMask": SEARCH_FIELD_MASK,
    }
    body = {
        "textQuery": query,
        "locationBias": {
            "circle": {
                "center": {"latitude": lat, "longitude": lng},
                "radius": float(radius),
            }
        },
        "pageSize": 20,
    }
    if page_token:
        body["pageToken"] = page_token
    budget.reserve("places", budget.PRICES["places_text_search_pro"])
    r = requests.post(f"{PLACES_BASE}:searchText", headers=headers, json=body)
    budget.charge("places", budget.PRICES["places_text_search_pro"], f"suburb {query[:40]}", enforce=False)
    r.raise_for_status()
    return r.json()


# ── Collection ────────────────────────────────────────────────────────────────

def collect_all_places(sink: Optional[list] = None) -> list:
    """Pass `sink` to keep the places found so far when a budget.BudgetExceeded
    aborts the search half-way: the caller owns the list and still has the partial
    haul after the exception propagates."""
    seen_ids   = set()
    all_places = sink if sink is not None else []

    # Dedicated halal_restaurant type search first — Google's own classification
    print("  Searching: [Google halal_restaurant type — Chicago]")
    page_token = None
    while True:
        if page_token:
            time.sleep(2)
        data = search_places_v1("restaurant Chicago", page_token=page_token,
                                included_type="halal_restaurant")
        for place in data.get("places", []):
            pid = place.get("id")
            if pid and pid not in seen_ids:
                place["_google_halal_type"] = True
                seen_ids.add(pid)
                all_places.append(place)
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    # Keyword-based searches for broader coverage
    for query in SEARCH_QUERIES:
        print(f"  Searching: {query}")
        page_token = None
        while True:
            if page_token:
                time.sleep(2)
            data = search_places_v1(query, page_token=page_token)
            for place in data.get("places", []):
                pid = place.get("id")
                if pid and pid not in seen_ids:
                    seen_ids.add(pid)
                    all_places.append(place)
            page_token = data.get("nextPageToken")
            if not page_token:
                break

    # Suburb-specific searches with targeted location bias circles
    for suburb in SUBURB_CENTERS:
        for query in suburb["queries"]:
            print(f"  Searching [{suburb['label']}]: {query}")
            page_token = None
            while True:
                if page_token:
                    time.sleep(2)
                data = _search_suburb(
                    query,
                    lat=suburb["lat"],
                    lng=suburb["lng"],
                    radius=suburb["radius"],
                    page_token=page_token,
                )
                for place in data.get("places", []):
                    pid = place.get("id")
                    if pid and pid not in seen_ids:
                        seen_ids.add(pid)
                        all_places.append(place)
                page_token = data.get("nextPageToken")
                if not page_token:
                    break

    print(f"\nFound {len(all_places)} unique restaurants")
    return all_places


# ── Verification ──────────────────────────────────────────────────────────────

def build_record(place: dict) -> Optional[dict]:
    pid = place.get("id")
    if not pid:
        return None

    details  = get_place_details_v1(pid)
    loc      = details.get("location", {})
    lat, lng = loc.get("latitude"), loc.get("longitude")
    if not lat or not lng:
        return None

    name         = details.get("displayName", {}).get("text", place.get("displayName", {}).get("text", ""))
    address      = clean_address(details.get("formattedAddress", place.get("formattedAddress", "")))
    phone        = details.get("nationalPhoneNumber")
    website      = details.get("websiteUri")
    price        = price_level_to_range(details.get("priceLevel"))
    primary_type = details.get("primaryType")
    cuisine      = detect_cuisine(primary_type, name)

    # ── Google place type classification ──
    place_types          = details.get("types", place.get("types", []))
    google_halal_type    = "halal_restaurant" in place_types or place.get("_google_halal_type", False)

    # ── Alcohol: structured booleans ──
    serves_beer      = bool(details.get("servesBeer"))
    serves_wine      = bool(details.get("servesWine"))
    serves_cocktails = bool(details.get("servesCocktails"))
    alcohol_served   = serves_beer or serves_wine or serves_cocktails

    # ── Text signals: name + editorial + AI summaries + reviews ──
    editorial      = extract_text(details.get("editorialSummary", {}).get("text", ""))
    review_summary = extract_text(details.get("reviewSummary", {}).get("text", ""))
    gen_overview   = extract_text(details.get("generativeSummary", {}).get("overview", ""))
    google_reviews = [extract_text(r.get("text", "")) for r in details.get("reviews", [])]
    all_texts = " ".join(filter(None, [name, editorial, review_summary, gen_overview] + google_reviews))

    strong_halal, weak_halal = halal_in_text(all_texts)
    fp_penalty = false_positive_penalty(all_texts)
    review_count = len(google_reviews)

    # ── Determine status ──
    if google_halal_type:
        halal_status = "fully_halal"
        cert_type    = "community_verified"
        confidence   = min(0.95, 0.90 + (0.05 if strong_halal else 0))
        verified_by  = "community"
        notes        = "Google classifies this as a halal_restaurant type"
        if strong_halal:
            notes += " + zabiha/certified keyword confirmed"
    elif strong_halal:
        halal_status = "fully_halal"
        cert_type    = "community_verified"
        confidence   = max(0.2, 0.85 - fp_penalty)
        verified_by  = "community"
        notes        = f"Halal confirmed: zabiha/certified keyword found (Google reviews: {review_count})"
    elif weak_halal:
        halal_status = "fully_halal"
        cert_type    = "community_verified"
        confidence   = max(0.2, 0.65 - fp_penalty)
        verified_by  = "community"
        notes        = f"'halal' keyword found in reviews/name (Google reviews: {review_count}) — manual check recommended"
    else:
        halal_status = "unverified"
        cert_type    = None
        confidence   = 0.3
        verified_by  = None
        notes        = f"No halal signal detected (Google reviews: {review_count})"

    # ── Conflicting: halal signal + alcohol served ──
    if alcohol_served and halal_status == "fully_halal":
        alcohol_types = " + ".join(filter(None, [
            "beer"      if serves_beer      else None,
            "wine"      if serves_wine      else None,
            "cocktails" if serves_cocktails else None,
        ]))
        halal_status = "unverified"
        cert_type    = None
        confidence   = 0.4
        verified_by  = None
        notes        = f"Conflicting: halal signal present but {alcohol_types} listed — needs manual review"

    return {
        "name":               name,
        "address":            address,
        "phone":              phone,
        "latitude":           lat,
        "longitude":          lng,
        "halal_status":       halal_status,
        "certification_type": cert_type,
        "alcohol_served":     alcohol_served,
        "shared_kitchen":     False,
        "halal_dishes":       [],
        "cuisine_type":       cuisine,
        "price_range":        price,
        "verified_by":        verified_by,
        "confidence_score":   round(confidence, 2),
        "google_place_id":    pid,
        "website":            website,
        "notes":              notes,
    }


# ── Supabase ──────────────────────────────────────────────────────────────────

def truncate_restaurants() -> None:
    """Delete all rows from the restaurants table (requires service role key)."""
    url = f"{SUPABASE_URL}/rest/v1/restaurants?id=not.is.null"
    headers = {
        "apikey":        SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Prefer":        "return=minimal",
    }
    r = requests.delete(url, headers=headers)
    if r.status_code in (200, 204):
        print("  ✅ Table cleared.")
    else:
        print(f"  ❌ Failed to clear table: {r.status_code} {r.text}")
        sys.exit(1)


# Name/address normalisation — identical to scripts/auto_import_reel_leads.py so both
# dedupe paths agree on what "the same restaurant" means.
def nn(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def na(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r",?\s*usa$", "", s)
    return re.sub(r"[^a-z0-9]", "", s)[:14]


def fetch_existing_place_ids() -> tuple[set, set, set]:
    """Identity of every row already in the DB, paged (so >1000 rows is fine) and
    ORDERED (an unordered paged read can repeat/skip rows and silently drop ids).

    Returns (place_ids, names, (name, address) keys). Rows imported from CSV/firsthand
    have NO google_place_id, so id-only dedupe would re-insert them as duplicates."""
    headers = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
    ids, names, keys = set(), set(), set()
    offset, page = 0, 1000
    while True:
        r = requests.get(f"{SUPABASE_URL}/rest/v1/restaurants",
                         headers=headers, params={"select": "google_place_id,name,address",
                                                  "order": "google_place_id,id",
                                                  "limit": page, "offset": offset}, timeout=40)
        r.raise_for_status()
        rows = r.json()
        for x in rows:
            if x.get("google_place_id"):
                ids.add(x["google_place_id"])
            n = nn(x.get("name"))
            if n:
                names.add(n)
                keys.add((n, na(x.get("address"))))
        if len(rows) < page:
            return ids, names, keys
        offset += page


def as_unverified_lead(record: dict, today: str) -> dict:
    """--new-only rows never publish from keyword heuristics. Keep the signal in notes
    for the verifier/human; the app hides 'unverified' by default."""
    rec = dict(record)
    signal = rec.get("notes") or "no signal"
    rec.update({
        "halal_status":       "unverified",
        "certification_type": None,
        "verified_by":        None,
        "confidence_score":   min(float(rec.get("confidence_score") or 0.3), 0.6),
        "notes":              f"NEW via Google Places re-seed {today} (needs verify). Seed signal: {signal}"[:500],
    })
    return rec


def upsert_to_supabase(records: list, insert_only: bool = False) -> None:
    """insert_only=True never touches existing rows (ignore-duplicates on google_place_id).
    The legacy default (merge-duplicates) OVERWRITES existing rows — only for a fresh seed."""
    url = f"{SUPABASE_URL}/rest/v1/restaurants?on_conflict=google_place_id"
    headers = {
        "apikey":        SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type":  "application/json",
        "Prefer":        "resolution=ignore-duplicates" if insert_only else "resolution=merge-duplicates",
    }
    chunk_size = 50
    for i in range(0, len(records), chunk_size):
        chunk = records[i: i + chunk_size]
        r = requests.post(url, headers=headers, json=chunk)
        if r.status_code not in (200, 201):
            print(f"  Error chunk {i//chunk_size + 1}: {r.text}")
        else:
            print(f"  Inserted/updated chunk {i//chunk_size + 1} ({len(chunk)} restaurants)")
        time.sleep(0.5)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    reset = "--reset" in sys.argv or "-r" in sys.argv
    new_only = "--new-only" in sys.argv
    import datetime
    today = datetime.date.today().isoformat()

    print("=== HalalFind Restaurant Importer (Places API v1) ===\n")

    if reset:
        if new_only or "--i-am-sure" not in sys.argv:
            print("Refusing --reset: it DELETES every restaurant (incl. audited verdicts + favorites' "
                  "targets). Re-run with `--reset --i-am-sure` only for a brand-new database.")
            sys.exit(2)
        print("Step 0: Clearing restaurants table...")
        truncate_restaurants()
        print()
    elif not new_only:
        print("WARNING: legacy full-seed mode upserts (OVERWRITES) every matched row. For a\n"
              "         live database use --new-only. Continuing in 5s... (Ctrl-C to abort)")
        time.sleep(5)

    print("Step 1: Collecting places from Google...")
    places = []
    try:
        collect_all_places(sink=places)
    except budget.BudgetExceeded as e:
        print(f"\n  BUDGET STOP during search: {e}")
        print(f"  Continuing with the {len(places)} places collected before the cap.")

    if new_only:
        existing_ids, existing_names, existing_keys = fetch_existing_place_ids()
        before = len(places)
        places = [p for p in places if p.get("id") not in existing_ids]
        # Name/address dedupe too — and BEFORE Place Details, so a duplicate never
        # costs a detail call. Uses only fields the search response already returned.
        kept, by_name = [], 0
        for p in places:
            n = nn((p.get("displayName") or {}).get("text", ""))
            a = na(p.get("formattedAddress", ""))
            if n and ((n, a) in existing_keys or n in existing_names):
                by_name += 1
                continue
            kept.append(p)
        places = kept
        print(f"  --new-only: {before} found, {len(existing_ids)} place ids already in DB → "
              f"{len(places)} NEW to detail/insert "
              f"({by_name} skipped as name/address duplicates of rows without a place id)")
        if not places:
            print("\nNo new places. Done.")
            return

    print("\nStep 2: Fetching details + verifying signals...")
    records = []
    counts  = {"google_type": 0, "strong": 0, "weak": 0, "conflicting": 0, "unverified": 0}

    for i, place in enumerate(places):
        name = place.get("displayName", {}).get("text", "?")
        print(f"  [{i+1}/{len(places)}] {name}", end="", flush=True)

        try:
            record = build_record(place)
        except budget.BudgetExceeded as e:
            print(f"\n  BUDGET STOP: {e}. Inserting the {len(records)} records detailed so far.")
            break
        except Exception as e:
            print(f"  → ERROR: {e}")
            record = None

        if record:
            if new_only:
                record = as_unverified_lead(record, today)
            records.append(record)
            conf    = record["confidence_score"]
            alcohol = " 🍺" if record["alcohol_served"] else ""
            status  = record["halal_status"]

            if "Conflicting" in (record["notes"] or ""):
                tag = "⚠️  conflicting"
                counts["conflicting"] += 1
            elif "halal_restaurant type" in (record["notes"] or ""):
                tag = "✅ google-type"
                counts["google_type"] += 1
            elif "zabiha/certified" in (record["notes"] or ""):
                tag = "✅ strong"
                counts["strong"] += 1
            elif status == "fully_halal":
                tag = "🟡 weak"
                counts["weak"] += 1
            else:
                tag = "⬜ unverified"
                counts["unverified"] += 1

            print(f"  →  {tag} ({conf:.0%}){alcohol}")
        else:
            print()

        time.sleep(0.15)

    total = len(records)
    print(f"\nResults ({total} restaurants):")
    print(f"  ✅ Google halal_restaurant type: {counts['google_type']}")
    print(f"  ✅ Strong halal signal:          {counts['strong']}")
    print(f"  🟡 Weak halal signal:            {counts['weak']}")
    print(f"  ⚠️  Conflicting signals:          {counts['conflicting']}")
    print(f"  ⬜ Unverified:                   {counts['unverified']}")

    print(f"\nStep 3: {'Inserting NEW' if new_only else 'Upserting'} {total} restaurants to Supabase...")
    upsert_to_supabase(records, insert_only=new_only)
    if new_only:
        leads = os.path.join(os.path.dirname(os.path.abspath(__file__)), "places_new_leads.csv")
        newfile = not os.path.exists(leads) or os.path.getsize(leads) == 0
        with open(leads, "a", newline="") as f:
            w = csv.writer(f)   # proper quoting/escaping — names carry commas and quotes
            if newfile:
                w.writerow(["date", "name", "address", "google_place_id", "notes"])
            for rec in records:
                w.writerow([today, rec["name"], rec["address"], rec["google_place_id"],
                            (rec["notes"] or "")[:140]])
        print("  Logged to places_new_leads.csv. Next: python3 verify_new_listings.py --apply")
    print(budget.format_summary())

    print(f"\nDone. {total} restaurants imported.")
    print("\nNext steps:")
    print("  - Review 'conflicting' entries in Supabase dashboard")
    print("  - Manually verify 'weak' and 'unverified' listings")
    print("  - Build AI calling pipeline (v2) for hidden halal discovery")


if __name__ == "__main__":
    main()

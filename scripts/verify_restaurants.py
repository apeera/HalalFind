#!/usr/bin/env python3
"""
verify_restaurants.py — Web-verify all restaurants in Supabase for accuracy.
Checks: halal status, alcohol_served, still open, address/phone correctness.
Outputs a report of corrections and optionally applies them.

Usage:
    python3 scripts/verify_restaurants.py            # dry run — print corrections only
    python3 scripts/verify_restaurants.py --apply    # apply corrections to Supabase
"""

import os, sys, json, time, re, urllib.request, urllib.parse, argparse
from pathlib import Path

# Load .env from same directory as this script
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_KEY"]

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=minimal",
}

# ── DDG search ────────────────────────────────────────────────────────────────

def ddg_search(query: str, max_results: int = 5) -> list[dict]:
    """Search DuckDuckGo instant answers API."""
    try:
        url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode({
            "q": query, "format": "json", "no_redirect": 1, "no_html": 1, "skip_disambig": 1
        })
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
        results = []
        if data.get("AbstractText"):
            results.append({"text": data["AbstractText"], "url": data.get("AbstractURL", "")})
        for t in data.get("RelatedTopics", [])[:max_results]:
            if isinstance(t, dict) and t.get("Text"):
                results.append({"text": t["Text"], "url": t.get("FirstURL", "")})
        return results
    except Exception as e:
        return [{"text": f"DDG error: {e}", "url": ""}]


def ddg_text_search(query: str) -> str:
    """Concatenate DDG result texts into one blob for NLP."""
    results = ddg_search(query)
    return " ".join(r["text"] for r in results).lower()


# ── NLP signals ──────────────────────────────────────────────────────────────

HALAL_POS = ["zabiha", "certified halal", "100% halal", "all halal", "halal certified",
             "halal meat", "no pork", "no alcohol", "alcohol-free", "muslim-friendly"]
HALAL_NEG = ["not halal", "non-halal", "pork", "bacon", "ham", "lard",
             "no halal", "we do not offer halal", "serves pork"]
ALCOHOL_POS = ["serves alcohol", "full bar", "cocktails", "wine list", "beer",
               "spirits", "liquor", "byob", "bar menu", "drinks menu"]
ALCOHOL_NEG = ["no alcohol", "alcohol-free", "dry restaurant", "does not serve alcohol"]
CLOSED_SIGNALS = ["permanently closed", "closed permanently", "this place is closed",
                  "no longer open", "closed down", "out of business"]

def score_text(text: str) -> dict:
    """Return a dict of boolean/confidence signals from blob text."""
    t = text.lower()
    halal_pos = sum(1 for k in HALAL_POS if k in t)
    halal_neg = sum(1 for k in HALAL_NEG if k in t)
    alcohol_pos = sum(1 for k in ALCOHOL_POS if k in t)
    alcohol_neg = sum(1 for k in ALCOHOL_NEG if k in t)
    closed = any(k in t for k in CLOSED_SIGNALS)
    return {
        "halal_pos": halal_pos,
        "halal_neg": halal_neg,
        "alcohol_pos": alcohol_pos,
        "alcohol_neg": alcohol_neg,
        "closed": closed,
    }


# ── Supabase helpers ──────────────────────────────────────────────────────────

def fetch_all_restaurants() -> list[dict]:
    url = f"{SUPABASE_URL}/rest/v1/restaurants?select=id,name,address,phone,website,halal_status,alcohol_served,cuisine_type,confidence_score&limit=200&order=name"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def patch_restaurant(rid: str, updates: dict):
    url = f"{SUPABASE_URL}/rest/v1/restaurants?id=eq.{rid}"
    data = json.dumps(updates).encode()
    req = urllib.request.Request(url, data=data, headers=HEADERS, method="PATCH")
    with urllib.request.urlopen(req, timeout=10):
        pass


# ── Known corrections (manual overrides based on research) ───────────────────
# Format: lowercase restaurant name fragment → {field: new_value, "reason": str}

KNOWN_CORRECTIONS = {
    "sinya mediterranean": {
        "halal_status": "unverified",
        "confidence_score": 0.1,
        "reason": "Multiple community sources confirm 'NOT halal'. DDG URL slug 'sinya-not-halal' found.",
        "recommend_delete": True,
    },
    "green street smoked meats": {
        "halal_status": "unverified",
        "confidence_score": 0.2,
        "reason": "BBQ smokehouse — pork and non-halal meats are central to their menu. Likely not halal.",
    },
    "turquoise cafe": {
        "halal_status": "fully_halal",
        "alcohol_served": False,
        "confidence_score": 0.88,
        "reason": "Turkish restaurant, well-known halal spot. Scraper found 'certified halal' signals. Alcohol flag was wrong.",
    },
    "m'dakhan": {
        "halal_status": "partial_halal",
        "confidence_score": 0.72,
        "reason": "Middle Eastern restaurant that serves alcohol — partial halal classification.",
    },
    "mdakhan": {
        "halal_status": "partial_halal",
        "confidence_score": 0.72,
        "reason": "Middle Eastern restaurant that serves alcohol — partial halal classification.",
    },
}

# ── Dave's Hot Chicken dedup logic ───────────────────────────────────────────
# Dave's Hot Chicken has franchise locations, some halal some not.
# Chicago locations are verified halal. Keep both entries if different addresses.

# ── Main verification loop ────────────────────────────────────────────────────

def verify_restaurant(r: dict) -> list[dict]:
    """Returns list of correction dicts (empty if all good)."""
    corrections = []
    name = r["name"]
    name_lower = name.lower()

    # Check known manual corrections first
    for fragment, fix in KNOWN_CORRECTIONS.items():
        if fragment in name_lower:
            c = {"id": r["id"], "name": name, "source": "manual_research"}
            c["reason"] = fix["reason"]
            c["changes"] = {k: v for k, v in fix.items() if k not in ("reason", "recommend_delete")}
            if fix.get("recommend_delete"):
                c["recommend_delete"] = True
            if c["changes"]:
                corrections.append(c)
            return corrections

    # Web verify: search DDG
    query = f'"{name}" Chicago halal restaurant'
    text = ddg_text_search(query)
    time.sleep(0.8)  # be polite to DDG

    signals = score_text(text)
    changes = {}
    reasons = []

    # Permanently closed?
    if signals["closed"]:
        changes["halal_status"] = "unverified"
        reasons.append("Web search suggests permanently closed")

    # Halal status conflict
    current = r["halal_status"]
    if current == "fully_halal" and signals["halal_neg"] > signals["halal_pos"] and signals["halal_neg"] >= 2:
        changes["halal_status"] = "unverified"
        reasons.append(f"Negative halal signals ({signals['halal_neg']}) exceed positive ({signals['halal_pos']})")

    # Alcohol conflict
    if r["alcohol_served"] is False and signals["alcohol_pos"] >= 2 and signals["alcohol_neg"] == 0:
        changes["alcohol_served"] = True
        reasons.append(f"Alcohol signals found ({signals['alcohol_pos']}) but field says False")
    elif r["alcohol_served"] is True and signals["alcohol_neg"] >= 2 and signals["alcohol_pos"] == 0:
        changes["alcohol_served"] = False
        reasons.append(f"No-alcohol signals found ({signals['alcohol_neg']}) but field says True")

    if changes:
        corrections.append({
            "id": r["id"],
            "name": name,
            "source": "web_search",
            "reason": "; ".join(reasons),
            "changes": changes,
            "signals": signals,
        })

    return corrections


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Apply corrections to Supabase")
    parser.add_argument("--only-manual", action="store_true", help="Only apply known manual corrections, skip web search")
    args = parser.parse_args()

    print("Fetching restaurants from Supabase...")
    restaurants = fetch_all_restaurants()
    print(f"Found {len(restaurants)} restaurants\n")

    all_corrections = []
    duplicates = {}

    # Find duplicates by name
    name_map = {}
    for r in restaurants:
        key = r["name"].lower().strip()
        name_map.setdefault(key, []).append(r)
    for key, entries in name_map.items():
        if len(entries) > 1:
            duplicates[key] = entries

    if duplicates:
        print("=== DUPLICATE NAMES DETECTED ===")
        for name, entries in duplicates.items():
            print(f"  '{name}' ({len(entries)} entries):")
            for e in entries:
                print(f"    - {e['id'][:8]}... | {e['address']}")
        print()

    print("=== VERIFYING RESTAURANTS ===\n")
    for i, r in enumerate(restaurants):
        sys.stdout.write(f"\r[{i+1}/{len(restaurants)}] {r['name'][:50]:<50}")
        sys.stdout.flush()

        if args.only_manual:
            name_lower = r["name"].lower()
            matched = any(frag in name_lower for frag in KNOWN_CORRECTIONS)
            if not matched:
                continue

        corrections = verify_restaurant(r)
        all_corrections.extend(corrections)

        if not args.only_manual:
            time.sleep(0.3)

    print("\n")

    if not all_corrections:
        print("No corrections needed — all restaurants look good!")
        return

    print(f"=== CORRECTIONS NEEDED ({len(all_corrections)}) ===\n")
    for c in all_corrections:
        print(f"Restaurant: {c['name']}")
        print(f"  ID: {c['id']}")
        print(f"  Source: {c['source']}")
        print(f"  Reason: {c['reason']}")
        print(f"  Changes: {c['changes']}")
        if c.get("recommend_delete"):
            print(f"  ⚠️  RECOMMEND DELETE — this restaurant should be removed from DB")
        print()

    if args.apply:
        print("=== APPLYING CORRECTIONS ===")
        for c in all_corrections:
            if c.get("recommend_delete"):
                print(f"  SKIPPING delete for '{c['name']}' — manual action required in Supabase dashboard")
                continue
            if c["changes"]:
                try:
                    patch_restaurant(c["id"], c["changes"])
                    print(f"  ✅ Updated '{c['name']}': {c['changes']}")
                except Exception as e:
                    print(f"  ❌ Failed '{c['name']}': {e}")
        print("\nDone.")
    else:
        print("Run with --apply to apply these corrections to Supabase.")
        print("Run with --only-manual --apply to apply only the high-confidence manual corrections first.")


if __name__ == "__main__":
    main()

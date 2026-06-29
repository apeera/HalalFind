#!/usr/bin/env python3
"""
discover_zabihah.py — respectful, LEADS-ONLY scrape of public Zabihah Chicago listings.

Zabihah.com is the largest halal directory (no public API). This pulls its public
Chicago restaurant *facts* (name, address, cuisine) to use as LEADS for our own
independent re-verification — exactly the human-review-queue model the rest of the
discovery pipeline uses. It never publishes Zabihah's halal label as fact.

═══ LEGAL GUARDRAILS (researched 2026 — keep these intact) ═══
Facts (names/addresses) are not copyrightable (Feist v. Rural Telephone). Logged-out
public scraping is defensible (Meta v. Bright Data 2024, hiQ, Van Buren). To stay on
the right side, this scraper:
  • Fetches ONLY public pages (/halal-restaurants/…, /restaurants/…). NEVER /api/,
    /admin/, /auth/, /debug/ (robots.txt disallows them; hitting them risks CFAA).
  • Uses NO login / account (preserves the Bright Data logged-out shield).
  • Honors robots.txt Crawl-delay (site says 2s; we use 4s) — one-time, low load.
  • Extracts FACTS ONLY: name, address, cuisine. DISCARDS HalalRank scores, review
    text, photos, "will-return %" — those are Zabihah's copyrightable content.
  • Sets halal_status = unverified. WE re-verify before anything is published.
  • Sends an honest User-Agent.
PREFERRED PATH: email Zabihah for a data partnership/license first (their new owner
Fin.com is building a halal ecosystem). Use this scrape only as the fallback.
This is not legal advice; a short IP-attorney consult before a live run is prudent.

Usage:
    pip install requests
    python3 discover_zabihah.py --test          # fetch a few pages, validate parsing
    python3 discover_zabihah.py                 # full Chicago pull → review CSV
    python3 discover_zabihah.py --limit 30

Output: scripts/zabihah_discoveries.csv → review, then import_csv.py (after re-verify).
"""

import os
import re
import csv
import sys
import json
import time
import requests

BASE = "https://www.zabihah.com"
SITEMAP_INDEX = f"{BASE}/sitemap.xml"
DELAY = 4.0  # seconds between requests (robots.txt says 2; we're conservative)
HEADERS = {"User-Agent": "HalalFind-research/1.0 (halal app; contact apeera786@gmail.com)"}
DISALLOWED = ("/api/", "/admin/", "/auth/", "/debug/")
OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "zabihah_discoveries.csv")

# Chicago-area slug tokens — Zabihah restaurant URLs end in "...-<city>-<state>".
CHICAGO_TOKENS = [
    "chicago-il", "skokie-il", "niles-il", "lombard-il", "schaumburg-il",
    "bridgeview-il", "burbank-il", "elgin-il", "oak-park-il", "berwyn-il",
    "morton-grove-il", "hickory-hills-il", "palos-hills-il", "palos-park-il",
    "evanston-il", "naperville-il", "des-plaines-il", "cicero-il", "villa-park-il",
    "addison-il", "wheeling-il", "glendale-heights-il", "bloomingdale-il",
    "orland-park-il", "tinley-park-il", "bolingbrook-il", "aurora-il",
]

CSV_FIELDS = ["approved", "name", "address", "cuisine", "halal_status",
              "source", "source_url", "notes"]


def safe_get(url: str):
    """Fetch a public page with the crawl-delay. Refuses disallowed paths."""
    if any(d in url for d in DISALLOWED):
        return None
    time.sleep(DELAY)
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code == 200:
            return r.text
    except Exception as e:
        print(f"  fetch error {url}: {e}")
    return None


def get_chicago_restaurant_urls() -> list:
    """Enumerate Chicago-area /restaurants/ URLs from the public sitemaps."""
    print("Reading sitemap index...")
    idx = safe_get(SITEMAP_INDEX)
    if not idx:
        print("Could not read sitemap index.")
        return []
    sub_sitemaps = re.findall(r"<loc>([^<]+)</loc>", idx)
    print(f"  {len(sub_sitemaps)} sub-sitemaps")

    urls = set()
    for sm in sub_sitemaps:
        if any(d in sm for d in DISALLOWED):
            continue
        body = safe_get(sm)
        if not body:
            continue
        for loc in re.findall(r"<loc>([^<]+)</loc>", body):
            if "/restaurants/" in loc and any(tok in loc.lower() for tok in CHICAGO_TOKENS):
                urls.add(loc)
        print(f"  {os.path.basename(sm)}: running total {len(urls)} Chicago URLs")
    return sorted(urls)


def _rsc_blob(html: str) -> str:
    """Join Zabihah's Next.js RSC (__next_f) chunks into one decoded string."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, re.DOTALL)
    return "".join(chunks).encode().decode("unicode_escape", errors="ignore")


def _extract_jsonld(blob: str):
    """Pull the schema.org JSON-LD object (Restaurant facts) out of the blob via
    brace-matching. This is the structured, factual data — not their prose/scores."""
    i = blob.find('"@context"')
    if i < 0:
        return None
    start = blob.rfind("{", 0, i)
    if start < 0:
        return None
    depth = 0
    for j in range(start, len(blob)):
        if blob[j] == "{":
            depth += 1
        elif blob[j] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(blob[start:j + 1])
                except Exception:
                    return None
    return None


def parse_facts(html: str, url: str):
    """Extract FACTS ONLY (name, address, cuisine) from the page's embedded schema.org
    JSON-LD. Deliberately ignores HalalRank, reviews, photos — Zabihah's content."""
    ld = _extract_jsonld(_rsc_blob(html))
    if not ld or not ld.get("name"):
        return None

    # Address: schema.org PostalAddress dict → assemble; or plain string.
    addr = ld.get("address", "")
    if isinstance(addr, dict):
        parts = [addr.get("streetAddress", ""), addr.get("addressLocality", ""),
                 f'{addr.get("addressRegion", "")} {addr.get("postalCode", "")}'.strip()]
        address = ", ".join(p for p in parts if p)
    else:
        address = str(addr or "")

    cuisine = ld.get("servesCuisine", "")
    if isinstance(cuisine, list):
        cuisine = ", ".join(cuisine)

    return {
        "approved": "",
        "name": ld["name"].strip(),
        "address": address,
        "cuisine": str(cuisine),
        "halal_status": "unverified",   # WE re-verify — never copy their label
        "source": "zabihah",
        "source_url": url,
        "notes": "Lead from Zabihah public listing — re-verify halal before publish.",
    }


def main():
    test = "--test" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        try:
            limit = int(sys.argv[sys.argv.index("--limit") + 1])
        except (IndexError, ValueError):
            pass

    print("=== HalalFind — Zabihah Chicago (leads-only, facts-only) ===")
    print("Reminder: partnership/licensing outreach is the preferred path.\n")

    urls = get_chicago_restaurant_urls()
    if not urls:
        print("\nNo Chicago restaurant URLs found (site structure may have changed, or "
              "sitemaps don't expose individual restaurants). Consider partnership outreach.")
        return
    if test:
        urls = urls[:3]
    elif limit:
        urls = urls[:limit]
    print(f"\nFetching {len(urls)} restaurant pages (facts only, {DELAY}s delay)...\n")

    rows = []
    for i, url in enumerate(urls):
        html = safe_get(url)
        if not html:
            continue
        facts = parse_facts(html, url)
        if facts:
            print(f"  [{i+1}/{len(urls)}] {facts['name']} — {facts['address'][:40]}")
            rows.append(facts)
        else:
            print(f"  [{i+1}/{len(urls)}] (couldn't parse) {url}")

    if not rows:
        print("\nNo facts extracted. The __NEXT_DATA__ shape may have changed — "
              "share a sample page and I'll adjust the parser.")
        return

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nWrote {len(rows)} Chicago leads to {OUTPUT_FILE}")
    print("These are LEADS — re-verify halal (analyze_reviews / infer_chains / call), "
          "then import_csv.py the confirmed ones.")


if __name__ == "__main__":
    main()

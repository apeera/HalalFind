#!/usr/bin/env python3
"""
scrape_halal.py

Scrapes Yelp + restaurant websites to determine halal status.
Reuses the NLP engine from import_restaurants.py.

Usage:
    pip install "scrapling[fetchers]" && scrapling install
    python3 scrape_halal.py "Restaurant Name" "City, State"
    python3 scrape_halal.py --list restaurants.txt          # one name per line
    python3 scrape_halal.py --maps <google_maps_list_url>   # scrape a Maps list
    python3 scrape_halal.py --csv out.csv                   # save results to CSV
"""

import re
import sys
import csv
import time
import json
import argparse
from typing import Optional
from urllib.parse import quote_plus

# ── Reuse NLP engine from import_restaurants.py ──────────────────────────────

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
PARTIAL_HALAL_RE = re.compile(
    r"halal\s+(option|dish|item|meat|chicken|beef|lamb)"
    r"|some\s+(dishes?|items?|meats?)\s+(are\s+)?halal"
    r"|halal\s+(upon\s+)?request"
    r"|(chicken|beef|lamb|steak)\s+is\s+halal"
    r"|serves?\s+halal\s+(chicken|beef|meat)",
    re.I,
)
ALCOHOL_RE = re.compile(
    r"\b(beer|wine|cocktail|alcohol|spirits|bar|liquor|sake|whiskey|champagne)\b",
    re.I,
)
PORK_RE = re.compile(
    r"\b(pork|bacon|ham|prosciutto|pancetta|lard|pepperoni|sausage\s+pork)\b",
    re.I,
)

_SENTENCE_RE = re.compile(r'(?<=[.!?])\s+(?=[A-Z])')
_NEGATION_RE = re.compile(
    r"\b(not|never|cannot|can't|don't|doesn't|without|lacks?)\b", re.I
)
_BUT_RE = re.compile(r'\bbut\b', re.I)


def _sentence_has_keyword(sentence: str, pattern) -> bool:
    if not pattern.search(sentence):
        return False
    parts = _BUT_RE.split(sentence)
    if len(parts) > 1 and NOT_HALAL_STRONG_RE.search(" ".join(parts[1:])):
        return False
    for m in pattern.finditer(sentence):
        pre = sentence[max(0, m.start() - 80): m.start()]
        if not _NEGATION_RE.search(pre):
            return True
    return False


def analyze_text(text: str) -> dict:
    """Run full NLP analysis on scraped text. Returns verdict dict."""
    sentences = _SENTENCE_RE.split(text.strip()) or [text]
    strong = weak = partial = False
    alcohol = bool(ALCOHOL_RE.search(text))
    pork    = bool(PORK_RE.search(text))

    for sent in sentences:
        if not strong and _sentence_has_keyword(sent, HALAL_STRONG_RE):
            strong = True
        if not weak and _sentence_has_keyword(sent, HALAL_WEAK_RE):
            weak = True
        if not partial and PARTIAL_HALAL_RE.search(sent):
            partial = True

    fp_count  = len(FALSE_POSITIVE_RE.findall(text))
    fp_penalty = min(fp_count * 0.12, 0.40)

    # Pull evidence snippets
    evidence = []
    for pattern, label in [
        (HALAL_STRONG_RE, "strong_halal"),
        (HALAL_WEAK_RE,   "weak_halal"),
        (PARTIAL_HALAL_RE,"partial_halal"),
        (ALCOHOL_RE,      "alcohol"),
        (PORK_RE,         "pork"),
    ]:
        for m in list(pattern.finditer(text))[:3]:
            start = max(0, m.start() - 60)
            end   = min(len(text), m.end() + 60)
            snippet = "..." + text[start:end].replace("\n", " ").strip() + "..."
            evidence.append({"label": label, "snippet": snippet})

    # Determine status
    if strong and not alcohol and not pork:
        status, confidence = "fully_halal", max(0.2, 0.90 - fp_penalty)
        cert = "community_verified"
    elif strong and (alcohol or pork):
        status, confidence = "partial_halal", max(0.2, 0.75 - fp_penalty)
        cert = "community_verified"
    elif partial:
        status, confidence = "partial_halal", max(0.2, 0.70 - fp_penalty)
        cert = "community_verified"
    elif weak and not alcohol and not pork:
        status, confidence = "fully_halal", max(0.2, 0.65 - fp_penalty)
        cert = "community_verified"
    elif weak and (alcohol or pork):
        status, confidence = "partial_halal", max(0.2, 0.55 - fp_penalty)
        cert = "community_verified"
    else:
        status, confidence = "unverified", 0.3
        cert = None

    return {
        "halal_status":       status,
        "certification_type": cert,
        "confidence_score":   round(confidence, 2),
        "alcohol_served":     alcohol,
        "pork_detected":      pork,
        "strong_signal":      strong,
        "weak_signal":        weak,
        "partial_signal":     partial,
        "evidence":           evidence[:6],
    }


# ── Scrapling fetchers ────────────────────────────────────────────────────────

def get_playwright():
    try:
        from scrapling.fetchers import PlayWrightFetcher
        return PlayWrightFetcher(auto_match=False)
    except ImportError:
        print("Scrapling not installed. Run: pip install 'scrapling[fetchers]' && scrapling install")
        sys.exit(1)


def fetch_url(url: str, wait: int = 3, timeout: int = 15000) -> Optional[str]:
    """Fetch a URL using Playwright and return visible text content."""
    try:
        fetcher = get_playwright()
        page = fetcher.fetch(url, wait=wait, timeout=timeout)
        return page.get_all_text(ignore_tags=["script", "style", "nav", "footer"], separator=" ")
    except Exception as e:
        print(f"    Fetch error ({url[:60]}): {e}")
        return None


def name_to_yelp_slug(name: str, city: str = "chicago") -> str:
    """Convert restaurant name to likely Yelp slug."""
    slug = re.sub(r"[^\w\s-]", "", name.lower())
    slug = re.sub(r"[\s_]+", "-", slug.strip())
    city_slug = re.sub(r"[^\w]+", "-", city.lower().split(",")[0].strip())
    return f"{slug}-{city_slug}"


# ── DuckDuckGo search scraping ────────────────────────────────────────────────

def scrape_ddg(name: str, city: str = "Chicago, IL") -> dict:
    """
    Search DuckDuckGo for halal-related info about the restaurant.
    DDG doesn't block scrapers like Google/Yelp do.
    Also extracts the restaurant's own website URL for follow-up scraping.
    """
    result = {"text": "", "url": None, "website": None}
    all_text = ""

    queries = [
        f"{name} {city} halal",
        f'"{name}" Chicago halal review',
    ]

    for query in queries:
        url = f"https://duckduckgo.com/?q={quote_plus(query)}&ia=web"
        print(f"    DDG: {query[:65]}")
        text = fetch_url(url, wait=4) or ""
        if text and len(text) > 300:
            all_text += text + "\n"
            if not result["url"]:
                result["url"] = url
            # Extract restaurant website from first result
            if not result["website"]:
                # Look for non-yelp, non-google domain as likely restaurant site
                domains = re.findall(
                    r'https?://((?!www\.yelp|duckduckgo|google|tripadvisor|facebook|instagram)[^\s/]+\.[a-z]{2,})',
                    text
                )
                if domains:
                    result["website"] = f"https://{domains[0]}"
        time.sleep(1.5)

    if all_text:
        result["text"] = all_text
        print(f"    DDG: {len(all_text):,} chars | website hint: {result['website']}")
    else:
        print(f"    DDG: no content retrieved")

    return result


# ── Website scraping ──────────────────────────────────────────────────────────

def scrape_website(url: str) -> str:
    """Scrape a restaurant's own website."""
    if not url:
        return ""
    print(f"    Website: {url[:60]}")
    text = fetch_url(url)
    return text or ""


# ── Google Maps list scraping ─────────────────────────────────────────────────

def scrape_maps_list(maps_url: str) -> list[str]:
    """
    Try to extract restaurant names from a Google Maps saved list.
    Returns list of restaurant names (best-effort — JS-heavy page).
    """
    print(f"Scraping Google Maps list (requires browser rendering)...")
    text = fetch_url(maps_url, dynamic=True, wait=4.0)
    if not text:
        return []

    # Google Maps renders names in specific patterns
    # Look for lines that look like restaurant names (title case, not too long)
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    names = []
    for line in lines:
        # Filter: 3-60 chars, not a UI label, looks like a proper name
        if (3 < len(line) < 60
                and not line.lower().startswith(("search", "directions", "nearby", "save", "share", "more", "open", "closed", "rating", "review"))
                and re.search(r"[A-Z]", line)
                and not re.search(r"^\d+$", line)):
            names.append(line)
    return names[:50]  # cap at 50


# ── Main analysis per restaurant ──────────────────────────────────────────────

def analyze_restaurant(name: str, city: str = "Chicago, IL",
                        website: str = None) -> dict:
    """Full pipeline: scrape → NLP → verdict."""
    print(f"\n{'─'*55}")
    print(f"Analyzing: {name} ({city})")

    all_text = f"Restaurant name: {name}\n"

    # 1. DuckDuckGo search (primary — not blocked, rich snippets)
    ddg = scrape_ddg(name, city)
    if ddg["text"]:
        all_text += "\n[DDG]\n" + ddg["text"][:10000]
    time.sleep(1)

    # 2. Restaurant website — from hint or explicit param
    site = website or ddg.get("website")
    if site:
        web_text = scrape_website(site)
        if web_text:
            all_text += "\n[WEBSITE]\n" + web_text[:5000]
        time.sleep(1)

    # 3. NLP analysis
    verdict = analyze_text(all_text)
    verdict["name"]       = name
    verdict["city"]       = city
    verdict["source_url"] = ddg.get("url")

    # Human-readable summary
    status_emoji = {"fully_halal": "✅", "partial_halal": "🟡", "unverified": "⬜"}
    emoji = status_emoji.get(verdict["halal_status"], "❓")
    alcohol_flag = " 🍺" if verdict["alcohol_served"] else ""
    pork_flag    = " 🐷" if verdict["pork_detected"] else ""

    print(f"\n  Result: {emoji} {verdict['halal_status']} "
          f"(confidence: {verdict['confidence_score']:.0%}){alcohol_flag}{pork_flag}")
    if verdict["evidence"]:
        print("  Evidence:")
        for e in verdict["evidence"][:3]:
            print(f"    [{e['label']}] {e['snippet'][:100]}")

    return verdict


# ── Output helpers ────────────────────────────────────────────────────────────

def print_summary(results: list[dict]) -> None:
    print(f"\n{'═'*55}")
    print("SUMMARY")
    print(f"{'═'*55}")
    status_emoji = {"fully_halal": "✅", "partial_halal": "🟡", "unverified": "⬜"}
    for r in results:
        emoji   = status_emoji.get(r["halal_status"], "❓")
        alcohol = " 🍺 alcohol" if r["alcohol_served"] else ""
        pork    = " 🐷 pork"    if r["pork_detected"]  else ""
        print(f"  {emoji} {r['halal_status']:14s} {r['confidence_score']:.0%}  {r['name']}{alcohol}{pork}")


def save_csv(results: list[dict], path: str) -> None:
    fields = ["name", "city", "halal_status", "confidence_score",
              "alcohol_served", "pork_detected", "certification_type",
              "strong_signal", "weak_signal", "partial_signal", "source_url"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    print(f"\nResults saved to: {path}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Scrape + NLP halal detection")
    parser.add_argument("name",       nargs="?",       help="Restaurant name")
    parser.add_argument("city",       nargs="?",       default="Chicago, IL")
    parser.add_argument("--list",     metavar="FILE",  help="Text file, one restaurant name per line")
    parser.add_argument("--maps",     metavar="URL",   help="Google Maps saved list URL")
    parser.add_argument("--website",  metavar="URL",   help="Restaurant website URL")
    parser.add_argument("--csv",      metavar="FILE",  help="Save results to CSV")
    args = parser.parse_args()

    results = []

    if args.maps:
        print("Extracting restaurant names from Google Maps list...")
        names = scrape_maps_list(args.maps)
        if not names:
            print("Could not extract names from Maps list — try pasting them manually.")
            sys.exit(1)
        print(f"\nFound {len(names)} potential entries:")
        for i, n in enumerate(names, 1):
            print(f"  {i}. {n}")
        confirm = input("\nAnalyze all? [y/N] ").strip().lower()
        if confirm != "y":
            sys.exit(0)
        for name in names:
            results.append(analyze_restaurant(name, args.city or "Chicago, IL"))
            time.sleep(2)

    elif args.list:
        with open(args.list) as f:
            names = [l.strip() for l in f if l.strip() and not l.startswith("#")]
        print(f"Analyzing {len(names)} restaurants from {args.list}...\n")

        # Incremental CSV writer — open file once, write header, flush after each row
        csv_file = None
        csv_writer = None
        if args.csv:
            csv_fields = ["name", "city", "halal_status", "confidence_score",
                          "alcohol_served", "pork_detected", "certification_type",
                          "strong_signal", "weak_signal", "partial_signal", "source_url"]
            csv_file = open(args.csv, "w", newline="")
            csv_writer = csv.DictWriter(csv_file, fieldnames=csv_fields, extrasaction="ignore")
            csv_writer.writeheader()
            csv_file.flush()

        for i, name in enumerate(names, 1):
            print(f"\n[{i}/{len(names)}]", end="")
            r = analyze_restaurant(name, args.city or "Chicago, IL")
            results.append(r)
            if csv_writer:
                csv_writer.writerow(r)
                csv_file.flush()
            time.sleep(2)

        if csv_file:
            csv_file.close()
            args.csv = None  # skip save_csv at end since already written

    elif args.name:
        results.append(analyze_restaurant(args.name, args.city, args.website))

    else:
        parser.print_help()
        sys.exit(1)

    print_summary(results)

    if args.csv:
        save_csv(results, args.csv)

    # Also print import_csv-compatible output
    print(f"\n{'─'*55}")
    print("Copy-paste ready for template.csv:")
    print("name,address,halal_status,cuisine_type,halal_dishes,notes,phone,price_range")
    for r in results:
        if r["halal_status"] != "unverified":
            notes = f"Scraped from Yelp. Confidence: {r['confidence_score']:.0%}."
            if r["alcohol_served"]:
                notes += " Alcohol served."
            print(f'"{r["name"]}","Chicago IL",{r["halal_status"]},"","","{notes}",,')


if __name__ == "__main__":
    main()

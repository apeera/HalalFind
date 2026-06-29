#!/usr/bin/env python3
"""
discover_reddit.py

Searches Reddit's official API for halal restaurant mentions in Chicago.
Uses PRAW (official Reddit Python library). Extracts restaurant names + context
using keyword matching, outputs a CSV for human review before DB import.

This script does NOT auto-import — it produces a review CSV first.
You review it, then run import_csv.py to load approved entries.

Setup:
    1. Go to https://www.reddit.com/prefs/apps → Create App
       - Type: script
       - Redirect URI: http://localhost:8080
    2. Add to scripts/.env:
         REDDIT_CLIENT_ID=xxx
         REDDIT_CLIENT_SECRET=xxx
         REDDIT_USER_AGENT=HalalFind/1.0 by u/yourusername
    3. pip install praw python-dotenv
    4. python3 discover_reddit.py

Output: scripts/reddit_discoveries.csv — review before importing.
"""

import os
import re
import csv
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

REDDIT_CLIENT_ID = os.environ.get("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.environ.get("REDDIT_CLIENT_SECRET", "")
REDDIT_USER_AGENT = os.environ.get("REDDIT_USER_AGENT", "HalalFind/1.0")

# Subreddits to search
TARGET_SUBREDDITS = [
    "chicago",
    "ChicagoFood",
    "HalalFood",
    "islam",
    "muslimchi",        # Chicago Muslim community
    "AskChicago",
    "FoodChicago",
]

HALAL_KEYWORDS = [
    "halal", "zabiha", "zabihah", "زبيحة", "هلال",
    "halal certified", "halal only", "fully halal",
    "halal options", "halal menu", "halal meat",
]

CHICAGO_KEYWORDS = [
    "chicago", "chi-town", "loop", "river north", "wicker park",
    "lincoln park", "pilsen", "andersonville", "hyde park",
    "lakeview", "logan square", "bridgeview", "skokie", "evanston",
    "oak park", "naperville", "schaumburg", "lombard",
]

SEARCH_QUERIES = [
    "halal restaurant Chicago",
    "zabiha Chicago",
    "halal food Chicago",
    "halal options Chicago",
    "hidden halal Chicago",
    "halal steak Chicago",
    "halal pizza Chicago",
    "halal burger Chicago",
]

OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "reddit_discoveries.csv")


def is_chicago_relevant(text: str) -> bool:
    text_lower = text.lower()
    return any(kw in text_lower for kw in CHICAGO_KEYWORDS)


def has_halal_mention(text: str) -> bool:
    text_lower = text.lower()
    return any(kw in text_lower for kw in HALAL_KEYWORDS)


def extract_restaurant_candidates(text: str) -> list[str]:
    """
    Heuristic: look for capitalized phrases near halal keywords.
    Returns candidate restaurant name strings for human review.
    """
    candidates = []

    # Pattern: "at <Restaurant Name>" or "called <Restaurant Name>" or "try <Restaurant Name>"
    patterns = [
        r'\bat\s+([A-Z][A-Za-z\s&\'-]{2,40})',
        r'\bcalled\s+([A-Z][A-Za-z\s&\'-]{2,40})',
        r'\btry\s+([A-Z][A-Za-z\s&\'-]{2,40})',
        r'\bcheck out\s+([A-Z][A-Za-z\s&\'-]{2,40})',
        r'\brecommend\s+([A-Z][A-Za-z\s&\'-]{2,40})',
        r'\b([A-Z][A-Za-z\s&\'-]{2,40})\s+(?:is|has|serves?|offers?)\s+halal',
        r'\bhalal\s+(?:at|in|from)\s+([A-Z][A-Za-z\s&\'-]{2,40})',
    ]

    for pattern in patterns:
        matches = re.findall(pattern, text)
        for match in matches:
            cleaned = match.strip().rstrip(".,!?")
            if 3 < len(cleaned) < 50:
                candidates.append(cleaned)

    return list(set(candidates))


def search_reddit(praw_instance) -> list[dict]:
    results = []
    seen_ids = set()

    # Search across target subreddits
    for subreddit_name in TARGET_SUBREDDITS:
        try:
            subreddit = praw_instance.subreddit(subreddit_name)
            for query in SEARCH_QUERIES[:4]:  # Limit queries per subreddit
                try:
                    for post in subreddit.search(query, limit=25, sort="new", time_filter="month"):
                        if post.id in seen_ids:
                            continue
                        seen_ids.add(post.id)

                        full_text = f"{post.title} {post.selftext}"
                        if not has_halal_mention(full_text):
                            continue
                        if not is_chicago_relevant(full_text):
                            continue

                        candidates = extract_restaurant_candidates(full_text)
                        results.append({
                            "source": f"r/{subreddit_name}",
                            "post_title": post.title[:200],
                            "post_url": f"https://reddit.com{post.permalink}",
                            "candidates": " | ".join(candidates) if candidates else "",
                            "excerpt": full_text[:500].replace("\n", " "),
                            "score": post.score,
                            "date": datetime.fromtimestamp(post.created_utc).strftime("%Y-%m-%d"),
                            "approved": "",   # human fills in: yes/no
                            "name": "",       # human fills in: confirmed restaurant name
                            "address": "",    # human fills in
                            "halal_status": "",  # human fills in: fully_halal / partial_halal
                            "notes": "",
                        })
                except Exception as e:
                    print(f"  Search error in r/{subreddit_name}: {e}")
        except Exception as e:
            print(f"  Could not access r/{subreddit_name}: {e}")

    return results


def write_csv(results: list[dict]) -> None:
    if not results:
        print("No results to write.")
        return

    fieldnames = [
        "approved", "name", "address", "halal_status",
        "candidates", "source", "post_title", "post_url",
        "excerpt", "score", "date", "notes",
    ]

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    print(f"\nWrote {len(results)} posts to {OUTPUT_FILE}")
    print("Next steps:")
    print("  1. Open the CSV and review each row")
    print("  2. Set 'approved' to 'yes' for real restaurant discoveries")
    print("  3. Fill in 'name', 'address', 'halal_status' for approved rows")
    print("  4. Run: python3 import_csv.py reddit_discoveries.csv")


def main():
    if not REDDIT_CLIENT_ID or not REDDIT_CLIENT_SECRET:
        print("Reddit API credentials not set.")
        print("\nSetup:")
        print("  1. Go to https://www.reddit.com/prefs/apps")
        print("  2. Create app (type: script, redirect: http://localhost:8080)")
        print("  3. Add to scripts/.env:")
        print("       REDDIT_CLIENT_ID=xxx")
        print("       REDDIT_CLIENT_SECRET=xxx")
        print("       REDDIT_USER_AGENT=HalalFind/1.0 by u/yourusername")
        return

    try:
        import praw
    except ImportError:
        print("Install praw: pip install praw python-dotenv")
        return

    print("=== HalalFind — Reddit Discovery ===\n")
    print("Searching Reddit for Chicago halal restaurant mentions...")
    print(f"Subreddits: {', '.join(TARGET_SUBREDDITS)}\n")

    reddit = praw.Reddit(
        client_id=REDDIT_CLIENT_ID,
        client_secret=REDDIT_CLIENT_SECRET,
        user_agent=REDDIT_USER_AGENT,
    )

    results = search_reddit(reddit)
    print(f"\nFound {len(results)} relevant posts with halal + Chicago mentions")
    write_csv(results)


if __name__ == "__main__":
    main()

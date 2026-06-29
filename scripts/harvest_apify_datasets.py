#!/usr/bin/env python3
"""
harvest_apify_datasets.py — recover posts already scraped by Apify and process them
WITHOUT re-scraping.

When a --deep crawl is interrupted, the Apify runs that already SUCCEEDED still have
their scraped posts stored in datasets (we paid for those). This pulls those datasets
straight from Apify (cheap dataset-read fee only, NO new scrape cost) and runs them
through the SAME pipeline as discover_social.py: date filter → dedup → name
extraction → halal signal → review CSV.

Usage:
    python3 harvest_apify_datasets.py                 # harvest recent succeeded runs, 730-day filter
    python3 harvest_apify_datasets.py --since-days 730 --max-runs 30
"""
from __future__ import annotations
import os, sys, requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import discover_social as d   # reuse mappers, filter, process_post, dedup, CSV append

TOKEN = os.environ["APIFY_TOKEN"]


def list_succeeded_runs(max_runs: int) -> list:
    r = requests.get(f"https://api.apify.com/v2/actor-runs",
                     params={"token": TOKEN, "limit": max_runs, "desc": "true"}, timeout=30)
    r.raise_for_status()
    return [x for x in r.json()["data"]["items"]
            if x.get("status") == "SUCCEEDED" and x.get("defaultDatasetId")]


def fetch_dataset(ds_id: str) -> list:
    items, offset = [], 0
    while True:
        r = requests.get(f"https://api.apify.com/v2/datasets/{ds_id}/items",
                         params={"token": TOKEN, "limit": 1000, "offset": offset, "clean": "true"},
                         timeout=60)
        r.raise_for_status()
        batch = r.json()
        items += batch
        if len(batch) < 1000:
            break
        offset += 1000
    return items


def to_post(item: dict) -> dict:
    # detect platform by signature fields, then reuse discover_social's mappers
    if item.get("webVideoUrl") or "diggCount" in item or "playCount" in item:
        return d._tiktok_item_to_post(item)
    return d._ig_item_to_post(item)


def main():
    since_days = 730
    if "--since-days" in sys.argv:
        try: since_days = int(sys.argv[sys.argv.index("--since-days") + 1])
        except (IndexError, ValueError): pass
    max_runs = 40
    if "--max-runs" in sys.argv:
        try: max_runs = int(sys.argv[sys.argv.index("--max-runs") + 1])
        except (IndexError, ValueError): pass

    runs = list_succeeded_runs(max_runs)
    print(f"Found {len(runs)} succeeded Apify runs with datasets. Harvesting...")

    raw = []
    for run in runs:
        try:
            items = fetch_dataset(run["defaultDatasetId"])
            raw += items
            print(f"  run {run['id'][:12]}: {len(items)} items")
        except Exception as e:
            print(f"  run {run['id'][:12]}: fetch failed — {str(e)[:80]}")

    posts = [to_post(it) for it in raw if isinstance(it, dict)]
    print(f"\nMapped {len(posts)} posts from {len(raw)} raw items.")

    kept = d.filter_since(posts, since_days)
    print(f"Date filter: {len(posts)} → {len(kept)} within {since_days} days.")
    posts = kept

    # same processing loop as discover_social.main(), text-only (no audio/verify)
    seen = d.load_seen_urls()
    d.ensure_csv_header()
    use_llm = bool(d.ANTHROPIC_API_KEY or d.OPENAI_API_KEY or d.GEMINI_API_KEY)
    new_rows, skipped = [], 0
    for i, post in enumerate(posts):
        if not any([post.get("caption"), post.get("comments"), post.get("title"), post.get("url")]):
            continue
        url = post.get("url", "")
        if url and url in seen:
            skipped += 1
            continue
        result = d.process_post(post, use_llm, audio=False, verify=False)
        if url:
            d.mark_seen(url); seen.add(url)
        if result:
            print(f"  [{i+1}/{len(posts)}] {result['name'] or '???'} → {result['flag']} (conf {result['confidence']})")
            d.append_csv_row(result)
            new_rows.append(result)

    print(f"\nSkipped {skipped} already-seen. Appended {len(new_rows)} NEW leads.")
    from collections import Counter
    print("by flag:", dict(Counter(r["flag"] for r in new_rows)))
    recheck = [r for r in new_rows if r["flag"] == "recheck_was_not_halal"]
    if recheck:
        print("⚠️  RE-CHECK (was logged not-halal, resurfaced):")
        for r in recheck: print("   -", r["name"])
    if d.USAGE:
        total, ws, per_model = d.cost_summary()
        print(f"\nClaude cost: ${total:.3f} ({ws} web searches). Apify: ~$0 (dataset reads only).")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
discover_social.py

Discovers "hidden halal" restaurant leads from TikTok + Instagram by scanning
Chicago-halal hashtags, then extracts the restaurant name from the caption,
hashtags, and comments and resolves it to a real place via Google Places.

DESIGN PRINCIPLES (read before editing):
  1. PUBLIC, LOGGED-OUT DATA ONLY. Uses Apify actors which scrape only public
     posts without logging in. Never use credentials or fake accounts — that's
     the line that turns legal scraping (Meta v. Bright Data precedent) into a
     CFAA/contract problem.
  2. STORE THE RESTAURANT, DISCARD THE PERSON. We extract the restaurant fact
     and keep only a source URL for verification. We do NOT warehouse usernames,
     bios, faces, or follower data — that's what creates CCPA/GDPR liability.
  3. HUMAN REVIEW, NEVER AUTO-PUBLISH. A confidently-wrong "halal" label is worse
     than no label. Everything lands in a review CSV. High-confidence rows are
     pre-filled; anything ambiguous is flagged needs_manual_review / needs_call.

Pipeline per post:
  caption + hashtags + comments  →  name extraction (regex, optional LLM)
  →  Google Places Text Search resolution  →  confidence score  →  review CSV

Setup:
    1. Apify account → https://console.apify.com/  →  copy API token
    2. Add to scripts/.env:
         APIFY_TOKEN=apify_api_xxx
       (reuses existing GOOGLE_PLACES_API_KEY for resolution + ANTHROPIC_API_KEY for
        LLM name extraction)
    3. pip install requests python-dotenv
    4. (Optional, for AUDIO fallback on hard posts):
         pip install yt-dlp openai-whisper
         brew install ffmpeg
       First audio run downloads the Whisper model (~once). Set WHISPER_MODEL=base
       in .env for faster/lower-accuracy, or 'medium' for higher accuracy.
    5. python3 discover_social.py                 # both platforms, default tags, audio ON
       python3 discover_social.py --tiktok-only
       python3 discover_social.py --no-audio      # text only (faster, cheaper)
       python3 discover_social.py --limit 50
       python3 discover_social.py --tiktok-only --no-accounts --no-broad \
           --hashtags chicagozabiha,chicagofood   # re-run ONE chunk that timed out
       python3 discover_social.py                 # after a BUDGET STOP: resumes the saved
                                                  # unprocessed posts, no new scrape
       python3 discover_social.py --fresh         # discard saved posts, scrape anew

Recurring use: dedups against social_seen.txt, so scheduled re-runs only surface
NEW posts. Cron example (daily 9am):
    0 9 * * * cd /path/to/scripts && python3 discover_social.py

ESCALATION LADDER per reel:
  1. INGEST the reel — caption + location tag + hashtags + comments, PLUS the video
     itself: on-screen text via Claude vision (read_video_onscreen — catches "HALAL"
     overlays creators burn into the video) + spoken audio via local Whisper. Extract
     restaurant name + halal claim from everything. (Real case: Pochos' halal status
     was ONLY in the on-screen text — caption said nothing, audio was music.)
  2. If still unclear (place or halal): WEB-VERIFY via Claude web search (--verify).
  3. If still unclear: flag needs_call → manual call now, AI-call pipeline later.
Downloaded audio/frames are deleted right after — only the derived restaurant fact is kept.

Output: scripts/social_discoveries.csv (appended)
  - Review it. needs_manual_review / needs_call rows: you confirm (or call).
  - For approved rows, feed into import_csv.py.
"""

from __future__ import annotations
import os
import re
import csv
import sys
import json
import time
import requests
from dotenv import load_dotenv
import budget   # shared spend ledger + hard cap (see budget.py)

load_dotenv()

APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
GOOGLE_API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "social_discoveries.csv")
# Checkpoint of post URLs already processed, so scheduled re-runs only surface new finds.
SEEN_FILE = os.path.join(os.path.dirname(__file__), "social_seen.txt")
# Scraped-but-unprocessed posts survive a budget stop here, so the next run
# processes them WITHOUT paying Apify to scrape the same posts again
# (2026-10-12: a $15-capped run scraped 329 posts for ~$11 of Apify and
# processed 66 before the cap; the other 263 would have cost a second scrape).
PENDING_FILE = os.path.join(os.path.dirname(__file__), "social_posts_pending.jsonl")
# Places previously confirmed NOT halal. When discovery resurfaces one, we DON'T drop
# it — we flag it for re-check, because the status may have changed (new ownership,
# new supplier, etc.). The bb.q Chicken Lincoln Park case.
KNOWN_NOT_HALAL_FILE = os.path.join(os.path.dirname(__file__), "known_not_halal.csv")

CSV_FIELDS = [
    "flag", "approved", "name", "address", "halal_status", "confidence",
    "name_candidates", "halal_signal", "platform", "source_url",
    "caption_excerpt", "place_id", "latitude", "longitude", "used_audio", "used_video",
    "web_verified", "verify_sources", "notes",
]


def load_seen_urls() -> set:
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            return {ln.strip() for ln in f if ln.strip()}
    return set()


def mark_seen(url: str):
    with open(SEEN_FILE, "a") as f:
        f.write(f"{url}\n")


def save_pending(posts: list) -> None:
    """Atomically write the posts still to be processed (empty list = remove file)."""
    if not posts:
        if os.path.exists(PENDING_FILE):
            os.remove(PENDING_FILE)
        return
    tmp = PENDING_FILE + ".tmp"
    with open(tmp, "w") as f:
        for post in posts:
            f.write(json.dumps(post, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, PENDING_FILE)


def load_pending() -> list:
    if not os.path.exists(PENDING_FILE):
        return []
    posts = []
    with open(PENDING_FILE) as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                posts.append(json.loads(ln))
            except json.JSONDecodeError:
                continue   # a torn line from a crash mid-write: drop it, keep the rest
    return posts


def _norm_name(n: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (n or "").lower())


def load_known_not_halal() -> set:
    """Normalized names previously confirmed NOT halal → flag for re-check, not drop."""
    out = set()
    if os.path.exists(KNOWN_NOT_HALAL_FILE):
        import csv as _csv
        with open(KNOWN_NOT_HALAL_FILE) as f:
            for row in _csv.DictReader(f):
                if row.get("name"):
                    out.add(_norm_name(row["name"]))
    return out


KNOWN_NOT_HALAL = load_known_not_halal()
# Substring matching only for keys long enough to be distinctive. Short names like
# "Aba" (→ "aba") are substrings of unrelated names ("noonokabab…") and produced
# false recheck_was_not_halal flags; exact matches always count.
_MIN_SUBSTRING_KEY = 8


def is_known_not_halal(norm_name: str) -> bool:
    for k in KNOWN_NOT_HALAL:
        if not k:
            continue
        if k == norm_name:
            return True
        if len(k) >= _MIN_SUBSTRING_KEY and k in norm_name:
            return True
        if len(norm_name) >= _MIN_SUBSTRING_KEY and norm_name in k:
            return True
        # Short key: only a prefix counts ("aba" ~ "abarestaurant", not "noonokabab").
        if len(k) < _MIN_SUBSTRING_KEY and norm_name.startswith(k):
            return True
    return False


def ensure_csv_header():
    """Create the CSV with the current header. If an existing file has a STALE header
    (schema drifted — e.g. new columns added), migrate it in place so columns never
    misalign. Old rows are padded to the new schema; the pre-migration file is kept
    as a .bak."""
    if not os.path.exists(OUTPUT_FILE) or os.path.getsize(OUTPUT_FILE) == 0:
        with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()
        return
    with open(OUTPUT_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows:
        return
    header = rows[0]
    if header == CSV_FIELDS:
        return  # already current
    # migrate: keep .bak, rewrite with new header, realigning each data row
    os.replace(OUTPUT_FILE, OUTPUT_FILE + ".bak")
    # Rows may be a MIX of schemas (old short rows + newer long rows appended under a
    # stale header). Map each by its own length: full-length rows were written in
    # CSV_FIELDS order; others use the old header.
    migrated = []
    for r in rows[1:]:
        if len(r) == len(CSV_FIELDS):
            old = dict(zip(CSV_FIELDS, r))
        else:
            old = dict(zip(header, r))
        migrated.append({fld: old.get(fld, "") for fld in CSV_FIELDS})
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(migrated)
    print(f"  (migrated CSV to current schema; backup at {os.path.basename(OUTPUT_FILE)}.bak)")


def append_csv_row(row: dict):
    with open(OUTPUT_FILE, "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)
        f.flush()


# ── Cost tracking (real billed Claude usage) ─────────────────────────────────
HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
PRICES = {  # per-million-token USD
    HAIKU:  {"in": 0.10, "out": 0.50},
    SONNET: {"in": 2.0, "out": 10.0},
}
WEB_SEARCH_USD = 0.01
USAGE = []  # (model, usage_dict, web_searches)


def record_usage(model, data):
    u = (data or {}).get("usage", {}) or {}
    ws = u.get("server_tool_use", {}).get("web_search_requests", 0)
    USAGE.append((model, u, ws))
    budget.charge_claude(model, data, "discover_social")   # shared cap ledger (never raises)


def cost_summary():
    tot, ws_tot = 0.0, 0
    per_model = {}
    for model, u, ws in USAGE:
        p = PRICES.get(model)
        if not p:
            continue
        c = (u.get("input_tokens", 0) * p["in"] + u.get("output_tokens", 0) * p["out"]) / 1e6
        c += ws * WEB_SEARCH_USD
        tot += c
        ws_tot += ws
        m = per_model.setdefault(model, {"cost": 0.0, "calls": 0})
        m["cost"] += c
        m["calls"] += 1
    return tot, ws_tot, per_model

# Chicago-halal-targeted hashtags. Narrow targeting is deliberate: it fixes the
# city (no geolocation guessing) and raises the usable-lead rate ~3-4x vs a
# general food firehose. The general food tags (#chicagofood, #chicagoeats) are
# noisier but catch HIDDEN halal — spots that never tag themselves #halal.
TIKTOK_HASHTAGS = [
    "chicagohalal", "halalchicago", "chicagohalalfood",
    "halalfoodchicago", "chicagohalalfoods", "chicagohalaleats",
    "chicagozabiha", "chicagozabihahalal",
    "chicagofoodie", "chicagoeats", "chicagofood", "chicagofoods",
    "chicagofoodies", "chicagorestaurants", "halalfood",
]
INSTAGRAM_HASHTAGS = [
    "chicagohalal", "halalchicago", "chicagohalalfood",
    "halalfoodchicago", "chicagohalalfoodie", "chicagohalalfoods",
    "chicagohalaleats", "chicagozabiha", "chicagozabihahalal",
    "chicagofoodie", "chicagoeats", "chicagofood",
    "chicagofoodies", "chicagorestaurants", "halalfood",
]

# Broad-tag scan with an AND filter: pull the (huge) #halal feed but KEEP ONLY
# posts that ALSO carry a Chicago tag. Catches reels tagged "#halal #chicago"
# that never use a combined #chicagohalal tag — a real hidden-halal blind spot.
BROAD_AND_HASHTAGS = ["halal", "halalfoodie", "zabihahalal"]
CHICAGO_TAG_TOKENS = {
    "chicago", "chicagofood", "chicagofoods", "chicagoeats", "chicagofoodie",
    "chicagofoodies", "chicagohalal", "chicagorestaurants", "chitown",
    "chicagoland", "windycity", "312", "773", "chicagogram", "chicagoil",
}

# Creator accounts to ALWAYS pull recent posts from, IN ADDITION to the hashtag
# flow above (their reels often skip halal hashtags but are reliably Chicago-halal).
# Same dedup + same verification pipeline — adding an account never narrows the
# scrape, it only widens it.
TIKTOK_ACCOUNTS = [
    "chicagohalalfoods", "chicagohalaleatz", "halalfoodinchicago",
]
INSTAGRAM_ACCOUNTS = [
    "halalfoodinchicago", "halalfoodchi", "chicagohalalfoods",
    "chicagohalaleats", "simratheexplorer", "jamila.eats",
    "browngirlsate", "chi.spotlight", "ibby.reviews", "explorewindycity_",
]

# Facebook public search terms (FB has no real public hashtag browse, so we search
# keyword phrases over public posts/reels). More limited than TikTok/IG.
FACEBOOK_QUERIES = [
    "halal Chicago", "halal food Chicago", "halal restaurant Chicago",
    "Chicago halal reel",
]

# Apify actors (public, logged-out scrapers).
TIKTOK_ACTOR = "clockworks/tiktok-scraper"
INSTAGRAM_ACTOR = "apify/instagram-hashtag-scraper"
INSTAGRAM_PROFILE_ACTOR = "apify/instagram-scraper"   # pulls a profile's recent posts
FACEBOOK_ACTOR = "apify/facebook-posts-search-scraper"

# Bias the Chicago area for Places resolution.
CHICAGO_BIAS = "Chicago, Illinois"

HALAL_KEYWORDS = ["halal", "zabiha", "zabihah", "حلال", "هلال"]
NEGATION_NEAR_HALAL = ["not halal", "isn't halal", "non-halal", "not zabiha"]

# Words that look capitalized but are never restaurant names — extraction noise.
NAME_STOPWORDS = {
    "Chicago", "Halal", "Muslim", "Ramadan", "Eid", "The", "This", "That",
    "Best", "Amazing", "Insane", "Crazy", "Today", "Check", "Try", "Get",
    "Food", "Foodie", "Eats", "Spot", "Place", "Restaurant", "Lunch", "Dinner",
    "Illinois", "Downtown", "Suburb", "West", "North", "South", "East", "Side",
}


# ─────────────────────────────────────────────────────────────────────────────
# Apify scraping (public, logged-out)
# ─────────────────────────────────────────────────────────────────────────────

def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def active_tags(all_tags: list, general_per_run: int = 3) -> list:
    """Budget shaping for the free Apify tier ($5/mo): the Chicago-halal-specific
    tags always run; the noisy general-food tags rotate a few per run,
    deterministically by calendar month, so the whole general set is covered
    every couple of months without ever paying for all of it at once."""
    targeted = [t for t in all_tags if "chicago" in t and ("halal" in t or "zabiha" in t)]
    general = [t for t in all_tags if t not in targeted]
    if not general:
        return targeted
    import datetime as _dt
    start = (_dt.date.today().month * general_per_run) % len(general)
    rotation = [general[(start + i) % len(general)] for i in range(min(general_per_run, len(general)))]
    return targeted + rotation


def run_apify_actor(actor_id: str, run_input: dict) -> list:
    """Run an Apify actor synchronously and return its dataset items.
    Budgeted: reserves an estimated run cost first (raises budget.BudgetExceeded when the
    shared cap is hit — callers let it propagate so the run stops cleanly), then charges
    the estimate. refresh_data.py reconciles the estimate against Apify's real usage."""
    budget.reserve("apify", budget.PRICES["apify_actor_run"])
    url = f"https://api.apify.com/v2/acts/{actor_id.replace('/', '~')}/run-sync-get-dataset-items"
    headers = {"Authorization": f"Bearer {APIFY_TOKEN}", "Content-Type": "application/json"}
    r = requests.post(url, headers=headers, json=run_input, timeout=300)
    budget.charge("apify", budget.PRICES["apify_actor_run"], actor_id, enforce=False)
    r.raise_for_status()
    return r.json()


def _tiktok_item_to_post(it: dict) -> dict:
    # NOTE: do NOT use the TikTok music/song name as a title — it's noise
    # ("original sound", "Bad Bunny..."), not the restaurant. TikTok rarely has
    # a usable location tag; the name lives in the description, comments, or audio.
    return {
        "platform": "tiktok",
        "caption": it.get("text", "") or "",          # the video description
        "title": "",
        "hashtags": [h.get("name", "") for h in it.get("hashtags", []) if isinstance(h, dict)],
        "comments": [c.get("text", "") for c in (it.get("comments", []) or []) if isinstance(c, dict)],
        "url": it.get("webVideoUrl", "") or it.get("url", ""),
        "likes": it.get("diggCount", 0),
        "ts": it.get("createTimeISO") or it.get("createTime") or "",
    }


def _ig_item_to_post(it: dict) -> dict:
    caption = it.get("caption", "") or ""
    # IG carousels/reels expose the location tag too — useful for resolution.
    loc = it.get("locationName", "") or (it.get("location", {}) or {}).get("name", "")
    return {
        "platform": "instagram",
        "caption": caption,
        "title": loc,                       # IG location tag, if the poster set one
        "hashtags": it.get("hashtags", []) or re.findall(r"#(\w+)", caption),
        "comments": [c.get("text", "") for c in (it.get("latestComments", []) or []) if isinstance(c, dict)],
        "url": it.get("url", "") or it.get("postUrl", ""),
        "likes": it.get("likesCount", 0),
        "ts": it.get("timestamp") or it.get("takenAtTimestamp") or "",
    }


def _has_chicago_tag(post: dict) -> bool:
    """True if the post carries any Chicago hashtag (case-insensitive)."""
    tags = {str(t).lower().lstrip("#") for t in (post.get("hashtags") or [])}
    return bool(tags & CHICAGO_TAG_TOKENS)


def _post_epoch(ts) -> float | None:
    """Best-effort parse of a post timestamp (ISO string or unix epoch) → seconds."""
    if ts in (None, ""):
        return None
    if isinstance(ts, (int, float)):
        return float(ts)
    s = str(ts).strip()
    if s.isdigit():
        return float(s)
    try:
        import datetime
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def filter_since(posts: list, since_days: int) -> list:
    """Keep posts newer than `since_days`. Posts with no parseable date are KEPT."""
    import datetime
    cutoff = datetime.datetime.now().timestamp() - since_days * 86400
    out = []
    for p in posts:
        e = _post_epoch(p.get("ts"))
        if e is None or e >= cutoff:
            out.append(p)
    return out


def scrape_tiktok(hashtags: list, per_tag: int) -> list[dict]:
    print(f"  TikTok: scanning {len(hashtags)} hashtags (videos + descriptions + comments)...")
    # Small chunks, not one mega-run: a single 15-tag run once outlived the 300s
    # client timeout, kept running server-side, and billed the whole month's
    # Apify allowance ($5.86) for zero returned items (2026-09-08). Chunks of 3
    # finish inside the timeout and re-check the budget gate between calls.
    posts = []
    for chunk in _chunks(hashtags, 3):
        try:
            items = run_apify_actor(TIKTOK_ACTOR, {
                "hashtags": chunk,
                "resultsPerPage": per_tag,
                "shouldDownloadVideos": False,
                "shouldDownloadCovers": False,
                # Pull the text-bearing fields: description and comments.
                "shouldDownloadComments": True,
                "commentsPerPost": 15,
            })
        except budget.BudgetExceeded:
            raise                  # a budget stop is not a scrape failure — let main() handle it
        except Exception as e:
            print(f"  TikTok chunk {'/'.join(chunk)} failed: {e}")
            continue
        posts += [_tiktok_item_to_post(it) for it in items]
    return posts


def scrape_tiktok_accounts(accounts: list, per_account: int) -> list[dict]:
    """Pull recent posts from specific TikTok creators (in ADDITION to hashtags)."""
    if not accounts:
        return []
    print(f"  TikTok: pulling recent posts from {len(accounts)} creator accounts...")
    try:
        items = run_apify_actor(TIKTOK_ACTOR, {
            "profiles": accounts,
            "resultsPerPage": per_account,
            "shouldDownloadVideos": False,
            "shouldDownloadCovers": False,
            "shouldDownloadComments": True,
            "commentsPerPost": 30,
        })
    except budget.BudgetExceeded:
        raise
    except Exception as e:
        print(f"  TikTok account scrape failed: {e}")
        return []
    return [_tiktok_item_to_post(it) for it in items]


def scrape_instagram(hashtags: list, per_tag: int) -> list[dict]:
    print(f"  Instagram: scanning {len(hashtags)} hashtags...")
    posts = []
    for tag in hashtags:
        try:
            # resultsType=posts pulls both feed posts AND reels for the hashtag,
            # each with caption, hashtags, and top comments.
            items = run_apify_actor(INSTAGRAM_ACTOR, {
                "hashtags": [tag],
                "resultsLimit": per_tag,
                "resultsType": "posts",
                "addParentData": True,
            })
        except budget.BudgetExceeded:
            raise
        except Exception as e:
            print(f"  Instagram '{tag}' failed: {e}")
            continue
        posts += [_ig_item_to_post(it) for it in items]
        time.sleep(1)
    return posts


def scrape_instagram_accounts(accounts: list, per_account: int) -> list[dict]:
    """Pull recent posts from specific IG creators (in ADDITION to hashtags)."""
    if not accounts:
        return []
    print(f"  Instagram: pulling recent posts from {len(accounts)} creator accounts...")
    posts = []
    for user in accounts:
        try:
            items = run_apify_actor(INSTAGRAM_PROFILE_ACTOR, {
                "directUrls": [f"https://www.instagram.com/{user}/"],
                "resultsType": "posts",
                "resultsLimit": per_account,
                "addParentData": True,
            })
        except budget.BudgetExceeded:
            raise
        except Exception as e:
            print(f"  Instagram account '{user}' failed: {e}")
            continue
        posts += [_ig_item_to_post(it) for it in items]
        time.sleep(1)
    return posts


def scrape_broad_and(platform: str, per_tag: int) -> list[dict]:
    """Scan broad #halal-style tags, KEEP only posts that ALSO carry a Chicago
    tag. Surfaces hidden halal reels that use '#halal #chicago' separately and so
    never appear under a combined #chicagohalal tag."""
    print(f"  {platform}: broad #halal scan, filtering to Chicago-tagged only...")
    if platform == "tiktok":
        raw = scrape_tiktok(BROAD_AND_HASHTAGS, per_tag)
    else:
        raw = scrape_instagram(BROAD_AND_HASHTAGS, per_tag)
    kept = [p for p in raw if _has_chicago_tag(p)]
    print(f"    broad scan: {len(raw)} pulled → {len(kept)} also tagged Chicago")
    return kept


def scrape_facebook(queries: list, per_query: int) -> list[dict]:
    """Public Facebook posts/reels via keyword search (no login). More limited than
    TikTok/IG — FB has weak public discovery — but catches FB-native food reels."""
    print(f"  Facebook: searching {len(queries)} queries (public posts/reels)...")
    posts = []
    for q in queries:
        try:
            items = run_apify_actor(FACEBOOK_ACTOR, {
                "query": q,
                "maxPosts": per_query,
                "recentPosts": True,
            })
        except budget.BudgetExceeded:
            raise
        except Exception as e:
            print(f"  Facebook '{q}' failed: {e}")
            continue
        for it in items:
            text = it.get("text", "") or it.get("message", "") or ""
            posts.append({
                "platform": "facebook",
                "caption": text,
                "title": it.get("pageName", "") or it.get("placeName", ""),
                "hashtags": re.findall(r"#(\w+)", text),
                "comments": [c.get("text", "") for c in (it.get("comments", []) or []) if isinstance(c, dict)],
                "url": it.get("url", "") or it.get("postUrl", "") or it.get("topLevelUrl", ""),
                "likes": it.get("likes", 0) or 0,
            })
        time.sleep(1)
    return posts


# ─────────────────────────────────────────────────────────────────────────────
# Halal signal + restaurant name extraction
# ─────────────────────────────────────────────────────────────────────────────

def halal_signal(text: str) -> str:
    """Returns 'fully_halal' | 'partial_halal' | 'mentioned' | 'none'."""
    t = text.lower()
    if any(neg in t for neg in NEGATION_NEAR_HALAL):
        return "none"
    if not any(kw in t for kw in HALAL_KEYWORDS):
        return "none"
    if "zabiha" in t or "zabihah" in t or "100% halal" in t or "fully halal" in t:
        return "fully_halal"
    if "halal option" in t or "halal menu" in t or "has halal" in t or "serves halal" in t:
        return "partial_halal"
    return "mentioned"


def is_city_only(s: str) -> bool:
    """True if a location tag is just a city/region, not a specific venue."""
    s2 = s.strip()
    if re.match(r"^[A-Za-z .'\-]+,\s*(Illinois|IL|Indiana|IN|Wisconsin|WI)$", s2, re.I):
        return True
    cities = {
        "chicago", "skokie", "lombard", "niles", "schaumburg", "bridgeview", "burbank",
        "evanston", "naperville", "oak park", "berwyn", "elgin", "kempton", "morton grove",
        "hickory hills", "palos hills", "palos park", "des plaines", "cicero", "illinois",
    }
    return s2.lower() in cities


def extract_name_regex(post: dict) -> list[str]:
    """Heuristic name candidates from location tag + caption + comments. Cheap first pass."""
    text = post["caption"] + " " + " ".join(post.get("comments", []))
    candidates = []

    # An IG location tag (post['title']) is the single best signal — it's literally
    # the place the poster tagged. Put it first, unless it's just a city/region.
    loc_tag = (post.get("title") or "").strip()
    if (loc_tag and loc_tag.split() and loc_tag.split()[0] not in NAME_STOPWORDS
            and not is_city_only(loc_tag)):
        candidates.append(loc_tag)

    # @mentions in captions are very often the restaurant's own handle.
    for handle in re.findall(r"@([A-Za-z0-9_.]{3,30})", text):
        cleaned = handle.replace("_", " ").replace(".", " ").strip().title()
        if cleaned.split()[0] not in NAME_STOPWORDS:
            candidates.append(cleaned)

    patterns = [
        r"\bat\s+([A-Z][A-Za-z0-9\s&'-]{2,40})",
        r"\bcalled\s+([A-Z][A-Za-z0-9\s&'-]{2,40})",
        r"\b(?:try|visit|check out)\s+([A-Z][A-Za-z0-9\s&'-]{2,40})",
        r"([A-Z][A-Za-z0-9\s&'-]{2,40})\s+(?:in|on)\s+(?:Devon|Chicago|the\s+loop)",
    ]
    for pat in patterns:
        for m in re.findall(pat, text):
            cleaned = m.strip().rstrip(".,!?")
            first = cleaned.split()[0] if cleaned.split() else ""
            if 3 < len(cleaned) < 50 and first not in NAME_STOPWORDS:
                candidates.append(cleaned)

    # Dedup preserving order
    seen, out = set(), []
    for c in candidates:
        if c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out[:5]


def extract_name_llm(post: dict, transcript: str = "") -> dict | None:
    """LLM pass for hard posts. Returns {name, city, halal_claim, confidence} or None.
    Handles negation/attribution nuance regex can't, and (with transcript) the audio.
    Prefers Claude (the app's provider), falls back to OpenAI/Gemini."""
    parts = [post.get("caption", ""), "Location tag: " + (post.get("title") or ""),
             "Comments: " + " | ".join(post.get("comments", []))]
    if transcript:
        parts.append("Spoken audio transcript: " + transcript)
    text = "\n".join(parts)[:3000]
    prompt = (
        "From this social media food post (a Chicago halal food video), extract the "
        "restaurant being discussed. Return strict JSON: {\"name\": str|null, "
        "\"city\": str|null, \"halal_claim\": \"fully\"|\"partial\"|\"mentioned\"|\"none\", "
        "\"confidence\": 0-1}. Only return a name if you're reasonably sure it's THE "
        "restaurant in the post (not a nearby place, not a generic word). Transcribed "
        "names may be phonetically mangled — infer the real spelling if you can. "
        "null if unsure.\n\nPOST:\n" + text
    )
    try:
        if ANTHROPIC_API_KEY:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": HAIKU, "max_tokens": 1024,   # room for (short) thinking + JSON
                      "output_config": {"effort": "low"},
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=40,
            )
            data = r.json()
            record_usage(HAIKU, data)
            txt = "".join(b.get("text", "") for b in data.get("content", [])
                          if b.get("type") == "text")
            m = re.search(r"\{.*\}", txt, re.DOTALL)
            return json.loads(m.group(0)) if m else None
        if OPENAI_API_KEY:
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}],
                      "response_format": {"type": "json_object"}, "temperature": 0},
                timeout=30,
            )
            return json.loads(r.json()["choices"][0]["message"]["content"])
        if GEMINI_API_KEY:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}",
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0}},
                timeout=30,
            )
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    except Exception as e:
        print(f"    LLM extraction error: {e}")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Audio fallback — transcribe the video ONLY when text didn't confirm the place.
# Local Whisper (free, on-device) + yt-dlp. Audio is deleted right after; we keep
# only the derived text fact, consistent with the store-the-restaurant principle.
# ─────────────────────────────────────────────────────────────────────────────

_AUDIO_DEPS_OK = None
WHISPER_SIZE = os.environ.get("WHISPER_MODEL", "base")  # base=fast default; small/medium=more accurate (slower)


def audio_deps_available() -> bool:
    """Check once whether the yt-dlp, whisper, and ffmpeg CLI tools are on PATH.
    We use the CLIs (not the python module) so it works regardless of which Python
    the deps were installed into (pyenv vs system vs Xcode)."""
    global _AUDIO_DEPS_OK
    if _AUDIO_DEPS_OK is not None:
        return _AUDIO_DEPS_OK
    import shutil
    missing = [t for t in ("yt-dlp", "whisper", "ffmpeg") if not shutil.which(t)]
    _AUDIO_DEPS_OK = not missing
    if missing:
        print(f"  (audio fallback off — missing CLI tools: {', '.join(missing)}. "
              f"Install: pip install yt-dlp openai-whisper && brew install ffmpeg)")
    return _AUDIO_DEPS_OK


def transcribe_audio(video_url: str) -> str:
    """Download a post's audio, transcribe via the whisper CLI, delete the audio.
    Returns transcript text, or '' on any failure (always graceful). Keeps only the
    derived text — the audio file is removed immediately."""
    if not video_url or not audio_deps_available():
        return ""
    import tempfile, subprocess, shutil, glob
    tmpdir = tempfile.mkdtemp(prefix="hf_audio_")
    try:
        # 1. download just the audio
        subprocess.run(
            ["yt-dlp", "-q", "--no-warnings", "-x", "--audio-format", "mp3",
             "-o", os.path.join(tmpdir, "a.%(ext)s"), video_url],
            capture_output=True, timeout=120,
        )
        audio = next(iter(glob.glob(os.path.join(tmpdir, "a.*"))), None)
        if not audio:
            return ""
        # 2. transcribe with the whisper CLI → writes a.txt in tmpdir.
        # Generous timeout: the FIRST run downloads the model (~460MB for 'small'),
        # which is a one-time cost; later runs are much faster.
        subprocess.run(
            ["whisper", audio, "--model", WHISPER_SIZE, "--language", "en",
             "--output_format", "txt", "--output_dir", tmpdir, "--fp16", "False",
             "--verbose", "False"],
            capture_output=True, timeout=900,
        )
        txt = next(iter(glob.glob(os.path.join(tmpdir, "*.txt"))), None)
        if not txt:
            return ""
        with open(txt, encoding="utf-8") as f:
            return f.read().strip()
    except Exception as e:
        print(f"    audio transcribe skipped: {e}")
        return ""
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)  # delete audio — keep only the text fact


def frames_deps_available() -> bool:
    """On-screen-text reading needs yt-dlp + ffmpeg (not whisper)."""
    import shutil
    return shutil.which("yt-dlp") is not None and shutil.which("ffmpeg") is not None


def read_video_onscreen(video_url: str, max_frames: int = 6) -> dict | None:
    """Download the video, sample frames, and use CLAUDE VISION to read the on-screen
    text creators overlay ("HALAL ✅", the restaurant name, etc.) — the signal that
    lives in the video itself, not the caption. Returns {onscreen_text, halal_claim,
    restaurant_name} or None. Frames are deleted right after; we keep only the text."""
    if not video_url or not ANTHROPIC_API_KEY or not frames_deps_available():
        return None
    import tempfile, subprocess, shutil, glob, base64
    tmpdir = tempfile.mkdtemp(prefix="hf_frames_")
    try:
        subprocess.run(
            ["yt-dlp", "-q", "--no-warnings", "-f", "mp4/best",
             "-o", os.path.join(tmpdir, "v.%(ext)s"), video_url],
            capture_output=True, timeout=120)
        vid = next(iter(glob.glob(os.path.join(tmpdir, "v.*"))), None)
        if not vid:
            return None
        # sample one frame every ~2.5s, capped — enough to catch text overlays
        subprocess.run(
            ["ffmpeg", "-i", vid, "-vf", "fps=1/2.5", "-frames:v", str(max_frames),
             os.path.join(tmpdir, "f_%03d.jpg")],
            capture_output=True, timeout=120)
        frames = sorted(glob.glob(os.path.join(tmpdir, "f_*.jpg")))[:max_frames]
        if not frames:
            return None
        content = [{"type": "text", "text": (
            "These are frames from a Chicago food video (TikTok/IG/FB reel). Read ALL "
            "text visible on screen (overlays, captions burned into the video, signage, "
            "menu boards). Creators often put the restaurant name and 'HALAL' on screen. "
            "Return STRICT JSON: {\"onscreen_text\": \"all text you see, joined\", "
            "\"halal_claim\": \"fully\"|\"partial\"|\"mentioned\"|\"none\", "
            "\"restaurant_name\": str|null}")}]
        for fp in frames:
            with open(fp, "rb") as f:
                b64 = base64.standard_b64encode(f.read()).decode()
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/jpeg", "data": b64}})
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": SONNET, "max_tokens": 1500,   # room for (short) thinking + JSON
                  "output_config": {"effort": "low"},
                  "messages": [{"role": "user", "content": content}]},
            timeout=120)
        if r.status_code != 200:
            return None
        data = r.json()
        record_usage(SONNET, data)
        txt = "".join(b.get("text", "") for b in data.get("content", [])
                      if b.get("type") == "text")
        m = re.search(r"\{.*\}", txt, re.DOTALL)
        return json.loads(m.group(0)) if m else None
    except Exception as e:
        print(f"    on-screen read skipped: {e}")
        return None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)  # delete frames — keep only the text


# ─────────────────────────────────────────────────────────────────────────────
# Google Places resolution
# ─────────────────────────────────────────────────────────────────────────────

def resolve_place(name: str) -> dict | None:
    """Resolve a candidate name to a real Chicago-area restaurant via Places."""
    if not name:
        return None
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    params = {"query": f"{name} {CHICAGO_BIAS}", "type": "restaurant", "key": GOOGLE_API_KEY}
    budget.reserve("places", budget.PRICES["places_text_search_pro"])
    try:
        r = requests.get(url, params=params, timeout=15)
        budget.charge("places", budget.PRICES["places_text_search_pro"], f"resolve {name[:40]}", enforce=False)
        results = r.json().get("results", [])
        if not results:
            return None
        top = results[0]
        loc = top.get("geometry", {}).get("location", {})
        return {
            "resolved_name": top.get("name", ""),
            "address": top.get("formatted_address", ""),
            "latitude": loc.get("lat"),
            "longitude": loc.get("lng"),
            "place_id": top.get("place_id", ""),
            "google_match_count": len(results),
        }
    except Exception as e:
        print(f"    Places error for '{name}': {e}")
    return None


def name_similarity(a: str, b: str) -> float:
    """Cheap token-overlap similarity, 0-1. Avoids extra deps."""
    ta = set(re.sub(r"[^a-z0-9 ]", "", a.lower()).split())
    tb = set(re.sub(r"[^a-z0-9 ]", "", b.lower()).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def resolve_candidates(candidates: list) -> tuple:
    """Resolve the best name candidate to a real place. Returns (place|None, confidence)."""
    resolved, confidence = None, 0.0
    for cand in candidates:
        place = resolve_place(cand)
        time.sleep(0.15)
        if not place:
            continue
        sim = name_similarity(cand, place["resolved_name"])
        conf = sim * (1.0 if place["google_match_count"] == 1 else 0.7)
        if conf > confidence:
            resolved, confidence = place, conf
        if confidence >= 0.8:
            break
    return resolved, confidence


def verify_halal_online(name: str, address: str) -> dict | None:
    """Bridge between a discovery lead and publish/call-list, now backed by the ZERO-FALSE-POSITIVE
    verify_halal_v3 (evidence-grounded extraction + adversarial refutation + deterministic decide()).
    The old prompt here was LENIENT ('finding pork does NOT mean no halal' + returned fully_halal)
    and published pork places as halal — see data_validation_pre_deploy. v3 guarantees a pork-typical
    cuisine never auto-publishes (it routes to the call list / 'unknown' = phone to confirm).
    Returns the SAME shape callers expect: {confirmed, halal_status, alcohol_served, confidence,
    reasoning, sources} | None.
      v3 fully/partial -> confirmed='yes'  (PUBLISH-eligible — only clear, grounded halal)
      v3 reject        -> confirmed='no'
      v3 call          -> confirmed='unknown'  (NEEDS A PHONE CALL — the common, valuable case)"""
    if not ANTHROPIC_API_KEY:
        return None
    try:
        import verify_halal_v3 as _v3
        res = _v3.verify(name, address or "")
    except budget.BudgetExceeded:
        raise   # hard stop — main() ends the run cleanly instead of looping on a dead budget
    except Exception as e:
        print(f"    web-verify skipped: {e}")
        return None
    status = res.get("status")
    facts = res.get("facts") or {}
    if facts is None or status is None:
        return None  # tooling failure (no data) — treat as no result, never as a publishable 'no'
    confirmed = {"fully_halal": "yes", "partial_halal": "yes", "reject": "no"}.get(status, "unknown")
    halal_status = status if status in ("fully_halal", "partial_halal") else "unverified"
    alc = facts.get("serves_alcohol")
    return {
        "confirmed": confirmed,
        "halal_status": halal_status,
        "alcohol_served": (True if alc == "yes" else False if alc == "no" else "unknown"),
        "confidence": float(facts.get("confidence") or (0.85 if confirmed == "yes" else 0.5)),
        "reasoning": (res.get("why") or "")[:200],
        "sources": [facts.get("source")] if facts.get("source") else [],
    }


def process_post(post: dict, use_llm: bool, audio: bool = True, verify: bool = False) -> dict | None:
    # Scan every text field for a halal signal: description/caption, title/location
    # tag, hashtags, and comments.
    blob = " ".join([
        post.get("caption", ""), post.get("title", ""),
        " ".join(post.get("hashtags", [])), " ".join(post.get("comments", [])),
    ])
    signal = halal_signal(blob)
    text_had_signal = signal != "none"

    candidates = extract_name_regex(post)
    llm_result = extract_name_llm(post) if use_llm else None
    if llm_result and llm_result.get("name"):
        candidates.insert(0, llm_result["name"])
        if llm_result.get("halal_claim") in ("fully", "partial", "mentioned"):
            signal = {"fully": "fully_halal", "partial": "partial_halal",
                      "mentioned": "mentioned"}[llm_result["halal_claim"]]

    # If the post text gave NO halal signal at all and no name, it's not a lead —
    # but if there's any halal hint, it's worth reading the video itself.
    resolved, confidence = resolve_candidates(candidates) if candidates else (None, 0.0)
    used_audio = False
    used_video = False

    # DEEP VIDEO ANALYSIS: when the TEXT didn't confirm the place or halal status,
    # read the video itself — ON-SCREEN TEXT (Claude vision) + spoken AUDIO (Whisper).
    # This is where the Pochos signal lives: "serving HALAL chicken" burned into the
    # video, not in the caption. Gated to halal-hinted posts to control cost.
    location_unconfirmed = (not resolved) or confidence < 0.6
    halal_unconfirmed = signal not in ("fully_halal", "partial_halal")
    video_platform = post.get("platform") in ("tiktok", "instagram", "facebook")
    if audio and (location_unconfirmed or halal_unconfirmed) and video_platform:
        if text_had_signal or any("halal" in h.lower() for h in post.get("hashtags", [])):
            url = post.get("url", "")
            extra_text = ""   # everything we pull out of the video, combined

            # 1. On-screen text via Claude vision (primary — creators overlay the name + HALAL)
            onscreen = read_video_onscreen(url)
            if onscreen:
                used_video = True
                extra_text += " " + (onscreen.get("onscreen_text") or "")
                if onscreen.get("restaurant_name"):
                    candidates.insert(0, onscreen["restaurant_name"])
                claim = onscreen.get("halal_claim")
                if claim in ("fully", "partial", "mentioned") and signal in ("none", "mentioned"):
                    signal = {"fully": "fully_halal", "partial": "partial_halal",
                              "mentioned": "mentioned"}[claim]

            # 2. Spoken audio via Whisper (secondary — useful when the creator narrates)
            transcript = transcribe_audio(url)
            if transcript:
                used_audio = True
                extra_text += " " + transcript

            # 3. Re-derive signal + name from everything the video gave us
            if extra_text.strip():
                combo_sig = halal_signal(extra_text)
                if combo_sig != "none" and signal in ("none", "mentioned"):
                    signal = combo_sig
                deep_llm = extract_name_llm(post, transcript=extra_text) if use_llm else None
                cands = []
                if deep_llm and deep_llm.get("name"):
                    cands.append(deep_llm["name"])
                    if deep_llm.get("halal_claim") in ("fully", "partial") and halal_unconfirmed:
                        signal = {"fully": "fully_halal", "partial": "partial_halal"}[deep_llm["halal_claim"]]
                cands += extract_name_regex({**post, "caption": post.get("caption", "") + " " + extra_text})
                cands += candidates
                if cands:
                    r2, c2 = resolve_candidates(cands)
                    if c2 > confidence:
                        resolved, confidence = r2, c2
                    candidates = cands

    # If after ingesting everything there's still no halal signal and no place, drop it.
    if signal == "none" and not resolved:
        return None

    # ── THE ESCALATION LADDER ──
    # Step 1 (done above): ingest the reel — on-screen text + audio + caption/tags/comments.
    name_confirmed = bool(resolved) and confidence >= 0.6
    halal_confirmed = signal in ("fully_halal", "partial_halal")

    # Step 2: if there's still CONFUSION (place or halal unclear), WEB-VERIFY.
    web_verified = ""
    verify_sources = ""
    confusion = (not name_confirmed) or (not halal_confirmed)
    if verify and resolved and confusion:
        v = verify_halal_online(resolved["resolved_name"], resolved["address"])
        if v:
            web_verified = v.get("confirmed", "unknown")
            verify_sources = " | ".join(v.get("sources", []) or [])[:300]
            if web_verified == "yes":
                vs = v.get("halal_status", "")
                signal = vs if vs in ("fully_halal", "partial_halal") else (signal if halal_confirmed else "partial_halal")
                halal_confirmed = True
            elif web_verified == "no":
                signal = "none"   # online EXPLICITLY denies halal → drop the claim
                halal_confirmed = False

    # Step 3: route to the outcome.
    # NO halal evidence anywhere (text + video + web all silent, or web said "no") means
    # this is NOT a halal lead — just a food video that happened to be scraped. Drop it.
    # (This is what was wrongly putting Lou Malnati's etc. into the call queue.)
    if signal == "none":
        return None
    if not resolved:
        flag = "needs_call"               # halal hinted but can't identify the place → call
    elif halal_confirmed and name_confirmed:
        flag = "ready"                    # reel (or web) confirmed both → import-ready
    elif halal_confirmed:
        flag = "needs_manual_review"      # halal clear but the place match is shaky
    else:
        flag = "needs_call"               # halal HINTED (mentioned) but unconfirmed → CALL

    halal_status = signal if signal in ("fully_halal", "partial_halal") else "unverified"

    # If this resolves to a place we previously confirmed NOT halal, DON'T drop it —
    # surface it for a fresh re-check (status may have changed: new owner/supplier).
    note = ""
    cand_name = resolved["resolved_name"] if resolved else (candidates[0] if candidates else "")
    cn = _norm_name(cand_name)
    if cn and is_known_not_halal(cn):
        flag = "recheck_was_not_halal"
        note = "PREVIOUSLY logged NOT halal — surfaced again on social; re-verify, status may have changed."

    return {
        "flag": flag,
        "approved": "",  # human fills: yes/no
        "name": resolved["resolved_name"] if resolved else (candidates[0] if candidates else ""),
        "address": resolved["address"] if resolved else "",
        "halal_status": halal_status,
        "confidence": round(confidence, 2),
        "name_candidates": " | ".join(candidates),
        "halal_signal": signal,
        "platform": post["platform"],
        "source_url": post["url"],          # kept for verification, not the person
        "caption_excerpt": post["caption"][:300].replace("\n", " "),
        "place_id": resolved["place_id"] if resolved else "",
        "latitude": resolved["latitude"] if resolved else "",
        "longitude": resolved["longitude"] if resolved else "",
        "used_audio": "yes" if used_audio else "",
        "used_video": "yes" if used_video else "",
        "web_verified": web_verified,
        "verify_sources": verify_sources,
        "notes": note,
    }


def main():
    tiktok_only = "--tiktok-only" in sys.argv
    instagram_only = "--instagram-only" in sys.argv
    facebook_only = "--facebook-only" in sys.argv
    no_facebook = "--no-facebook" in sys.argv
    audio = "--no-audio" not in sys.argv     # audio fallback on by default
    verify = "--verify" in sys.argv          # web-verify halal (Claude) — costs credits, opt-in
    # --deep: one-time historical backfill. Pulls more posts per source and
    # (with --since-days) keeps only posts newer than the cutoff. Default deep pull
    # is 300/source — most hashtags only have ~30-80 posts anyway, so higher just
    # burns Apify budget on the deep IG profile pulls. Bump with --limit if needed.
    # Tip: run --deep with --no-audio and WITHOUT --verify first (cheap text triage),
    # then deep-process the promising rows.
    deep = "--deep" in sys.argv
    per_tag = 300 if deep else 50
    if "--limit" in sys.argv:
        try:
            per_tag = int(sys.argv[sys.argv.index("--limit") + 1])
        except (IndexError, ValueError):
            pass
    since_days = None
    if "--since-days" in sys.argv:
        try:
            since_days = int(sys.argv[sys.argv.index("--since-days") + 1])
        except (IndexError, ValueError):
            pass

    if not APIFY_TOKEN:
        print("Error: APIFY_TOKEN not set in scripts/.env")
        print("Get one at https://console.apify.com/  → Settings → Integrations → API token")
        return
    if not GOOGLE_API_KEY:
        print("Error: GOOGLE_PLACES_API_KEY not set (needed to resolve names).")
        return

    use_llm = bool(ANTHROPIC_API_KEY or OPENAI_API_KEY or GEMINI_API_KEY)
    print("=== HalalFind — Social Discovery (TikTok + Instagram + Facebook) ===")
    llm_engine = ("Claude Haiku" if ANTHROPIC_API_KEY else "GPT-4o-mini" if OPENAI_API_KEY
                  else "Gemini" if GEMINI_API_KEY else "OFF (regex only)")
    print(f"LLM name extraction: {llm_engine}")
    print(f"Audio fallback: {'ON' if audio else 'OFF'} | "
          f"Web-verify halal: {'ON (Claude web search)' if verify else 'OFF (--verify to enable)'}\n")

    only = facebook_only or tiktok_only or instagram_only
    no_accounts = "--no-accounts" in sys.argv   # skip creator-account pulls
    no_broad = "--no-broad" in sys.argv         # skip the broad #halal+#chicago scan
    # --hashtags a,b,c: scan ONLY these tags (both platforms unless --tiktok-only /
    # --instagram-only). For re-running one chunk that timed out on Apify without
    # paying to re-scan every other tag. Bypasses active_tags() rotation.
    only_tags = None
    if "--hashtags" in sys.argv:
        try:
            only_tags = [t.strip().lstrip("#") for t in
                         sys.argv[sys.argv.index("--hashtags") + 1].split(",") if t.strip()]
        except IndexError:
            sys.exit("--hashtags needs a comma-separated list, e.g. --hashtags chicagozabiha,chicagofood")
    tiktok_tags = only_tags if only_tags else active_tags(TIKTOK_HASHTAGS)
    instagram_tags = only_tags if only_tags else active_tags(INSTAGRAM_HASHTAGS)
    posts = []
    budget_stopped = False   # any budget stop → exit 3 so refresh_data.py shows ⚠️, not ✅
    # Resume: if the last run was cut off by the budget cap after scraping, its
    # unprocessed posts are on disk. Process THOSE first and skip the (paid) scrape;
    # the next run after this one completes scrapes fresh as usual. --fresh ignores
    # the file (and deletes it) to force a new scrape.
    resumed = False
    if "--fresh" in sys.argv:
        save_pending([])
    else:
        pending = load_pending()
        if pending:
            posts = pending
            resumed = True
            since_days = None   # already date-filtered when they were scraped
            print(f"\n  RESUMING {len(posts)} unprocessed posts saved by the last run "
                  f"(no Apify scrape; pass --fresh to scrape instead).")
    try:
        if resumed:
            pass
        elif tiktok_only or not only:
            posts += scrape_tiktok(tiktok_tags, per_tag)
            if not no_accounts:
                posts += scrape_tiktok_accounts(TIKTOK_ACCOUNTS, per_tag)
            if not no_broad:
                posts += scrape_broad_and("tiktok", per_tag)
        if instagram_only or not only:
            posts += scrape_instagram(instagram_tags, per_tag)
            if not no_accounts:
                posts += scrape_instagram_accounts(INSTAGRAM_ACCOUNTS, per_tag)
            if not no_broad:
                posts += scrape_broad_and("instagram", per_tag)
        if facebook_only or (not only and not no_facebook):
            posts += scrape_facebook(FACEBOOK_QUERIES, per_tag)
    except budget.BudgetExceeded as e:
        budget_stopped = True
        print(f"\nBUDGET STOP during scrape: {e}")
        if not posts:
            print("Nothing was scraped before the cap — stopping (no leads this run).")
            sys.exit(3)
        print(f"Continuing with the {len(posts)} posts collected before the cap.")

    # Optional date cutoff (e.g. --since-days 730 for ~2 years). Posts without a
    # parseable timestamp are KEPT (better to over-include than silently drop).
    if since_days:
        kept = filter_since(posts, since_days)
        print(f"\nDate filter: {len(posts)} pulled → {len(kept)} within last {since_days} days "
              f"({len(posts) - len(kept)} older, dropped).")
        posts = kept

    if not resumed:
        save_pending(posts)   # checkpoint: a budget stop below must not waste this scrape
    print(f"\nCollected {len(posts)} public posts{' (DEEP backfill)' if deep else ''}. Processing...\n")

    # Recurring-run dedup: skip posts we've already processed in past runs so a
    # daily/weekly schedule only surfaces NEW finds and never re-pays for old ones.
    seen = load_seen_urls()
    ensure_csv_header()

    new_rows = []
    skipped = 0
    for i, post in enumerate(posts):
        # Skip only truly empty posts (no text at all and no media to transcribe).
        if not any([post.get("caption"), post.get("comments"),
                    post.get("title"), post.get("url")]):
            continue
        url = post.get("url", "")
        if url and url in seen:
            skipped += 1
            continue
        try:
            result = process_post(post, use_llm, audio=audio, verify=verify)
        except budget.BudgetExceeded as e:
            # Post NOT marked seen — it is re-processed on the next (funded) run,
            # from the pending file, without re-scraping.
            budget_stopped = True
            remaining = [q for q in posts[i:] if not (q.get("url") and q.get("url") in seen)]
            save_pending(remaining)
            print(f"\nBUDGET STOP after {i} posts: {e}")
            print(f"  {len(remaining)} unprocessed posts saved to {os.path.basename(PENDING_FILE)} — "
                  f"re-run to continue WITHOUT a new Apify scrape.")
            break
        if url:
            mark_seen(url)        # checkpoint every processed post (any outcome)
            seen.add(url)
        if result:
            tag = result["flag"]
            print(f"  [{i+1}/{len(posts)}] {result['name'] or '???'} → {tag} (conf {result['confidence']})")
            append_csv_row(result)   # incremental append — survives interruption
            new_rows.append(result)

    if not budget_stopped:
        save_pending([])   # whole batch processed — next run scrapes fresh

    if skipped:
        print(f"\nSkipped {skipped} already-seen posts (from past runs).")
    if not new_rows:
        print("No NEW halal leads this run.")
        if budget_stopped:
            sys.exit(3)
        return

    ready = sum(1 for r in new_rows if r["flag"] == "ready")
    review = sum(1 for r in new_rows if r["flag"] == "needs_manual_review")
    call = sum(1 for r in new_rows if r["flag"] == "needs_call")
    print(f"\nAppended {len(new_rows)} NEW leads to {OUTPUT_FILE}")
    print(f"  ✅ ready (resolved + halal claim):     {ready}")
    print(f"  🔍 needs_manual_review (you confirm):  {review}")
    print(f"  📞 needs_call (you/AI call to verify): {call}")

    if USAGE:
        total, ws, per_model = cost_summary()
        print(f"\n--- ACTUAL CLAUDE COST (billed) ---")
        for model, m in per_model.items():
            print(f"  {model}: {m['calls']} calls → ${m['cost']:.3f}")
        print(f"  {ws} web searches. TOTAL Claude: ${total:.3f} "
              f"(+ ~$0.25 Apify scrape, not billed here)")
    print("\nNext: review the CSV, set approved=yes on good rows, then import_csv.py")
    if budget_stopped:
        print("Run ended early on the budget cap — re-run when funded to finish.")
        sys.exit(3)


if __name__ == "__main__":
    main()

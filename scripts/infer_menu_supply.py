#!/usr/bin/env python3
"""
infer_menu_supply.py

Menu supply-chain halal inference — the deepest "hidden halal" discovery method.
A restaurant never advertises halal, but its menu reveals the meat's origin, and
that origin's supply chain tells you whether the meat is halal-slaughtered.

Motivating insight: Australian and New Zealand red-meat exports (beef, Wagyu,
lamb) are predominantly processed in HALAL-CERTIFIED abattoirs — a large share of
AUS/NZ export beef and lamb is halal-slaughtered even when never marketed that
way. So a steakhouse listing "Australian Wagyu" or "New Zealand lamb" is a strong
hidden-halal candidate for that cut, even if the kitchen isn't a halal kitchen.

Reasoning chain (generalized to ALL meat items, ALL restaurants):
  menu item  →  meat type + sourcing clue ("Australian Wagyu from <farm>")
            →  research that farm/supplier/region's slaughter practice
            →  infer halal likelihood for that dish  →  review CSV

How it works (per restaurant):
  1. Get the restaurant's website (Google Places details via google_place_id).
  2. Fetch the site + any obvious "menu" page; strip to text.
  3. Web-grounded LLM extracts meat dishes + sourcing clues, researches each
     supply chain, and returns per-dish halal inference with reasoning + sources.
  4. Roll up to a restaurant-level suggested status (usually partial_halal —
     "hidden halal" — when only specific sourced cuts qualify).

RESEARCH-ASSIST ONLY. Outputs a human-review CSV; never writes the DB directly.
Halal accuracy is a trust issue — a confident wrong label is worse than none.

Setup:
    Needs a web-grounded LLM key in scripts/.env:
        ANTHROPIC_API_KEY=sk-ant-xxx  (Claude + web_search — PREFERRED, same as the app)
      or
        OPENAI_API_KEY=sk-xxx         (Responses API + web_search)
      or
        GEMINI_API_KEY=xxx            (Google Search grounding)
    Reuses GOOGLE_PLACES_API_KEY (website lookup) + SUPABASE_URL/SERVICE_KEY.

    pip install requests python-dotenv beautifulsoup4
    python3 infer_menu_supply.py                 # all restaurants with a website
    python3 infer_menu_supply.py --limit 25
    python3 infer_menu_supply.py --status unverified   # only research unverified

Output: scripts/menu_supply_inference.csv
"""

from __future__ import annotations
import os
import csv
import sys
import json
import time
import re
import requests
from dotenv import load_dotenv

load_dotenv()

import budget   # shared spend ledger + hard cap (see budget.py)

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
GOOGLE_API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

SONNET_MODEL = "claude-sonnet-5-5"  # supply-chain reasoning + web search
CLAUDE_MODEL = SONNET_MODEL          # back-compat alias

OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "menu_supply_inference.csv")

# Cached system guide — sent once, then prompt-cached so the methodology isn't
# re-billed per restaurant. Also a genuine accuracy boost (explicit rules).
MENU_SYSTEM_GUIDE = """You are a halal supply-chain researcher for a Chicago halal restaurant app. You read a restaurant's menu and determine which MEAT DISHES are likely halal by tracing where the meat comes from, using web search. Accuracy matters far more than speed — a wrong "halal" label is worse than none.

METHOD
1. Identify each meat dish and its sourcing clue: the cut (ribeye, tenderloin, lamb chops), the breed/grade (Wagyu, Angus, A5), the origin (Australian, New Zealand, domestic), and any named farm/brand/supplier.
2. For each clue, research the actual slaughter practice of that supply chain via web search.

DOMAIN KNOWLEDGE (apply, but still verify)
- Australian and New Zealand red-meat EXPORTS (beef, Wagyu, lamb) are predominantly processed in halal-certified abattoirs — a large majority of AUS/NZ export red meat is halal-slaughtered even when never marketed that way. So "Australian Wagyu" / "New Zealand lamb" is a STRONG hidden-halal signal. Verify the specific brand/importer when named (e.g. specific Wagyu brands publish their certification).
- US domestic beef/chicken is usually NOT halal unless the restaurant or supplier states it.
- A halal-sourced cut at a restaurant that ALSO serves non-halal meat (e.g. a steakhouse with halal Wagyu but also non-halal steaks, or pork on the menu) is "partial_halal" (hidden halal). But ALCOHOL ALONE DOES NOT MAKE IT PARTIAL — halal is about the food. A restaurant whose meat is all halal is fully_halal even if it serves alcohol (record alcohol separately).
- CUISINE PRIOR: Middle Eastern (Lebanese, Syrian, Turkish, Egyptian, etc.) and South Asian (Pakistani, Indian, Bengali, Afghan, etc.) restaurants are usually fully halal — treat the cuisine as a positive signal when the menu has no pork and meat sourcing is consistent with halal.
- Chicken is rarely halal unless stated; focus the supply-chain inference on red meat where the AUS/NZ export effect is strong.

CONSERVATISM
- Only mark a dish "yes"/"likely" halal with a real supply-chain basis. If it hinges on the restaurant's specific unnamed supplier and you can't confirm it, set that dish "unknown" and needs_call=true.
- Never invent a source. Prefer the restaurant's own statements and the supplier's own certification pages.

OUTPUT: Return STRICT JSON only, no prose, exactly these keys:
{"meat_dishes": [{"dish": str, "meat": str, "sourcing_clue": str, "supply_chain_finding": str, "dish_halal": "yes"|"likely"|"no"|"unknown", "sources": [str]}], "restaurant_halal_status": "fully_halal"|"partial_halal"|"unverified", "hidden_halal_summary": "1-2 sentences on which cuts are likely halal and why", "confidence": 0.0-1.0, "needs_call": true|false}"""

# Sourcing clues worth researching when found in menu text. Not exhaustive — the
# LLM does the real reasoning; this just decides whether a restaurant is worth a
# (paid) research call at all.
SOURCING_SIGNALS = [
    "wagyu", "angus", "australian", "new zealand", "nz ", "grass-fed", "grass fed",
    "lamb", "ribeye", "filet", "tenderloin", "ny strip", "new york strip", "sirloin",
    "tomahawk", "porterhouse", "t-bone", "brisket", "short rib", "prime", "usda prime",
    "halal", "zabiha", "creekstone", "snake river", "first light", "cape grim",
    "farm", "ranch", "sourced", "grass", "pasture", "antibiotic-free", "organic beef",
]

MEAT_WORDS = ["beef", "steak", "lamb", "chicken", "wagyu", "veal", "goat", "duck", "burger"]

SCHEMA_HINT = (
    'Return STRICT JSON only: '
    '{"meat_dishes": [{"dish": str, "meat": str, "sourcing_clue": str, '
    '"supply_chain_finding": str, "dish_halal": "yes"|"likely"|"no"|"unknown", '
    '"sources": [str]}], '
    '"restaurant_halal_status": "fully_halal"|"partial_halal"|"unverified", '
    '"hidden_halal_summary": "1-2 sentences on which cuts are likely halal and why", '
    '"confidence": 0.0-1.0, "needs_call": true|false}'
)


def fetch_restaurants(status_filter, limit):
    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
    params = {"select": "id,name,address,halal_status,cuisine_type,website,google_place_id",
              "order": "name"}
    if status_filter:
        params["halal_status"] = f"eq.{status_filter}"
    if limit:
        params["limit"] = limit
    r = requests.get(url, headers=headers, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def get_website(restaurant) -> str:
    """Use stored website, else look it up via Places details."""
    if restaurant.get("website"):
        return restaurant["website"]
    pid = restaurant.get("google_place_id")
    if not pid or not GOOGLE_API_KEY:
        return ""
    budget.reserve("places", budget.PRICES["places_details_pro"])   # website field = Pro SKU
    try:
        r = requests.get(
            "https://maps.googleapis.com/maps/api/place/details/json",
            params={"place_id": pid, "fields": "website", "key": GOOGLE_API_KEY},
            timeout=15,
        )
        budget.charge("places", budget.PRICES["places_details_pro"],
                      f"website {pid[:20]}", enforce=False)
        return r.json().get("result", {}).get("website", "")
    except Exception:
        return ""


def fetch_menu_text(website: str) -> str:
    """Fetch site text + try one obvious menu subpage. Best-effort, fault-tolerant."""
    if not website:
        return ""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        print("    (install beautifulsoup4 for better menu parsing; using raw HTML)")
        BeautifulSoup = None

    def page_text(url):
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0 HalalFind/1.0"})
            html = r.text
            if BeautifulSoup:
                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style", "noscript"]):
                    tag.decompose()
                text = " ".join(soup.get_text(" ").split())
                # capture menu links
                links = [a.get("href", "") for a in soup.find_all("a")
                         if "menu" in (a.get_text("") + a.get("href", "")).lower()]
                return text, links
            return re.sub(r"<[^>]+>", " ", html), []
        except Exception:
            return "", []

    text, links = page_text(website)
    # Follow one menu link if the homepage didn't obviously contain the menu
    if links and "menu" not in text.lower()[:3000]:
        link = links[0]
        if link.startswith("/"):
            link = website.rstrip("/") + link
        if link.startswith("http"):
            mtext, _ = page_text(link)
            text = (text + " " + mtext)
    return text[:8000]  # cap tokens


def has_research_signal(menu_text: str) -> bool:
    t = menu_text.lower()
    has_meat = any(w in t for w in MEAT_WORDS)
    has_clue = any(s in t for s in SOURCING_SIGNALS)
    return has_meat and has_clue


def parse_json_blob(text):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def _menu_prompt(name, address, menu_text) -> str:
    return (
        f"You are researching whether specific MEAT DISHES at a restaurant are halal "
        f"by tracing their supply chain. Use web search.\n\n"
        f"Restaurant: {name}\nAddress: {address}\n\nMENU TEXT (excerpt):\n{menu_text}\n\n"
        f"For each meat dish with a sourcing clue (cut, breed like Wagyu/Angus, origin "
        f"like Australian/NZ, farm/supplier name), research the supply chain and judge "
        f"whether that meat is likely halal-slaughtered.\n\n"
        f"Critical domain knowledge: Australian and New Zealand red-meat exports (beef, "
        f"Wagyu, lamb) are predominantly processed in halal-certified abattoirs, so AUS/NZ "
        f"Wagyu and lamb are often halal even when not marketed as such — but verify the "
        f"specific brand/supplier where possible. US domestic beef is usually NOT halal "
        f"unless stated. A shared non-halal kitchen still makes it 'partial_halal' at best.\n\n"
        f"Be conservative. needs_call=true if it hinges on the restaurant's specific supplier "
        f"and you can't confirm it online.\n\n{SCHEMA_HINT}"
    )


# Per-million-token USD rates. cache_write = 1.25x input, cache_read = 0.1x input.
PRICES = {SONNET_MODEL: {"in": 2.0, "cw": 2.50, "cr": 0.20, "out": 10.0}}
WEB_SEARCH_USD = 0.01  # $10 / 1000 searches
USAGE = []


def record_usage(model, data):
    u = (data or {}).get("usage", {}) or {}
    ws = u.get("server_tool_use", {}).get("web_search_requests", 0)
    if not ws:
        ws = sum(1 for b in (data or {}).get("content", [])
                 if b.get("type") == "server_tool_use")
    USAGE.append((model, u, ws))
    budget.charge_claude(model, data, "infer_menu_supply")   # shared cap ledger (never raises)


def cost_summary():
    tot, ws_tot = 0.0, 0
    for model, u, ws in USAGE:
        p = PRICES.get(model)
        if not p:
            continue
        tot += (u.get("input_tokens", 0) * p["in"]
                + u.get("cache_creation_input_tokens", 0) * p["cw"]
                + u.get("cache_read_input_tokens", 0) * p["cr"]
                + u.get("output_tokens", 0) * p["out"]) / 1_000_000
        tot += ws * WEB_SEARCH_USD
        ws_tot += ws
    return tot, ws_tot


def anthropic_post(payload, max_retries=5):
    """POST to Anthropic with 429/5xx backoff (web_search burns rate limit fast)."""
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    # Reserve the per-call estimate ONCE (not per retry). Raises budget.BudgetExceeded,
    # which main() catches to end the run cleanly.
    budget.reserve("claude", 0.15)
    for attempt in range(max_retries):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=200)
        except Exception as e:
            print(f"    request error: {e}", end=" ", flush=True)
            time.sleep(5)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            wait = int(r.headers.get("retry-after", min(60, 5 * (attempt + 1))))
            print(f"    {r.status_code}, waiting {wait}s...", end=" ", flush=True)
            time.sleep(wait)
            continue
        if r.status_code != 200:
            print(f"    Claude HTTP {r.status_code}: {r.text[:120]}")
            return None
        data = r.json()
        record_usage(payload.get("model"), data)
        return data
    print("    gave up after retries")
    return None


def trim_to_meat_lines(menu_text: str, window: int = 240) -> str:
    """Send only the menu regions around meat/sourcing terms, not the whole page.
    Cuts input tokens (the #1 cost driver) without losing the relevant content."""
    t = menu_text
    terms = MEAT_WORDS + SOURCING_SIGNALS
    spans = []
    low = t.lower()
    for term in terms:
        start = 0
        while True:
            idx = low.find(term, start)
            if idx == -1:
                break
            spans.append((max(0, idx - window), min(len(t), idx + window)))
            start = idx + len(term)
    if not spans:
        return t[:2000]
    # merge overlapping spans
    spans.sort()
    merged = [spans[0]]
    for s, e in spans[1:]:
        if s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    excerpt = " … ".join(t[s:e] for s, e in merged)
    return excerpt[:4000]  # hard cap


def research_claude(name, address, menu_text) -> dict | None:
    """Claude Messages API: cached system guide + trimmed menu + native web_search.
    When no menu_text is supplied, Claude first web-searches for the menu (DoorDash,
    Uber Eats, Grubhub, Google 'Menu' tab, Yelp) — covers the many places with no website."""
    if menu_text and menu_text.strip():
        menu_block = f"MENU EXCERPT (meat/sourcing regions only):\n{trim_to_meat_lines(menu_text)}\n\n"
        instr = "Trace the supply chain for each meat dish and judge halal likelihood."
        max_uses = 5
    else:
        menu_block = ("NO MENU TEXT AVAILABLE — this place has no usable website. FIRST use "
                      "web_search to FIND its menu: check DoorDash, Uber Eats, Grubhub, the "
                      "Google Business 'Menu' tab, Yelp, and its Instagram/Facebook. Then "
                      "identify the meat dishes.\n\n")
        instr = ("Find the menu online first, then trace the supply chain for each meat dish "
                 "and judge halal likelihood. If you genuinely cannot find any menu, set "
                 "needs_call=true and restaurant_halal_status='unverified'.")
        max_uses = 8  # extra budget: finding the menu + researching suppliers
    user = f"Restaurant: {name}\nAddress: {address}\n\n{menu_block}{instr}"
    payload = {
        "model": SONNET_MODEL,
        "max_tokens": 8192,   # web_search results + thinking + JSON; avoid truncation
        "output_config": {"effort": "low"},
        "system": [{"type": "text", "text": MENU_SYSTEM_GUIDE,
                    "cache_control": {"type": "ephemeral"}}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": max_uses}],
        "messages": [{"role": "user", "content": user}],
    }
    # web_search calls often return stop_reason='pause_turn' (model paused mid-search) with
    # no final JSON yet — that's not an error, just an incomplete turn. Retry until we get a
    # parseable result (the call is probabilistic; a retry almost always completes).
    for attempt in range(3):
        data = anthropic_post(payload)
        if not data:
            return None
        if data.get("stop_reason") == "pause_turn" and attempt < 2:
            time.sleep(2)
            continue
        text = "".join(b.get("text", "") for b in data.get("content", [])
                       if b.get("type") == "text")
        result = parse_json_blob(text)
        if result:
            return result
        time.sleep(2)   # parse failed (partial/prose) — retry fresh
    return None


def research_openai(name, address, menu_text) -> dict | None:
    prompt = (
        f"You are researching whether specific MEAT DISHES at a restaurant are halal "
        f"by tracing their supply chain. Use web search.\n\n"
        f"Restaurant: {name}\nAddress: {address}\n\nMENU TEXT (excerpt):\n{menu_text}\n\n"
        f"For each meat dish with a sourcing clue (cut, breed like Wagyu/Angus, origin "
        f"like Australian/NZ, farm/supplier name), research the supply chain and judge "
        f"whether that meat is likely halal-slaughtered.\n\n"
        f"Critical domain knowledge: Australian and New Zealand red-meat exports (beef, "
        f"Wagyu, lamb) are predominantly processed in halal-certified abattoirs, so AUS/NZ "
        f"Wagyu and lamb are often halal even when not marketed as such — but verify the "
        f"specific brand/supplier where possible. US domestic beef is usually NOT halal "
        f"unless stated. A shared non-halal kitchen still makes it 'partial_halal' at best.\n\n"
        f"Be conservative. needs_call=true if it hinges on the restaurant's specific supplier "
        f"and you can't confirm it online.\n\n{SCHEMA_HINT}"
    )
    try:
        r = requests.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
            json={"model": "gpt-4o", "tools": [{"type": "web_search"}], "input": prompt},
            timeout=150,
        )
        r.raise_for_status()
        data = r.json()
        text = ""
        for item in data.get("output", []):
            for c in item.get("content", []):
                if c.get("type") in ("output_text", "text"):
                    text += c.get("text", "")
        if not text:
            text = data.get("output_text", "")
        return parse_json_blob(text)
    except Exception as e:
        print(f"    OpenAI error: {e}")
        return None


def research_gemini(name, address, menu_text) -> dict | None:
    prompt = (
        f"Research whether meat dishes at '{name}' ({address}) are halal by tracing supply "
        f"chains. Use search.\n\nMENU:\n{menu_text}\n\n"
        f"Domain knowledge: Australian/NZ Wagyu, beef, and lamb are predominantly processed "
        f"in halal-certified export abattoirs (often halal even when unadvertised); verify "
        f"the brand/supplier. US domestic beef usually not halal unless stated. Be "
        f"conservative; needs_call=true if it depends on the restaurant's specific supplier.\n\n"
        f"{SCHEMA_HINT}"
    )
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}",
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "tools": [{"google_search": {}}],
                  "generationConfig": {"temperature": 0}},
            timeout=150,
        )
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        return parse_json_blob("".join(p.get("text", "") for p in parts))
    except Exception as e:
        print(f"    Gemini error: {e}")
        return None


def research(name, address, menu_text):
    if ANTHROPIC_API_KEY:
        return research_claude(name, address, menu_text)
    if OPENAI_API_KEY:
        return research_openai(name, address, menu_text)
    if GEMINI_API_KEY:
        return research_gemini(name, address, menu_text)
    return None


def main():
    status_filter = None
    if "--status" in sys.argv:
        try:
            status_filter = sys.argv[sys.argv.index("--status") + 1]
        except IndexError:
            pass
    limit = None
    if "--limit" in sys.argv:
        try:
            limit = int(sys.argv[sys.argv.index("--limit") + 1])
        except (IndexError, ValueError):
            pass
    web_menu = "--web-menu" in sys.argv   # research even w/o a website (find menu online)

    if not (ANTHROPIC_API_KEY or OPENAI_API_KEY or GEMINI_API_KEY):
        print("Error: need ANTHROPIC_API_KEY (preferred) / OPENAI_API_KEY / GEMINI_API_KEY in .env")
        return
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("Error: SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
        return

    engine = (f"Claude {SONNET_MODEL} + web_search" if ANTHROPIC_API_KEY
              else "OpenAI gpt-4o + web_search" if OPENAI_API_KEY
              else "Gemini 2.0 + Google Search")
    print(f"=== HalalFind — Menu Supply-Chain Inference ({engine}) ===\n")

    restaurants = fetch_restaurants(status_filter, limit)
    print(f"Scanning {len(restaurants)} restaurants for researchable menus...\n")

    rows = []
    researched = 0
    consecutive_fail = 0
    budget_stop = None
    for i, r in enumerate(restaurants):
        if consecutive_fail >= 5:
            print(f"\n⚠️  Aborting: {consecutive_fail} consecutive failures — network/API "
                  f"likely dropped. Writing partial results from what completed.")
            break
        name = r["name"]
        print(f"[{i+1}/{len(restaurants)}] {name}", end=" ", flush=True)

        try:
            website = get_website(r)
        except budget.BudgetExceeded as e:
            # Nothing written for this restaurant — it is simply re-scanned next run.
            budget_stop = str(e)
            print(f"\nBUDGET STOP after {researched} researched: {e}")
            break
        menu_text = fetch_menu_text(website) if website else ""
        if not menu_text or not has_research_signal(menu_text):
            if web_menu:
                # No usable stored menu — let Claude find it online (DoorDash/UberEats/
                # Google/Yelp) and research anyway. Costs a web_search-heavy call each.
                print("→ no local menu, web-searching menu...", end=" ", flush=True)
                menu_text = ""
            else:
                print("— no website, skip" if not website else "— no sourcing signal in menu, skip")
                continue
        else:
            print("→ researching supply chain...", end=" ", flush=True)
        try:
            result = research(name, r["address"], menu_text)
        except budget.BudgetExceeded as e:
            budget_stop = str(e)
            print(f"\nBUDGET STOP after {researched} researched: {e}")
            break
        researched += 1
        time.sleep(2)  # pace below Anthropic rate limit (web_search is request-heavy)
        if not result:
            print("no result")
            consecutive_fail += 1
            continue
        consecutive_fail = 0

        status = result.get("restaurant_halal_status", "unverified")
        conf = result.get("confidence", 0.0)
        print(f"{status} (conf {conf})")

        if status != "unverified" or result.get("meat_dishes"):
            dishes = result.get("meat_dishes", [])
            halal_dishes = [d["dish"] for d in dishes
                            if d.get("dish_halal") in ("yes", "likely")]
            rows.append({
                "approved": "",
                "name": name,
                "address": r["address"],
                "suggested_status": status,
                "hidden_halal_summary": result.get("hidden_halal_summary", ""),
                "likely_halal_dishes": " | ".join(halal_dishes),
                "confidence": conf,
                "needs_call": result.get("needs_call", ""),
                "website": website,
                "dish_detail": json.dumps(dishes, ensure_ascii=False)[:1500],
                "sources": " | ".join(
                    sorted({s for d in dishes for s in (d.get("sources") or [])})
                )[:800],
                "notes": "",
            })

    if not rows:
        print(f"\nResearched {researched} menus, no supply-chain halal leads surfaced.")
        print(budget.format_summary())
        if budget_stop:
            print(f"stopped early (budget): {budget_stop}")
        return

    fieldnames = ["approved", "name", "address", "suggested_status",
                  "hidden_halal_summary", "likely_halal_dishes", "confidence",
                  "needs_call", "website", "dish_detail", "sources", "notes"]
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    partial = sum(1 for r in rows if r["suggested_status"] == "partial_halal")
    print(f"\nResearched {researched} menus → wrote {len(rows)} leads to {OUTPUT_FILE}")
    print(f"  {partial} flagged as hidden/partial halal (the steakhouse-Wagyu case)")
    print("Review, set approved=yes on confirmed rows, then import_csv.py")

    if USAGE:
        total, ws = cost_summary()
        per = total / max(1, researched)
        print(f"\n--- ACTUAL COST (billed usage) ---")
        print(f"  {len(USAGE)} Sonnet calls, {ws} web searches → ${total:.3f}")
        print(f"  ${per:.4f} per researched menu ({researched} researched)")

    print(budget.format_summary())
    if budget_stop:
        print(f"stopped early (budget): {budget_stop} — re-run after raising the cap to finish.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
infer_chains.py

National→local halal inference. If a restaurant chain is halal in ANY market,
that's a strong prompt to check whether its Chicago-area location is also halal.

Real example that motivated this: the user discovered bb.q Chicken in Chicago is
halal only because they knew the DC location was halal. This script generalizes
that reasoning to every chain in the database.

CRITICAL: halal status is PER-LOCATION, not per-brand. Chain locations vary —
e.g. bb.q Chicken is halal at some Chicago-area locations but NOT others, and the
user had to verify each one individually. So this script verifies EVERY physical
location separately. The brand is only a SIGNAL; it never transfers automatically.

COST-OPTIMIZED two-phase design (accuracy preserved, spend minimized):
  Phase 1 — BRAND TRIAGE (cheap Haiku, 1 call per distinct brand):
     "Is this brand a chain? Is it halal at ANY US location?" If the brand is
     halal NOWHERE and isn't a relevant chain, we skip all its locations — no
     expensive per-location calls wasted on dead ends.
  Phase 2 — LOCATION VERIFY (accurate Sonnet, per location, only for brands that
     passed triage): "Is THIS exact branch halal?" This is where the careful,
     per-location judgment happens — on the strong model, only where it can pay off.
  Plus: a cached system guide (prompt caching) so the shared instructions aren't
  re-billed on every call, and tuned web_search budgets.

RESEARCH-ASSIST tool. Never writes the DB — output goes to a human-review CSV,
because a wrong halal label is worse than none.

Setup:
    Needs ONE web-grounded LLM key in scripts/.env:
        ANTHROPIC_API_KEY=sk-ant-xxx  (Claude + web_search — PREFERRED, two-phase)
      or
        OPENAI_API_KEY=sk-xxx         (Responses API + web_search — single-phase)
      or
        GEMINI_API_KEY=xxx            (Google Search grounding — single-phase)
    Reuses SUPABASE_URL + SUPABASE_SERVICE_KEY.

    pip install requests python-dotenv
    python3 infer_chains.py                 # all distinct chains, focus unverified
    python3 infer_chains.py --all-statuses  # research even already-halal (cross-check)
    python3 infer_chains.py --limit 30
    python3 infer_chains.py --no-triage     # skip Phase 1 (verify every location directly)

Output: scripts/chain_inference.csv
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
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# Model tiering: cheap model triages brands, strong model makes the per-location call.
HAIKU_MODEL = "claude-haiku-5-5"
SONNET_MODEL = "claude-sonnet-5-5"

OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "chain_inference.csv")
# Checkpoint of every restaurant id already processed (any outcome), so a re-run
# after a crash / out-of-credits resumes instead of re-paying for finished work.
PROGRESS_FILE = os.path.join(os.path.dirname(__file__), "chain_progress.txt")

FIELDNAMES = ["approved", "name", "address", "halal_status",
              "this_location_halal", "this_location_evidence", "alcohol_served",
              "halal_in_other_markets", "other_market_evidence",
              "brand_branches_in_db", "confidence", "needs_call",
              "reasoning", "sources", "notes"]

CREDITS_EXHAUSTED = False  # set when Anthropic reports an empty balance


def load_done_ids() -> set:
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE) as f:
            return {ln.strip() for ln in f if ln.strip()}
    return set()


def mark_done(rid: str):
    with open(PROGRESS_FILE, "a") as f:
        f.write(f"{rid}\n")
        f.flush()


def ensure_csv_header():
    if not os.path.exists(OUTPUT_FILE) or os.path.getsize(OUTPUT_FILE) == 0:
        with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDNAMES).writeheader()


def append_csv_row(row: dict):
    with open(OUTPUT_FILE, "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=FIELDNAMES).writerow(row)
        f.flush()

# Shared, cacheable system guide. Sent once and cached (prompt caching), so the
# methodology isn't re-billed per call. Doubles as an accuracy boost — explicit
# rules for the model to follow on every location.
SYSTEM_GUIDE = """You are a meticulous halal-verification researcher for a Chicago halal restaurant app. You determine whether a specific restaurant location serves halal food, using web search, and you care about being correct far more than being fast.

CORE PRINCIPLES
1. PER-LOCATION, NOT PER-BRAND. A chain can be halal at one branch and not another. bb.q Chicken, The Halal Guys, and many fried-chicken/burger chains vary location to location. Evidence about "the brand" or "a location in another city" tells you the brand is CAPABLE of being halal — it does NOT confirm the specific address you were given. Only mark this_location_halal = "yes" when you find evidence about THAT exact branch (its own Google/Yelp listing, its reviews, a halal sign in its photos, a post naming that location, a call log). Otherwise use "likely"/"unknown" and set needs_call = true.

2. CONSERVATIVE BY DEFAULT. A wrong "halal" label is worse than no label — users make religious decisions on this. When evidence is thin, downgrade confidence and flag needs_call rather than guessing. Never invent a source.

3. HALAL STATUS IS ABOUT THE FOOD, NOT ALCOHOL. A restaurant that serves alcohol can still be FULLY HALAL if all its meat/food is halal — "halal" refers to the food. NEVER downgrade to partial_halal just because alcohol is served or there's a bar. Record alcohol separately in alcohol_served. Status tiers:
   - fully_halal: ALL meat/food served is halal/zabiha (no pork, no non-halal meat). Alcohol may or may not be served — irrelevant to this tier. (e.g. a Lebanese restaurant with all-halal food and a wine list is fully_halal.)
   - partial_halal ("hidden halal"): only SOME of the food is halal — e.g. a steakhouse that sources halal cuts but also serves non-halal meat, or a place where only the chicken is halal. This is about the FOOD being partially halal, NOT about alcohol. The app's special target.
   - unverified: no credible halal evidence for this location.

4. CUISINE PRIOR. Restaurants serving Middle Eastern (Lebanese, Syrian, Turkish, Egyptian, Palestinian, Jordanian, Yemeni, etc.) or South Asian (Pakistani, Indian, Bangladeshi/Bengali, Afghan, etc.) food are USUALLY halal — the cuisine itself is a meaningful positive signal, since these kitchens overwhelmingly use halal meat. Lean toward fully_halal for these when the menu/reviews are consistent with it (no pork dishes, halal mentions, Muslim-owned, etc.), though still seek confirmation and stay location-specific. Absence of an explicit "halal" sign is NOT evidence against — many such places simply assume it.

5. EVIDENCE QUALITY. Strongest: the location's own statement / halal certificate / "zabiha" on its menu or signage. Strong: multiple independent reviews describing halal meat at that branch, or a clearly Middle Eastern/South Asian menu with no pork. Weak: the word "halal" appearing near the listing, brand-general claims, or a different branch. Treat brand store-locator "halal" tags as brand-level unless tied to the address.

6. NEGATION AWARENESS. "No longer halal", "used to be halal", "not zabiha", "halal only at the other location", or pork/bacon dishes on the menu are NEGATIVE for halal. Watch for stale info — prefer recent sources.

OUTPUT: Return STRICT JSON only, no prose, exactly these keys:
{"is_chain": true|false, "halal_in_other_markets": true|false|"unknown", "other_market_evidence": "which cities/locations and how confirmed", "this_location_halal": "yes"|"no"|"likely"|"unknown", "this_location_evidence": "what specifically confirms THIS branch at this address", "alcohol_served": true|false|"unknown", "halal_status": "fully_halal"|"partial_halal"|"unverified", "confidence": 0.0-1.0, "reasoning": "2-3 sentences, location-specific", "sources": ["url1","url2"], "needs_call": true|false}"""

# Cuisines that are usually halal — never triaged out, always verified.
HALAL_LEANING_CUISINES = [
    "middle eastern", "mediterranean", "pakistani", "indian", "bangladeshi", "bengali",
    "afghan", "lebanese", "syrian", "turkish", "egyptian", "persian", "iranian", "arab",
    "desi", "halal", "kurdish", "palestinian", "yemeni", "jordanian", "moroccan", "uzbek",
]

TRIAGE_SYSTEM = """You are a fast halal-research triage assistant. Given a restaurant brand name, use web search to answer two questions briefly and accurately: (1) Is it a multi-location chain/brand? (2) Is it halal-certified or known to serve halal at ANY US location? Be honest about uncertainty. Return STRICT JSON only:
{"is_chain": true|false, "halal_anywhere": "yes"|"no"|"unknown", "markets": "brief note on where it's halal if known"}"""


def fetch_restaurants(all_statuses: bool, limit, status=None):
    url = f"{SUPABASE_URL}/rest/v1/restaurants"
    headers = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
    params = {"select": "id,name,address,halal_status,cuisine_type", "order": "name"}
    if status:                                   # explicit --status <value> (e.g. partial_halal)
        params["halal_status"] = f"eq.{status}"
    elif not all_statuses:
        params["halal_status"] = "eq.unverified"
    if limit:
        params["limit"] = limit
    r = requests.get(url, headers=headers, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def normalize_chain_name(name: str) -> str:
    """Strip location qualifiers so chain branches collapse to one brand key.
    'NYC HALAL EATS (PALOS PARK)' and 'NYC HALAL EATS NILES' → 'nyc halal eats'."""
    n = name.lower()
    n = re.sub(r"\(.*?\)", " ", n)                      # drop parentheticals
    n = re.sub(r"[-–|].*$", " ", n)                     # drop after dash/pipe
    locs = ["chicago", "niles", "skokie", "lombard", "schaumburg", "bridgeview",
            "burbank", "elgin", "oak park", "berwyn", "palos park", "palos hills",
            "morton grove", "hickory hills", "west loop", "river north", "loop",
            "downtown", "evanston", "naperville", "devon", "uic", "ohare", "o'hare"]
    for loc in locs:
        n = re.sub(rf"\b{re.escape(loc)}\b", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def parse_json_blob(text: str) -> dict | None:
    """Extract the first JSON object from possibly-fenced LLM output."""
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


# ── Cost tracking (real billed usage, not estimates) ─────────────────────────

# Per-million-token USD rates. cache_write = 1.25x input, cache_read = 0.1x input.
PRICES = {
    HAIKU_MODEL:  {"in": 0.10, "cw": 0.125, "cr": 0.01, "out": 0.50},
    SONNET_MODEL: {"in": 2.0, "cw": 2.50, "cr": 0.20, "out": 10.0},
}
WEB_SEARCH_USD = 0.01  # $10 / 1000 searches
USAGE = []  # list of (model, usage_dict, web_searches)


def record_usage(model, data):
    u = (data or {}).get("usage", {}) or {}
    ws = u.get("server_tool_use", {}).get("web_search_requests", 0)
    if not ws:  # fallback: count tool-use blocks
        ws = sum(1 for b in (data or {}).get("content", [])
                 if b.get("type") == "server_tool_use")
    USAGE.append((model, u, ws))
    budget.charge_claude(model, data, "infer_chains")   # shared cap ledger (never raises)


def cost_summary():
    tot = 0.0
    lines = []
    by_model = {}
    for model, u, ws in USAGE:
        p = PRICES.get(model)
        if not p:
            continue
        c = (u.get("input_tokens", 0) * p["in"]
             + u.get("cache_creation_input_tokens", 0) * p["cw"]
             + u.get("cache_read_input_tokens", 0) * p["cr"]
             + u.get("output_tokens", 0) * p["out"]) / 1_000_000
        c += ws * WEB_SEARCH_USD
        tot += c
        m = by_model.setdefault(model, {"cost": 0.0, "calls": 0, "ws": 0})
        m["cost"] += c; m["calls"] += 1; m["ws"] += ws
    for model, m in by_model.items():
        lines.append(f"  {model}: {m['calls']} calls, {m['ws']} web searches → ${m['cost']:.3f}")
    return tot, lines


def anthropic_post(payload: dict, max_retries: int = 5) -> dict | None:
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
            r = requests.post(url, headers=headers, json=payload, timeout=180)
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
            global CREDITS_EXHAUSTED
            if r.status_code in (400, 402) and "credit" in r.text.lower():
                CREDITS_EXHAUSTED = True
                print(f"\n💳 Anthropic credits exhausted — stopping cleanly. "
                      f"Progress saved; re-run after topping up to resume.")
                return None
            print(f"    Claude HTTP {r.status_code}: {r.text[:120]}")
            return None
        data = r.json()
        record_usage(payload.get("model"), data)
        return data
    print("    gave up after retries")
    return None


def claude_text(data) -> str:
    return "".join(b.get("text", "") for b in (data or {}).get("content", [])
                   if b.get("type") == "text")


def triage_brand(brand_display: str) -> dict | None:
    """Phase 1: cheap Haiku brand-level check. Cached system prompt, small search budget."""
    data = anthropic_post({
        "model": HAIKU_MODEL,
        "max_tokens": 1024,   # thinking counts toward max_tokens
        "output_config": {"effort": "low"},
        "system": [{"type": "text", "text": TRIAGE_SYSTEM,
                    "cache_control": {"type": "ephemeral"}}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}],
        "messages": [{"role": "user", "content": f"Brand: {brand_display}"}],
    })
    return parse_json_blob(claude_text(data))


def verify_location_claude(name, address, cuisine, brand_ctx="") -> dict | None:
    """Phase 2: accurate Sonnet per-location verification. Cached system guide."""
    user = (
        f"Restaurant: {name}\nAddress: {address}\nCuisine: {cuisine or 'unknown'}\n"
        f"{brand_ctx}\n"
        "Verify whether THIS exact location serves halal food. Use web search on this "
        "branch's own listing/reviews/photos and the brand. Apply the per-location rule."
    )
    data = anthropic_post({
        "model": SONNET_MODEL,
        "max_tokens": 2048,   # thinking counts toward max_tokens
        "output_config": {"effort": "low"},
        "system": [{"type": "text", "text": SYSTEM_GUIDE,
                    "cache_control": {"type": "ephemeral"}}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 4}],
        "messages": [{"role": "user", "content": user}],
    })
    return parse_json_blob(claude_text(data))


# ── OpenAI / Gemini fallbacks (single-phase) ─────────────────────────────────

def _fallback_prompt(name, address, cuisine):
    return (
        f"{SYSTEM_GUIDE}\n\nRestaurant: {name}\nAddress: {address}\n"
        f"Cuisine: {cuisine or 'unknown'}\nVerify whether THIS exact location serves halal."
    )


def research_openai(name, address, cuisine) -> dict | None:
    try:
        r = requests.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
            json={"model": "gpt-4o", "tools": [{"type": "web_search"}],
                  "input": _fallback_prompt(name, address, cuisine)},
            timeout=120,
        )
        r.raise_for_status()
        data = r.json()
        text = ""
        for item in data.get("output", []):
            for c in item.get("content", []):
                if c.get("type") in ("output_text", "text"):
                    text += c.get("text", "")
        return parse_json_blob(text or data.get("output_text", ""))
    except Exception as e:
        print(f"    OpenAI research error: {e}")
        return None


def research_gemini(name, address, cuisine) -> dict | None:
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}",
            json={"contents": [{"parts": [{"text": _fallback_prompt(name, address, cuisine)}]}],
                  "tools": [{"google_search": {}}],
                  "generationConfig": {"temperature": 0}},
            timeout=120,
        )
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        return parse_json_blob("".join(p.get("text", "") for p in parts))
    except Exception as e:
        print(f"    Gemini research error: {e}")
        return None


def build_row(r, result, siblings):
    """Return a CSV row dict if this result is worth surfacing, else None."""
    status = result.get("halal_status", "unverified")
    if result.get("halal_in_other_markets") not in (True, "true") and status == "unverified":
        return None
    return {
        "approved": "",
        "name": r["name"],
        "address": r["address"],
        "halal_status": status,
        "this_location_halal": result.get("this_location_halal", "unknown"),
        "this_location_evidence": result.get("this_location_evidence", ""),
        "alcohol_served": result.get("alcohol_served", "unknown"),
        "halal_in_other_markets": result.get("halal_in_other_markets", "unknown"),
        "other_market_evidence": result.get("other_market_evidence", ""),
        "brand_branches_in_db": siblings,
        "confidence": result.get("confidence", 0.0),
        "needs_call": result.get("needs_call", ""),
        "reasoning": result.get("reasoning", ""),
        "sources": " | ".join(result.get("sources", []) or []),
        "notes": "",
    }


def main():
    all_statuses = "--all-statuses" in sys.argv
    no_triage = "--no-triage" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        try:
            limit = int(sys.argv[sys.argv.index("--limit") + 1])
        except (IndexError, ValueError):
            pass
    status = None                                 # --status partial_halal → re-check partials
    if "--status" in sys.argv:
        try:
            status = sys.argv[sys.argv.index("--status") + 1]
        except IndexError:
            pass

    if not (ANTHROPIC_API_KEY or OPENAI_API_KEY or GEMINI_API_KEY):
        print("Error: need ANTHROPIC_API_KEY (preferred) / OPENAI_API_KEY / GEMINI_API_KEY in .env")
        return
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("Error: SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
        return

    use_claude = bool(ANTHROPIC_API_KEY)
    two_phase = use_claude and not no_triage
    engine = (f"Claude two-phase (triage {HAIKU_MODEL} → verify {SONNET_MODEL})" if two_phase
              else f"Claude {SONNET_MODEL}" if use_claude
              else "OpenAI gpt-4o + web_search" if OPENAI_API_KEY
              else "Gemini 2.0 + Google Search")
    print(f"=== HalalFind — National→Local Chain Inference ===\nEngine: {engine}\n")

    restaurants = fetch_restaurants(all_statuses, limit, status)

    # Resume: skip restaurants already processed in a prior (possibly interrupted) run.
    done = load_done_ids()
    pending = [r for r in restaurants if str(r["id"]) not in done]
    skipped_resume = len(restaurants) - len(pending)
    ensure_csv_header()
    if skipped_resume:
        print(f"Resuming: {skipped_resume} already done (from {os.path.basename(PROGRESS_FILE)}), "
              f"{len(pending)} remaining.")

    # Group by brand. In two-phase mode the brand is triaged ONCE; locations of
    # brands that fail triage are skipped entirely (the cost win).
    brands = {}
    for r in pending:
        brands.setdefault(normalize_chain_name(r["name"]), []).append(r)
    print(f"{len(pending)} locations across {len(brands)} distinct brands\n")

    written = 0
    triaged_out = 0
    completed = 0          # restaurants that produced a usable result (for real cost math)
    consecutive_fail = 0   # circuit breaker for network outages
    budget_stop = None     # set when the shared cap is hit — ends the run cleanly

    for bi, (brand_key, locs) in enumerate(brands.items()):
        if CREDITS_EXHAUSTED or budget_stop:
            break
        if consecutive_fail >= 5:
            print(f"\n⚠️  Aborting: {consecutive_fail} consecutive failures — network/API "
                  f"dropped. Progress saved; re-run to resume where this left off.")
            break
        display = locs[0]["name"]
        siblings = len(locs)

        if two_phase:
            print(f"[brand {bi+1}/{len(brands)}] triage: {display} ...", end=" ", flush=True)
            try:
                t = triage_brand(display)
            except budget.BudgetExceeded as e:
                # Brand NOT triaged and none of its locations marked done — resumed next run.
                budget_stop = str(e)
                print(f"\nBUDGET STOP: {e}")
                break
            time.sleep(1.5)
            if CREDITS_EXHAUSTED:
                break
            if not t:
                print("triage failed → verifying anyway")
            else:
                halal_anywhere = str(t.get("halal_anywhere", "unknown")).lower()
                is_chain = bool(t.get("is_chain", False))
                print(f"chain={is_chain}, halal_anywhere={halal_anywhere}")
                consecutive_fail = 0
                # Cuisine prior: never skip Middle Eastern / South Asian places — they're
                # usually halal, so they deserve verification even without a chain signal.
                cuisine = (locs[0].get("cuisine_type") or "").lower()
                halal_leaning = any(c in cuisine for c in HALAL_LEANING_CUISINES)
                # Skip only when there's clearly no chain-halal signal AND no cuisine prior.
                if not halal_leaning and (
                    halal_anywhere == "no" or (halal_anywhere == "unknown" and not is_chain)):
                    triaged_out += len(locs)
                    completed += len(locs)
                    for r in locs:
                        mark_done(str(r["id"]))  # researched & decided — don't repay on resume
                    continue

        # Verify each location individually (per-location accuracy preserved).
        for r in locs:
            if CREDITS_EXHAUSTED or consecutive_fail >= 5:
                break
            name, address = r["name"], r["address"]
            ctx = f"[{siblings} branches of this brand in our DB]" if siblings > 1 else ""
            print(f"    verify: {name} {ctx}...", end=" ", flush=True)
            try:
                if use_claude:
                    result = verify_location_claude(name, address, r.get("cuisine_type", ""),
                                                    f"This brand has {siblings} branch(es) in our DB." if siblings > 1 else "")
                elif OPENAI_API_KEY:
                    result = research_openai(name, address, r.get("cuisine_type", ""))
                else:
                    result = research_gemini(name, address, r.get("cuisine_type", ""))
            except budget.BudgetExceeded as e:
                # Location NOT marked done (mark_done is below) — re-verified on the next run.
                budget_stop = str(e)
                print(f"\nBUDGET STOP: {e}")
                break
            time.sleep(2)
            if CREDITS_EXHAUSTED:
                break
            if not result:
                print("no result")
                consecutive_fail += 1
                continue  # NOT marked done → will retry on resume
            consecutive_fail = 0
            completed += 1
            print(f"{result.get('halal_status','unverified')} / "
                  f"this-location:{result.get('this_location_halal','unknown')} "
                  f"(conf {result.get('confidence',0.0)})")
            row = build_row(r, result, siblings)
            if row:
                append_csv_row(row)   # incremental save — survives a mid-run stop
                written += 1
            mark_done(str(r["id"]))   # checkpoint this restaurant as finished

    if two_phase:
        print(f"\nTriage skipped {triaged_out} locations with no chain-halal signal "
              f"(saved that many Sonnet calls).")

    print(f"\nWrote {written} new per-location chain leads to {OUTPUT_FILE} "
          f"(appended; {len(load_done_ids())} total restaurants checkpointed).")
    if CREDITS_EXHAUSTED:
        print("Stopped on exhausted credits — top up and re-run the same command to resume.")
    if budget_stop:
        print(f"Stopped early (budget): {budget_stop} — re-run after raising the cap to resume.")
    print("Review, set approved=yes on confirmed rows, then import_csv.py")
    print(budget.format_summary())

    # ── Real cost report (per COMPLETED restaurant, not total attempted) ──
    if USAGE:
        total, lines = cost_summary()
        per = total / max(1, completed)
        print(f"\n--- ACTUAL COST (billed usage) ---")
        for ln in lines:
            print(ln)
        print(f"  TOTAL: ${total:.3f} for {completed} completed restaurants "
              f"= ${per:.4f}/restaurant")
        print(f"  Extrapolated to 265 restaurants: ${per*265:.2f}")


if __name__ == "__main__":
    main()

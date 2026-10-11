#!/usr/bin/env python3
"""
verify_halal_v2.py — accurate halal verification.

WHY v1 failed:
  v1 asked the model for a single `halal_status` AND baked policy into the prompt.
  - Lenient framing ("pork doesn't mean no halal") -> false POSITIVES (pork pizza = fully_halal).
  - Strict framing (collapse to one status) -> false NEGATIVES (rejected Taco Maya/US Ramen,
    which DO have halal options, because evidence was "verbal/upon request").
  The model is good at FACTS, bad at applying our POLICY in the same step, and its answer
  flips with prompt tone.

v2 design:
  1. Model extracts ONLY atomic, observable facts (+ evidence type + source). No policy, no status.
  2. Code maps facts -> status DETERMINISTICALLY via the rule (the single source of truth):
       - serves_halal_meat == no                      -> reject (not a halal listing)
       - serves_pork == no  AND whole_menu_halal==yes  -> fully_halal
       - serves_pork == yes AND serves_halal_meat==yes -> partial_halal   (the rule)
       - anything unknown on a load-bearing axis        -> call  (publish-only-known rule)
  3. Evidence gating: weak evidence (verbal-only / single directory / "upon request") can never
     yield fully_halal — it caps at partial, and pork-unknown+weak -> call.
  4. Dual independent passes for the PUBLISH decision; only act if both agree. Disagreement -> call.
     This is what kills the flip-flop: a label only survives if it's stable across runs.

Public API:
  facts = extract_facts(name, addr)          # one model pass -> dict of atomic facts
  status, why = decide(facts)                # pure function, no I/O
  result = verify(name, addr, passes=2)      # full pipeline w/ self-consistency
"""
from __future__ import annotations
import os, re, json, time, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

AK = os.environ.get("ANTHROPIC_API_KEY")
SONNET = "claude-sonnet-5-5"

# ---- 1. FACT EXTRACTION (model): atomic, observable, no policy ---------------
FACTS_PROMPT = (
    "Research the restaurant below with web search and report ONLY observable facts. "
    "Do NOT decide whether it qualifies as 'halal' for any app — just report what is true.\n\n"
    "Restaurant: {name}\nAddress: {addr}\n\n"
    "Search its OWN menu/website first (most reliable), then Zabihah, then reviews/Reddit. "
    "Weight the restaurant's own menu and any certification far above a third-party directory "
    "merely listing it. The bare word 'halal' near a listing is NOT evidence.\n\n"
    "Report each fact with the STRENGTH of evidence behind it:\n"
    "  serves_pork:        yes | no | unknown   (does the menu include pork/bacon/ham/lardo etc.?)\n"
    "  serves_halal_meat:  yes | no | unknown   (is there halal/zabiha meat, even one dish?)\n"
    "  whole_menu_halal:   yes | no | unknown   (is the ENTIRE menu halal & pork-free?)\n"
    "  serves_alcohol:     yes | no | unknown\n"
    "  evidence:           certification | owner_or_staff_statement | menu_marked | "
    "reviews_describe | directory_listing | verbal_or_upon_request | none\n"
    "  cuisine:            short cuisine label\n\n"
    'Return STRICT JSON only: {{"serves_pork":"..","serves_halal_meat":"..","whole_menu_halal":"..",'
    '"serves_alcohol":"..","evidence":"..","cuisine":"..","confidence":0.0-1.0,'
    '"summary":"1 sentence","source":"url"}}'
)

STRONG_EVIDENCE = {"certification", "owner_or_staff_statement", "menu_marked", "reviews_describe"}
WEAK_EVIDENCE = {"directory_listing", "verbal_or_upon_request", "none"}


def _call(prompt, max_uses=4):
    if not AK:
        return None
    for _ in range(3):
        try:
            r = requests.post("https://api.anthropic.com/v1/messages",
                headers={"x-api-key": AK, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": SONNET, "max_tokens": 2000,   # thinking counts toward max_tokens
                      "output_config": {"effort": "low"},
                      "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": max_uses}],
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=150)
            if r.status_code != 200:
                time.sleep(2); continue
            d = r.json()
            if d.get("stop_reason") == "pause_turn":     # incomplete web-search turn -> retry
                time.sleep(1); continue
            t = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
            m = re.search(r"\{.*\}", t, re.DOTALL)
            if m:
                return json.loads(m.group(0))
        except Exception as e:
            print("    call err:", e); time.sleep(2)
    return None


def extract_facts(name, addr=""):
    return _call(FACTS_PROMPT.format(name=name, addr=addr or ""))


# ---- 2. DECISION (pure code): the rule is the single source of truth ----------
def decide(f):
    """facts dict -> (status, reason). status in fully_halal|partial_halal|call|reject."""
    if not f:
        return "call", "no facts (model returned nothing) — needs a human/phone check"
    pork = f.get("serves_pork", "unknown")
    halal = f.get("serves_halal_meat", "unknown")
    whole = f.get("whole_menu_halal", "unknown")
    ev = f.get("evidence", "none")
    strong = ev in STRONG_EVIDENCE

    # No halal meat at all -> not a halal listing.
    if halal == "no":
        return "reject", f"no halal meat (evidence={ev})"
    # Pork on the menu -> AT MOST partial, and only with a confirmed halal option (the rule).
    if pork == "yes":
        if halal == "yes":
            return "partial_halal", f"serves pork + confirmed halal option (evidence={ev})"
        return "call", f"serves pork, halal option not confirmed (halal={halal}) — call to confirm"
    # No pork.
    if pork == "no":
        if whole == "yes" and halal == "yes" and strong:
            return "fully_halal", f"no pork, whole menu halal, strong evidence ({ev})"
        if halal == "yes":
            # halal but can't confirm whole-menu/pork-free strongly -> don't over-claim
            return "partial_halal", f"no pork seen, halal meat present, but whole-menu/evidence not strong ({ev})"
        return "call", f"no pork but halal meat unconfirmed (halal={halal}) — call"
    # pork unknown -> publish-only-known: never publish as fully on unknown pork.
    if halal == "yes" and strong and whole == "yes":
        return "partial_halal", f"pork unknown but strong all-halal evidence ({ev}); capped at partial"
    return "call", f"pork unknown / evidence weak (halal={halal}, evidence={ev}) — call to confirm"


# ---- 3. PIPELINE: dual-pass self-consistency for stable labels ----------------
def verify(name, addr="", passes=2):
    """Run `passes` independent fact extractions; only commit to a status if they AGREE.
    Disagreement (the flip-flop signature) -> 'call'. Returns dict."""
    results = []
    for _ in range(passes):
        f = extract_facts(name, addr)
        s, why = decide(f)
        results.append((s, why, f))
    statuses = [s for s, _, _ in results]
    agree = len(set(statuses)) == 1
    if agree:
        final = statuses[0]
        note = "consistent across passes"
    else:
        # unstable -> the exact case the user said to call. Don't publish a coin-flip.
        final = "call"
        note = f"passes disagreed {statuses} -> call (unstable)"
    return {"name": name, "status": final, "agree": agree, "passes": statuses,
            "note": note, "facts": results[0][2], "reason": results[0][1]}


if __name__ == "__main__":
    import sys
    nm = " ".join(sys.argv[1:]) or "Taco Maya Chicago"
    out = verify(nm, passes=2)
    print(json.dumps(out, indent=2))

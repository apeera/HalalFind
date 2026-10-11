#!/usr/bin/env python3
"""
reverify_pork_cuisines.py — enforce the rule:
  pork on the menu => AT MOST partial_halal, and ONLY if it has confirmed halal offerings.
  pork + no confirmable halal offering => REMOVE from DB (route to call list).
  fully_halal is allowed ONLY if the place serves NO pork at all.

Re-verifies a set of suspect rows (pork-typical cuisines that got published as halal by
the old lenient web-verify). Strict, skeptical, pork-specific prompt. Anything it can't
firmly confirm is NOT left published — it's removed and call-listed (publish-only-known rule).

Usage: python3 reverify_pork_cuisines.py            # dry-run, prints verdicts
       python3 reverify_pork_cuisines.py --apply    # apply downgrades/removals
"""
from __future__ import annotations
import os, sys, re, csv, json, time, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
AK = os.environ.get("ANTHROPIC_API_KEY")
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
SONNET = "claude-sonnet-5-5"
APPLY = "--apply" in sys.argv
CALLS = "call_sheet_pork_recheck.csv"
KN = "known_not_halal.csv"
OUT = "pork_reverify_verdicts.csv"

STRICT = (
    "You are auditing whether a Chicago-area restaurant may be labeled halal, under a STRICT rule:\n"
    "  - 'fully_halal' is allowed ONLY if the restaurant serves NO PORK anywhere on its menu AND its meat is halal.\n"
    "  - If it serves pork at all, the BEST it can be is 'partial_halal', and ONLY if it also has a CONFIRMED halal meat option.\n"
    "  - If it serves pork and you cannot CONFIRM a halal option, it must NOT be listed at all.\n\n"
    "Restaurant: {name}\nAddress: {addr}\n\n"
    "Use web search (its own menu/site, reviews, Zabihah, Reddit). Be skeptical: the mere word "
    "'halal' appearing near a listing is NOT confirmation. Many Mexican/Thai/Vietnamese/sushi/BBQ "
    "places that show up on halal lists actually serve pork and have no halal meat — those must be rejected.\n\n"
    "Decide:\n"
    "  serves_pork: yes | no | unknown\n"
    "  halal_option_confirmed: yes | no | unknown  (is there REAL evidence of a halal meat option?)\n"
    "  whole_menu_halal: yes | no | unknown  (is the ENTIRE menu pork-free and halal-sourced?)\n\n"
    "Then set verdict strictly from those:\n"
    "  - whole_menu_halal=yes (and serves_pork=no) -> status 'fully_halal'\n"
    "  - serves_pork=yes AND halal_option_confirmed=yes -> status 'partial_halal'\n"
    "  - otherwise -> status 'reject' (cannot confirm / pork with no halal option)\n\n"
    'Return STRICT JSON only: {{"serves_pork":"yes|no|unknown","halal_option_confirmed":"yes|no|unknown",'
    '"whole_menu_halal":"yes|no|unknown","status":"fully_halal|partial_halal|reject",'
    '"confidence":0.0-1.0,"reasoning":"1-2 sentences","sources":["url"]}}'
)

def strict_verify(name, addr):
    if not AK:
        return None
    prompt = STRICT.format(name=name, addr=addr or "")
    for attempt in range(3):
        try:
            r = requests.post("https://api.anthropic.com/v1/messages",
                headers={"x-api-key": AK, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": SONNET, "max_tokens": 2000,   # thinking counts toward max_tokens
                      "output_config": {"effort": "low"},
                      "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 4}],
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=150)
            if r.status_code != 200:
                time.sleep(2); continue
            data = r.json()
            if data.get("stop_reason") == "pause_turn":   # incomplete web-search turn -> retry
                time.sleep(1); continue
            txt = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            m = re.search(r"\{.*\}", txt, re.DOTALL)
            if m:
                return json.loads(m.group(0))
        except Exception as e:
            print("    err:", e); time.sleep(2)
    return None

def main():
    sus = json.load(open("/tmp/sus.json"))
    # de-dupe by id; keep one verdict per unique name+id
    print(f"re-verifying {len(sus)} suspect rows (strict pork rule){' — DRY RUN' if not APPLY else ' — APPLYING'}\n")
    verdicts = []
    cache = {}   # name -> verdict (same chain appears as dupes; verify once)
    for r in sus:
        nm = r["name"]; rid = r["id"]; cur = r["halal_status"]
        key = re.sub(r'[^a-z0-9]', '', nm.lower())
        v = cache.get(key) or strict_verify(nm, "")
        cache[key] = v
        if not v:
            print(f"  {nm[:30]:30} {cur:13} -> NO RESULT (leave, manual)"); continue
        new = v.get("status")
        action = "keep"
        if new == "fully_halal" and cur != "fully_halal":
            action = "upgrade->fully"
        elif new == "partial_halal" and cur == "fully_halal":
            action = "DOWNGRADE->partial"
        elif new == "reject":
            action = "REMOVE+call"
        elif new == cur:
            action = "keep"
        else:
            action = f"set->{new}"
        print(f"  {nm[:30]:30} {cur:13}-> {new:13} [{action}] pork={v.get('serves_pork')} halalopt={v.get('halal_option_confirmed')}")
        verdicts.append({"id": rid, "name": nm, "old": cur, "new": new, "action": action,
                         "pork": v.get("serves_pork"), "halal_opt": v.get("halal_option_confirmed"),
                         "reason": (v.get("reasoning") or "")[:160]})
        if APPLY:
            if action == "REMOVE+call":
                requests.delete(f"{URL}/rest/v1/restaurants?id=eq.{rid}", headers=HW, timeout=20)
                with open(CALLS, "a", newline="") as f:
                    w = csv.writer(f)
                    if f.tell() == 0: w.writerow(["priority", "name", "reason"])
                    w.writerow(["MED (pork cuisine, unconfirmed halal)", nm, v.get("reasoning", "")[:140]])
                with open(KN, "a") as f:
                    f.write(f'"{nm}","","pork cuisine, halal not confirmable — strict reverify 2026-06-20","strict_audit","2026-06-20"\n')
            elif action.startswith("DOWNGRADE") or action.startswith("set->") or action.startswith("upgrade"):
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{rid}", headers=HW,
                               json={"halal_status": new,
                                     "notes": f"Strict pork re-verify 2026-06-20: {v.get('reasoning','')[:150]}"}, timeout=20)
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "name", "old", "new", "action", "pork", "halal_opt", "reason"])
        w.writeheader(); w.writerows(verdicts)
    rm = sum(1 for v in verdicts if v["action"] == "REMOVE+call")
    dn = sum(1 for v in verdicts if v["action"].startswith("DOWNGRADE"))
    print(f"\n=== {len(verdicts)} verdicts | remove+call: {rm} | downgrade->partial: {dn} | verdicts -> {OUT} ===")
    if not APPLY:
        print("DRY RUN — re-run with --apply to enact.")

if __name__ == "__main__":
    main()

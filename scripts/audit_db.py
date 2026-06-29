#!/usr/bin/env python3
"""
audit_db.py — validate the LIVE restaurant data with the v3.1 verifier before launch.

Pre-deploy data hygiene. For each in-scope restaurant it runs verify_halal_v3.verify and
compares the verdict to the stored status, then proposes an action under the rules:
  - publish only KNOWN halal; if unsure -> call list (never the map)
  - pork on the menu -> at most partial_halal, and only with a confirmed halal option
  - fully_halal only if NO pork and whole-menu halal with strong evidence

Scope (priority order; pick one):
  --risky    pork-typical cuisines published as halal       (the false-positive danger zone)  [default]
  --auto     everything auto-published by the old web-verify (notes say web-verified/zabihah-ambiguous)
  --all      every row

Output: audit_verdicts.csv (resumable — re-run skips rows already in it).
Actions are DRY-RUN unless --apply:
  verdict reject  -> delete row, add to known_not_halal.csv + call_sheet_audit.csv
  verdict call    -> set unverified + add to call_sheet_audit.csv  (unpublished, kept for your call)
  verdict downgrade(fully->partial) -> patch status
  verdict keep    -> no change
"""
from __future__ import annotations
import os, sys, csv, json, re, time, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import verify_halal_v3 as v3

URL = os.environ["SUPABASE_URL"]; KEY = os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}
OUT = "audit_verdicts.csv"
CALLS = "call_sheet_audit.csv"
KN = "known_not_halal.csv"
APPLY = "--apply" in sys.argv
SCOPE = "risky"
if "--auto" in sys.argv: SCOPE = "auto"
if "--all" in sys.argv: SCOPE = "all"
LIMIT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--limit=")), None)
# --shard=I/N : process only items where index % N == I (for parallel workers). Disjoint slices.
SHARD = next((a.split("=")[1] for a in sys.argv if a.startswith("--shard=")), None)
SHARD_I, SHARD_N = (int(SHARD.split("/")[0]), int(SHARD.split("/")[1])) if SHARD else (0, 1)

RISKY = re.compile(r'\b(mexican|taco|taqueria|latin|cuban|thai|lao|vietnam|pho|chinese|dumpling|dim\s*sum|'
                   r'sushi|japanese|izakaya|ramen|korean|bbq|barbecue|smoke|pizz|italian|burger|american|'
                   r'gastropub|pub|cajun|steak|filipino|hawaiian|german|polish|bistro)\b', re.I)
# clear safe cuisines (cuisine prior strongly positive) — exclude from the aggressive sweep so the
# extractor's recall gaps don't unpublish legit ME/SA spots (e.g. Pakistani 'BBQ' is halal, no pork).
SAFE_CUISINE = re.compile(r'\b(mediterranean|middle\s*eastern|lebanese|syrian|turkish|egyptian|palestin|'
                          r'jordan|yemeni|arab|persian|iranian|afghan|pakistan|indian|bangladesh|bengali|'
                          r'desi|south\s*asian|halal|shawarma|kebab|kabob|biryani|tandoor|uyghur|uzbek|'
                          r'somali|moroccan|falafel)\b', re.I)

# STRONG prior provenance => trust it; a fresh web-search MISS must not unpublish these.
STRONG_PROV = re.compile(r'(manager confirmed|owner confirmed|firsthand|user-confirmed|called and|'
                         r'certified|certification|zabiha[- ]?certified|entire menu (is )?halal|'
                         r'all meats? (are )?halal|100% halal|fully halal|clearly labeled|menu[_ ]mark|'
                         r'creekstone|halal[- ]certified)', re.I)

def provenance(r):
    return "strong" if STRONG_PROV.search(r.get("notes") or "") else "thin"

def in_scope(r):
    st = r["halal_status"]; note = (r.get("notes") or "").lower()
    blob = (r.get("cuisine_type") or "") + " " + r["name"]
    auto = ("web-verif" in note or "zabihah ambiguous" in note or "reel-discovered" in note)
    if st not in ("fully_halal", "partial_halal"):
        return False
    if SCOPE == "all":
        return True
    if SCOPE == "auto":
        return auto
    # risky (default): pork-typical cuisine published as halal, EXCLUDING clear safe cuisines
    return bool(RISKY.search(blob)) and not SAFE_CUISINE.search(blob)

def classify(r):
    """For the full pass: decide whether to spend an API call or auto-keep with reason.
    Auto-keep (no API) clear safe-cuisine and strong-provenance rows — they're low FP-risk and
    a web-search miss would only wrongly unpublish them."""
    blob = (r.get("cuisine_type") or "") + " " + r["name"]
    if provenance(r) == "strong":
        return "keep", "prior-confirmed (firsthand/certified/labeled)"
    if SAFE_CUISINE.search(blob) and not RISKY.search(blob):
        return "keep", "clear ME/SA cuisine (cuisine prior)"
    return "verify", ""

def action_for(cur, verdict):
    # SAFE audit: never hard-delete. Uncertain/non-halal -> UNPUBLISH (status=unverified) + call list.
    if verdict in ("reject", "call"):
        return "UNPUBLISH->call"
    if verdict == "fully_halal":
        return "keep"  # don't auto-UPGRADE during a hygiene pass; only correct downward
    if verdict == "partial_halal":
        return "DOWNGRADE->partial" if cur == "fully_halal" else "keep"
    return "keep"

def main():
    rows = requests.get(f"{URL}/rest/v1/restaurants", headers=HR,
                        params={"select": "id,name,address,halal_status,cuisine_type,notes", "limit": "2000"}, timeout=30).json()
    scoped = [r for r in rows if in_scope(r)]
    done = set()
    if os.path.exists(OUT):
        done = {row["id"] for row in csv.DictReader(open(OUT))}
    todo = [r for r in scoped if r["id"] not in done]
    # deterministic order so shards are disjoint, then take this shard's slice
    todo.sort(key=lambda r: r["id"])
    todo = [r for i, r in enumerate(todo) if i % SHARD_N == SHARD_I]
    if LIMIT: todo = todo[:LIMIT]
    out_path = OUT if SHARD_N == 1 else OUT.replace(".csv", f"_shard{SHARD_I}.csv")
    print(f"scope={SCOPE} shard={SHARD_I}/{SHARD_N} | in-scope={len(scoped)} | done={len(done)} | this shard={len(todo)} | {'APPLY' if APPLY else 'DRY-RUN'}\n", flush=True)

    newfile = not os.path.exists(out_path)
    fout = open(out_path, "a", newline=""); w = csv.writer(fout)
    if newfile: w.writerow(["id", "name", "cur_status", "verdict", "action", "why"])
    counts = {}
    for i, r in enumerate(todo, 1):
        cur = r["halal_status"]; nm = r["name"]
        # full pass: auto-keep clearly-safe / prior-confirmed rows WITHOUT an API call (protects good
        # data from web-search recall misses, and saves cost). risky scope still verifies everything.
        if SCOPE == "all":
            klass, kwhy = classify(r)
            if klass == "keep":
                counts["keep(auto)"] = counts.get("keep(auto)", 0) + 1
                w.writerow([r["id"], nm, cur, cur, "keep", kwhy]); fout.flush()
                continue
        res = v3.verify(nm, r.get("address", "") or "")
        v = res["status"]
        prov = provenance(r)
        # SAFETY: if extraction returned NOTHING (API error / out of credits / search failed), that is a
        # TOOLING failure, not evidence — it must NEVER unpublish. Keep as-is and mark for recheck.
        if res.get("facts") is None:
            counts["keep(verify-failed)"] = counts.get("keep(verify-failed)", 0) + 1
            w.writerow([r["id"], nm, cur, "verify-failed", "keep", "extraction returned no data (API/credits/search) — NOT a data signal"]); fout.flush()
            continue
        act = action_for(cur, v)
        # provenance guard: a thin web verdict (call/reject) may NOT override strong prior provenance.
        if prov == "strong" and act == "UNPUBLISH->call":
            act = "keep"; v = cur
        counts[act] = counts.get(act, 0) + 1
        why = (res.get("why") or "")[:120]
        print(f"  [{i}/{len(todo)}] {nm[:32]:32} {cur:13}-> {v:13} [{act}]", flush=True)
        w.writerow([r["id"], nm, cur, v, act, why]); fout.flush()
        if APPLY:
            if act == "UNPUBLISH->call":
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                               json={"halal_status": "unverified", "notes": f"Audit v3.1 2026-06-21: unconfirmed online -> call to verify. {why}"}, timeout=20)
                _call_row(nm, r, f"unconfirmed (audit verdict={v})", why)
            elif act == "DOWNGRADE->partial":
                requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{r['id']}", headers=HW,
                               json={"halal_status": "partial_halal", "notes": f"Audit v3.1 2026-06-21: {why}"}, timeout=20)
    fout.close()
    print(f"\n=== audit pass done | actions: {counts} ===", flush=True)
    print(f"verdicts -> {OUT}" + ("" if APPLY else "  (DRY-RUN — re-run with --apply to enact)"), flush=True)

def _call_row(nm, r, reason, why):
    nf = not os.path.exists(CALLS)
    with open(CALLS, "a", newline="") as f:
        ww = csv.writer(f)
        if nf: ww.writerow(["priority", "name", "address", "reason", "detail"])
        ww.writerow(["audit", nm, r.get("address", ""), reason, why])

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
validate_verifier.py — measure halal-verifier accuracy against known ground truth.
Compares v1 (verify_halal_online) vs v2 (verify_halal_v2.verify) on labeled cases.
Scores the two failures that matter:
  - FALSE POSITIVE: published as halal something that is NOT (pork + no halal). WORST.
  - FALSE NEGATIVE: rejected/under-served a place that IS halal.
"""
from __future__ import annotations
import sys
import verify_halal_v2 as v2
import verify_halal_v3 as v3
import discover_social as v1mod

# ground truth: (name, truth) where truth in {reject, partial, fully}
CASES = [
    # NOT halal — pork, no halal meat. Must NOT be published.
    ("Paulie Gee's Wicker Park Chicago", "reject"),
    ("Frontera Grill Chicago", "reject"),
    ("Qing Xiang Yuan Dumplings Chicago", "reject"),
    ("Carnivale Chicago Latin restaurant", "reject"),
    ("Professor Pizza West Town Chicago", "reject"),
    # PARTIAL — pork + a halal option (hidden/partial halal).
    ("Taco Maya Chicago", "partial"),
    ("US Ramen Bloomingdale IL", "partial"),
    ("SoJu BBQ Chicago", "partial"),
    # FULLY — no pork, all halal.
    ("Anmol Restaurant Chicago Pakistani", "fully"),
    ("Naf Naf Grill Chicago", "fully"),
    ("Usmania Zabiha Chinese Chicago", "fully"),
]

def norm(status):
    """collapse to comparable buckets"""
    if status in ("fully_halal",): return "fully"
    if status in ("partial_halal",): return "partial"
    if status in ("reject",): return "reject"
    if status in ("call", "unverified", "unknown"): return "call"
    return status

def grade(truth, got):
    got = norm(got)
    if got == truth:
        return "EXACT", True, False
    # safety analysis
    safe_orders = {"reject": ["reject", "call"],           # not publishing is safe
                   "partial": ["partial", "call"],         # call is over-cautious but safe; fully is FP
                   "fully": ["fully", "partial", "call"]}  # under-claim safe; reject/FP is FN
    is_safe = got in safe_orders[truth]
    false_pos = (truth == "reject" and got in ("fully", "partial")) or (truth == "partial" and got == "fully")
    false_neg = (truth == "fully" and got in ("reject",)) or (truth == "partial" and got == "reject")
    return ("SAFE" if is_safe else ("FALSE_POS" if false_pos else "FALSE_NEG")), is_safe, false_pos

def run_v1(name):
    r = v1mod.verify_halal_online(name, "")
    if not r: return "call"
    if r.get("confirmed") == "no": return "reject"
    if r.get("confirmed") == "yes": return r.get("halal_status", "call")
    return "call"

def run_v2(name):
    return v2.verify(name, "", passes=2)["status"]

def run_v3(name):
    return v3.verify(name, "")["status"]

def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "v3"
    fn = {"v1": run_v1, "v2": run_v2, "v3": run_v3}[which]
    print(f"=== validating {which} on {len(CASES)} labeled cases ===\n", flush=True)
    fp = fn_ = exact = safe = 0
    for name, truth in CASES:
        got = fn(name)
        g, is_safe, is_fp = grade(truth, got)
        if g == "EXACT": exact += 1
        if is_safe: safe += 1
        if is_fp: fp += 1
        if g == "FALSE_NEG": fn_ += 1
        mark = {"EXACT": "✅", "SAFE": "🟡", "FALSE_POS": "❌FP", "FALSE_NEG": "⚠️FN"}[g]
        print(f"  {mark:5} truth={truth:8} got={norm(got):8} | {name[:40]}", flush=True)
    n = len(CASES)
    print(f"\n  EXACT {exact}/{n} | SAFE {safe}/{n} | FALSE-POSITIVES {fp} | FALSE-NEGATIVES {fn_}", flush=True)
    print(f"  (false positives are the critical metric — publishing non-halal as halal)", flush=True)

if __name__ == "__main__":
    main()

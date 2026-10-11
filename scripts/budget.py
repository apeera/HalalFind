#!/usr/bin/env python3
"""
budget.py — one shared spend ledger + a HARD cap for every paid pipeline call.

Why: the discovery/verification scripts each bill three metered services
(Apify actor runs, Google Places SKUs, Claude tokens + web searches). None of
them knew about the others, so "don't spend more than $X tonight" could not be
enforced. This module is the single place that knows the running total.

Design:
  * Ledger file: scripts/budget_ledger.json (gitignored — *.json). Every paid
    call appends {ts, source, usd, note}. Reads/writes are file-locked so the
    scripts that refresh_data.py runs as subprocesses share one total safely.
  * A run has a cap. `begin_run(cap)` archives old entries and starts counting
    from zero; `spent()`/`remaining()` describe the current run.
  * `reserve(source, usd)` — call BEFORE a paid call with the *estimated* cost.
    Raises BudgetExceeded when the estimate would push the run over the cap.
    `charge(source, usd)` — call AFTER, with the real (or best-estimate) cost.
  * Estimates are deliberately conservative (rounded UP). Apify is reconciled
    against the account's real monthly usage at step boundaries
    (`apify_usage_usd()`), so the ledger converges on billed truth.

Usage from any script:
    import budget
    budget.reserve("places", budget.PRICES["places_details_pro"])   # may raise
    ... do the call ...
    budget.charge("places", budget.PRICES["places_details_pro"], "details Naf Naf")

Environment:
    REFRESH_BUDGET_USD   default cap for a new run (default 50)
    BUDGET_LEDGER        override ledger path (tests)
"""
from __future__ import annotations
import os
import json
import time
import fcntl
import datetime
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CAP = float(os.environ.get("REFRESH_BUDGET_USD", "50"))


def _ledger_path() -> str:
    return os.environ.get("BUDGET_LEDGER") or os.path.join(HERE, "budget_ledger.json")


class BudgetExceeded(RuntimeError):
    """Raised when a reserve/charge would exceed the run's cap. Callers stop cleanly."""

    def __init__(self, source: str, usd: float, spent: float, cap: float):
        self.source, self.usd, self.spent, self.cap = source, usd, spent, cap
        super().__init__(
            f"budget cap ${cap:.2f} reached: spent ${spent:.2f}, "
            f"{source} needs ${usd:.2f} more"
        )


# ── Unit prices (USD). Rounded UP a little so estimates err on the safe side. ──
# Google Places API (New) SKUs, per call (list price, no free-tier discount):
#   Text Search  ID-only field mask  → free
#   Text Search  Pro  (name/address/location/types)      → $0.032
#   Place Details Essentials (id/location/address/types)  → $0.005
#   Place Details Pro (hours, website, phone, status)     → $0.017
#   Place Details Enterprise (reviews, summaries, price)  → $0.020
#   Photo media                                           → $0.007
# Apify: actor runs are billed by compute + residential proxy; a hashtag pull of
#   50–300 posts costs ~$0.10–$0.40. We estimate $0.35/run, then reconcile with
#   the real monthly-usage counter.
PRICES = {
    "places_text_search_id_only": 0.0,
    "places_text_search_pro": 0.032,
    "places_details_essentials": 0.005,
    "places_details_pro": 0.017,
    "places_details_enterprise": 0.020,
    "places_photo": 0.007,
    "apify_actor_run": 0.35,
    "web_search": 0.01,
}
# Claude, per-million tokens (input, output). Matches discover_social.PRICES.
CLAUDE_PRICES = {
    # Current generation (2026-10). Haiku 5.5 base tier (<=100K-token prompts).
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0),
    # Previous generation — kept so old ledger notes still price correctly.
    "claude-haiku-4-5-20251001": (1.0, 5.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-opus-4-6": (15.0, 75.0),
}
# Rough per-restaurant cost of one verify_halal_v3 pass (extract + optional refute,
# each with up to 4 web searches). Measured ~$0.145 avg; cap at $0.30 for reserve().
V3_VERIFY_EST = 0.30


# ── Ledger I/O ────────────────────────────────────────────────────────────────

def _empty() -> dict:
    return {"cap": DEFAULT_CAP, "run_started": None, "entries": [], "history": []}


def _read_file(path: str) -> dict:
    if not os.path.exists(path):
        return _empty()
    with open(path) as fh:
        raw = fh.read()
    return json.loads(raw) if raw.strip() else _empty()


@contextmanager
def _lockfile(shared: bool):
    """flock on a sidecar .lock file: exclusive for writers, shared for readers.
    The ledger itself is replaced atomically (tmp + os.replace), so a reader can
    never observe a half-written file even if it skipped the lock."""
    path = _ledger_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


@contextmanager
def _locked():
    """Exclusive lock around a read-modify-write of the ledger; atomic write."""
    path = _ledger_path()
    with _lockfile(shared=False):
        data = _read_file(path)
        yield data
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w") as fh:
            json.dump(data, fh, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)


def load() -> dict:
    with _lockfile(shared=True):
        return _read_file(_ledger_path())


# A spending window auto-expires so a capped weekly run can never leave the ledger
# "full" and silently starve the daily cron for six days. Any standalone script that
# touches the ledger after WINDOW_HOURS gets a fresh window at DEFAULT_CAP.
WINDOW_HOURS = float(os.environ.get("BUDGET_WINDOW_HOURS", "20"))


def _window_expired(d: dict) -> bool:
    rs = d.get("run_started")
    if not rs:
        return bool(d.get("entries"))     # entries without a start stamp: stale
    try:
        started = datetime.datetime.fromisoformat(rs)
    except ValueError:
        return True
    return (datetime.datetime.now() - started).total_seconds() > WINDOW_HOURS * 3600


def _ensure_window() -> dict:
    d = load()
    if _window_expired(d):
        return begin_run(DEFAULT_CAP)
    return d


def begin_run(cap: float | None = None) -> dict:
    """Start a fresh spending window. Previous entries move to history."""
    with _locked() as d:
        if d["entries"]:
            d["history"].append({
                "run_started": d.get("run_started"),
                "cap": d.get("cap"),
                "spent": round(sum(e["usd"] for e in d["entries"]), 4),
                "entries": d["entries"],
            })
            d["history"] = d["history"][-20:]   # keep the last 20 runs
        d["entries"] = []
        d["cap"] = float(cap if cap is not None else DEFAULT_CAP)
        d["run_started"] = datetime.datetime.now().isoformat(timespec="seconds")
        return dict(d)


def cap() -> float:
    return float(_ensure_window().get("cap", DEFAULT_CAP))


def spent(source: str | None = None) -> float:
    d = _ensure_window()
    return round(sum(e["usd"] for e in d["entries"] if source is None or e["source"] == source), 4)


def remaining() -> float:
    return round(cap() - spent(), 4)


def fits(usd: float) -> bool:
    return spent() + usd <= cap() + 1e-9


def reserve(source: str, usd: float) -> None:
    """Pre-flight check for an upcoming paid call. Raises BudgetExceeded if it won't fit.
    Check-then-act, not atomic across processes/threads: at the boundary a few callers
    can pass together and overshoot by up to (workers x unit price). charge() records
    that overshoot truthfully, and the next reserve() stops everyone."""
    s, c = spent(), cap()
    if s + usd > c + 1e-9:
        raise BudgetExceeded(source, usd, s, c)


def charge(source: str, usd: float, note: str = "", enforce: bool = True) -> float:
    """Record a spend. Returns the new run total. With enforce=True (default), raises
    BudgetExceeded AFTER recording when the cap is crossed — the overshoot is kept in
    the ledger so the report is truthful."""
    _ensure_window()
    with _locked() as d:
        d["entries"].append({
            "ts": time.time(),
            "source": source,
            "usd": round(float(usd), 6),
            "note": (note or "")[:120],
        })
        total = sum(e["usd"] for e in d["entries"])
        c = float(d.get("cap", DEFAULT_CAP))
    if enforce and total > c + 1e-9:
        raise BudgetExceeded(source, usd, total, c)
    return round(total, 4)


def charge_claude(model: str, response_json: dict, note: str = "") -> float:
    """Bill a raw /v1/messages response: tokens at the model's price + $0.01 per web search."""
    u = (response_json or {}).get("usage", {}) or {}
    inp, out = CLAUDE_PRICES.get(model, (3.0, 15.0))
    ws = (u.get("server_tool_use", {}) or {}).get("web_search_requests", 0) or 0
    usd = (u.get("input_tokens", 0) * inp + u.get("output_tokens", 0) * out) / 1e6
    # prompt caching (zero today; billed if it is ever enabled): writes 1.25x, reads 0.1x
    usd += ((u.get("cache_creation_input_tokens", 0) or 0) * inp * 1.25
            + (u.get("cache_read_input_tokens", 0) or 0) * inp * 0.10) / 1e6
    usd += ws * PRICES["web_search"]
    return charge("claude", usd, note or model, enforce=False)


def replace_source(source: str, real_usd: float, note: str = "") -> None:
    """Reconcile: collapse every entry for `source` in the current run into one entry
    holding the REAL billed amount (e.g. Apify's monthly-usage delta)."""
    with _locked() as d:
        d["entries"] = [e for e in d["entries"] if e["source"] != source]
        d["entries"].append({"ts": time.time(), "source": source,
                             "usd": round(float(real_usd), 6),
                             "note": (note or "reconciled to billed usage")[:120]})


def summary() -> dict:
    d = load()
    per = {}
    for e in d["entries"]:
        p = per.setdefault(e["source"], {"usd": 0.0, "calls": 0})
        p["usd"] += e["usd"]
        p["calls"] += 1
    for p in per.values():
        p["usd"] = round(p["usd"], 4)
    total = round(sum(p["usd"] for p in per.values()), 4)
    return {"cap": float(d.get("cap", DEFAULT_CAP)), "spent": total,
            "remaining": round(float(d.get("cap", DEFAULT_CAP)) - total, 4),
            "run_started": d.get("run_started"), "by_source": per}


def format_summary() -> str:
    s = summary()
    lines = [f"Budget: ${s['spent']:.2f} spent of ${s['cap']:.2f} cap "
             f"(${s['remaining']:.2f} left) — run started {s['run_started'] or 'n/a'}"]
    for src, p in sorted(s["by_source"].items(), key=lambda kv: -kv[1]["usd"]):
        lines.append(f"  {src:<10} {p['calls']:>5} calls  ${p['usd']:.3f}")
    return "\n".join(lines)


# ── Apify real usage (for reconciliation + preflight) ────────────────────────

def apify_usage_usd(token: str, timeout: int = 20) -> dict | None:
    """Return {"used": monthly usage USD, "limit": monthly limit USD, "plan": name} or None
    when the endpoint is unreachable. Used to (a) tell the user whether the account
    still has room before a run and (b) reconcile our per-run estimate to billed truth."""
    if not token:
        return None
    try:
        import requests
        r = requests.get("https://api.apify.com/v2/users/me/limits",
                         params={"token": token}, timeout=timeout)
        if r.status_code != 200:
            return None
        d = r.json().get("data", {}) or {}
        cur, lim = d.get("current", {}) or {}, d.get("limits", {}) or {}
        return {"used": float(cur.get("monthlyUsageUsd") or 0.0),
                "limit": float(lim.get("maxMonthlyUsageUsd") or 0.0),
                "plan": (d.get("monthlyUsage") or {}).get("plan") or d.get("plan") or ""}
    except Exception:
        return None


if __name__ == "__main__":
    print(format_summary())

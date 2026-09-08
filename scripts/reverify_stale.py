#!/usr/bin/env python3
"""
reverify_stale.py — the FRESHNESS MOAT: re-verify PUBLISHED rows whose verification
has gone stale, so "verified" never quietly means "verified 14 months ago".

Restaurants change hands, change suppliers and drop halal. Competitors (Zabihah,
Google, Yelp) list self-identified halal and never re-check it. Re-checking on a
rolling window is the cheap half of the moat: coverage x FRESHNESS x density.

Scope: rows with halal_status in (fully_halal, partial_halal) whose
`last_verified_date` is older than --days (default 180). A NULL last_verified_date
counts as stale and sorts first, tie-broken on `updated_at`. Oldest first, --limit
rows per run (default 40) so a cron pass is bounded and cheap.

Verdict semantics are DELIBERATELY CONSERVATIVE. A wrong downgrade hurts users
(a real halal spot disappears); a missed downgrade is only staleness, and the
next window catches it. So:

  verified_by == 'manual'      -> SKIP entirely. The founder confirmed in person;
                                  an LLM never overrides firsthand ground truth.
  facts is None (tooling fail) -> KEEP, NOT marked done. Retried next run.

  row fully_halal:
    v3 fully_halal   -> KEEP,  stamp last_verified_date=today
    v3 partial_halal -> DOWNGRADE to partial_halal (+halal_dishes from the named
                        item), stamp date + notes
    v3 call | reject -> DOWNGRADE to unverified (hidden) + call_sheet_stale.csv
                        => a PHONE confirmation, never a deletion

  row partial_halal:
    v3 partial_halal -> KEEP partial, stamp last_verified_date=today
    v3 fully_halal   -> KEEP partial (an UPGRADE is only LOGGED to
                        reverify_upgrade_candidates.csv for a human 2nd opinion —
                        never auto-applied; publish-only-KNOWN cuts both ways)
    v3 call          -> KEEP partial (it was previously grounded — do NOT hide),
                        stamp last_verified_date=today (it WAS checked; without the
                        stamp the row is re-billed every run) + call_sheet_stale.csv
    v3 reject        -> DOWNGRADE to unverified + call sheet

`alcohol_served` is NEVER touched here — alcohol is a separate attribute from
halal status (CLAUDE.md) and this pass is about the halal verdict only.

Budgeted through the shared ledger: the todo list is trimmed up-front to what
budget.remaining() affords at V3_VERIFY_EST/row, and a per-row BudgetExceeded
stops the run cleanly. Resumable via reverify_stale_done.txt (keyed id+today).
DRY-RUN unless --apply.

  python3 reverify_stale.py                             # dry-run, 180d, 40 rows
  python3 reverify_stale.py --apply --days=365 --limit=25 --workers=4
"""
from __future__ import annotations
import os, sys, csv, json, datetime, threading, requests
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
import budget
import verify_halal_v3 as v3

URL, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
HR = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
HW = {**HR, "Content-Type": "application/json"}

APPLY = "--apply" in sys.argv
DAYS = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--days=")), "180"))
LIMIT = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--limit=")), "40"))
WORKERS = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--workers=")), "4"))

TODAY = datetime.date.today().isoformat()
PUBLISHED = ("fully_halal", "partial_halal")
DONE = os.path.join(HERE, "reverify_stale_done.txt")
CALLS = os.path.join(HERE, "call_sheet_stale.csv")
UPGRADES = os.path.join(HERE, "reverify_upgrade_candidates.csv")
VERDICTS = os.path.join(HERE, f"reverify_stale_{TODAY}.csv")
_lock = threading.Lock()


# ── the pure decision function (unit-tested offline, no network) ─────────────

def _named_item(facts: dict) -> str:
    """The specific halal menu item v3 grounded its verdict in, or '' when the
    verdict is about the whole menu / nothing nameable."""
    item = (facts.get("halal_item") or "").strip()
    if item.lower() in ("", "whole menu", "none", "none found", "n/a", "unknown"):
        return ""
    return item[:80]


def _merge_notes(row: dict, line: str) -> str:
    """New stamp on top, any human-written explanation KEPT below it.
    (Hidden-halal notes are user-facing text — never overwrite them.)"""
    return "\n".join(x for x in [line, (row.get("notes") or "").strip()] if x)[:500]


def decide(row: dict, res: dict) -> tuple[str, dict, str | None, bool]:
    """PURE: (action, patch, call_reason|None, upgrade_candidate).

    `patch` is the PostgREST body to write (empty dict = write nothing).
    `call_reason` non-None means: append to call_sheet_stale.csv.
    `upgrade_candidate` means: log to reverify_upgrade_candidates.csv for a human.
    """
    old = row.get("halal_status")
    # 1. Founder firsthand beats any model. Never re-adjudicated here.
    if (row.get("verified_by") or "") == "manual":
        return "skip-manual", {}, None, False

    facts = res.get("facts")
    # 2. Tooling failure is NOT evidence. Keep, and don't mark done -> retried.
    if facts is None:
        return "keep-toolfail", {}, None, False

    status = res.get("status")
    why = (res.get("why") or "")[:160]

    if old == "fully_halal":
        if status == "fully_halal":
            return "keep", {"last_verified_date": TODAY}, None, False
        if status == "partial_halal":
            dishes = list(row.get("halal_dishes") or [])
            item = _named_item(facts)
            if item and item not in dishes:
                dishes.append(item)
            return ("downgrade-partial", {
                "halal_status": "partial_halal",
                "halal_dishes": dishes,
                "last_verified_date": TODAY,
                "notes": _merge_notes(
                    row, f"Re-verified {TODAY} (v3, stale >{DAYS}d): fully_halal -> partial_halal. {why}"),
            }, None, False)
        # call | reject -> hide and put a human on the phone, never delete
        return ("downgrade-unverified", {
            "halal_status": "unverified",
            "notes": _merge_notes(
                row, f"Re-verified {TODAY} (v3, stale >{DAYS}d): fully_halal -> unverified pending a call. {why}"),
        }, f"was fully_halal; v3 {status}: {why}", False)

    if old == "partial_halal":
        if status == "partial_halal":
            return "keep", {"last_verified_date": TODAY}, None, False
        if status == "fully_halal":
            # Upgrades are logged for a human, never auto-applied.
            return "keep-upgrade-candidate", {"last_verified_date": TODAY}, None, True
        if status == "call":
            # Previously grounded — staying partial is the conservative move. The
            # status is unchanged; the date records that it WAS re-checked today,
            # so the row isn't re-billed on every subsequent run.
            return ("keep-call", {"last_verified_date": TODAY},
                    f"was partial_halal; v3 call: {why}", False)
        return ("downgrade-unverified", {
            "halal_status": "unverified",
            "notes": _merge_notes(
                row, f"Re-verified {TODAY} (v3, stale >{DAYS}d): partial_halal -> unverified pending a call. {why}"),
        }, f"was partial_halal; v3 reject: {why}", False)

    # Not a published row (shouldn't be fetched) — never touch it.
    return "skip-unpublished", {}, None, False


# ── DB + files ───────────────────────────────────────────────────────────────

def fetch_candidates(days: int = DAYS, limit: int = LIMIT) -> list:
    """Published rows whose verification is older than `days` (NULL counts as stale
    and sorts first, tie-broken on updated_at). Oldest first."""
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    r = requests.get(f"{URL}/rest/v1/restaurants", headers=HR, params={
        "select": "id,name,address,halal_status,verified_by,halal_dishes,cuisine_type,"
                  "last_verified_date,updated_at,notes",
        "halal_status": f"in.({','.join(PUBLISHED)})",
        "or": f"(last_verified_date.lt.{cutoff},last_verified_date.is.null)",
        "order": "last_verified_date.asc.nullsfirst,updated_at.asc",
        "limit": str(max(limit * 4, limit)),
    }, timeout=40)
    r.raise_for_status()
    return r.json()


def done_key(row: dict) -> str:
    return f"{row['id']}|{TODAY}"


def load_done() -> set:
    if not os.path.exists(DONE):
        return set()
    return {l.strip() for l in open(DONE) if l.strip()}


def append_call(name: str, addr: str, reason: str, old_status: str):
    newf = not os.path.exists(CALLS)
    with open(CALLS, "a", newline="") as f:
        w = csv.writer(f)
        if newf:
            w.writerow(["priority", "name", "address", "reason"])
        pr = "HIGH (was published fully_halal)" if old_status == "fully_halal" else "MED (published partial_halal)"
        w.writerow([pr, name, addr, reason[:160]])


def append_upgrade(row: dict, res: dict):
    newf = not os.path.exists(UPGRADES)
    with open(UPGRADES, "a", newline="") as f:
        w = csv.writer(f)
        if newf:
            w.writerow(["date", "id", "name", "address", "why", "halal_item", "source"])
        facts = res.get("facts") or {}
        w.writerow([TODAY, row["id"], row["name"], row.get("address") or "",
                    (res.get("why") or "")[:200], facts.get("halal_item", ""), facts.get("source", "")])


# ── worker ───────────────────────────────────────────────────────────────────

def handle(row: dict, stats: dict, writer):
    name, addr = row["name"], row.get("address") or ""
    if stats.get("budget_stop"):
        return
    # Founder-firsthand rows are decided without paying for a verifier pass.
    if (row.get("verified_by") or "") == "manual":
        res = {"status": None, "facts": {}, "why": "verified_by=manual (founder firsthand)"}
        _finish(row, res, stats, writer)
        return
    try:
        res = v3.verify(name, addr)
    except budget.BudgetExceeded as e:
        with _lock:
            stats["budget_stop"] = str(e)
        return
    except Exception as e:                       # tooling failure, not evidence
        res = {"status": None, "facts": None, "why": f"error: {type(e).__name__}: {e}"}

    _finish(row, res, stats, writer)


def _finish(row: dict, res: dict, stats: dict, writer):
    name, addr = row["name"], row.get("address") or ""
    action, patch, call_reason, upgrade = decide(row, res)
    old = row.get("halal_status")
    # verdict CSV + stats + the log line: shared state, under the lock.
    with _lock:
        writer.writerow([TODAY, row["id"], name, addr, old, res.get("status") or "",
                         action, (res.get("why") or "")[:200], call_reason or "",
                         "yes" if upgrade else ""])
        stats[action] = stats.get(action, 0) + 1
        icon = {"keep": "✅", "keep-upgrade-candidate": "⬆️", "keep-call": "📞",
                "keep-toolfail": "??", "skip-manual": "🤝",
                "downgrade-partial": "🟡", "downgrade-unverified": "⬇️"}.get(action, "·")
        print(f"  {icon} {action}: {name} [{old}] — {(res.get('why') or '')[:80]}")

    if not APPLY:
        return

    # The network PATCH and the CSV appends (each guarded by its own file open)
    # happen OUTSIDE the lock — otherwise every worker serialises behind one request.
    if patch:
        pr = requests.patch(f"{URL}/rest/v1/restaurants?id=eq.{row['id']}", headers=HW,
                            json=patch, timeout=25)
        if pr.status_code not in (200, 204):
            with _lock:
                stats["failed"] = stats.get("failed", 0) + 1
                print(f"    !! patch {pr.status_code}: {pr.text[:120]}")
    if call_reason:
        append_call(name, addr, call_reason, old)
        with _lock:
            stats["call_sheet"] = stats.get("call_sheet", 0) + 1
    if upgrade:
        append_upgrade(row, res)
    # toolfail is deliberately NOT marked done — it retries next run
    if action != "keep-toolfail":
        with _lock:
            with open(DONE, "a") as f:
                f.write(done_key(row) + "\n")


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY missing in scripts/.env"); sys.exit(2)
    rows = fetch_candidates(DAYS, LIMIT)
    done = load_done()
    todo = [r for r in rows if f"{r['id']}|{TODAY}" not in done
            and (r.get("verified_by") or "") != "manual"][:LIMIT]

    est = len(todo) * budget.V3_VERIFY_EST
    affordable = int(budget.remaining() // budget.V3_VERIFY_EST) if budget.V3_VERIFY_EST else len(todo)
    print(f"stale >{DAYS}d: {len(rows)} candidates | to re-verify: {len(todo)} | est ≤${est:.2f} "
          f"| budget allows ~{affordable} | {'APPLY' if APPLY else 'DRY-RUN'}")
    if affordable < len(todo):
        print(f"  trimming to {affordable} rows to respect the cap (rest next run)")
        todo = todo[:max(affordable, 0)]
    if not todo:
        print("nothing stale to re-verify")
        print(budget.format_summary())
        return

    stats: dict = {}
    newf = not os.path.exists(VERDICTS)
    with open(VERDICTS, "a", newline="") as fv:
        writer = csv.writer(fv)
        if newf:
            writer.writerow(["date", "id", "name", "address", "old_status", "v3_status",
                             "action", "why", "call_reason", "upgrade_candidate"])
        futures = []
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            for r in todo:
                if stats.get("budget_stop"):
                    break
                futures.append(ex.submit(handle, r, stats, writer))
        for fut in futures:                      # an exception in handle() must not vanish
            e = fut.exception()
            if e is not None:
                stats["errors"] = stats.get("errors", 0) + 1
                print(f"!! worker error: {type(e).__name__}: {str(e)[:160]}")

    print(f"\n{json.dumps(stats)}\nverdicts: {VERDICTS}")
    if stats.get("call_sheet"):
        print(f"call sheet: {CALLS}  (phone confirmations → import_firsthand.py)")
    print(budget.format_summary())
    if stats.get("budget_stop"):
        print(f"stopped early: {stats['budget_stop']}")


if __name__ == "__main__":
    main()

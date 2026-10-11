#!/usr/bin/env python3
"""
refresh_data.py — ONE command to bring the live database current since the last pull,
under a hard dollar cap.

    python3 refresh_data.py --dry-run          # preflight + plan, spends $0
    python3 refresh_data.py                    # run everything, default cap $50
    python3 refresh_data.py --budget 30 --skip photos
    python3 refresh_data.py --only details,verify
    python3 refresh_data.py --since-days 60    # override the detected last pull
    python3 refresh_data.py --stale-days 180   # ALSO re-verify published rows older than 180d
    python3 refresh_data.py --cron             # print a weekly launchd/crontab line

What it does, in value-per-dollar order (each step is its own resumable script):
  1. details  refresh_places_details.py --apply      hide permanently-closed places, fill
                                                     missing cuisine, refresh hours/website/phone
  2. social   discover_social.py --no-facebook --verify --since-days N
              auto_import_reel_leads.py              new TikTok/IG reels since the last pull →
                                                     publish only web-confirmed, else call sheet
  3. places   import_restaurants.py --new-only       newly-listed Google places → unverified rows
  4. verify   verify_new_listings.py --apply         zero-FP verifier on new unverified rows →
                                                     publish grounded verdicts only
  5. photos   backfill_hours_photos.py --apply       hero photo + hours for the new rows
  6. stale    reverify_stale.py --apply --days=N     OPT-IN (--stale-days N or --only stale):
                                                     re-verify PUBLISHED rows whose
                                                     last_verified_date has gone stale —
                                                     the freshness moat. Never runs by
                                                     default and is NOT in the --cron line.

Every paid call goes through budget.py, so the cap is enforced ACROSS steps, not per
script. When the cap is hit a step stops cleanly and the next steps are skipped; the
report says exactly where. Re-running later resumes (each script has a done-file).

Preflight (free): which keys exist, whether Supabase is reachable (the free tier
auto-PAUSES — a paused backend is a live-app outage), Apify monthly usage, Google and
Anthropic key sanity, and DB freshness stats. Nothing runs if Supabase is down.

Last-pull detection (most recent evidence wins): discover_log.txt, social_seen.txt
mtime, reel_import_done.txt mtime, DB max(created_at), then git's last commit date.
"""
from __future__ import annotations
import os, sys, json, time, datetime, subprocess, argparse, requests
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
import budget

LOG = os.path.join(HERE, "discover_log.txt")
TODAY = datetime.date.today().isoformat()
REPORT = os.path.join(HERE, f"refresh_report_{TODAY}.md")
PY = sys.executable

ENV = {k: os.environ.get(k, "") for k in (
    "SUPABASE_URL", "SUPABASE_SERVICE_KEY", "GOOGLE_PLACES_API_KEY", "ANTHROPIC_API_KEY", "APIFY_TOKEN")}
HR = {"apikey": ENV["SUPABASE_SERVICE_KEY"], "Authorization": f"Bearer {ENV['SUPABASE_SERVICE_KEY']}"}

# step name -> (needs keys, commands, estimator(stats, since_days) -> usd, description)
STEPS = ["details", "social", "places", "verify", "photos", "stale"]
# Steps that are NEVER in the default plan — they only run when explicitly asked for
# (--stale-days N, or named in --only). Keeps the weekly cron cheap and predictable.
OPTIONAL = {"stale"}
STALE_DEFAULT_DAYS = 180
STALE_LIMIT = 40          # rows per stale pass (matches reverify_stale.py --limit)
NEEDS = {
    "details": ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "GOOGLE_PLACES_API_KEY"],
    "social":  ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "GOOGLE_PLACES_API_KEY", "APIFY_TOKEN", "ANTHROPIC_API_KEY"],
    "places":  ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "GOOGLE_PLACES_API_KEY"],
    "verify":  ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "ANTHROPIC_API_KEY"],
    "photos":  ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "GOOGLE_PLACES_API_KEY"],
    "stale":   ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "ANTHROPIC_API_KEY"],
}


def log(msg: str):
    line = f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] refresh: {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


# ── Preflight ────────────────────────────────────────────────────────────────

def check_supabase() -> tuple[bool, str]:
    if not ENV["SUPABASE_URL"] or not ENV["SUPABASE_SERVICE_KEY"]:
        return False, "SUPABASE_URL / SUPABASE_SERVICE_KEY missing in scripts/.env"
    try:
        r = requests.get(f"{ENV['SUPABASE_URL']}/rest/v1/restaurants", headers=HR,
                         params={"select": "id", "limit": "1"}, timeout=20)
        if r.status_code == 200:
            return True, "reachable"
        return False, f"HTTP {r.status_code}: {r.text[:100]}"
    except requests.RequestException as e:
        return False, (f"UNREACHABLE ({type(e).__name__}). Free tier auto-pauses after inactivity — "
                       "open supabase.com/dashboard → project → Restore, then re-run. (The LIVE APP is "
                       "on cached/sample data while this is down.)")


def db_stats() -> dict:
    """Free: a handful of count/max queries via PostgREST."""
    base = f"{ENV['SUPABASE_URL']}/rest/v1/restaurants"
    out = {}

    def count(params):
        r = requests.get(base, headers={**HR, "Prefer": "count=exact", "Range-Unit": "items", "Range": "0-0"},
                         params={"select": "id", **params}, timeout=20)
        cr = r.headers.get("Content-Range", "")
        return int(cr.split("/")[-1]) if "/" in cr and cr.split("/")[-1] != "*" else None

    def maxof(col):
        r = requests.get(base, headers=HR, params={"select": col, "order": f"{col}.desc.nullslast",
                                                    "limit": "1", col: "not.is.null"}, timeout=20)
        rows = r.json() if r.status_code == 200 else []
        return rows[0].get(col) if rows else None

    out["total"] = count({})
    out["published"] = count({"halal_status": "in.(fully_halal,partial_halal)"})
    out["unverified"] = count({"halal_status": "eq.unverified"})
    out["missing_cuisine"] = count({"halal_status": "in.(fully_halal,partial_halal)", "cuisine_type": "is.null"})
    out["missing_hours"] = count({"halal_status": "in.(fully_halal,partial_halal)", "hours": "is.null"})
    out["max_created_at"] = maxof("created_at")
    out["max_updated_at"] = maxof("updated_at")
    out["max_last_verified"] = maxof("last_verified_date")
    r = requests.get(base, headers=HR, params={"select": "is_closed", "limit": "1"}, timeout=20)
    out["is_closed_column"] = r.status_code == 200
    if out["is_closed_column"]:
        out["closed"] = count({"is_closed": "is.true"})
    return out


def check_google() -> str:
    if not ENV["GOOGLE_PLACES_API_KEY"]:
        return "missing"
    try:
        r = requests.post("https://places.googleapis.com/v1/places:searchText",
                          headers={"X-Goog-Api-Key": ENV["GOOGLE_PLACES_API_KEY"],
                                   "X-Goog-FieldMask": "places.id", "Content-Type": "application/json"},
                          json={"textQuery": "Naf Naf Grill Chicago", "maxResultCount": 1}, timeout=15)
        if r.status_code == 200:
            return "ok (ID-only search, free SKU)"
        return f"HTTP {r.status_code}: {(r.json().get('error', {}) or {}).get('message', r.text[:80])}"
    except Exception as e:
        return f"error {type(e).__name__}"


def check_anthropic() -> str:
    if not ENV["ANTHROPIC_API_KEY"]:
        return "missing"
    try:
        r = requests.get("https://api.anthropic.com/v1/models?limit=1",
                         headers={"x-api-key": ENV["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                         timeout=15)
        if r.status_code == 200:
            return "ok (key valid; balance is not exposed by the API — check console.anthropic.com → Billing)"
        if r.status_code == 401:
            return "INVALID key (401) — rotate it at console.anthropic.com"
        return f"HTTP {r.status_code}"
    except Exception as e:
        return f"error {type(e).__name__}"


def check_apify() -> str:
    if not ENV["APIFY_TOKEN"]:
        return "missing"
    u = budget.apify_usage_usd(ENV["APIFY_TOKEN"])
    if not u:
        return "token set, usage endpoint unreachable/denied"
    room = u["limit"] - u["used"] if u["limit"] else None
    s = f"used ${u['used']:.2f} of ${u['limit']:.2f} this month" if u["limit"] else f"used ${u['used']:.2f} this month"
    if room is not None and room < 3:
        s += "  ← LOW: raise the monthly limit / add credit at console.apify.com/billing"
    return s


# ── Last-pull detection ──────────────────────────────────────────────────────

def log_last_pull() -> datetime.date | None:
    """Most recent COMPLETED pull in discover_log.txt. Ignores this orchestrator's own
    preflight/dry-run/abort lines (else every run would 'detect' a pull today) and only
    counts a refresh_data line once it says done."""
    if not os.path.exists(LOG):
        return None
    last = None
    for line in open(LOG, errors="ignore"):
        if not line.startswith("["):
            continue
        if "refresh:" in line and "refresh_data done" not in line:
            continue
        if "DRY" in line.upper() or "SKIP" in line:
            continue
        try:
            last = datetime.datetime.strptime(line[1:20], "%Y-%m-%d %H:%M:%S").date()
        except ValueError:
            pass
    return last


def detect_last_pull(stats: dict) -> tuple[datetime.date | None, list[str]]:
    evidence = []
    cands = []

    def add(label, dt):
        if dt:
            cands.append(dt); evidence.append(f"{label}: {dt.isoformat()}")

    add("discover_log.txt last completed pull", log_last_pull())
    for fn in ("social_seen.txt", "reel_import_done.txt", "social_discoveries.csv"):
        p = os.path.join(HERE, fn)
        if os.path.exists(p):
            add(f"{fn} modified", datetime.date.fromtimestamp(os.path.getmtime(p)))
    for key in ("max_created_at", "max_updated_at"):
        v = stats.get(key)
        if v:
            try:
                add(f"DB {key}", datetime.date.fromisoformat(v[:10]))
            except ValueError:
                pass
    if cands:
        return max(cands), evidence
    # Fallback ONLY: a commit is not a data pull, so it never competes with real evidence.
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs"], cwd=HERE, capture_output=True, text=True, timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            add("git last commit (fallback)", datetime.date.fromisoformat(out.stdout.strip()))
    except Exception:
        pass
    return (max(cands) if cands else None), evidence


# ── Steps ────────────────────────────────────────────────────────────────────

def estimate(step: str, stats: dict, since_days: int) -> float:
    pub = stats.get("published") or 600
    if step == "details":
        return pub * budget.PRICES["places_details_enterprise"]   # hours/website/phone = Enterprise SKU
    if step == "social":
        actor_runs = 12                                     # tags + accounts + broad, TikTok+IG
        leads = max(3, since_days // 4)                     # rough: one new reel-lead per 4 days
        return actor_runs * budget.PRICES["apify_actor_run"] + leads * (0.04 + budget.V3_VERIFY_EST)
    if step == "places":
        searches, new = 80, max(5, since_days // 6)
        return searches * budget.PRICES["places_text_search_pro"] + new * budget.PRICES["places_details_enterprise"]
    if step == "verify":
        return max(5, since_days // 6) * budget.V3_VERIFY_EST
    if step == "photos":
        return max(5, since_days // 6) * (budget.PRICES["places_details_pro"] + budget.PRICES["places_photo"])
    if step == "stale":
        return STALE_LIMIT * budget.V3_VERIFY_EST
    return 0.0


def commands(step: str, since_days: int, last_pull: datetime.date | None,
             stale_days: int | None = None) -> list[list[str]]:
    if step == "details":
        return [[PY, "refresh_places_details.py", "--apply"]]
    if step == "social":
        return [[PY, "discover_social.py", "--no-facebook", "--verify", "--since-days", str(since_days)],
                [PY, "auto_import_reel_leads.py"]]
    if step == "places":
        return [[PY, "import_restaurants.py", "--new-only"]]
    if step == "verify":
        since = (last_pull or (datetime.date.today() - datetime.timedelta(days=since_days))).isoformat()
        return [[PY, "verify_new_listings.py", "--apply", f"--since={since}"]]
    if step == "photos":
        return [[PY, "backfill_hours_photos.py", "--apply"]]
    if step == "stale":
        return [[PY, "reverify_stale.py", "--apply",
                 f"--days={stale_days or STALE_DEFAULT_DAYS}", f"--limit={STALE_LIMIT}"]]
    return []


def build_plan(only: list[str], skip: list[str], stale_days: int | None = None) -> list[str]:
    """The ordered list of steps to run. OPTIONAL steps (stale) are excluded unless
    explicitly requested — either by passing --stale-days or by naming them in --only."""
    def wanted(s: str) -> bool:
        if only:
            return s in only
        return s not in OPTIONAL or stale_days is not None
    return [s for s in STEPS if wanted(s) and s not in skip]


def run_cmd(cmd: list[str], report_lines: list[str]) -> int:
    """Stream a subprocess to the console AND capture its tail for the report."""
    log("$ " + " ".join(cmd))
    tail = []
    try:
        p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             env={**os.environ, "PYTHONUNBUFFERED": "1"})
    except OSError as e:   # script missing/renamed — report it, don't lose the run
        log(f"!! could not start {cmd[1] if len(cmd) > 1 else cmd}: {e}")
        report_lines.append(f"\n- ❌ could not start `{' '.join(os.path.basename(c) for c in cmd)}`: {e}\n")
        return 127
    for line in p.stdout:
        sys.stdout.write("    " + line); sys.stdout.flush()
        tail.append(line.rstrip()); tail = tail[-25:]
    p.wait()
    report_lines.append(f"\n<details><summary><code>{' '.join(os.path.basename(c) for c in cmd)}</code> → exit {p.returncode}</summary>\n\n```\n"
                        + "\n".join(tail) + "\n```\n</details>\n")
    return p.returncode


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="preflight + plan only, spend $0")
    ap.add_argument("--budget", type=float, default=budget.DEFAULT_CAP, help="hard cap in USD (default 50)")
    ap.add_argument("--since-days", type=int, help="override the detected last pull")
    ap.add_argument("--stale-days", type=int, default=None,
                    help=f"ALSO re-verify published rows whose last_verified_date is older than N days "
                         f"(default {STALE_DEFAULT_DAYS} when the flag is given). Off unless passed.")
    ap.add_argument("--skip", default="", help="comma list of steps to skip")
    ap.add_argument("--only", default="", help="comma list of steps to run (others skipped)")
    ap.add_argument("--cron", action="store_true", help="print a weekly schedule line and exit")
    args = ap.parse_args()

    if args.cron:
        print(f"# Weekly data refresh — Sunday 3:30am, capped at $25/run. Logs to scripts/discover_log.txt\n"
              f"30 3 * * 0   cd {HERE} && {PY} refresh_data.py --budget 25 >> discover_log.txt 2>&1")
        return

    rep = [f"# Data refresh report — {TODAY}\n"]
    log(f"=== refresh_data start (cap ${args.budget:.0f}{', DRY-RUN' if args.dry_run else ''}) ===")

    # Preflight
    ok, why = check_supabase()
    rep.append("## Preflight\n")
    rep.append(f"- Supabase: {'✅' if ok else '❌'} {why}")
    print(f"Supabase: {'OK' if ok else 'FAIL'} — {why}")
    if not ok:
        rep.append("\n**Aborted: backend unreachable.**")
        open(REPORT, "w").write("\n".join(rep)); log("ABORT: supabase unreachable")
        sys.exit(1)
    stats = db_stats()
    print("DB:", json.dumps(stats))
    rep.append(f"- DB: total {stats.get('total')}, published {stats.get('published')}, unverified {stats.get('unverified')}, "
               f"published missing cuisine {stats.get('missing_cuisine')}, missing hours {stats.get('missing_hours')}, "
               f"closed {stats.get('closed', 'n/a (run supabase/add_is_closed.sql)')}")
    rep.append(f"- DB freshness: last row created {stats.get('max_created_at')}, last updated {stats.get('max_updated_at')}, "
               f"last verified {stats.get('max_last_verified')}")
    keys = {k: ("set" if v else "MISSING") for k, v in ENV.items()}
    g, a, ap_ = check_google(), check_anthropic(), check_apify()
    print(f"Keys: {keys}\nGoogle: {g}\nAnthropic: {a}\nApify: {ap_}")
    rep += [f"- Keys: `{keys}`", f"- Google Places: {g}", f"- Anthropic: {a}", f"- Apify: {ap_}"]

    # Last pull
    last_pull, evidence = detect_last_pull(stats)
    if args.since_days:
        since_days = args.since_days
    elif last_pull:
        since_days = min(400, (datetime.date.today() - last_pull).days + 2)   # +2 day overlap
    else:
        since_days = 60
    print(f"Last pull: {last_pull} → since_days={since_days}\n  " + "\n  ".join(evidence))
    rep.append(f"\n## Last pull\n\n**{last_pull or 'unknown'}** → pulling the last **{since_days} days**\n\n- " + "\n- ".join(evidence))

    # Plan
    only = [s for s in args.only.split(",") if s]
    skip = [s for s in args.skip.split(",") if s]
    plan = build_plan(only, skip, args.stale_days)
    rep.append("\n## Plan\n\n| step | runnable | est. cost |\n|---|---|---|")
    total_est = 0.0
    print("\nPlan:")
    for s in plan:
        missing = [k for k in NEEDS[s] if not ENV[k]]
        est = estimate(s, stats, since_days); total_est += 0 if missing else est
        note = f"needs {', '.join(missing)}" if missing else "yes"
        print(f"  {s:<8} {note:<40} est ${est:.2f}")
        rep.append(f"| {s} | {note} | ${est:.2f} |")
    print(f"  total estimate ${total_est:.2f} vs cap ${args.budget:.2f}")
    rep.append(f"\nEstimated total **${total_est:.2f}** vs cap **${args.budget:.2f}**. "
               "Estimates are conservative; the ledger enforces the cap live.")
    if args.dry_run:
        rep.append("\n_Dry run — nothing executed._")
        open(REPORT, "w").write("\n".join(rep)); log("dry-run complete"); print(f"\nreport: {REPORT}")
        return

    # Execute
    budget.begin_run(args.budget)
    rep.append("\n## Execution\n")
    apify_before = budget.apify_usage_usd(ENV["APIFY_TOKEN"]) if ENV["APIFY_TOKEN"] else None
    try:
        run_steps(plan, stats, since_days, last_pull, args, rep, apify_before)
    except BaseException as e:   # KeyboardInterrupt included: the report must survive
        rep.append(f"\n**Run interrupted: {type(e).__name__}: {e}**\n")
        log(f"INTERRUPTED: {type(e).__name__}: {e}")
        raise
    finally:
        summ = budget.format_summary()
        rep.append("\n## Spend\n\n```\n" + summ + "\n```\n")
        rep.append("## Next\n\n- Review `call_sheet_new.csv` / `call_sheet_reel.csv` / `call_sheet_stale.csv` (phone confirmations → import_firsthand.py)\n"
                   "- Review `places_refresh_<date>.csv` rows marked place-id-gone(review)\n"
                   "- Re-run `refresh_data.py` any time: every step resumes where it stopped.")
        open(REPORT, "w").write("\n".join(rep))
    print("\n" + summ)
    log(f"=== refresh_data done — {summ.splitlines()[0]} — report {REPORT}")
    print(f"\nreport: {REPORT}")


def run_steps(plan, stats, since_days, last_pull, args, rep, apify_before):
    for s in plan:
        missing = [k for k in NEEDS[s] if not ENV[k]]
        if missing:
            log(f"SKIP {s}: missing {', '.join(missing)}"); rep.append(f"- ⏭ **{s}** skipped: missing {', '.join(missing)}"); continue
        if s == "social" and apify_before and apify_before.get("limit"):
            room = apify_before["limit"] - apify_before["used"]
            if room < 1.0:
                # Without this guard, a credit-dry Apify month burns ~$11 of
                # ledger cap in seconds on doomed actor calls (2026-09-13 run):
                # each chunk reserves+charges its estimate, every call 403s,
                # and the billed-delta reconcile never lowers the ledger.
                log(f"SKIP social: Apify has ${room:.2f} of monthly credit left (needs ~$3+) — resumes after the monthly reset or a top-up")
                rep.append(f"- ⏭ **social** skipped: Apify credit ${room:.2f} left this month — no ledger burned on doomed calls")
                continue
        est = estimate(s, stats, since_days)
        if budget.remaining() < min(est, 2.0):
            log(f"SKIP {s}: ${budget.remaining():.2f} left, step needs ~${est:.2f}")
            rep.append(f"- ⏭ **{s}** skipped: only ${budget.remaining():.2f} left (needs ~${est:.2f})"); continue
        log(f"--- step {s} (est ${est:.2f}, ${budget.remaining():.2f} left)")
        t0 = time.time(); rcs = []
        for cmd in commands(s, since_days, last_pull, args.stale_days):
            rcs.append(run_cmd(cmd, rep))
        if s == "social" and apify_before:
            # Apify's usage counter lags actor completion. Only reconcile when it moved,
            # and never DOWN below our estimate — a lagging delta must not free budget.
            after = budget.apify_usage_usd(ENV["APIFY_TOKEN"])
            delta = (after["used"] - apify_before["used"]) if after else 0.0
            if delta > 0:
                budget.replace_source("apify", max(delta, budget.spent("apify")), "Apify billed delta")
        spent_now = budget.spent()
        rep.insert(len(rep) - len(rcs), f"- {'✅' if all(rc == 0 for rc in rcs) else '⚠️'} **{s}** "
                   f"exit {rcs} in {time.time() - t0:.0f}s — ledger ${spent_now:.2f}")
        log(f"step {s} done: exit {rcs}, ledger ${spent_now:.2f}")


if __name__ == "__main__":
    main()

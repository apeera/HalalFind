#!/usr/bin/env python3
"""
discover_all.py — orchestrates every HalalFind discovery source for scheduled runs.

The point: run discovery on a regular interval across ALL sources so nothing is
missed. Each source dedups internally (social_seen.txt, Places upsert, etc.), so
this is safe to run unattended on a cron — it only surfaces NEW finds and never
re-pays for old ones. Every run appends a timestamped summary to discover_log.txt.

Sources (run the ones whose cadence you want at each cron line):
    --social    TikTok + Instagram (+ FB) new reels   → social_discoveries.csv   [daily]
    --reddit    new Reddit r/chicago etc. mentions     → reddit_discoveries.csv   [weekly]
    --reviews   re-scan Google reviews of DB places     → updates DB              [monthly]
    --places    re-seed Google Places (finds new spots) → updates DB              [monthly]
    --all       everything (heavy/expensive)            → use sparingly

Flags passed through:
    --verify          on --social, run the Claude web-verify step (costs credits)
    --no-audio        on --social, skip the video deep-read (cheaper/faster)
    --dry             print what would run, don't execute

Examples (see the recommended crontab printed by --cron):
    python3 discover_all.py --social --verify
    python3 discover_all.py --reddit
    python3 discover_all.py --reviews

For the budget-capped "catch up since the last pull" run (closed places, cuisine,
new Places, verification, reels) use refresh_data.py — it wraps these sources and
enforces one dollar cap across all of them via budget.py.
"""

import os
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "discover_log.txt")

# source flag -> (script, extra args, human label)
SOURCES = {
    "--social":  ("discover_social.py", [], "Social (TikTok/IG/FB reels)"),
    "--reddit":  ("discover_reddit.py", [], "Reddit mentions"),
    # --new-only: insert ONLY places not yet in the DB. The legacy bare run upserts
    # (overwrites) every matched row — it would reset audited verdicts to keyword guesses.
    "--places":  ("import_restaurants.py", ["--new-only"], "Google Places re-seed (NEW listings only)"),
    "--zabihah": ("discover_zabihah.py", [], "Zabihah Chicago listings (one-time leads pull)"),
    # NOTE: --reviews (analyze_reviews) intentionally NOT scheduled — Google's 5-review
    # cap means a re-scan re-reads the same reviews (low value). Only worth it after the
    # Apify fresh-reviews upgrade. Run manually if needed: python3 analyze_reviews.py --update
}

CRONTAB = """# HalalFind discovery sweep — add with `crontab -e` (times are local).
# Adjust the path to your scripts dir. Logs to scripts/discover_log.txt.
SHELL=/bin/bash
CScripts={here}

# Social reels (TikTok + Instagram, no Facebook) — DAILY at 7:13am.
# Dedups, so only new reels; deep-read (on-screen+audio) + web-verify → needs_call.
13 7 * * *   cd $CScripts && /usr/bin/python3 discover_all.py --social --no-facebook --verify >> discover_log.txt 2>&1

# Google Places re-seed (catch newly-listed halal spots, NEW rows only) — MONTHLY, 2nd at 3:17am.
17 3 2 * *   cd $CScripts && /usr/bin/python3 discover_all.py --places >> discover_log.txt 2>&1

# Full budget-capped catch-up (closed places, cuisine, hours, new Places, verify) — WEEKLY Sun 3:30am.
30 3 * * 0   cd $CScripts && /usr/bin/python3 refresh_data.py --budget 25 >> discover_log.txt 2>&1

# (Zabihah is a one-time leads pull, not scheduled: python3 discover_all.py --zabihah)
# (Reddit + Facebook intentionally excluded per setup; Reviews re-scan low value until Apify upgrade)
"""


def now_stamp():
    """Local timestamp without importing datetime at module load (cron-safe)."""
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(msg):
    line = f"[{now_stamp()}] {msg}"
    print(line)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def run_source(flag, passthrough, dry):
    script, extra, label = SOURCES[flag]
    path = os.path.join(HERE, script)
    if not os.path.exists(path):
        log(f"SKIP {label} — {script} not found")
        return
    cmd = ["python3", path] + extra + passthrough
    if dry:
        log(f"DRY would run: {' '.join(cmd)}")
        return
    log(f"START {label}: {' '.join(cmd[1:])}")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
        # surface the source script's own summary line(s)
        tail = [ln for ln in (r.stdout or "").splitlines()
                if any(k in ln for k in ("Wrote", "Appended", "Updated", "Summary",
                                         "leads", "NEW", "no result", "Error", "Skipped"))]
        for ln in tail[-6:]:
            log(f"   {ln.strip()}")
        log(f"DONE {label} (exit {r.returncode})")
    except subprocess.TimeoutExpired:
        log(f"TIMEOUT {label} (>2h) — stopped")
    except Exception as e:
        log(f"ERROR {label}: {e}")


def main():
    args = sys.argv[1:]
    if "--cron" in args:
        print(CRONTAB.replace("{here}", HERE))
        return
    dry = "--dry" in args
    passthrough = [a for a in args if a in ("--verify", "--no-audio", "--no-facebook",
                                            "--tiktok-only", "--instagram-only")]
    selected = [a for a in args if a in SOURCES]
    if "--all" in args:
        selected = list(SOURCES.keys())
    if not selected:
        print(__doc__)
        print("Nothing selected. Pass --social / --reddit / --reviews / --places / --all,")
        print("or --cron to print a recommended crontab.")
        return

    log(f"===== discovery sweep: {', '.join(selected)} =====")
    for flag in selected:
        run_source(flag, passthrough if flag == "--social" else [], dry)
    log("===== sweep complete =====\n")


if __name__ == "__main__":
    main()

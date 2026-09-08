# Data refresh runbook — catch up since the last pull (written 2026-09-08)

The last pull evidence in this repo is **2026-07-19** (last commit + last DB backfill).
The overnight cloud session could **not** run the pull itself: `scripts/.env` lives
only on the Mac, and the cloud sandbox blocks outbound traffic to Supabase and Apify.
Nothing was spent. What it built instead is a one-command, budget-capped refresh you
run from the Mac. Total time at the keyboard: ~10 minutes; the run itself is
unattended.

---

## Step 0 — Wake the backend (2 min)

```bash
dig +short hatvtyawbbdwsswnduyd.supabase.co    # empty = PAUSED
```
Empty → supabase.com/dashboard → project → **Restore project** → wait → re-check.
While paused, the live app is on cached/sample data, so this matters more than the
data refresh itself. Consider Pro ($25/mo) — it never pauses.

## Step 1 — One-time migration (1 min)

Supabase SQL editor → paste and run `supabase/add_is_closed.sql`. It adds a soft
`is_closed` flag so permanently-closed restaurants can be hidden without deleting
their rows (favorites keep pointing at them). Safe to re-run.

## Step 2 — Preflight, spends $0 (1 min)

```bash
cd ~/Developer/HalalFind/scripts
pip3 install -r requirements.txt
python3 refresh_data.py --dry-run
```
Read the printed preflight. It tells you, per service, whether the key works and
whether the account has room:

| Service | Where it shows | If it needs a top-up |
|---|---|---|
| Apify (reels) | "used $X of $Y this month" | console.apify.com → Billing. Free plan is $5/mo of usage; the social step needs ~$3–5 for a 7-week catch-up. |
| Anthropic (verification) | "ok (key valid)" — balance is not exposed by the API | console.anthropic.com → Billing. Verification runs ~$0.15–0.30 per restaurant. |
| Google Places | "ok (ID-only search, free SKU)" | Usually covered by Google's monthly per-SKU free allowance. Billing must be enabled on the project. |
| Supabase | "reachable" | Free. |

Top up what's short, then continue. The cap below is enforced regardless.

## Step 3 — Run it (unattended, ~30–60 min)

```bash
python3 refresh_data.py                 # default hard cap: $50
python3 refresh_data.py --budget 30     # lower cap
python3 refresh_data.py --skip social   # e.g. Apify credit not available yet
```

Steps, in the order they run (value per dollar), with the 7-week estimate:

| Step | What it does | Est. |
|---|---|---|
| details | Every published listing: flag permanently closed, fill missing cuisine (61% were blank, and cuisine is a filter), refresh hours, fill website/phone | ~$10 |
| social | New TikTok/IG reels since the last pull → web-verify → publish only confirmed halal, else call sheet | ~$9 |
| places | Newly-listed Google places → inserted as **unverified** (hidden) | ~$3 |
| verify | Zero-false-positive verifier on the new unverified rows → publish grounded verdicts only | ~$3 |
| photos | Hero photo + hours for the new rows | <$1 |
| stale (opt-in) | `--stale-days 180`: re-verify the 40 oldest published verdicts; downgrades only with grounded evidence, otherwise a phone list | ~$12 |

Every paid call goes through one ledger (`budget.py`), so the cap is enforced
across steps. When it's hit, the current step stops cleanly and later steps are
skipped; re-running resumes where it stopped (every script keeps a done-file).

Output: `scripts/refresh_report_<date>.md` (preflight, last pull, per-step results,
spend) and `scripts/discover_log.txt`.

## Step 4 — Review (10 min, human judgment)

- `call_sheet_new.csv`, `call_sheet_reel.csv` — places the web couldn't confirm. Phone
  them; confirmed ones go through `import_firsthand.py` (highest-trust tier).
- `places_refresh_<date>.csv` — rows marked `place-id-gone(review)` (Google dropped the
  place id; likely closed, not auto-hidden).
- `verify_new_<date>.csv` — every verdict with its reasoning and source.

## Step 5 — Ship the app update (v1.0.1)

The app change is small but needed for the closed-listing flag to take effect:

```bash
xcodegen generate            # picks up the new test file
# project.yml is already bumped to 1.0.1 (build 2); then
xcodebuild test -scheme HalalFind -destination 'platform=iOS Simulator,name=iPhone 17 Pro'
# Product → Archive → upload (see docs/tomorrow-runbook.md for signing)
```
What v1.0.1 changes: closed restaurants disappear from list/map/roulette (saved ones
stay, labeled "Permanently closed"); list rows show the street so two branches of a
chain no longer look like duplicates; the cuisine filter lists the cuisines the
database actually has (it was a hardcoded list, so the cuisines the refresh fills in
would not have been selectable). The current App Store build is unaffected by the
data refresh except that closed places will still show there until users update.

## Keeping it current

```bash
python3 refresh_data.py --cron    # prints a weekly crontab line (Sun 3:30am, $25 cap)
```
The daily reel scrape (`daily_discover.sh`) is unchanged and complements it.

## What changed in the pipeline (for future you)

- `import_restaurants.py --new-only` — the monthly Places re-seed used to **upsert every
  matched row with merge-duplicates**, which would have overwritten audited verdicts with
  keyword guesses. `--new-only` details/inserts only unknown place ids, as unverified.
  `discover_all.py --places` now passes it. `--reset` requires `--i-am-sure`.
- `budget.py` — shared ledger; hooks in `discover_social.py` (Apify, Claude, Places),
  `verify_halal_v3.py` (Claude), `import_restaurants.py` (Places).
- `refresh_places_details.py`, `verify_new_listings.py`, `refresh_data.py` — new.
- `reverify_stale.py` — opt-in freshness pass (`refresh_data.py --stale-days N`).
- Every other paid script (photos, websites, reviews, chain/menu inference, dish
  enrichment) now stops cleanly at the cap too.
- Tests: `cd scripts && python3 -m unittest test_pipeline -v` (44 tests, offline).
  Swift: `RestaurantModelTests` + `CuisineListTests` (13 tests) — run in Xcode after
  `xcodegen generate`.

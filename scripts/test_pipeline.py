#!/usr/bin/env python3
"""
test_pipeline.py — offline unit tests for the budget ledger, the Places refresh
decision logic and the refresh orchestrator's helpers. No network, no keys.

    cd scripts && python3 -m unittest test_pipeline -v
"""
from __future__ import annotations
import os, sys, json, time, tempfile, threading, unittest, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("BUDGET_LEDGER", os.path.join(tempfile.mkdtemp(), "ledger.json"))
for k, v in {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_SERVICE_KEY": "k",
             "GOOGLE_PLACES_API_KEY": "g", "ANTHROPIC_API_KEY": "a"}.items():
    os.environ.setdefault(k, v)

import budget


class BudgetTests(unittest.TestCase):
    def setUp(self):
        budget.begin_run(1.0)

    def test_reserve_and_charge(self):
        budget.reserve("places", 0.5)
        budget.charge("places", 0.5)
        self.assertEqual(budget.spent(), 0.5)
        self.assertEqual(budget.remaining(), 0.5)

    def test_reserve_raises_over_cap(self):
        budget.charge("places", 0.5)
        with self.assertRaises(budget.BudgetExceeded):
            budget.reserve("apify", 0.6)

    def test_charge_records_overshoot_then_raises(self):
        budget.charge("claude", 0.8)
        with self.assertRaises(budget.BudgetExceeded):
            budget.charge("claude", 0.3)
        self.assertAlmostEqual(budget.spent(), 1.1)

    def test_charge_claude_prices_tokens_and_searches(self):
        budget.charge_claude("claude-sonnet-4-6", {"usage": {
            "input_tokens": 1_000_000, "output_tokens": 0,
            "server_tool_use": {"web_search_requests": 3}}})
        self.assertAlmostEqual(budget.spent("claude"), 3.0 + 0.03)

    def test_charge_claude_prices_current_models_and_cache_reads(self):
        # The pipeline runs on Sonnet 5.5 / Haiku 5.5 (2026-10): both must be priced,
        # and a cache read must bill at 0.1x input so the ledger reflects caching gains.
        budget.charge_claude("claude-sonnet-5-5", {"usage": {
            "input_tokens": 1_000_000, "output_tokens": 0,
            "cache_read_input_tokens": 1_000_000}})
        self.assertAlmostEqual(budget.spent("claude"), 2.0 + 0.2)
        budget.charge_claude("claude-haiku-5-5", {"usage": {
            "input_tokens": 0, "output_tokens": 1_000_000}})
        self.assertAlmostEqual(budget.spent("claude"), 2.0 + 0.2 + 0.5)

    def test_replace_source_reconciles(self):
        budget.charge("apify", 0.35); budget.charge("apify", 0.35)
        budget.replace_source("apify", 0.12)
        self.assertAlmostEqual(budget.spent("apify"), 0.12)

    def test_window_expiry_rolls_a_fresh_window_and_archives(self):
        # A capped run must never leave the ledger "full" forever: once the window
        # is older than WINDOW_HOURS the next touch starts a fresh one.
        self.addCleanup(setattr, budget, "WINDOW_HOURS", budget.WINDOW_HOURS)
        budget.WINDOW_HOURS = 0.0
        budget.begin_run(5.0)
        budget.charge("places", 1.0, enforce=False)
        time.sleep(0.05)
        self.assertEqual(budget.spent(), 0.0)
        self.assertAlmostEqual(budget.load()["history"][-1]["spent"], 1.0)

    def test_concurrent_readers_and_writers_never_corrupt_the_ledger(self):
        errors = []

        def writer():
            try:
                for _ in range(100):
                    budget.charge("x", 0.001, enforce=False)
            except Exception as e:                      # noqa: BLE001 — reported below
                errors.append(e)

        def reader():
            try:
                for _ in range(200):
                    budget.spent()
            except Exception as e:                      # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=writer) for _ in range(3)] + \
                  [threading.Thread(target=reader) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [], f"ledger raised under concurrency: {errors[:3]}")
        self.assertAlmostEqual(budget.spent("x"), 0.3)
        ledger = budget._ledger_path()
        leftovers = [f for f in os.listdir(os.path.dirname(ledger))
                     if f.startswith(os.path.basename(ledger)) and f.endswith(".tmp")]
        self.assertEqual(leftovers, [], "atomic write left a .tmp file behind")

    def test_begin_run_archives_history(self):
        budget.charge("places", 0.2)
        d = budget.begin_run(50)
        self.assertEqual(d["entries"], [])
        self.assertEqual(d["cap"], 50)
        self.assertGreaterEqual(len(d["history"]), 1)


class PlacesRefreshTests(unittest.TestCase):
    def setUp(self):
        sys.argv = ["refresh_places_details.py"]
        import refresh_places_details as r
        self.r = r
        self.row = {"id": "1", "name": "Naf Naf Grill", "cuisine_type": None, "website": None,
                    "phone": None, "hours": None, "is_closed": False}
        self.hours = {"periods": [{"open": {"day": 1, "hour": 11, "minute": 0},
                                   "close": {"day": 1, "hour": 22, "minute": 0}}],
                      "weekdayDescriptions": ["Monday: 11 AM–10 PM"] * 7}

    def test_closed_permanently_hides(self):
        patch, changes = self.r.build_patch(self.row, {"businessStatus": "CLOSED_PERMANENTLY"}, True)
        self.assertTrue(patch["is_closed"])
        self.assertIn("CLOSED→hidden", changes)
        self.assertNotIn("halal_status", patch)

    def test_reopened_clears_flag(self):
        patch, changes = self.r.build_patch({**self.row, "is_closed": True},
                                            {"businessStatus": "OPERATIONAL"}, True)
        self.assertFalse(patch["is_closed"])

    def test_temporarily_closed_is_not_hidden(self):
        patch, changes = self.r.build_patch(self.row, {"businessStatus": "CLOSED_TEMPORARILY"}, True)
        self.assertNotIn("is_closed", patch)
        self.assertIn("temp-closed(kept)", changes)

    def test_without_column_no_closed_writes(self):
        patch, _ = self.r.build_patch(self.row, {"businessStatus": "CLOSED_PERMANENTLY"}, False)
        self.assertNotIn("is_closed", patch)
        self.assertNotIn("closed_checked_at", patch)

    def test_fills_missing_cuisine_only(self):
        det = {"primaryType": "middle_eastern_restaurant"}
        patch, _ = self.r.build_patch(self.row, det, True)
        self.assertEqual(patch.get("cuisine_type"), "Middle Eastern")
        patch2, _ = self.r.build_patch({**self.row, "cuisine_type": "Pakistani"}, det, True)
        self.assertNotIn("cuisine_type", patch2)

    def test_hours_only_when_changed(self):
        det = {"regularOpeningHours": self.hours}
        patch, _ = self.r.build_patch(self.row, det, True)
        self.assertEqual(patch["hours"], self.hours)
        patch2, _ = self.r.build_patch({**self.row, "hours": self.hours}, det, True)
        self.assertNotIn("hours", patch2)

    def test_gone_place_is_flagged_for_review_not_hidden(self):
        patch, changes = self.r.build_patch(self.row, {"_gone": True}, True)
        self.assertEqual(patch, {})
        self.assertEqual(changes, ["place-id-gone(review)"])


class RefreshOrchestratorTests(unittest.TestCase):
    def setUp(self):
        sys.argv = ["refresh_data.py"]
        import refresh_data as rd
        self.rd = rd
        self.tmp = tempfile.mkdtemp()
        rd.LOG = os.path.join(self.tmp, "discover_log.txt")

    def test_log_last_pull_ignores_own_preflight_lines(self):
        open(self.rd.LOG, "w").write(
            "[2026-07-18 07:13:02] Social (TikTok/IG/FB reels) done\n"
            "[2026-09-01 03:00:00] refresh: === refresh_data start (cap $50, DRY-RUN) ===\n"
            "[2026-09-01 03:00:01] refresh: dry-run complete\n"
            "[2026-09-02 03:00:01] refresh: ABORT: supabase unreachable\n")
        self.assertEqual(self.rd.log_last_pull(), datetime.date(2026, 7, 18))

    def test_log_last_pull_counts_completed_refresh(self):
        open(self.rd.LOG, "w").write(
            "[2026-07-18 07:13:02] Social done\n"
            "[2026-08-30 04:00:00] refresh: === refresh_data done — Budget: $12 ...\n")
        self.assertEqual(self.rd.log_last_pull(), datetime.date(2026, 8, 30))

    def test_estimates_scale_with_db_size(self):
        small = self.rd.estimate("details", {"published": 100}, 30)
        big = self.rd.estimate("details", {"published": 600}, 30)
        self.assertGreater(big, small)
        # hours/website/phone are Enterprise-SKU fields
        self.assertAlmostEqual(big, 600 * budget.PRICES["places_details_enterprise"])

    def test_verify_command_uses_last_pull_date(self):
        cmds = self.rd.commands("verify", 30, datetime.date(2026, 7, 19))
        self.assertIn("--since=2026-07-19", cmds[0])
        self.assertIn("--apply", cmds[0])

    def test_places_command_is_new_only(self):
        self.assertIn("--new-only", self.rd.commands("places", 30, None)[0])

    # ── the OPT-IN "stale" step ──────────────────────────────────────────────
    def test_plan_excludes_stale_by_default(self):
        plan = self.rd.build_plan(only=[], skip=[], stale_days=None)
        self.assertNotIn("stale", plan)
        self.assertEqual(plan, ["details", "social", "places", "verify", "photos"])

    def test_plan_includes_stale_when_stale_days_given(self):
        plan = self.rd.build_plan(only=[], skip=[], stale_days=180)
        self.assertIn("stale", plan)
        self.assertEqual(plan[-1], "stale")        # runs last, after photos

    def test_plan_includes_stale_when_named_in_only(self):
        self.assertEqual(self.rd.build_plan(only=["stale"], skip=[], stale_days=None), ["stale"])

    def test_plan_skip_beats_stale_days(self):
        self.assertNotIn("stale", self.rd.build_plan(only=[], skip=["stale"], stale_days=180))

    def test_stale_command_shape(self):
        cmd = self.rd.commands("stale", 30, None, 365)[0]
        self.assertIn("reverify_stale.py", cmd)
        self.assertIn("--apply", cmd)
        self.assertIn("--days=365", cmd)
        self.assertIn(f"--limit={self.rd.STALE_LIMIT}", cmd)

    def test_stale_command_defaults_days_when_only_stale(self):
        cmd = self.rd.commands("stale", 30, None, None)[0]
        self.assertIn(f"--days={self.rd.STALE_DEFAULT_DAYS}", cmd)

    def test_stale_estimate_is_a_bounded_batch(self):
        self.assertAlmostEqual(self.rd.estimate("stale", {"published": 600}, 30),
                               self.rd.STALE_LIMIT * budget.V3_VERIFY_EST)

    def test_stale_needs_anthropic_key(self):
        self.assertIn("ANTHROPIC_API_KEY", self.rd.NEEDS["stale"])

    def test_cron_line_does_not_run_stale(self):
        # The weekly cron invokes refresh_data with no --stale-days, so the plan it
        # produces must not contain the paid re-verification pass.
        self.assertNotIn("stale", self.rd.build_plan(only=[], skip=[], stale_days=None))


class StaleReverifyTests(unittest.TestCase):
    """decide() is pure — every branch of the freshness re-verification is covered
    offline. Conservative by design: a wrong downgrade hurts users, a missed one is
    only staleness."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["reverify_stale.py"]
        import reverify_stale as rs
        cls.rs = rs

    def row(self, **kw):
        base = {"id": "r1", "name": "Test Grill", "address": "1 W Chicago Ave",
                "halal_status": "fully_halal", "verified_by": "community",
                "halal_dishes": [], "last_verified_date": "2024-01-01"}
        base.update(kw)
        return base

    def res(self, status, **facts):
        f = {"halal_item": "chicken shawarma", "halal_quote": "q", "evidence": "menu_marked",
             "serves_alcohol": "yes", "cuisine": "Mediterranean", "source": "http://x"}
        f.update(facts)
        return {"status": status, "why": "grounded", "facts": f}

    # 1. founder firsthand is never re-adjudicated
    def test_manual_is_skipped_entirely(self):
        action, patch, call, up = self.rs.decide(self.row(verified_by="manual"),
                                                 self.res("reject"))
        self.assertEqual(action, "skip-manual")
        self.assertEqual(patch, {})
        self.assertIsNone(call)
        self.assertFalse(up)

    # 2. a tooling failure is not evidence
    def test_tooling_failure_keeps_and_writes_nothing(self):
        action, patch, call, up = self.rs.decide(
            self.row(), {"status": "call", "facts": None, "why": "no facts"})
        self.assertEqual(action, "keep-toolfail")
        self.assertEqual(patch, {})
        self.assertIsNone(call)

    def test_manual_wins_over_tooling_failure(self):
        action, _, _, _ = self.rs.decide(self.row(verified_by="manual"),
                                         {"status": None, "facts": None, "why": ""})
        self.assertEqual(action, "skip-manual")

    # 3. fully_halal row
    def test_fully_confirmed_keeps_and_stamps_date(self):
        action, patch, call, up = self.rs.decide(self.row(), self.res("fully_halal"))
        self.assertEqual(action, "keep")
        self.assertEqual(patch, {"last_verified_date": self.rs.TODAY})
        self.assertIsNone(call)

    def test_fully_to_partial_downgrades_and_records_the_dish(self):
        action, patch, call, up = self.rs.decide(
            self.row(halal_dishes=["existing"]), self.res("partial_halal", halal_item="halal ribeye"))
        self.assertEqual(action, "downgrade-partial")
        self.assertEqual(patch["halal_status"], "partial_halal")
        self.assertEqual(patch["halal_dishes"], ["existing", "halal ribeye"])
        self.assertEqual(patch["last_verified_date"], self.rs.TODAY)
        self.assertIn("partial_halal", patch["notes"])
        self.assertIsNone(call)
        self.assertFalse(up)

    def test_fully_to_partial_does_not_duplicate_or_add_whole_menu(self):
        _, patch, _, _ = self.rs.decide(self.row(halal_dishes=["halal ribeye"]),
                                        self.res("partial_halal", halal_item="halal ribeye"))
        self.assertEqual(patch["halal_dishes"], ["halal ribeye"])
        _, patch2, _, _ = self.rs.decide(self.row(), self.res("partial_halal", halal_item="whole menu"))
        self.assertEqual(patch2["halal_dishes"], [])

    def test_fully_call_hides_and_goes_to_the_call_sheet(self):
        action, patch, call, up = self.rs.decide(self.row(), self.res("call"))
        self.assertEqual(action, "downgrade-unverified")
        self.assertEqual(patch["halal_status"], "unverified")
        self.assertIsNotNone(call)
        self.assertIn("fully_halal", call)

    def test_fully_reject_hides_and_goes_to_the_call_sheet(self):
        action, patch, call, _ = self.rs.decide(self.row(), self.res("reject"))
        self.assertEqual(action, "downgrade-unverified")
        self.assertEqual(patch["halal_status"], "unverified")
        self.assertIsNotNone(call)

    # 4. partial_halal row
    def test_partial_confirmed_keeps_and_stamps_date(self):
        action, patch, call, up = self.rs.decide(self.row(halal_status="partial_halal"),
                                                 self.res("partial_halal"))
        self.assertEqual(action, "keep")
        self.assertEqual(patch, {"last_verified_date": self.rs.TODAY})
        self.assertFalse(up)

    def test_partial_to_fully_is_only_logged_never_applied(self):
        action, patch, call, up = self.rs.decide(self.row(halal_status="partial_halal"),
                                                 self.res("fully_halal"))
        self.assertEqual(action, "keep-upgrade-candidate")
        self.assertTrue(up)
        self.assertNotIn("halal_status", patch)          # the upgrade is NOT written
        self.assertEqual(patch["last_verified_date"], self.rs.TODAY)
        self.assertIsNone(call)

    def test_partial_call_stays_visible_but_needs_a_phone_call(self):
        action, patch, call, up = self.rs.decide(self.row(halal_status="partial_halal"),
                                                 self.res("call"))
        self.assertEqual(action, "keep-call")
        # not hidden — was grounded before — but the date IS stamped, otherwise the
        # row stays stale forever and is re-billed on every run.
        self.assertNotIn("halal_status", patch)
        self.assertEqual(patch, {"last_verified_date": self.rs.TODAY})
        self.assertIsNotNone(call)
        self.assertIn("partial_halal", call)

    def test_partial_reject_downgrades_to_unverified(self):
        action, patch, call, _ = self.rs.decide(self.row(halal_status="partial_halal"),
                                                self.res("reject"))
        self.assertEqual(action, "downgrade-unverified")
        self.assertEqual(patch["halal_status"], "unverified")
        self.assertIsNotNone(call)

    # 4b. human-written notes are user-facing text — a re-verify stamp is PREPENDED
    HUMAN = "Only the Halal Crispy Chicken Tenders are certified; the rest is not."

    def test_downgrade_partial_preserves_prior_notes(self):
        _, patch, _, _ = self.rs.decide(self.row(notes=self.HUMAN),
                                        self.res("partial_halal", halal_item="halal ribeye"))
        self.assertIn(self.HUMAN, patch["notes"])
        self.assertTrue(patch["notes"].startswith("Re-verified"))
        self.assertIn("\n", patch["notes"])

    def test_downgrade_unverified_preserves_prior_notes(self):
        for old, st in (("fully_halal", "call"), ("partial_halal", "reject")):
            _, patch, _, _ = self.rs.decide(self.row(halal_status=old, notes=self.HUMAN),
                                            self.res(st))
            self.assertIn(self.HUMAN, patch["notes"], f"{old}->{st} dropped the human note")

    def test_notes_without_prior_notes_have_no_stray_newline(self):
        for notes in (None, "", "   "):
            _, patch, _, _ = self.rs.decide(self.row(notes=notes),
                                            self.res("partial_halal", halal_item="ribeye"))
            self.assertNotIn("\n", patch["notes"])
            self.assertTrue(patch["notes"].startswith("Re-verified"))

    def test_notes_stay_within_the_column_cap(self):
        _, patch, _, _ = self.rs.decide(self.row(notes="x" * 900),
                                        self.res("partial_halal", halal_item="ribeye"))
        self.assertLessEqual(len(patch["notes"]), 500)

    # 5. invariants
    def test_alcohol_is_never_touched(self):
        for old in ("fully_halal", "partial_halal"):
            for st in ("fully_halal", "partial_halal", "call", "reject"):
                _, patch, _, _ = self.rs.decide(self.row(halal_status=old), self.res(st))
                self.assertNotIn("alcohol_served", patch, f"{old}->{st} touched alcohol")

    def test_never_upgrades_status_in_a_patch(self):
        # No branch may ever write halal_status='fully_halal'.
        for old in ("fully_halal", "partial_halal"):
            for st in ("fully_halal", "partial_halal", "call", "reject"):
                _, patch, _, _ = self.rs.decide(self.row(halal_status=old), self.res(st))
                self.assertNotEqual(patch.get("halal_status"), "fully_halal")

    def test_non_published_row_is_left_alone(self):
        action, patch, call, _ = self.rs.decide(self.row(halal_status="unverified"),
                                                self.res("fully_halal"))
        self.assertEqual(action, "skip-unpublished")
        self.assertEqual(patch, {})

    def test_done_key_is_id_plus_today(self):
        self.assertEqual(self.rs.done_key({"id": "abc"}), f"abc|{self.rs.TODAY}")

    def test_defaults_are_conservative(self):
        self.assertEqual(self.rs.DAYS, 180)
        self.assertEqual(self.rs.LIMIT, 40)
        self.assertEqual(self.rs.WORKERS, 4)
        self.assertFalse(self.rs.APPLY)      # dry-run unless --apply


class NewListingVerifyTests(unittest.TestCase):
    """verify_new_listings' pure/near-pure helpers: the patch bodies it writes and
    the 'did this write land?' decision that gates the done-file."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["verify_new_listings.py"]
        import verify_new_listings as vn
        cls.vn = vn

    def row(self, **kw):
        base = {"id": "r1", "name": "Test Grill", "address": "1 W Chicago Ave",
                "cuisine_type": "Mediterranean", "halal_dishes": [], "notes": None}
        base.update(kw)
        return base

    def res(self, status, **facts):
        f = {"halal_item": "halal ribeye", "confidence": 0.9, "serves_alcohol": "yes",
             "cuisine": "Mediterranean", "source": "http://x"}
        f.update(facts)
        return {"status": status, "why": "grounded on the menu", "facts": f}

    HUMAN = "Only the Halal Crispy Chicken Tenders are certified; the rest is not."

    # ── notes are merged, never replaced ────────────────────────────────────
    def test_publish_patch_preserves_prior_notes(self):
        patch = self.vn.publish_patch(self.row(notes=self.HUMAN), self.res("partial_halal"))
        self.assertIn(self.HUMAN, patch["notes"])
        self.assertTrue(patch["notes"].startswith("Web-verified"))
        self.assertIn("\n", patch["notes"])

    def test_publish_patch_without_prior_notes_is_just_the_stamp(self):
        for notes in (None, "", "  "):
            patch = self.vn.publish_patch(self.row(notes=notes), self.res("fully_halal"))
            self.assertNotIn("\n", patch["notes"])
            self.assertTrue(patch["notes"].startswith("Web-verified"))

    def test_publish_patch_notes_stay_within_the_column_cap(self):
        patch = self.vn.publish_patch(self.row(notes="x" * 900), self.res("fully_halal"))
        self.assertLessEqual(len(patch["notes"]), 500)

    def test_publish_patch_still_records_the_named_dish(self):
        patch = self.vn.publish_patch(self.row(halal_dishes=["existing"]),
                                      self.res("partial_halal", halal_item="halal ribeye"))
        self.assertEqual(patch["halal_dishes"], ["existing", "halal ribeye"])
        self.assertEqual(patch["halal_status"], "partial_halal")
        self.assertEqual(patch["last_verified_date"], self.vn.TODAY)

    def test_note_patch_preserves_prior_notes(self):
        patch = self.vn.note_patch(self.row(notes=self.HUMAN), "Call list today: unclear")
        self.assertTrue(patch["notes"].startswith("Call list today"))
        self.assertIn(self.HUMAN, patch["notes"])
        self.assertEqual(list(patch), ["notes"])

    # ── the done-file gate: each write reports whether it landed ────────────
    def test_patch_row_reports_success_and_failure(self):
        class Resp:
            def __init__(self, code): self.status_code, self.text = code, "boom"
        calls, real = [], self.vn.requests.patch
        self.addCleanup(setattr, self.vn.requests, "patch", real)
        self.vn.requests.patch = lambda url, **kw: (calls.append(url), Resp(codes.pop(0)))[1]

        stats = {"failed": 0}
        codes = [204]
        self.assertTrue(self.vn.patch_row("r1", {"notes": "n"}, stats))
        self.assertEqual(stats["failed"], 0)
        codes = [400]
        self.assertFalse(self.vn.patch_row("r1", {"notes": "n"}, stats))
        self.assertEqual(stats["failed"], 1)

    def test_patch_row_treats_a_network_error_as_failure(self):
        real = self.vn.requests.patch
        self.addCleanup(setattr, self.vn.requests, "patch", real)

        def boom(*a, **k):
            raise self.vn.requests.RequestException("timeout")
        self.vn.requests.patch = boom
        stats = {"failed": 0}
        self.assertFalse(self.vn.patch_row("r1", {"notes": "n"}, stats))
        self.assertEqual(stats["failed"], 1)

    # ── known_not_halal.csv is real CSV, not a hand-built f-string ──────────
    def test_known_not_append_survives_a_quoted_name(self):
        import csv as _csv
        path = os.path.join(tempfile.mkdtemp(), "known_not_halal.csv")
        real = self.vn.KNOWN
        self.addCleanup(setattr, self.vn, "KNOWN", real)
        self.vn.KNOWN = path

        stats = {"failed": 0}
        nasty = 'Joe\'s "Best" Grill, Inc.'
        self.assertTrue(self.vn.append_known_not(nasty, "1 W Chicago Ave, Chicago, IL",
                                                 'pork-centric, "no halal" per owner', stats))
        self.assertTrue(self.vn.append_known_not("Second Place", "2 N State St", "reason", stats))
        rows = list(_csv.DictReader(open(path)))
        self.assertEqual([r["name"] for r in rows], [nasty, "Second Place"])
        self.assertEqual(rows[0]["address"], "1 W Chicago Ave, Chicago, IL")
        self.assertEqual(rows[0]["confirmed_by"], "web_verify")
        self.assertEqual(rows[0]["date"], self.vn.TODAY)
        # and the file it writes is the one load_known_not() reads back
        self.assertIn(self.vn.nn(nasty), self.vn.load_known_not())

    def test_known_not_append_matches_the_existing_file_header(self):
        shipped = os.path.join(HERE, "known_not_halal.csv")
        if not os.path.exists(shipped):
            self.skipTest("known_not_halal.csv not present")
        header = open(shipped).readline().strip()
        self.assertEqual(header, "name,address,reason,confirmed_by,date")


if __name__ == "__main__":
    unittest.main()


class SocialResumeTests(unittest.TestCase):
    """A budget stop after the (paid) Apify scrape must not waste the scrape: the
    unprocessed posts are checkpointed to a pending file and the next run reads
    them back instead of scraping again."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["discover_social.py"]
        import discover_social as ds
        cls.ds = ds

    def setUp(self):
        self.ds.PENDING_FILE = os.path.join(tempfile.mkdtemp(), "pending.jsonl")

    def test_round_trip_and_clear(self):
        posts = [{"platform": "tiktok", "url": "https://t/1", "caption": "halal 🍗",
                  "comments": ["yum"], "likes": 3, "ts": "2026-10-01"},
                 {"platform": "instagram", "url": "https://i/2", "caption": "", "comments": []}]
        self.ds.save_pending(posts)
        self.assertEqual(self.ds.load_pending(), posts)
        self.ds.save_pending([])          # completion clears the checkpoint
        self.assertFalse(os.path.exists(self.ds.PENDING_FILE))
        self.assertEqual(self.ds.load_pending(), [])

    def test_torn_line_is_dropped_not_fatal(self):
        self.ds.save_pending([{"url": "https://t/1"}, {"url": "https://t/2"}])
        with open(self.ds.PENDING_FILE, "a") as f:
            f.write('{"url": "https://t/3", "capt')   # crash mid-write
        self.assertEqual([p["url"] for p in self.ds.load_pending()],
                         ["https://t/1", "https://t/2"])


class KnownNotHalalMatchTests(unittest.TestCase):
    """known_not_halal.csv names are matched by normalized substring. Short names
    ("Aba" → "aba") must not flag unrelated places ("noonokababchicago"), which
    produced a false recheck_was_not_halal in the 2026-10-12 run."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["discover_social.py"]
        import discover_social as ds
        cls.ds = ds

    def setUp(self):
        self._saved = self.ds.KNOWN_NOT_HALAL
        self.ds.KNOWN_NOT_HALAL = {self.ds._norm_name(n) for n in
                                   ["Aba", "Giordano's (E Randolph)", "Brown's Chicken", "#Fries"]}

    def tearDown(self):
        self.ds.KNOWN_NOT_HALAL = self._saved

    def hit(self, name):
        return self.ds.is_known_not_halal(self.ds._norm_name(name))

    def test_short_key_does_not_match_inside_other_names(self):
        self.assertFalse(self.hit("Noon O Kabab Chicago"))
        self.assertFalse(self.hit("Kabab House"))

    def test_short_key_exact_or_prefix(self):
        self.assertTrue(self.hit("Aba"))
        self.assertTrue(self.hit("Aba Restaurant"))

    def test_long_key_substring_both_directions(self):
        self.assertTrue(self.hit("Giordano's"))            # name inside a longer key
        self.assertTrue(self.hit("Brown's Chicken Skokie")) # key inside a longer name
        self.assertTrue(self.hit("#Fries"))

    def test_unrelated_names_pass(self):
        self.assertFalse(self.hit("Burger Buz"))
        self.assertFalse(self.hit("Sah El Nom"))


class CsvImportSelectionTests(unittest.TestCase):
    """import_csv must never push an entire review queue to the live DB: with an
    `approved` column present only approved rows import; without it (plain
    community CSV) every row does, as before."""

    @classmethod
    def setUpClass(cls):
        sys.argv = ["import_csv.py"]
        import import_csv as ic
        cls.ic = ic

    def test_review_queue_imports_only_approved(self):
        rows = [{"name": "A", "approved": "yes"}, {"name": "", "approved": ""},
                {"name": "B", "approved": "Y"}, {"name": "C", "approved": "no"}]
        kept, has, skipped = self.ic.select_rows(rows, ["name", "approved"])
        self.assertEqual([r["name"] for r in kept], ["A", "B"])
        self.assertTrue(has); self.assertEqual(skipped, 2)

    def test_plain_csv_imports_everything(self):
        rows = [{"name": "A"}, {"name": "B"}]
        kept, has, skipped = self.ic.select_rows(rows, ["name"])
        self.assertEqual(len(kept), 2); self.assertFalse(has); self.assertEqual(skipped, 0)

    def test_record_carries_place_id_source_and_csv_coords(self):
        row = {"name": "Sah El Nom", "halal_status": "partial_halal", "place_id": "ChIJx",
               "source_url": "https://tiktok.com/v/1", "notes": "reel claims halal"}
        rec = self.ic.build_record(row, 41.9, -87.7)
        self.assertEqual(rec["google_place_id"], "ChIJx")
        self.assertIn("source: https://tiktok.com/v/1", rec["notes"])
        self.assertEqual(self.ic._float("41.95"), 41.95)
        self.assertIsNone(self.ic._float("")); self.assertIsNone(self.ic._float("nan"))

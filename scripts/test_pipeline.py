#!/usr/bin/env python3
"""
test_pipeline.py — offline unit tests for the budget ledger, the Places refresh
decision logic and the refresh orchestrator's helpers. No network, no keys.

    cd scripts && python3 -m unittest test_pipeline -v
"""
from __future__ import annotations
import os, sys, json, tempfile, unittest, datetime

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

    def test_replace_source_reconciles(self):
        budget.charge("apify", 0.35); budget.charge("apify", 0.35)
        budget.replace_source("apify", 0.12)
        self.assertAlmostEqual(budget.spent("apify"), 0.12)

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
        self.assertAlmostEqual(big, 600 * budget.PRICES["places_details_pro"])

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
        self.assertEqual(patch, {})                      # not hidden — was grounded before
        self.assertIsNotNone(call)
        self.assertIn("partial_halal", call)

    def test_partial_reject_downgrades_to_unverified(self):
        action, patch, call, _ = self.rs.decide(self.row(halal_status="partial_halal"),
                                                self.res("reject"))
        self.assertEqual(action, "downgrade-unverified")
        self.assertEqual(patch["halal_status"], "unverified")
        self.assertIsNotNone(call)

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


if __name__ == "__main__":
    unittest.main()

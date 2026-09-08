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
             "GOOGLE_PLACES_API_KEY": "g"}.items():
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


if __name__ == "__main__":
    unittest.main()

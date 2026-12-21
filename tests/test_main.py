import unittest
import io
import sys
from datetime import datetime, timedelta
from unittest.mock import patch

_stdout = sys.stdout
sys.stdout = io.StringIO()
try:
    import main
finally:
    sys.stdout = _stdout


class ScanReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, 12, 0, tzinfo=main.IST)
        self.date = "20261205"
        self.show = {
            "movie": "Example Film",
            "time": "6:00 PM",
            "start": (self.now + timedelta(hours=6)).isoformat(),
            "classes": {"SILVER": {"price": 100, "status": "3"}},
        }
        self.state = {"INTO": {self.date: {"101": self.show}}}
        self.scanned = {("INTO", self.date)}

    def test_missing_show_is_marked_removed_without_marking_seats_sold_out(self):
        main.reconcile_scanned_state(self.state, self.scanned, set(), set(), self.now)
        self.assertTrue(self.show["removed"])
        self.assertEqual(self.show["classes"]["SILVER"]["status"], "3")
        self.assertEqual(self.show["removed_at"], self.now.isoformat(timespec="seconds"))

    def test_returning_show_is_restored(self):
        self.show.update(removed=True, removed_at="2026-12-05T11:00:00+05:30")
        present = {("INTO", self.date, "101")}
        seen = {("INTO", self.date, "101", "SILVER")}
        main.reconcile_scanned_state(self.state, self.scanned, present, seen, self.now)
        self.assertFalse(self.show["removed"])
        self.assertEqual(self.show["classes"]["SILVER"]["status"], "3")
        self.assertIn("restored_at", self.show)

    def test_missing_category_on_present_show_is_marked_sold_out(self):
        present = {("INTO", self.date, "101")}
        main.reconcile_scanned_state(self.state, self.scanned, present, set(), self.now)
        self.assertFalse(self.show.get("removed", False))
        self.assertEqual(self.show["classes"]["SILVER"]["status"], "0")


class RuleRecheckTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, 12, 0, tzinfo=main.IST)
        self.date = "20261206"
        self.show = {
            "movie": "Dune: Part Three",
            "language": "English",
            "start": datetime(2026, 12, 6, 18, 0, tzinfo=main.IST).isoformat(),
            "classes": {"SILVER": {"price": 100, "status": "3"}},
            "tracked_by_rules": [{"rule_id": "r1", "rule": "Dune", "tracked_at": "2026-12-05T10:00:00+05:30"}],
        }
        self.state = {"INTO": {self.date: {"101": self.show}}}
        self.rule = {
            "id": "r1", "name": "Dune", "movie": "Dune", "venues": [], "languages": [],
            "days": [], "from": "", "to": "", "per_day": False,
            "time": {"from": "", "to": ""}, "mode": "all",
        }

    def test_editing_rule_removes_shows_that_no_longer_match(self):
        changed_rule = {**self.rule, "movie": "Different Film", "name": "Different Film"}
        with patch.dict(main.TRACK_CHATS, {"INTO": "-100123"}):
            main.apply_rules(self.state, [changed_rule], {}, self.now)
        self.assertNotIn("tracked_by_rules", self.show)

    def test_editing_rule_adds_newly_matching_shows(self):
        self.show.pop("tracked_by_rules")
        with patch.dict(main.TRACK_CHATS, {"INTO": "-100123"}), patch.object(
            main, "ensure_rule_thread", return_value={"thread_id": 55}
        ):
            added = main.apply_rules(self.state, [self.rule], {}, self.now)
        self.assertEqual(added, 1)
        self.assertEqual(self.show["tracked_by_rules"][0]["rule_id"], "r1")

    def test_rule_button_uses_site_directory(self):
        with patch.object(main, "MINI_APP_URL", "https://example.github.io/bot/index.html?old=1"):
            markup = main._rule_markup("INTO", "r1", self.now)
        url = markup["inline_keyboard"][0][0]["url"]
        self.assertEqual(url, "https://example.github.io/bot/tracked.html?view=rule&venue=INTO&rule_id=r1&week=20261205")


class ScanHealthTests(unittest.TestCase):
    def test_records_partial_health_per_theatre_and_preserves_last_success(self):
        meta = {"scan_health": {"INTO": {"last_success_at": "2026-12-05T10:00:00+05:30"}}}
        now = datetime(2026, 12, 5, 12, 0, tzinfo=main.IST)
        main.record_scan_health(meta, {"INTO": {"ok": 2, "failed": 1}, "PVHR": {"ok": 0, "failed": 3}}, now)
        self.assertEqual(meta["scan_health"]["INTO"]["last_result"], "partial")
        self.assertEqual(meta["scan_health"]["INTO"]["last_success_at"], now.isoformat(timespec="seconds"))
        self.assertEqual(meta["scan_health"]["PVHR"]["last_result"], "failed")
        self.assertNotIn("last_success_at", meta["scan_health"]["PVHR"])


if __name__ == "__main__":
    unittest.main()

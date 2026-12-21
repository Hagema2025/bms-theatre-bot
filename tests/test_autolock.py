import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from autolock import send_autolock, send_message


class AutoLockTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
        self.show = {
            "start": "2026-12-22T12:00:00+00:00",
            "url": "https://in.bookmyshow.com/movies/chennai/seat-layout/ET123/INTO/123/20261222",
            "movie": "Example", "dimension": "3D",
            "classes": {"SILVER": {"price": 100, "status": "3"},
                        "GOLD": {"price": 200, "status": "0"}},
            "tracked_by_rules": [{"rule_id": "a"}, {"rule_id": "b"}],
        }
        self.state = {"INTO": {"20261222": {"123": self.show}}}
        self.rules = {key: {"autolock": {"enabled": True, "venues": {
            "INTO": {"enabled": True, "seat_count": count}}}} for key, count in [("a", 3), ("b", 2)]}
        self.observed = {("INTO", "20261222", "123", "SILVER"), ("INTO", "20261222", "123", "GOLD")}
        self.calls = []

    def deliver(self, show, categories, count):
        self.calls.append((categories, count))
        return True

    def test_overlap_and_repeat_are_deduplicated(self):
        self.assertEqual(send_autolock(self.state, self.rules, self.observed, self.now, self.deliver), 1)
        self.assertEqual(self.calls, [(["SILVER"], 3)])
        self.assertEqual(send_autolock(self.state, self.rules, self.observed, self.now, self.deliver), 0)
        self.assertEqual(self.show["classes"]["SILVER"]["autolock_ntfy"]["rule_id"], "a")

    def test_failed_delivery_retries_and_stale_data_never_sends(self):
        self.assertEqual(send_autolock(self.state, self.rules, set(), self.now, self.deliver), 0)
        self.assertEqual(send_autolock(self.state, self.rules, self.observed, self.now, lambda *args: False), 0)
        self.assertEqual(send_autolock(self.state, self.rules, self.observed, self.now, self.deliver), 1)

    def test_disabled_budget_and_removed(self):
        self.rules["a"]["mode"] = "budget"
        self.rules["a"]["max_price"] = 50
        self.rules["b"]["autolock"]["enabled"] = False
        self.assertEqual(send_autolock(self.state, self.rules, self.observed, self.now, self.deliver), 0)
        self.show["removed"] = True
        self.rules["b"]["autolock"]["enabled"] = True
        self.assertEqual(send_autolock(self.state, self.rules, self.observed, self.now, self.deliver), 0)

    @patch.dict(os.environ, {"NTFY_URL": "https://ntfy.example", "NTFY_AUTOLOCK_TOPIC": "private", "NTFY_TOKEN": ""})
    @patch("autolock.urlopen")
    def test_payload_matches_receiver(self, open_url):
        open_url.return_value.__enter__.return_value.status = 200
        self.assertTrue(send_message(self.show, ["SILVER"], 3))
        request = open_url.call_args.args[0]
        self.assertEqual(request.data.decode(), "FORMAT=3D\n" + self.show["url"] +
                         "\nCATEGORY=[SILVER]\nSEAT_COUNT=3\nADJACENT=true")

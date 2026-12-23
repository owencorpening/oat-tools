"""tile_changes.py: deltas, rates, good/bad, glow buckets, the 24 h fallback
and Mark seen. Run: python3 -m unittest test_tile_changes (in stats-scraper/)."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import tile_changes as tc

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc)
CT = ZoneInfo("America/Chicago")


class ChangeTest(unittest.TestCase):
    def test_up_is_good_counts_per_hour_under_a_day(self):
        c = tc.change("github", 162, 150, NOW - timedelta(hours=6), NOW)
        self.assertEqual(c["state"], "changed")
        self.assertEqual((c["delta"], c["direction"], c["good"]), (12, "up", True))
        self.assertEqual((c["per"], c["rate"]), ("hour", 2.0))
        self.assertEqual((c["deltaText"], c["rateText"]), ("+12", "+2.0/h"))

    def test_rate_is_per_day_when_the_baseline_is_over_a_day_old(self):
        c = tc.change("cws", 97, 100, NOW - timedelta(days=3), NOW)
        self.assertEqual((c["delta"], c["direction"], c["good"]), (-3, "down", False))
        self.assertEqual((c["per"], c["rateText"]), ("day", "-1.0/day"))
        self.assertEqual(c["deltaText"], "-3")

    def test_exactly_24_hours_is_still_per_hour(self):
        self.assertEqual(tc.change("kit", 14, 12, NOW - timedelta(hours=24), NOW)["per"], "hour")

    def test_a_fresh_baseline_rates_as_at_least_an_hour(self):
        c = tc.change("site", 103, 100, NOW - timedelta(minutes=5), NOW)
        self.assertEqual(c["rate"], 3.0)

    def test_up_is_bad_for_spend(self):
        up = tc.change("fallacy", 0.03, 0.02, NOW - timedelta(hours=2), NOW)
        self.assertEqual((up["direction"], up["good"]), ("up", False))
        self.assertEqual(up["deltaText"], "+$0.010")
        down = tc.change("fallacy", 0.0, 0.02, NOW - timedelta(hours=2), NOW)
        self.assertTrue(down["good"])
        self.assertTrue(tc.change("work", 5, 3, NOW - timedelta(hours=2), NOW)["good"], "more open work is good")

    def test_every_tile_declares_up_good_or_bad(self):
        for tile, (label, unit, up) in tc.METRICS.items():
            self.assertIn(up, ("good", "bad"), tile)
            self.assertIn(unit, ("count", "cents", "usd"), tile)
        bad = {t for t, m in tc.METRICS.items() if m[2] == "bad"}
        self.assertEqual(bad, {"fallacy"})

    def test_money_in_cents(self):
        c = tc.change("money", 1550, 1000, NOW - timedelta(hours=2), NOW)
        self.assertEqual((c["deltaText"], c["rateText"], c["good"]), ("+$5.50", "+$2.75/h", True))

    def test_no_change_and_missing_values(self):
        self.assertEqual(tc.change("github", 150, 150, NOW - timedelta(hours=1), NOW)["state"], "same")
        self.assertEqual(tc.change("github", None, 150, NOW - timedelta(hours=1), NOW)["state"], "none")
        self.assertEqual(tc.change("github", 150, None, NOW - timedelta(hours=1), NOW)["state"], "new")

    def test_glow_buckets_scale_with_the_relative_change(self):
        at = NOW - timedelta(hours=1)
        self.assertEqual(tc.change("github", 1010, 1000, at, NOW)["bucket"], "small")    # 1%
        self.assertEqual(tc.change("github", 1100, 1000, at, NOW)["bucket"], "medium")   # 10%
        self.assertEqual(tc.change("github", 1300, 1000, at, NOW)["bucket"], "large")    # 30%
        self.assertEqual(tc.change("github", 700, 1000, at, NOW)["bucket"], "large")     # -30%
        frm0 = tc.change("kit", 2, 0, at, NOW)
        self.assertEqual((frm0["bucket"], frm0["rel"]), ("large", None))


class CompareTest(unittest.TestCase):
    def test_against_a_mark_seen_baseline(self):
        base = {"at": "2026-12-16T15:00:00Z", "values": {"github": 100, "fallacy": 0.5}, "metrics": tc.metric_names()}
        out = tc.compare({"github": 110, "fallacy": 0.5}, base, {}, NOW)
        self.assertEqual((out["source"], out["since"]), ("mark", "2026-12-16T15:00:00Z"))
        self.assertEqual(out["tiles"]["github"]["per"], "day")
        self.assertEqual(out["tiles"]["github"]["rateText"], "+5.0/day")
        self.assertEqual(out["tiles"]["fallacy"]["state"], "same")

    def test_a_metric_new_since_the_baseline(self):
        base = {"at": "2026-12-18T09:00:00Z", "values": {"github": 100}}
        out = tc.compare({"github": 100, "kit": 12}, base, {"kit": 3}, NOW)
        self.assertEqual(out["tiles"]["kit"]["state"], "new", "a tile the baseline never saw is new, not compared with 24 h ago")

    def test_a_tile_whose_metric_changed_reads_as_new(self):
        """GitHub went from repo page views to unique visitors on Dec 22: a
        baseline of views isn't compared with a count of visitors."""
        old = {"at": "2026-12-18T09:00:00Z", "values": {"github": 2000, "kit": 10}}   # no metrics: the old names
        out = tc.compare({"github": 400, "kit": 12}, old, {}, NOW)
        self.assertEqual(out["tiles"]["github"]["state"], "new")
        self.assertEqual(out["tiles"]["kit"]["delta"], 2, "other tiles still compare")
        named = {**old, "metrics": {**tc.metric_names(), "github": "repo page views, all days"}}
        self.assertEqual(tc.compare({"github": 400}, named, {}, NOW)["tiles"]["github"]["state"], "new")
        same = {**old, "metrics": tc.metric_names()}
        self.assertEqual(tc.compare({"github": 2100}, same, {}, NOW)["tiles"]["github"]["delta"], 100)

    def test_missing_baseline_uses_24_hours_ago(self):
        out = tc.compare({"github": 120, "kit": 12, "work": 4}, None, {"github": 100, "kit": 12, "work": None}, NOW)
        self.assertEqual(out["source"], "24h")
        self.assertEqual(out["since"], "2026-12-17T15:00:00Z")
        self.assertEqual(out["tiles"]["github"]["delta"], 20)
        self.assertEqual(out["tiles"]["github"]["per"], "hour")
        self.assertEqual(out["tiles"]["kit"]["state"], "same")
        self.assertEqual(out["tiles"]["work"]["state"], "none", "no history 24 h back: no change shown")

    def test_an_unreadable_baseline_falls_back_to_24_hours(self):
        self.assertEqual(tc.compare({"github": 1}, {"at": "garbage", "values": {}}, {}, NOW)["source"], "24h")
        self.assertEqual(tc.compare({"github": 1}, {"at": "2026-12-18T09:00:00Z"}, {}, NOW)["source"], "24h")


class HistoryTest(unittest.TestCase):
    def test_value_at_takes_the_last_point_at_or_before(self):
        pts = [(NOW - timedelta(hours=30), 5), (NOW - timedelta(hours=25), 7), (NOW - timedelta(hours=2), 9)]
        self.assertEqual(tc.value_at(pts, NOW - timedelta(hours=24)), 7)
        self.assertIsNone(tc.value_at(pts, NOW - timedelta(hours=40)))

    def test_daily_points_count_back_from_the_total(self):
        pts = tc.daily_points({"2026-12-15": 2, "2026-12-16": 3, "2026-12-17": 4}, 20, CT)
        # After Dec 17 the total was 20, after Dec 16 it was 16, after Dec 15 it was 13.
        at = {w.date().isoformat(): v for w, v in pts}
        self.assertEqual(at, {"2026-12-18": 20, "2026-12-17": 16, "2026-12-16": 13})
        # 24 h before Dec 18 15:00 UTC is Dec 17 09:00 CT: only Dec 16 was complete.
        self.assertEqual(tc.value_at(pts, NOW - timedelta(hours=24)), 16)


class MarkSeenTest(unittest.TestCase):
    def test_copies_the_last_build_values_with_the_time(self):
        with tempfile.TemporaryDirectory() as d:
            vals, base = os.path.join(d, "tile-values.json"), os.path.join(d, "sub", "baseline.json")
            tc.write_json(vals, {"at": "2026-12-18T14:00:00Z", "values": {"github": 155, "fallacy": 0.02}})
            out = tc.mark_seen(vals, base, now=NOW)
            with open(base) as f:
                saved = json.load(f)
            self.assertEqual(saved, out)
            self.assertEqual(saved["at"], "2026-12-18T15:00:00Z")
            self.assertEqual(saved["values"], {"github": 155, "fallacy": 0.02})
            self.assertNotIn("metrics", saved, "old values: their metrics are the legacy ones, not today's")
            tc.write_json(vals, {"at": "2026-12-22T14:00:00Z", "values": {"github": 40}, "metrics": tc.metric_names()})
            self.assertEqual(tc.mark_seen(vals, base, now=NOW)["metrics"], tc.metric_names())

    def test_no_values_yet_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                tc.mark_seen(os.path.join(d, "missing.json"), os.path.join(d, "baseline.json"))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for vscode_stats.py: the two store parsers (against answers saved
on 2026-12-03, testdata/vscode-*.json), retries, the history file and the
dashboard summary.

Run: python3 -m unittest test_vscode_stats (in stats-scraper/).
"""
import copy
import csv
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vscode_stats as vs  # noqa: E402

MARKETPLACE = json.loads((HERE / "testdata/vscode-marketplace.json").read_text())
OPENVSX = json.loads((HERE / "testdata/vscode-openvsx.json").read_text())
UTC = dt.timezone.utc


def row(ts, mp, ov, version="0.2.1", installs=1):
    """mp is Marketplace downloads; installs is the separate, smaller count."""
    return {"timestamp_utc": ts, "marketplace_installs": str(installs), "marketplace_updates": "0",
            "openvsx_downloads": str(ov), "version": version, "marketplace_downloads": str(mp)}


class ParseMarketplace(unittest.TestCase):
    def test_saved_answer(self):
        got = vs.parse_marketplace(MARKETPLACE)
        self.assertEqual(got, {"installs": 1, "updates": 0, "downloads": 40, "version": "0.2.1", "rating": None})

    def test_reads_update_count_and_rating_when_present(self):
        data = copy.deepcopy(MARKETPLACE)
        data["results"][0]["extensions"][0]["statistics"] += [
            {"statisticName": "updateCount", "value": 7.0},
            {"statisticName": "averagerating", "value": 4.5}]
        got = vs.parse_marketplace(data)
        self.assertEqual((got["updates"], got["rating"]), (7, 4.5))

    def test_no_such_extension(self):
        with self.assertRaisesRegex(vs.VscodeStatsError, "doesn't list"):
            vs.parse_marketplace({"results": [{"extensions": []}]})

    def test_no_statistics(self):
        data = copy.deepcopy(MARKETPLACE)
        del data["results"][0]["extensions"][0]["statistics"]
        with self.assertRaisesRegex(vs.VscodeStatsError, "no statistics"):
            vs.parse_marketplace(data)

    def test_garbage(self):
        with self.assertRaises(vs.VscodeStatsError):
            vs.parse_marketplace({"message": "nope"})


class ParseOpenVsx(unittest.TestCase):
    def test_saved_answer(self):
        self.assertEqual(vs.parse_openvsx(OPENVSX), {"downloads": 145, "version": "0.2.1"})

    def test_error_answer(self):
        with self.assertRaisesRegex(vs.VscodeStatsError, "not found"):
            vs.parse_openvsx({"error": "Extension not found: owencorpening.oat-cheatsheets"})

    def test_other_extension(self):
        data = dict(OPENVSX, name="something-else")
        with self.assertRaisesRegex(vs.VscodeStatsError, "not owencorpening.oat-cheatsheets"):
            vs.parse_openvsx(data)

    def test_missing_count(self):
        data = {k: v for k, v in OPENVSX.items() if k != "downloadCount"}
        with self.assertRaisesRegex(vs.VscodeStatsError, "no downloadCount"):
            vs.parse_openvsx(data)


class Fetch(unittest.TestCase):
    def test_three_tries_then_error(self):
        sleeps = []
        err = vs.urllib.error.URLError("down")
        with mock.patch.object(vs.urllib.request, "urlopen", side_effect=err) as op:
            with self.assertRaisesRegex(vs.VscodeStatsError, "after 3 tries"):
                vs.fetch_json(vs.OPENVSX_URL, sleep=sleeps.append)
        self.assertEqual(op.call_count, 3)
        self.assertEqual(sleeps, [5, 10])

    def test_succeeds_on_a_retry(self):
        ok = mock.MagicMock()
        ok.__enter__.return_value = ok
        ok.read.return_value = json.dumps(OPENVSX).encode()
        with mock.patch.object(vs.urllib.request, "urlopen",
                               side_effect=[vs.urllib.error.URLError("blip"), ok]):
            self.assertEqual(vs.fetch_json(vs.OPENVSX_URL, sleep=lambda s: None)["downloadCount"], 145)


class History(unittest.TestCase):
    def test_row_from_saved_answers(self):
        mp, ov = vs.fetch_both(lambda url, *a: MARKETPLACE if "visualstudio" in url else OPENVSX)
        r = vs.make_row(mp, ov, dt.datetime(2026, 12, 3, 19, 5, 9, tzinfo=UTC))
        self.assertEqual(r, {"timestamp_utc": "2026-12-03T19:05:09Z", "marketplace_installs": 1,
                             "marketplace_updates": 0, "openvsx_downloads": 145, "version": "0.2.1",
                             "marketplace_downloads": 40})

    def test_append_writes_header_once(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "vscode"
            vs.append_row(out, row("2026-12-03T10:15:00Z", 1, 145))
            vs.append_row(out, row("2026-12-04T10:15:00Z", 2, 150))
            with (out / "history.csv").open(newline="") as f:
                rows = list(csv.reader(f))
        self.assertEqual(rows[0], vs.FIELDS)
        self.assertEqual(len(rows), 3)

    def test_failed_pull_keeps_last_good_row(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            vs.append_row(out, row("2026-12-03T10:15:00Z", 1, 145))
            vs.write_status(out, True, "2026-12-03T10:15:00Z")
            st = vs.write_status(out, False, "2026-12-04T10:15:00Z", "open-vsx.org: HTTP 503 after 3 tries")
            self.assertEqual(len(vs.read_history(out / "history.csv")), 1)
        self.assertEqual(st, {"ok": False, "at": "2026-12-04T10:15:00Z",
                              "error": "open-vsx.org: HTTP 503 after 3 tries", "lastGood": "2026-12-03T10:15:00Z"})


class Summary(unittest.TestCase):
    def test_empty(self):
        self.assertIsNone(vs.summarize([]))

    def test_one_row_has_no_changes(self):
        s = vs.summarize([row("2026-12-03T10:15:00Z", 1, 145)])
        self.assertEqual(s["latest"], {"marketplace": 1, "openvsx": 145})
        self.assertIsNone(s["change24h"])
        self.assertIsNone(s["change7d"])
        self.assertEqual(s["daily"], [{"x": "2026-12-03", "marketplace": 1, "openvsx": 145}])
        self.assertEqual(s["marketplaceInstalls"], 1)

    def test_marketplace_means_downloads_not_installs(self):
        rows = [row("2026-11-26T10:20:00Z", 40, 100, installs=1),
                row("2026-12-02T10:15:00Z", 84, 330, installs=1),
                row("2026-12-03T10:15:00Z", 88, 337, installs=1)]
        s = vs.summarize(rows)
        self.assertEqual(s["latest"], {"marketplace": 88, "openvsx": 337})
        self.assertEqual(s["marketplaceInstalls"], 1)
        self.assertEqual(s["change24h"]["marketplace"], 4)
        self.assertEqual(s["change7d"]["marketplace"], 48)
        self.assertEqual([d["marketplace"] for d in s["daily"]], [40, 84, 88])
        self.assertNotIn("marketplaceDownloads", s)

    def test_changes_pair_with_nearby_pulls(self):
        rows = [row("2026-11-26T10:20:00Z", 0, 100),   # ~7 days before the last
                row("2026-12-02T10:17:00Z", 1, 140),   # 23 h 58 min before: counts as 24 h
                row("2026-12-02T20:00:00Z", 1, 142),   # a manual refresh, not ~24 h back
                row("2026-12-03T10:15:00Z", 3, 150)]
        s = vs.summarize(rows)
        self.assertEqual(s["change24h"], {"since": "2026-12-02T10:17:00Z", "marketplace": 2, "openvsx": 10})
        self.assertEqual(s["change7d"], {"since": "2026-11-26T10:20:00Z", "marketplace": 3, "openvsx": 50})

    def test_no_24h_change_when_the_gap_is_too_big(self):
        s = vs.summarize([row("2026-12-01T10:15:00Z", 0, 100), row("2026-12-03T10:15:00Z", 1, 145)])
        self.assertIsNone(s["change24h"])

    def test_daily_keeps_each_local_days_last_row(self):
        # 2026-12-04T03:00Z is still Dec 3 in Chicago.
        rows = [row("2026-12-03T10:15:00Z", 1, 145), row("2026-12-04T03:00:00Z", 2, 147),
                row("2026-12-04T10:15:00Z", 2, 150)]
        self.assertEqual([(d["x"], d["openvsx"]) for d in vs.summarize(rows)["daily"]],
                         [("2026-12-03", 147), ("2026-12-04", 150)])


class Guard(unittest.TestCase):
    def test_vscode_has_its_own_daily_clock(self):
        import pull_guard
        cfg = {"lastRun": "2026-12-03", "cws": {"lastRun": "2026-12-03"}, "vscode": {"lastRun": "2026-12-02"}}
        self.assertTrue(pull_guard.check(cfg, "vscode", dt.date(2026, 12, 3))[0])
        cfg["vscode"]["lastRun"] = "2026-12-03"
        self.assertFalse(pull_guard.check(cfg, "vscode", dt.date(2026, 12, 3))[0])


if __name__ == "__main__":
    unittest.main()

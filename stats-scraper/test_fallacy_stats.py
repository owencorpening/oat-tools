#!/usr/bin/env python3
"""Tests for fallacy_stats.py: the Worker /stats parser (against the answer
saved on 2026-12-04, testdata/fallacy-worker-stats.json), the PyPI parsers
(testdata/pypi-fallacy-detector.json, saved the same day, and
testdata/pypistats-recent.json, shaped like pypistats' documented answer,
since the package had no data there yet), empty PyPI, a failed /stats, the
token file rules, the one-alert rule, and the 7-day run count.

No network: every fetch is a stub. HOME-independent: token files, output
folders and the failures log are in temp dirs.

Run: python3 -m unittest test_fallacy_stats (in stats-scraper/).
"""
import copy
import csv
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fallacy_stats as fs  # noqa: E402

WORKER = json.loads((HERE / "testdata/fallacy-worker-stats.json").read_text())
PYPI = json.loads((HERE / "testdata/pypi-fallacy-detector.json").read_text())
PYPISTATS = json.loads((HERE / "testdata/pypistats-recent.json").read_text())


def wrow(ts, day, runs, month_runs, month="2026-12", away=0, spent=0.0, cap_hit=False):
    return {"timestamp_utc": ts, "day": day, "today_runs": str(runs), "today_spent_usd": str(spent),
            "today_cap_usd": "0.25", "today_turned_away": str(away), "today_cap_hit": str(cap_hit),
            "month": month, "month_runs": str(month_runs), "month_spent_usd": "0.01",
            "month_cap_usd": "3.0", "month_cap_hit": "False", "model": "claude-haiku-4-5"}


class Tmp(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.dir = Path(self._t.name)
        self.out = self.dir / "fallacy"
        self.token = self.dir / "token"
        self.log = self.dir / "failures.log"
        p = mock.patch.object(fs, "FAILURES_LOG", self.log)
        p.start(); self.addCleanup(p.stop)
        # notify-send must never really run in tests
        n = mock.patch.object(fs.subprocess, "run")
        self.notify = n.start(); self.addCleanup(n.stop)
        self.addCleanup(self._t.cleanup)

    def good_token(self):
        self.token.write_text("t" * 48 + "\n")
        os.chmod(self.token, 0o600)


class ParseWorker(unittest.TestCase):
    def test_saved_answer(self):
        r = fs.parse_worker(WORKER)
        self.assertEqual((r["day"], r["today_runs"], r["month_runs"]), ("2026-12-04", 1, 6))
        self.assertAlmostEqual(r["month_spent_usd"], 0.019346)
        self.assertEqual((r["today_cap_usd"], r["month_cap_usd"]), (0.25, 3.0))
        self.assertFalse(r["today_cap_hit"])

    def test_wrong_token_answer(self):
        with self.assertRaisesRegex(fs.StatsError, "token doesn't match"):
            fs.parse_worker({"error": "not_found"})

    def test_missing_field(self):
        d = copy.deepcopy(WORKER); del d["month_runs"]
        with self.assertRaisesRegex(fs.StatsError, "no month_runs"):
            fs.parse_worker(d)


class ParsePypi(unittest.TestCase):
    def test_version(self):
        self.assertEqual(fs.parse_pypi(PYPI), "0.1.4")

    def test_counts(self):
        self.assertEqual(fs.parse_pypistats(PYPISTATS), {"last_day": 3, "last_week": 12, "last_month": 41})

    def test_empty_is_no_data(self):
        for empty in ({}, {"data": {}}, {"data": None}, []):
            with self.assertRaises(fs.NoData):
                fs.parse_pypistats(empty)


class Token(Tmp):
    def test_missing(self):
        self.assertEqual(fs.read_token(self.token)[0], None)
        self.assertIn("no token file", fs.read_token(self.token)[1])

    def test_readable_by_others_is_refused(self):
        self.token.write_text("abc"); os.chmod(self.token, 0o644)
        tok, why = fs.read_token(self.token)
        self.assertIsNone(tok)
        self.assertIn("chmod 600", why)

    def test_good(self):
        self.good_token()
        self.assertEqual(fs.read_token(self.token), ("t" * 48, None))


class WorkerPull(Tmp):
    def test_ok_appends_a_row(self):
        self.good_token()
        seen = {}
        def fetch(url, headers=None, **k):
            seen.update(headers or {}); return WORKER
        self.assertEqual(fs.pull_worker(self.out, fetch=fetch, token_file=self.token), 0)
        self.assertEqual(seen["Authorization"], "Bearer " + "t" * 48)
        rows = fs.read_rows(self.out / "worker.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["month_runs"], "6")
        self.assertEqual(fs.read_status(self.out / "worker-status.json")["state"], "ok")

    def test_failed_stats_keeps_rows_and_alerts_once(self):
        self.good_token()
        fs.pull_worker(self.out, fetch=lambda *a, **k: WORKER, token_file=self.token)
        def down(*a, **k):
            raise fs.StatsError("fallacy-detector.owencorpening.workers.dev: HTTP 503 after 3 tries")
        self.assertEqual(fs.pull_worker(self.out, fetch=down, token_file=self.token), 1)
        first = fs.read_status(self.out / "worker-status.json")
        self.assertEqual(fs.pull_worker(self.out, fetch=down, token_file=self.token), 1)
        st = fs.read_status(self.out / "worker-status.json")
        self.assertEqual(st["state"], "error")
        self.assertEqual(st["since"], first["since"], "since stays at the first failure")
        self.assertEqual(len(fs.read_rows(self.out / "worker.csv")), 1, "a failure appends nothing")
        self.assertEqual(self.log.read_text().count("fallacy worker FAILED"), 1, "one alert, not one per run")
        self.assertEqual(self.notify.call_count, 1)
        # back to ok: since clears; a later failure alerts again
        fs.pull_worker(self.out, fetch=lambda *a, **k: WORKER, token_file=self.token)
        self.assertIsNone(fs.read_status(self.out / "worker-status.json")["since"])
        fs.pull_worker(self.out, fetch=down, token_file=self.token)
        self.assertEqual(self.log.read_text().count("fallacy worker FAILED"), 2)

    def test_no_token_hourly_exits_0_refresh_exits_1(self):
        never = lambda *a, **k: self.fail("no call without a token")
        self.assertEqual(fs.pull_worker(self.out, fetch=never, token_file=self.token), 0)
        self.assertEqual(fs.pull_worker(self.out, require_token=True, fetch=never, token_file=self.token), 1)
        st = fs.read_status(self.out / "worker-status.json")
        self.assertEqual(st["state"], "no-token")
        self.assertFalse(self.log.exists(), "never worked, so no alert")

    def test_token_gone_after_working_alerts(self):
        self.good_token()
        fs.pull_worker(self.out, fetch=lambda *a, **k: WORKER, token_file=self.token)
        self.token.unlink()
        fs.pull_worker(self.out, fetch=lambda *a, **k: WORKER, token_file=self.token)
        fs.pull_worker(self.out, fetch=lambda *a, **k: WORKER, token_file=self.token)
        self.assertEqual(self.log.read_text().count("no stats token"), 1)

    def test_token_never_printed(self):
        self.good_token()
        def down(*a, **k):
            raise fs.StatsError("HTTP 500")
        with mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err:
            fs.pull_worker(self.out, fetch=lambda *a, **k: WORKER, token_file=self.token)
            fs.pull_worker(self.out, fetch=down, token_file=self.token)
        printed = "".join(str(c) for c in out.mock_calls + err.mock_calls)
        self.assertNotIn("t" * 48, printed)
        for f in self.out.iterdir():
            self.assertNotIn("t" * 48, f.read_text())


class PypiPull(Tmp):
    def test_counts_and_version(self):
        fetch = lambda url, *a, **k: PYPI if "pypi.org/pypi" in url else PYPISTATS
        self.assertEqual(fs.pull_pypi(self.out, fetch=fetch), 0)
        s = fs.summarize_pypi(fs.read_rows(self.out / "pypi.csv"))
        self.assertEqual((s["version"], s["last_week"], s["noData"]), ("0.1.4", 12, False))

    def test_404_is_no_data_not_an_error(self):
        def fetch(url, *a, not_found=None, **k):
            if "pypistats" in url:
                raise not_found()
            return PYPI
        self.assertEqual(fs.pull_pypi(self.out, fetch=fetch), 0)
        s = fs.summarize_pypi(fs.read_rows(self.out / "pypi.csv"))
        self.assertTrue(s["noData"])
        self.assertEqual(s["version"], "0.1.4")
        self.assertEqual(fs.read_status(self.out / "pypi-status.json")["state"], "ok")

    def test_empty_answer_is_no_data(self):
        fetch = lambda url, *a, **k: PYPI if "pypi.org/pypi" in url else {"data": {}}
        self.assertEqual(fs.pull_pypi(self.out, fetch=fetch), 0)
        self.assertTrue(fs.summarize_pypi(fs.read_rows(self.out / "pypi.csv"))["noData"])

    def test_rate_limit_is_an_error(self):
        def fetch(url, *a, **k):
            if "pypistats" in url:
                raise fs.StatsError("pypistats.org: HTTP 429 (rate limited) after 3 tries")
            return PYPI
        self.assertEqual(fs.pull_pypi(self.out, fetch=fetch), 1)
        self.assertFalse((self.out / "pypi.csv").exists())
        self.assertEqual(fs.read_status(self.out / "pypi-status.json")["state"], "error")

    def test_fetch_404_raises_no_data_at_once(self):
        err = fs.urllib.error.HTTPError(fs.PYPISTATS_URL, 404, "Not Found", {}, None)
        with mock.patch.object(fs.urllib.request, "urlopen", side_effect=err) as op:
            with self.assertRaises(fs.NoData):
                fs.fetch_json(fs.PYPISTATS_URL, not_found=fs.NoData, sleep=lambda s: None)
        self.assertEqual(op.call_count, 1)

    def test_fetch_429_waits_a_minute(self):
        err = fs.urllib.error.HTTPError(fs.PYPISTATS_URL, 429, "Too Many", {}, None)
        sleeps = []
        with mock.patch.object(fs.urllib.request, "urlopen", side_effect=err):
            with self.assertRaisesRegex(fs.StatsError, "rate limited"):
                fs.fetch_json(fs.PYPISTATS_URL, sleep=sleeps.append)
        self.assertEqual(sleeps, [60, 60])


class WeekRuns(unittest.TestCase):
    def test_empty(self):
        self.assertIsNone(fs.summarize_worker([]))

    def test_first_week_counts_the_month_since_launch(self):
        s = fs.summarize_worker([wrow("2026-12-04T01:17:22Z", "2026-12-04", 1, 6)])
        self.assertEqual((s["weekRuns"], s["weekApprox"], s["totalRuns"]), (6, False, 6))

    def test_window_start_row_is_exact(self):
        rows = [wrow("2026-12-04T01:00:00Z", "2026-12-04", 1, 6),
                wrow("2026-12-05T01:00:00Z", "2026-12-05", 2, 10),
                wrow("2026-12-11T23:00:00Z", "2026-12-11", 3, 30)]
        s = fs.summarize_worker(rows)
        # window Dec 5..11; at the Dec 5 row, runs before Dec 5 = 10 - 2 = 8
        self.assertEqual((s["weekRuns"], s["weekApprox"]), (22, False))
        self.assertEqual(s["weekFrom"], "2026-12-05")

    def test_gap_uses_the_last_earlier_row(self):
        rows = [wrow("2026-12-04T01:00:00Z", "2026-12-04", 1, 6),
                wrow("2026-12-12T09:00:00Z", "2026-12-12", 1, 20)]
        s = fs.summarize_worker(rows)
        self.assertEqual((s["weekRuns"], s["weekApprox"]), (14, True))

    def test_across_a_month_boundary(self):
        rows = [wrow("2026-12-28T01:00:00Z", "2026-12-28", 0, 40),
                wrow("2026-12-31T22:00:00Z", "2026-12-31", 5, 50),
                wrow("2027-01-02T10:00:00Z", "2027-01-02", 2, 7, month="2027-01")]
        s = fs.summarize_worker(rows)
        # window Dec 27..Jan 2; no row on Dec 27, so start = the earliest row
        # before it either, and the window doesn't reach back to launch → approx
        self.assertEqual(s["totalRuns"], 57)
        self.assertEqual(s["weekRuns"], 57)
        self.assertTrue(s["weekApprox"])

    def test_turned_away_and_cap_days(self):
        rows = [wrow("2026-12-04T01:00:00Z", "2026-12-04", 1, 6, away=2),
                wrow("2026-12-04T05:00:00Z", "2026-12-04", 3, 8, away=5, cap_hit=True),
                wrow("2026-12-05T05:00:00Z", "2026-12-05", 1, 9, away=1)]
        s = fs.summarize_worker(rows)
        self.assertEqual(s["weekAway"], 6)
        self.assertEqual(s["capHitDays"], ["2026-12-04"])
        self.assertEqual(s["todayAway"], 1)


if __name__ == "__main__":
    unittest.main()

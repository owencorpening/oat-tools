#!/usr/bin/env python3
"""Tests for bmc_stats.py: which ledger payments count (live, not refunded),
supporters by BMC id, the 7-day and week-before windows, active members,
zeros as real numbers, trackingSince kept from the first good pull, the
no-key rules, keeping the last good numbers on an error, and the token never
printed or saved.

No network: the Worker's answer is a stub.

Run: python3 -m unittest test_bmc_stats (in stats-scraper/).
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bmc_stats as bs  # noqa: E402

CENTRAL = dt.timezone(dt.timedelta(hours=-6))
NOW = dt.datetime(2026, 12, 10, 2, 0, tzinfo=dt.timezone.utc)   # Dec 9, 8pm Central
SECRET = "bmc-read-token-must-not-be-printed"


def ts(m, d):
    return int(dt.datetime(2026, m, d, 12, tzinfo=CENTRAL).timestamp())


LEDGER = {
    "payments": [
        {"id": "donation:1", "amount": 500, "currency": "USD", "created": ts(12, 9), "refunded": False, "supporter": "7", "live": True},
        {"id": "donation:2", "amount": 1500, "currency": "USD", "created": ts(12, 3), "refunded": False, "supporter": "7", "live": True},
        {"id": "extra_purchase:3", "amount": 300, "currency": "USD", "created": ts(12, 1), "refunded": False, "supporter": "8", "live": True},
        {"id": "donation:4", "amount": 900, "currency": "USD", "created": ts(12, 9), "refunded": True, "supporter": "9", "live": True},
        {"id": "donation:5", "amount": 500, "currency": "USD", "created": ts(12, 9), "refunded": False, "supporter": "1", "live": False},
    ],
    "subs": [{"id": "membership:1", "status": "active", "live": True}, {"id": "membership:2", "status": "cancelled", "live": True},
             {"id": "membership:3", "status": "active", "live": False}],
    "events": {"live": 6, "test": 2, "lastLive": 1765300000000, "lastTest": None},
}


class Summary(unittest.TestCase):
    def test_counts(self):
        d = bs.summarize(LEDGER, NOW, CENTRAL)
        self.assertEqual(d["allTime"], {"supporters": 2, "amount": 2300, "payments": 3})
        self.assertEqual(d["week"], {"supporters": 1, "amount": 2000, "payments": 2, "from": "2026-12-03"})
        self.assertEqual(d["prevWeek"], {"amount": 300, "payments": 1})
        self.assertEqual(d["members"], 1)
        self.assertEqual((d["events"]["live"], d["events"]["test"], d["events"]["lastTest"]), (6, 2, None))

    def test_empty_ledger_is_zero(self):
        d = bs.summarize({"payments": [], "subs": [], "events": {}}, NOW, CENTRAL)
        self.assertEqual(d["allTime"], {"supporters": 0, "amount": 0, "payments": 0})


class Main(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "stats"
        self.log = Path(self.tmp.name) / "failures.log"
        self.notified = []
        for p in (mock.patch.object(bs, "FAILURES_LOG", self.log),
                  mock.patch.object(bs.subprocess, "run", side_effect=self.fake_run)):
            p.start()
            self.addCleanup(p.stop)

    def fake_run(self, cmd, **kw):
        if cmd[0] == "notify-send":
            self.notified.append(cmd)
        return mock.Mock(stdout="", returncode=0)

    def run_main(self, *args, key=SECRET, get=None, now=NOW):
        out = io.StringIO()
        env = {"BMC_TEST_KEY": key} if key else {}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch.object(bs, "get", get or (lambda k, attempts=3: LEDGER)):
            if not key:
                os.environ.pop("BMC_TEST_KEY", None)
            rc = bs.main(["--out", str(self.out), *args], now=now, tz=CENTRAL)
        return rc, out.getvalue()

    def saved(self):
        return json.loads((self.out / bs.FILE).read_text())

    def test_ok_and_tracking_since_stays(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.saved()["status"], self.saved()["trackingSince"]), ("ok", "2026-12-09"))
        self.run_main(now=NOW + dt.timedelta(days=3))
        self.assertEqual(self.saved()["trackingSince"], "2026-12-09")

    def test_error_keeps_last_good_and_token_never_shown(self):
        self.run_main()
        def boom(k, attempts=3):
            raise RuntimeError("bmc-webhook Worker answered 401 (read token missing or wrong)")
        rc, out = self.run_main(get=boom)
        d = self.saved()
        self.assertEqual((rc, d["status"], d["allTime"]["amount"]), (1, "error", 2300))
        self.assertNotIn(SECRET, out)
        self.assertNotIn(SECRET, (self.out / bs.FILE).read_text())

    def test_no_key(self):
        rc, out = self.run_main(key=None)
        self.assertEqual((rc, self.saved()["status"]), (0, "no-key"))
        self.assertIn("bmc FAILED", out)
        self.run_main(key=None)
        self.assertEqual(self.log.read_text().count("bmc FAILED"), 1)
        self.assertEqual(len(self.notified), 1)
        rc, _ = self.run_main("--require-key", key=None)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()

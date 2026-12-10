#!/usr/bin/env python3
"""Tests for kit_stats.py: the 30-day daily count (local days, zeros kept),
the pull against stubbed Kit answers shaped like the real ones of 2026-12-09
(pagination.total_count, cursor paging), a missing total, the no-key rules
(hourly exit 0, Refresh now exit 1, one alert), keeping the last good numbers
on an error, and the key never printed.

No network: every request is a stub. HOME-independent: the output folder and
the failures log are in temp dirs.

Run: python3 -m unittest test_kit_stats (in stats-scraper/).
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
import kit_stats as ks  # noqa: E402

CENTRAL = dt.timezone(dt.timedelta(hours=-6))
NOW = dt.datetime(2026, 12, 10, 2, 0, tzinfo=dt.timezone.utc)   # Dec 9, 8pm Central
SECRET = "kit-test-key-must-not-be-printed"


def page(subs, total=None, next_cursor=None):
    pg = {"has_previous_page": False, "has_next_page": bool(next_cursor),
          "start_cursor": "a", "end_cursor": next_cursor or "z", "per_page": 1000}
    if total is not None:
        pg["total_count"] = total
    return {"subscribers": subs, "pagination": pg}


def sub(created, state="active"):
    return {"id": 1, "state": state, "created_at": created}


def fake_kit(confirmed=3, unconfirmed=1, form=4, recent_pages=None):
    """A stub for kit_stats.get: answers by path and status, records the calls."""
    recent_pages = recent_pages or [[sub("2026-12-10T01:39:27Z"), sub("2026-12-03T15:00:00Z")]]
    calls = []

    def get(key, path, params, attempts=3):
        calls.append((path, dict(params)))
        if path.startswith("/forms/"):
            return page([], total=form)
        if "include_total_count" in params:
            return page([], total=confirmed if params["status"] == "active" else unconfirmed)
        i = 0 if "after" not in params else int(params["after"])
        nxt = str(i + 1) if i + 1 < len(recent_pages) else None
        return page(recent_pages[i], next_cursor=nxt)
    return get, calls


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "stats"
        self.log = Path(self.tmp.name) / "failures.log"
        patches = [mock.patch.object(ks, "FAILURES_LOG", self.log),
                   mock.patch.object(ks.subprocess, "run", side_effect=self.fake_run)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.notified = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_run(self, cmd, **kw):
        if cmd[0] == "notify-send":
            self.notified.append(cmd)
        return mock.Mock(stdout="", returncode=0)

    def run_main(self, *args, key=SECRET, get=None):
        env = {"KIT_TEST_KEY": key} if key else {}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            if not key:
                os.environ.pop("KIT_TEST_KEY", None)
            with mock.patch.object(ks, "get", get or fake_kit()[0]):
                rc = ks.main(["--out", str(self.out), *args], now=NOW, tz=CENTRAL)
        return rc, out.getvalue()

    def saved(self):
        return json.loads((self.out / ks.FILE).read_text())


class Daily(unittest.TestCase):
    def test_thirty_local_days_with_zeros(self):
        today = dt.date(2026, 12, 9)
        days = ks.daily_counts([sub("2026-12-10T01:39:27Z"),   # 7:39pm Dec 9 Central
                                sub("2026-12-09T05:00:00Z"),   # 11pm Dec 8 Central
                                sub("2026-11-01T12:00:00Z")],  # before the window
                               today, CENTRAL)
        self.assertEqual(len(days), 30)
        self.assertEqual(days[0]["day"], "2026-11-10")
        self.assertEqual(days[-1], {"day": "2026-12-09", "n": 1})
        self.assertEqual(days[-2], {"day": "2026-12-08", "n": 1})
        self.assertEqual(sum(d["n"] for d in days), 2)


class Pull(Tmp):
    def test_ok_writes_counts(self):
        get, calls = fake_kit()
        rc, out = self.run_main(get=get)
        self.assertEqual(rc, 0, out)
        d = self.saved()
        self.assertEqual((d["status"], d["confirmed"], d["unconfirmed"], d["form"]),
                         ("ok", 3, 1, {"id": 10310461, "total": 4}))
        self.assertEqual(sum(x["n"] for x in d["daily"]), 2)
        self.assertEqual(len(calls), 4)
        recent = [p for path, p in calls if path == "/subscribers" and "created_after" in p][0]
        self.assertEqual(recent["status"], "active")
        self.assertEqual(recent["created_after"], "2026-11-10T06:00:00Z")  # midnight Nov 10 Central

    def test_pages_through_the_cursor(self):
        get, calls = fake_kit(recent_pages=[[sub("2026-12-01T18:00:00Z")], [sub("2026-12-02T18:00:00Z")]])
        rc, out = self.run_main(get=get)
        self.assertEqual(rc, 0, out)
        self.assertEqual(sum(x["n"] for x in self.saved()["daily"]), 2)
        self.assertEqual(len(calls), 5)

    def test_missing_total_is_an_error_and_keeps_last_good(self):
        self.run_main()
        good = self.saved()

        def no_total(key, path, params, attempts=3):
            return page([])
        rc, out = self.run_main(get=no_total)
        self.assertEqual(rc, 1)
        d = self.saved()
        self.assertEqual(d["status"], "error")
        self.assertIn("total_count", d["error"])
        self.assertEqual((d["confirmed"], d["fetched"]), (good["confirmed"], good["fetched"]))

    def test_key_never_printed_or_saved(self):
        def boom(key, path, params, attempts=3):
            raise RuntimeError("Kit answered 401 (key missing, wrong or not a v4 key) for /subscribers")
        _, out = self.run_main(get=boom)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(SECRET, (self.out / ks.FILE).read_text())


class NoKey(Tmp):
    def test_hourly_exits_0_refresh_exits_1_and_says_so(self):
        rc, out = self.run_main(key=None)
        self.assertEqual(rc, 0)
        self.assertIn("kit FAILED: no API key", out)
        self.assertEqual(self.saved()["status"], "no-key")
        rc, out = self.run_main("--require-key", key=None)
        self.assertEqual(rc, 1)
        self.assertIn("FAILED", out)

    def test_alerts_once_not_every_hour(self):
        self.run_main(key=None)
        since = self.saved()["noKeySince"]
        self.run_main(key=None)
        self.assertEqual(self.saved()["noKeySince"], since)
        self.assertEqual(self.log.read_text().count("kit FAILED"), 1)
        self.assertEqual(len(self.notified), 1)

    def test_key_gone_after_working_keeps_numbers_and_alerts(self):
        self.run_main()
        rc, _ = self.run_main(key=None)
        d = self.saved()
        self.assertEqual((d["status"], d["confirmed"]), ("no-key", 3))
        self.assertEqual(self.log.read_text().count("kit FAILED"), 1)
        self.run_main()
        self.assertNotIn("noKeySince", self.saved())


if __name__ == "__main__":
    unittest.main()

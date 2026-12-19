#!/usr/bin/env python3
"""Tests for ghost_tracker_stats.py: the gas_url comes from Ghost Tracker's
own config.json, the token file must be mode 600, the no-token rules (hourly
exit 0, Refresh now exit 1, one alert), the answers the endpoint can give
(counts, not_found, an HTML page before it's deployed), keeping the last good
numbers on an error, and neither the URL nor the token ever printed or saved.

No network: urlopen is stubbed. HOME-independent: everything is in temp dirs.

Run: python3 -m unittest test_ghost_tracker_stats (in stats-scraper/).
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
import ghost_tracker_stats as gt  # noqa: E402

TOKEN = "t0ken-must-not-be-printed-" + "x" * 20
GAS = "https://script.google.com/macros/s/AKfyc-secret-deployment/exec"
NOW = dt.datetime(2026, 12, 19, 22, 0, tzinfo=dt.timezone.utc)


def answer(**over):
    zero = {"emails": 0, "opens": 0, "apple": 0, "unlabelled": 0, "loads": 0, "senders": 0}
    a = {"version": 1, "generated": "2026-12-19T22:00:00.000Z", "tz": "America/Chicago", "today": "2026-12-19",
         "users": {"total": 3, "alertsOn": 2, "paying": 1, "newLast7": 1, "newLast30": 2,
                   "activeLast7": 2, "activeLast30": 2},
         "week": {**zero, "emails": 3, "opens": 3, "apple": 1, "loads": 4, "senders": 2, "from": "2026-12-13"},
         "prevWeek": {**zero, "from": "2026-12-06"}, "last30": {**zero, "from": "2026-11-20"},
         "allTime": {**zero, "emails": 5}, "loadersLast30": {"apple": 1},
         "firstEventDay": "2026-10-01", "lastEventDay": "2026-12-19",
         "daily": [{"day": "2026-12-19", "emails": 2, "opens": 2, "apple": 1, "unlabelled": 0}]}
    a.update(over)
    return a


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "stats"
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"gas_url": GAS, "pixel_url": "https://px.example"}))
        self.tok = self.tmp / "tok"
        self.tok.write_text(TOKEN + "\n")
        self.tok.chmod(0o600)
        self.log = self.tmp / "failures.log"
        env = {k: v for k, v in os.environ.items() if k != "GHOST_TRACKER_STATS_URL"}
        for p in (mock.patch.object(gt, "CONFIG", self.cfg), mock.patch.object(gt, "TOKEN_FILE", self.tok),
                  mock.patch.object(gt, "FAILURES_LOG", self.log), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(gt.subprocess, "run")):
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, *args, get=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = gt.main(["--out", str(self.out), *args], now=NOW, get=get or (lambda u, t: gt.parse(answer())))
        self.printed = out.getvalue() + err.getvalue()
        return rc

    def saved(self):
        return json.loads((self.out / gt.FILE).read_text())

    def assert_no_secrets(self):
        everything = self.printed + (self.out / gt.FILE).read_text() + (self.log.read_text() if self.log.exists() else "")
        self.assertNotIn(TOKEN, everything)
        self.assertNotIn("AKfyc", everything)


class Pull(Base):
    def test_ok_saves_the_counts(self):
        seen = {}
        rc = self.run_main(get=lambda u, t: seen.update(url=u, token=t) or gt.parse(answer()))
        self.assertEqual(rc, 0)
        self.assertEqual(seen, {"url": GAS, "token": TOKEN})
        s = self.saved()
        self.assertEqual(s["status"], "ok")
        self.assertEqual(s["fetched"], "2026-12-19T22:00:00Z")
        self.assertEqual(s["users"]["paying"], 1)
        self.assertEqual(s["week"]["apple"], 1)
        self.assertNotIn("version", s)
        self.assert_no_secrets()

    def test_no_token_file_hourly_exits_0_and_alerts_once(self):
        self.tok.unlink()
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.run_main(), 0)
        s = self.saved()
        self.assertEqual(s["status"], "no-token")
        self.assertIn("no token file", s["why"])
        self.assertEqual(s["noTokenSince"], "2026-12-19T22:00:00Z")
        self.assertEqual(self.log.read_text().count("ghost tracker FAILED"), 1)

    def test_no_token_refresh_now_exits_1(self):
        self.tok.unlink()
        self.assertEqual(self.run_main("--require-token"), 1)

    def test_token_readable_by_others_is_refused(self):
        self.tok.chmod(0o644)
        self.assertEqual(self.run_main("--require-token"), 1)
        self.assertIn("chmod 600", self.saved()["why"])

    def test_no_config_reads_as_no_token_with_the_reason(self):
        self.cfg.unlink()
        self.assertEqual(self.run_main(), 0)
        self.assertIn("no Ghost Tracker config", self.saved()["why"])

    def test_error_keeps_the_last_good_numbers(self):
        self.run_main()
        def boom(u, t):
            raise RuntimeError("couldn't reach the Web App: timed out")
        self.assertEqual(self.run_main(get=boom), 1)
        s = self.saved()
        self.assertEqual(s["status"], "error")
        self.assertEqual(s["users"]["total"], 3)
        self.assertEqual(s["fetched"], "2026-12-19T22:00:00Z")
        self.assertIn("timed out", s["error"])
        self.assertEqual(self.log.read_text().count("ghost tracker FAILED"), 1)
        self.assert_no_secrets()

    def test_dry_run_touches_nothing(self):
        self.assertEqual(self.run_main("--dry-run"), 0)
        self.assertFalse(self.out.exists())
        self.assertNotIn(TOKEN, self.printed)


class Fetch(Base):
    def urlopen(self, body):
        calls = []
        def fake(req, timeout):
            calls.append(req.full_url)
            return Resp(body if isinstance(body, bytes) else json.dumps(body).encode())
        return calls, fake

    def test_builds_the_stats_url_with_the_key(self):
        calls, fake = self.urlopen(answer())
        with mock.patch.object(gt.urllib.request, "urlopen", fake):
            data = gt.fetch(GAS, TOKEN)
        self.assertEqual(calls, [GAS + "?action=stats&key=" + TOKEN.replace("+", "%2B")])
        self.assertEqual(data["users"]["total"], 3)

    def test_not_found_names_the_likely_causes(self):
        _, fake = self.urlopen({"error": "not_found"})
        with mock.patch.object(gt.urllib.request, "urlopen", fake):
            with self.assertRaisesRegex(RuntimeError, "STATS_TOKEN"):
                gt.fetch(GAS, TOKEN)

    def test_html_page_means_not_deployed(self):
        _, fake = self.urlopen(b"<!doctype html><title>Ghost Tracker</title>")
        with mock.patch.object(gt.urllib.request, "urlopen", fake):
            with self.assertRaisesRegex(RuntimeError, "not deployed"):
                gt.fetch(GAS, TOKEN)

    def test_wrong_version_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "unexpected"):
            gt.parse(answer(version=2))

    def test_unreachable_retries_then_fails_without_the_url(self):
        def down(req, timeout):
            raise gt.urllib.error.URLError("Name or service not known")
        with mock.patch.object(gt.urllib.request, "urlopen", down):
            with self.assertRaises(RuntimeError) as cm:
                gt.fetch(GAS, TOKEN, sleep=lambda s: None)
        self.assertNotIn("AKfyc", str(cm.exception))
        self.assertNotIn(TOKEN, str(cm.exception))

    def test_url_override_and_bad_config(self):
        self.cfg.write_text(json.dumps({"gas_url": "http://insecure"}))
        self.assertIsNone(gt.stats_url()[0])
        with mock.patch.dict(os.environ, {"GHOST_TRACKER_STATS_URL": "https://stub.example/exec"}):
            self.assertEqual(gt.stats_url(), ("https://stub.example/exec", None))


if __name__ == "__main__":
    unittest.main()

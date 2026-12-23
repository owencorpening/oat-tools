#!/usr/bin/env python3
"""Tests for comments_stats.py against a local stub of the comments Worker
(testdata/comments-pending.json, the Worker's /admin/pending shape): the
count, nothing personal saved or printed, the pop-up only when the count
goes up, and the failure rules (missing token, refused token, unreachable:
logged once, kept count, hourly exit 0, --strict exit 1).

No network beyond 127.0.0.1. HOME-independent: output, token file, failures
log and a fake notify-send are in temp dirs.

Run: python3 -m unittest test_comments_stats (in stats-scraper/).
"""
import contextlib
import datetime as dt
import http.server
import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import comments_stats as cs  # noqa: E402

TOKEN = "admin-token-must-not-be-printed"
SAMPLE = json.loads((HERE / "testdata" / "comments-pending.json").read_text())
NOW = dt.datetime(2026, 12, 22, 18, 0, tzinfo=dt.timezone.utc)
PERSONAL = ("Test Commenter", "commenter@example.com", "made-up", "part-02", "Second Person", "cng-conversion")


class Worker(http.server.BaseHTTPRequestHandler):
    answer = SAMPLE       # set per test: a dict, or an int status code
    seen = []

    def do_GET(self):
        Worker.seen.append((self.path, self.headers.get("Authorization")))
        if self.path != "/admin/pending" or self.headers.get("Authorization") != f"Bearer {TOKEN}":
            body = b'{"error":"not_found"}'   # what the real Worker says to a wrong token
            self.send_response(404)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if isinstance(Worker.answer, int):
            self.send_response(Worker.answer)
            self.send_header("content-length", "0")
            self.end_headers()
            return
        body = json.dumps(Worker.answer).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Worker)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.api = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Worker.answer, Worker.seen = SAMPLE, []
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp))
        self.token_file = self.tmp / "token"
        self.token_file.write_text(TOKEN + "\n")
        self.failures = self.tmp / "failures.log"
        # A fake notify-send on PATH that records its arguments.
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        self.popups = self.tmp / "popups.txt"
        ns = bin_ / "notify-send"
        ns.write_text(f'#!/bin/sh\nprintf "%s|%s\\n" "$1" "$2" >> "{self.popups}"\n')
        ns.chmod(ns.stat().st_mode | stat.S_IXUSR)
        for p in (mock.patch.object(cs, "API", self.api), mock.patch.object(cs, "TOKEN_FILE", self.token_file),
                  mock.patch.object(cs, "FAILURES_LOG", self.failures),
                  mock.patch.dict(os.environ, {"PATH": f"{bin_}:{os.environ['PATH']}"}),
                  mock.patch.object(cs.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, *args, now=NOW):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = cs.main(["--out", str(self.tmp), *args], now=now)
        return rc, out.getvalue()

    def saved(self):
        return json.loads((self.tmp / cs.FILE).read_text())

    def popup_lines(self):
        return self.popups.read_text().splitlines() if self.popups.exists() else []


class Count(Base):
    def test_saves_only_the_count_and_time(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.saved(), {"fetched": "2026-12-22T18:00:00Z", "status": "ok", "pending": 2,
                                        "countedAt": "2026-12-22T18:00:00Z"})
        self.assertEqual(Worker.seen, [("/admin/pending", f"Bearer {TOKEN}")])
        written = (self.tmp / cs.FILE).read_text() + out
        for s in PERSONAL + (TOKEN,):
            self.assertNotIn(s, written)

    def test_pop_up_only_when_the_count_goes_up(self):
        self.run_main()                                   # none before, 2 now: up
        self.assertEqual(self.popup_lines(), ["OAT comments|2 comments waiting"])
        self.run_main()                                   # still 2: quiet
        Worker.answer = {"pending": SAMPLE["pending"][:1], "counts": {}}
        self.run_main()                                   # 1: down, quiet
        Worker.answer = {"pending": SAMPLE["pending"][:1] * 3, "counts": {}}
        self.run_main()                                   # 3: up
        self.assertEqual(self.popup_lines(), ["OAT comments|2 comments waiting", "OAT comments|3 comments waiting"])
        Worker.answer = {"pending": [], "counts": {}}
        self.run_main()
        Worker.answer = {"pending": SAMPLE["pending"][:1], "counts": {}}
        self.run_main()                                   # 0 -> 1: "1 comment"
        self.assertEqual(self.popup_lines()[-1], "OAT comments|1 comment waiting")

    def test_nothing_waiting_no_pop_up(self):
        Worker.answer = {"pending": [], "counts": {"approved": 1}}
        rc, _ = self.run_main()
        self.assertEqual((rc, self.saved()["pending"], self.popup_lines()), (0, 0, []))


class Failures(Base):
    def test_missing_token_file(self):
        self.token_file.unlink()
        rc, out = self.run_main()
        self.assertEqual(rc, 0, "the hourly job never fails on it")
        d = self.saved()
        self.assertEqual((d["status"], d["failingSince"]), ("no-token", "2026-12-22T18:00:00Z"))
        self.assertIn("no admin token", d["error"])
        self.assertEqual(Worker.seen, [])
        self.assertEqual(self.run_main("--strict")[0], 1, "Refresh now shows the red X")

    def test_refused_token_keeps_the_last_count_and_logs_once(self):
        self.run_main()
        self.token_file.write_text("wrong-token")
        for h in (1, 2, 3):
            rc, out = self.run_main(now=NOW + dt.timedelta(hours=h))
            self.assertEqual(rc, 0)
        d = self.saved()
        self.assertEqual((d["status"], d["pending"], d["countedAt"]), ("error", 2, "2026-12-22T18:00:00Z"))
        self.assertIn("token not accepted", d["error"])
        self.assertEqual(d["failingSince"], "2026-12-22T19:00:00Z", "since the first failure, not the latest")
        log = self.failures.read_text().splitlines()
        self.assertEqual(len(log), 1, "logged once, on the change")
        self.assertNotIn("wrong-token", self.failures.read_text() + json.dumps(d))

    def test_server_error_and_unreachable(self):
        Worker.answer = 503
        self.assertEqual(self.run_main()[0], 0)
        self.assertIn("503", self.saved()["error"])
        with mock.patch.object(cs, "API", "http://127.0.0.1:9"):   # nothing listens there
            rc, out = self.run_main("--strict")
        self.assertEqual(rc, 1)
        self.assertIn("couldn't reach", self.saved()["error"])

    def test_back_to_working_after_a_failure(self):
        self.token_file.unlink()
        self.run_main()
        self.token_file.write_text(TOKEN)
        self.run_main()
        self.assertEqual(self.saved()["status"], "ok")
        self.assertEqual(len(self.failures.read_text().splitlines()), 1)
        self.token_file.unlink()
        self.run_main()
        self.assertEqual(len(self.failures.read_text().splitlines()), 2, "a new failure after working is logged again")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for goatcounter_recent.py against a stand-in GoatCounter on this
computer: good, refused, slow and broken answers, the no-key rules, and the
key never shown.

Nothing leaves the computer: the server is on localhost, and secret-tool and
notify-send are stubs. The output folder and the failures log are in a temp
dir. All numbers are made up.

Run: python3 -m unittest test_goatcounter_recent (in stats-scraper/).
"""
import contextlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import goatcounter_recent as gr  # noqa: E402

KEY = "gc-made-up-key-must-not-be-printed"


def day(name, visitors, hourly=True):
    return {"day": name, "daily": visitors, "hourly": [visitors] + [0] * 23 if hourly else None}


# Eight days, as a 7-day window touches: the first is only part of a day.
STATS = [day(f"2026-11-{d:02}", n) for d, n in zip(range(3, 11), (90, 1, 2, 3, 4, 5, 6, 7))]
GOOD = {"stats": STATS, "total": 118, "total_events": 0}


class Server(http.server.ThreadingHTTPServer):
    """Gives the answers in order (the last one again after that) and notes each request."""
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.answers, self.requests = [(200, GOOD)], []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, *a):  # a client that gave up on a slow answer
        pass


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        s = self.server
        s.requests.append((self.path, self.headers.get("Authorization")))
        code, body = s.answers.pop(0) if len(s.answers) > 1 else s.answers[0]
        if code == "slow":
            time.sleep(1)
            code = 200
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.log = self.out / "logs" / "failures.log"
        self.server = Server()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.api = f"http://127.0.0.1:{self.server.server_address[1]}/api/v0"
        self.sleeps, self.notified, self.key = [], [], KEY
        for p in (mock.patch.object(gr, "API", self.api), mock.patch.object(gr, "FAILURES_LOG", self.log),
                  mock.patch.object(gr.time, "sleep", self.nap),
                  mock.patch.object(gr.subprocess, "run", self.command)):
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GOATCOUNTER_TEST_KEY", None)
        self.printed = ""

    def nap(self, s):
        # The server and the script share the time module: only the script's own waits are skipped.
        if threading.current_thread() is threading.main_thread():
            self.sleeps.append(s)
        else:
            threading.Event().wait(s)

    def command(self, cmd, **kw):
        if cmd[0] == "secret-tool":
            return mock.Mock(stdout=self.key + "\n" if self.key else "", returncode=0 if self.key else 1)
        self.assertEqual(cmd[0], "notify-send", "nothing else is run")
        self.notified.append(cmd)
        return mock.Mock(stdout="", returncode=0)

    def run_main(self, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["goatcounter_recent.py", "--out", str(self.out), *args]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = gr.main()
        self.printed += out.getvalue()
        return rc, out.getvalue()

    def file(self):
        return self.out / gr.FILE

    def saved(self):
        return json.loads(self.file().read_text())

    def logged(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def seed(self, **data):
        """An earlier run's file. Its times are in the past, so a new one is told apart."""
        self.file().write_text(json.dumps({"days": [{"day": "2026-11-01", "visitors": 41}], "hourly": [41] + [0] * 23,
                                           "total": 41, **data}))

    def tearDown(self):
        texts = [self.printed, *(p.read_text() for p in self.out.rglob("*") if p.is_file()),
                 *(" ".join(c) for c in self.notified)]
        for t in texts:
            for piece in self.key.split() if self.key else [KEY]:
                self.assertNotIn(piece, t, "the key was shown")


class Good(Base):
    def test_a_good_answer(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        d = self.saved()
        self.assertEqual(d["status"], "ok")
        self.assertEqual(d["days"], [{"day": s["day"], "visitors": s["daily"]} for s in STATS[1:]])
        self.assertEqual(d["hourly"], [7] + [0] * 23)
        self.assertNotIn("error", d)
        [(path, auth)] = self.server.requests
        self.assertTrue(path.startswith("/api/v0/stats/total?"))
        self.assertEqual(auth, "Bearer " + KEY)

    def test_the_total_is_of_the_days_shown(self):
        """GoatCounter's own total has the part of an eighth day in it (90 here)."""
        self.run_main()
        self.assertEqual(self.saved()["total"], 28)

    def test_a_day_with_no_visitors(self):
        self.server.answers = [(200, {"stats": [day("2026-11-09", 3), {"day": "2026-11-10", "daily": 0, "hourly": None}], "total": 3})]
        self.assertEqual(self.run_main()[0], 0)
        d = self.saved()
        self.assertEqual(d["days"], [{"day": "2026-11-09", "visitors": 3}, {"day": "2026-11-10", "visitors": 0}])
        self.assertEqual(sum(d["hourly"]), 0)

    def test_a_week_with_no_visitors(self):
        self.server.answers = [(200, {"stats": [], "total": 0})]
        self.assertEqual(self.run_main()[0], 0)
        self.assertEqual([self.saved()[k] for k in ("status", "days", "hourly", "total")], ["ok", [], [], 0])

    def test_dry_run_sends_and_writes_nothing(self):
        rc, out = self.run_main("--dry-run")
        self.assertEqual((rc, self.server.requests, self.file().exists()), (0, [], False))
        self.assertIn("key in keyring: yes", out)


class Midnight(Base):
    def test_the_window_is_whole_hours_in_utc(self):
        utc = gr.dt.timezone.utc
        for now, want in ((gr.dt.datetime(2026, 11, 10, 0, 0, tzinfo=utc), ("2026-11-03T00:00:00Z", "2026-11-10T01:00:00Z")),
                          (gr.dt.datetime(2026, 11, 10, 23, 59, 59, tzinfo=utc), ("2026-11-03T23:00:00Z", "2026-11-11T00:00:00Z")),
                          (gr.dt.datetime(2026, 12, 31, 23, 30, tzinfo=utc), ("2026-12-24T23:00:00Z", "2027-01-01T00:00:00Z"))):
            self.assertEqual(gr.window(now), want)

    def test_the_computers_time_zone_changes_nothing(self):
        """Always past midnight in one of these and before it in another."""
        asked = []
        for tz in ("Pacific/Kiritimati", "UTC", "Pacific/Pago_Pago"):
            before = gr.window(gr.dt.datetime.now(gr.dt.timezone.utc))
            run = subprocess.Popen([sys.executable, "-I", str(HERE / "goatcounter_recent.py"), "--out", str(self.out)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   env={"PATH": "/nonexistent", "HOME": str(self.out), "TZ": tz,
                                        "GOATCOUNTER_API": self.api, "GOATCOUNTER_TEST_KEY": KEY})
            out = run.communicate(timeout=60)[0]
            after = gr.window(gr.dt.datetime.now(gr.dt.timezone.utc))
            self.assertEqual(run.returncode, 0, out)
            q = dict(urllib.parse.parse_qsl(self.server.requests[-1][0].split("?")[1]))
            self.assertIn((q["start"], q["end"]), (before, after), tz)
            asked.append(self.saved()["days"])
        self.assertEqual(asked[0], asked[1])
        self.assertEqual(asked[1], asked[2])


class Bad(Base):
    """After any error: exit 1, the last good numbers and their time stay, and the reason says who failed."""

    def fails(self, *answers, tries=1, says="GoatCounter"):
        self.seed(status="ok", fetched="2026-11-01T10:05:00Z")
        self.server.answers = list(answers)
        rc, out = self.run_main()
        d = self.saved()
        self.assertEqual((rc, d["status"], d["fetched"], d["total"]), (1, "error", "2026-11-01T10:05:00Z", 41))
        self.assertEqual(d["days"], [{"day": "2026-11-01", "visitors": 41}])
        self.assertGreater(d["errorAt"], d["fetched"])
        self.assertIn(says, d["error"])
        self.assertIn(says, out)
        self.assertEqual(len(self.server.requests), tries)
        self.assertEqual((self.notified, self.logged()), ([], []), "an error isn't a missing key")
        return d["error"]

    def test_a_refused_key(self):
        self.assertIn("401 (key missing or wrong)", self.fails((401, {"error": "no"})))

    def test_a_key_that_may_not_read(self):
        self.assertIn("403 (key lacks permission", self.fails((403, {"error": "no"})))

    def test_too_many_requests(self):
        self.assertIn("429", self.fails((429, {}), tries=3))
        self.assertEqual(self.sleeps, [5, 10])

    def test_too_many_requests_once(self):
        self.server.answers = [(429, {}), (200, GOOD)]
        self.assertEqual(self.run_main()[0], 0)
        self.assertEqual(self.saved()["status"], "ok")

    def quick(self):
        real = urllib.request.urlopen
        p = mock.patch.object(gr.urllib.request, "urlopen", lambda req, timeout: real(req, timeout=0.2))
        p.start()
        self.addCleanup(p.stop)

    def test_a_slow_answer(self):
        self.quick()
        self.assertIn("timed out", self.fails(("slow", GOOD), tries=3))

    def test_a_slow_answer_once(self):
        self.quick()
        self.server.answers = [("slow", GOOD), (200, GOOD)]
        self.assertEqual(self.run_main()[0], 0, self.printed)

    def test_broken_json(self):
        self.fails((200, b'{"stats": [{"day": "2026-1'))

    def test_json_that_is_not_the_numbers(self):
        for body in ({"error": "x"}, [], None, {"stats": [{"daily": 3}]}, {"stats": ["x"]}):
            with self.subTest(body=body):
                self.server.requests.clear()
                self.fails((200, body))

    def test_nobody_there(self):
        with mock.patch.object(gr, "API", "http://127.0.0.1:1/api/v0"):
            self.fails((200, GOOD), tries=0)

    def test_an_error_on_the_first_run_has_no_numbers(self):
        self.server.answers = [(401, {})]
        self.assertEqual(self.run_main()[0], 1)
        self.assertEqual(set(self.saved()), {"status", "error", "errorAt"})

    def test_a_good_answer_clears_the_error(self):
        self.seed(status="error", error="x", errorAt="2026-11-01T11:05:00Z", fetched="2026-11-01T10:05:00Z")
        self.run_main()
        self.assertEqual(set(self.saved()), {"fetched", "status", "days", "hourly", "total"})

    def test_an_unreadable_file_from_before(self):
        for text in ("", "null", "[]", "{"):
            with self.subTest(text=text):
                self.file().write_text(text)
                self.assertEqual(self.run_main()[0], 0)

    def test_a_key_with_a_line_break_is_not_shown(self):
        """http.client puts the whole header, key and all, in its message."""
        self.key = "made-up-first-half\nmade-up-second-half"
        self.fails((200, GOOD), tries=0, says="key in the keyring")


class NoKey(Base):
    def setUp(self):
        super().setUp()
        self.key = None

    def test_no_key_sends_nothing_and_keeps_the_numbers(self):
        self.seed(status="ok", fetched="2026-11-01T10:05:00Z")
        rc, out = self.run_main()
        d = self.saved()
        self.assertEqual((rc, d["status"], d["total"], self.server.requests), (0, "no-key", 41, []))
        self.assertIn("no API key", out)

    def test_require_key_exits_1(self):
        self.assertEqual(self.run_main("--require-key")[0], 1)
        self.assertEqual(self.saved()["status"], "no-key")

    def test_one_alert_only_on_the_change(self):
        for status in ("ok", "error"):
            with self.subTest(status=status):
                self.log.unlink(missing_ok=True)
                self.notified.clear()
                self.seed(status=status, fetched="2026-11-01T10:05:00Z")
                for _ in range(3):
                    self.run_main()
                self.assertEqual(len(self.notified), 1)
                self.assertEqual(len(self.logged()), 1)
                self.assertRegex(self.logged()[0], r"^\[\d{4}-.*\] goatcounter FAILED: .*missing from the keyring")

    def test_a_first_run_without_a_key_is_no_alert(self):
        self.run_main()
        self.assertEqual((self.notified, self.logged()), ([], []))

    def test_no_key_since_stays_put_then_goes(self):
        self.seed(status="no-key", noKeySince="2026-11-01T11:05:00Z", fetched="2026-11-01T12:05:00Z")
        self.run_main()
        self.assertEqual(self.saved()["noKeySince"], "2026-11-01T11:05:00Z")
        for answer in ((401, {}), (200, GOOD)):  # a key is back, even one that is refused
            self.seed(status="no-key", noKeySince="2026-11-01T11:05:00Z", fetched="2026-11-01T12:05:00Z")
            self.key, self.server.answers = KEY, [answer]
            self.run_main()
            self.assertNotIn("noKeySince", self.saved())

    def test_a_key_missing_again_is_a_new_time(self):
        self.seed(status="error", noKeySince="2026-11-01T11:05:00Z", fetched="2026-11-01T10:05:00Z")
        self.run_main()
        self.assertGreater(self.saved()["noKeySince"], "2026-11-01T11:05:00Z")

    def test_old_numbers_keep_their_time_through_a_missing_key(self):
        """Worked, then no key, then a refused one: the numbers are still from the day it worked."""
        self.seed(status="ok", fetched="2026-11-01T10:05:00Z")
        self.run_main()
        self.run_main()
        self.key, self.server.answers = KEY, [(401, {})]
        self.run_main()
        d = self.saved()
        self.assertEqual((d["status"], d["total"], d["fetched"]), ("error", 41, "2026-11-01T10:05:00Z"))

    def test_no_secret_tool_is_no_key(self):
        def gone(cmd, **kw):
            raise FileNotFoundError(cmd[0])
        with mock.patch.object(gr.subprocess, "run", gone):
            self.seed(status="ok", fetched="2026-11-01T10:05:00Z")
            self.assertEqual(self.run_main()[0], 0)
        self.assertEqual((self.saved()["status"], len(self.logged())), ("no-key", 1), "logged even without notify-send")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""The dashboard server's comments routes: GET /comments/pending and POST
/comments/<id>/approve|reject. They answer only the dashboard page, call the
comments Worker (a local stub here) with the token from its file, never hand
the token or emails to the page, and recount after an action.

Run: python3 -m unittest tests.test_comments_server (in stats-scraper/)."""
import http.client
import http.server
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.test_mark_seen_server import free_port
from tests.test_refresh_steps import load_server

TOKEN = "admin-token-for-the-server-test"
ROOT = Path(__file__).resolve().parent.parent
SAMPLE = json.loads((ROOT / "testdata" / "comments-pending.json").read_text())


class StubWorker(http.server.BaseHTTPRequestHandler):
    """The comments Worker's admin API, over a list held in memory."""
    pending, calls = [], []

    def _reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        StubWorker.calls.append((self.command, self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self._reply(404, {"error": "not_found"})
            return False
        return True

    def do_GET(self):
        if not self._authed():
            return
        if self.path == "/admin/pending":
            return self._reply(200, {"pending": StubWorker.pending, "counts": {}})
        self._reply(404, {"error": "not_found"})

    def do_POST(self):
        if not self._authed():
            return
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "admin" and parts[2] in ("approve", "reject"):
            before = len(StubWorker.pending)
            StubWorker.pending = [c for c in StubWorker.pending if str(c["id"]) != parts[1]]
            if len(StubWorker.pending) == before:
                return self._reply(404, {"error": "no_such_comment"})
            status = "approved" if parts[2] == "approve" else "rejected"
            return self._reply(200, {"ok": True, "id": int(parts[1]), "status": status})
        self._reply(404, {"error": "not_found"})

    def log_message(self, *a):
        pass


class CommentsRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = http.server.HTTPServer(("127.0.0.1", 0), StubWorker)
        threading.Thread(target=cls.worker.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.worker.shutdown()
        cls.worker.server_close()

    def setUp(self):
        StubWorker.pending, StubWorker.calls = [dict(c) for c in SAMPLE["pending"]], []
        self.port = free_port()
        with mock.patch.dict(os.environ, {"OAT_DASHBOARD_PORT": str(self.port)}):
            self.srv = load_server()
        self.tmp = Path(tempfile.mkdtemp())
        self.token = self.tmp / "token"
        self.token.write_text(TOKEN + "\n")
        cs = self.srv.comments_stats
        self.patches = [mock.patch.object(cs, "API", f"http://127.0.0.1:{self.worker.server_address[1]}"),
                        mock.patch.object(cs, "TOKEN_FILE", self.token),
                        mock.patch.object(cs, "DEFAULT_OUT", self.tmp),
                        mock.patch.object(cs, "FAILURES_LOG", self.tmp / "failures.log"),
                        mock.patch.object(cs, "notify", lambda n: None)]
        for p in self.patches:
            p.start()
        self.httpd = self.srv.ThreadingHTTPServer(("127.0.0.1", self.port), self.srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def call(self, method, path, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, headers=headers if headers is not None else {"X-OAT-Refresh": "1"})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw or b"{}"), raw.decode()

    def test_lists_pending_without_emails_or_the_token(self):
        status, body, raw = self.call("GET", "/comments/pending")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["pending"][0], {"id": 7, "slug": "writing/water/part-02-last-mile", "name": "Test Commenter",
                                              "created_at": "2026-12-22T15:00:00Z",
                                              "body": "A made-up comment that must never reach the stats file."})
        self.assertNotIn("commenter@example.com", raw)
        self.assertNotIn(TOKEN, raw)
        self.assertEqual(StubWorker.calls, [("GET", "/admin/pending", f"Bearer {TOKEN}")])

    def test_only_from_the_page(self):
        for headers in ({}, {"X-OAT-Refresh": "1", "Origin": "https://evil.example"},
                        {"X-OAT-Refresh": "1", "Host": "evil.example"}):
            self.assertIn(self.call("GET", "/comments/pending", headers)[0], (403, 421), headers)
            self.assertIn(self.call("POST", "/comments/7/reject", headers)[0], (403, 421), headers)
        self.assertEqual(StubWorker.calls, [], "nothing reached the Worker")
        self.assertEqual(len(StubWorker.pending), 2)

    def test_reject_then_approve_and_the_count_follows(self):
        status, body, _ = self.call("POST", "/comments/7/reject")
        self.assertEqual((status, body), (200, {"ok": True, "id": 7, "status": "rejected", "count": 1}))
        saved = json.loads((self.tmp / "comments.json").read_text())
        self.assertEqual((saved["status"], saved["pending"]), ("ok", 1))
        self.assertEqual(self.call("POST", "/comments/8/approve")[1]["count"], 0)
        self.assertIn(("POST", "/admin/7/reject", f"Bearer {TOKEN}"), StubWorker.calls)
        self.assertIn(("POST", "/admin/8/approve", f"Bearer {TOKEN}"), StubWorker.calls)

    def test_an_unknown_comment_and_bad_paths(self):
        self.assertEqual(self.call("POST", "/comments/99/approve")[0], 404)
        self.assertEqual(self.call("POST", "/comments/7/delete")[0], 404)
        self.assertEqual(self.call("POST", "/comments/abc/approve")[0], 404)
        self.assertEqual(len(StubWorker.pending), 2)

    def test_missing_or_refused_token(self):
        self.token.unlink()
        status, body, _ = self.call("GET", "/comments/pending")
        self.assertEqual(status, 503)
        self.assertIn("no admin token", body["error"])
        self.token.write_text("a-wrong-token")
        status, body, raw = self.call("GET", "/comments/pending")
        self.assertEqual(status, 502)
        self.assertIn("didn't accept", body["error"])
        self.assertNotIn("a-wrong-token", raw)

    def test_worker_unreachable(self):
        with mock.patch.object(self.srv.comments_stats, "API", "http://127.0.0.1:9"):
            status, body, _ = self.call("POST", "/comments/7/approve")
        self.assertEqual(status, 502)
        self.assertIn("couldn't reach", body["error"])


if __name__ == "__main__":
    unittest.main()

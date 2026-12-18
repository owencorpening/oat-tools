#!/usr/bin/env python3
"""POST /baseline ("Mark seen") on dashboard-server.py: only from the page,
not during a refresh, saves the baseline from the last build's tile values,
then runs the rebuild step.

Run: python3 -m unittest tests.test_mark_seen_server (in stats-scraper/)."""
import http.client
import json
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.test_refresh_steps import load_server


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class MarkSeen(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        with mock.patch.dict(os.environ, {"OAT_DASHBOARD_PORT": str(self.port)}):
            self.srv = load_server()
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.values, self.base = d / "tile-values.json", d / "baseline.json"
        tc = self.srv.tile_changes
        self.patches = [mock.patch.object(tc, "TILE_VALUES", str(self.values)),
                        mock.patch.object(tc, "BASELINE", str(self.base))]
        for p in self.patches:
            p.start()
        self.rebuilds = []
        self.rebuild_result = (0, None)
        self.patches.append(mock.patch.object(self.srv, "_rebuild", lambda: (self.rebuilds.append(1), self.rebuild_result)[1]))
        self.patches[-1].start()
        self.httpd = self.srv.ThreadingHTTPServer(("127.0.0.1", self.port), self.srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def post(self, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("POST", "/baseline", headers=headers if headers is not None else {"X-OAT-Refresh": "1"})
        r = c.getresponse()
        body = json.loads(r.read() or b"{}")
        c.close()
        return r.status, body

    def write_values(self):
        self.values.write_text(json.dumps({"at": "2026-12-18T14:00:00Z", "values": {"github": 155, "work": 1}}))

    def test_saves_the_baseline_and_rebuilds(self):
        self.write_values()
        status, body = self.post()
        self.assertEqual(status, 200, body)
        saved = json.loads(self.base.read_text())
        self.assertEqual(saved["values"], {"github": 155, "work": 1})
        self.assertEqual(saved["at"], body["at"])
        self.assertEqual(self.rebuilds, [1])

    def test_only_from_the_page(self):
        self.write_values()
        status, _ = self.post(headers={})
        self.assertEqual(status, 403)
        self.assertFalse(self.base.exists())

    def test_not_while_a_refresh_runs(self):
        self.write_values()
        with self.srv._lock:
            status, _ = self.post()
        self.assertEqual(status, 409)
        self.assertFalse(self.base.exists())
        self.assertEqual(self.rebuilds, [])

    def test_no_tile_values_yet(self):
        status, body = self.post()
        self.assertEqual(status, 409)
        self.assertIn("no tile values", body["error"])

    def test_a_failed_rebuild_still_keeps_the_baseline(self):
        self.write_values()
        self.rebuild_result = (1, "build-dashboard.py crashed")
        status, body = self.post()
        self.assertEqual(status, 500)
        self.assertIn("rebuild failed", body["error"])
        self.assertTrue(self.base.exists())


if __name__ == "__main__":
    unittest.main()

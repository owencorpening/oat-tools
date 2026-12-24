"""The dashboard server's /hn-desk/ page: served without scripts, only to this machine's own address."""
import http.client
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.test_mark_seen_server import free_port, load_server


class HnDesk(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        self.tmp = tempfile.TemporaryDirectory()
        self.page = Path(self.tmp.name) / "index.html"
        with mock.patch.dict(os.environ, {"OAT_DASHBOARD_PORT": str(self.port), "OAT_HN_DESK": str(self.page)}):
            srv = load_server()
        self.httpd = srv.ThreadingHTTPServer(("127.0.0.1", self.port), srv.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def get(self, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/hn-desk/", headers=headers or {})
        r = c.getresponse()
        out = r.status, r.getheader("Content-Security-Policy"), r.read()
        c.close()
        return out

    def test_page(self):
        self.assertEqual(self.get()[0], 404, "no page yet")
        self.page.write_text("<h1>desk</h1>")
        status, policy, body = self.get()
        self.assertEqual((status, body), (200, b"<h1>desk</h1>"))
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("script-src", policy)
        self.assertEqual(self.get({"Host": "evil.example"})[0], 421)

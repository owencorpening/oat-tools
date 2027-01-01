"""The dashboard server's /hn-desk/ page and what it saves: no inline scripts, only this machine's own
address, and changes only from the page."""
import http.client
import json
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
        self.assertIn("script-src 'self';", policy, "our own file only, nothing inline")
        self.assertEqual(self.get({"Host": "evil.example"})[0], 421)

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, "/hn-desk/" + path, headers={"X-OAT-Refresh": "1"} if headers is None else headers,
                  body=body if body is None or isinstance(body, str) else json.dumps(body))
        r = c.getresponse()
        out = r.status, json.loads(r.read())
        c.close()
        return out

    def test_saves_and_reads_back(self):
        self.assertEqual(self.call("GET", "mine"), (200, {"threads": {}, "karma": []}))
        self.assertEqual(self.call("POST", "note", {"id": "7", "title": "Pumps", "note": "é\nmine"})[0], 200)
        self.assertEqual(self.call("POST", "commented", {"id": "7", "commented": True})[0], 200)
        status, state = self.call("POST", "karma", {"karma": 12})
        self.assertEqual((status, state["karma"][0][1]), (200, 12))
        self.assertEqual((state["threads"]["7"]["title"], state["threads"]["7"]["note"]), ("Pumps", "é\nmine"))
        self.assertTrue(state["threads"]["7"]["commented"])
        self.assertEqual(self.call("GET", "mine"), (200, state))
        self.assertEqual(json.loads((self.page.parent / "mine.json").read_text()), state)

    def test_only_from_the_page(self):
        good = {"id": "7", "note": "x"}
        for headers in ({}, {"X-OAT-Refresh": "1", "Origin": "https://evil.example"},
                        {"X-OAT-Refresh": "1", "Host": "evil.example"}):
            self.assertEqual(self.call("POST", "note", good, headers)[0], 403, headers)
        self.assertEqual(self.call("GET", "mine", headers={})[0], 403)
        self.assertFalse((self.page.parent / "mine.json").exists())

    def test_bad_input(self):
        for body in ("not json", "[]", {"id": "7"}, {"id": "../x", "note": "n"}, {"id": "7", "note": "x" * 70_000}):
            self.assertEqual(self.call("POST", "note", body)[0], 400, str(body)[:40])
        self.assertEqual(self.call("POST", "karma", {"karma": None})[0], 400)
        self.assertEqual(self.call("POST", "other", {})[0], 404)
        self.assertFalse((self.page.parent / "mine.json").exists())

    def test_a_damaged_file_is_reported_and_kept(self):
        f = self.page.parent / "mine.json"
        f.write_text("{oops")
        self.assertEqual(self.call("GET", "mine")[0], 500)
        self.assertEqual(self.call("POST", "karma", {"karma": 3})[0], 500)
        self.assertEqual(f.read_text(), "{oops")

    def test_script(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/hn-desk/desk.js")
        r = c.getresponse()
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/javascript; charset=utf-8"))
        self.assertIn(b"I commented", r.read())
        c.close()


class Map(unittest.TestCase):
    def test_page(self):
        port = free_port()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"OAT_DASHBOARD_PORT": str(port), "OAT_MAP": tmp}):
                srv = load_server()
            httpd = srv.ThreadingHTTPServer(("127.0.0.1", port), srv.Handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()

            def get(host=None):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                c.request("GET", "/map/", headers={"Host": host} if host else {})
                r = c.getresponse()
                out = r.status, r.getheader("Content-Security-Policy"), r.read()
                c.close()
                return out
            try:
                self.assertEqual(get()[0], 404, "no page yet")
                (Path(tmp) / "index.html").write_text("<h1>map</h1>")
                status, policy, body = get()
                self.assertEqual((status, body), (200, b"<h1>map</h1>"))
                self.assertIn("default-src 'none'", policy)
                self.assertNotIn("connect-src", policy, "its script can't reach the refresh button or anything else")
                self.assertEqual(get("evil.example")[0], 421)
            finally:
                httpd.shutdown()
                httpd.server_close()

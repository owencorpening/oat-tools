#!/usr/bin/env python3
"""Tests for goatcounter_refs.py: Reddit and Hacker News grouping, the
today/7-day windows (local midnight, sent in UTC), "" shown as (direct), the
three requests against stubbed answers shaped like the real ones of
2026-12-10 ({stats: [{name, count, ...}], more}), the no-key rules, and
keeping the last good numbers on an error.

No network: every request is a stub.

Run: python3 -m unittest test_goatcounter_refs (in stats-scraper/).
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
import goatcounter_refs as gr  # noqa: E402

CENTRAL = dt.timezone(dt.timedelta(hours=-6))
NOW = dt.datetime(2026, 12, 10, 15, 20, tzinfo=dt.timezone.utc)   # Dec 10, 9:20am Central

TODAY = [{"name": "old.reddit.com", "count": 5, "id": 1, "ref_scheme": "h"},
         {"name": "", "count": 4, "id": 2, "ref_scheme": None},
         {"name": "news.ycombinator.com", "count": 3, "id": 3, "ref_scheme": "h"},
         {"name": "www.reddit.com", "count": 2, "id": 4, "ref_scheme": "h"}]
WEEK = TODAY + [{"name": "Google", "count": 7, "id": 5, "ref_scheme": "g"},
                {"name": "notreddit.com", "count": 1, "id": 6, "ref_scheme": "h"}]
CAMPAIGNS = [{"name": "hn-launch", "count": 2, "id": 9}]
# /stats/hits, shaped like GoatCounter's real answer (Dec 22): an event and a
# page with no visitors in the window are left out.
HITS = [{"count": 3, "path_id": 2, "path": "/tools/riffkit", "event": False, "title": "Riffkit", "max": 2, "stats": []},
        {"count": 5, "path_id": 1, "path": "/", "event": False, "title": "", "max": 1, "stats": []},
        {"count": 4, "path_id": 3, "path": "signup-click", "event": True, "title": "", "max": 1, "stats": []},
        {"count": 0, "path_id": 4, "path": "/old", "event": False, "title": "", "max": 0, "stats": []}]


def fake_gc():
    calls = []

    def get(key, path, params, attempts=3):
        calls.append((path, dict(params)))
        if path == "/stats/campaigns":
            return {"stats": CAMPAIGNS, "more": False}
        if path == "/stats/hits":
            return {"hits": HITS, "more": False, "total": 12}
        return {"stats": TODAY if params["start"].endswith("06:00:00Z") and params["start"].startswith("2026-12-10") else WEEK,
                "more": False}
    return get, calls


class Group(unittest.TestCase):
    def test_names(self):
        for n in ("reddit.com", "old.reddit.com", "www.reddit.com", "out.reddit.com", "redd.it", "Reddit"):
            self.assertEqual(gr.group(n), "reddit", n)
        for n in ("news.ycombinator.com", "Hacker News"):
            self.assertEqual(gr.group(n), "hn", n)
        for n in ("linkedin.com", "www.linkedin.com", "com.linkedin.android", "lnkd.in", "LinkedIn"):
            self.assertEqual(gr.group(n), "linkedin", n)
        for n in ("notreddit.com", "ycombinator.com", "Google", "notlinkedin.com", "", None):
            self.assertIsNone(gr.group(n), n)

    def test_linkedin_campaigns(self):
        for n in ("linkedin", "LinkedIn", "linkedin-profile", "featured"):
            self.assertTrue(gr.linkedin_campaign(n), n)
        for n in ("substack", "linkedinx", "x", "", None):
            self.assertFalse(gr.linkedin_campaign(n), n)

    def test_windows_start_at_local_midnight(self):
        t, w, e = gr.windows(NOW, CENTRAL)
        self.assertEqual((t, w, e), ("2026-12-10T06:00:00Z", "2026-12-04T06:00:00Z", "2026-12-10T16:00:00Z"))


class Pull(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(gr.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def run_main(self, *args, key="gc-test-key", get=None):
        out = io.StringIO()
        env = {"GOATCOUNTER_TEST_KEY": key} if key else {}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch.object(gr, "get", get or fake_gc()[0]), \
                mock.patch.object(gr.subprocess, "run", return_value=mock.Mock(stdout="", returncode=0)):
            if not key:
                os.environ.pop("GOATCOUNTER_TEST_KEY", None)
            rc = gr.main(["--out", str(self.out), *args], now=NOW, tz=CENTRAL)
        return rc, out.getvalue()

    def saved(self):
        return json.loads((self.out / gr.FILE).read_text())

    def test_a_key_with_a_line_break_is_not_shown(self):
        """http.client puts the whole header, key and all, in its message."""
        rc, out = self.run_main(key="made-up-first-half\nmade-up-second-half", get=gr.get)
        self.assertEqual(rc, 1)
        self.assertIn("key in the keyring", out)
        self.assertNotIn("made-up", out + (self.out / gr.FILE).read_text())

    def test_writes_groups_tables_and_campaigns(self):
        get, calls = fake_gc()
        rc, out = self.run_main(get=get)
        self.assertEqual(rc, 0, out)
        self.assertEqual([c[0] for c in calls], ["/stats/toprefs", "/stats/toprefs", "/stats/campaigns", "/stats/hits"])
        d = self.saved()
        self.assertEqual(d["today"]["groups"], {"reddit": 7, "hn": 3, "linkedin": 0})
        self.assertEqual(d["week"]["groups"], {"reddit": 7, "hn": 3, "linkedin": 0})
        self.assertEqual(d["week"]["refs"][0], {"name": "Google", "count": 7})
        self.assertIn({"name": "(direct)", "count": 4}, d["today"]["refs"])
        self.assertEqual(d["campaigns"], [{"name": "hn-launch", "count": 2}])
        self.assertIn("Reddit 7 · HN 3", out)

    def test_top_pages_cover_the_referrers_week(self):
        """Top pages read the same 7 days as the week's referrers (the site
        tile's pages had lagged two weeks behind its referrers, Dec 22)."""
        get, calls = fake_gc()
        self.assertEqual(self.run_main(get=get)[0], 0)
        week_refs = next(p for path, p in calls if path == "/stats/toprefs" and p["start"].startswith("2026-12-04"))
        hits = next(p for path, p in calls if path == "/stats/hits")
        self.assertEqual((hits["start"], hits["end"]), (week_refs["start"], week_refs["end"]))
        d = self.saved()
        self.assertEqual(d["week"]["pages"], [{"path": "/", "title": "", "count": 5},
                                              {"path": "/tools/riffkit", "title": "Riffkit", "count": 3}])
        self.assertEqual((d["week"]["from"], d["week"]["to"]), ("2026-12-04T06:00:00Z", "2026-12-10T16:00:00Z"))

    def test_no_key(self):
        rc, out = self.run_main(key=None)
        self.assertEqual((rc, self.saved()["status"]), (0, "no-key"))
        rc, _ = self.run_main("--require-key", key=None)
        self.assertEqual(rc, 1)

    def test_error_keeps_last_good(self):
        self.run_main()
        def boom(key, path, params, attempts=3):
            raise RuntimeError("GoatCounter answered 429 for /stats/toprefs")
        rc, _ = self.run_main(get=boom)
        d = self.saved()
        self.assertEqual((rc, d["status"], d["today"]["groups"]["reddit"]), (1, "error", 7))


if __name__ == "__main__":
    unittest.main()

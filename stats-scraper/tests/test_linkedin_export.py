#!/usr/bin/env python3
"""The dashboard server's "Get new export" button: open LinkedIn's page, then
watch Downloads and import the export when it lands. Nothing touches LinkedIn.

Run: python3 -m unittest tests.test_linkedin_export (in stats-scraper/)."""
import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load_server():
    spec = importlib.util.spec_from_file_location("dashboard_server_lx", ROOT / "bin" / "dashboard-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Clock:
    """A fake clock: sleep() moves time on instead of waiting."""
    def __init__(self, t):
        self.t = t
        self.on_sleep = None

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        if self.on_sleep:
            self.on_sleep(self.t)


class LinkedInExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dl = Path(self.tmp.name) / "Downloads"
        self.lx = Path(self.tmp.name) / "linkedin"
        self.dl.mkdir()
        self.srv = load_server()
        self.srv.DOWNLOADS, self.srv.LINKEDIN_DIR = self.dl, self.lx
        self.srv.WATCH_POLL = 5
        self.t0 = time.time()
        self.clock = Clock(self.t0)

    def tearDown(self):
        self.tmp.cleanup()

    def fake_import(self, accept=True):
        """Stands in for the import step + rebuild: a LinkedIn file is moved
        and recorded in the manifest; anything else is left alone."""
        calls = []

        def run():
            calls.append(sorted(p.name for p in self.dl.iterdir()))
            if accept:
                self.lx.mkdir(exist_ok=True)
                for p in list(self.dl.iterdir()):
                    p.rename(self.lx / p.name)
                    (self.lx / "imported.json").write_text(json.dumps(
                        {p.name: {"imported": self.srv._iso(time.time() + 1)}}))
            return None
        return calls, run

    def watch(self, seconds=60):
        self.srv._lx_watch(self.t0, lambda: self.t0 + seconds, sleep=self.clock.sleep, now=self.clock.now)
        return self.srv._lx

    def test_imports_once_the_download_has_finished(self):
        calls, run = self.fake_import()
        def drop(t):
            if t >= self.t0 + 10 and not any(self.dl.iterdir()) and not calls:
                (self.dl / "Content_2025-12-12_2026-12-11_Owen.xlsx").write_bytes(b"x" * 10)
        self.clock.on_sleep = drop
        with mock.patch.object(self.srv, "_lx_import", run):
            st = self.watch()
        self.assertEqual(st["state"], "imported")
        self.assertEqual(st["message"], "Imported, reload")
        self.assertEqual(len(calls), 1, "imported once, after the size held for one poll")

    def test_waits_while_the_file_is_still_growing(self):
        calls, run = self.fake_import()
        f = self.dl / "export.xlsx"
        sizes = iter([1, 2, 3, 3])
        def grow(t):
            n = next(sizes, None)
            if n is not None and not calls:
                f.write_bytes(b"x" * n)
        self.clock.on_sleep = grow
        with mock.patch.object(self.srv, "_lx_import", run):
            self.assertEqual(self.watch()["state"], "imported")
        self.assertEqual(len(calls), 1)

    def test_a_file_that_isnt_an_export_is_ignored(self):
        calls, run = self.fake_import(accept=False)
        (self.dl / "budget.xlsx").write_bytes(b"x")
        with mock.patch.object(self.srv, "_lx_import", run):
            st = self.watch(seconds=60)
        self.assertEqual(st["state"], "timeout")
        self.assertEqual(len(calls), 1, "tried once, then left alone")

    def test_old_files_in_downloads_dont_count(self):
        calls, run = self.fake_import()
        old = self.dl / "Content_old.xlsx"
        old.write_bytes(b"x")
        import os
        os.utime(old, (self.t0 - 3600, self.t0 - 3600))
        with mock.patch.object(self.srv, "_lx_import", run):
            self.assertEqual(self.watch(seconds=30)["state"], "timeout")
        self.assertEqual(calls, [])

    def test_an_import_by_the_hourly_job_counts(self):
        self.lx.mkdir()
        (self.lx / "imported.json").write_text(json.dumps(
            {"Content.xlsx": {"imported": self.srv._iso(self.t0 + 1)}}))
        with mock.patch.object(self.srv, "_lx_import", side_effect=AssertionError("no second import")):
            st = self.watch()
        self.assertEqual((st["state"], st["file"]), ("imported", "Content.xlsx"))

    def test_start_opens_linkedin_and_watches(self):
        opened = []
        self.srv.WATCH_SECONDS = 1
        self.srv.WATCH_POLL = 0.05
        self.srv._lx_start(opener=lambda args, **kw: opened.append(args))
        self.assertEqual(opened, [["xdg-open", "https://www.linkedin.com/analytics/creator/content/"]])
        self.assertIn(self.srv._lx["state"], ("watching", "timeout"))
        deadline = time.time() + 5
        while self.srv._lx["state"] == "watching" and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.srv._lx["state"], "timeout")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Refresh now's step list comes from the refresh script at each refresh, so
a step added by a git pull runs without restarting the dashboard server
(2026-12-07: a server started before the LinkedIn step existed never ran it).

Run: python3 -m unittest tests.test_refresh_steps (in stats-scraper/)."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "bin" / "stats-manual-refresh.sh"


def load_server():
    spec = importlib.util.spec_from_file_location("dashboard_server", ROOT / "bin" / "dashboard-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class RefreshSteps(unittest.TestCase):
    def test_list_runs_nothing_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            run = subprocess.run(["bash", str(SCRIPT), "--list"], capture_output=True, text=True,
                                 env=dict(os.environ, HOME=home), timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(list(Path(home).iterdir()), [], "--list must not touch the state dir or logs")
        keys = [line.split("\t")[0] for line in run.stdout.splitlines()]
        self.assertNotIn("linkedin", keys)
        self.assertIn("kit", keys)
        self.assertIn("refs", keys)
        self.assertIn("stripe", keys)
        self.assertIn("bmc", keys)
        self.assertIn("comments", keys)
        self.assertEqual(keys[-1], "rebuild")

    def test_the_server_fallback_list_matches_the_script(self):
        srv = load_server()
        run = subprocess.run(["bash", str(SCRIPT), "--list"], capture_output=True, text=True, timeout=30)
        self.assertEqual([k for k, _ in srv.STEPS], [line.split("\t")[0] for line in run.stdout.splitlines()])

    def test_server_uses_the_scripts_list(self):
        srv = load_server()
        self.assertEqual([k for k, _ in srv._steps()],
                         [line.split("\t")[0] for line in subprocess.run(
                             ["bash", str(SCRIPT), "--list"], capture_output=True, text=True).stdout.splitlines()])

    def test_server_falls_back_to_its_own_list(self):
        srv = load_server()
        with mock.patch.object(srv, "REFRESH_SCRIPT", ROOT / "bin" / "no-such-script"):
            self.assertEqual(srv._steps(), srv.STEPS)


if __name__ == "__main__":
    unittest.main()

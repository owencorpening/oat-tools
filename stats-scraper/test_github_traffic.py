"""Tests for github_traffic.py's error handling. Run: python3 -m unittest test_github_traffic (in stats-scraper/).
No network: gh is never called."""
import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import github_traffic as gt


def gh_error(stderr):
    return subprocess.CalledProcessError(1, ["gh"], stderr=stderr)


EMPTY = {"views": {"count": 0, "uniques": 0, "views": []}, "clones": {"count": 0, "uniques": 0, "clones": []},
         "popular/referrers": [], "popular/paths": []}


class Retry(unittest.TestCase):
    def test_a_server_error_is_tried_again(self):
        answers = [gh_error("gh: Server Error (HTTP 502)"), {"count": 1}]
        waits = []
        with mock.patch.object(gt, "gh_json", side_effect=answers):
            self.assertEqual(gt.traffic("oat-lab", "views", sleep=waits.append), {"count": 1})
        self.assertEqual(waits, [2])

    def test_gives_up_after_the_retries(self):
        waits = []
        with mock.patch.object(gt, "gh_json", side_effect=[gh_error("gh: Server Error (HTTP 503)")] * 3):
            with self.assertRaises(subprocess.CalledProcessError):
                gt.traffic("oat-lab", "views", sleep=waits.append)
        self.assertEqual(waits, [2, 5])

    def test_other_errors_are_not_retried(self):
        waits = []
        with mock.patch.object(gt, "gh_json", side_effect=[gh_error("gh: Not Found (HTTP 404)")]):
            with self.assertRaises(subprocess.CalledProcessError):
                gt.traffic("oat-lab", "views", sleep=waits.append)
        self.assertEqual(waits, [])


class LastLine(unittest.TestCase):
    def test_a_repo_that_fails_is_named_on_the_last_line(self):
        """Refresh now's red X shows the last line (2026-12-06 it showed the 'actions:' summary instead)."""
        def traffic(repo, kind):
            if repo == "oat-lab":
                raise gh_error("gh: Server Error (HTTP 502)")
            return EMPTY[kind]

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(gt, "list_repos", return_value=["Draftsman", "oat-lab"]), \
                mock.patch.object(gt, "traffic", side_effect=traffic), \
                mock.patch.object(gt, "own_action_clones", return_value=[]), \
                mock.patch("sys.argv", ["github_traffic.py", "--out", d]), \
                contextlib.redirect_stdout(out):
            rc = gt.main()
            self.assertTrue((Path(d) / "github-traffic-daily.csv").exists())
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(rc, 1)
        self.assertEqual(lines[-1], "1 repo(s) couldn't be read, so their numbers are from the last good pull: "
                                    "oat-lab (gh: Server Error (HTTP 502))")
        self.assertIn("oat-lab: ERROR gh: Server Error (HTTP 502)", lines)


if __name__ == "__main__":
    unittest.main()

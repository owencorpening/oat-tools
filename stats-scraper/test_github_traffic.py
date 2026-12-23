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
         "popular/referrers": [], "popular/paths": [], "views?per=week": {"count": 0, "uniques": 0, "views": []}}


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


# GitHub's real per=week answer for oat-tools on Dec 22: the oldest bucket
# starts where the 14-day window does (Tuesday Dec 8), the others on Mondays.
PER_WEEK = {"count": 4, "uniques": 4, "views": [
    {"timestamp": "2026-12-08T00:00:00Z", "count": 2, "uniques": 2},
    {"timestamp": "2026-12-14T00:00:00Z", "count": 2, "uniques": 2},
    {"timestamp": "2026-12-21T00:00:00Z", "count": 0, "uniques": 0}]}


class Weekly(unittest.TestCase):
    def test_buckets_are_keyed_by_monday_and_cut_short_ones_marked(self):
        rows = gt.weekly_rows("oat-tools", PER_WEEK)
        self.assertEqual([(r["week"], r["full"]) for r in rows], [("2026-12-07", 0), ("2026-12-14", 1), ("2026-12-21", 1)])

    def test_merge_keeps_the_most_complete_week(self):
        row = lambda week, uniques, full: {"week": week, "repo": "r", "views": uniques, "uniques": uniques, "full": full}
        # As CSV rows come back from the file: strings.
        kept = [{k: str(v) for k, v in row("2026-12-07", 9, 1).items()},
                {k: str(v) for k, v in row("2026-12-14", 2, 1).items()}]
        m = gt.merge_weekly(kept, [row("2026-12-07", 2, 0),     # the same week, now cut short: keep the 9
                                   row("2026-12-14", 5, 1),     # the running week grew: take it
                                   row("2026-12-21", 0, 1)])
        self.assertEqual({k[0]: int(v["uniques"]) for k, v in m.items()}, {"2026-12-07": 9, "2026-12-14": 5, "2026-12-21": 0})

    def test_a_run_writes_weekly_rows_and_14_day_totals(self):
        answers = dict(EMPTY, **{"views": {"count": 3, "uniques": 2, "views": [
                                     {"timestamp": "2026-12-15T00:00:00Z", "count": 3, "uniques": 2}]},
                                 "views?per=week": PER_WEEK})
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(gt, "list_repos", return_value=["oat-tools"]), \
                mock.patch.object(gt, "traffic", side_effect=lambda repo, kind: answers[kind]), \
                mock.patch.object(gt, "own_action_clones", return_value=[]), \
                mock.patch("sys.argv", ["github_traffic.py", "--out", d]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(gt.main(), 0)
            weekly = gt.read_csv(Path(d) / "github-traffic-weekly.csv")
            totals = gt.read_csv(Path(d) / "github-traffic-totals.csv")
        self.assertEqual([(r["week"], r["uniques"], r["full"]) for r in weekly],
                         [("2026-12-07", "2", "0"), ("2026-12-14", "2", "1"), ("2026-12-21", "0", "1")])
        self.assertEqual([(r["repo"], r["views"], r["uniques"]) for r in totals], [("oat-tools", "3", "2")])


if __name__ == "__main__":
    unittest.main()

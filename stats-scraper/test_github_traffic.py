"""Tests for github_traffic.py's error handling. Run: python3 -m unittest test_github_traffic (in stats-scraper/).
No network: gh is never called."""
import contextlib
import io
import json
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
                mock.patch.object(gt, "pull_issues", return_value=None), \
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
                mock.patch.object(gt, "pull_issues", return_value=None), \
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


def repo(name, issues, prs=0, needs=0, runner=0, both=0):
    """One repo as ISSUES_QUERY gives it. needs and runner count every issue
    with that label; both is how many of them have the two."""
    n = {"issues": issues, "needsOwen": needs, "labelled": needs + runner - both, "pullRequests": prs}
    return {"name": name, **{k: {"totalCount": v} for k, v in n.items()}}


def answer(*repos, total=None):
    return {"data": {"repositoryOwner": {"repositories": {
        "totalCount": len(repos) if total is None else total, "nodes": list(repos)}}}}


class OpenIssues(unittest.TestCase):
    ANSWER = answer(repo("quiet", 0), repo("prs-only", 0, 2), repo("beta", 5), repo("Alpha", 5),
                    repo("busy", 19, needs=1, runner=10), repo("five-and-pr", 5, 1), repo("mine", 4, needs=3, runner=2, both=1))

    def pull(self, d, **gh):
        with mock.patch.object(gt, "gh_json", **gh) as m:
            err = gt.pull_issues(d)
        return err, json.loads((Path(d) / gt.ISSUES_FILE).read_text()), m

    def test_totals_and_order(self):
        got = gt.parse_issues(self.ANSWER)
        self.assertEqual((got["issues"], got["prs"]), (38, 3))
        self.assertEqual([r["repo"] for r in got["repos"]], ["mine", "busy", "five-and-pr", "Alpha", "beta", "prs-only"],
                         "most needs-owen, then issues, then PRs, then name; a repo with neither is left out")

    def test_split_by_label_adds_up_to_the_total(self):
        got = gt.parse_issues(self.ANSWER)
        split = {r["repo"]: (r["needsOwen"], r["runner"], r["other"]) for r in got["repos"]}
        self.assertEqual(split["busy"], (1, 10, 8))
        self.assertEqual(split["beta"], (0, 0, 5))
        self.assertEqual(split["mine"], (3, 1, 0), "an issue with both labels counts once, as needs-owen")
        self.assertEqual((got["needsOwen"], got["runner"], got["other"]), (4, 11, 23))
        for r in [got, *got["repos"]]:
            self.assertEqual(r["needsOwen"] + r["runner"] + r["other"], r["issues"])

    def test_a_good_pull_is_one_call(self):
        with tempfile.TemporaryDirectory() as d:
            err, saved, m = self.pull(d, return_value=self.ANSWER)
        self.assertIsNone(err)
        self.assertEqual((saved["status"], saved["issues"]), ("ok", 38))
        self.assertNotIn("error", saved)
        self.assertEqual(saved["repos"][0], {"repo": "mine", "issues": 4, "needsOwen": 3, "runner": 1, "other": 0, "prs": 0})
        m.assert_called_once_with("api", "graphql", "-f", "owner=owencorpening", "-f", f"query={gt.ISSUES_QUERY}")

    def test_a_failure_keeps_the_last_good_counts_and_never_writes_zero(self):
        fail = {"side_effect": gh_error("HTTP 401: Bad credentials")}
        with tempfile.TemporaryDirectory() as d:
            err, saved, _ = self.pull(d, **fail)
            self.assertEqual((err, saved["status"], saved["error"]), ("HTTP 401: Bad credentials", "error", err))
            self.assertNotIn("issues", saved)
            good = self.pull(d, return_value=self.ANSWER)[1]
            saved = self.pull(d, **fail)[1]
            self.assertEqual((saved["status"], saved["issues"], saved["fetched"]), ("error", 38, good["fetched"]))
            self.assertEqual((saved["needsOwen"], saved["repos"]), (good["needsOwen"], good["repos"]))

    def test_an_empty_or_odd_answer_is_a_failure(self):
        for bad in (answer(), answer(repo("a", 1), total=101), answer({"name": "x"}), {"data": {"repositoryOwner": None}}, [], None):
            with self.subTest(answer=bad), tempfile.TemporaryDirectory() as d:
                err, saved, _ = self.pull(d, return_value=bad)
                self.assertTrue(err)
                self.assertEqual(saved["status"], "error")

    def test_refresh_now_names_the_failure_and_traffic_stays_good(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(gt, "pull_issues", return_value="HTTP 401"), \
                mock.patch.object(gt, "list_repos", return_value=[]), \
                mock.patch.object(gt, "own_action_clones", return_value=[]), \
                mock.patch("sys.argv", ["github_traffic.py", "--out", d]), \
                contextlib.redirect_stdout(out):
            self.assertEqual(gt.main(), 1)
            self.assertTrue(json.loads((Path(d) / gt.STATUS_FILE).read_text())["ok"])
        self.assertEqual(out.getvalue().strip().splitlines()[-1], "open issues couldn't be read: HTTP 401")


if __name__ == "__main__":
    unittest.main()

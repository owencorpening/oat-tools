#!/usr/bin/env python3
"""Tests for jobs_progress.py: the job list, the cache fallback and the counts.
No network: gh is replaced by a function. Run: python3 -m unittest test_jobs_progress"""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import jobs_progress as jp

NOW = dt.datetime(2026, 12, 22, 15, 0, tzinfo=dt.timezone.utc)   # Dec 22, 9 AM Central


def pr(n, state="open", merged=None, created="2026-12-21T20:00:00Z", title=None, branch="b", draft=False):
    return {"number": n, "title": title or f"PR {n}", "url": f"https://github.com/x/y/pull/{n}", "state": state,
            "draft": draft, "branch": branch, "created": created, "merged": merged, "closed": merged}


class Config(unittest.TestCase):
    def write(self, data):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "jobs.json"
        p.write_text(data if isinstance(data, str) else json.dumps(data))
        return str(p)

    def test_missing_file_is_a_problem_not_an_error(self):
        jobs, problem = jp.load_config("/nonexistent/jobs.json")
        self.assertEqual(jobs, [])
        self.assertIn("no job list yet", problem)

    def test_cleans_up_entries(self):
        jobs, problem = jp.load_config(self.write({"jobs": [
            {"name": "Draftsman 1.0", "repos": ["draftsman"], "since": "2026-12-21", "due": "2027-01-12"},
            {"name": "Elsewhere", "repos": "someone/thing", "match": ["Part 3"]},
            {"name": "Finished", "repos": ["x"], "done": True},
            {"name": "No repos"},
            {"name": "Bad date", "repos": ["x"], "since": "Dec 21"}]}))
        self.assertEqual([j["name"] for j in jobs], ["Draftsman 1.0", "Elsewhere", "Bad date"])
        self.assertEqual(jobs[0]["repos"], ["owencorpening/draftsman"])
        self.assertEqual((jobs[1]["repos"], jobs[1]["match"]), (["someone/thing"], ["part 3"]))
        self.assertIsNone(jobs[2]["since"])
        self.assertIn("4", problem)
        self.assertIn("5 (since)", problem)

    def test_unreadable_file(self):
        jobs, problem = jp.load_config(self.write("{not json"))
        self.assertEqual(jobs, [])
        self.assertIn("can't read", problem)


class Pull(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cache = str(Path(d.name) / "jobs-prs.json")

    def test_a_failed_repo_keeps_its_last_good_answer(self):
        jp.pull(["o/a", "o/b"], NOW, fetch=lambda r: [pr(1)], cache_path=self.cache)
        later = NOW + dt.timedelta(hours=1)
        got = jp.pull(["o/a", "o/b", "o/c"], later, fetch=lambda r: [pr(2)] if r == "o/a" else None,
                      cache_path=self.cache)
        self.assertEqual((got["o/a"]["prs"][0]["number"], got["o/a"]["cached"]), (2, False))
        self.assertEqual((got["o/b"]["prs"][0]["number"], got["o/b"]["cached"]), (1, True))
        self.assertEqual(got["o/b"]["fetched"], "2026-12-22T15:00:00Z")
        self.assertTrue(got["o/c"]["never"])


class Summarize(unittest.TestCase):
    def test_open_waiting_drafts_and_merged_since(self):
        job = {"name": "Launch", "repos": ["owencorpening/app", "owencorpening/app-pages"],
               "since": "2026-12-21", "due": "2027-01-12", "match": []}
        pulled = {"owencorpening/app": {"fetched": "2026-12-22T15:00:00Z", "prs": [
                      pr(1, created="2026-12-19T12:00:00Z"),
                      pr(2, draft=True),
                      # merged 11:30 PM Central Dec 20 = 05:30 UTC Dec 21: before the job started
                      pr(3, state="closed", merged="2026-12-21T05:30:00Z"),
                      pr(4, state="closed", merged="2026-12-21T06:30:00Z"),
                      pr(5, state="closed", merged=None)]},
                  "owencorpening/app-pages": {"fetched": "2026-12-22T14:00:00Z", "cached": True, "prs": [
                      pr(9, state="closed", merged="2026-12-22T01:00:00Z")]}}
        s = jp.summarize(job, pulled, NOW)
        self.assertEqual([r["number"] for r in s["open"]], [1, 2])
        self.assertEqual((s["waiting"], s["drafts"]), (1, 1))
        self.assertEqual(s["open"][0]["ageDays"], 3)
        self.assertEqual([r["number"] for r in s["merged"]], [9, 4])
        self.assertEqual(s["merged"][0]["repo"], "app-pages")
        self.assertEqual(s["daysLeft"], 21)
        self.assertTrue(s["cached"])
        self.assertEqual(s["fetched"], "2026-12-22T14:00:00Z")

    def test_match_words_pick_the_job_s_prs(self):
        job = {"name": "CNG", "repos": ["owencorpening/site-content"], "since": None, "due": None,
               "match": ["part 3", "part-3"]}
        pulled = {"owencorpening/site-content": {"fetched": "x", "prs": [
            pr(1, title="CNG Part 3: graphics"), pr(2, title="Water X", branch="cng-part-3-quotes"),
            pr(3, title="CNG Part 6 payback")]}}
        s = jp.summarize(job, pulled, NOW)
        self.assertEqual([r["number"] for r in s["open"]], [1, 2])

    def test_load_end_to_end(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        cfg = Path(d.name) / "jobs.json"
        cfg.write_text(json.dumps({"jobs": [{"name": "Dashboard", "repos": ["oat-tools"], "since": "2026-12-21"}]}))
        out = jp.load(NOW, config=str(cfg), cache_path=str(Path(d.name) / "c.json"),
                      fetch=lambda r: [pr(1), pr(2, state="closed", merged="2026-12-22T01:00:00Z")])
        self.assertEqual((out["waiting"], out["merged"], out["cached"], out["problem"]), (1, 1, False, None))
        self.assertEqual(out["jobs"][0]["repos"], ["oat-tools"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for work_flags.py: closed issue or merged/closed PR = "maybe done",
no change in 14 days = "stale", reading states from gh's GraphQL answer
(paged), and None when gh can't answer.

Run: python3 -m unittest test_work_flags (in stats-scraper/).
"""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import work_flags as wf  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 15, 0, tzinfo=dt.timezone.utc)


def answer(nodes, nxt=None):
    return json.dumps({"data": {"user": {"projectV2": {"items": {
        "pageInfo": {"hasNextPage": bool(nxt), "endCursor": nxt}, "nodes": nodes}}}}})


class Flag(unittest.TestCase):
    def test_rules(self):
        recent = "2026-12-09T00:00:00Z"
        self.assertEqual(wf.flag("u", {"state": "CLOSED", "changed": recent}, NOW), "maybe done")
        self.assertEqual(wf.flag("u", {"state": "MERGED", "changed": recent}, NOW), "maybe done")
        self.assertIsNone(wf.flag("u", {"state": "OPEN", "changed": recent}, NOW))
        self.assertIsNone(wf.flag("u", {"state": "OPEN", "changed": "2026-11-26T16:00:00Z"}, NOW))  # 13.9 days
        self.assertEqual(wf.flag("u", {"state": "OPEN", "changed": "2026-11-25T00:00:00Z"}, NOW), "stale")
        self.assertIsNone(wf.flag("u", None, NOW))


class States(unittest.TestCase):
    def test_pages_and_takes_the_later_change(self):
        pages = [answer([{"updatedAt": "2026-12-01T00:00:00Z",
                          "content": {"__typename": "Issue", "url": "https://x/1", "state": "OPEN", "updatedAt": "2026-12-05T00:00:00Z"}}], "c1"),
                 answer([{"updatedAt": "2026-12-07T00:00:00Z",
                          "content": {"__typename": "PullRequest", "url": "https://x/2", "state": "MERGED", "updatedAt": "2026-12-02T00:00:00Z"}},
                         {"updatedAt": "2026-12-07T00:00:00Z", "content": {"__typename": "DraftIssue", "updatedAt": "2026-12-07T00:00:00Z"}}])]
        runs = iter(mock.Mock(returncode=0, stdout=p) for p in pages)
        with mock.patch.object(wf.subprocess, "run", side_effect=lambda *a, **k: next(runs)) as run:
            s = wf.states()
        self.assertEqual(s, {"https://x/1": {"state": "OPEN", "changed": "2026-12-05T00:00:00Z"},
                             "https://x/2": {"state": "MERGED", "changed": "2026-12-07T00:00:00Z"}})
        self.assertIn("cursor=c1", run.call_args_list[1][0][0])

    def test_gh_failure_is_none(self):
        with mock.patch.object(wf.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="")):
            self.assertIsNone(wf.states())


if __name__ == "__main__":
    unittest.main()

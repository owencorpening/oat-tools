import sys
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import build_watch as bw  # noqa: E402

NOW = datetime(2026, 12, 24, 13, 41, tzinfo=timezone.utc)


def run(id, started, **k):
    return {"id": id, "name": "CI", "head_branch": "main", "head_sha": "abcdef1234567", "conclusion": "failure",
            "run_started_at": started, "created_at": started, "run_attempt": 1, "html_url": f"https://x/{id}", **k}


class BuildWatch(unittest.TestCase):
    def test_keeps_failures_of_the_last_25_hours(self):
        runs = [run(1, "2026-12-24T12:00:00Z"), run(2, "2026-12-23T12:41:00Z"), run(3, "2026-12-23T12:40:59Z"),
                run(4, "2026-12-24T12:00:00Z", conclusion="success"), run(5, "2026-12-24T12:00:00Z", conclusion=None),
                run(6, "2026-12-24T12:00:00Z", created_at="2026-11-01T00:00:00Z", run_attempt=2)]
        got = bw.parse_runs("oat-web", {"workflow_runs": runs}, NOW)
        self.assertEqual([f["id"] for f in got], [1, 2, 6], "a re-run counts from when it was re-run")
        self.assertEqual(got[0], {"id": 1, "attempt": 1, "repo": "oat-web", "workflow": "CI", "branch": "main",
                                  "commit": "abcdef1", "time": "2026-12-24T12:00:00Z", "url": "https://x/1"})

    def test_missing_fields(self):
        self.assertEqual(bw.parse_runs("r", {}, NOW), [])
        got = bw.parse_runs("r", {"workflow_runs": [run(1, "2026-12-24T12:00:00Z", name=None, head_branch=None)]}, NOW)
        self.assertEqual((got[0]["workflow"], got[0]["branch"]), ("(unnamed)", ""))

    def test_new_failures_only(self):
        cur = [{"id": 1, "attempt": 1}, {"id": 2, "attempt": 2}, {"id": 3, "attempt": 1}]
        prev = {"failures": [{"id": 1, "attempt": 1}, {"id": 2, "attempt": 1}]}
        self.assertEqual([f["id"] for f in bw.new_failures(cur, prev)], [2, 3], "a failed re-run is new")
        self.assertEqual(bw.new_failures(cur, None), cur)

    def live(self, id, branch, number=1, head="owencorpening/r", **k):
        return run(id, "2026-12-24T12:00:00Z", head_branch=branch, run_number=number, head_repository={"full_name": head}, **{"workflow_id": 5, **k})

    def test_only_the_default_branch_and_open_prs(self):
        runs = [self.live(1, "master"), self.live(2, "open"), self.live(3, "merged"), self.live(4, "v1.0"),
                self.live(5, "master", head="someone/r"), self.live(6, "fix", head="someone/r")]
        prs = [{"head": {"ref": "open", "repo": {"full_name": "OwenCorpening/r"}}},
               {"head": {"ref": "fix", "repo": {"full_name": "someone/r"}}}, {"head": {"ref": "gone", "repo": None}}]
        self.assertEqual([r["id"] for r in bw.watched(runs, "r", "master", prs)], [1, 2, 6])

    def test_a_later_pass_clears_a_failure(self):
        runs = [self.live(1, "main", 7), self.live(2, "main", 9), self.live(3, "main", 7, workflow_id=6), self.live(4, "b", 7)]
        passed = {(5, "main", "owencorpening/r"): 8}
        self.assertEqual([r["id"] for r in bw.still_failing(runs, passed)], [2, 3, 4], "other workflows and branches, and newer runs, stay")

    def test_check_puts_them_together(self):
        asked = []

        def gh(_, path):
            asked.append(path)
            if "/pulls?" in path:
                return [{"head": {"ref": "a/b", "repo": {"full_name": "owencorpening/r"}}}]
            if "/workflows/5/" in path:
                return {"workflow_runs": [self.live(9, "main", 8)] if "branch=main&" in path else []}
            return {"workflow_runs": [self.live(1, "main", 7), self.live(2, "a/b", 6), self.live(3, "old", 5)]}
        with mock.patch.object(bw, "gh", gh):
            failures, error = bw.check("r", "main", NOW)
        self.assertEqual(([f["id"] for f in failures], error), ([2], None))
        self.assertTrue(any("branch=a%2Fb&" in p for p in asked), asked)

    def test_a_repo_with_no_recent_failures_takes_one_request(self):
        with mock.patch.object(bw, "gh", return_value={"workflow_runs": [run(1, "2026-12-01T12:00:00Z")]}) as gh:
            self.assertEqual(bw.check("r", "main", NOW), ([], None))
        self.assertEqual(gh.call_count, 1)

    def test_an_answer_that_fails_is_an_error_not_a_clean_repo(self):
        with mock.patch.object(bw, "gh", side_effect=RuntimeError("HTTP 502")):
            self.assertEqual(bw.check("r", "main", NOW), ([], "r: HTTP 502"))


if __name__ == "__main__":
    unittest.main()

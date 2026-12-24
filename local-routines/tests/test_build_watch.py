import sys
import unittest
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


if __name__ == "__main__":
    unittest.main()

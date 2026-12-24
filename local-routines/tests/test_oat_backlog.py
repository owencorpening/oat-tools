import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "oat-backlog"


def run_with_gh(body):
    """Run oat-backlog with a stand-in gh."""
    with tempfile.TemporaryDirectory() as d:
        gh = Path(d) / "gh"
        gh.write_text("#!/bin/sh\n" + body)
        gh.chmod(0o755)
        return subprocess.run([str(SCRIPT)], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{d}:{os.environ['PATH']}"})


class OatBacklog(unittest.TestCase):
    def test_prints_the_items(self):
        r = run_with_gh("echo '#1 One'\n")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "#1 One\n", ""))

    def test_missing_project_scope(self):
        r = run_with_gh("echo 'error: your authentication token is missing required scopes [read:project]' >&2\nexit 1\n")
        self.assertEqual((r.returncode, r.stderr),
                         (1, "run gh auth refresh -s read:project once, then try again.\n"))

    def test_other_errors_are_shown(self):
        r = run_with_gh("echo 'no network' >&2\nexit 1\n")
        self.assertEqual((r.returncode, r.stderr), (1, "no network\n"))


if __name__ == "__main__":
    unittest.main()

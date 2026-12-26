#!/usr/bin/env python3
"""The shell scripts systemd runs: stats-hourly.sh, stats-vscode-pull.sh,
stats-fallacy-pypi-pull.sh, stats-weekly-pull.sh, and
stats-refresh-dashboard.sh, which two of them end with.

Nothing real is run. HOME is a temp folder, and PATH is one folder that has
links to the basic tools the scripts need and stand-ins for python3, claude,
git, notify-send and secret-tool. Neither /usr/bin nor the real ~/.local/bin
is on it, so the real claude can't be found; test_the_real_claude_is_out_of_reach
fails if that ever changes.

Run: python3 -m unittest tests.test_job_scripts (in stats-scraper/)."""
import fcntl
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin"
TOOLS = ("bash", "cat", "date", "dirname", "env", "find", "flock", "mkdir", "mktemp", "readlink", "rm", "sleep", "timeout")
# Each stand-in notes its name and arguments. It fails when $HOME/fail has a
# line that is part of them, and waits when $HOME/slow does.
STAND_IN = """#!{bash}
line="{name} $*"
printf '%s\\n' "$line" >>"$HOME/calls"
if [ -f "$HOME/slow" ]; then while read -r w; do [[ "$line" == *"$w"* ]] && {{ echo begin >>"$HOME/spans"; sleep 0.4; echo end >>"$HOME/spans"; }}; done <"$HOME/slow"; fi
if [ -f "$HOME/fail" ]; then while read -r w; do [[ "$line" == *"$w"* ]] && {{ echo "made-up failure of $w"; exit 3; }}; done <"$HOME/fail"; fi
exit 0
"""
HOURLY = ["github_traffic.py", "goatcounter_recent.py", "goatcounter_refs.py", "kit_stats.py", "comments_stats.py", "stripe_stats.py",
          "ghost_tracker_stats.py", "bmc_stats.py", "fallacy_stats.py worker", "linkedin_exports.py import"]
LOCK = ".local/state/stats-scraper/stats.lock"
WEEKLY_LOCK = ".local/state/stats-scraper/weekly-pull.lock"


@unittest.skipUnless(shutil.which("flock"), "needs flock (Linux), as the jobs do")
class Jobs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.tools = Path(tmp.name) / "tools"
        self.tools.mkdir()
        (self.home / "dev/oat-tools/stats-scraper").mkdir(parents=True)
        for t in TOOLS:
            (self.tools / t).symlink_to(shutil.which(t))
        for name in ("python3", "claude", "git", "notify-send", "secret-tool"):
            f = self.tools / name
            f.write_text(STAND_IN.format(bash=self.tools / "bash", name=name))
            f.chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": str(self.tools), "TMPDIR": tmp.name, "STATS_LOCK_WAIT": "1"}

    def start(self, script, *args, **env):
        return subprocess.Popen([str(self.tools / "bash"), str(BIN / script), *args], env={**self.env, **env}, cwd=self.home,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def run_job(self, script, *args, **env):
        p = self.start(script, *args, **env)
        try:
            out = p.communicate(timeout=20)[0]
        finally:
            p.kill()
        return p.returncode, out

    def tell(self, file, *lines):
        (self.home / file).write_text("".join(l + "\n" for l in lines))

    def calls(self, start=""):
        f = self.home / "calls"
        return [l for l in f.read_text().splitlines() if l.startswith(start)] if f.exists() else []

    def ran(self, part):
        return [c for c in self.calls() if part in c]

    def failures(self):
        f = self.home / ".local/state/stats-scraper/logs/failures.log"
        return f.read_text().splitlines() if f.exists() else []

    def logs(self):
        return "".join(p.read_text() for p in (self.home / ".local/state/stats-scraper/logs").glob("*.log"))

    def hold(self, lock):
        path = self.home / lock
        path.parent.mkdir(parents=True, exist_ok=True)
        f = path.open("w")
        self.addCleanup(f.close)
        fcntl.flock(f, fcntl.LOCK_EX)

    def assert_no_overlap(self, script, slow):
        self.tell("slow", slow)
        both = [self.start(script, STATS_LOCK_WAIT="15") for _ in range(2)]
        for p in both:
            p.communicate(timeout=30)
        spans = (self.home / "spans").read_text().split()
        self.assertEqual(spans, ["begin", "end"] * (len(spans) // 2), "two runs at once overlapped")
        return [p.returncode for p in both], spans

    # ---- hourly ----

    def test_hourly_runs_every_pull_then_rebuilds(self):
        rc, out = self.run_job("stats-hourly.sh")
        self.assertEqual((rc, self.failures()), (0, []), out + self.logs())
        ran = self.calls("python3")
        for step, call in zip(HOURLY, ran):
            self.assertTrue(call.endswith(step), call)
        self.assertIn("build-dashboard.py", ran[-1])
        self.assertEqual(len(ran), len(HOURLY) + 1)
        self.assertEqual([c for c in self.calls("git") if " commit" in c or " push" in c], [], "the hourly run doesn't commit")
        self.assertEqual(self.calls("claude"), [])

    def test_hourly_goes_on_after_any_failed_step(self):
        for step in HOURLY:
            with self.subTest(step=step):
                (self.home / "calls").unlink(missing_ok=True)
                before = len(self.failures())
                self.tell("fail", step)
                rc, _ = self.run_job("stats-hourly.sh")
                self.assertEqual(rc, 1)
                self.assertEqual(len(self.calls("python3")), len(HOURLY) + 1)
                [line] = self.failures()[before:]
                self.assertRegex(line, r"^\[\d{4}-\d\d-\d\dT[^\]]+\] hourly FAILED: ")
        self.assertEqual(self.calls("notify-send"), [], "a line in the log, not a pop-up every hour")

    def test_hourly_names_all_that_failed(self):
        self.tell("fail", *HOURLY)
        self.assertEqual(self.run_job("stats-hourly.sh")[0], 1)
        [line] = self.failures()
        for name in ("github traffic", "goatcounter", "goatcounter refs", "kit", "comments", "stripe", "ghost tracker", "bmc",
                     "fallacy worker", "linkedin exports"):
            self.assertRegex(line, rf"[:,] {name}[, ]")
        # The dashboard looks for these; an hourly failure isn't one of them.
        for marker in ("stats pull FAILED", "cws pull FAILED", "vscode pull FAILED", "fallacy pypi FAILED"):
            self.assertNotIn(marker, line)

    def test_a_failed_rebuild_is_a_failure(self):
        """The page then still shows the old numbers."""
        self.tell("fail", "build-dashboard.py")
        self.assertEqual(self.run_job("stats-hourly.sh")[0], 1)
        self.assertTrue(any("dashboard rebuild FAILED" in l for l in self.failures()), self.failures())

    def test_nothing_is_committed_after_a_failed_rebuild(self):
        self.tell("fail", "build-dashboard.py")
        rc, out = self.run_job("stats-refresh-dashboard.sh")
        self.assertEqual(rc, 1)
        self.assertIn("dashboard rebuild FAILED", out, "Refresh now shows the last line of what it prints")
        self.assertEqual([c for c in self.calls("git") if " commit" in c], [])

    def test_a_failed_fetch_still_rebuilds(self):
        self.tell("fail", "fetch -q origin main")
        self.assertEqual(self.run_job("stats-hourly.sh")[0], 0)
        self.assertEqual(len(self.ran("build-dashboard.py")), 1)

    # ---- the two daily pulls ----

    DAILY = (("stats-vscode-pull.sh", "vscode_stats.py pull", "vscode pull FAILED"),
             ("stats-fallacy-pypi-pull.sh", "fallacy_stats.py pypi", "fallacy pypi FAILED"))

    def test_daily_pulls(self):
        for script, call, marker in self.DAILY:
            with self.subTest(script=script):
                rc, out = self.run_job(script)
                self.assertEqual((rc, out, self.failures(), self.calls("notify-send")), (0, "", [], []))
                self.assertEqual(len(self.ran(call)), 1)

    def test_a_failed_daily_pull(self):
        for script, call, marker in self.DAILY:
            with self.subTest(script=script):
                self.tell("fail", call)
                rc, _ = self.run_job(script)
                self.assertEqual(rc, 3)
                line = self.failures()[-1]
                self.assertIn(f"{marker} rc=3", line)
                self.assertTrue(Path(line.rsplit(" ", 1)[1]).exists(), "it names the log")
                self.assertIn("made-up failure", self.logs())
        self.assertEqual(len(self.calls("notify-send")), 2)

    def test_a_missing_python_or_notify_send(self):
        for name in ("python3", "notify-send"):
            (self.tools / name).unlink()
        self.assertEqual(self.run_job("stats-vscode-pull.sh")[0], 127)
        self.assertIn("vscode pull FAILED rc=127", self.failures()[0])

    # ---- the lock ----

    def test_two_runs_at_once_do_not_overlap(self):
        for script, slow, n in (("stats-hourly.sh", "github_traffic.py", 2), ("stats-vscode-pull.sh", "vscode_stats.py", 2),
                                ("stats-fallacy-pypi-pull.sh", "fallacy_stats.py", 2)):
            with self.subTest(script=script):
                (self.home / "spans").unlink(missing_ok=True)
                codes, spans = self.assert_no_overlap(script, slow)
                self.assertEqual((codes, len(spans)), ([0, 0], 2 * n))

    def test_a_held_lock_ends_in_a_message(self):
        self.hold(LOCK)
        for script, marker in (("stats-hourly.sh", "hourly FAILED"), ("stats-vscode-pull.sh", "vscode pull FAILED"),
                               ("stats-fallacy-pypi-pull.sh", "fallacy pypi FAILED"), ("stats-refresh-dashboard.sh", "dashboard rebuild FAILED")):
            with self.subTest(script=script):
                rc, out = self.run_job(script)
                self.assertEqual(rc, 1)
                self.assertIn("another stats job held the lock", out)
                self.assertIn(marker, self.failures()[-1])
                self.assertIn("held the lock", self.failures()[-1])
        self.assertEqual(self.calls("python3"), [])

    def test_the_wait_for_the_lock_is_half_an_hour(self):
        for script in ("stats-hourly.sh", "stats-vscode-pull.sh", "stats-fallacy-pypi-pull.sh", "stats-refresh-dashboard.sh"):
            self.assertIn("${STATS_LOCK_WAIT:-1800}", (BIN / script).read_text(), script)

    # ---- weekly ----

    def test_the_real_claude_is_out_of_reach(self):
        """With the stand-in gone there must be no claude at all, however the script changes PATH."""
        (self.tools / "claude").unlink()
        rc, _ = self.run_job("stats-weekly-pull.sh")
        self.assertEqual(rc, 127, "something called claude was found and started")
        self.assertEqual(sorted(p.name for p in self.tools.iterdir()), sorted([*TOOLS, "python3", "git", "notify-send", "secret-tool"]))

    def test_weekly(self):
        rc, out = self.run_job("stats-weekly-pull.sh")
        self.assertEqual((rc, self.failures()), (0, []), out + self.logs())
        [claude] = self.calls("claude")
        self.assertIn("do not open, fetch or read any linkedin.com page", claude)
        order = [next(i for i, c in enumerate(self.calls()) if part in c) for part in ("claude -p", "cws_stats.py", "build-dashboard.py")]
        self.assertEqual(order, sorted(order))

    def test_weekly_goes_on_after_a_failed_step(self):
        for part, code, marker in (("claude -p", 3, "] stats pull FAILED rc=3"), ("cws_stats.py", 3, "] cws pull FAILED rc=3"),
                                   ("build-dashboard.py", 1, "] dashboard rebuild FAILED")):
            with self.subTest(part=part):
                (self.home / "calls").unlink(missing_ok=True)
                before = len(self.failures())
                self.tell("fail", part)
                rc, _ = self.run_job("stats-weekly-pull.sh")
                self.assertEqual(rc, code)
                self.assertEqual([len(self.ran(p)) for p in ("claude -p", "cws_stats.py", "build-dashboard.py")], [1, 1, 1])
                [line] = self.failures()[before:]
                self.assertIn(marker, line)

    def test_weekly_without_its_folder(self):
        """It ended there and then, with nothing in the failures log."""
        shutil.rmtree(self.home / "dev/oat-tools/stats-scraper")
        rc, _ = self.run_job("stats-weekly-pull.sh")
        self.assertEqual((rc, self.calls("claude")), (1, []))
        self.assertIn("stats pull FAILED rc=1", self.failures()[0])
        self.assertEqual(len(self.ran("build-dashboard.py")), 1)

    def test_two_weekly_runs_do_not_overlap(self):
        """The second gives up at once: the first is doing its work."""
        codes, spans = self.assert_no_overlap("stats-weekly-pull.sh", "claude -p")
        self.assertEqual((sorted(codes), len(spans)), ([0, 1], 2))

    def test_a_browser_left_open_does_not_keep_the_weekly_lock(self):
        (self.tools / "claude").write_text(f"#!{self.tools / 'bash'}\nsleep 3 &\n")
        for _ in range(2):
            self.assertEqual(self.run_job("stats-weekly-pull.sh")[0], 0)

    def test_a_held_weekly_lock_ends_in_a_message(self):
        self.hold(WEEKLY_LOCK)
        rc, out = self.run_job("stats-weekly-pull.sh")
        self.assertEqual((rc, self.calls()), (1, []))
        self.assertIn("another weekly pull is running", out)

    def test_the_weekly_pull_does_not_keep_the_hourly_job_waiting(self):
        self.hold(WEEKLY_LOCK)
        self.assertEqual(self.run_job("stats-hourly.sh")[0], 0)


if __name__ == "__main__":
    unittest.main()

"""secret-scan.sh: a leak, a clean week and a scan that didn't happen must all look different."""
import json
import os
import random
import shutil
import string
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scratch_home import ScratchHome  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "secret-scan.sh"


def made_up_token(seed):
    """Put together here, so that no scan of this repo finds it."""
    pick = random.Random(seed)
    return "ghp" + "_" + "".join(pick.choice(string.ascii_letters + string.digits) for _ in range(36))


SECRET = made_up_token(1)
MINE = "https://github.com/owencorpening/app.git"


def git_init(repo, origin=MINE):
    for args in (["init", "-q", str(repo)], ["-C", str(repo), "remote", "add", "origin", origin]):
        if origin or args[0] == "init":
            subprocess.run(["git", *args], check=True, capture_output=True, env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"})

# Behaves like gitleaks 8.21.2, colored log included. what.json says what it finds in each repo.
GITLEAKS = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
value = lambda name: args[args.index(name) + 1]
repo = os.path.basename(value("--source").rstrip("/"))
does = json.load(open(os.environ["HOME"] + "/what.json")).get(repo, "clean")
say = lambda level, text: print(f"\x1b[90m12:36PM\x1b[0m \x1b[31m{level}\x1b[0m {text}", file=sys.stderr)
secret = "REDACTED" if "--redact" in args else "SECRET-HERE"
found = [{"Secret": secret, "Match": secret, "File": "a.txt"}] if does in ("leak", "leak-unread") else []
if does == "crash":
    say("FTL", "could not start"); sys.exit(1)
if does in ("unread", "leak-unread"):
    say("ERR", "[git] fatal: unable to read cc6e8b"); say("ERR", 'failed to scan Git repository error="stderr is not empty"')
elif does == "bad-baseline":
    say("ERR", "Could not load baseline."); say("INF", "3 commits scanned.")
else:
    say("INF", "3 commits scanned.")
if does != "no-report":
    open(value("--report-path"), "w").write('[{"Sec' if does == "broken-report" else "{}" if does == "odd-report" else json.dumps(found))
say("WRN", f"leaks found: {len(found)}") if found else say("INF", "no leaks found")
'''.replace("SECRET-HERE", SECRET)


class SecretScan(ScratchHome):
    def setUp(self):
        super().setUp()
        self.stand_in("gitleaks", GITLEAKS)
        self.reports = self.home / "oat-data/secret-scan"

    def scan(self, **repos):
        for name in repos:
            git_init(self.dev / name)
        (self.home / "what.json").write_text(json.dumps(repos))
        return self.run_it(SCRIPT)

    def report(self, name):
        return self.reports / f"{name}-{date.today():%Y%m%d}.json"

    def test_all_clear(self):
        done = self.scan(a="clean", b="clean")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("all clear, 2 repo(s) checked", done.stdout)
        self.assertEqual((list(self.reports.iterdir()), self.notified()), ([], ""))

    def test_a_leak_is_named_reported_and_never_printed(self):
        done = self.scan(a="clean", b="leak")
        self.assertEqual(done.returncode, 1)
        self.assertIn("LEAK FOUND: b: 1", done.stdout)
        self.assertNotIn("all clear", done.stdout)
        self.assertIn("leak found", self.notified())
        self.assertTrue(self.report("b").exists())
        self.assertNotIn(SECRET, self.everything_written(done))
        self.assertEqual(self.report("b").stat().st_mode & 0o077, 0, "others can read the report")

    def test_a_repo_that_cannot_be_checked_is_never_all_clear(self):
        for does in ("crash", "unread", "bad-baseline", "no-report", "broken-report", "odd-report"):
            with self.subTest(does):
                self.setUp()
                done = self.scan(a=does, b="clean")
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn("COULD NOT CHECK: a", done.stderr)
                self.assertNotIn("all clear", done.stdout)
                self.assertIn("could not check 1", self.notified())

    def test_one_broken_repo_does_not_stop_the_rest(self):
        done = self.scan(a="crash", b="leak")
        self.assertEqual(done.returncode, 1)
        self.assertIn("LEAK FOUND: b", done.stdout)
        self.assertIn("COULD NOT CHECK: a", done.stderr)

    def test_a_leak_in_a_repo_only_partly_read_is_both(self):
        done = self.scan(a="leak-unread")
        self.assertEqual(done.returncode, 1)
        self.assertIn("LEAK FOUND: a", done.stdout)
        self.assertIn("COULD NOT CHECK: a", done.stderr)

    def test_an_earlier_report_does_not_stand_in_for_this_one(self):
        self.reports.mkdir(parents=True)
        self.report("a").write_text("[]")
        self.assertEqual(self.scan(a="no-report").returncode, 2)

    def test_no_gitleaks(self):
        (self.bin / "gitleaks").unlink()
        done = self.scan(a="clean")
        self.assertEqual(done.returncode, 2)
        self.assertIn("gitleaks isn't installed", done.stderr)
        self.assertIn("could not check", self.notified())

    def test_no_repos_is_not_all_clear(self):
        done = self.scan()
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("no repos of owencorpening's", done.stderr)

    def test_only_my_repos_are_scanned_and_the_rest_are_listed(self):
        others = {"theirs": "https://github.com/someone/openmessage.git", "lookalike": "https://github.com/owencorpening-x/a.git",
                  "elsewhere": "https://example.com/github.com/owencorpening/a.git", "local": None}
        for name, origin in others.items():
            git_init(self.dev / name, origin)
        (self.dev / "plain").mkdir()
        (self.dev / "worktree").mkdir()
        (self.dev / "worktree/.git").write_text("gitdir: elsewhere")
        (self.home / "what.json").write_text(json.dumps(dict.fromkeys(others, "leak")))
        git_init(self.dev / "mine")
        done = self.run_it(SCRIPT)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.assertIn("all clear, 1 repo(s) checked", done.stdout)
        skipped = [line.split()[1] for line in done.stdout.splitlines() if line.startswith("SKIPPED: ")]
        self.assertEqual(sorted(skipped), sorted([*others, "plain"]))
        self.assertEqual((list(self.reports.iterdir()), self.notified()), ([], ""))

    def test_every_way_to_write_my_address_counts(self):
        for origin in (MINE, "https://GitHub.com/OwenCorpening/app", "git@github.com:owencorpening/app.git",
                       "ssh://git@github.com/owencorpening/app.git", f"https://me:{SECRET}@github.com/owencorpening/app.git"):
            with self.subTest(origin):
                self.setUp()
                git_init(self.dev / "app", origin)
                (self.home / "what.json").write_text('{"app": "leak"}')
                self.assertIn("LEAK FOUND: app", self.run_it(SCRIPT).stdout)

    def test_a_token_in_a_skipped_address_is_not_printed(self):
        git_init(self.dev / "theirs", f"https://me:{SECRET}@github.com/someone/a.git")
        done = self.run_it(SCRIPT)
        self.assertIn("SKIPPED: theirs (origin is https://github.com/someone/a.git)", done.stdout)
        self.assertNotIn(SECRET, self.everything_written(done))

    def test_a_repo_git_cannot_read_is_not_just_skipped(self):
        (self.dev / "broken/.git").mkdir(parents=True)
        done = self.run_it(SCRIPT)
        self.assertEqual(done.returncode, 2)
        self.assertIn("COULD NOT CHECK: broken", done.stderr)

    def test_a_leak_still_counts_without_a_desktop(self):
        self.stand_in("notify-send", "#!/usr/bin/env bash\nexit 1\n")
        self.assertEqual(self.scan(a="leak").returncode, 1)
        (self.bin / "notify-send").unlink()
        self.assertEqual(self.run_it(SCRIPT).returncode, 1)


REAL = shutil.which("gitleaks")


@unittest.skipUnless(REAL, "gitleaks isn't installed")
class RealGitleaks(ScratchHome):
    """The same script with the real gitleaks, on repos made here."""

    def setUp(self):
        super().setUp()
        (self.bin / "gitleaks").symlink_to(REAL)
        self.repo = self.dev / "app"
        git_init(self.repo)

    def git(self, *args):
        me = {f"GIT_{who}_{what}": f"{who}@example.com".lower() for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
        done = subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_CONFIG_GLOBAL": "/dev/null", **me})
        return done.stdout.strip()

    def commit(self, text):
        (self.repo / "a.txt").write_text(text)
        self.git("add", ".")
        self.git("commit", "-qm", "x")

    def test_clean_then_a_secret_that_was_deleted_again(self):
        self.commit("nothing here\n")
        self.assertEqual(self.run_it(SCRIPT).returncode, 0)
        self.commit(f'token = "{SECRET}"\n')
        self.commit("gone\n")
        done = self.run_it(SCRIPT)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertNotIn(SECRET, self.everything_written(done))

    def test_a_baseline_hides_only_what_it_lists(self):
        self.commit(f'token = "{SECRET}"\n')
        self.assertEqual(self.run_it(SCRIPT).returncode, 1)
        [report] = (self.home / "oat-data/secret-scan").iterdir()
        baselines = self.dev / "oat-tools/tools/secret-scan/baselines"
        baselines.mkdir(parents=True)
        shutil.copy(report, baselines / "app.json")
        self.assertEqual(self.run_it(SCRIPT).returncode, 0)

        second = made_up_token(2)
        self.commit(f'token = "{SECRET}"\nother = "{second}"\n')
        done = self.run_it(SCRIPT)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("LEAK FOUND: app: 1 ", done.stdout)
        self.assertNotIn(second, self.everything_written(done))

        (baselines / "app.json").write_text("{oops")
        self.assertIn("COULD NOT CHECK: app", self.run_it(SCRIPT).stderr)

    def test_a_damaged_repo_is_not_clean(self):
        self.commit("one\n")
        self.commit("two\n")
        blob = self.git("rev-parse", "HEAD~1:a.txt")
        path = self.repo / ".git/objects" / blob[:2] / blob[2:]
        path.chmod(0o644)
        path.write_text("x")
        done = self.run_it(SCRIPT)
        self.assertEqual(done.returncode, 2, done.stdout)


if __name__ == "__main__":
    unittest.main()

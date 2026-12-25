"""check.sh: drift, no drift, and a project it couldn't compare must all look different."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "secret-scan/test"))
from scratch_home import ScratchHome  # noqa: E402

SCRIPT = HERE.parent / "check.sh"

# "Pulls" the files that live.json gives for this scriptId, as clasp 3 does. A string is a failure.
CLASP = r'''#!/usr/bin/env python3
import json, os, sys, time
sys.stdin.read()  # a real clasp may read it too
config = json.load(open(".clasp.json"))
live = json.load(open(os.environ["HOME"] + "/live.json"))[config["scriptId"]]
if live == "hang": time.sleep(30)
if live == "nothing": print("Pulled 0 files."); sys.exit(0)
if isinstance(live, str): print(live); sys.exit(1)
for name, text in live.items():
    path = os.path.join(config.get("rootDir") or ".", name)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "w").write(text)
'''
MANIFEST = {"appsscript.json": "{}"}


class DriftCheck(ScratchHome):
    def setUp(self):
        super().setUp()
        self.stand_in("clasp", CLASP)
        self.live = {}

    def project(self, name, here, live, **config):
        folder = self.dev / name
        folder.mkdir(parents=True)
        (folder / ".clasp.json").write_text(json.dumps({"scriptId": name, **config}))
        for file, text in here.items():
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_text(text)
        self.live[name] = live

    def check(self, *args, **env):
        (self.home / "live.json").write_text(json.dumps(self.live))
        before = self.files()
        done = self.run_it(SCRIPT, *args, **env)
        self.assertEqual(self.files(), before, "it changed a project")
        return done

    def files(self):
        return {p: p.read_text() for p in self.dev.rglob("*") if p.is_file()}

    def reports(self):
        return [p.read_text() for p in (self.home / "oat-data/apps-script-drift-check").iterdir()]

    def assert_unchecked(self, done, says):
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("COULD NOT CHECK", done.stderr)
        self.assertIn(says, done.stderr)
        self.assertNotIn("all clear", done.stdout)

    def test_all_clear(self):
        for name in ("a", "b", "c"):  # clasp mustn't swallow the list of projects
            self.project(name, {**MANIFEST, "Code.gs": "x", "Code.css": "other", "notes.py": "mine"}, {**MANIFEST, "Code.js": "x"})
        done = self.check()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("all clear, 3 project(s) checked", done.stdout)
        self.assertEqual(self.reports(), [])

    def test_drift(self):
        self.project("a", {**MANIFEST, "Code.js": "mine\n"}, {**MANIFEST, "Code.js": "theirs\n", "New.js": "n"})
        self.project("b", MANIFEST, MANIFEST)
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("drift found in 1 of 2", done.stdout)
        [report] = self.reports()
        self.assertIn("+theirs", report)
        self.assertIn("New.js: exists live, not here", report)
        self.assertNotIn("theirs", done.stdout + done.stderr)

    def test_drift_in_a_subfolder_and_under_rootDir(self):
        self.project("a", {**MANIFEST, "lib/Util.js": "mine"}, {**MANIFEST, "lib/Util.js": "theirs"})
        self.assertEqual(self.check().returncode, 1)
        self.project("b", {"src/appsscript.json": "{}", "src/Code.js": "mine"}, {**MANIFEST, "Code.js": "theirs"}, rootDir="src")
        self.assertIn("drift found in 2 of 2", self.check().stdout)

    def test_a_pull_cannot_write_outside_the_scratch_folder(self):
        target = self.dev / "a/src"
        self.project("a", {"src/appsscript.json": "{}", "src/Code.js": "mine"}, {**MANIFEST, "Code.js": "theirs"}, rootDir=str(target))
        self.check()  # which compares every project file before and after
        self.assertEqual((target / "Code.js").read_text(), "mine")

    def test_a_pull_that_fails_is_not_drift_and_not_clear(self):
        for live, says in [("Error: invalid_grant", "sign-in has expired: run clasp login"),
                           ("No credentials found.", "sign-in has expired"),
                           ("getaddrinfo ENOTFOUND script.googleapis.com", "clasp pull failed: no network"),
                           ("nothing", "brought no project"), ("hang", "clasp pull failed")]:
            with self.subTest(live):
                self.setUp()
                self.project("a", MANIFEST, live)
                self.project("b", MANIFEST, MANIFEST)
                done = self.check(CLASP_TIMEOUT="1")
                self.assert_unchecked(done, says)
                self.assertNotIn("drift found", done.stdout)

    def test_drift_and_a_failure_together(self):
        self.project("a", MANIFEST, "nothing")
        self.project("b", {**MANIFEST, "Code.js": "mine"}, {**MANIFEST, "Code.js": "theirs"})
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("COULD NOT CHECK", done.stderr)

    def test_nothing_to_look_at(self):
        self.assert_unchecked(self.check(), "no .clasp.json found")
        self.assert_unchecked(self.check(self.home / "nowhere"), "can't be read")
        (self.bin / "clasp").unlink()
        self.assert_unchecked(self.check(), "clasp isn't installed")

    def test_a_broken_project_file(self):
        self.project("a", MANIFEST, MANIFEST)
        (self.dev / "a/.clasp.json").write_text("{oops")
        self.assert_unchecked(self.check(), ".clasp.json can't be read")


if __name__ == "__main__":
    unittest.main()

"""What add-utm.py tags, and all it must leave exactly as it was."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "add-utm.py")
spec = importlib.util.spec_from_file_location("add_utm", SCRIPT)
add_utm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(add_utm)

SITE = "https://owensappliedthinking.com"
TAG = "utm_campaign=x"


class Links(unittest.TestCase):
    def check(self, cases):
        for text, wanted in cases:
            with self.subTest(text):
                once = add_utm.transform(text, "x")
                self.assertEqual(once, wanted)
                self.assertEqual(add_utm.transform(once, "x"), once, "a second run changed it")

    def test_queries_parts_and_tags_already_there(self):
        self.check([
            (f"{SITE}/a", f"{SITE}/a?{TAG}"),
            (f"{SITE}", f"{SITE}?{TAG}"),
            (f"{SITE}/a#part", f"{SITE}/a?{TAG}#part"),
            (f"{SITE}/a?b=1#part", f"{SITE}/a?b=1&{TAG}#part"),
            # The other values keep their own spelling: %20 isn't "+", and "flag" isn't "flag=".
            (f"{SITE}/a?q=a%20b&flag&u=x/y", f"{SITE}/a?q=a%20b&flag&u=x/y&{TAG}"),
            (f"{SITE}/a?utm_source=news&utm_campaign=old&z=1", f"{SITE}/a?utm_source=news&{TAG}&z=1"),
            (f"{SITE}/a?utm_campaign=old&UTM_Campaign=older", f"{SITE}/a?{TAG}"),
            (f'<a href="{SITE}/?a=1&amp;b=2">x</a>', f'<a href="{SITE}/?a=1&amp;b=2&amp;{TAG}">x</a>'),
        ])

    def test_only_the_oat_site(self):
        self.check([
            (f"https://www.owensappliedthinking.com/a", f"https://www.owensappliedthinking.com/a?{TAG}"),
            ("https://owencorpening.github.io/oat-web/a", f"https://owencorpening.github.io/oat-web/a?{TAG}"),
            ("HTTPS://OwensAppliedThinking.com/a", f"HTTPS://OwensAppliedThinking.com/a?{TAG}"),
        ])
        for url in ["https://owencorpening.github.io/oat-webinar/a", "https://notowensappliedthinking.com/a",
                    "https://owensappliedthinking.com.example.org/", "https://example.com/?q=a%20b&c#d",
                    f"https://www.linkedin.com/share?url={SITE}/a"]:
            self.check([(url, url)])

    def test_brackets_and_the_punctuation_around_a_link(self):
        self.check([
            (f"[a]({SITE}/a)", f"[a]({SITE}/a?{TAG})"),
            (f'[a]({SITE}/a "Title")', f'[a]({SITE}/a?{TAG} "Title")'),
            (f"[a]: {SITE}/a", f"[a]: {SITE}/a?{TAG}"),
            (f"<{SITE}/a>", f"<{SITE}/a?{TAG}>"),
            (f"(see {SITE}/a).", f"(see {SITE}/a?{TAG})."),
            (f"[a]({SITE}/dam_(2020)/b)", f"[a]({SITE}/dam_(2020)/b?{TAG})"),
            (f"Read {SITE}/a, now!", f"Read {SITE}/a?{TAG}, now!"),
            (f"**{SITE}/a** _{SITE}/b_", f"**{SITE}/a?{TAG}** _{SITE}/b?{TAG}_"),
            (f"“{SITE}/a”…", f"“{SITE}/a?{TAG}”…"),
            (f"| {SITE}/a|b |", f"| {SITE}/a?{TAG}|b |"),
            (f"{SITE}/a—and more", f"{SITE}/a?{TAG}—and more"),
        ])

    def test_odd_addresses(self):
        self.check([
            (f"{SITE}/caf%C3%A9/été/~x;y@z", f"{SITE}/caf%C3%A9/été/~x;y@z?{TAG}"),
            # This one stopped the whole run with an error.
            (f"http://[draft {SITE}/a", f"http://[draft {SITE}/a?{TAG}"),
        ])

    def test_what_a_reader_cannot_click_stays_as_it_was(self):
        for text in [f"`{SITE}/a`", f"``x ` {SITE}/a``", f"```\n{SITE}/a\n\n{SITE}/b\n```", f"~~~sh\ncurl {SITE}/a\n~~~",
                     f"> ```\n> {SITE}/a\n> ```", f"<pre>\n{SITE}/a\n</pre>", f"<code>{SITE}/a</code>",
                     f"![Chart]({SITE}/a.png)", f'<img src="{SITE}/a.png" alt="x">',
                     "mailto:a@b.org", f"[mail](mailto:a@b.org?subject=Hi&body={SITE}/a)"]:
            self.check([(text, text)])
        self.check([
            (f"```\n{SITE}/a\n```\n{SITE}/b", f"```\n{SITE}/a\n```\n{SITE}/b?{TAG}"),
            (f"```a``` {SITE}/b", f"```a``` {SITE}/b?{TAG}"),
            (f"a ` stray tick\n\n{SITE}/a and ` one more", f"a ` stray tick\n\n{SITE}/a?{TAG} and ` one more"),
            (f"[![Chart]({SITE}/a.png)]({SITE}/a)", f"[![Chart]({SITE}/a.png)]({SITE}/a?{TAG})"),
        ])

    def test_everything_but_the_link_stays_the_same(self):
        around = "---\ntitle: “Ünïcode” 👩‍🚀\n---\n\n\tTabs,  two spaces  \n&amp; <b>x</b> \\* 1 < 2\r\nutm_campaign=linkedin\n\n\n"
        self.assertEqual(add_utm.transform(around + f"{SITE}/a\n" + around, "x"), around + f"{SITE}/a?{TAG}\n" + around)


class Commands(unittest.TestCase):
    """The README's commands, run as written, in a folder of their own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name

    def write(self, name, data):
        with open(os.path.join(self.dir, name), "wb") as f:
            f.write(data)

    def read(self, name):
        with open(os.path.join(self.dir, name), "rb") as f:
            return f.read()

    def run_it(self, *args, data=b""):
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=self.dir, input=data, capture_output=True)

    def test_the_readme_commands(self):
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            commands = [line.split("   #")[0].strip() for line in f if line.startswith("python3 add-utm.py")]
        self.assertEqual(len(commands), 3)
        for name in ("post.md", "caption.md"):
            self.write(name, f"{SITE}/a\r\n".encode())
        os.symlink(SCRIPT, os.path.join(self.dir, "add-utm.py"))
        for command in commands:
            done = subprocess.run(["sh", "-c", command.replace("python3", f'"{sys.executable}"')], cwd=self.dir, capture_output=True)
            self.assertEqual((done.returncode, done.stderr), (0, b""), command)
        for name, channel in [("post.linkedin.md", "linkedin"), ("post.substack.md", "substack"), ("caption.md", "buffer")]:
            # Windows line endings and all.
            self.assertEqual(self.read(name), f"{SITE}/a?utm_campaign={channel}\r\n".encode())
        self.assertEqual(self.read("post.md"), f"{SITE}/a\r\n".encode())

    def test_a_file_that_cannot_be_read_stops_the_run_before_any_is_changed(self):
        self.write("good.md", f"{SITE}/a".encode())
        self.write("latin.md", b"caf\xe9")
        for bad in ("missing.md", "latin.md"):
            done = self.run_it("x", "-i", "good.md", bad)
            self.assertEqual(done.returncode, 1)
            self.assertIn(b"Nothing was changed", done.stderr)
            self.assertNotIn(b"Traceback", done.stderr)
            self.assertEqual(self.read("good.md"), f"{SITE}/a".encode())

    def test_an_unknown_channel_warns_and_still_tags(self):
        done = self.run_it("My Channel", data=f"{SITE}/a".encode())
        self.assertIn(b"not an approved channel", done.stderr)
        self.assertEqual(done.stdout, f"{SITE}/a?utm_campaign=my%20channel".encode())


if __name__ == "__main__":
    unittest.main()

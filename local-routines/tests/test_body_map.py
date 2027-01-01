import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import body_map as bm  # noqa: E402

INVENTORY = """# Products
| Product | What |
|---|---|
| [Pump](https://github.com/owencorpening/pump) | pumps, like `valve` |

## Not products
| `lyrics` | x |
"""


def run(d, *args, day="2026-01-05"):
    when = f"{day}T12:00:00+0000"
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                   capture_output=True, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(d),
                                             "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})


def repo(dev, folder, files, owner="owencorpening", name=None, tags=()):
    d = dev / folder
    d.mkdir()
    run(d, "init", "-q", "-b", "main")
    run(d, "remote", "add", "origin", f"https://github.com/{owner}/{name or folder}.git")
    for path, text in files.items():
        (d / path).parent.mkdir(parents=True, exist_ok=True)
        (d / path).write_text(text)
    run(d, "add", "-A")
    run(d, "commit", "-q", "-m", "x")
    run(d, "update-ref", "refs/remotes/origin/main", "HEAD")
    for t in tags:
        run(d, "tag", t)
    return d


class Reading(unittest.TestCase):
    def test_title(self):
        for body, want in (("text\n\n# The *big* `pump` #\n", "The big pump"), ("Pumps\n=====\n", "Pumps"),
                           ('<h1 align="center">\n Pumps &amp; co</h1>', "Pumps & co"), ("## Only a second level\n", ""),
                           (bm.readable("<!-- # no -->\n```sh\n# no\n```\n# Yes"), "Yes")):
            self.assertEqual(bm.heading(body), want)

    def test_front_matter(self):
        data, body = bm.front_matter('---\ntitle: "A: b"\nslug: x\n---\n# T\n')
        self.assertEqual((data, body), ({"title": "A: b", "slug": "x"}, "# T\n"))
        self.assertEqual(bm.front_matter("---\nno end\n")[0], {})

    def test_summary_is_the_first_plain_sentence(self):
        body = ("# T\n\n<!-- TODO: my voice -->\n\n![a picture of pumps in a row](x.png)\n\nTODO: write the opening line here\n\n"
                "**Status:** a draft that nobody has read yet\n\n| a | b |\n|---|---|\n\n- a list item that comes before it\n\n"
                "Dr. Smith said the *pumps* were [old](https://x.example). Then they failed.\n")
        self.assertEqual(bm.summarize(bm.readable(body), "T"), "Dr. Smith said the pumps were old.")

    def test_summary_falls_back_to_a_quote_then_a_list(self):
        self.assertEqual(bm.summarize("- one item in a list\n- two\n\n> What the whole piece says."), "What the whole piece says.")
        self.assertEqual(bm.summarize("- one item in a list\n- two"), "one item in a list")
        self.assertEqual(bm.summarize("# Only a title here now\n"), "")

    def test_a_labelled_paragraph_loses_its_label(self):
        said = "The water problem here is a pipe problem, and it has been one since the day the first pump was installed."
        self.assertEqual(bm.summarize(f"**Core idea:** {said}\n\n- one item in a list"), said)

    def test_a_file_pasted_as_code_is_read(self):
        body = bm.readable("```markdown\n# Pumps\n\nThey move the water uphill.\n```\n")
        self.assertEqual((bm.heading(body), bm.summarize(body)), ("Pumps", "They move the water uphill."))

    def test_stock_lines_and_bare_links_are_no_summary(self):
        self.assertEqual(bm.summarize("*Exploring the hidden logic and overlooked systems.*\n\nhttps://a.example/one-two-three-four\n\n"
                                      "Half the water never arrives."), "Half the water never arrives.")

    def test_long_summary_is_cut_at_a_word(self):
        got = bm.summarize("word " * 60)
        self.assertLessEqual(len(got), bm.SUMMARY_MAX + 1)
        self.assertTrue(got.endswith("word…"))

    def test_skipped_files(self):
        for p in ("node_modules/a/README.md", "x/third_party/a.md", "generated/a.md", "LICENSE.md", "a.txt"):
            self.assertFalse(bm.wanted(p), p)
        for p in ("README.md", "docs/a.MD", "docs/license-notes-explained/a.md"):
            self.assertTrue(bm.wanted(p), p)


class Scan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dev = dev = Path(cls.tmp.name) / "dev"
        dev.mkdir()
        article = "---\ntitle: {0}\nslug: {1}\nseries: {2}\ntext_status: {3}\n---\nThe pipes were older than the town.\n"
        cls.content = repo(dev, "oat-content", {
            "site/series.json": json.dumps([{"id": "water", "name": "Water"}]),
            "published/water-series/one.md": article.format("One", "one", "water", "published"),
            "published/water-series/one-as-live.md": "# One\n",
            "published/water-series/one-carousel.md": "---\nmarp: true\n---\n# One\n",
            "drafts/water-series/two.md": article.format("Two", "two", "water", "published"),
            "drafts/standalone/sop-is-good.md": "# SOPs\n",
            "drafts/old/three.md": "# Three\n",
            "linkedin-published/post.md": article.format("Post", "post", "standalone", "published"),
            "corrections/one.md": "# Fixes\n", "sop-publish.md": "# How\n",
        }, tags=["pub/water/one/2026-01-02", "pub/standalone/post/2026-01-02.1", "pub/water/two/someday"])
        repo(dev, "oat-standards", {"product-inventory.md": INVENTORY, "sops/actions/sop-a.md": "# A\n", "queue/done/1.md": "# Job\n"})
        repo(dev, "my-pump", {"README.md": "# 💧 Pump <b>&</b> co\n", "docs/a b.md": "nothing\n", "CLAUDE.md": "x"}, name="pump")
        repo(dev, "lyrics", {"notes.md": "<script>alert(1)</script>\n# A <script>\n"})
        repo(dev, "zz-second", {"SECOND.md": "# no\n"}, name="lyrics")
        repo(dev, "theirs", {"THEIRS.md": "# no\n"}, owner="someone")
        run(cls.content, "worktree", "add", "-q", str(dev / "tree"), "-b", "side")
        (dev / "link").symlink_to(cls.content)
        (cls.content / "drafts/water-series/new.md").write_text("# New\n")
        run(dev / "lyrics", "commit", "-q", "--allow-empty", "-m", "later", day="2026-02-02")
        cls.sections, cls.repos = bm.scan(dev)
        cls.rows = {f'{r["repo"]}/{r["path"]}': r for _, gs in cls.sections for _, g in gs for r in g}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_only_my_repos_once_each(self):
        self.assertEqual({r["repo"] for r in self.rows.values()}, {"oat-content", "oat-standards", "pump", "lyrics"})
        self.assertEqual(self.repos, 4)
        self.assertNotIn("lyrics/SECOND.md", self.rows)

    def test_group_and_kind(self):
        for path, want in {
            "oat-content/published/water-series/one.md": ("Series", "Water", "published"),
            "oat-content/published/water-series/one-as-live.md": ("Series", "Water", "other"),
            "oat-content/published/water-series/one-carousel.md": ("Series", "Water", "other"),
            "oat-content/drafts/water-series/two.md": ("Series", "Water", "draft"),
            "oat-content/drafts/standalone/sop-is-good.md": ("Series", "Vectors", "draft"),
            "oat-content/drafts/old/three.md": ("Series", "old", "draft"),
            "oat-content/linkedin-published/post.md": ("Series", "Vectors", "published"),
            "oat-content/corrections/one.md": ("Other", "oat-content", "other"),
            "oat-content/sop-publish.md": ("Other", "oat-content", "sop"),
            "oat-standards/sops/actions/sop-a.md": ("Standards", "oat-standards", "sop"),
            "oat-standards/queue/done/1.md": ("Other", "oat-standards: queue jobs", "other"),
            "pump/README.md": ("Products", "Pump & co", "readme"),
            "pump/docs/a b.md": ("Products", "Pump & co", "product"),
            "pump/CLAUDE.md": ("Products", "Pump & co", "other"),
            "lyrics/notes.md": ("Other", "lyrics", "other"),
        }.items():
            r = self.rows[path]
            self.assertEqual((r["section"], r["group"], r["kind"]), want, path)

    def test_dates_links_and_fallback_title(self):
        r = self.rows["pump/docs/a b.md"]
        self.assertEqual((r["title"], r["titled"], r["changed"]), ("a b", False, "2026-01-05"))
        self.assertEqual(r["url"], "https://github.com/owencorpening/pump/blob/main/docs/a%20b.md")
        self.assertEqual(self.rows["oat-content/drafts/water-series/new.md"]["url"], "", "not committed yet")

    def test_newest_first(self):
        days = [r["changed"] for r in dict(dict(self.sections)["Series"])["Water"]]
        self.assertEqual(days, sorted(days, reverse=True))
        self.assertGreater(len(set(days)), 1)

    def test_page(self):
        page = bm.page(self.sections, 1_800_000_000)
        self.assertEqual(page.count("<li data-k="), len(self.rows))
        self.assertEqual(page.count("<script>"), 1, "titles are escaped")
        self.assertIn("not on GitHub yet", page)
        for link in ('href="/"', 'href="/hn-desk/"'):
            self.assertIn(link, page)

    def test_main_writes_and_keeps_the_last_page_when_nothing_is_found(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out, empty = Path(tmp) / "map", Path(tmp) / "empty"
            empty.mkdir()
            with mock.patch.object(bm, "OUT", out), mock.patch.object(bm, "DEV", self.dev):
                bm.main()
                saved = (out / "index.html").read_text()
                data = json.loads((out / "map.json").read_text())
                self.assertEqual(len(data["files"]), len(self.rows))
                self.assertIn(str(self.dev / "my-pump/docs/a b.md"), data["no_title"])
                with mock.patch.object(bm, "DEV", empty), self.assertRaises(SystemExit):
                    bm.main()
            self.assertEqual((out / "index.html").read_text(), saved)


if __name__ == "__main__":
    unittest.main()

import json
import sys
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import news_desk as nd  # noqa: E402

NOW = 1_800_000_000
H = 3600
LINKEDIN = "Pipes fail at the joints.\n\n" + " ".join(["word"] * 90)


def date(hours):
    return format_datetime(datetime.fromtimestamp(NOW - hours * H, timezone.utc))


def item(n, hours=1, link=None, extra=""):
    return (f"<item><title>Story {n}</title><link>{link or f'https://news.example/{n}'}</link><description>&lt;p&gt;About {n}&lt;/p&gt;"
            f"</description><pubDate>{date(hours)}</pubDate>{extra}</item>")


def rss(*items):
    return ('<?xml version="1.0"?><rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
            + "".join(items) + "</channel></rss>").encode()


def story(id, posted=0, **k):
    return {"id": str(id), "title": f"Story {id}", "url": f"https://news.example/{id}", "summary": "", "text": "",
            "source": "S", "posted": NOW - posted * H, **k}


def drafted(**k):
    p = {**story(1), "fit": 80, "angle": "You know pipes.", "x": "Pipes fail at joints.", "linkedin": LINKEDIN, "article": None, **k}
    return nd.checked(p)


class Feeds(unittest.TestCase):
    def test_rss(self):
        full = "<content:encoded>&lt;p&gt;All of it&lt;/p&gt;</content:encoded>"
        got = nd.read_feed("S", rss(item(1, 5), item(2, 1, extra=full), item(3, 73), item(4, 1, "javascript:alert(1)")), NOW)
        self.assertEqual([(s["title"], s["summary"], s["text"]) for s in got], [("Story 2", "About 2", "All of it"), ("Story 1", "About 1", "")])
        self.assertEqual(len(nd.read_feed("S", rss(*(item(i) for i in range(20))), NOW)), nd.PER_FEED)

    def test_atom(self):
        at = datetime.fromtimestamp(NOW - H, timezone.utc).isoformat()
        feed = (f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title><link rel="self" href="https://x.example/self"/>'
                f'<link href="https://x.example/a"/><published>{at}</published><summary>s</summary></entry></feed>').encode()
        self.assertEqual([(s["url"], s["posted"]) for s in nd.read_feed("S", feed, NOW)], [("https://x.example/a", NOW - H)])

    def test_entities_are_refused(self):
        with self.assertRaises(ValueError):
            nd.read_feed("S", b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', NOW)

    def test_merge_drops_repeats_and_drafted_stories(self):
        a = [story(1), story(2)]
        b = [story(3, title="STORY 1!"), story(2), story(4)]
        self.assertEqual([(s["id"], s["title"]) for s in nd.merge([a, b], {"https://news.example/4"})], [("1", "Story 1"), ("2", "Story 2")])

    def test_only_good_hn_threads(self):
        t = {"id": "7", "title": "T", "url": "", "posted": NOW, "fit": 50}
        self.assertEqual([s["url"] for s in nd.from_hn([t, {**t, "fit": 49}])], ["https://news.ycombinator.com/item?id=7"])

    def test_articles_from_a_series_page(self):
        page = '<nav><a href="../">x</a></nav><li><div><a href="part-01/">Part I &amp; more</a><p>Part 1 · About it</p></div></li>'
        self.assertEqual(nd.read_articles(page, "water"), [{"title": "Part I & more", "about": "Part 1 · About it",
                                                          "url": "https://owensappliedthinking.com/writing/water/part-01/"}])


class Choosing(unittest.TestCase):
    def fits(self, *fits):
        return [s["fit"] for s in nd.choose([story(i) for i in range(len(fits))],
                                            {"stories": [{"id": i, "fit": f} for i, f in enumerate(fits)]})]

    def test_two_or_three(self):
        self.assertEqual(self.fits(10, 90, 60, 70, 80), [90, 80, 70])
        self.assertEqual(self.fits(49, 40, 30), [49, 40], "a third needs a good fit")
        self.assertEqual(self.fits(0, 200), [100])

    def test_useless_answer(self):
        with self.assertRaises(ValueError):
            nd.choose([story(1)], {"stories": [{"id": "9", "fit": 5}, {"id": "1", "fit": "high"}, 3]})


class Rules(unittest.TestCase):
    def test_x(self):
        for text, wrong in [("a" * 270, None), ("a" * 271, "characters"), ("See https://a.example", "link"), ("See example.com", "link"),
                            ("Pipes #water", "hashtag"), ("Pipes — old", "em dash"), ("Pipes – old", "em dash"), ("2001–2008", None),
                            ("Texas gas is cheap", "gas"), ("Texas natural gas and gasoline", None), ("", "no draft"),
                            ("USGS says so", "USGS"), ("USGS (United States Geological Survey) says so. USGS again", None),
                            ("optical character recognition (OCR) reads", "put OCR first"), ("AI is here", "AI"), ("The U.S. and TxDOT", "TxDOT"),
                            ("MicroStation drew it", None), ("PVCs (polyvinyl chlorides) crack", None)]:
            got = "; ".join(nd.problems("x", text))
            self.assertIn(wrong, got, text) if wrong else self.assertEqual(got, "", text)

    def test_linkedin(self):
        self.assertEqual(nd.problems("linkedin", LINKEDIN), [])
        self.assertIn("words", nd.problems("linkedin", "Short.\n\nToo short.")[0])
        self.assertIn("opening line", nd.problems("linkedin", " ".join(["word"] * 100))[0])


class Run(unittest.TestCase):
    def run_news(self, answers, down=()):
        prompts = []

        def fetch(url, tries=()):
            if url in down:
                raise OSError("no route")
            return rss(item(1), item(2)) if url == "https://feed.example/a" else rss(item(3))

        def ask(step, count, prompt):
            prompts.append((step, prompt))
            return json.dumps({"stories": answers[step]})
        arts = [{"id": "a1", "title": "Mine", "about": "", "url": "https://owensappliedthinking.com/writing/water/mine/"}]
        with mock.patch.multiple(nd, fetch=fetch, articles=lambda: arts, print=lambda *a: None, create=True,
                                 FEEDS={"A": "https://feed.example/a", "B": "https://feed.example/b"}):
            return *nd.run("me", [], [], NOW, ask), prompts

    SCORES = [{"id": "1", "fit": 90}, {"id": "2", "fit": 70}, {"id": "3", "fit": 5}]
    GOOD = {"angle": "You know.", "x": "Pipes fail.", "linkedin": LINKEDIN, "article": None}

    def test_drafts_and_reply_link(self):
        picks, down, prompts = self.run_news({"news scores": self.SCORES, "news drafts": [
            {"id": "1", **self.GOOD, "article": "a1"}, {"id": "2", **self.GOOD, "article": "a99"}]})
        self.assertEqual([p["article"] and p["article"]["title"] for p in picks], ["Mine", None], "only articles we listed")
        self.assertEqual((down, [s for s, _ in prompts]), ([], ["news scores", "news drafts"]), "no rewrite needed")

    def test_a_bad_draft_is_rewritten_once_and_then_flagged(self):
        picks, _, prompts = self.run_news({"news scores": self.SCORES, "news drafts": [
            {"id": "1", **self.GOOD, "x": "Pipes — old #water"}, {"id": "2", **self.GOOD}],
            "news rewrite": [{"id": "1", "x": "Pipes, old #water", "linkedin": "worse"}, {"id": "2", "x": "changed"}]})
        self.assertEqual(picks[0]["x"], "Pipes, old #water")
        self.assertEqual(picks[0]["problems"], {"x": ["has a hashtag"], "linkedin": []})
        self.assertEqual((picks[0]["linkedin"], picks[1]["x"]), (LINKEDIN, "Pipes fail."), "a good draft is never replaced")
        self.assertIn("has a hashtag", prompts[2][1])
        self.assertIn("Fix before posting: has a hashtag.", nd.section(picks, [], [], "", NOW))

    def test_dead_feeds(self):
        answers = {"news scores": [{"id": "1", "fit": 90}], "news drafts": [{"id": "1", **self.GOOD}]}
        self.assertEqual(self.run_news(answers, ["https://feed.example/a"])[1], ["A"])
        with self.assertRaisesRegex(RuntimeError, "no news feed answered"):
            self.run_news(answers, ["https://feed.example/a", "https://feed.example/b"])


class Page(unittest.TestCase):
    def test_section(self):
        art = {"title": "Mine", "url": "https://owensappliedthinking.com/writing/water/mine/"}
        out = nd.section([drafted(title="<script>x</script>", x='Say "hi" & go', article=art)], [drafted()], ["A"], "", NOW)
        self.assertNotIn("<script", out)
        self.assertIn('data-copy="Say &quot;hi&quot; &amp; go"', out)
        self.assertIn("13 of 270 characters", out)
        for tag in ("x", "linkedin"):
            self.assertIn(f'data-copy="{art["url"]}?utm_campaign={tag}"', out)
        self.assertIn("none of your articles fits", out)
        self.assertIn("Earlier drafts, last 72 hours (1)", out)
        self.assertIn("No answer from: A.", out)
        self.assertNotIn("data-id", out, "hn_desk.js would treat it as an HN thread")

    def test_age(self):
        self.assertEqual([nd.age(NOW - h * H, NOW) for h in (0, 1, 47, 48)], ["under an hour old", "1 hour old", "47 hours old", "2 days old"])


if __name__ == "__main__":
    unittest.main()

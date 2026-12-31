import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import desk_state  # noqa: E402
import hn_desk as hn  # noqa: E402

NOW = 1_800_000_000
H = 3600


def hit(id, points=50, age=5, **k):
    return {"objectID": str(id), "title": f"Story {id}", "url": "https://www.example.com/a", "points": points,
            "num_comments": 3, "created_at_i": NOW - age * H, "_tags": ["story"], **k}


def story(id, fit=60, age=5):
    return {"id": str(id), "title": f"Story {id}", "url": "", "points": 50, "comments": 3, "posted": NOW - age * H,
            "matched": [], "fit": fit, "why": "Because.", "angles": ["What did you see?"]}


class Filtering(unittest.TestCase):
    def test_points_age_and_kind(self):
        front = [hit(1), hit(2, points=15), hit(3, points=16), hit(4, age=36), hit(5, age=37), hit(6, title=None),
                 hit(7, _tags=["job"]), hit("8&x"), {"objectID": "9", "title": "no points", "created_at_i": NOW}]
        self.assertEqual([t["id"] for t in hn.candidates(front, {}, NOW)], ["1", "4", "3"])

    def test_merges_searches_and_puts_matches_first(self):
        got = hn.candidates([hit(1, 900), hit(2)], {"water": [hit(2), hit(3, 20)], "aquifer": [hit(3, 20)]}, NOW)
        self.assertEqual([(t["id"], t["matched"]) for t in got], [("2", ["water"]), ("3", ["water", "aquifer"]), ("1", [])])

    def test_commented_threads_are_left_out_before_the_cap(self):
        hits = [hit(i, points=1000 - i) for i in range(100)]
        got = [t["id"] for t in hn.candidates(hits, {"water": [hit(0)]}, NOW, {"0", "1"})]
        self.assertEqual(got, [str(i) for i in range(2, 2 + hn.MAX_CANDIDATES)])

    def test_candidate_cap(self):
        self.assertEqual(len(hn.candidates([hit(i) for i in range(100)], {}, NOW)), hn.MAX_CANDIDATES)

    def test_interests_and_urls(self):
        self.assertEqual(hn.read_interests("water\n\n# note\n VS Code \n"), ["water", "VS Code"])
        urls = hn.search_urls(["VS Code"], NOW)
        self.assertEqual(len(urls), 2)
        self.assertIn("query=%22VS+Code%22", urls[1])
        self.assertIn("points%3E15%2Ccreated_at_i%3E" + str(NOW - 36 * H), urls[1])

    def test_comment_excerpts(self):
        item = {"children": [{"text": "<p>It&#x27;s   <i>fine</i>"}, {"text": None}, {"text": "x" * 999}]}
        self.assertEqual(hn.excerpts(item), ["It's fine", "x" * hn.COMMENT_CHARS])


class Answer(unittest.TestCase):
    def setUp(self):
        self.cands = hn.candidates([hit(1), hit(2)], {}, NOW)

    def test_only_questions_get_through(self):
        scored, pick = hn.clean({"stories": [
            {"id": 1, "fit": 140, "why": "Fits.", "angles": ["I worked on this for years.", "What broke first?", 7]},
            {"id": "2", "fit": "high"}, {"id": "99", "fit": 90}, "junk"],
            "pick": {"id": "1", "covered": "Costs.", "gap": "Say that pumps fail."}}, self.cands)
        self.assertEqual([(t["id"], t["fit"], t["angles"]) for t in scored], [("1", 100, ["What broke first?"])])
        self.assertEqual((pick["covered"], pick["gap"]), ("Costs.", ""))

    def test_unknown_pick(self):
        self.assertIsNone(hn.clean({"stories": [{"id": "1", "fit": 5}], "pick": {"id": "3"}}, self.cands)[1])
        self.assertIsNone(hn.clean({"stories": [{"id": "1", "fit": 5}], "pick": None}, self.cands)[1])

    def test_answer_with_words_around_the_json(self):
        self.assertEqual(hn.parse_answer('Here:\n```json\n{"a": {"b": 1}}\n```'), {"a": {"b": 1}})
        with self.assertRaises(ValueError):
            hn.parse_answer("sorry")


class Page(unittest.TestCase):
    def test_queue_size_and_order(self):
        many = [story(i, fit=90) for i in range(30)]
        self.assertEqual(len(hn.shown(many, many[0])), 14)
        self.assertNotIn("0", [t["id"] for t in hn.shown(many, many[0])], "the pick isn't listed twice")
        self.assertEqual(len(hn.shown([story(i, fit=10) for i in range(30)], None)), 8)
        got = hn.shown([story(1, 81, age=9), story(2, 88, age=20), story(3, 81, age=1), story(4, 95, age=30)], None)
        self.assertEqual([t["id"] for t in got], ["4", "2", "3", "1"], "best fit first, newest first on a tie")

    def test_history_keeps_72_hours(self):
        old = [{**story(1), "scored": NOW - 71 * H, "first_seen": 5}, {**story(2), "scored": NOW - 73 * H},
               {**story(3), "scored": NOW - H, "first_seen": 7}]
        got = {t["id"]: t for t in hn.merge_history(old, [story(3, 99)], NOW)}
        self.assertEqual(sorted(got), ["1", "3"])
        self.assertEqual((got["3"]["fit"], got["3"]["first_seen"], got["3"]["scored"]), (99, 7, NOW))

    def test_page_escapes_titles_and_links_to_hn(self):
        bad = {**story(1), "title": "<script>x</script>", "covered": "Costs.", "gap": "What about pumps?"}
        out = hn.page(bad, [story(2)], [], NOW, 2)
        self.assertEqual(out.count("<script"), 1, "only our own file")
        self.assertIn('<script src="/hn-desk/desk.js">', out)
        self.assertIn('href="https://news.ycombinator.com/item?id=1"', out)
        self.assertLess(out.index("item?id=1"), out.index("item?id=2"))
        self.assertIn("What about pumps?", out)

    def test_every_thread_has_notes_and_a_button(self):
        pick = {**story(1), "covered": "", "gap": ""}
        old = [story(3), story(4, fit=10), story(5, fit=10), story(6)]
        out = hn.page(pick, [story(2)], old, NOW, 2, commented={"6"}, noted={"5"})
        for id in "1235":
            self.assertEqual(out.count(f'data-id="{id}"'), 1, id)
        self.assertNotIn("Story 4", out, "poor fit, no note")
        self.assertNotIn("Story 6", out, "commented")
        self.assertEqual((out.count("<textarea"), out.count('class="act"')), (4, 4))

    def test_prompt_forbids_comment_text(self):
        self.assertIn("NEVER write comment text", hn.SYSTEM)
        self.assertIn('{"stories"', hn.TASK.format(profile="p", fit="f", stories="[]"))


class Run(unittest.TestCase):
    """main() with the network and Claude replaced."""
    def run_main(self, during=lambda out: None, news=lambda *a: ([], [])):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "profile.md").write_text("me")
            (out / "hn-interests.txt").write_text("water")
            for id, note in (("1", "SECRET NOTE"), ("2", "")):
                desk_state.change(out / "mine.json", "note", {"id": id, "note": note})
            desk_state.change(out / "mine.json", "commented", {"id": "1", "commented": True})
            prompts = []

            def ask(prompt, system, cwd):
                prompts.append(prompt)
                during(out)
                return json.dumps({"stories": [{"id": i, "fit": 80, "why": "", "angles": []} for i in "23"],
                                   "pick": {"id": "2"}}), {"input": 1, "output": 1, "model": "m"}
            now = time.time()
            hits = [{**hit(i), "created_at_i": int(now - H)} for i in (1, 2, 3)]
            with mock.patch.multiple(hn, CONFIG=out, OUT=out, ask_claude=ask,
                                     get=lambda url, tries=(): {"hits": hits, "children": []}), \
                    mock.patch.object(hn.news_desk, "run", news), \
                    contextlib.redirect_stdout(io.StringIO()):
                hn.main()
            return prompts[0], (out / "index.html").read_text()

    def test_commented_thread_is_not_sent_or_shown(self):
        prompt, page = self.run_main()
        self.assertNotIn("Story 1", prompt)
        self.assertIn("Story 2", prompt)
        self.assertNotIn("SECRET NOTE", prompt)
        self.assertNotIn("Story 1", page)
        self.assertIn("Start here", page)

    def test_commented_while_the_run_was_going(self):
        _, page = self.run_main(lambda out: desk_state.change(out / "mine.json", "commented", {"id": "2", "commented": True}))
        self.assertNotIn("Story 2", page)
        self.assertIn("Story 3", page)

    def test_news_trouble_leaves_the_hn_part_and_fails_the_run(self):
        pages = []

        def broken(*a):
            raise RuntimeError("no news feed <answered>")
        real = hn.write
        with mock.patch.object(hn, "write", lambda path, text: (pages.append(text), real(path, text))), \
                self.assertRaisesRegex(SystemExit, "without news picks"):
            self.run_main(news=broken)
        self.assertIn("Start here", pages[-1])
        self.assertIn("no news feed &lt;answered&gt;", pages[-1])


if __name__ == "__main__":
    unittest.main()

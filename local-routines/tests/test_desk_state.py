import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import desk_state as ds  # noqa: E402


class DeskState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = Path(self.tmp.name) / "mine.json"

    def tearDown(self):
        self.tmp.cleanup()

    def do(self, action, today="2026-12-24", **body):
        return ds.change(self.f, action, body, today)

    def test_note_and_commented_are_independent(self):
        self.do("note", id="1", title="Pumps", note="My words")
        self.do("commented", id="1", commented=True)
        s = self.do("commented", "2026-12-25", id="1", commented=True)
        self.assertEqual(s["threads"]["1"], {"title": "Pumps", "note": "My words", "commented": "2026-12-24"})
        self.assertEqual((ds.commented(s), ds.noted(s)), ({"1"}, {"1"}))
        s = self.do("commented", id="1", commented=False)
        self.assertEqual((ds.commented(s), ds.noted(s)), (set(), {"1"}))
        self.assertEqual(self.do("note", id="1", note="  ")["threads"], {}, "nothing left to keep")
        self.assertEqual(ds.load(self.f), {"threads": {}, "karma": []})

    def test_karma_is_one_number_a_day(self):
        self.do("karma", "2026-12-24", karma=10)
        self.do("karma", "2026-12-23", karma=8)
        self.assertEqual(self.do("karma", "2026-12-24", karma=11)["karma"], [["2026-12-23", 8], ["2026-12-24", 11]])

    def test_bad_input_changes_nothing(self):
        for action, body in [("note", {"id": 1, "note": "x"}), ("note", {"id": "1", "note": "x" * (ds.NOTE_MAX + 1)}),
                             ("commented", {"id": "1", "commented": "yes"}), ("karma", {"karma": True}), ("karma", {"karma": 1.5})]:
            with self.assertRaises(TypeError):
                self.do(action, **body)
        self.assertFalse(self.f.exists())


if __name__ == "__main__":
    unittest.main()

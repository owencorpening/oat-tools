"""credential-lifecycle-check.py: the dates around their edges, and a ledger it can't read."""
import importlib.util
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from scratch_home import ScratchHome  # noqa: E402

SCRIPT = HERE.parent / "credential-lifecycle-check.py"
spec = importlib.util.spec_from_file_location("lifecycle", SCRIPT)
lifecycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lifecycle)

TODAY = date(2027, 3, 1)


def flags(expiry="none", policy="N/A", rotated="2027-02-01", issued="2026-01-01", today=TODAY):
    return lifecycle.check_row({"name": "x", "expiry": expiry, "rotation_policy": policy,
                                "last_rotated": rotated, "issued": issued}, today)


class Dates(unittest.TestCase):
    def test_expiry(self):
        for expiry, wanted in [
            ("2027-02-28", "EXPIRED 1d ago"), ("2027-03-01", "expiring in 0d"), ("2027-03-02", "expiring in 1d"),
            ("2027-03-15", "expiring in 14d"), ("2027-03-16", None), ("2028-03-01", None),
            ("none", None), ("**None** — never expires", None), ("N/A — retired", None),
            ("1999-12-31", "EXPIRED"), ("9999-12-31", None),
            ("Real, renewed every 7 days on a rolling basis", None),
        ]:
            with self.subTest(expiry):
                found = flags(expiry)
                self.assertEqual(bool(found), wanted is not None, found)
                self.assertTrue(wanted is None or wanted in found[0], found)

    def test_an_expiry_it_cannot_read_is_said(self):
        for expiry in ("", "unknown", "2027-02-30", "2027-13-01", "03/05/2027", "March 5", "nonexistent"):
            with self.subTest(expiry):
                self.assertIn("can't read the Expiry date", " ".join(flags(expiry)))

    def test_across_the_end_of_a_month(self):
        self.assertIn("expiring in 1d", flags("2027-03-01", today=date(2027, 2, 28))[0])
        self.assertIn("expiring in 1d", flags("2028-02-29", today=date(2028, 2, 28), rotated="2028-02-01")[0])
        self.assertIn("EXPIRED 1d ago", flags("2027-01-31", today=date(2027, 2, 1), rotated="2027-01-01")[0])
        self.assertIn("(29d since", flags(policy="28 days", rotated="2027-01-31")[0])

    def test_rotation(self):
        day = lambda ago: (TODAY - timedelta(days=ago)).isoformat()
        self.assertEqual(flags(policy="90 days", rotated=day(90)), [])
        self.assertIn("rotation overdue (91d", flags(policy="**90 days** (default)", rotated=day(91))[0])
        self.assertEqual(flags(policy="90 days", rotated=day(0)), [])
        self.assertIn("in the future", flags(policy="90 days", rotated=day(-1))[0])
        self.assertEqual(flags(policy="N/A — an identifier", rotated=day(900)), [])
        self.assertIn("can't read the Rotation policy", flags(policy="every quarter")[0])

    def test_no_last_rotated_date(self):
        found = flags(policy="60 days", rotated="unknown")
        self.assertIn("no Last rotated date", found[0])
        self.assertIn("since issued", found[1])
        self.assertIn("no Last rotated date", flags(policy="60 days", rotated="2027-02-31", issued="?")[0])
        self.assertEqual(flags(policy="60 days", rotated="n/a"), [])
        self.assertEqual(flags(policy="90 days", rotated="2027-02-16 (= issued, deliberately not rotated)"), [])


HEAD = "# Inventory\n\n| Name | Provider | Location | Issued | Expiry | Rotation policy | Last rotated |\n"
GOOD = f"| key | Shop | `~/x` | 2026-01-01 | none | 90 days | {date.today().isoformat()} |\n"


class Ledger(ScratchHome):
    def check(self, text):
        path = self.dev / "oat-standards/credentials-inventory.md"
        path.parent.mkdir(exist_ok=True)
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return self.run_it(SCRIPT)

    def test_all_clear_says_how_many(self):
        for rule in ("|------|---|---|---|---|---|---|\n", "| --- | --- | --- | --- | --- | --- | --- |\n", "|:-|-|-|-|-|-|-:|\n"):
            done = self.check(HEAD + rule + GOOD + GOOD.replace("Shop", "A \\| B") + "\nMore text\n")
            self.assertEqual((done.returncode, done.stderr), (0, ""), rule)
            self.assertIn("all clear, 2 checked", done.stdout)
        self.assertEqual(self.notified(), "")

    def test_something_flagged(self):
        done = self.check(HEAD + "|------|-|-|-|-|-|-|\n" + GOOD + GOOD.replace("| key", "| old").replace("none", "2020-01-31"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("old: EXPIRED", done.stdout)
        self.assertNotIn("key:", done.stdout)
        self.assertIn("1 flagged", self.notified())

    def test_a_ledger_it_cannot_read_is_not_all_clear(self):
        rule = "|------|-|-|-|-|-|-|\n"
        for what, text in [("missing", None), ("empty", ""), ("no table", "# Inventory\n"), ("no rows", HEAD + rule),
                           ("a short row", HEAD + rule + GOOD + "| lost | Shop | 2020-01-01 |\n"),
                           ("a loose pipe", HEAD + rule + GOOD.replace("Shop", "A | B"))]:
            with self.subTest(what):
                done = self.check(text)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("COULD NOT CHECK", done.stderr)
                self.assertNotIn("Traceback", done.stderr)
                self.assertIn("could not check", self.notified())

    def test_no_desktop_notifications(self):
        (self.bin / "notify-send").unlink()
        done = self.check(HEAD + "|------|-|-|-|-|-|-|\n" + GOOD.replace("none", "2020-01-31"))
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()

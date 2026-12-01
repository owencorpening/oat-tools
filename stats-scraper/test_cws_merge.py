#!/usr/bin/env python3
"""Tests for how cws_stats.py keeps the Chrome Web Store numbers: each pull
merges into one file per kind, and the old per-pull files are folded in once.

Run: python3 -m unittest test_cws_merge (in stats-scraper/).
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cws_stats  # noqa: E402

DAILY = ["date", "installs", "users"]
COUNTRY = ["date", "country", "installs"]


def write(path, fields, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_a_pull_replaces_its_days_and_keeps_older_ones(self):
        path = self.dir / "daily.csv"
        cws_stats.merge_csv(path, DAILY, [
            {"date": "2026-11-23", "installs": "18", "users": "0"},
            {"date": "2026-11-24", "installs": "27", "users": "0"},
        ])
        # The next pull no longer returns 11-23, revises 11-24 and adds 11-25.
        total = cws_stats.merge_csv(path, DAILY, [
            {"date": "2026-11-24", "installs": "28", "users": "1"},
            {"date": "2026-11-25", "installs": "30", "users": "2"},
        ])
        self.assertEqual(total, 3)
        self.assertEqual([(r["date"], r["installs"]) for r in read(path)],
                         [("2026-11-23", "18"), ("2026-11-24", "28"), ("2026-11-25", "30")])

    def test_rows_split_by_country_are_kept_apart(self):
        path = self.dir / "country.csv"
        cws_stats.merge_csv(path, COUNTRY, [
            {"date": "2026-11-24", "country": "US", "installs": "5"},
            {"date": "2026-11-24", "country": "DE", "installs": "2"},
        ])
        cws_stats.merge_csv(path, COUNTRY, [{"date": "2026-11-24", "country": "US", "installs": "6"}])
        self.assertEqual([(r["country"], r["installs"]) for r in read(path)], [("DE", "2"), ("US", "6")])

    def test_old_dated_files_fold_in_newest_last_and_are_removed(self):
        write(self.dir / "cws-2026-11-25-daily.csv", DAILY, [{"date": "2026-11-24", "installs": "27", "users": "0"}])
        write(self.dir / "cws-2026-11-26-daily.csv", DAILY, [
            {"date": "2026-11-24", "installs": "28", "users": "0"},
            {"date": "2026-11-25", "installs": "30", "users": "1"},
        ])
        write(self.dir / "cws-2026-11-26-country.csv", COUNTRY, [{"date": "2026-11-25", "country": "US", "installs": "3"}])
        self.assertEqual(cws_stats.migrate_dated(self.dir), 3)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["country.csv", "daily.csv", "pulled.json"])
        self.assertEqual([(r["date"], r["installs"]) for r in read(self.dir / "daily.csv")],
                         [("2026-11-24", "28"), ("2026-11-25", "30")])
        self.assertEqual(json.loads((self.dir / "pulled.json").read_text()), {"pulled": "2026-11-26"})
        self.assertEqual(cws_stats.migrate_dated(self.dir), 0)  # nothing left to fold


if __name__ == "__main__":
    unittest.main()

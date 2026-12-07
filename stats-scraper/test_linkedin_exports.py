#!/usr/bin/env python3
"""linkedin_exports.py: reading LinkedIn's analytics exports, picking them up
from Downloads, the stale-export alert, and the rows the dashboard gets.

Fixtures (testdata/, made-up numbers and post IDs):
  linkedin-content-export.xlsx  creator analytics "Content" export, range
                                Nov 9 - Dec 6 2026: DISCOVERY, ENGAGEMENT
                                (28 days), TOP POSTS (two side-by-side
                                tables, 4 posts, one published before the
                                range), FOLLOWERS
  linkedin-post-export.xlsx     one post's analytics export (label/value rows)
  ad-budget.xlsx                a "Date / Impressions" sheet that isn't LinkedIn

The real files' layouts weren't available when these were made; the parser
looks for header labels anywhere rather than at fixed cells, and these
fixtures follow the layout LinkedIn documents and users describe.

Run: python3 -m unittest test_linkedin_exports (in stats-scraper/).
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import linkedin_exports as lx  # noqa: E402

TD = HERE / "testdata"
CONTENT = TD / "linkedin-content-export.xlsx"
POST = TD / "linkedin-post-export.xlsx"
OTHER = TD / "ad-budget.xlsx"
NEW_POST = "activity:7535402680320012345"      # published 2026-12-06
OLD_POST = "activity:7379560798617612345"      # 2025-10-02, before the range
D = dt.date


def inline_xlsx(path, rows):
    """A minimal .xlsx with inline-string cells (no sharedStrings part)."""
    def cell(r, c, v):
        ref = chr(65 + c) + str(r + 1)
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    body = "".join(f'<row r="{r + 1}">' + "".join(cell(r, c, v) for c, v in enumerate(row) if v is not None)
                   + "</row>" for r, row in enumerate(rows))
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {m} {rns}><sheets><sheet name="PERFORMANCE" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {m}><sheetData>{body}</sheetData></worksheet>")


class Parse(unittest.TestCase):
    def test_content_export(self):
        e = lx.parse_export(CONTENT, D(2026, 12, 7))
        self.assertEqual(e["kind"], "content")
        self.assertEqual((e["rangeStart"], e["captured"]), (D(2026, 11, 9), D(2026, 12, 6)))
        self.assertEqual(len(e["daily"]), 28)
        self.assertEqual(e["daily"]["2026-11-09"], 20)       # dates stored as Excel serials
        self.assertEqual(e["daily"]["2026-12-06"], 20 + 3 * 27)
        by = {p["key"]: p for p in e["posts"]}
        self.assertEqual(len(by), 3, "the post from before the range is left out")
        self.assertNotIn(OLD_POST, by)
        self.assertEqual(e["partial"], 1)
        # impressions and engagements come from two tables, matched by URL
        self.assertEqual((by[NEW_POST]["impressions"], by[NEW_POST]["engagements"]), (360, 4))
        self.assertEqual(by[NEW_POST]["published"], D(2026, 12, 6))

    def test_post_export(self):
        e = lx.parse_export(POST, D(2026, 12, 6))
        self.assertEqual(e["kind"], "post")
        self.assertEqual(e["captured"], D(2026, 12, 6), "a post export is as of the day it was downloaded")
        (p,) = e["posts"]
        self.assertEqual(p["key"], NEW_POST)
        self.assertEqual((p["impressions"], p["comments"], p["reactions"]), (412, 2, 3))
        self.assertEqual(p["published"], D(2026, 12, 6))     # "Dec 6, 2026"

    def test_inline_strings_and_value_below_label(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "PostAnalytics_x.xlsx"
            inline_xlsx(f, [["Post URL", "https://www.linkedin.com/feed/update/urn:li:activity:7535402680320012345/"],
                            ["Impressions", "Members reached"], [1234, 900], ["Comments", "5"]])
            e = lx.parse_export(f, D(2026, 12, 7))
            self.assertEqual((e["posts"][0]["impressions"], e["posts"][0]["comments"]), (1234, 5))

    def test_csv_content_export(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "Content_2026-11-30_2026-12-06_x.csv"
            f.write_text("Post URL,Post publish date,Impressions\n"
                         "https://www.linkedin.com/feed/update/urn:li:activity:7535402680320012345,2026-12-06,\"1,050\"\n")
            e = lx.parse_export(f, D(2026, 12, 7))
            self.assertEqual((e["kind"], e["captured"], e["posts"][0]["impressions"]), ("content", D(2026, 12, 6), 1050))

    def test_other_spreadsheets_are_not_exports(self):
        with self.assertRaises(lx.NotAnExport):
            lx.parse_export(OTHER, D(2026, 12, 7))
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "notes.xlsx"
            f.write_bytes(b"not a zip")
            with self.assertRaises(lx.NotAnExport):
                lx.parse_export(f, D(2026, 12, 7))

    def test_post_key(self):
        self.assertEqual(lx.post_key("https://www.linkedin.com/analytics/post-summary/urn:li:activity:7535402680320012345/"), NEW_POST)
        self.assertEqual(lx.post_key("https://www.linkedin.com/posts/owen_x-activity-7535402680320012345-AbCd"), NEW_POST)
        self.assertEqual(lx.canonical_url(NEW_POST),
                         "https://www.linkedin.com/feed/update/urn:li:activity:7535402680320012345/")


class Tmp(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        root = Path(self._t.name)
        self.dl, self.dir, self.log = root / "Downloads", root / "linkedin", root / "failures.log"
        self.dl.mkdir()
        p = mock.patch.object(lx, "FAILURES_LOG", self.log)
        p.start(); self.addCleanup(p.stop)
        n = mock.patch.object(lx.subprocess, "run")      # notify-send must never really run
        self.notify = n.start(); self.addCleanup(n.stop)

    def drop(self, src, name, mtime=None):
        dest = self.dl / name
        shutil.copy(src, dest)
        if mtime:
            os.utime(dest, (mtime, mtime))
        return dest


class Import(Tmp):
    def test_moves_exports_and_leaves_everything_else(self):
        self.drop(CONTENT, "Content_2026-11-09_2026-12-06_Someone.xlsx")
        self.drop(POST, "PostAnalytics_Someone_7535402680320012345.xlsx")
        self.drop(OTHER, "ad-budget.xlsx")
        (self.dl / "linkedin-notes.csv").write_text("a,b\n1,2\n")
        lines = lx.import_downloads(self.dl, self.dir)
        self.assertEqual(len(lines), 2, lines)
        self.assertEqual(sorted(p.name for p in self.dl.iterdir()), ["ad-budget.xlsx", "linkedin-notes.csv"])
        man = json.loads((self.dir / lx.MANIFEST).read_text())
        self.assertEqual(set(man), {"Content_2026-11-09_2026-12-06_Someone.xlsx",
                                    "PostAnalytics_Someone_7535402680320012345.xlsx"})
        exports, bad = lx.load_exports(self.dir)
        self.assertEqual(sorted(e["kind"] for e in exports), ["content", "post"])
        self.assertEqual(bad, [])

    def test_second_download_of_the_same_file_is_removed(self):
        self.drop(CONTENT, "Content_a.xlsx")
        lx.import_downloads(self.dl, self.dir)
        self.drop(CONTENT, "Content_a (1).xlsx")
        lines = lx.import_downloads(self.dl, self.dir)
        self.assertIn("copy of Content_a.xlsx", lines[0])
        self.assertEqual(list(self.dl.iterdir()), [])
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["Content_a.xlsx", lx.MANIFEST])

    def test_same_name_different_file_gets_a_suffix(self):
        self.drop(CONTENT, "export.xlsx")
        lx.import_downloads(self.dl, self.dir)
        self.drop(POST, "export.xlsx")
        lx.import_downloads(self.dl, self.dir)
        self.assertTrue((self.dir / "export.xlsx").exists() and (self.dir / "export-2.xlsx").exists())

    def test_download_day_is_kept(self):
        t = dt.datetime(2026, 12, 2, 15, 0, tzinfo=lx.TZ).timestamp()
        self.drop(POST, "PostAnalytics_x.xlsx", mtime=t)
        lx.import_downloads(self.dl, self.dir, now=t + 3600)
        os.utime(self.dir / "PostAnalytics_x.xlsx", None)   # e.g. a fresh checkout
        (e,), _ = lx.load_exports(self.dir)
        self.assertEqual(e["captured"], D(2026, 12, 2))

    def test_old_file_with_an_unrelated_name_isnt_opened(self):
        old = time.time() - 60 * 86400
        self.drop(POST, "q3-report.xlsx", mtime=old)
        self.assertEqual(lx.import_downloads(self.dl, self.dir), [])
        self.assertTrue((self.dl / "q3-report.xlsx").exists())


class Stale(Tmp):
    def status(self, today):
        return lx.update_status(self.dir, today=today)

    def test_no_exports_never_alerts(self):
        self.dir.mkdir()
        self.assertEqual(self.status(D(2026, 12, 20))["state"], "none")
        self.assertFalse(self.log.exists())

    def test_alerts_once_on_going_stale(self):
        self.drop(CONTENT, "Content_x.xlsx")
        lx.import_downloads(self.dl, self.dir)                   # data through Dec 6
        self.assertEqual(self.status(D(2026, 12, 13))["state"], "ok")   # 7 days: still ok
        st = self.status(D(2026, 12, 14))
        self.assertEqual((st["state"], st["since"]), ("stale", "2026-12-14"))
        self.status(D(2026, 12, 15))
        self.assertEqual(self.status(D(2026, 12, 16))["since"], "2026-12-14")
        self.assertEqual(self.log.read_text().count("linkedin export STALE"), 1, "one alert, not one per run")
        self.assertEqual(self.notify.call_count, 1)
        self.assertNotIn("stats pull FAILED", self.log.read_text())

    def test_new_export_clears_it_and_a_later_lapse_alerts_again(self):
        self.drop(CONTENT, "Content_x.xlsx")
        lx.import_downloads(self.dl, self.dir)
        self.status(D(2026, 12, 6)); self.status(D(2026, 12, 20))
        self.drop(POST, "PostAnalytics_y.xlsx",
                  mtime=dt.datetime(2026, 12, 21, 9, tzinfo=lx.TZ).timestamp())
        lx.import_downloads(self.dl, self.dir, now=dt.datetime(2026, 12, 21, 10, tzinfo=lx.TZ).timestamp())
        self.assertEqual(self.status(D(2026, 12, 21))["state"], "ok")
        self.status(D(2027, 1, 5))
        self.assertEqual(self.notify.call_count, 2)


class Rows(unittest.TestCase):
    def test_snapshot_rows(self):
        c = lx.parse_export(CONTENT, D(2026, 12, 7)); c["downloaded"] = D(2026, 12, 7)
        p = lx.parse_export(POST, D(2026, 12, 6)); p["downloaded"] = D(2026, 12, 6)
        rows = lx.snapshot_rows([c, p], {NEW_POST: "I built a tool"})
        by = {(r["URL"], r["Captured At"]): r for r in rows}
        new = by[(lx.canonical_url(NEW_POST), "2026-12-06")]
        self.assertEqual((new["Views"], new["Source"], new["Title"], new["Comments"]),
                         ("412", "post", "I built a tool", "2"), "the post's own export wins the day")
        self.assertEqual(len(rows), 3)
        titled = [r["Title"] for r in rows if r["URL"] != lx.canonical_url(NEW_POST)]
        self.assertTrue(all(t.startswith("Post of 2026-11-") for t in titled), titled)

    def test_publish_date_from_the_id_when_missing(self):
        e = {"kind": "post", "captured": D(2026, 12, 8), "file": "x", "daily": {},
             "posts": [{"key": NEW_POST, "url": "", "published": None, "impressions": 5}]}
        (r,) = lx.snapshot_rows([e])
        self.assertEqual(r["Date"], "2026-12-06")

    def test_daily_coverage_stops_at_a_gap(self):
        def ex(a, b):
            days = {(a + dt.timedelta(days=i)).isoformat(): 1 for i in range((b - a).days + 1)}
            return {"daily": days, "rangeStart": a, "captured": b}
        self.assertEqual(lx.daily_coverage([ex(D(2026, 11, 1), D(2026, 11, 7)), ex(D(2026, 11, 20), D(2026, 12, 6))]),
                         (D(2026, 11, 20), D(2026, 12, 6)))
        self.assertEqual(lx.daily_coverage([ex(D(2026, 11, 1), D(2026, 11, 20)), ex(D(2026, 11, 21), D(2026, 12, 6))]),
                         (D(2026, 11, 1), D(2026, 12, 6)))
        self.assertIsNone(lx.daily_coverage([]))


class ShareUrls(unittest.TestCase):
    """LinkedIn's real content export names posts by /posts/ URLs that carry
    the share (or ugcPost) ID, not the activity ID the scraped rows used."""
    MS = 1796433353000                                  # 2026-12-06, Central
    ACT = f"activity:{(MS << 22) | 12345}"
    SHARE_ID = ((MS + 600) << 22) | 99                  # made 0.6 s later
    URL = f"https://www.linkedin.com/posts/someone_i-built-a-small-tool-share-{SHARE_ID}-AbCd"

    def test_post_key_and_title_from_a_posts_url(self):
        self.assertEqual(lx.post_key(self.URL), f"share:{self.SHARE_ID}")
        self.assertEqual(lx.post_key("https://www.linkedin.com/posts/someone_one-year-ugcPost-7454628919145549824-yw7p"),
                         "ugcPost:7454628919145549824")
        self.assertEqual(lx.slug_title(self.URL), "I built a small tool…")
        self.assertEqual(lx.canonical_url(f"share:{self.SHARE_ID}", self.URL), self.URL, "keeps LinkedIn's own link")

    def test_share_key_is_tied_to_the_activity_made_at_the_same_moment(self):
        far = f"share:{((self.MS + 10 * 60_000) << 22)}"   # ten minutes later: another post
        alias = lx.unify_keys([self.ACT, f"share:{self.SHARE_ID}", far])
        self.assertEqual(alias, {f"share:{self.SHARE_ID}": self.ACT})

    def test_rows_take_the_scraped_url_and_title(self):
        e = {"kind": "content", "captured": D(2026, 12, 7), "file": "x", "daily": {},
             "posts": [{"key": f"share:{self.SHARE_ID}", "url": self.URL,
                        "published": D(2026, 12, 6), "impressions": 370, "engagements": 2}]}
        alias = lx.unify_keys([self.ACT, f"share:{self.SHARE_ID}"])
        (r,) = lx.snapshot_rows([e], {self.ACT: "Scraped title"}, alias)
        self.assertEqual((r["URL"], r["Title"]), (lx.canonical_url(self.ACT), "Scraped title"))
        (r,) = lx.snapshot_rows([e])                      # no scraped match: the slug's words
        self.assertEqual((r["URL"], r["Title"]), (self.URL, "I built a small tool…"))


if __name__ == "__main__":
    unittest.main()

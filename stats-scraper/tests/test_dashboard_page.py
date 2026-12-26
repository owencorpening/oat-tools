#!/usr/bin/env python3
"""The dashboard page's scripts must parse.

Builds dashboard.html with bin/build-dashboard.py from fixture data into a
temp dir, then checks every inline <script>: JavaScript with `node --check`,
the baked-in data (type="application/json") with json.loads. A syntax error
anywhere in the page's script blanks every panel, not just the broken one
(PR #51: an apostrophe in a single-quoted footer string).

Hermetic: HOME points at the temp dir, so every path the builder reads or
writes under ~ (stats CSVs, failures.log, the Project cache) lands there,
OAT_DASHBOARD_OUT puts the page there, and gh runs without a token (it fails
and the Work panel falls back to an empty list). Needs node on PATH.

Run: python3 -m unittest tests.test_dashboard_page (in stats-scraper/), or
python3 -m unittest discover (all tests).
"""
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # stats-scraper/
sys.path.insert(0, str(ROOT))
import vscode_stats as vs  # noqa: E402
import fallacy_stats as fs  # noqa: E402

BUILDER = ROOT / "bin" / "build-dashboard.py"
TESTDATA = ROOT / "testdata"
EVIL_REF = "</script><script>alert(1)</script>"
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S | re.I)


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def make_fixtures(home):
    """Enough data that the GitHub, Chrome Web Store and Cheatsheets panels
    render with numbers, not as empty cards."""
    stats = home / "oat-data" / "stats"
    # Cheatsheets: rows built from the saved store answers test_vscode_stats uses.
    mp = vs.parse_marketplace(json.loads((TESTDATA / "vscode-marketplace.json").read_text()))
    ov = vs.parse_openvsx(json.loads((TESTDATA / "vscode-openvsx.json").read_text()))
    t = dt.datetime(2026, 12, 3, 10, 15, tzinfo=dt.timezone.utc)
    vdir = stats / "vscode"
    for days_back in (7, 1, 0):
        vs.append_row(vdir, vs.make_row(mp, ov, t - dt.timedelta(days=days_back)))
    vs.write_status(vdir, True, "2026-12-03T10:15:00Z")
    # GitHub traffic and the Chrome Web Store: a few days each.
    days = [(dt.date(2026, 11, 20) + dt.timedelta(days=i)).isoformat() for i in range(14)]
    write_csv(stats / "github-traffic-daily.csv", ["date", "repo", "views", "unique_visitors", "clones"],
              [{"date": d, "repo": "oat-tools", "views": i, "unique_visitors": 1, "clones": 2}
               for i, d in enumerate(days)]
              # riffkit had visitors in the Nov 30 week but has no weekly row for it.
              + [{"date": "2026-12-01", "repo": "riffkit", "views": 2, "unique_visitors": 2, "clones": 0}])
    # GitHub's per=week buckets: Nov 16's is cut short (the window starts
    # mid-week), Nov 23's is whole, Nov 30's is the running week.
    write_csv(stats / "github-traffic-weekly.csv", ["week", "repo", "views", "uniques", "full"],
              [{"week": "2026-11-16", "repo": "oat-tools", "views": 3, "uniques": 2, "full": 0},
               {"week": "2026-11-23", "repo": "oat-tools", "views": 20, "uniques": 5, "full": 1},
               {"week": "2026-11-23", "repo": "riffkit", "views": 6, "uniques": 4, "full": 1},
               {"week": "2026-11-30", "repo": "oat-tools", "views": 9, "uniques": 3, "full": 1},
               # A whole row for one quiet repo doesn't make Nov 16 exact (oat-tools' is cut short).
               {"week": "2026-11-16", "repo": "cheatsheets", "views": 0, "uniques": 0, "full": 1}])
    # 14-day totals: an older snapshot, then the newest (the one ranked).
    write_csv(stats / "github-traffic-totals.csv", ["captured_on", "repo", "views", "uniques", "clones", "unique_cloners"],
              [{"captured_on": "2026-12-01", "repo": "Draftsman", "views": 500, "uniques": 99, "clones": 0, "unique_cloners": 0},
               {"captured_on": "2026-12-03", "repo": "oat-tools", "views": 50, "uniques": 6, "clones": 400, "unique_cloners": 30},
               {"captured_on": "2026-12-03", "repo": "riffkit", "views": 10, "uniques": 9, "clones": 1, "unique_cloners": 1},
               {"captured_on": "2026-12-03", "repo": "Draftsman", "views": 0, "uniques": 0, "clones": 7, "unique_cloners": 2}])
    ref = lambda day, repo, name, count, uniques: {"captured_on": day, "repo": repo, "referrer": name,
                                                   "count": count, "uniques": uniques}
    write_csv(stats / "github-traffic-referrers.csv", ["captured_on", "repo", "referrer", "count", "uniques"],
              [ref("2026-12-01", "oat-tools", "old.example", 99, 99),
               ref("2026-12-03", "oat-tools", "Google", 10, 4), ref("2026-12-03", "riffkit", "Google", 3, 2),
               ref("2026-12-03", "riffkit", "news.ycombinator.com", 8, 5), ref("2026-12-03", "oat-tools", "github.com", 20, 1),
               ref("2026-12-03", "riffkit", "reddit.com", 1, 1), ref("2026-12-03", "riffkit", "bing.com", 1, 1),
               ref("2026-12-03", "riffkit", "duckduckgo.com", 1, 1)])
    cws = ["installs", "uninstalls", "users", "users_7d", "impressions", "page_views"]
    write_csv(stats / "cws" / "daily.csv", ["date"] + cws,
              [{"date": d, **{m: i for m in cws}} for i, d in enumerate(days)])
    write_csv(stats / "cws" / "country.csv", ["date", "country", "installs", "uninstalls", "users", "users_7d"],
              [{"date": d, "country": "US", "installs": 1, "uninstalls": 0, "users": 1, "users_7d": 1}
               for d in days])
    (stats / "cws" / "pulled.json").write_text(json.dumps({"pulled": days[-1]}))
    # Fallacy Detector: one good Worker pull from the saved answer, then a
    # failed /stats (the panel shows "unreachable since"), and a PyPI pull
    # where pypistats had no data yet.
    fdir = stats / "fallacy"
    w = fs.parse_worker(json.loads((TESTDATA / "fallacy-worker-stats.json").read_text()))
    fs.append_row(fdir / "worker.csv", fs.WORKER_FIELDS, {"timestamp_utc": "2026-12-04T01:17:22Z", **w})
    fs.write_status(fdir / "worker-status.json", "ok", "2026-12-04T01:17:22Z")
    fs.write_status(fdir / "worker-status.json", "error", "2026-12-04T02:05:00Z", "HTTP 503 after 3 tries")
    fs.append_row(fdir / "pypi.csv", fs.PYPI_FIELDS, {"timestamp_utc": "2026-12-04T10:20:00Z", "last_day": "",
                                                       "last_week": "", "last_month": "", "version": "0.1.4"})


# The OAT site export: pageviews per Central day from Nov 24 (the first full
# day after the reset) to Dec 5, and an export that ran Dec 5 at 13:19
# Central, so Dec 5 is only partly covered.
SITE_DAYS = {"2026-11-24": 3, "2026-11-25": 5, "2026-11-30": 2, "2026-12-03": 4,
             "2026-12-04": 6, "2026-12-05": 1}


LI_POST = "https://www.linkedin.com/feed/update/urn:li:activity:7535402680320012345/"
LI_COLS = ["Platform", "Title", "Date", "Audience", "Views", "Comments", "Engagement Rate", "Free Subs",
           "Paid Subs", "Estimated Value", "Open Rate", "URL", "Captured At"]


def make_linkedin_fixtures(home):
    """One scraped LinkedIn row from before the switch (history, and the post's
    title), then the two made-up exports: a content export through Dec 6 and
    a post export downloaded Dec 6."""
    stats = home / "oat-data" / "stats"
    other = "https://www.linkedin.com/feed/update/urn:li:activity:7533228353126412345/"
    write_csv(stats / "stats-log.csv", LI_COLS,
              [{"Platform": "LinkedIn", "Title": "Lake post", "Date": "2026-11-30", "Views": 1000,
                "URL": other, "Captured At": "2026-12-01"},
               # the Dec 4 capture missed the lake post: it must not read as 0
               {"Platform": "LinkedIn", "Title": "Old post", "Date": "2026-11-17", "Views": 90,
                "URL": "https://www.linkedin.com/feed/update/urn:li:activity:7528517310873612345/",
                "Captured At": "2026-12-04"},
               {"Platform": "LinkedIn", "Title": "Water Manifesto", "Date": "2026-12-06", "Views": 300,
                "Comments": 1, "URL": LI_POST + "?utm_source=share", "Captured At": "2026-12-06"}])
    li = stats / "linkedin"
    li.mkdir(parents=True, exist_ok=True)
    shutil.copy(TESTDATA / "linkedin-content-export.xlsx", li / "Content_2026-11-09_2026-12-06_Someone.xlsx")
    shutil.copy(TESTDATA / "linkedin-post-export.xlsx", li / "PostAnalytics_Someone_7535402680320012345.xlsx")
    (li / "imported.json").write_text(json.dumps(
        {"PostAnalytics_Someone_7535402680320012345.xlsx": {"downloaded": "2026-12-06"}}))


def make_site_fixtures(home):
    rows = []
    for d, n in SITE_DAYS.items():
        for i in range(n):  # noon Central = 18:00 UTC (CST), on that Central day
            rows.append({"Date": f"{d}T18:{i:02d}:00Z", "Bot": "0", "Referrer": "", "Path": "/",
                         "FirstVisit": "1" if i == 0 else "0"})
    # A view at 23:30 Central on Dec 4 is 05:30 UTC on Dec 5: it belongs to Dec 4.
    rows.append({"Date": "2026-12-05T05:30:00Z", "Bot": "0", "Referrer": "", "Path": "/tools", "FirstVisit": "0"})
    # Top pages over the last 7 complete days (Nov 28 to Dec 4): Dec 4's last
    # 4 views are a titled page (the day totals stay the same).
    cng = [r for r in rows if r["Date"].startswith("2026-12-04")][-4:]
    for r in cng:
        r.update(Path="/writing/cng/", Title="CNG series")
    data = home / "dev" / "oat-analytics" / "data"
    write_csv(data / "pageviews.csv", ["Date", "Bot", "Referrer", "Path", "Title", "FirstVisit"], rows)
    (data / "state.json").write_text(json.dumps({"last_run": "2026-12-05T19:19:00Z"}))
    (home / "oat-data" / "stats" / "goatcounter-recent.json").write_text(json.dumps(
        {"fetched": "2026-12-06T22:09:00Z", "status": "ok",
         "days": [{"day": "2026-12-05", "visitors": 2}, {"day": "2026-12-06", "visitors": 6}],
         "hourly": [0] * 24, "total": 8}))
    (home / "oat-data" / "stats" / "kit.json").write_text(json.dumps(
        {"fetched": "2026-12-10T01:53:10Z", "status": "ok", "confirmed": 1, "unconfirmed": 1,
         "form": {"id": 10310461, "total": 2},
         "daily": [{"day": "2026-12-08", "n": 0}, {"day": "2026-12-09", "n": 1}]}))
    # Site comments: a good count of 2, then a failed pull (the tile's red ✗).
    (home / "oat-data" / "stats" / "comments.json").write_text(json.dumps(
        {"pending": 2, "countedAt": "2026-12-22T15:00:00Z", "fetched": "2026-12-22T16:00:00Z", "status": "error",
         "error": "the comments Worker answered 503", "errorAt": "2026-12-22T16:00:00Z",
         "failingSince": "2026-12-22T16:00:00Z"}))
    # Stripe: never had a key, so the Money tile must show the red ✗.
    (home / "oat-data" / "stats" / "stripe.json").write_text(json.dumps(
        {"fetched": "2026-12-10T15:00:00Z", "status": "no-key", "noKeySince": "2026-12-10T15:00:00Z"}))
    # Ghost Tracker: one good pull of the stats endpoint, opens and Apple
    # fetches apart (ghost-tracker src/Stats.js shape).
    gt_days = [(dt.date(2026, 11, 11) + dt.timedelta(days=i)).isoformat() for i in range(30)]
    gt_daily = [{"day": d, "emails": 0, "opens": 0, "apple": 0, "unlabelled": 0} for d in gt_days]
    gt_daily[-1].update(emails=2, opens=2, apple=1)
    gt_daily[-2].update(emails=1, opens=1)
    b = lambda **k: {"emails": 0, "opens": 0, "apple": 0, "unlabelled": 0, "loads": 0, "senders": 0, **k}
    (home / "oat-data" / "stats" / "ghost-tracker.json").write_text(json.dumps(
        {"fetched": "2026-12-10T15:00:00Z", "status": "ok", "tz": "America/Chicago", "today": "2026-12-10",
         "users": {"total": 3, "alertsOn": 2, "paying": 1, "newLast7": 1, "newLast30": 2, "activeLast7": 2, "activeLast30": 2},
         "week": b(emails=3, opens=3, apple=1, loads=4, senders=2, **{"from": "2026-12-04"}),
         "prevWeek": b(**{"from": "2026-11-27"}), "last30": b(emails=3, opens=3, apple=1, loads=4, senders=2, **{"from": "2026-11-11"}),
         "allTime": b(emails=5, opens=4, apple=1, unlabelled=1, loads=6, senders=3),
         "loadersLast30": {"apple": 1, "google-proxy": 1, "microsoft": 1, "other": 1, "unlabelled": 0},
         "firstEventDay": "2026-10-01", "lastEventDay": "2026-12-10", "daily": gt_daily}))
    # Buy Me a Coffee: the Worker's ledger, read once.
    (home / "oat-data" / "stats" / "bmc.json").write_text(json.dumps(
        {"fetched": "2026-12-10T15:00:00Z", "status": "ok", "currency": "USD", "trackingSince": "2026-12-10",
         "allTime": {"supporters": 1, "amount": 500, "payments": 1},
         "week": {"supporters": 1, "amount": 500, "payments": 1, "from": "2026-12-04"},
         "prevWeek": {"amount": 0, "payments": 0}, "members": 0,
         "events": {"live": 1, "test": 1, "lastLive": "2026-12-10T14:00:00Z", "lastTest": "2026-12-10T13:00:00Z"}}))
    # GitHub traffic: the last run failed after a good one.
    (home / "oat-data" / "stats" / "github-traffic-status.json").write_text(json.dumps(
        {"ok": False, "at": "2026-12-10T16:00:00Z", "error": "1 repo failed", "lastGood": "2026-12-10T15:00:00Z"}))
    # Open issues: the last pull failed after a good one.
    (home / "oat-data" / "stats" / "github-issues.json").write_text(json.dumps(
        {"status": "error", "fetched": "2026-12-10T15:00:00Z", "error": "HTTP 502", "errorAt": "2026-12-10T16:00:00Z",
         "issues": 7, "needsOwen": 4, "runner": 2, "other": 1, "prs": 1,
         "repos": [{"repo": "riffkit", "issues": 7, "needsOwen": 4, "runner": 2, "other": 1, "prs": 0},
                   {"repo": "oat-tools", "issues": 0, "needsOwen": 0, "runner": 0, "other": 0, "prs": 1}]}))
    # A Chrome Web Store failure logged after its last pull day.
    logs = home / ".local" / "state" / "stats-scraper" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "failures.log").write_text("[2099-01-01T04:01:00-06:00] cws pull FAILED rc=1 - x.log\n")
    # Referrers, with a name that tries to close the data <script> early.
    refs = [{"name": "old.reddit.com", "count": 5}, {"name": "news.ycombinator.com", "count": 3},
            {"name": "com.linkedin.android", "count": 2}, {"name": EVIL_REF, "count": 1}]
    (home / "oat-data" / "stats" / "goatcounter-refs.json").write_text(json.dumps(
        {"fetched": "2026-12-10T15:00:00Z", "status": "ok",
         "today": {"from": "2026-12-10T06:00:00Z", "refs": refs, "groups": {"reddit": 5, "hn": 3}},
         "week": {"from": "2026-12-04T06:00:00Z", "to": "2026-12-10T16:00:00Z", "refs": refs, "groups": {"reddit": 5, "hn": 3},
                  "pages": [{"path": "/tools/riffkit", "title": "Riffkit", "count": 3}, {"path": EVIL_REF, "title": "", "count": 1}]},
         "campaigns": [{"name": "launch", "count": 2}, {"name": "linkedin", "count": 4},
                       {"name": "featured", "count": 1}]}))
    bw = home / "oat-data" / "build-watch"
    bw.mkdir(parents=True)
    (bw / "latest.json").write_text(json.dumps({"checked": "2026-12-10T13:41:00Z", "hours": 25, "repos": 2, "errors": [], "failures": [
        {"id": 1, "attempt": 1, "repo": "oat-tools", "workflow": "CI", "branch": EVIL_REF, "commit": "abc1234",
         "time": "2026-12-10T12:00:00Z", "url": "https://github.com/owencorpening/oat-tools/actions/runs/1"}]}))
    # Jobs in flight: the list, and the PR cache the builder falls back to
    # when gh can't answer (no token here). The Draftsman job's repo was never
    # read, so it shows as such.
    stats = home / "oat-data" / "stats"
    (stats / "jobs.json").write_text(json.dumps({"jobs": [
        {"name": "Dashboard", "repos": ["oat-tools"], "since": "2026-12-21"},
        {"name": "Draftsman 1.0", "repos": ["draftsman"], "since": "2026-12-21", "due": "2027-01-12"},
        {"name": "Old job", "repos": ["x"], "done": True}]}))
    pr = lambda n, **k: {"number": n, "title": EVIL_REF if n == 3 else f"PR {n}", "url": f"https://github.com/owencorpening/oat-tools/pull/{n}",
                         "state": "open", "draft": False, "branch": "b", "created": "2026-12-21T20:00:00Z",
                         "merged": None, "closed": None, **k}
    (stats / "jobs-prs.json").write_text(json.dumps({"repos": {"owencorpening/oat-tools": {
        "fetched": "2026-12-22T15:00:00Z",
        "prs": [pr(1), pr(2, draft=True), pr(3, state="closed", merged="2026-12-22T01:00:00Z"),
                pr(4, state="closed", merged="2026-12-20T01:00:00Z")]}}}))
    # Work: gh has no token here, so the builder reads this cache: one item
    # whose issue is closed (maybe done), one untouched for weeks (stale).
    item = lambda n, status: {"status": status, "title": f"Item {n}", "repository": "owencorpening/oat-tools",
                              "content": {"title": f"Item {n}", "url": f"https://github.com/owencorpening/oat-tools/issues/{n}"}}
    (home / "oat-data" / "stats" / "project-items.json").write_text(json.dumps(
        {"fetched": "2026-12-10T09:00:00", "items": [item(1, "Next"), item(2, "Next"), item(3, "In progress"), item(4, "Done")],
         "states": {"https://github.com/owencorpening/oat-tools/issues/1": {"state": "CLOSED", "changed": "2026-12-09T00:00:00Z"},
                    "https://github.com/owencorpening/oat-tools/issues/2": {"state": "OPEN", "changed": "2026-10-01T00:00:00Z"},
                    "https://github.com/owencorpening/oat-tools/issues/3": {"state": "OPEN", "changed": "2099-01-01T00:00:00Z"}}}))


def build_page(home, **extra_env):
    out = home / "dashboard.html"
    env = {k: v for k, v in os.environ.items()
           if k not in ("GH_TOKEN", "GITHUB_TOKEN") and not k.startswith("OAT_")}
    env.update(HOME=str(home), OAT_DASHBOARD_OUT=str(out), **extra_env)
    run = subprocess.run([sys.executable, "-I", str(BUILDER)], env=env, cwd=home,
                         capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        raise AssertionError(f"build-dashboard.py failed (rc {run.returncode}):\n{run.stdout}{run.stderr}")
    return out.read_text()


def inline_scripts(page):
    """[(attrs, body, page line where the body starts)] for every <script> with a body."""
    out = []
    for m in SCRIPT.finditer(page):
        attrs, body = m.group(1), m.group(2)
        if body.strip():
            out.append((attrs, body, page.count("\n", 0, m.start(2)) + 1))
    return out


class DashboardPageScripts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node:
            raise AssertionError("node isn't on PATH: this test needs `node --check`")
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name)
        make_fixtures(home)
        make_site_fixtures(home)
        make_linkedin_fixtures(home)
        cls.page = build_page(home)
        cls.scripts = inline_scripts(cls.page)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_page_has_the_panels_script_and_data(self):
        kinds = ["json" if "application/json" in a else "js" for a, _, _ in self.scripts]
        self.assertIn("js", kinds)
        self.assertIn("json", kinds)
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        self.assertFalse(data["vscode"]["empty"], "Cheatsheets fixture rows didn't reach the page")
        self.assertEqual(data["vscode"]["latest"], {"marketplace": 40, "openvsx": 145})
        self.assertEqual(data["vscode"]["marketplaceInstalls"], 1)
        fd = data["fallacy"]
        self.assertEqual((fd["worker"]["weekRuns"], fd["worker"]["monthRuns"]), (6, 6))
        self.assertIsNone(fd["worker"]["todayVisitors"], "not reported, so not 0")
        self.assertEqual(fd["workerStatus"]["state"], "error")
        self.assertEqual(fd["workerStatus"]["since"], "2026-12-04T02:05:00Z")
        self.assertTrue(fd["pypi"]["noData"])
        self.assertEqual(fd["pypi"]["version"], "0.1.4")
        self.assertIn("Fallacy Detector", self.page)
        self.assertEqual((data["kit"]["status"], data["kit"]["confirmed"], data["kit"]["unconfirmed"]), ("ok", 1, 1))
        self.assertIn("Newsletter (Kit)", self.page)
        self.assertEqual(data["stripe"]["status"], "no-key")
        self.assertEqual((data["gt"]["status"], data["gt"]["week"]["opens"], data["gt"]["week"]["apple"]), ("ok", 3, 1))
        self.assertIn("Opens per day (not Apple fetches)", self.page)
        self.assertEqual((data["bmc"]["status"], data["bmc"]["allTime"]["amount"]), ("ok", 500))
        self.assertEqual(data["site"]["refs"]["today"]["groups"], {"reddit": 5, "hn": 3})

    def test_change_glow_data_and_saved_tile_values(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        ch = data["changes"]
        self.assertEqual(ch["source"], "24h", "no baseline.json in the fixture home: compare with 24 h ago")
        self.assertEqual(set(ch["tiles"]), {"work", "money", "github", "linkedin", "substack", "site", "kit", "cws", "vscode", "fallacy", "gt",
                                            "gtusers", "sources", "jobs"})
        self.assertEqual(ch["tiles"]["vscode"]["unit"], "count")
        saved = json.loads((Path(self.tmp.name) / "oat-data" / "stats" / "tile-values.json").read_text())
        self.assertEqual(saved["values"]["vscode"], 40 + 145)
        self.assertEqual(saved["values"]["money"], 500, "BMC's 500 cents, no Stripe key")
        self.assertEqual(saved["values"]["gt"], 4, "Ghost Tracker opens to date, Apple fetches left out")
        self.assertEqual(saved["values"]["gtusers"], 3, "Ghost Tracker accounts")
        self.assertEqual(saved["values"]["sources"], 2 + 4 + 1, "LinkedIn app referrer + linkedin and featured campaigns")
        self.assertEqual(saved["values"]["jobs"], 1, "PRs merged since the job started")
        self.assertIn('id="markseen"', self.page)

    def test_referrer_names_cannot_end_the_data_block(self):
        self.assertNotIn(EVIL_REF, self.page)
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        self.assertIn(EVIL_REF, [r["name"] for r in data["site"]["refs"]["week"]["refs"]])

    def test_work_flags_from_the_cache(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        flags = {i["title"]: i["flag"] for i in data["work"]["items"]}
        self.assertEqual(flags, {"Item 3": None, "Item 1": "maybe done", "Item 2": "stale"})
        self.assertTrue(data["work"]["flagsChecked"])

    def test_site_line_stops_at_the_last_complete_day(self):
        """The export ran Dec 5 at 13:19 Central: the line and the weekly sums
        end Dec 4, and Dec 5 is reported on its own, not as a low last point."""
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        site = data["site"]
        self.assertEqual(site["coveredTo"], "2026-12-05 13:19")
        self.assertEqual(site["fullTo"], "2026-12-04")
        days = [p["x"] for p in site["trend"]]
        self.assertEqual((days[0], days[-1]), ("2026-11-24", "2026-12-04"))
        self.assertEqual(len(days), 11)  # every day, empty ones as 0
        by = {p["x"]: p["y"] for p in site["trend"]}
        self.assertEqual(by["2026-12-04"], 7)  # 6 at noon + the 23:30 Central view
        self.assertEqual(by["2026-11-26"], 0)
        self.assertEqual(site["partialDay"], {"day": "2026-12-05", "views": 1, "through": "13:19"})
        w = site["weekly"]
        self.assertTrue(w["ok"])
        self.assertEqual(w["bars"]["items"][-1]["label"], "12-04")
        self.assertEqual(w["thisWeek"], 2 + 4 + 7)  # Nov 28 to Dec 4
        # The whole-period totals still count the partial day.
        self.assertEqual(site["tiles"]["views"], sum(SITE_DAYS.values()) + 1)

    def test_linkedin_reads_the_exports(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        li = data["linkedin"]
        self.assertEqual(li["exports"]["newest"], "2026-12-06")
        self.assertEqual((li["exports"]["count"], li["exports"]["unreadable"]), (2, []))
        self.assertEqual(li["failedSince"], [])
        # the weekly figure is a 7-day count from the export's daily impressions
        self.assertTrue(li["weekly"]["daily"])
        self.assertEqual(li["weekly"]["asOf"], "2026-12-06")
        self.assertEqual(li["weekly"]["thisWeek"], sum(20 + 3 * i for i in range(21, 28)))
        # Dec 6: the post's own export (412) beats the content export (360)
        # and the scraped row (300); the scraped title is kept
        top = {t["url"]: t for t in li["top"]}
        self.assertEqual((top[LI_POST]["value"], top[LI_POST]["label"]), (412, "Water Manifesto"))
        self.assertEqual(li["tiles"]["posts"], 3)
        # to date, per capture: a capture that missed a post keeps its last number
        self.assertEqual({p["x"]: p["y"] for p in li["trend"]},
                         {"2026-12-01": 1000, "2026-12-04": 1090, "2026-12-06": 412 + 1210 + 95})

    def test_summary_tiles_and_details(self):
        """Every panel has an id, a summary tile pointing at it and a Details
        fold; the grid, the fold toggles and the stored state are on the page."""
        js = next(b for a, b, _ in self.scripts if "application/json" not in a)
        for el in ('id="summary"', 'id="openall"', 'id="closeall"', "details.more{"):
            self.assertIn(el, self.page)
        cards = set(re.findall(r"card\(\{id:'([\w-]+)'", js)) | {"work", "jobs"}
        tiles = set(re.findall(r"sumTile\(\{id:'([\w-]+)'", js))
        boxes = set(re.findall(r"moreBox\('([\w-]+)'", js)) | cards
        self.assertEqual(cards, {"work", "jobs", "money", "github", "linkedin", "substack", "site", "kit", "cws", "vscode", "fallacy", "gt",
                                 "comments", "builds", "issues"})
        # Extra tiles open another tile's panel (panel:'...').
        extra = dict(re.findall(r"sumTile\(\{id:'([\w-]+)',panel:'([\w-]+)'", js))
        self.assertEqual(extra, {"gtusers": "gt", "sources": "site"})
        self.assertEqual(tiles - set(extra), cards, "a panel without a summary tile, or a tile without a panel")
        self.assertEqual(boxes, cards)
        self.assertIn("p-work", js)
        # each card() call names its panel, so its tile can find it
        self.assertEqual(len(re.findall(r"(?<!function )\bcard\(\{(?!id:)", js)), 0, "a card() call without id")
        self.assertIn("'oat-dash-open'", js)
        self.assertIn("renderSummary();", js)

    def test_tile_footers_schedule_and_last_pull(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        p = data["pulls"]
        self.assertEqual(set(p), {"work", "money", "github", "linkedin", "substack", "site", "kit", "cws", "vscode", "fallacy", "gt",
                                  "gtusers", "sources", "jobs", "comments", "builds", "issues"})
        # Wording comes from the timers in systemd/.
        self.assertEqual(p["kit"]["every"], "hourly")
        self.assertEqual(p["vscode"]["every"], "daily at 4:15 AM")
        self.assertEqual(p["cws"]["every"], "daily at 4 AM")
        self.assertEqual(p["substack"]["every"], "Sundays at 3 AM")
        # LinkedIn: from exports downloaded by hand, so the footer gives the download date.
        self.assertTrue(p["linkedin"]["export"])
        self.assertIn("downloaded", p["linkedin"])
        # Last good pull, and a failure only when it's newer.
        self.assertEqual((p["kit"]["last"], p["kit"]["failedAt"]), ("2026-12-10T01:53:10Z", None))
        self.assertEqual((p["gt"]["every"], p["gt"]["last"], p["gt"]["failedAt"]), ("hourly", "2026-12-10T15:00:00Z", None))
        self.assertEqual((p["vscode"]["last"], p["vscode"]["failedAt"]), ("2026-12-03T10:15:00Z", None))
        self.assertEqual((p["github"]["last"], p["github"]["failedAt"]), ("2026-12-10T15:00:00Z", "2026-12-10T16:00:00Z"))
        self.assertEqual((p["money"]["last"], p["money"]["failedAt"]), (None, "2026-12-10T15:00:00Z"))  # Stripe has no key
        self.assertEqual(p["cws"]["failedAt"], "2099-01-01T10:01:00Z")
        self.assertEqual(p["work"]["last"][:10], "2026-12-10")
        js = next(b for a, b, _ in self.scripts if "application/json" not in a)
        self.assertIn("last pull failed · last good", js)
        self.assertIn("From your LinkedIn export · last downloaded", js)
        self.assertIn("Get new export", js)
        self.assertIn("Pick Past 365 days, click Export, leave the file in Downloads.", js)
        self.assertIn("timeZone:'America/Chicago'", js)

    def test_build_failures(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        self.assertEqual([(f["repo"], f["commit"]) for f in data["builds"]["failures"]], [("oat-tools", "abc1234")])
        self.assertEqual((data["pulls"]["builds"]["every"], data["pulls"]["builds"]["last"]), ("daily at 7:41 AM", "2026-12-10T13:41:00Z"))

    def test_jobs_in_flight_from_the_list_and_cache(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        j = data["jobs"]
        self.assertEqual([x["name"] for x in j["jobs"]], ["Dashboard", "Draftsman 1.0"], "done jobs are left off")
        dash, dm = j["jobs"]
        self.assertEqual(([r["number"] for r in dash["open"]], dash["waiting"], dash["drafts"]), ([1, 2], 1, 1))
        self.assertEqual([r["number"] for r in dash["merged"]], [3], "PR 4 was merged before the job started")
        self.assertEqual(dash["board"], 3, "Work's open items in oat-tools (1, 2 and 3; 4 is Done)")
        self.assertTrue(j["cached"])
        self.assertEqual((dm["never"], dm["due"]), (["owencorpening/draftsman"], "2027-01-12"))
        self.assertEqual((j["waiting"], j["merged"]), (1, 1))
        self.assertNotIn(EVIL_REF, self.page)
        self.assertEqual(data["pulls"]["jobs"]["last"], "2026-12-22T15:00:00Z")

    def test_pages_and_sources(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        tw = data["site"]["topWeek"]
        self.assertEqual((tw["from"], tw["to"]), ("2026-11-28", "2026-12-04"))
        self.assertEqual(tw["pages"], [{"label": "/", "title": "", "value": 2 + 4 + 2},
                                       {"label": "/writing/cng/", "title": "CNG series", "value": 4},
                                       {"label": "/tools", "title": "", "value": 1}])
        lk = data["site"]["refs"]["linkedin"]
        self.assertEqual((lk["refWeek"], lk["refToday"], lk["campaignsWeek"]), (2, 2, 5))
        self.assertEqual([c["name"] for c in lk["campaigns"]], ["linkedin", "featured"])

    def test_github_leads_with_unique_visitors_per_week(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        uw = data["github"]["uvWeekly"]
        self.assertTrue(uw["ok"])
        # Nov 23's whole weekly buckets, summed over repos: GitHub's uniques, not daily ones added up.
        self.assertEqual((uw["lastWeek"]["week"], uw["lastWeek"]["value"], uw["lastWeek"]["approx"]), ("2026-11-23", 9, False))
        self.assertIsNone(uw["prevWeek"], "Nov 16's bucket is cut short and the daily rows start Nov 20: not a full week")
        # Nov 30: oat-tools has a whole weekly row, riffkit (visited Dec 1) none,
        # so the week is the daily uniques added up: 4 days of oat-tools + riffkit's 2.
        tw = uw["thisWeek"]
        self.assertEqual((tw["week"], tw["value"], tw["approx"], tw["days"]), ("2026-11-30", 6, True, 4))
        self.assertTrue(all(not i["running"] for i in uw["items"]))
        self.assertEqual(data["github"]["trend"][0], {"x": "2026-11-20", "y": 1}, "the daily line is unique visitors")

    def test_github_where_visitors_came_from(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        r = data["github"]["refs"]
        self.assertEqual(r["capturedOn"], "2026-12-03")
        self.assertEqual([(i["label"], i["value"]) for i in r["items"]],
                         [("Google", 6), ("news.ycombinator.com", 5), ("github.com", 1), ("bing.com", 1), ("duckduckgo.com", 1)])
        self.assertEqual(r["items"][0]["views"], 13)

    def test_github_repos_ranked_by_unique_visitors(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        self.assertEqual(data["github"]["topFrom"], "2026-12-03")
        self.assertEqual(data["github"]["top"], [{"label": "riffkit", "value": 9, "sub": "10 views"},
                                                 {"label": "oat-tools", "value": 6, "sub": "50 views"}])
        self.assertNotIn("clones", json.dumps(data["github"]["top"]))

    def test_open_issues_panel(self):
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        self.assertEqual([r["repo"] for r in data["issues"]["repos"]], ["riffkit", "oat-tools"], "the pull's order is kept")
        self.assertEqual((data["pulls"]["issues"]["last"], data["pulls"]["issues"]["failedAt"]),
                         ("2026-12-10T15:00:00Z", "2026-12-10T16:00:00Z"))
        js = next(b for a, b, _ in self.scripts if "application/json" not in a)
        start = js.index("function issuesView")
        end = js.index("function issuesTile")
        fn = js[start:js.index("\n}\n", end) + 3]
        before_split = {"status": "ok", "issues": 7, "prs": 1, "repos": [{"repo": "riffkit", "issues": 7, "prs": 1}]}
        states = [data["issues"], {"status": "error", "error": "HTTP 401"}, {"status": "none"},
                  {"status": "ok", "issues": 0, "needsOwen": 0, "runner": 0, "other": 0, "prs": 0, "repos": []},
                  {"status": "ok", "issues": 1, "needsOwen": 1, "runner": 0, "other": 0, "prs": 0, "repos": []}, before_split]
        code = ("const fmt=String, ctWhen=t=>t, escH=t=>t;" + fn + f"console.log(JSON.stringify({json.dumps(states)}.map(I=>"
                "{const v=issuesView(I);return {v,tile:issuesTile(I,v),table:issuesTable(v.rows)};})))")
        out = subprocess.run([self.node, "-e", code], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual([(g["v"]["needs"], g["v"]["issues"], g["v"]["prs"], g["v"]["problem"]) for g in got], [
            ("4", "7", "1", "Last pull failed 2026-12-10T16:00:00Z: HTTP 502 — showing the counts from 2026-12-10T15:00:00Z"),
            ("—", "—", "—", "Last pull failed: HTTP 401 — no counts to show"),
            ("—", "—", "—", "Not pulled yet: no counts to show"),
            ("0", "0", "0", None), ("1", "1", "0", None), ("—", "7", "1", None)])
        text = lambda h: h and re.sub("<[^>]+>", "", h)
        self.assertEqual([(text(g["tile"]["big"]), g["tile"]["label"]) for g in got], [
            ("4 need you", "of 7 open issues · all repos"), (None, "open issues · all repos"), (None, "open issues · all repos"),
            ("0 need you", "of 0 open issues · all repos"), ("1 needs you", "of 1 open issue · all repos"),
            (None, "of 7 open issues · all repos")], "no count is a dash (null), never a zero")
        self.assertEqual([(g["tile"]["warn"] or {}).get("level") for g in got], ["red", "red", "amber", None, None, None])
        self.assertEqual(got[0]["tile"]["rows"], [{"k": "riffkit", "v": "4"}], "only repos with something for Owen")
        rows = [re.findall(r"<t[hd]>(.*?)</t[hd]>", tr) for tr in got[0]["table"].split("</tr>")[:-1]]
        self.assertEqual([[text(c) for c in r] for r in rows], [
            ["Repo", "Needs Owen", "Runner", "Other", "Open PRs"], ["riffkit", "4", "2", "1", "0"], ["oat-tools", "0", "0", "0", "1"]])
        self.assertIn('href="https://github.com/owencorpening/riffkit/issues?q=is%3Aissue%20is%3Aopen%20label%3Aneeds-owen"', rows[1][1])
        self.assertIn('href="https://github.com/owencorpening/riffkit/issues"', rows[1][0])

    def test_stale_export_is_flagged(self):
        """The fixture export last ran Dec 5, 2026: long past 48 hours."""
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        self.assertTrue(data["site"]["exportStale"])
        self.assertEqual(data["site"]["source"], "local", "no git clone here: the working tree, said so")
        self.assertIn("export stale", self.page)

    def test_comments_tile_has_the_count_only(self):
        """The page carries the count and when; the comments themselves come
        from the dashboard server at view time, never baked into the page."""
        data = json.loads(next(b for a, b, _ in self.scripts if "application/json" in a))
        cm = data["comments"]
        self.assertEqual((cm["status"], cm["pending"], cm["countedAt"]), ("error", 2, "2026-12-22T15:00:00Z"))
        self.assertEqual(cm["admin"], "https://oat-comments.owencorpening.workers.dev/admin")
        self.assertEqual(set(cm) - {"status", "pending", "countedAt", "error", "errorAt", "failingSince", "fetched", "admin"}, set())
        self.assertEqual((data["pulls"]["comments"]["last"], data["pulls"]["comments"]["failedAt"]),
                         ("2026-12-22T15:00:00Z", "2026-12-22T16:00:00Z"))
        js = next(b for a, b, _ in self.scripts if "application/json" not in a)
        self.assertIn("fetch('/comments/pending',{headers:H", js)
        self.assertNotIn("innerHTML=p.", js)
        self.assertNotIn("#token=", js)

    def test_comments_label_follows_the_count(self):
        """After Approve or Reject the tile's label changes with the number, so
        0 reads "comments waiting", not the label built for the old count."""
        js = next(b for a, b, _ in self.scripts if "application/json" not in a)
        self.assertIn("label:commentsLabel(n),", js)
        self.assertIn(""".sl').forEach(e=>{ e.textContent=commentsLabel(c); })""", js)
        if not self.node:
            self.skipTest("node not on PATH")
        start = js.index("const commentsLabel=")
        fn = js[start:js.index("\n", start)]
        out = subprocess.run([self.node, "-e", fn + "console.log([0,1,2].map(commentsLabel).join('|'))"],
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, "comments waiting|comment waiting|comments waiting")

    def test_old_live_counts_are_not_called_todays(self):
        js = next(b for a, b, _ in self.scripts if "application/json" not in a)
        cut = lambda start, end: js[js.index(start):js.index(end, js.index(start)) + len(end)]
        code = (cut("const MON=", "\n") + cut("const fmtDate", "\n") + "const fmt=String;" + cut("function liveLabels", "; }\n")
                + cut("function siteAfterLine", "\n}\n")
                + "const days=[{day:'2026-11-10',visitors:4}];"
                "for(const status of ['ok','error','no-key']){const lv={status,days};"
                "console.log(Object.values(liveLabels(lv)).join('|')+'|'+siteAfterLine({live:lv},days));}")
        out = subprocess.run([self.node, "-e", code], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        ok, *old = out.stdout.splitlines()
        self.assertTrue(ok.startswith("today|Visitors today · live|Visitors, last 7 days · live|Today, Nov 10: "), ok)
        self.assertEqual(old[0], old[1])
        self.assertNotIn("oday", old[0])
        self.assertTrue(old[0].startswith("on Nov 10|Visitors on Nov 10 · last good live count|Visitors, 7 days to Nov 10 "), old[0])

    def test_every_inline_script_parses(self):
        failures = []
        for i, (attrs, body, start) in enumerate(self.scripts, 1):
            if "application/json" in attrs:
                try:
                    json.loads(body)
                except ValueError as e:
                    failures.append(f"script {i} (JSON data, page line {start}): {e}")
                continue
            js = Path(self.tmp.name) / f"script-{i}.js"
            js.write_text(body)
            run = subprocess.run([self.node, "--check", str(js)], capture_output=True, text=True, timeout=60)
            if run.returncode != 0:
                err = run.stderr.strip()
                m = re.search(re.escape(str(js)) + r":(\d+)", err)
                where = (f"script line {m.group(1)}, page line {start + int(m.group(1)) - 1}"
                         if m else "line unknown")
                failures.append(f"script {i} ({where}):\n{err.replace(str(js), f'script-{i}.js')}")
        if failures:
            self.fail("dashboard page script doesn't parse:\n\n" + "\n\n".join(failures))


class DailyLinks(unittest.TestCase):
    """The "Daily" row of links above the panels, from daily-links.json."""

    def build(self, text=None):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            make_fixtures(home)
            make_site_fixtures(home)
            make_linkedin_fixtures(home)
            links = home / "daily-links.json"
            if text is not None:
                links.write_text(text)
            return build_page(home, OAT_DAILY_LINKS=str(links))

    def test_link_comes_before_the_first_panel(self):
        page = self.build(json.dumps([{"label": "Desk <1>", "url": "https://example.com/desk?a=1&b=2"}]))
        anchor = ('<a href="https://example.com/desk?a=1&amp;b=2" target="_blank" rel="noopener">'
                  'Desk &lt;1&gt;</a>')
        self.assertEqual(page.count(anchor), 1)
        # Tiles and panels are drawn into these two containers, in this order.
        for later in ("<header>", 'id="summary"', 'id="grid"'):
            self.assertLess(page.index(anchor), page.index(later))

    def assert_no_strip(self, page):
        self.assertNotIn('class="daily"', page)
        self.assertNotIn("__DAILY__", page)
        self.assertIn('id="grid"', page)

    def test_missing_file_renders_nothing(self):
        self.assert_no_strip(self.build())

    def test_empty_or_unusable_file_renders_nothing(self):
        for text in ("", "[]", "{not json", '[{"label": "x", "url": "javascript:alert(1)"}, 3]'):
            with self.subTest(text=text):
                self.assert_no_strip(self.build(text))


class SiteExportSource(unittest.TestCase):
    """Dec 22: the Top pages list said "Dec 2–Dec 8". A failed fetch (GitHub
    503, Dec 18) made the build read the oat-analytics clone's working tree,
    which nothing pulls (stuck at Dec 10). Built directly, with no files
    handed over, the builder now reads origin/main as last fetched."""

    def test_reads_origin_main_not_the_working_tree(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            make_fixtures(home)
            make_site_fixtures(home)
            clone = home / "dev" / "oat-analytics"
            data = clone / "data"
            git = lambda *a: subprocess.run(["git", "-C", str(clone), *a], check=True, capture_output=True, text=True,
                                            env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "HOME": d})
            fresh = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            (data / "state.json").write_text(json.dumps({"last_run": fresh}))
            git("init", "-q")
            git("add", "data")
            git("commit", "-q", "-m", "export")
            git("update-ref", "refs/remotes/origin/main", "HEAD")
            # The working tree is behind: an old export checked out.
            (data / "state.json").write_text(json.dumps({"last_run": "2026-12-10T00:08:55.113Z"}))
            page = build_page(home)
            site = json.loads(next(b for a, b, _ in inline_scripts(page) if "application/json" in a))["site"]
            self.assertEqual(site["source"], "remote-cached")
            self.assertFalse(site["fromLocalClone"])
            self.assertEqual(site["updated"], fresh[:19] + "Z")
            self.assertFalse(site["exportStale"])

    def test_refresh_script_reads_origin_main_after_a_failed_fetch(self):
        sh = (ROOT / "bin" / "stats-refresh-dashboard.sh").read_text()
        fetch, show = sh.index("fetch -q origin main"), sh.index("show origin/main:data/pageviews.csv")
        self.assertLess(fetch, show)
        self.assertNotIn("&& git -C \"$HOME/dev/oat-analytics\" fetch", sh, "a failed fetch must not skip reading origin/main")
        self.assertIn("PV_SRC=remote-cached", sh)


if __name__ == "__main__":
    unittest.main()

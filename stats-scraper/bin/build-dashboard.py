#!/usr/bin/env python3
"""Generate a single self-contained dashboard.html from the OAT data CSVs.

Reads (all local, all optional — a missing source renders as an empty panel):
  ~/oat-data/stats/stats-log.csv          Substack post snapshots, and LinkedIn
                                          ones from before 2026-12-07 (history)
  ~/oat-data/stats/linkedin/              LinkedIn exports (linkedin_exports.py)
  ~/oat-data/stats/github-traffic-daily.csv   GitHub repo traffic per day
  ~/oat-data/stats/github-issues.json     open issues and PRs per repo (github_traffic.py)
  ~/dev/oat-analytics/data/pageviews.csv  GoatCounter site pageviews
  ~/dev/oat-analytics/data/state.json     when that export last ran
  ~/oat-data/stats/github-actions-clones.csv  clones made by my own workflows
  ~/oat-data/stats/vscode/history.csv     OAT Cheatsheets downloads (vscode_stats.py)
  ~/oat-data/stats/fallacy/               Fallacy Detector Worker + PyPI (fallacy_stats.py)
  ~/oat-data/stats/kit.json               Newsletter subscribers from Kit (kit_stats.py)
  ~/oat-data/stats/ghost-tracker.json     Ghost Tracker usage counts (ghost_tracker_stats.py)
  ~/oat-data/stats/goatcounter-refs.json  site referrers and utm_campaign counts (goatcounter_refs.py)
  ~/oat-data/stats/jobs.json              jobs in flight, edited by hand (jobs_progress.py),
                                          with their PRs read through gh at each build
  ~/.local/state/stats-scraper/logs/failures.log  failed weekly pulls

Writes:
  ~/oat-data/stats/dashboard.html         standalone, data baked in, no server

Design per the data-viz skill: one coherent system, categorical hue per
platform, light/dark aware, charts drawn in inline SVG (offline-safe).
Run with -I; no third-party deps.
"""
import csv, io, json, os, re, html, subprocess, sys
from zoneinfo import ZoneInfo
from collections import defaultdict, OrderedDict
from datetime import datetime, date, timedelta, timezone

HOME = os.path.expanduser("~")
STATS = os.path.join(HOME, "oat-data/stats/stats-log.csv")
GH = os.path.join(HOME, "oat-data/stats/github-traffic-daily.csv")
# The site export (oat-analytics data/). Nothing pulls the local clone's
# working tree, so it stops at whatever was last checked out (Dec 10 when the
# Top pages list read "Dec 2–Dec 8"). The export is read from origin/main
# instead, which stats-refresh-dashboard.sh fetches before each build; the
# working tree is only the last resort. See _pv_files().
PV_CLONE = os.path.join(HOME, "dev/oat-analytics")
PV = os.environ.get("OAT_PAGEVIEWS") or os.path.join(PV_CLONE, "data/pageviews.csv")
PV_STATE = os.environ.get("OAT_PAGEVIEWS_STATE") or os.path.join(PV_CLONE, "data/state.json")
# remote: origin/main, fetched just now. remote-cached: origin/main as of the
# last good fetch (this one failed). local: the clone's working tree.
PV_SOURCE = os.environ.get("OAT_PAGEVIEWS_SOURCE") or ("given" if os.environ.get("OAT_PAGEVIEWS") else None)
# A daily export older than this shows red on the site tile. Scheduled 3:17am
# Central, but GitHub has started it up to ~17 h late, so 41 h apart is normal.
EXPORT_STALE_HOURS = 48
ACTIONS = os.path.join(HOME, "oat-data/stats/github-actions-clones.csv")
GH_WEEKLY = os.path.join(HOME, "oat-data/stats/github-traffic-weekly.csv")
GH_TOTALS = os.path.join(HOME, "oat-data/stats/github-traffic-totals.csv")
GH_REFS = os.path.join(HOME, "oat-data/stats/github-traffic-referrers.csv")
GH_ISSUES = os.path.join(HOME, "oat-data/stats/github-issues.json")
CWS_DIR = os.environ.get("OAT_CWS_DIR") or os.path.join(HOME, "oat-data/stats/cws")
GC_RECENT = os.environ.get("OAT_GC_RECENT") or os.path.join(HOME, "oat-data/stats/goatcounter-recent.json")
VSCODE_DIR = os.environ.get("OAT_VSCODE_DIR") or os.path.join(HOME, "oat-data/stats/vscode")
COMMENTS_FILE = os.environ.get("OAT_COMMENTS") or os.path.join(HOME, "oat-data/stats/comments.json")
COMMENTS_ADMIN = "https://oat-comments.owencorpening.workers.dev/admin"   # never with the token
KIT_FILE = os.environ.get("OAT_KIT") or os.path.join(HOME, "oat-data/stats/kit.json")
BMC_FILE = os.environ.get("OAT_BMC") or os.path.join(HOME, "oat-data/stats/bmc.json")
STRIPE_FILE = os.environ.get("OAT_STRIPE") or os.path.join(HOME, "oat-data/stats/stripe.json")
BUILD_WATCH = os.environ.get("OAT_BUILD_WATCH") or os.path.join(HOME, "oat-data/build-watch/latest.json")
GT_FILE = os.environ.get("OAT_GHOST_TRACKER") or os.path.join(HOME, "oat-data/stats/ghost-tracker.json")
GC_REFS = os.environ.get("OAT_GC_REFS") or os.path.join(HOME, "oat-data/stats/goatcounter-refs.json")
FALLACY_DIR = os.environ.get("OAT_FALLACY_DIR") or os.path.join(HOME, "oat-data/stats/fallacy")
FD_PAGE = "/tools/fallacy-detector/"   # the web demo's page on the site
FAILURES = os.path.join(HOME, ".local/state/stats-scraper/logs/failures.log")
LINKEDIN_DIR = os.environ.get("OAT_LINKEDIN_DIR") or os.path.join(HOME, "oat-data/stats/linkedin")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import linkedin_exports as lx  # noqa: E402
DAILY_LINKS = os.environ.get("OAT_DAILY_LINKS") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "daily-links.json")
OUT = os.environ.get("OAT_DASHBOARD_OUT") or os.path.join(HOME, "oat-data/stats/dashboard.html")
# GoatCounter reports days in the site's time zone; bucket the same way.
SITE_TZ = ZoneInfo("America/Chicago")
# Clean-slate reset of pageviews.csv (oat-analytics README, 2026-11-23 20:43
# CST). Nov 23 is only partly covered, so full days start the day after.
SITE_FULL_DAYS_FROM = "2026-11-24"

def updated_at(*paths):
    """When the newest of these files was last written, UTC ISO; None if none exist.
    Each source rewrites its file only on a successful pull, so this is when
    that panel's data was last refreshed."""
    ts = [os.path.getmtime(p) for p in paths if p and os.path.exists(p)]
    if not ts:
        return None
    return datetime.fromtimestamp(max(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def num(x):
    try: return int(str(x).replace(",", ""))
    except: return 0

def pct(x):
    try: return float(str(x).replace("%", ""))
    except: return None

# ---------- LinkedIn + Substack ----------
# ---------- Weekly-delta helpers (honest about sparse data) ----------
def _weekly_from_snapshots(series):
    """series: [(date_str, cumulative_int)] ascending. Weekly gains computed only
    where captures are ~a week apart (4-10 days). Too sparse -> ok=False + reason,
    never an interpolated guess."""
    pts = sorted((date.fromisoformat(d), v) for d, v in series if d)
    out = {"ok": False, "reason": "", "thisWeek": None, "lastWeek": None,
           "pct": None, "down25": False, "bars": {"ok": False, "reason": "", "items": []}}
    if len(pts) < 2:
        out["reason"] = "only one snapshot so far — need at least two"
        out["bars"]["reason"] = out["reason"]
        return out
    wk = lambda a, b: 4 <= (b[0] - a[0]).days <= 10
    gaps = [(pts[i + 1][0] - pts[i][0]).days for i in range(len(pts) - 1)]
    L = pts[-1]
    prev = next((p for p in reversed(pts[:-1]) if wk(p, L)), None)
    if prev is None:
        out["reason"] = (f"captures are ~{'/'.join(str(g) for g in gaps[-3:])} days apart "
                         f"(last gap {gaps[-1]}d) — too sparse to isolate a week")
        out["bars"]["reason"] = "not enough ~weekly snapshots yet"
        return out
    out["ok"] = True
    out["thisWeek"] = L[1] - prev[1]
    prev2 = next((p for p in reversed(pts[:pts.index(prev)]) if wk(p, prev)), None)
    if prev2 is not None:
        out["lastWeek"] = prev[1] - prev2[1]
        if out["lastWeek"]:
            out["pct"] = round((out["thisWeek"] - out["lastWeek"]) / abs(out["lastWeek"]) * 100, 1)
            out["down25"] = out["pct"] < -25
    bars = [{"label": pts[i][0].isoformat()[5:], "value": pts[i][1] - pts[i - 1][1], "hasData": True}
            for i in range(1, len(pts)) if wk(pts[i - 1], pts[i])]
    out["bars"] = ({"ok": True, "reason": "", "items": bars[-8:]} if bars
                   else {"ok": False, "reason": "no consecutive ~weekly snapshots yet", "items": []})
    return out

def _weekly_from_daily(byday, weeks=8, start=None, end=None):
    """byday: {date_str: int} of a daily count (e.g. GitHub views). Rolling 7-day
    windows ending at the latest day; a week counts only if fully covered by data.
    start/end (date) set the covered range when it isn't just the days present
    (days with no rows inside it are real zeros)."""
    days = {date.fromisoformat(d): v for d, v in byday.items()}
    out = {"ok": False, "reason": "", "thisWeek": None, "lastWeek": None,
           "pct": None, "down25": False, "partial": None,
           "bars": {"ok": False, "reason": "", "items": []}}
    if not days and not (start and end):
        out["reason"] = "no daily data"; out["bars"]["reason"] = out["reason"]; return out
    end = end or max(days)
    start = start or min(days)
    wsum = lambda a, b: sum(days.get(a + timedelta(days=i), 0) for i in range((b - a).days + 1))
    out["ok"] = True
    if end - timedelta(days=6) < start:
        # Less than a week of coverage: report what we have, never a padded week.
        n = (end - start).days + 1
        out["thisWeek"] = wsum(start, end)
        out["partial"] = {"days": n, "since": start.isoformat(),
                          "fullWeek": (start + timedelta(days=6)).isoformat()}
    else:
        out["thisWeek"] = wsum(end - timedelta(days=6), end)
    lw_start, lw_end = end - timedelta(days=13), end - timedelta(days=7)
    if lw_start >= start:
        out["lastWeek"] = wsum(lw_start, lw_end)
        if out["lastWeek"]:
            out["pct"] = round((out["thisWeek"] - out["lastWeek"]) / abs(out["lastWeek"]) * 100, 1)
            out["down25"] = out["pct"] < -25
    items = []
    for w in range(weeks - 1, -1, -1):
        b_end = end - timedelta(days=7 * w)
        b_start = b_end - timedelta(days=6)
        full = b_start >= start
        items.append({"label": b_end.isoformat()[5:], "value": wsum(b_start, b_end) if full else 0,
                      "hasData": full})
    nfull = sum(1 for i in items if i["hasData"])
    out["bars"] = {"ok": True, "reason": "", "items": items,
                   "note": (f"{nfull} of {weeks} weeks have full data — history builds up over time"
                            if nfull < weeks else "")}
    return out

def _recent_first7(rows, caps, latest, window=30, n=7, extra=()):
    """LinkedIn posts published within `window` days; impressions at the snapshot
    nearest publish+n days, so new posts compare fairly with older ones.
    extra: more rows to look for recent posts in (single-post exports)."""
    today = date.today()
    pub_of = lambda r: date.fromisoformat((r["Date"] or "")[:10])
    latest_rows = [r for r in rows if r["Captured At"] == latest] + list(extra)
    recent, seen = [], set()
    for r in latest_rows:
        try:
            p = pub_of(r)
        except Exception:
            continue
        if 0 <= (today - p).days <= window and r["URL"] not in seen:
            seen.add(r["URL"])
            recent.append((p, r))
    if not recent:
        allpubs = [(r["Date"] or "")[:10] for r in latest_rows if r.get("Date")]
        newest = max(allpubs) if allpubs else "—"
        return {"ok": False, "reason": f"no posts published in the last {window} days (newest is {newest})", "posts": []}
    posts = []
    for p, r in sorted(recent, key=lambda x: x[0], reverse=True):
        target = p + timedelta(days=n)
        snaps = [x for x in rows if x["URL"] == r["URL"] and abs((date.fromisoformat(x["Captured At"]) - target).days) <= 5]
        v = None
        if snaps:
            best = min(snaps, key=lambda x: (abs((date.fromisoformat(x["Captured At"]) - target).days),
                                             x.get("Source") != "post"))
            v = num(best["Views"])
        posts.append({"title": r["Title"], "published": p.isoformat(), "first7": v,
                      "note": None if v is not None else
                              (f"day 7 is {target.strftime('%b')} {target.day}" if target > today
                               else "no export near day 7")})
    return {"ok": True, "reason": "", "posts": posts}


def _failed_pulls_since(latest, marker="stats pull FAILED"):
    """Timestamps of failed weekly pulls (lines containing `marker`) logged after the latest capture date."""
    out = []
    try:
        with open(FAILURES) as f:
            for line in f:
                m = re.match(r"\[(\d{4}-\d{2}-\d{2})T[^\]]*\]", line)
                if m and marker in line and m.group(1) > latest:
                    out.append(m.group(1))
    except OSError:
        pass
    return sorted(set(out))

def _li_key_url(url):
    """The canonical post URL, so scraped rows and exports name a post the same way."""
    return lx.canonical_url(lx.post_key(url), url)


def load_stats():
    rows = []
    if os.path.exists(STATS):
        with open(STATS, newline="") as f:
            rows = list(csv.DictReader(f))
    by_plat = defaultdict(list)
    for r in rows:
        by_plat[r["Platform"]].append(r)

    # LinkedIn: scraped snapshots up to 2026-12-07 stay as history; from then
    # on every number comes from an export Owen downloaded by hand.
    li_old = []
    for r in by_plat.get("LinkedIn", []):
        r = dict(r); r["URL"] = _li_key_url(r["URL"]); r["Source"] = "scrape"
        li_old.append(r)
    titles = {lx.post_key(r["URL"]): r["Title"] for r in sorted(li_old, key=lambda r: r["Captured At"])
              if lx.post_key(r["URL"]) and r.get("Title")}
    exports, bad = lx.load_exports(LINKEDIN_DIR)
    # The content export names posts by share ID, the scraped rows by
    # activity ID: tie them together so a post keeps one URL and its title.
    alias = lx.unify_keys([lx.post_key(r["URL"]) for r in li_old] +
                          [p["key"] for e in exports for p in e["posts"]])
    snaps = lx.snapshot_rows(exports, titles, alias)
    # The cohort (trend, totals, top posts) is per capture day, so it takes
    # whole-account captures only: scraped ones and content exports. A
    # single-post export would make a one-post "cohort".
    content_days = {r["Captured At"] for r in snaps if r["Source"] == "content"}
    cohort_rows = li_old + [r for r in snaps if r["Captured At"] in content_days]
    # One row per post per day. On a day with both, a post's own export (to
    # date) beats the content export's row (within a range), which beats a
    # scraped row.
    rank = {"post": 2, "content": 1, "scrape": 0}
    dedup = {}
    for r in cohort_rows + [r for r in snaps if r["Source"] == "post" and r["Captured At"] in content_days]:
        k = (r["URL"], r["Captured At"])
        if k not in dedup or rank[r["Source"]] > rank[dedup[k]["Source"]]:
            dedup[k] = r
    by_plat["LinkedIn"] = list(dedup.values())
    li_all = li_old + snaps

    def platform(plat, value_col):
        rs = by_plat.get(plat, [])
        if not rs:
            return {"trend": [], "top": [], "tiles": {}}
        captures = sorted({r["Captured At"] for r in rs})
        latest = captures[-1]
        latest_rows = [r for r in rs if r["Captured At"] == latest]
        # cohort = URLs present in the latest capture; sum those across captures
        cohort = {r["URL"] for r in latest_rows}
        trend = []
        if plat == "LinkedIn":
            # A capture that missed some cohort posts would read low and make
            # a to-date line dip, so each post keeps its last known number
            # until a later capture has it again (a post not yet seen is 0).
            last = {}
            for cap in captures:
                for r in rs:
                    if r["Captured At"] == cap and r["URL"] in cohort:
                        last[r["URL"]] = num(r[value_col])
                trend.append({"x": cap, "y": sum(last.values())})
        else:
            for cap in captures:
                s = sum(num(r[value_col]) for r in rs
                        if r["Captured At"] == cap and r["URL"] in cohort)
                trend.append({"x": cap, "y": s})
        top = sorted(latest_rows, key=lambda r: num(r[value_col]), reverse=True)[:8]
        top = [{"label": r["Title"], "value": num(r[value_col]), "url": r["URL"]} for r in top]
        tiles = {}
        tiles["total"] = sum(num(r[value_col]) for r in latest_rows)
        tiles["posts"] = len(latest_rows)
        if plat == "LinkedIn":
            if any(r.get("Source") != "scrape" for r in latest_rows):
                eng = [r.get("Engagements") for r in latest_rows if r.get("Engagements") not in (None, "")]
                tiles["engagements"] = sum(num(x) for x in eng) if eng else None
            else:
                tiles["comments"] = sum(num(r["Comments"]) for r in latest_rows)
        if plat == "Substack":
            ors = [pct(r["Open Rate"]) for r in latest_rows if pct(r["Open Rate"]) is not None]
            ers = [pct(r["Engagement Rate"]) for r in latest_rows if pct(r["Engagement Rate"]) is not None]
            tiles["open"] = round(sum(ors)/len(ors), 1) if ors else None
            tiles["eng"] = round(sum(ers)/len(ers), 1) if ers else None
        result = {"trend": trend, "top": top, "tiles": tiles, "latest": latest,
                  "updated": updated_at(STATS),
                  "failedSince": _failed_pulls_since(latest)}
        # Running totals: the 7-day figure is the gain between captures about a week apart.
        result["weekly"] = _weekly_from_snapshots([(t["x"], t["y"]) for t in trend])
        if plat == "LinkedIn":
            result["recent"] = _recent_first7(li_all, captures, latest,
                                              extra=[r for r in snaps if r["Source"] == "post"])
        return result

    sb = platform("Substack", "Views")
    li = platform("LinkedIn", "Views") if by_plat.get("LinkedIn") else {"trend": [], "top": [], "tiles": {}}
    li["failedSince"] = []      # nothing pulls LinkedIn any more
    newest = lx.newest_date(exports)
    li["exports"] = {
        "count": len(exports),
        "newest": newest.isoformat() if newest else None,
        "staleDays": lx.STALE_DAYS,
        "unreadable": [n for n, _ in bad],
        "partial": sum(e.get("partial") or 0 for e in exports if e.get("captured") == newest),
        # The day the newest-downloaded export was downloaded (local date).
        "downloaded": max((e["downloaded"] for e in exports if e.get("downloaded")), default=None),
    }
    if li["exports"]["downloaded"]:
        li["exports"]["downloaded"] = li["exports"]["downloaded"].isoformat()
    li["updated"] = updated_at(*[os.path.join(LINKEDIN_DIR, e["file"]) for e in exports]) if exports else li.get("updated")
    daily = lx.daily_impressions(exports)
    cover = lx.daily_coverage(exports)
    if daily and cover:
        # Real impressions per day from the content exports: the weekly figure
        # is a 7-day count, not a difference between snapshots. Only the
        # unbroken stretch of export ranges ending at the newest day counts,
        # so a gap between exports is never read as days with 0 impressions.
        start, end = cover
        w = _weekly_from_daily({d: v for d, v in daily.items() if start.isoformat() <= d <= end.isoformat()},
                               start=start, end=end)
        w["asOf"] = end.isoformat()
        w["daily"] = True
        li["weekly"] = w
    return li, sb

# ---------- GitHub ----------
def _csv_or_empty(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))

def _gh_uv_weekly(rows, weekly, today, weeks=8):
    """Unique visitors per week (Monday to Sunday, UTC), summed over repos.
    A week's figure is GitHub's per=week uniques when every repo's row for
    it covered the whole week; otherwise (before the weekly pull existed, or
    the oldest bucket of the 14-day window) the daily uniques added up,
    marked approx: that counts a visitor once per day they came back.
    today: the UTC date of the newest data; its week is still running."""
    monday = lambda d: d - timedelta(days=d.weekday())
    exact, full, wrepos = defaultdict(int), defaultdict(lambda: True), defaultdict(set)
    for r in weekly:
        exact[r["week"]] += num(r["uniques"])
        full[r["week"]] &= r.get("full") == "1"
        wrepos[r["week"]].add(r["repo"])
    approx, views, drepos = defaultdict(int), defaultdict(int), defaultdict(set)
    for r in rows:
        w = monday(date.fromisoformat(r["date"])).isoformat()
        approx[w] += num(r["unique_visitors"])
        views[w] += num(r["views"])
        if num(r["unique_visitors"]):
            drepos[w].add(r["repo"])
    # Exact only when every repo that had visitors that week has a whole
    # weekly row: one repo's whole (zero) row doesn't speak for the rest.
    for w in list(full):
        full[w] = full[w] and drepos[w] <= wrepos[w]
    # Data starts at the first daily row or the first whole weekly bucket (a
    # cut-short bucket doesn't mean its week is covered).
    first = min([date.fromisoformat(r["date"]) for r in rows] + [date.fromisoformat(w) for w in exact if full[w]], default=None)
    out = {"ok": False, "reason": "no GitHub traffic yet", "items": []}
    if first is None:
        return out
    cur = monday(today)
    items = []
    for i in range(weeks, -1, -1):          # the running week last
        w = cur - timedelta(days=7 * i)
        key = w.isoformat()
        has_exact = key in exact and full[key]
        covered = has_exact or w >= first    # a week the daily rows cover from its Monday
        items.append({"week": key, "label": key[5:], "value": exact[key] if has_exact else approx.get(key, 0),
                      "approx": not has_exact, "hasData": covered, "views": views.get(key, 0),
                      "running": w == cur, "days": (today - w).days + 1 if w == cur else 7})
    done = [i for i in items if not i["running"]]
    last, prev = done[-1], done[-2]
    out.update(ok=last["hasData"], reason="" if last["hasData"] else "no full week of GitHub traffic yet",
               lastWeek=last, prevWeek=prev if prev["hasData"] else None, thisWeek=items[-1], items=done[-weeks:])
    if out["prevWeek"] and prev["value"]:
        out["pct"] = round((last["value"] - prev["value"]) / prev["value"] * 100, 1)
        out["down25"] = out["pct"] < -25
    else:
        out["pct"], out["down25"] = None, False
    return out

def _gh_referrers(n=5):
    """Where visitors came from: GitHub's referrers (14-day totals per repo)
    from the newest capture day, summed over repos, top n by unique visitors."""
    refs = _csv_or_empty(GH_REFS)
    if not refs:
        return None
    day = max(r["captured_on"] for r in refs)
    tot = defaultdict(lambda: {"uniques": 0, "views": 0})
    for r in refs:
        if r["captured_on"] == day:
            tot[r["referrer"]]["uniques"] += num(r["uniques"])
            tot[r["referrer"]]["views"] += num(r["count"])
    top = sorted(tot.items(), key=lambda kv: (-kv[1]["uniques"], -kv[1]["views"], kv[0]))[:n]
    return {"capturedOn": day, "items": [{"label": k, "value": v["uniques"], "views": v["views"]} for k, v in top]}

def load_github():
    if not os.path.exists(GH):
        return {"trend": [], "top": [], "tiles": {}, "uvWeekly": {"ok": False, "reason": "no GitHub traffic yet", "items": []}}
    with open(GH, newline="") as f:
        rows = list(csv.DictReader(f))
    own_day, own_repo = defaultdict(int), defaultdict(int)
    have_own = os.path.exists(ACTIONS)
    if have_own:
        span = {r["date"] for r in rows}
        with open(ACTIONS, newline="") as f:
            for a in csv.DictReader(f):
                if a["date"] in span:
                    own_day[a["date"]] += num(a["clones"])
                    own_repo[a["target_repo"]] += num(a["clones"])
    by_day = defaultdict(lambda: {"views": 0, "clones": 0, "uv": 0})
    by_repo = defaultdict(lambda: {"views": 0, "clones": 0})
    for r in rows:
        d = r["date"]
        by_day[d]["views"] += num(r["views"])
        by_day[d]["clones"] += num(r["clones"])
        by_day[d]["uv"] += num(r["unique_visitors"])
        by_repo[r["repo"]]["views"] += num(r["views"])
        by_repo[r["repo"]]["clones"] += num(r["clones"])
    days = sorted(by_day)
    trend = [{"x": d, "y": by_day[d]["uv"]} for d in days]
    # Per repo: unique visitors over GitHub's 14 days (the newest totals
    # snapshot), views beside them; clones are left out (mostly automated).
    totals = _csv_or_empty(GH_TOTALS)
    top_from = None
    if totals:
        top_from = max(r["captured_on"] for r in totals)
        snap = [r for r in totals if r["captured_on"] == top_from and (num(r["uniques"]) or num(r["views"]))]
        snap.sort(key=lambda r: (-num(r["uniques"]), -num(r["views"]), r["repo"]))
        top = [{"label": r["repo"], "value": num(r["uniques"]), "sub": f'{num(r["views"]):,} views'} for r in snap[:8]]
    else:   # before the first totals snapshot: daily uniques added up, all days
        by_uv = defaultdict(int)
        for r in rows:
            by_uv[r["repo"]] += num(r["unique_visitors"])
        top = [{"label": k, "value": v, "sub": f'{by_repo[k]["views"]:,} views'}
               for k, v in sorted(by_uv.items(), key=lambda kv: (-kv[1], kv[0]))[:8] if v]
    clones = sum(by_day[d]["clones"] for d in days)
    own = sum(own_day.values())
    tiles = {
        "clones": clones,
        "ownClones": own if have_own else None,
        "otherClones": clones - own if have_own else None,
        "views": sum(by_day[d]["views"] for d in days),
        "uv": sum(by_day[d]["uv"] for d in days),
        "repos": len([k for k, v in by_repo.items() if v["clones"] or v["views"]]),
        "span": f"{days[0]} → {days[-1]}" if days else "",
        "latest": days[-1] if days else "",
    }
    newest = date.fromisoformat(days[-1]) if days else None
    return {"trend": trend, "top": top, "topFrom": top_from, "tiles": tiles, "updated": updated_at(GH),
            "uvWeekly": _gh_uv_weekly(rows, _csv_or_empty(GH_WEEKLY), newest) if newest else {"ok": False, "reason": "no GitHub traffic yet", "items": []},
            "refs": _gh_referrers()}

# ---------- OAT site (GoatCounter) ----------
def _text(path):
    try:
        with open(path, newline="") as f:
            return f.read()
    except OSError:
        return None

def _git_show(ref_path):
    try:
        r = subprocess.run(["git", "-C", PV_CLONE, "show", ref_path], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 and r.stdout.strip() else None

def _pv_files():
    """(pageviews CSV text, state.json text, source). With the files given
    (stats-refresh-dashboard.sh, tests) those; otherwise origin/main as last
    fetched (this run didn't fetch: remote-cached); the working tree last."""
    if PV_SOURCE:
        return _text(PV), _text(PV_STATE), PV_SOURCE
    pv, st = _git_show("origin/main:data/pageviews.csv"), _git_show("origin/main:data/state.json")
    if pv and st:
        return pv, st, "remote-cached"
    return _text(PV), _text(PV_STATE), "local"

def load_site():
    pv_text, st_text, source = _pv_files()
    rows = list(csv.DictReader(io.StringIO(pv_text))) if pv_text else []
    try:
        state = json.loads(st_text) if st_text else {}
    except ValueError:
        state = {}
    last_run = state.get("last_run")  # export coverage ends here (UTC ISO)

    def local(ts):
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(SITE_TZ)

    by_day = defaultdict(int)
    by_path = defaultdict(int)
    by_path_day = defaultdict(lambda: defaultdict(int))   # path -> local day -> pageviews
    titles = {}
    visitors = 0
    fd_days = defaultdict(int)   # Fallacy Detector page views per local day
    fd_first = 0
    for r in rows:
        if not r.get("Date") or r.get("Bot", "0") != "0":
            continue  # GoatCounter leaves bots out of its own counts too
        if (r.get("Referrer") or "").startswith("example.com/oat-counter-test"):
            continue  # 2026-11-25 count.js check visit (oat-analytics README)
        by_day[local(r["Date"]).date().isoformat()] += 1
        by_path[r.get("Path", "")] += 1
        by_path_day[r.get("Path", "")][local(r["Date"]).date().isoformat()] += 1
        if r.get("Title"):
            titles[r.get("Path", "")] = r["Title"]
        visitors += r.get("FirstVisit") == "1"
        if (r.get("Path") or "").split("?")[0].rstrip("/") + "/" == FD_PAGE:
            fd_days[local(r["Date"]).date().isoformat()] += 1
            fd_first += r.get("FirstVisit") == "1"
    views = sum(by_day.values())
    covered_to = local(last_run) if last_run else None
    start = date.fromisoformat(SITE_FULL_DAYS_FROM)
    # The export runs once a day (about 1 PM Central), so the day it ran on is
    # only partly covered: plotting it puts a near-zero point at the right end
    # of the line every time. The line and the weekly sums stop at the last
    # complete day; the partial day is reported on its own (partialDay).
    full_to = covered_to.date() - timedelta(days=1) if covered_to else None
    partial = None
    if covered_to and covered_to.date() >= start:
        pd = covered_to.date().isoformat()
        partial = {"day": pd, "views": by_day.get(pd, 0), "through": covered_to.strftime("%H:%M")}
    weekly = (_weekly_from_daily({d: v for d, v in by_day.items() if SITE_FULL_DAYS_FROM <= d <= full_to.isoformat()},
                                 start=start, end=full_to)
              if full_to and full_to >= start else
              {"ok": False, "reason": "no complete day exported since the reset yet"})
    trend = []
    if full_to:
        d = start
        while d <= full_to:
            trend.append({"x": d.isoformat(), "y": by_day.get(d.isoformat(), 0)})
            d += timedelta(days=1)
    top = sorted(by_path.items(), key=lambda kv: kv[1], reverse=True)[:8]
    top = [{"label": k or "/", "value": v} for k, v in top]
    # Top pages over the same 7 complete days as the site tile's headline.
    top_week = None
    if full_to and full_to >= start:
        wk_from = max(start, full_to - timedelta(days=6)).isoformat()
        wk = {p: sum(v for d, v in days.items() if wk_from <= d <= full_to.isoformat())
              for p, days in by_path_day.items()}
        rows_ = sorted(((p, v) for p, v in wk.items() if v), key=lambda kv: (-kv[1], kv[0]))[:10]
        top_week = {"from": wk_from, "to": full_to.isoformat(),
                    "pages": [{"label": p or "/", "title": titles.get(p) or "", "value": v} for p, v in rows_]}
    tiles = {"views": views, "visitors": visitors}
    # For the change glow with no "Mark seen" baseline: pageviews as of 24 h ago.
    cut = datetime.now(timezone.utc) - timedelta(hours=24)
    tiles["views24hAgo"] = sum(1 for r in rows if r.get("Date") and r.get("Bot", "0") == "0"
                               and not (r.get("Referrer") or "").startswith("example.com/oat-counter-test")
                               and datetime.fromisoformat(r["Date"].replace("Z", "+00:00")) <= cut)
    fd_week_from = ((covered_to.date() if covered_to else date.today()) - timedelta(days=6)).isoformat()
    fd_page = {"views": sum(fd_days.values()), "firstVisits": fd_first,
               "week": sum(v for d, v in fd_days.items() if d >= fd_week_from), "weekFrom": fd_week_from,
               "coveredTo": covered_to.strftime("%Y-%m-%d %H:%M") if covered_to else None}
    return {"trend": trend, "top": top, "topWeek": top_week, "tiles": tiles, "empty": views == 0,
            "weekly": weekly,
            "fullTo": full_to.isoformat() if full_to else None,
            "partialDay": partial,
            "coveredTo": covered_to.strftime("%Y-%m-%d %H:%M") if covered_to else None,
            "fromLocalClone": source == "local",
            # As of the build; the page checks again against the time it's opened.
            "exportStale": not last_run or (datetime.now(timezone.utc) - datetime.fromisoformat(last_run.replace("Z", "+00:00"))) > timedelta(hours=EXPORT_STALE_HOURS),
            "source": source,
            "staleHours": EXPORT_STALE_HOURS,
            "fdPage": fd_page,
            "updated": (last_run[:19] + "Z") if last_run else None,
            "live": load_live(),
            "refs": load_refs()}

def load_live():
    """Hourly visitor counts from goatcounter_recent.py (stats API)."""
    try:
        with open(GC_RECENT) as f:
            return json.load(f)
    except Exception:
        return None

def load_refs():
    """Referrers and campaigns from goatcounter_refs.py (stats API, hourly),
    plus "linkedin": LinkedIn's share, counted here from the names so an older
    file (from before the linkedin group) still gets it."""
    try:
        with open(GC_REFS) as f:
            rf = json.load(f)
    except Exception:
        return None
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import goatcounter_refs as gr
    if isinstance(rf, dict) and isinstance(rf.get("week"), dict):
        ref = lambda k: sum(r.get("count") or 0 for r in (rf.get(k) or {}).get("refs") or [] if gr.group(r.get("name")) == "linkedin")
        camps = [c for c in rf.get("campaigns") or [] if gr.linkedin_campaign(c.get("name"))]
        rf["linkedin"] = {"refToday": ref("today"), "refWeek": ref("week"),
                          "campaigns": camps, "campaignsWeek": sum(c.get("count") or 0 for c in camps)}
    return rf

def load_stripe():
    """Ghost Tracker revenue from stripe_stats.py. A missing file reads as
    no-key: the pull has never run with a key."""
    try:
        with open(STRIPE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"status": "no-key", "missingFile": True}

def load_gt():
    """Ghost Tracker usage counts from ghost_tracker_stats.py. A missing file
    reads as no-token: the pull has never run with a token."""
    try:
        with open(GT_FILE) as f:
            return json.load(f)
    except Exception:
        return {"status": "no-token", "missingFile": True}

def load_bmc():
    """Buy Me a Coffee from bmc_stats.py (the bmc-webhook Worker's ledger)."""
    try:
        with open(BMC_FILE) as f:
            return json.load(f)
    except Exception:
        return {"status": "no-key", "missingFile": True}

def load_comments():
    """Site comments waiting for approval, from comments_stats.py: the count
    and when it was taken, nothing else. A missing file reads as no-token:
    the pull has never run with one."""
    try:
        with open(COMMENTS_FILE) as f:
            d = json.load(f)
    except Exception:
        return {"status": "no-token", "missingFile": True, "admin": COMMENTS_ADMIN}
    keep = ("status", "pending", "countedAt", "error", "errorAt", "failingSince", "fetched")
    return {**{k: d[k] for k in keep if k in d}, "admin": COMMENTS_ADMIN}

def load_builds():
    """Failed GitHub Actions runs, from local-routines/bin/build_watch.py
    (oat-build-watch.timer). A missing file: the check has never run."""
    try:
        with open(BUILD_WATCH) as f:
            d = json.load(f)
        return {k: d[k] for k in ("checked", "hours", "repos", "failures", "errors")}
    except (OSError, ValueError, KeyError, TypeError):
        return {"checked": None, "hours": 25, "repos": 0, "failures": [], "errors": []}

def load_issues():
    """Open issues and PRs per repo, from github_traffic.py (pull_issues). A
    missing or unreadable file is a problem to show, never zero issues."""
    try:
        with open(GH_ISSUES) as f:
            d = json.load(f)
        return {k: d.get(k) for k in ("status", "fetched", "error", "errorAt", "issues", "needsOwen", "runner", "other", "prs", "repos")}
    except FileNotFoundError:
        return {"status": "none"}
    except (OSError, ValueError, AttributeError) as e:
        return {"status": "error", "error": f"couldn't read github-issues.json: {e}"}

def load_kit():
    """Newsletter subscriber counts from kit_stats.py (Kit API v4). A missing
    file reads as no-key: the pull has never run with a key."""
    try:
        with open(KIT_FILE) as f:
            return json.load(f)
    except Exception:
        return {"status": "no-key", "missingFile": True}

# ---------- Chrome Web Store (cws_stats.py, official API) ----------
# Romania is my own VPN testing, not real users: it comes out of every figure
# that can be split by country. The API slices by one dimension at a time, so
# the source/medium breakdown can't be split by country and still includes it.
CWS_EXCLUDE = {"ro", "romania"}

def _cws_latest_set():
    """{kind: path} of the Chrome Web Store files, and the day of the last pull.

    cws_stats.py merges every pull into daily.csv, country.csv, utm-source.csv
    and utm-medium.csv, with the pull date in pulled.json. Older pulls each
    wrote a dated set (cws-YYYY-MM-DD-*.csv); the newest such set is used if
    the merged files aren't there yet.
    """
    try:
        names = set(os.listdir(CWS_DIR))
    except OSError:
        return None, {}
    if "daily.csv" in names:
        files = {k: os.path.join(CWS_DIR, f"{k}.csv") for k in ("daily", "country", "utm-source", "utm-medium")
                 if f"{k}.csv" in names}
        pulled = None
        try:
            with open(os.path.join(CWS_DIR, "pulled.json")) as f:
                pulled = json.load(f).get("pulled")
        except (OSError, ValueError):
            pass
        if not pulled:  # no record of the pull: the file's own date
            pulled = date.fromtimestamp(os.path.getmtime(files["daily"])).isoformat()
        return pulled, files
    sets = defaultdict(dict)
    for n in names:
        m = re.match(r"cws-(\d{4}-\d{2}-\d{2})-(daily|country|utm-source|utm-medium)\.csv$", n)
        if m:
            sets[m.group(1)][m.group(2)] = os.path.join(CWS_DIR, n)
    full = [d for d, files in sets.items() if "daily" in files]
    if not full:
        return None, {}
    d = max(full)
    return d, sets[d]

def _read(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))

def load_cws():
    pulled, files = _cws_latest_set()
    if not pulled:
        return {"empty": True}
    metrics = ["installs", "uninstalls", "users", "users_7d", "impressions", "page_views"]
    daily = {r["date"]: {m: num(r.get(m)) for m in metrics} for r in _read(files["daily"])}
    country = _read(files.get("country"))
    # Only the metrics the store splits by country can lose Romania; page views
    # and impressions never can (the API has no country split for them).
    cleanable = [m for m in metrics if country and m in country[0]]
    ro_rows = [r for r in country if (r.get("country") or "").strip().lower() in CWS_EXCLUDE]
    ro_dates = {r["date"] for r in ro_rows}
    # Daily split when the country rows are per day; otherwise one period total.
    per_day = bool(country) and len({r["date"] for r in country}) > 1
    removed = {m: sum(num(r.get(m)) for r in ro_rows) if m in cleanable else 0 for m in metrics}
    clean = {}
    for d, v in daily.items():
        ro = {m: (sum(num(r.get(m)) for r in ro_rows if r["date"] == d) if m in cleanable else 0) for m in metrics} if per_day else {m: 0 for m in metrics}
        clean[d] = {m: max(0, v[m] - ro[m]) for m in metrics}
    days = sorted(clean)
    total = lambda m: sum(clean[d][m] for d in days) - (0 if per_day else removed[m])
    latest_day = days[-1] if days else None
    # Daily active users on the latest day, Romania out (per day when available).
    users_latest = clean[latest_day]["users"] if latest_day else 0
    users7_latest = clean[latest_day]["users_7d"] if latest_day else 0
    if not per_day and latest_day:
        users_latest = max(0, users_latest - sum(num(r.get("users")) for r in ro_rows if r["date"] == latest_day))
        users7_latest = max(0, users7_latest - sum(num(r.get("users_7d")) for r in ro_rows if r["date"] == latest_day))
    def by_dim(suffix, field):
        acc = defaultdict(int)
        for r in _read(files.get(suffix)):
            acc[(r.get(field) or "").strip() or "(none)"] += num(r.get("page_views"))
        top = sorted(acc.items(), key=lambda kv: kv[1], reverse=True)[:8]
        return [{"label": k, "value": v} for k, v in top if v]
    trend = [{"x": d, "y": clean[d]["page_views"]} for d in days[-90:]]
    return {
        "empty": False,
        "pulled": pulled,
        "through": latest_day,
        "span": f"{days[0]} → {days[-1]}" if days else "",
        "perDay": per_day,
        "hasCountry": bool(country),
        "cleaned": cleanable,
        "removed": {"installs": removed["installs"], "pageViews": removed["page_views"],
                    "users": sum(num(r.get("users")) for r in ro_rows if r["date"] == latest_day) if latest_day else 0},
        "tiles": {"installs": total("installs"), "uninstalls": total("uninstalls"),
                  "users": users_latest, "users7": users7_latest,
                  "pageViews": total("page_views"), "impressions": total("impressions")},
        "trend": trend,
        "weekly": _weekly_from_daily({d: clean[d]["page_views"] for d in days}) if days else
                  {"ok": False, "reason": "no daily data"},
        "installsTrend": [{"x": d, "y": clean[d]["installs"]} for d in days[-90:]],
        "sources": by_dim("utm-source", "utm_source"),
        "mediums": by_dim("utm-medium", "utm_medium"),
        "failedSince": _failed_pulls_since(pulled, "cws pull FAILED"),
        "updated": updated_at(*files.values()),
    }

# ---------- OAT Cheatsheets (vscode_stats.py, public store APIs) ----------
def load_vscode():
    """History rows summarized by vscode_stats.summarize, plus the last pull's
    status, so a failed pull marks the panel stale over its last good row."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import vscode_stats
    hist = os.path.join(VSCODE_DIR, "history.csv")
    summary = vscode_stats.summarize(vscode_stats.read_history(hist))
    status = None
    try:
        with open(os.path.join(VSCODE_DIR, "status.json")) as f:
            status = json.load(f)
    except (OSError, ValueError):
        pass
    if not summary:
        return {"empty": True, "status": status}
    last_day = summary["at"][:10]
    return {"empty": False, **summary, "status": status,
            "updated": summary["at"],
            "failedSince": _failed_pulls_since(last_day, "vscode pull FAILED")}

# ---------- Fallacy Detector (fallacy_stats.py: the demo Worker's /stats, PyPI) ----------
def load_fallacy(site):
    """Worker and PyPI summaries from fallacy_stats.load, plus the site
    export's visits to the demo page (no new calls)."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import fallacy_stats
    out = fallacy_stats.load(FALLACY_DIR)
    out["page"] = site.get("fdPage")
    w = out.get("worker")
    out["updated"] = w["at"] if w else None
    out["pypiFailedSince"] = _failed_pulls_since((out["pypi"] or {}).get("at", "")[:10], "fallacy pypi FAILED")
    return out

# ---------- Work: open items from GitHub Project "OAT" (number 2) ----------
# Pulled via local `gh` at generation time. A successful pull is cached to
# PROJECT_CACHE so a headless run (e.g. the 04:00 systemd timer, where the gh
# keyring may be locked) can still render the panel from the last good fetch.
PROJECT_CACHE = os.path.join(HOME, "oat-data/stats/project-items.json")
STATUS_ORDER = {"In progress": 0, "Next": 1}
PRIO_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

def load_work():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import work_flags
    items, cached_at, states = None, None, None
    try:
        r = subprocess.run(
            ["gh", "project", "item-list", "2", "--owner", "owencorpening",
             "--format", "json", "--limit", "1000"],
            capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            items = json.loads(r.stdout).get("items", [])
            states = work_flags.states()
            try:
                with open(PROJECT_CACHE, "w") as f:
                    json.dump({"items": items, "states": states, "fetched": datetime.now().isoformat()}, f)
            except Exception:
                pass
    except Exception:
        items = None
    if items is None:  # gh unavailable/unauthed — fall back to the cache
        try:
            with open(PROJECT_CACHE) as f:
                cache = json.load(f)
            items = cache.get("items", [])
            states = cache.get("states")
            cached_at = (cache.get("fetched") or "")[:10] or "unknown date"
        except Exception:
            items = []
            cached_at = "none — no cache either"
    work = [it for it in items if it.get("status") in STATUS_ORDER]
    work.sort(key=lambda it: (
        STATUS_ORDER.get(it.get("status"), 9),
        PRIO_ORDER.get(it.get("priority"), 9),
        it.get("target date") or "9999-12-31",
        (it.get("content", {}).get("title") or it.get("title", "")).lower(),
    ))
    out, now = [], datetime.now(timezone.utc)
    for it in work:
        c = it.get("content", {})
        repo = (it.get("repository") or c.get("repository") or "").rsplit("/", 1)[-1]
        out.append({
            "title": c.get("title") or it.get("title", ""),
            "url": c.get("url", ""),
            "repo": repo,
            "status": it.get("status", ""),
            "priority": it.get("priority") or "",
            "target": it.get("target date") or "",
            "flag": work_flags.flag(c.get("url", ""), (states or {}).get(c.get("url", "")), now),
        })
    return {"items": out, "cachedAt": cached_at, "flagsChecked": states is not None,
            "updated": None if cached_at else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

def load_jobs(work):
    """Jobs in flight (jobs_progress.py): each job's open and merged PRs, and
    its open items on the OAT Project board (In progress and Next), from the
    Work list already read."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import jobs_progress
    try:
        j = jobs_progress.load()
    except Exception as e:   # a broken job list must not blank the page
        return {"jobs": [], "problem": f"couldn't read the jobs: {e}", "config": jobs_progress.CONFIG,
                "cached": False, "fetched": None, "waiting": 0, "merged": 0}
    for job in j["jobs"]:
        names = {r.lower() for r in job["repos"]}
        job["board"] = sum(1 for it in work.get("items") or [] if (it.get("repo") or "").lower() in names)
    return j

DATA = {
    "github": load_github(),
    "linkedin": None,
    "substack": None,
    "site": load_site(),
    "work": load_work(),
    "cws": load_cws(),
    "vscode": load_vscode(),
    "kit": load_kit(),
    "comments": load_comments(),
    "builds": load_builds(),
    "issues": load_issues(),
    "stripe": load_stripe(),
    "gt": load_gt(),
    "bmc": load_bmc(),
}
DATA["fallacy"] = load_fallacy(DATA["site"])
DATA["jobs"] = load_jobs(DATA["work"])
DATA["linkedin"], DATA["substack"] = load_stats()

# Header timers. "last" = when the free sources (GitHub, live site counts,
# Chrome Web Store) last refreshed, from their own "updated" times above, so
# it moves only when a pull succeeds. "next" = when systemd will next fire the
# hourly pull (its random delay included), read from the timer itself; "every"
# lets an open page roll the countdown forward once that time has passed.
DASHBOARD_SERVER = os.environ.get("OAT_DASHBOARD_SERVER") or "http://127.0.0.1:8790/"


def load_refresh():
    last = [DATA["github"].get("updated"), (DATA["site"].get("live") or {}).get("fetched"), DATA["cws"].get("updated"),
            DATA["vscode"].get("updated"), DATA["fallacy"].get("updated"),
            DATA["kit"].get("fetched") if DATA["kit"].get("status") == "ok" else None,
            DATA["stripe"].get("fetched") if DATA["stripe"].get("status") == "ok" else None,
            DATA["gt"].get("fetched") if DATA["gt"].get("status") == "ok" else None,
            DATA["bmc"].get("fetched") if DATA["bmc"].get("status") == "ok" else None]
    last = [t for t in last if t]
    out = {"last": max(last) if last else None, "next": None, "every": None, "server": DASHBOARD_SERVER}
    try:
        show = subprocess.run(
            ["systemctl", "--user", "show", "stats-hourly.timer", "-p", "NextElapseUSecRealtime",
             "-p", "TimersCalendar", "--timestamp=unix"],
            capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return out
    m = re.search(r"^NextElapseUSecRealtime=@(\d+)", show, re.M)
    if m:
        out["next"] = datetime.fromtimestamp(int(m.group(1)), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if re.search(r"OnCalendar=\*-\*-\* \*:00:00\b", show):
        out["every"] = 3600
    return out


# "Data through" = the freshest date across all sources, NOT wall-clock time.
# The per-panel "updated" times are when each source last refreshed (file
# mtimes, the export's last_run), so the file changes whenever a source does;
# only the 04:00 run commits it, so that's at most one backup commit a day.
_dates = [t["x"] for t in DATA["github"]["trend"]] + [t["x"] for t in DATA["site"]["trend"] if t["y"]]
for _p in ("linkedin", "substack"):
    _lt = DATA[_p].get("latest")
    if _lt:
        _dates.append(_lt)
if DATA["cws"].get("through"):
    _dates.append(DATA["cws"]["through"])
if DATA["vscode"].get("daily"):
    _dates.append(DATA["vscode"]["daily"][-1]["x"])
_dates = [d for d in _dates if d]
DATA["generated"] = max(_dates) if _dates else datetime.now().strftime("%Y-%m-%d")
DATA["refresh"] = load_refresh()


# ---------- Per-tile "Updates … · last pulled …" footers ----------
# The one place that says which timer feeds each tile. The wording comes from
# that timer's own OnCalendar line in systemd/ (the files installed as user
# units), so the label can't drift from the schedule.
SYSTEMD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "systemd")
ROUTINES_DIR = os.path.join(os.path.dirname(os.path.dirname(SYSTEMD_DIR)), "local-routines", "systemd")
TILE_SCHEDULE = {
    # tile id: (timer, what the timer does for it; None = "Updates")
    "work":     ("stats-hourly.timer", None),        # the hourly rebuild reads the Project
    "money":    ("stats-hourly.timer", None),        # stripe_stats.py, bmc_stats.py
    "gt":       ("stats-hourly.timer", None),        # ghost_tracker_stats.py
    "gtusers":  ("stats-hourly.timer", None),        # ghost_tracker_stats.py (sign-ups)
    "sources":  ("stats-hourly.timer", None),        # goatcounter_refs.py + the daily export
    "jobs":     ("stats-hourly.timer", None),        # jobs_progress.py: gh at each rebuild
    "github":   ("stats-hourly.timer", None),        # github_traffic.py
    "issues":   ("stats-hourly.timer", None),        # github_traffic.py (pull_issues)
    "linkedin": ("stats-hourly.timer", "Imports your downloaded exports"),  # linkedin_exports.py import
    "substack": ("stats-weekly-pull.timer", None),   # the weekly Claude pull
    "site":     ("stats-hourly.timer", None),        # goatcounter_recent.py
    "kit":      ("stats-hourly.timer", None),        # kit_stats.py
    "comments": ("stats-hourly.timer", None),        # comments_stats.py
    "builds":   ("oat-build-watch.timer", "Checked"),  # local-routines/bin/build_watch.py
    "cws":      ("stats-dashboard.timer", None),     # cws_stats.py (--with-cws)
    "vscode":   ("stats-vscode.timer", None),        # vscode_stats.py pull
    "fallacy":  ("stats-hourly.timer", None),        # fallacy_stats.py worker
}
_DAYS = {"Mon": "Mondays", "Tue": "Tuesdays", "Wed": "Wednesdays", "Thu": "Thursdays",
         "Fri": "Fridays", "Sat": "Saturdays", "Sun": "Sundays"}

def _clock(hh, mm):
    h = int(hh) % 12 or 12
    return f"{h}{'' if mm == '00' else ':' + mm} {'AM' if int(hh) < 12 else 'PM'}"

def schedule_words(timer):
    """'hourly', 'daily at 4 AM', 'Sundays at 3 AM' from the timer's OnCalendar; None if unreadable."""
    try:
        with open(os.path.join(ROUTINES_DIR if timer.startswith("oat-") else SYSTEMD_DIR, timer)) as f:
            cal = next(l.split("=", 1)[1].strip() for l in f if l.startswith("OnCalendar="))
    except (OSError, StopIteration):
        return None
    if cal == "hourly":
        return "hourly"
    m = re.fullmatch(r"(?:(Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?\*-\*-\* (\d\d):(\d\d):00(?: America/Chicago)?", cal)
    if not m:
        return None
    when = _clock(m.group(2), m.group(3))
    return f"{_DAYS[m.group(1)]} at {when}" if m.group(1) else f"daily at {when}"

def _json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def _failures_after(marker, after):
    """Newest failures.log time (UTC ISO) for `marker` later than `after`, or None."""
    newest = None
    try:
        with open(FAILURES) as f:
            for line in f:
                m = re.match(r"\[([^\]]+)\]", line)
                if not (m and marker in line):
                    continue
                try:
                    t = datetime.fromisoformat(m.group(1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                except ValueError:
                    continue
                if (after is None or t > after) and (newest is None or t > newest):
                    newest = t
    except OSError:
        pass
    return newest

def _fetched_file(path):
    """(last good, failed at) from a file written by kit/stripe/bmc/goatcounter scripts:
    status ok -> fetched; error -> fetched is the last good one, errorAt the failure;
    no-key -> no good pull to show, fetched is the failed attempt."""
    d = _json(path)
    if not d:
        return None, None
    st = d.get("status")
    if st == "ok":
        return d.get("fetched"), None
    if st == "error":
        return d.get("fetched"), d.get("errorAt")
    return None, d.get("fetched")

def _status_file(path, ok_key="ok"):
    """(last good, failed at) from a status.json with at / lastGood and ok or state."""
    d = _json(path)
    if not d:
        return None, None
    ok = d.get(ok_key) is True if ok_key == "ok" else d.get(ok_key) == "ok"
    return d.get("lastGood"), (None if ok else d.get("at"))

def _utc(ts):
    """A naive local ISO time (project-items.json) or epoch seconds -> UTC ISO."""
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        return datetime.fromisoformat(ts).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None

def tile_pulls():
    """{tile: {"every": words, "verb": text, "last": UTC ISO or date, "failedAt": UTC ISO}}.
    "last" is the last successful fetch; "failedAt" is set only when a later attempt failed."""
    stats = os.path.join(HOME, "oat-data/stats")
    got = {}
    cache = _json(os.path.join(stats, "project-items.json")) or {}
    got["work"] = (_utc(cache.get("fetched")), _utc(datetime.now().isoformat()) if DATA["work"].get("cachedAt") else None)
    money = [_fetched_file(STRIPE_FILE), _fetched_file(BMC_FILE)]
    lasts = [l for l, _ in money]
    got["money"] = (None if None in lasts else min(lasts), max((f for _, f in money if f), default=None))
    got["gt"] = _fetched_file(GT_FILE)
    got["gtusers"] = got["gt"]
    got["sources"] = _fetched_file(GC_REFS)
    jb = DATA["jobs"]
    got["jobs"] = (jb.get("fetched"), _utc(datetime.now().isoformat()) if jb.get("cached") and jb.get("jobs") else None)
    gh_status = os.path.join(stats, "github-traffic-status.json")
    # Before github_traffic.py first writes its status file: the CSV's write time.
    got["github"] = _status_file(gh_status) if os.path.exists(gh_status) else (DATA["github"].get("updated"), None)
    got["issues"] = (DATA["issues"].get("fetched"), DATA["issues"].get("errorAt") if DATA["issues"]["status"] == "error" else None)
    got["linkedin"] = (DATA["linkedin"].get("updated"), None)
    sub_last = DATA["substack"].get("updated")
    got["substack"] = (sub_last, _failures_after("stats pull FAILED", sub_last))
    got["site"] = _fetched_file(GC_RECENT)
    got["kit"] = _fetched_file(KIT_FILE)
    cm = _json(COMMENTS_FILE) or {}
    got["comments"] = (cm.get("countedAt"), cm.get("errorAt") if cm.get("status") not in (None, "ok") else None)
    pulled = _json(os.path.join(CWS_DIR, "pulled.json")) or {}
    cws_last = pulled.get("at") or pulled.get("pulled")
    got["builds"] = (DATA["builds"]["checked"], None)
    got["cws"] = (cws_last, _failures_after("cws pull FAILED", cws_last))
    got["vscode"] = _status_file(os.path.join(VSCODE_DIR, "status.json"))
    got["fallacy"] = _status_file(os.path.join(FALLACY_DIR, "worker-status.json"), "state")
    out = {}
    for tile, (timer, verb) in TILE_SCHEDULE.items():
        last, failed = got.get(tile, (None, None))
        if failed and last and failed <= last:
            failed = None
        out[tile] = {"every": schedule_words(timer), "verb": verb, "last": last, "failedAt": failed}
    # LinkedIn comes from exports Owen downloads by hand: the footer says when.
    if "linkedin" in out:
        out["linkedin"] = {"export": True,
                           "downloaded": ((DATA["linkedin"] or {}).get("exports") or {}).get("downloaded")}
    return out

DATA["pulls"] = tile_pulls()

# ---------- Changes since "Mark seen" (tile_changes.py) ----------
# Each summary tile's running number now and 24 hours ago (for when there's
# no baseline yet), from the data already loaded plus the two pull logs that
# keep a row per pull. The build saves the current values for "Mark seen".
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tile_changes as tc

def _csv_rows(path):
    try:
        with open(path, newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []

def _float_or_none(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None

def _snapshot_points(trend):
    """Points from a to-date trend whose x is a capture day or time."""
    out = []
    for p in trend or []:
        x = str(p.get("x") or "")
        when = tc.day_end(x, SITE_TZ) if len(x) == 10 else tc.parse_time(x)
        if when:
            out.append((when, p.get("y")))
    return out

def tile_values(D, now):
    """{tile: (value now, value 24 h ago or None)}."""
    ago = now - timedelta(hours=24)
    out = {}
    def put(tile, value, points=None, ago_value=None):
        out[tile] = (value, tc.value_at(points, ago) if points is not None else ago_value)
    put("work", len(D["work"]["items"]))
    s, b = D["stripe"] or {}, D["bmc"] or {}
    s_ok, b_ok = bool(s.get("allTime")), bool(b.get("allTime"))
    if s_ok or b_ok:   # the same sum as the tile: BMC only when it's in Stripe's currency
        same = not s_ok or not b_ok or (s.get("currency") or "usd").upper() == (b.get("currency") or "USD").upper()
        bmc = b["allTime"]["amount"] if b_ok and same else 0
        st = s["allTime"]["revenue"] if s_ok else 0
        pts = [(t, v + bmc) for t, v in tc.daily_points({d["day"]: d["revenue"] for d in s.get("daily") or []}, st, SITE_TZ)] if s_ok else None
        put("money", st + bmc, pts)
    else:
        put("money", None)
    t = D["gt"] or {}
    if t.get("allTime"):
        gto = t["allTime"].get("opens") or 0
        put("gt", gto, tc.daily_points({d["day"]: d.get("opens") or 0 for d in t.get("daily") or []}, gto, SITE_TZ))
    else:
        put("gt", None)
    u = (t.get("users") or {}) if t.get("allTime") else {}
    put("gtusers", u.get("total") if u else None)
    lk = ((D["site"].get("refs") or {}).get("linkedin")) or None
    put("sources", (lk["refWeek"] + lk["campaignsWeek"]) if lk else None)
    jb = D.get("jobs") or {}
    put("jobs", jb.get("merged") if jb.get("jobs") else None)
    g = D["github"]
    gv = (g.get("tiles") or {}).get("uv")   # unique visitors, daily counts added up (the trend's sum)
    put("github", gv, tc.daily_points({p["x"]: p["y"] for p in g.get("trend") or []}, gv, SITE_TZ) if gv is not None else None)
    for tile in ("linkedin", "substack"):
        t = D[tile] or {}
        total = (t.get("tiles") or {}).get("total")
        put(tile, total, _snapshot_points(t.get("trend")) if total is not None else None)
    st = D["site"].get("tiles") or {}
    put("site", st.get("views") if not D["site"].get("empty") else None, ago_value=st.get("views24hAgo"))
    k = D["kit"] or {}
    if k.get("confirmed") is not None:
        put("kit", k["confirmed"], tc.daily_points({d["day"]: d["n"] for d in k.get("daily") or []}, k["confirmed"], SITE_TZ))
    else:
        put("kit", None)
    c = D["cws"]
    if not c.get("empty"):
        ci = c["tiles"]["installs"]
        put("cws", ci, tc.daily_points({p["x"]: p["y"] for p in c.get("installsTrend") or []}, ci, SITE_TZ))
    else:
        put("cws", None)
    v = D["vscode"]
    if not v.get("empty") and v.get("latest"):
        L = v["latest"]
        both = lambda r: (lambda a, b: None if a is None or b is None else a + b)(
            _float_or_none(r.get("marketplace_downloads")), _float_or_none(r.get("openvsx_downloads")))
        pts = [(tc.parse_time(r.get("timestamp_utc")), both(r)) for r in _csv_rows(os.path.join(VSCODE_DIR, "history.csv"))]
        put("vscode", (L.get("marketplace") or 0) + (L.get("openvsx") or 0), [p for p in pts if p[0]])
    else:
        put("vscode", None)
    w = (D["fallacy"] or {}).get("worker")
    if w and w.get("monthSpent") is not None:
        pts = [(tc.parse_time(r.get("timestamp_utc")), _float_or_none(r.get("month_spent_usd")))
               for r in _csv_rows(os.path.join(FALLACY_DIR, "worker.csv"))]
        put("fallacy", w["monthSpent"], [p for p in pts if p[0]])
    else:
        put("fallacy", None)
    return out

_now = datetime.now(timezone.utc)
_tv = tile_values(DATA, _now)
_current = {k: v[0] for k, v in _tv.items()}
DATA["changes"] = tc.compare(_current, tc.read_json(tc.BASELINE), {k: v[1] for k, v in _tv.items()}, _now)
try:
    tc.write_json(tc.TILE_VALUES, {"at": _now.strftime("%Y-%m-%dT%H:%M:%SZ"), "values": _current, "metrics": tc.metric_names()})
except OSError as e:
    print(f"couldn't save the tile values for Mark seen: {e}", file=sys.stderr)

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OAT Dashboard</title>
<style>
  :root{
    --bg:#f4f3f0; --surface:#fcfcfb; --border:#e3e1db;
    --text:#0b0b0b; --muted:#52514e; --faint:#8a8980;
    --github:#2a78d6; --linkedin:#eb6834; --substack:#1baf7a; --site:#eda100; --cws:#8257e6;
    --mkt:#0e8a9e; --ovsx:#c2417f; --fd:#5f7f1f; --gt:#6b5bd2;
    --grid:#eceae4;
    --brass:#b8860b; --granite:#4a4f54;
    --p0:#d03b3b; --p1:#b8860b; --p2:#5c6166; --p3:#8a8980;
    --glow-good:#19e36b; --glow-bad:#ff2bd6; --ink-good:#0d8a43; --ink-bad:#b3179a;
  }
  @media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
    --bg:#121211; --surface:#1a1a19; --border:#33322e;
    --text:#f0efec; --muted:#c3c2b7; --faint:#8f8e85;
    --github:#3987e5; --linkedin:#d95926; --substack:#199e70; --site:#c98500; --cws:#9473ef;
    --mkt:#22a6bb; --ovsx:#e0609c; --fd:#8fb33a; --gt:#9a8cf0;
    --grid:#262521;
    --brass:#d4a017; --granite:#c9ccd0;
    --p0:#e66767; --p1:#d4a017; --p2:#a3a8ad; --p3:#8f8e85;
    --glow-good:#39ff88; --glow-bad:#ff4fe0; --ink-good:#5dff9f; --ink-bad:#ff7de8;
  }}
  :root[data-theme="dark"]{
    --bg:#121211; --surface:#1a1a19; --border:#33322e;
    --text:#f0efec; --muted:#c3c2b7; --faint:#8f8e85;
    --github:#3987e5; --linkedin:#d95926; --substack:#199e70; --site:#c98500; --cws:#9473ef;
    --mkt:#22a6bb; --ovsx:#e0609c; --fd:#8fb33a; --gt:#9a8cf0;
    --grid:#262521;
    --brass:#d4a017; --granite:#c9ccd0;
    --p0:#e66767; --p1:#d4a017; --p2:#a3a8ad; --p3:#8f8e85;
    --glow-good:#39ff88; --glow-bad:#ff4fe0; --ink-good:#5dff9f; --ink-bad:#ff7de8;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--text);zoom:var(--zoom,1.3);
    font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  header{padding:24px 16px 8px;max-width:1200px;margin:0 auto;
    display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
  .daily{max-width:1200px;margin:0 auto;padding:12px 16px 0;display:flex;gap:8px;align-items:center;
    flex-wrap:wrap;font-size:13px;color:var(--muted)}
  .daily a{font-weight:620;line-height:1;background:var(--surface);color:var(--text);text-decoration:none;
    border:1px solid var(--border);border-radius:8px;padding:7px 12px}
  .daily a:hover{border-color:var(--faint)}
  .daily a:focus-visible{outline:2px solid var(--brass);outline-offset:2px}
  h1{font-size:22px;margin:0;font-weight:650}
  .fontctl{display:flex;gap:6px;flex:none}
  .fontctl button{font:650 15px/1 inherit;cursor:pointer;background:var(--surface);color:var(--text);
    border:1px solid var(--border);border-radius:8px;padding:5px 11px;min-width:34px}
  .fontctl button:hover{border-color:var(--faint)}
  .sub{color:var(--muted);font-size:13px;margin-top:2px}
  .timers{color:var(--muted);font-size:13px;font-variant-numeric:tabular-nums;text-align:right}
  .timers b{color:var(--text);font-weight:620;white-space:nowrap}
  .ctl{display:flex;flex-direction:column;align-items:flex-end;gap:6px;flex:none;max-width:100%}
  .fontctl{align-items:center;flex-wrap:wrap;justify-content:flex-end}
  .refresh{font:620 13px/1 inherit;cursor:pointer;background:var(--surface);color:var(--text);
    border:1px solid var(--border);border-radius:8px;padding:7px 12px}
  .refresh:hover:not(:disabled){border-color:var(--faint)}
  .refresh:disabled{cursor:default;color:var(--faint)}
  .rmsg{font-size:12px;color:var(--muted);max-width:360px;text-align:right;white-space:pre-wrap}
  .rmsg.err{color:var(--p0)}
  .lxget{margin:8px 0 12px}
  .lxget .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  .lxget .rmsg{text-align:left;max-width:none}
  .lxget .lxsteps{font-size:12px;color:var(--muted);margin-top:4px}
  .xline{color:var(--p0);font-weight:600;font-size:13px;margin:6px 0}
  .clist{list-style:none;padding:0;margin:8px 0}
  .clist li{border:1px solid var(--grid,#d8dadc);border-radius:6px;padding:8px 10px;margin:8px 0}
  .chead{font-size:12px;opacity:.8} .chead a{color:inherit}
  .cbody{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0}
  .cbtn{font:inherit;font-size:13px;padding:3px 12px;margin-right:6px;border-radius:4px;border:1px solid currentColor;background:transparent;cursor:pointer}
  .cbtn.approve{color:#2d7d46} .cbtn.reject{color:#b42318} .cbtn:disabled{opacity:.5;cursor:default}
  .steps{list-style:none;margin:0;padding:0;font-size:12px;color:var(--muted);max-width:360px}
  .steps li{display:grid;grid-template-columns:16px 1fr;gap:6px;align-items:baseline;padding:1px 0}
  .steps .st{text-align:center;font-weight:700}
  .steps .done .st{color:var(--substack)}
  .steps .failed .st,.steps .failed .why{color:var(--p0)}
  .steps .running{color:var(--text)}
  .steps .why{grid-column:2;white-space:pre-wrap;word-break:break-word}
  .steps .el{color:var(--faint);font-variant-numeric:tabular-nums}
  .spin{display:inline-block;width:11px;height:11px;border:2px solid var(--faint);
    border-top-color:var(--text);border-right-color:var(--text);border-radius:50%;
    animation:spin .8s linear infinite;vertical-align:-1px}
  @keyframes spin{to{transform:rotate(360deg)}}
  @media (prefers-reduced-motion:reduce){.spin{animation-duration:2.4s}}
  .grid{max-width:1200px;margin:0 auto;padding:16px;display:grid;gap:16px;align-items:start;
    grid-template-columns:repeat(2,minmax(0,1fr))}
  @media (max-width:760px){.grid{grid-template-columns:1fr}}
  .card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:18px;scroll-margin-top:12px}
  /* Summary grid: one tile per panel, its headline numbers, a sparkline where
     the panel has a series, the week-over-week change where the panel
     computes one, and any warning the panel shows. A tile opens its panel's
     Details and scrolls to it. */
  .summary{max-width:1200px;margin:0 auto;padding:8px 16px 0;display:grid;gap:10px;
    grid-template-columns:repeat(auto-fill,minmax(190px,1fr))}
  .stile{display:flex;flex-direction:column;gap:2px;background:var(--surface);border:1px solid var(--border);
    border-top:3px solid var(--c);border-radius:12px;padding:9px 12px 10px;color:inherit;text-decoration:none;min-width:0}
  .stile:hover{border-color:var(--faint);border-top-color:var(--c)}
  .stile:focus-visible{outline:2px solid var(--c);outline-offset:2px}
  .stile .sh{display:flex;align-items:center;gap:6px;font-size:12px;font-weight:620;color:var(--muted);min-width:0}
  .stile .sh .nm{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .stile .sn{font-size:22px;font-weight:680;line-height:1.15;font-variant-numeric:tabular-nums;margin-top:2px}
  .stile .sn small{font-size:13px;font-weight:600;color:var(--muted)}
  .stile .sn.amber{color:var(--p1)} .stile .sn.red{color:var(--p0)}
  .stile .sl{font-size:11px;color:var(--muted);line-height:1.3}
  .stile .s2{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
  .stile .s2 b{color:var(--text);font-weight:650}
  .stile .sd{font-size:12px;color:var(--faint)}
  /* A tile's short list (top pages, referrers, jobs): label left, number right. */
  .stile .srows{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:1px 8px;font-size:12px;color:var(--muted);
    margin-top:3px;font-variant-numeric:tabular-nums}
  .stile .srows .k{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .stile .srows .v{text-align:right;color:var(--text);font-weight:650;white-space:nowrap}
  .stile .srows .h{grid-column:1 / -1;font-size:11px;color:var(--faint);margin-top:3px}
  .stile .sd .wpct{font-weight:650;color:var(--text)} .stile .sd .wpct.down{color:var(--p0)}
  .stile .sw{font-size:11px;font-weight:650;line-height:1.3;margin-top:2px}
  .stile .sw.red{color:var(--p0)} .stile .sw.amber{color:var(--p1)}
  .stile .sf{font-size:11px;color:var(--faint);padding-top:6px;font-variant-numeric:tabular-nums}
  .stile .sf.bad{color:var(--p1)}
  .stile.red{border-color:color-mix(in srgb,var(--p0) 55%,var(--border))}
  .stile svg.spark{height:26px;margin-top:auto;padding-top:6px}
  .stile .smeter{height:6px;border-radius:3px;background:var(--grid);overflow:hidden;margin-top:auto}
  .stile .smeter i{display:block;height:100%;background:var(--fd)}
  .stile .smeter i.amber{background:var(--p1)} .stile .smeter i.red{background:var(--p0)}
  /* Changes since "Mark seen" (or 24 h ago): a changed tile glows, green when
     it moved the good way and magenta the bad way, stronger for a bigger
     relative change; it pulses 3 times on load, then holds. When anything
     changed, the unchanged tiles dim a little. */
  .changebar{max-width:1200px;margin:0 auto;padding:6px 16px 0;display:flex;align-items:center;gap:10px;
    flex-wrap:wrap;font-size:12px;color:var(--muted)}
  .changebar button{font:620 12px/1 inherit;cursor:pointer;background:var(--surface);color:var(--text);
    border:1px solid var(--border);border-radius:8px;padding:6px 10px}
  .changebar button:hover{border-color:var(--faint)}
  .changebar button:disabled{opacity:.6;cursor:progress}
  .changebar .cmsg.err{color:var(--p0)}
  .stile.chg{--g:var(--glow-good);--gi:var(--ink-good);--gb:3px;--gsp:0px;
    border-color:var(--g);border-top-color:var(--c);box-shadow:0 0 var(--gb) var(--gsp) var(--g)}
  .stile.chg.bad{--g:var(--glow-bad);--gi:var(--ink-bad)}
  .stile.chg.medium{--gb:9px;--gsp:1px}
  .stile.chg.large{--gb:16px;--gsp:3px}
  .stile.chg.pulse{animation:glowpulse .9s ease-in-out 3}
  @keyframes glowpulse{50%{box-shadow:0 0 calc(var(--gb) * 2.5 + 6px) calc(var(--gsp) + 3px) var(--g)}}
  @media (prefers-reduced-motion:reduce){.stile.chg.pulse{animation:none}}
  .summary.anychg .stile.unchg{opacity:.68}
  .summary.anychg .stile.unchg:hover,.summary.anychg .stile.unchg:focus-visible{opacity:1}
  .stile .sc{font-size:12px;font-weight:650;color:var(--text);font-variant-numeric:tabular-nums}
  .stile .sc .ar{color:var(--gi)} .stile .sc .rt{font-weight:500;color:var(--muted)}
  .stile .sc.new{font-weight:500;color:var(--faint)}
  .panelbar{max-width:1200px;margin:0 auto;padding:12px 16px 0;display:flex;gap:8px;align-items:center;
    justify-content:flex-end;font-size:12px;color:var(--muted)}
  .panelbar button{font:620 12px/1 inherit;cursor:pointer;background:var(--surface);color:var(--text);
    border:1px solid var(--border);border-radius:8px;padding:6px 10px}
  .panelbar button:hover{border-color:var(--faint)}
  /* Each panel's charts, lists and long notes fold under Details (closed by
     default; open/closed is remembered per panel in this browser). */
  details.more{margin-top:12px;border-top:1px solid var(--grid);padding-top:10px}
  details.more>summary{cursor:pointer;list-style:none;display:flex;align-items:baseline;gap:8px;
    font-size:12px;color:var(--muted);user-select:none}
  details.more>summary::-webkit-details-marker{display:none}
  details.more>summary::before{content:"\25B8";color:var(--faint);font-size:11px;width:9px}
  details.more[open]>summary::before{content:"\25BE"}
  details.more>summary b{color:var(--text);font-weight:650;letter-spacing:.02em}
  details.more>summary:hover b{text-decoration:underline}
  details.more>summary .hint{color:var(--faint)}
  details.more[open]>summary{margin-bottom:10px}
  .card h2{font-size:15px;margin:0 0 2px;display:flex;align-items:center;gap:8px;font-weight:620}
  .dot{width:10px;height:10px;border-radius:3px;display:inline-block}
  .card .meta{color:var(--faint);font-size:12px;margin:0 0 14px}
  .card.wide{grid-column:1 / -1;border-top:3px solid var(--brass)}
  .work{display:flex;flex-direction:column}
  .wi{display:grid;grid-template-columns:auto 1fr auto;align-items:baseline;gap:12px;
    padding:10px 2px;border-top:1px solid var(--grid)}
  .wi:first-child{border-top:0}
  .wi .pri{font:800 11px/1.1 inherit;font-variant-numeric:tabular-nums;white-space:nowrap;
    padding:3px 8px;border-radius:999px}
  .wi .pri.P0{color:var(--p0);background:color-mix(in srgb,var(--p0) 15%,transparent)}
  .wi .pri.P1{color:var(--p1);background:color-mix(in srgb,var(--p1) 16%,transparent)}
  .wi .pri.P2{color:var(--p2);background:color-mix(in srgb,var(--p2) 16%,transparent)}
  .wi .pri.P3{color:var(--p3);background:color-mix(in srgb,var(--p3) 16%,transparent)}
  .wi a.t{color:var(--text);text-decoration:none;font-weight:600;overflow-wrap:anywhere}
  .wi a.t:hover{color:var(--brass);text-decoration:underline}
  .wi .m{color:var(--faint);font-size:12px;white-space:nowrap;text-align:right}
  .wi .m .repo{color:var(--muted)} .wi .m .st{color:var(--brass);font-weight:600}
  .wi .m .due.late{color:var(--p0);font-weight:700}
  /* Jobs in flight: one block per job, its PRs as rows. */
  .job{border-top:1px solid var(--grid);padding-top:10px;margin-top:10px}
  .job h3{margin:0;font-size:15px;display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline}
  .job h3 .jm{font-size:12px;font-weight:500;color:var(--muted)}
  .job h3 .left{font-size:12px;font-weight:700;color:var(--brass)} .job h3 .left.late{color:var(--p0)}
  .job .jl{font-size:12px;color:var(--faint);margin:6px 0 2px}
  .job .wi .pri.open{color:var(--p1);background:color-mix(in srgb,var(--p1) 16%,transparent)}
  .job .wi .pri.draft{color:var(--muted);background:var(--grid)}
  .job .wi .pri.merged{color:var(--p3);background:color-mix(in srgb,var(--p3) 16%,transparent)}
  .tiles{display:flex;flex-wrap:wrap;gap:18px;margin-bottom:14px}
  .tile .n{font-size:24px;font-weight:680;line-height:1.1;font-variant-numeric:tabular-nums}
  .tile .l{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
  svg{display:block;width:100%;height:auto;overflow:visible}
  .axis{fill:var(--faint);font-size:10px}
  .toplist{margin-top:14px;display:flex;flex-direction:column;gap:7px}
  .row{display:grid;grid-template-columns:1fr auto;align-items:center;gap:10px}
  .row .bar{position:relative;height:22px;border-radius:4px;background:var(--grid);overflow:hidden}
  .row .fill{position:absolute;inset:0 auto 0 0;border-radius:4px;opacity:.85}
  .row .lab{position:absolute;left:8px;top:0;height:22px;display:flex;align-items:center;
    font-size:12px;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:calc(100% - 12px)}
  .row .val{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums;text-align:right;min-width:52px}
  .row .val small{color:var(--faint)}
  .empty{color:var(--faint);font-style:italic;padding:18px 0;font-size:13px}
  .fresh{font-size:12px;color:var(--muted);margin:-8px 0 12px}
  .fresh .age.old{color:var(--p0);font-weight:650}
  .fresh.amber{color:var(--p1);font-weight:620}
  .warn{font-size:12px;color:var(--p0);font-weight:600;margin:-6px 0 12px;
    padding:6px 9px;border-radius:8px;background:color-mix(in srgb,var(--p0) 10%,transparent)}
  .tnote{font-size:12px;color:var(--muted);margin:-6px 0 12px;line-height:1.4}
  .weekly{margin:2px 0 2px;padding-top:12px;border-top:1px solid var(--grid)}
  .wlabel{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin-bottom:4px}
  .wmain{font-size:13px;color:var(--muted)}
  .wnum{font-size:20px;font-weight:680;color:var(--text);font-variant-numeric:tabular-nums}
  .wunit{font-size:12px;color:var(--muted)}
  .wpct{font-weight:650;color:var(--text)} .wpct.down{color:var(--p0)}
  .wmuted{color:var(--faint)}
  .wnote{font-size:12px;color:var(--faint);font-style:italic;margin-top:6px;line-height:1.35}
  .clabel{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin:14px 0 4px}
  .cnote{font-size:12px;color:var(--muted);margin:2px 0 10px;line-height:1.4}
  .wbars{display:flex;align-items:flex-end;gap:4px;height:52px;margin-top:10px}
  .wbar{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%}
  .wbar .wbfill{width:100%;border-radius:3px 3px 0 0;min-height:2px}
  .wbar.nodata .wbfill{height:100%;border-radius:3px;
    background:repeating-linear-gradient(45deg,var(--grid),var(--grid) 3px,transparent 3px,transparent 6px)}
  .wblab{font-size:9px;color:var(--faint);margin-top:3px;white-space:nowrap}
  .recent{margin-top:12px;padding-top:12px;border-top:1px solid var(--grid)}
  .tile .n.amber{color:var(--p1)} .tile .n.red{color:var(--p0)}
  .tile .n small{font-size:14px;font-weight:600;color:var(--muted)}
  .meter{margin:2px 0 4px}
  .meter .mtop{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-bottom:4px}
  .meter .mtop b{color:var(--text);font-variant-numeric:tabular-nums}
  .meter .mbar{position:relative;height:12px;border-radius:6px;background:var(--grid);overflow:hidden}
  .meter .mfill{position:absolute;inset:0 auto 0 0;border-radius:6px;background:var(--fd)}
  .meter .mfill.amber{background:var(--p1)} .meter .mfill.red{background:var(--p0)}
  .meter .mtick{position:absolute;top:0;bottom:0;width:1px;background:var(--faint);opacity:.6}
  .kv{display:grid;grid-template-columns:auto 1fr;gap:3px 14px;font-size:13px;color:var(--muted);margin-top:6px}
  .kv b{color:var(--text);font-variant-numeric:tabular-nums;font-weight:650}
  .wi .m .flag{color:var(--p1);font-weight:700}
  table.rtab{border-collapse:collapse;width:100%;font-size:13px;margin-top:6px;font-variant-numeric:tabular-nums}
  table.rtab th,table.rtab td{padding:3px 8px;border-bottom:1px solid var(--grid);text-align:right}
  table.rtab th:first-child,table.rtab td:first-child{text-align:left;overflow-wrap:anywhere}
  table.rtab th{color:var(--muted);font-weight:620;font-size:12px}
  table.rtab tr.grp td{font-weight:700;color:var(--text)}
  .rlist{display:flex;flex-direction:column;gap:6px;margin-top:4px}
  .rrow{display:grid;grid-template-columns:1fr auto;gap:10px;align-items:baseline;font-size:12px}
  .rrow .rt{color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .rrow .rsub{color:var(--faint);font-size:11px}
  .rrow .rv{color:var(--text);font-variant-numeric:tabular-nums;font-weight:650;white-space:nowrap}
  .chg{font-size:13px;color:var(--muted);margin:2px 0}
  .chg b{color:var(--text);font-variant-numeric:tabular-nums}
  .legend{display:flex;gap:14px;font-size:12px;color:var(--muted);margin:10px 0 2px}
  .legend i{display:inline-block;width:12px;height:3px;border-radius:2px;vertical-align:middle;margin-right:5px}
  .tip{position:fixed;pointer-events:none;background:var(--surface);border:1px solid var(--border);
    border-radius:8px;padding:6px 9px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.14);
    opacity:0;transition:opacity .08s;z-index:10;white-space:nowrap}
  .tip b{font-variant-numeric:tabular-nums}
  footer{max-width:1200px;margin:0 auto;padding:4px 16px 32px;color:var(--faint);font-size:12px}
</style>
</head>
<body>
__DAILY__<header>
  <div>
    <h1>OAT Dashboard</h1>
    <div class="sub" id="sub"></div>
  </div>
  <div class="ctl">
    <div class="fontctl">
      <span class="timers" id="timers"></span>
      <button class="refresh" id="refresh" hidden title="Pull GitHub, GoatCounter, Chrome Web Store, the VS Code stores and Fallacy Detector now, then rebuild">Refresh now</button>
      <button id="fdn" title="Smaller text" aria-label="Smaller text">A&minus;</button>
      <button id="fup" title="Larger text" aria-label="Larger text">A+</button>
    </div>
    <ul class="steps" id="steps" hidden aria-live="polite"></ul>
    <div class="rmsg" id="rmsg" aria-live="polite"></div>
  </div>
</header>
<div class="changebar" id="changebar"><span id="chsince"></span><button id="markseen" type="button" hidden title="Save every tile's current number; changes are counted from now on">Mark seen</button><span class="cmsg" id="chmsg" aria-live="polite"></span></div>
<nav class="summary" id="summary" aria-label="Summary"></nav>
<div class="panelbar"><span>Panel details:</span>
  <button id="openall" type="button">Expand all</button>
  <button id="closeall" type="button">Collapse all</button>
</div>
<div class="grid" id="grid"></div>
<footer id="foot"></footer>
<div class="tip" id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('data').textContent);
const tip = document.getElementById('tip');
const fmt = n => n.toLocaleString();
const escH = x => String(x==null?'':x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shortDate = s => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s); return m ? m[2]+'/'+m[3] : s; };
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtDate = s => { const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(s); return m ? MON[+m[2]-1]+' '+(+m[3]) : s; };

// Ages are computed when the page is viewed (the file itself stays deterministic).
function daysAgo(s){ // calendar days between that date and today, local time
  const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(s); if(!m) return null;
  const then=new Date(+m[1],+m[2]-1,+m[3]), now=new Date();
  const today=new Date(now.getFullYear(),now.getMonth(),now.getDate());
  return Math.max(0,Math.round((today-then)/86400000)); }
function ageText(n){ return n===0?'today':n===1?'1 day ago':n+' days ago'; }
function freshLine(html, days, oldAfter){
  const d=document.createElement('div'); d.className='fresh';
  d.innerHTML=html+(days==null?'':` · <span class="age${days>oldAfter?' old':''}">${ageText(days)}</span>`);
  return d; }
function warnLine(text){ const d=document.createElement('div'); d.className='warn'; d.textContent='⚠ '+text; return d; }
function noteLine(html){ const d=document.createElement('div'); d.className='tnote'; d.innerHTML=html; return d; }
// "Updated" line: when this panel's source last refreshed, and how long ago
// (counted when the page is opened). Red once older than its cadence allows.
function updatedLine(iso, cadence, staleHours){
  const d=document.createElement('div'); d.className='fresh upd';
  if(!iso){ d.textContent=`updated: unknown · ${cadence}`; return d; }
  const t=new Date(iso), mins=Math.max(0,Math.round((Date.now()-t)/60000));
  const ago=mins<1?'just now':mins<60?mins+' min ago':mins<48*60?Math.round(mins/60)+' h ago':Math.round(mins/1440)+' days ago';
  const when=t.toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
  d.innerHTML=`updated ${when} · <span class="age${mins>staleHours*60?' old':''}">${ago}</span> · ${cadence}`;
  return d; }
function nextSunday(){ const d=new Date(); d.setDate(d.getDate()+((7-d.getDay())%7||7)); return fmtDate(d.toISOString().slice(0,10)); }

function workPanel(work){
  const items=work.items||[];
  const c=document.createElement('div'); c.className='card wide'; c.id='p-work';
  c.innerHTML=`<h2><span class="dot" style="background:var(--brass)"></span>Work</h2>`+
    `<div class="meta">In progress &amp; Next · from GitHub Project “OAT” · ${items.length} item${items.length===1?'':'s'}</div>`;
  if(!work.cachedAt) c.appendChild(updatedLine(work.updated, 'read at each rebuild (hourly)', 2));
  if(work.cachedAt) c.appendChild(warnLine(`gh couldn't reach the Project at build time — showing the cached list from ${work.cachedAt}`));
  const md=items.filter(i=>i.flag==='maybe done').length, sl=items.filter(i=>i.flag==='stale').length;
  if(md||sl) c.appendChild(noteLine(`<b>${md}</b> maybe done (issue closed or PR merged) · <b>${sl}</b> stale (no change in 14 days). Close them in the Project; the dashboard never changes it.`));
  else if(work.flagsChecked===false) c.appendChild(noteLine('Couldn\u2019t check the linked issues and PRs, so nothing is marked maybe done or stale.'));
  if(!items.length){ const e=document.createElement('div'); e.className='empty'; e.textContent='Nothing in progress or queued.'; c.appendChild(e); return c; }
  // The list is sorted In progress first, then by priority and target date:
  // the first WORK_SHOWN stay in view, the rest fold under Details.
  const wrap=document.createElement('div'); wrap.className='work';
  const rest=document.createElement('div'); rest.className='work';
  const today=new Date().toISOString().slice(0,10);
  items.forEach((it,i)=>{
    const row=document.createElement('div'); row.className='wi';
    const pri=document.createElement('span'); pri.className='pri '+(it.priority||''); pri.textContent=it.priority||'—';
    const a=document.createElement('a'); a.className='t'; a.href=it.url||'#'; a.target='_blank'; a.rel='noopener'; a.textContent=it.title;
    const m=document.createElement('div'); m.className='m';
    let h=`<span class="repo">${it.repo}</span> · <span class="st">${it.status}</span>`;
    if(it.target){ const late=it.target<today; h+=` · <span class="due${late?' late':''}">${fmtDate(it.target)}</span>`; }
    if(it.flag) h+=` · <span class="flag">${it.flag}</span>`;
    m.innerHTML=h;
    row.appendChild(pri); row.appendChild(a); row.appendChild(m);
    (i<WORK_SHOWN?wrap:rest).appendChild(row);
  });
  c.appendChild(wrap);
  if(rest.children.length){
    const n=rest.children.length, d=moreBox('work', `${n} more item${n===1?'':'s'}`);
    d.appendChild(rest); c.appendChild(d);
  }
  return c;
}
const WORK_SHOWN=5;

function lineChart(series, color, {baseline='auto', area=false, labelFmt=fmt, unit=''}={}){
  // Uniform-scaled SVG (no preserveAspectRatio=none, so text isn't stretched).
  const W=400,H=150,padT=16,padB=22,padL=8,padR=10;
  const ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox',`0 0 ${W} ${H}`);
  if(series.length===0) return svg;
  const ys=series.map(d=>d.y);
  let lo=Math.min(...ys), hi=Math.max(...ys);
  if(baseline==='zero'){ lo=0; }
  else { const r=(hi-lo)||Math.max(1,hi*0.1); lo=Math.max(0,lo-r*0.35); hi=hi+r*0.35; }
  if(hi===lo) hi=lo+1;
  const n=series.length;
  const X=i=> padL + (n===1?(W-padL-padR)/2 : i*(W-padL-padR)/(n-1));
  const Y=v=> padT + (1-(v-lo)/(hi-lo))*(H-padT-padB);
  // baseline gridline
  const g=document.createElementNS(ns,'line');
  g.setAttribute('x1',padL);g.setAttribute('x2',W-padR);
  g.setAttribute('y1',H-padB);g.setAttribute('y2',H-padB);
  g.setAttribute('stroke','var(--grid)');g.setAttribute('stroke-width','1');
  svg.appendChild(g);
  if(area){
    const a=document.createElementNS(ns,'path');
    let ap=`M ${X(0)} ${Y(series[0].y)}`; series.forEach((d,i)=>ap+=` L ${X(i)} ${Y(d.y)}`);
    ap+=` L ${X(n-1)} ${H-padB} L ${X(0)} ${H-padB} Z`;
    a.setAttribute('d',ap);a.setAttribute('fill',color);a.setAttribute('opacity','.11');svg.appendChild(a);
  }
  const path=document.createElementNS(ns,'path');
  let p=`M ${X(0)} ${Y(series[0].y)}`; series.forEach((d,i)=>p+=` L ${X(i)} ${Y(d.y)}`);
  path.setAttribute('d',p);path.setAttribute('fill','none');path.setAttribute('stroke',color);
  path.setAttribute('stroke-width','2');path.setAttribute('stroke-linejoin','round');path.setAttribute('stroke-linecap','round');
  svg.appendChild(path);
  // endpoint dots
  [0,n-1].forEach(i=>{ const c=document.createElementNS(ns,'circle');
    c.setAttribute('cx',X(i));c.setAttribute('cy',Y(series[i].y));c.setAttribute('r','3.5');c.setAttribute('fill',color);svg.appendChild(c);});
  // x labels first/last
  const mk=(i,anchor)=>{const t=document.createElementNS(ns,'text');
    t.setAttribute('x',X(i));t.setAttribute('y',H-6);t.setAttribute('class','axis');
    t.setAttribute('text-anchor',anchor);t.textContent=shortDate(series[i].x);svg.appendChild(t);};
  mk(0,'start'); if(n>1) mk(n-1,'end');
  // value label on last point
  const vt=document.createElementNS(ns,'text');
  vt.setAttribute('x',X(n-1));vt.setAttribute('y',Math.max(11,Y(series[n-1].y)-7));
  vt.setAttribute('text-anchor','end');vt.setAttribute('fill',color);
  vt.setAttribute('font-size','11');vt.setAttribute('font-weight','650');
  vt.textContent=labelFmt(series[n-1].y);svg.appendChild(vt);
  // hover crosshair + marker
  const cross=document.createElementNS(ns,'line');
  cross.setAttribute('stroke','var(--faint)');cross.setAttribute('stroke-width','1');cross.setAttribute('opacity','0');svg.appendChild(cross);
  const hv=document.createElementNS(ns,'circle');hv.setAttribute('r','4');hv.setAttribute('fill',color);
  hv.setAttribute('stroke','var(--surface)');hv.setAttribute('stroke-width','1.5');hv.setAttribute('opacity','0');svg.appendChild(hv);
  svg.addEventListener('pointermove',e=>{
    const r=svg.getBoundingClientRect(); const rel=(e.clientX-r.left)/r.width*W;
    let bi=0,bd=1e9;series.forEach((d,i)=>{const dd=Math.abs(X(i)-rel);if(dd<bd){bd=dd;bi=i;}});
    const cx=X(bi),cy=Y(series[bi].y);
    cross.setAttribute('x1',cx);cross.setAttribute('x2',cx);cross.setAttribute('y1',padT);cross.setAttribute('y2',H-padB);cross.setAttribute('opacity','1');
    hv.setAttribute('cx',cx);hv.setAttribute('cy',cy);hv.setAttribute('opacity','1');
    tip.innerHTML=`${series[bi].x}<br><b>${labelFmt(series[bi].y)}</b>${unit?' '+unit:''}`;
    tip.style.left=(e.clientX+12)+'px';tip.style.top=(e.clientY-10)+'px';tip.style.opacity=1;
  });
  svg.addEventListener('pointerleave',()=>{tip.style.opacity=0;cross.setAttribute('opacity','0');hv.setAttribute('opacity','0');});
  return svg;
}

function topList(items, color, valFmt){
  const wrap=document.createElement('div'); wrap.className='toplist';
  if(!items.length){ const e=document.createElement('div'); e.className='empty'; e.textContent='No data yet.'; wrap.appendChild(e); return wrap; }
  const max=Math.max(...items.map(i=>i.value),1);
  items.forEach(it=>{
    const row=document.createElement('div'); row.className='row';
    const bar=document.createElement('div'); bar.className='bar';
    const fill=document.createElement('div'); fill.className='fill';
    fill.style.width=Math.max(2,it.value/max*100)+'%'; fill.style.background=color;
    const lab=document.createElement('div'); lab.className='lab'; lab.textContent=it.label; lab.title=it.label;
    bar.appendChild(fill); bar.appendChild(lab);
    const val=document.createElement('div'); val.className='val';
    val.innerHTML = (valFmt?valFmt(it.value):fmt(it.value)) + (it.sub?` <small>${it.sub}</small>`:'');
    row.appendChild(bar); row.appendChild(val); wrap.appendChild(row);
  });
  return wrap;
}

function tiles(defs){
  const w=document.createElement('div'); w.className='tiles';
  defs.forEach(d=>{ if(d.v==null) return;
    const t=document.createElement('div'); t.className='tile';
    t.innerHTML=`<div class="n">${d.v}</div><div class="l">${d.l}</div>`; w.appendChild(t); });
  return w;
}

function weekBars(items, color, unit, tip){
  const wrap=document.createElement('div'); wrap.className='wbars';
  const max=Math.max(1, ...items.map(i=>i.value||0));
  items.forEach(it=>{
    const col=document.createElement('div'); col.className='wbar'+(it.hasData===false?' nodata':'');
    const bar=document.createElement('div'); bar.className='wbfill';
    if(it.hasData!==false){ bar.style.height=Math.max(2,(it.value/max)*100)+'%'; bar.style.background=color; }
    bar.title=tip?tip(it):(it.hasData===false?'7 days to '+it.label+': no data':'7 days to '+it.label+': '+fmt(it.value)+(unit?' '+unit:''));
    const lab=document.createElement('div'); lab.className='wblab'; lab.textContent=it.label;
    col.appendChild(bar); col.appendChild(lab); wrap.appendChild(col);
  });
  return wrap;
}
function weeklyBlock(w, color, label, unit, {gain=false}={}){
  const box=document.createElement('div'); box.className='weekly';
  box.innerHTML=`<div class="wlabel">This week · ${label}</div>`;
  // Bars: one per 7 days, labelled by the last day of the 7.
  const barNote=`Bars: ${unit} per 7 days, labelled with each week's last day.`;
  if(!w || !w.ok){
    const n=document.createElement('div'); n.className='wnote'; n.textContent=(w&&w.reason)||'no data'; box.appendChild(n);
    return box;
  }
  const tw=w.thisWeek, lw=w.lastWeek;
  if(w.partial){
    const main=document.createElement('div'); main.className='wmain';
    main.innerHTML=`<span class="wnum">${fmt(tw)}</span> <span class="wunit">${unit} in ${w.partial.days} day${w.partial.days===1?'':'s'} (${fmtDate(w.partial.since)} onward)</span> · <span class="wmuted">not a full week yet — first full week ends ${fmtDate(w.partial.fullWeek)}</span>`;
    box.appendChild(main);
    if(w.bars && w.bars.items && w.bars.items.length){ box.appendChild(weekBars(w.bars.items, color, unit));
      const n=document.createElement('div'); n.className='wnote'; n.textContent=barNote+(w.bars.note?' '+w.bars.note:''); box.appendChild(n); }
    return box;
  }
  let delta;
  if(w.pct!=null){ const s=w.pct>0?'+':''; delta=`<span class="wpct${w.down25?' down':''}">${s}${w.pct}%</span> vs the 7 days before (${fmt(lw)} ${unit})`; }
  else if(lw!=null){ delta=`<span class="wmuted">the 7 days before: ${fmt(lw)} ${unit}; no % change</span>`; }
  else { delta=`<span class="wmuted">no prior full week to compare yet</span>`; }
  const main=document.createElement('div'); main.className='wmain';
  // gain: the number is an increase in a running total (LinkedIn); otherwise it's a 7-day count.
  main.innerHTML=gain?`<span class="wnum">${tw>0?'+':''}${fmt(tw)}</span> <span class="wunit">${unit} gained in the last 7 days</span> · ${delta}`
                     :`<span class="wnum">${fmt(tw)}</span> <span class="wunit">${unit} in the last 7 days</span> · ${delta}`;
  box.appendChild(main);
  if(w.bars && w.bars.ok && w.bars.items.length){
    box.appendChild(weekBars(w.bars.items, color, unit));
    const n=document.createElement('div'); n.className='wnote'; n.textContent=barNote+(w.bars.note?' '+w.bars.note:''); box.appendChild(n);
  } else if(w.bars && w.bars.reason){
    const n=document.createElement('div'); n.className='wnote'; n.textContent='8-week chart: '+w.bars.reason; box.appendChild(n);
  }
  return box;
}
function recentBlock(r){
  const box=document.createElement('div'); box.className='recent';
  box.innerHTML=`<div class="wlabel">New posts (last 30 days) · impressions in each post's first 7 days</div>`;
  if(!r || !r.ok){ const n=document.createElement('div'); n.className='wnote'; n.textContent=(r&&r.reason)||'no data'; box.appendChild(n); return box; }
  const list=document.createElement('div'); list.className='rlist';
  r.posts.forEach(p=>{
    const row=document.createElement('div'); row.className='rrow';
    const t=document.createElement('span'); t.className='rt'; t.textContent=p.title; t.title=p.title+' ('+p.published+')';
    const v=document.createElement('span'); v.className='rv';
    if(p.first7!=null){ v.textContent=fmt(p.first7); } else { v.innerHTML=`<span class="rsub">${p.note||'—'}</span>`; }
    row.appendChild(t); row.appendChild(v); list.appendChild(row);
  });
  box.appendChild(list); return box;
}

// Details: which panels are open, remembered in this browser. Closed by default.
const OPEN_KEY='oat-dash-open';
let OPEN={};
try{ OPEN=JSON.parse(localStorage.getItem(OPEN_KEY)||'{}')||{}; }catch(e){ OPEN={}; }
function saveOpen(){ try{ localStorage.setItem(OPEN_KEY, JSON.stringify(OPEN)); }catch(e){} }
function moreBox(id, hint){
  const d=document.createElement('details'); d.className='more'; d.dataset.panel=id;
  const s=document.createElement('summary');
  s.innerHTML='<b>Details</b>'+(hint?`<span class="hint">${hint}</span>`:'');
  d.appendChild(s);
  d.open=!!OPEN[id];
  d.addEventListener('toggle',()=>{ if(d.open) OPEN[id]=true; else delete OPEN[id]; saveOpen(); });
  return d;
}

// A panel: header, meta, freshness lines, warnings and headline numbers stay
// in view; the weekly block, charts, lists and long notes go under Details.
// `head` = nodes that stay in view after the numbers. Warning lines in `post`
// stay in view too; the rest of `post` folds with the charts.
function card({id,name,color,meta,updated,pre,tileDefs,head,post,series,seriesLabelFmt,chartOpts,chartLabel,chartNote,top,topLabel,topValFmt,empty,emptyMsg,extra,after,hint}){
  const c=document.createElement('div'); c.className='card';
  if(id) c.id='p-'+id;
  c.innerHTML=`<h2><span class="dot" style="background:${color}"></span>${name}</h2>`+
              (meta?`<div class="meta">${meta}</div>`:'');
  (updated||[]).forEach(n=>c.appendChild(n));
  (pre||[]).forEach(n=>c.appendChild(n));
  if(tileDefs && tileDefs.length) c.appendChild(tiles(tileDefs));
  (head||[]).forEach(n=>c.appendChild(n));
  const det=moreBox(id||name, hint);
  (post||[]).forEach(n=>(n.classList&&n.classList.contains('warn')?c:det).appendChild(n));
  if(extra) det.appendChild(extra);
  if(empty){ const e=document.createElement('div'); e.className='empty'; e.textContent=emptyMsg; c.appendChild(e); }
  else{
    const cap=(cls,t)=>{ const d=document.createElement('div'); d.className=cls; d.innerHTML=t; return d; };
    if(series && series.length){
      if(chartLabel) det.appendChild(cap('clabel',chartLabel));
      det.appendChild(lineChart(series,color,Object.assign({labelFmt:seriesLabelFmt},chartOpts||{})));
    }
    if(chartNote) det.appendChild(chartNote.nodeType?chartNote:cap('cnote',chartNote));
    if(top!==null){ if(topLabel) det.appendChild(cap('clabel',topLabel)); det.appendChild(topList(top||[],color,topValFmt)); }
    if(after) det.appendChild(after);
  }
  if(det.children.length>1) c.appendChild(det);
  return c;
}

// Summary tiles, one per panel, filled in as each panel is built and drawn
// above the panels at the end. A tile: name, one big number, an optional
// second line, the week-over-week change, a warning, and a sparkline or meter.
const SUMMARY=[];
function sumTile(o){ SUMMARY.push(o); }
function spark(series, color){
  const pts=(series||[]).slice(-30).map(d=>d.y).filter(v=>v!=null);
  if(pts.length<2) return null;
  const ns='http://www.w3.org/2000/svg', W=100, H=26;
  const svg=document.createElementNS(ns,'svg'); svg.setAttribute('class','spark');
  svg.setAttribute('viewBox',`0 0 ${W} ${H}`); svg.setAttribute('preserveAspectRatio','none');
  svg.setAttribute('aria-hidden','true');
  const lo=Math.min(0,...pts), hi=Math.max(...pts), span=(hi-lo)||1, n=pts.length;
  const X=i=>i*W/(n-1), Y=v=>H-1-(v-lo)/span*(H-3);
  const line=pts.map((v,i)=>`${i?'L':'M'} ${X(i).toFixed(2)} ${Y(v).toFixed(2)}`).join(' ');
  const mk=(d,attrs)=>{ const p=document.createElementNS(ns,'path'); p.setAttribute('d',d);
    for(const k in attrs) p.setAttribute(k,attrs[k]); svg.appendChild(p); };
  mk(`${line} L ${W} ${H} L 0 ${H} Z`,{fill:color,opacity:'.14'});
  mk(line,{fill:'none',stroke:color,'stroke-width':'1.6','vector-effect':'non-scaling-stroke',
           'stroke-linejoin':'round','stroke-linecap':'round'});
  return svg;
}
// "+12% vs the 7 days before", from a panel's weekly block, or null.
function weekDelta(w){
  if(!w || !w.ok || w.partial || w.pct==null) return null;
  return `<span class="wpct${w.down25?' down':''}">${w.pct>0?'+':''}${w.pct}%</span> vs the 7 days before`;
}
// 7-day sums from a daily series ending at its last day: this week, the week
// before (null without 14 days of data) and the % change, shaped like weekDelta's input.
function week7(vals){
  const n=vals.length; if(n<7) return null;
  const sum=a=>a.reduce((x,y)=>x+(y||0),0);
  const tw=sum(vals.slice(-7)), lw=n>=14?sum(vals.slice(-14,-7)):null;
  const pct=lw?Math.round((tw-lw)/Math.abs(lw)*1000)/10:null;
  return {ok:true,thisWeek:tw,lastWeek:lw,pct,down25:pct!=null&&pct<-25};
}
// The delta line when the % can't be computed: say what the week before was.
function weekDeltaOr(w, unit){
  const d=weekDelta(w); if(d) return d;
  if(w && w.ok && w.lastWeek!=null) return `the 7 days before: <b>${fmt(w.lastWeek)}</b>${unit?' '+unit:''}`;
  return null;
}
const BUILDING='7-day change: building';
// Tile footer: "Updates hourly · last pulled 8:41 AM CT", in Chicago time,
// from DATA.pulls (the timer's schedule and the last successful fetch).
const CT_TIME=new Intl.DateTimeFormat('en-US',{timeZone:'America/Chicago',hour:'numeric',minute:'2-digit',hour12:true});
const CT_DAY=new Intl.DateTimeFormat('en-US',{timeZone:'America/Chicago',month:'short',day:'numeric'});
const CT_KEY=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Chicago',year:'numeric',month:'2-digit',day:'numeric'});
function ctWhen(iso){
  if(!iso) return 'never';
  if(/^\d{4}-\d{2}-\d{2}$/.test(iso)){   // a date with no time
    const [y,m,d]=iso.split('-').map(Number);
    return new Date(Date.UTC(y,m-1,d,12)).toLocaleDateString('en-US',{timeZone:'UTC',month:'short',day:'numeric'});
  }
  const t=new Date(iso); if(isNaN(t)) return 'unknown';
  const same=CT_KEY.format(t)===CT_KEY.format(new Date());
  return (same?'':CT_DAY.format(t)+', ')+CT_TIME.format(t)+' CT';
}
function pullFooter(p){
  if(p && p.export) return `<div class="sf">From your LinkedIn export · last downloaded ${p.downloaded?fmtDate(p.downloaded):'never'}</div>`;
  if(!p || !p.every) return '';
  const lead=`${p.verb||'Updates'} ${p.every}`;
  if(p.failedAt) return `<div class="sf bad" title="Last attempt failed ${ctWhen(p.failedAt)}">${lead} · last pull failed · last good ${ctWhen(p.last)}</div>`;
  return `<div class="sf">${lead} · last pulled ${ctWhen(p.last)}</div>`;
}
// A tile's change since the baseline: classes for the glow and a line
// "▲ +12 · 0.5/h" (DATA.changes, from tile_changes.py at build time).
function changeOf(id){ return ((DATA.changes||{}).tiles||{})[id]||null; }
function changeLine(c){
  if(!c) return '';
  if(c.state==='new') return '<div class="sc new">new since Mark seen</div>';
  if(c.state!=='changed') return '';
  return `<div class="sc" title="${c.metric}: ${c.deltaText} (${c.good?'good':'bad'} direction)"><span class="ar">${c.direction==='up'?'▲':'▼'}</span> ${c.deltaText} <span class="rt">· ${c.rateText}</span></div>`;
}
function renderChangeBar(){
  const ch=DATA.changes, el=document.getElementById('chsince');
  if(!ch){ el.textContent=''; return; }
  el.textContent=ch.source==='mark'?'Changes since '+ctWhen(ch.since):'Changes since 24 h ago (no Mark seen yet)';
}
function renderSummary(){
  const box=document.getElementById('summary'); box.innerHTML='';
  renderChangeBar();
  const any=SUMMARY.some(s=>{ const c=changeOf(s.id); return c&&c.state==='changed'; });
  box.classList.toggle('anychg',any);
  SUMMARY.forEach(s=>{
    const a=document.createElement('a'); a.className='stile'+(s.warn&&s.warn.level==='red'?' red':'');
    const pid=s.panel||s.id;
    a.href='#p-'+pid; a.style.setProperty('--c',s.color);
    a.title=`${s.name}: open the details`;
    let h=`<div class="sh"><span class="dot" style="background:${s.color}"></span><span class="nm">${s.name}</span></div>`;
    h+=`<div class="sn${s.level?' '+s.level:''}">${s.big==null?'—':s.big}</div><div class="sl">${s.label||''}</div>`;
    if(s.second) h+=`<div class="s2">${s.second}</div>`;
    if(s.third) h+=`<div class="s2">${s.third}</div>`;
    // rows: [{k, v, title}] or [{h}]; k, h and title are plain text (page
    // paths and referrer names come from the web), v is the tile's own HTML.
    if(s.rows&&s.rows.length) h+='<div class="srows">'+s.rows.map(r=>r.h!=null?`<span class="h">${escH(r.h)}</span>`
      :`<span class="k" title="${escH(r.title||r.k)}">${escH(r.k)}</span><span class="v">${r.v}</span>`).join('')+'</div>';
    if(s.delta) h+=`<div class="sd">${s.delta}</div>`;
    if(s.warn) h+=`<div class="sw ${s.warn.level}">${s.warn.level==='red'?'✗':'⚠'} ${s.warn.text}</div>`;
    const c=changeOf(s.id);
    if(c&&c.state==='changed') a.classList.add('chg','pulse',c.good?'good':'bad',c.bucket);
    else a.classList.add('unchg');
    h+=changeLine(c);
    a.innerHTML=h;
    if(s.series){ const sv=spark(s.series, s.color); if(sv) a.appendChild(sv); }
    if(s.meter){ const m=document.createElement('div'); m.className='smeter';
      m.innerHTML=`<i class="${s.meter.level||''}" style="width:${Math.max(0,Math.min(100,s.meter.pct))}%"></i>`; a.appendChild(m); }
    const pf=pullFooter((DATA.pulls||{})[s.id]); if(pf) a.insertAdjacentHTML('beforeend',pf);
    a.addEventListener('click',e=>{
      const p=document.getElementById('p-'+pid); if(!p) return;
      e.preventDefault();
      const d=p.querySelector('details.more'); if(d && !d.open) d.open=true;
      p.scrollIntoView({behavior:'smooth',block:'start'});
      try{ history.replaceState(null,'','#p-'+pid); }catch(err){}
    });
    box.appendChild(a);
  });
}

const C={github:getComputedStyle(document.documentElement).getPropertyValue('--github').trim(),
         linkedin:getComputedStyle(document.documentElement).getPropertyValue('--linkedin').trim(),
         substack:getComputedStyle(document.documentElement).getPropertyValue('--substack').trim(),
         site:getComputedStyle(document.documentElement).getPropertyValue('--site').trim(),
         cws:getComputedStyle(document.documentElement).getPropertyValue('--cws').trim(),
         mkt:getComputedStyle(document.documentElement).getPropertyValue('--mkt').trim(),
         ovsx:getComputedStyle(document.documentElement).getPropertyValue('--ovsx').trim(),
         fd:getComputedStyle(document.documentElement).getPropertyValue('--fd').trim()};

document.getElementById('sub').textContent=`Jobs · Money · Ghost Tracker · GitHub · LinkedIn · Substack · Site · Newsletter · Chrome Web Store · Cheatsheets · Fallacy Detector — data through ${DATA.generated}`;
const grid=document.getElementById('grid');

grid.appendChild(workPanel(DATA.work||{items:[]}));

// Jobs in flight (jobs_progress.py): for each job in ~/oat-data/stats/jobs.json,
// the PRs waiting on a merge, the PRs merged since the job started, its open
// items on the OAT board, and the days left when it has a due date.
// Days left are counted when the page is opened, in Chicago time.
function dueLeft(due){
  if(!due) return null;
  const [y,m,d]=due.split('-').map(Number);
  const [ty,tm,td]=CT_KEY.format(new Date()).split('-').map(Number);
  return Math.round((Date.UTC(y,m-1,d)-Date.UTC(ty,tm-1,td))/86400000);
}
function leftText(n){ return n==null?'':n<0?`${-n} day${n===-1?'':'s'} past due`:n===0?'due today':`${n} day${n===1?'':'s'} left`; }
function jobsPanel(J){
  const jobs=J.jobs||[];
  const c=document.createElement('div'); c.className='card wide'; c.id='p-jobs';
  const waiting=jobs.reduce((a,j)=>a+j.waiting,0), merged=jobs.reduce((a,j)=>a+j.merged.length,0);
  c.innerHTML=`<h2><span class="dot" style="background:var(--brass)"></span>Jobs in flight</h2>`+
    `<div class="meta">${jobs.length} job${jobs.length===1?'':'s'} from <code>~/oat-data/stats/jobs.json</code> · pull requests read from GitHub at each rebuild (hourly)</div>`;
  if(J.fetched && !J.cached) c.appendChild(updatedLine(J.fetched, 'read at each rebuild (hourly)', 2));
  if(J.cached && jobs.length) c.appendChild(warnLine(`gh couldn't reach GitHub for every repo at build time — showing the last good answer${J.fetched?' from '+new Date(J.fetched).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}):''}`));
  if(J.problem) c.appendChild(warnLine(J.problem));
  if(!jobs.length){
    const e=document.createElement('div'); e.className='empty';
    e.innerHTML='No jobs listed. Make <code>~/oat-data/stats/jobs.json</code> like this, then Refresh now:<pre>{"jobs": [{"name": "Draftsman 1.0", "repos": ["draftsman"], "since": "2026-12-21", "due": "2027-01-12"}]}</pre>See jobs_progress.py for every field.';
    c.appendChild(e); return c;
  }
  c.appendChild(tiles([{l:'PRs waiting on your merge',v:fmt(waiting)},{l:'PRs merged since each job started',v:fmt(merged)}]));
  const det=moreBox('jobs', 'merged PRs per job');
  const prRow=(r,kind)=>{
    const row=document.createElement('div'); row.className='wi';
    const tag=document.createElement('span'); tag.className='pri '+kind;
    tag.textContent=kind==='merged'?'merged':kind==='draft'?'draft':'open';
    const a=document.createElement('a'); a.className='t'; a.href=r.url||'#'; a.target='_blank'; a.rel='noopener'; a.textContent=r.title;
    const m=document.createElement('div'); m.className='m';
    m.innerHTML=`<span class="repo">${escH(r.repo)} #${escH(r.number)}</span> · `+(kind==='merged'
      ?`merged ${escH(ctWhen(r.merged))}`:(r.ageDays==null?'open':r.ageDays===0?'opened today':`open ${r.ageDays} day${r.ageDays===1?'':'s'}`));
    row.appendChild(tag); row.appendChild(a); row.appendChild(m); return row;
  };
  jobs.forEach(j=>{
    const head=(box)=>{
      const b=document.createElement('div'); b.className='job';
      const left=dueLeft(j.due);
      b.innerHTML=`<h3>${escH(j.name)} <span class="jm">${j.repos.map(escH).join(', ')}${j.since?' · since '+escH(fmtDate(j.since)):''}${j.match&&j.match.length?' · PRs naming '+j.match.map(w=>'“'+escH(w)+'”').join(' or '):''}</span>`+
        (j.due?` <span class="left${left!=null&&left<=7?' late':''}">${escH(leftText(left))} · ${escH(fmtDate(j.due))}</span>`:'')+'</h3>';
      return b;
    };
    const b=head();
    const sub=document.createElement('div'); sub.className='jl';
    sub.textContent=`${j.waiting} waiting on your merge`+(j.drafts?` · ${j.drafts} draft${j.drafts===1?'':'s'}`:'')+
      ` · ${j.merged.length} merged`+` · ${j.board} open on the board`+(j.never&&j.never.length?` · never read: ${j.never.join(', ')}`:'');
    b.appendChild(sub);
    const w=document.createElement('div'); w.className='work';
    j.open.forEach(r=>w.appendChild(prRow(r, r.draft?'draft':'open')));
    if(!j.open.length){ const e=document.createElement('div'); e.className='jl'; e.textContent='No open pull requests.'; w.appendChild(e); }
    b.appendChild(w); c.appendChild(b);
    if(j.merged.length){
      const mb=head(); const mw=document.createElement('div'); mw.className='work';
      j.merged.forEach(r=>mw.appendChild(prRow(r,'merged'))); mb.appendChild(mw); det.appendChild(mb);
    }
  });
  if(det.children.length>1) c.appendChild(det);
  return c;
}
grid.appendChild(jobsPanel(DATA.jobs||{jobs:[]}));
(function(){
  const J=DATA.jobs||{jobs:[]}, jobs=J.jobs||[];
  const waiting=jobs.reduce((a,j)=>a+j.waiting,0), merged=jobs.reduce((a,j)=>a+j.merged.length,0);
  const rows=jobs.map(j=>{ const left=dueLeft(j.due);
    return {k:j.name, v:`${j.waiting} · ${j.merged.length}`+(j.due?` · ${left<0?'late':left+'d'}`:''),
            title:`${j.name}: ${j.waiting} waiting on your merge, ${j.merged.length} merged`+(j.due?`, ${leftText(left)} (${fmtDate(j.due)})`:'')}; });
  if(rows.length) rows.unshift({h:'job · waiting · merged · days left'});
  const soon=jobs.filter(j=>j.due&&dueLeft(j.due)<=7&&(j.waiting||j.board));
  let warn=null;
  if(J.problem && !jobs.length) warn={level:'amber',text:'no job list yet'};
  else if(soon.length) warn={level:'red',text:soon.map(j=>`${j.name}: ${leftText(dueLeft(j.due))}`).join(' · ')};
  else if(J.cached && jobs.length) warn={level:'amber',text:'cached: gh unreachable'};
  else if(J.problem) warn={level:'amber',text:'job list has skipped entries'};
  sumTile({id:'jobs',name:'Jobs in flight',color:getComputedStyle(document.documentElement).getPropertyValue('--brass').trim(),
    big:jobs.length?fmt(waiting):null,label:jobs.length?'PRs waiting on your merge':'no jobs listed',
    second:jobs.length?`<b>${fmt(merged)}</b> merged since the jobs started · <b>${jobs.length}</b> job${jobs.length===1?'':'s'}`:null,
    rows,warn});
})();
(function(){
  const w=DATA.work||{items:[]}, items=w.items||[], today=new Date().toISOString().slice(0,10);
  const prog=items.filter(i=>i.status==='In progress').length, late=items.filter(i=>i.target&&i.target<today).length;
  const hi=items.filter(i=>i.priority==='P0'||i.priority==='P1').length;
  const md=items.filter(i=>i.flag==='maybe done').length, sl=items.filter(i=>i.flag==='stale').length;
  sumTile({id:'work',name:'Work',color:getComputedStyle(document.documentElement).getPropertyValue('--brass').trim(),
    big:fmt(items.length)+(md?` <small>· ${md} maybe done</small>`:''),label:'open · in progress &amp; next',
    second:`<b>${prog}</b> in progress · <b>${hi}</b> P0/P1`+(sl?` · <b>${sl}</b> stale`:''),
    warn:late?{level:'red',text:`${late} past target date`}:w.cachedAt?{level:'amber',text:'cached list: gh unreachable'}:null});
})();

// Money: Ghost Tracker on Stripe (read-only key) and Buy Me a Coffee through
// the bmc-webhook Worker (oat-tools #87). Headline = both, last 7 days, when
// they're in the same currency. Zero is a real number here. A missing key or
// token is a red ✗, logged by its pull.
(function(){
  const s=DATA.stripe||{status:'no-key'}, b=DATA.bmc||{status:'no-key'}, name='Money';
  const meta='Ghost Tracker: Stripe charges (read-only key) · Buy Me a Coffee: webhooks via the bmc-webhook Worker · both hourly';
  const when=iso=>new Date(iso).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
  const money=(c,cur)=>{ cur=(cur||'USD').toUpperCase(); return c==null?'—':(cur==='USD'?'$':'')+(c/100).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+(cur==='USD'?'':' '+cur); };
  const upd=[], pre=[];
  const xline=t=>{ const x=document.createElement('div'); x.className='xline'; x.textContent=t; return x; };
  if(s.status==='no-key'){
    pre.push(xline('✗ No Stripe read key in the keyring'+(s.noKeySince?' since '+when(s.noKeySince):'')+' — Ghost Tracker revenue is not being pulled'));
    pre.push(noteLine('Add it with <code>secret-tool store --label="OAT stats Stripe read-only key" service oat-stats account stripe-read-key</code> (a restricted key: Charges Read, Customers Read, nothing else).'));
  } else upd.push(updatedLine(s.fetched, 'Stripe: hourly', 2));
  if(s.status==='error') pre.push(warnLine(`last Stripe pull failed (${s.error})${s.allTime?' — showing the last good numbers':''}`));
  if(b.status==='no-key'){
    pre.push(xline('✗ No Buy Me a Coffee Worker read token in the keyring'+(b.noKeySince?' since '+when(b.noKeySince):'')+' — supporters are not being pulled'));
    pre.push(noteLine('The token is the bmc-webhook Worker’s READ_TOKEN; keyring: <code>service oat-stats account bmc-read-token</code>. See bmc_stats.py.'));
  } else upd.push(updatedLine(b.fetched, 'Buy Me a Coffee: hourly', 2));
  if(b.status==='error') pre.push(warnLine(`last Buy Me a Coffee pull failed (${b.error})${b.allTime?' — showing the last good numbers':''}`));
  const red=[s.status==='no-key'?'no Stripe key':null, b.status==='no-key'?'no BMC token':null].filter(Boolean);
  const amber=[s.status==='error'?'Stripe pull failed':null, b.status==='error'?'BMC pull failed':null].filter(Boolean);
  const warn=red.length?{level:'red',text:red.join(' · ')}:amber.length?{level:'amber',text:amber.join(' · ')}:null;
  const sOk=!!s.allTime, bOk=!!b.allTime;
  if(!sOk && !bOk){
    sumTile({id:'money',name,color:C.substack,big:null,label:'no numbers yet',warn});
    grid.appendChild(card({id:'money',name,color:C.substack,meta,updated:upd,pre,tileDefs:[],empty:true,
      emptyMsg:'No money numbers yet — run stripe_stats.py and bmc_stats.py (see the stats-scraper README).'}));
    return;
  }
  const sCur=(s.currency||'usd').toUpperCase(), bCur=(b.currency||'USD').toUpperCase();
  const same=!sOk||!bOk||sCur===bCur, cur=sOk?sCur:bCur;
  const wk=(sOk?s.week.revenue:0)+(bOk&&same?b.week.amount:0);
  const pw=(sOk?(s.prevWeek||{}).revenue||0:0)+(bOk&&same?(b.prevWeek||{}).amount||0:0);
  const w={ok:true,thisWeek:wk,lastWeek:pw,pct:pw?Math.round((wk-pw)/pw*1000)/10:null}; w.down25=w.pct!=null&&w.pct<-25;
  const sLine=sOk?`Ghost Tracker <b>${money(s.week.revenue,sCur)}</b> · <b>${fmt(s.week.customers)}</b> paying`:'Ghost Tracker —';
  const bLine=bOk?`BMC <b>${money(b.week.amount,bCur)}</b> · <b>${fmt(b.week.supporters)}</b> supporter${b.week.supporters===1?'':'s'}`:'BMC —';
  const atLine=[sOk?`GT <b>${money(s.allTime.revenue,sCur)}</b> from <b>${fmt(s.allTime.customers)}</b>`:null,
                bOk?`BMC <b>${money(b.allTime.amount,bCur)}</b> from <b>${fmt(b.allTime.supporters)}</b> since ${fmtDate(b.trackingSince)}`:null].filter(Boolean).join(' · ');
  // Daily revenue: Stripe's 30 days (BMC payments are few; they're in the numbers, not the line).
  const series=sOk?(s.daily||[]).map(d=>({x:d.day,y:d.revenue/100})):null;
  sumTile({id:'money',name,color:C.substack,big:money(wk,cur),label:'received · last 7 days'+(same?'':' (Ghost Tracker only: currencies differ)'),
    second:sLine+' · '+bLine, third:'All time: '+atLine,
    delta:weekDelta(w)||`the 7 days before: <b>${money(pw,cur)}</b>`,series,warn});
  const tdefs=[];
  if(sOk) tdefs.push({l:'Ghost Tracker · last 7 days',v:money(s.week.revenue,sCur)},{l:'Ghost Tracker paying · 7 days',v:fmt(s.week.customers)},
                     {l:'Ghost Tracker · all time',v:money(s.allTime.revenue,sCur)},{l:'Ghost Tracker paying · all time',v:fmt(s.allTime.customers)});
  if(bOk) tdefs.push({l:'Buy Me a Coffee · last 7 days',v:money(b.week.amount,bCur)},{l:'BMC supporters · 7 days',v:fmt(b.week.supporters)},
                     {l:'Buy Me a Coffee · since '+fmtDate(b.trackingSince),v:money(b.allTime.amount,bCur)},{l:'BMC supporters · since '+fmtDate(b.trackingSince),v:fmt(b.allTime.supporters)});
  const notes=[];
  if(sOk){ const other=Object.entries(s.otherCurrencies||{});
    notes.push(`Ghost Tracker: charges that succeeded and weren't fully refunded, net of partial refunds; paying = distinct Stripe customers (or billing emails). Everything in this Stripe account counts as Ghost Tracker.${other.length?' Other currencies, all time: '+other.map(([k,v])=>`${(v/100).toFixed(2)} ${k.toUpperCase()}`).join(', ')+' (not in the totals).':''}`); }
  if(bOk){ const ev=b.events||{};
    notes.push(`Buy Me a Coffee: live payments not refunded, as the webhooks reported them since ${fmtDate(b.trackingSince)} (webhooks don't replay older ones); supporters = distinct BMC supporter ids. Active memberships: <b>${fmt(b.members||0)}</b>. Deliveries: <b>${fmt(ev.live||0)}</b> live${ev.lastLive?' (last '+when(ev.lastLive)+')':''}, <b>${fmt(ev.test||0)}</b> test${ev.lastTest?' (last '+when(ev.lastTest)+')':''}.`); }
  const post=notes.map(n=>noteLine(n));
  grid.appendChild(card({id:'money',name,color:C.substack,meta,updated:upd,pre,hint:'revenue per day, notes',
    tileDefs:tdefs, post, series:series||[],seriesLabelFmt:v=>money(Math.round(v*100),sCur),
    chartOpts:{baseline:'zero',area:true,unit:sCur},chartLabel:series?'Ghost Tracker revenue per day · last 30 days · '+sCur:null,top:null}));
})();

// Ghost Tracker usage: counts from its Web App's token-guarded stats
// endpoint (ghost_tracker_stats.py, hourly). Opens never include Apple's
// automatic fetches, which are counted apart. Zero is a real number here.
// A missing token file or config is a red ✗, logged once by its pull.
(function(){
  const t=DATA.gt||{status:'no-token'}, name='Ghost Tracker', color=getComputedStyle(document.documentElement).getPropertyValue('--gt').trim()||C.substack;
  const meta='Usage from the Web App’s read-only stats endpoint (counts only) · hourly · days in Chicago time';
  const when=iso=>new Date(iso).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
  const upd=[], pre=[];
  const xline=x=>{ const d=document.createElement('div'); d.className='xline'; d.textContent=x; return d; };
  if(t.status==='no-token'){
    pre.push(xline('✗ '+(t.why||'No stats token file')+(t.noTokenSince?' — since '+when(t.noTokenSince):'')+' — usage is not being pulled'));
    pre.push(noteLine('Set up: <code>(umask 077; openssl rand -hex 32 &gt; ~/.ghost-tracker-stats-token)</code>, paste the same value into the Web App’s Script Property <code>STATS_TOKEN</code>, deploy it (<code>npm run deploy</code> in ghost-tracker), then Refresh now. Details: ghost-tracker docs/dashboard-stats.md.'));
  } else upd.push(updatedLine(t.fetched, 'Ghost Tracker: hourly', 2));
  if(t.status==='error') pre.push(warnLine(`last Ghost Tracker pull failed (${t.error})${t.allTime?' — showing the last good numbers':''}`));
  const warn=t.status==='no-token'?{level:'red',text:'no stats token'}:t.status==='error'?{level:'amber',text:'pull failed'}:null;
  if(!t.allTime){
    sumTile({id:'gt',name,color,big:null,label:'no numbers yet',warn});
    grid.appendChild(card({id:'gt',name,color,meta,updated:upd,pre,tileDefs:[],empty:true,
      emptyMsg:'No Ghost Tracker numbers yet — see the setup line above.'}));
    return;
  }
  const u=t.users||{}, wk=t.week||{}, pw=t.prevWeek||{}, m=t.last30||{}, at=t.allTime||{};
  const w={ok:true,thisWeek:wk.opens||0,lastWeek:pw.opens||0,pct:pw.opens?Math.round(((wk.opens||0)-pw.opens)/pw.opens*1000)/10:null};
  w.down25=w.pct!=null&&w.pct<-25;
  const series=(t.daily||[]).map(d=>({x:d.day,y:d.opens||0}));
  const apple=n=>`<b>${fmt(n||0)}</b> Apple fetch${n===1?'':'es'}`;
  sumTile({id:'gt',name,color,big:fmt(wk.opens||0),label:'opens · last 7 days',
    second:`<b>${fmt(wk.emails||0)}</b> tracked email${wk.emails===1?'':'s'} · ${apple(wk.apple)}`,
    third:`<b>${fmt(u.total||0)}</b> account${u.total===1?'':'s'} · <b>${fmt(u.paying||0)}</b> paying · <b>${fmt(u.activeLast7||0)}</b> active this week`,
    delta:weekDelta(w)||`the 7 days before: <b>${fmt(pw.opens||0)}</b> opens`,series,warn});
  const tdefs=[
    {l:'Opens · last 7 days',v:fmt(wk.opens||0)},{l:'Apple fetches · last 7 days',v:fmt(wk.apple||0)},
    {l:'Tracked emails · last 7 days',v:fmt(wk.emails||0)},{l:'Active senders · last 7 days',v:fmt(u.activeLast7||0)},
    {l:'Accounts',v:fmt(u.total||0)},{l:'Paying',v:fmt(u.paying||0)},
    {l:'Alerts on',v:fmt(u.alertsOn||0)},{l:'New accounts · 7 / 30 days',v:`${fmt(u.newLast7||0)} / ${fmt(u.newLast30||0)}`},
    {l:'Opens · last 30 days',v:fmt(m.opens||0)},{l:'Tracked emails · all time',v:fmt(at.emails||0)}];
  // Last 7 days, newest first: what a day of the add-on test looked like.
  const tb=document.createElement('table'); tb.className='rtab';
  const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  tb.innerHTML='<tr><th>Day</th><th>Tracked emails</th><th>Opens</th><th>Apple fetches</th><th>Unlabelled</th></tr>'+
    (t.daily||[]).slice(-7).reverse().map(d=>`<tr><td>${esc(fmtDate(d.day))}</td><td>${fmt(d.emails||0)}</td><td>${fmt(d.opens||0)}</td><td>${fmt(d.apple||0)}</td><td>${fmt(d.unlabelled||0)}</td></tr>`).join('');
  const L=t.loadersLast30||{};
  const notes=[
    `Loads in the last 30 days by who loaded the pixel: Gmail <b>${fmt(L['google-proxy']||0)}</b> · Microsoft <b>${fmt(L.microsoft||0)}</b> · other mail apps <b>${fmt(L.other||0)}</b> · Apple <b>${fmt(L.apple||0)}</b> · unlabelled <b>${fmt(L.unlabelled||0)}</b>.`,
    'Opens = loads by Gmail, Microsoft or another mail app. Apple Mail fetches every pixel on arrival, so Apple fetches are counted apart and never called opens. Unlabelled = rows logged before the loader label existed.',
    'A tracked email counts only once it has a logged load: the add-on inserts the pixel without telling the server. Loads the Web App turns away (alerts off, over the free allowance, repeats within 30 minutes) are never logged. The e2e test account is left out.'+(t.firstEventDay?` First logged load: ${esc(fmtDate(t.firstEventDay))}.`:'')];
  grid.appendChild(card({id:'gt',name,color,meta,updated:upd,pre,hint:'opens per day, last 7 days, notes',
    tileDefs:tdefs, post:notes.map(n=>noteLine(n)), series,seriesLabelFmt:v=>fmt(v)+' opens',
    chartOpts:{baseline:'zero',area:true},chartLabel:'Opens per day (not Apple fetches) · last 30 days',top:null,after:tb}));
})();

// Ghost Tracker sign-ups: the same pull as the usage tile, the accounts side,
// as its own tile because sign-ups and paying users are the launch's number.
// Opens the Ghost Tracker panel.
(function(){
  const t=DATA.gt||{status:'no-token'}, color=getComputedStyle(document.documentElement).getPropertyValue('--gt').trim()||C.substack;
  const name='Ghost Tracker sign-ups';
  const warn=t.status==='no-token'?{level:'red',text:'no stats token'}:t.status==='error'?{level:'amber',text:'pull failed'}:null;
  if(!t.allTime){ sumTile({id:'gtusers',panel:'gt',name,color,big:null,label:'no numbers yet',warn}); return; }
  const u=t.users||{}, s=DATA.stripe||{};
  const pay=s.week?` · Stripe: <b>${fmt(s.week.customers||0)}</b> paid this week`:'';
  sumTile({id:'gtusers',panel:'gt',name,color,big:fmt(u.newLast7||0),
    label:`new account${u.newLast7===1?'':'s'} · last 7 days`,
    second:`<b>${fmt(u.total||0)}</b> account${u.total===1?'':'s'} · <b>${fmt(u.paying||0)}</b> paying`+pay,
    third:`<b>${fmt(u.newLast30||0)}</b> new in 30 days · <b>${fmt(u.activeLast7||0)}</b> sent tracked mail this week`,
    warn});
})();

const g=DATA.github, gt=g.tiles||{}, uw=g.uvWeekly||{}, ghr=(g.refs&&g.refs.items)||[];
// Unique visitors per week: GitHub's per=week uniques (each visitor once a
// week), summed over repos; weeks from before the weekly pull are the daily
// uniques added up, marked ≈.
function uvBlock(w){
  const box=document.createElement('div'); box.className='weekly';
  box.innerHTML=`<div class="wlabel">Unique visitors per week · Monday to Sunday (UTC), all repos</div>`;
  if(!w || !w.ok){ const n=document.createElement('div'); n.className='wnote'; n.textContent=(w&&w.reason)||'no data'; box.appendChild(n); return box; }
  const L=w.lastWeek, T=w.thisWeek;
  let delta;
  if(w.pct!=null) delta=`<span class="wpct${w.down25?' down':''}">${w.pct>0?'+':''}${w.pct}%</span> vs the week before (${fmt(w.prevWeek.value)})`;
  else if(w.prevWeek) delta=`<span class="wmuted">the week before: ${fmt(w.prevWeek.value)}; no % change</span>`;
  else delta=`<span class="wmuted">no earlier full week to compare yet</span>`;
  const main=document.createElement('div'); main.className='wmain';
  main.innerHTML=`<span class="wnum">${L.approx?'≈':''}${fmt(L.value)}</span> <span class="wunit">unique visitors in the week of ${fmtDate(L.week)}</span> · ${delta}`;
  box.appendChild(main);
  if(T){ const t=document.createElement('div'); t.className='wnote';
    t.textContent=`This week so far (${T.days} day${T.days===1?'':'s'} from ${fmtDate(T.week)}): ${fmt(T.value)} unique visitors, ${fmt(T.views)} views.`; box.appendChild(t); }
  box.appendChild(weekBars(w.items.map(i=>({label:i.label,value:i.value,hasData:i.hasData})), C.github, 'unique visitors',
    it=>{ const i=w.items.find(x=>x.label===it.label); return i&&i.hasData?`Week of ${i.week}: ${i.approx?'≈':''}${fmt(i.value)} unique visitors, ${fmt(i.views)} views`:`Week of ${it.label}: no data`; }));
  const approx=w.items.filter(i=>i.hasData&&i.approx);
  const n=document.createElement('div'); n.className='wnote';
  n.textContent='Bars: one per full week, labelled with its Monday.'+(approx.length?` ≈ ${approx.length===1?'One week':approx.length+' weeks'} (${approx.map(i=>i.label).join(', ')}) predate the weekly pull: there the daily unique visitors are added up, which counts a visitor again on each day they come back.`:'');
  box.appendChild(n);
  return box;
}
const ghExtra=document.createElement('div');
ghExtra.appendChild(uvBlock(uw));
{ const cl=document.createElement('div'); cl.className='clabel';
  cl.textContent=`Where visitors came from · GitHub's last 14 days${g.refs?' as of '+fmtDate(g.refs.capturedOn):''} · unique visitors, summed over repos`;
  ghExtra.appendChild(cl);
  ghExtra.appendChild(topList(ghr.map(r=>({label:r.label,value:r.value,sub:`${fmt(r.views)} views`})),C.github)); }
// Clones: one line. They're mostly automated, so they don't lead anywhere.
const clonesLine=gt.ownClones!=null
  ? noteLine(`Clones, all days: <b>${fmt(gt.clones||0)}</b> — <b>${fmt(gt.ownClones)}</b> by my own GitHub Actions, <b>${fmt(gt.otherClones)}</b> from elsewhere (bots, mirrors, other people's CI).`)
  : noteLine(`Clones, all days: <b>${fmt(gt.clones||0)}</b>, mostly automated (bots, CI, my own workflows).`);
grid.appendChild(card({id:'github',name:'GitHub traffic',color:C.github,
  hint:'unique visitors per week, where they came from, per-repo list, clones',meta:(gt.span||'')+' · all repos',
  updated:[updatedLine(g.updated, 'hourly', 2)],
  pre:gt.latest?[freshLine(`latest day ${fmtDate(gt.latest)}`, daysAgo(gt.latest), 2)]:[],
  tileDefs:[{l:'Unique visitors · last full week',v:uw.ok?(uw.lastWeek.approx?'≈':'')+fmt(uw.lastWeek.value):null},
            {l:'Unique visitors · this week so far',v:uw.thisWeek?fmt(uw.thisWeek.value):null},
            {l:'Repo page views · all days',v:fmt(gt.views||0)}],
  post:[clonesLine],
  series:g.trend,seriesLabelFmt:fmt,chartOpts:{baseline:'zero',area:true,unit:'unique visitors'},
  chartLabel:"Unique visitors per day · each repo's daily count, added up",
  top:g.top,topLabel:g.topFrom?`Unique visitors per repo · GitHub's last 14 days as of ${fmtDate(g.topFrom)} (views beside)`:'Unique visitors per repo · daily counts added up, all days (views beside)',
  extra:ghExtra}));
{ const ok=uw.ok, L=uw.lastWeek;
  const rows=ghr.length?[{h:'Where visitors came from · 14 days'}].concat(ghr.slice(0,3).map(r=>({k:r.label,v:fmt(r.value),title:`${r.label}: ${r.value} unique visitors, ${r.views} views`}))):[];
  let delta=null;
  if(ok && uw.pct!=null) delta=`<span class="wpct${uw.down25?' down':''}">${uw.pct>0?'+':''}${uw.pct}%</span> vs the week before`;
  else if(ok && uw.prevWeek) delta=`the week before: <b>${fmt(uw.prevWeek.value)}</b>`;
  sumTile({id:'github',name:'GitHub traffic',color:C.github,
    big:ok?(L.approx?'≈':'')+fmt(L.value):null,label:ok?`unique visitors · week of ${fmtDate(L.week)}`:BUILDING,
    second:uw.thisWeek?`this week so far <b>${fmt(uw.thisWeek.value)}</b> (${uw.thisWeek.days} day${uw.thisWeek.days===1?'':'s'})`:null,
    rows,delta,series:g.trend,
    warn:gt.latest&&daysAgo(gt.latest)>2?{level:'amber',text:`latest day ${fmtDate(gt.latest)}`}:null}); }

// Open issues and PRs per repo (github_traffic.py, hourly). A failed pull says
// so and keeps the last good counts, dated; with none, the counts are dashes.
// Counts saved before the split by label (Dec 26, 2026) have a total only.
function issuesView(I){
  const have=typeof I.issues==='number'&&typeof I.prs==='number'&&Array.isArray(I.repos);
  const count=n=>have&&typeof n==='number'?fmt(n):'—';
  let problem=null;
  if(I.status==='error') problem=`Last pull failed${I.errorAt?' '+ctWhen(I.errorAt):''}: ${I.error||'error'}`+(have?` — showing the counts from ${ctWhen(I.fetched)}`:' — no counts to show');
  else if(!have) problem='Not pulled yet: no counts to show';
  return {have,problem,needs:count(I.needsOwen),issues:have?fmt(I.issues):'—',prs:have?fmt(I.prs):'—',rows:have?I.repos:[]};
}
function issuesTable(rows){
  const n=v=>typeof v==='number'?fmt(v):'—';
  return '<tr><th>Repo</th><th>Needs Owen</th><th>Runner</th><th>Other</th><th>Open PRs</th></tr>'+rows.map(r=>{
    const url=`https://github.com/owencorpening/${encodeURIComponent(r.repo)}/issues`;
    const needs=r.needsOwen?`<a href="${url}?q=${encodeURIComponent('is:issue is:open label:needs-owen')}" target="_blank" rel="noopener">${n(r.needsOwen)}</a>`:n(r.needsOwen);
    return `<tr><td><a href="${url}" target="_blank" rel="noopener">${escH(r.repo)}</a></td><td>${needs}</td><td>${n(r.runner)}</td><td>${n(r.other)}</td><td>${n(r.prs)}</td></tr>`;
  }).join('');
}
function issuesTile(I,V){
  return {big:V.needs==='—'?null:`${V.needs} <small>need${I.needsOwen===1?'s':''} you</small>`,
    label:V.have?`of ${V.issues} open issue${I.issues===1?'':'s'} · all repos`:'open issues · all repos',
    second:V.have?`<b>${V.prs}</b> open pull request${I.prs===1?'':'s'}`:null,
    rows:V.rows.filter(r=>r.needsOwen).slice(0,3).map(r=>({k:r.repo,v:fmt(r.needsOwen)})),
    warn:I.status==='error'?{level:'red',text:'last pull failed'}:V.problem?{level:'amber',text:'not pulled yet'}:null};
}
(function(){
  const I=DATA.issues||{}, V=issuesView(I), name='Open issues';
  const head=[];
  if(V.rows.length){
    const tb=document.createElement('table'); tb.className='rtab';
    tb.innerHTML=issuesTable(V.rows);
    head.push(tb);
  }else if(V.have){ const e=document.createElement('div'); e.className='empty'; e.textContent='No open issues or pull requests.'; head.push(e); }
  grid.appendChild(card({id:'issues',name,color:C.github,meta:'GitHub · all repos · those with none are left out',
    updated:I.fetched?[updatedLine(I.fetched,'hourly',2)]:[],pre:V.problem?[warnLine(V.problem)]:[],
    tileDefs:[{l:'Need Owen',v:V.needs},{l:'Open issues',v:V.issues},{l:'Open pull requests',v:V.prs}],head,top:null}));
  sumTile({id:'issues',name,color:C.github,...issuesTile(I,V)});
})();

function capturePre(p){
  const out=[];
  if(!p.latest) return out;
  out.push(freshLine(`latest capture ${fmtDate(p.latest)} · next scheduled pull Sun ${nextSunday()}`, daysAgo(p.latest), 8));
  if(p.failedSince && p.failedSince.length) out.push(warnLine(`weekly pull failed on ${p.failedSince.map(fmtDate).join(', ')} — numbers are from ${fmtDate(p.latest)}; see ~/.local/state/stats-scraper/logs/failures.log`));
  return out;
}
const li=DATA.linkedin, lxp=li.exports||{};
function linkedinPre(p){
  const out=[];
  if(lxp.newest){
    const age=daysAgo(lxp.newest);
    out.push(freshLine(`newest export ${fmtDate(lxp.newest)} · ${lxp.count} file${lxp.count===1?'':'s'} · export weekly by hand`, age, lxp.staleDays));
    if(age>lxp.staleDays) out.push(warnLine(`the newest LinkedIn export is ${age} days old — export again: LinkedIn → Analytics → Content → Export (Past 365 days), then Refresh now`));
  } else {
    out.push(warnLine(`no LinkedIn export imported yet${p.latest?` — showing the last scraped capture, ${fmtDate(p.latest)}`:''}. Export from LinkedIn → Analytics → Content → Export; it's picked up from Downloads within the hour, or at Refresh now`));
  }
  (lxp.unreadable||[]).forEach(n=>out.push(warnLine(`couldn't read ${n} in ~/oat-data/stats/linkedin/ — check it with linkedin_exports.py inspect`)));
  if(lxp.partial) out.push(noteLine(`${lxp.partial} older post${lxp.partial===1?'':'s'} in the newest export left out: published before its date range, so its number isn't to date`));
  return out;
}
const liExtra=document.createElement('div');
liExtra.appendChild(li.weekly&&li.weekly.daily
  ? weeklyBlock(li.weekly, C.linkedin, 'impressions, through '+fmtDate(li.weekly.asOf)+' (newest export)', 'impressions')
  : weeklyBlock(li.weekly, C.linkedin, 'impressions gained', 'impressions', {gain:true}));
liExtra.appendChild(recentBlock(li.recent));
const liT=li.tiles||{};
grid.appendChild(card({id:'linkedin',name:'LinkedIn',color:C.linkedin,
  hint:'weekly change, new posts, impressions to date, per post',meta:lxp.newest?'posts in your newest content export':'25-post cohort (scraped, until Dec 7)',
  updated:[updatedLine(li.updated, 'from your exports · weekly, by hand', 8*24)],pre:linkedinPre(li),
  tileDefs:[{l:'Impressions · to date, all cohort posts',v:fmt(liT.total||0)},
            ('engagements' in liT)?{l:'Engagements · in the export range',v:liT.engagements!=null?fmt(liT.engagements):null}
                                  :{l:'Comments · to date',v:fmt(liT.comments||0)},
            {l:'Posts in cohort',v:liT.posts||0}],
  series:li.trend,seriesLabelFmt:fmt,chartOpts:{baseline:'auto',area:false,unit:'impressions'},
  chartLabel:'Impressions to date, all cohort posts · one point per capture (scraped until Dec 7, then each export)',
  top:li.top,topLabel:'Impressions to date per post',extra:liExtra}));
{ const w=li.weekly, ok=w&&w.ok&&!w.partial, age=lxp.newest?daysAgo(lxp.newest):null;
  let warn=null;
  if((lxp.unreadable||[]).length) warn={level:'red',text:`${lxp.unreadable.length} export${lxp.unreadable.length===1?'':'s'} unreadable`};
  else if(!lxp.newest) warn={level:'amber',text:'no export imported yet'};
  else if(age>lxp.staleDays) warn={level:'amber',text:`export ${age} days old`};
  sumTile({id:'linkedin',name:'LinkedIn',color:C.linkedin,
    big:ok?(w.daily?'':(w.thisWeek>0?'+':''))+fmt(w.thisWeek):null,
    label:ok?(w.daily?'impressions · 7 days to '+fmtDate(w.asOf):'impressions gained · 7 days'):BUILDING,
    second:`<b>${fmt(liT.total||0)}</b> impressions to date · <b>${liT.posts||0}</b> posts`,
    delta:weekDelta(w),series:li.trend,warn}); }

const sb=DATA.substack;
grid.appendChild(card({id:'substack',name:'Substack',color:C.substack,meta:'25-post cohort',
  hint:'views to date, per post',
  updated:[updatedLine(sb.updated, 'weekly, Sunday 3am', 8*24)],pre:capturePre(sb),
  tileDefs:[{l:'Views · to date, all cohort posts',v:fmt(sb.tiles.total||0)},
            {l:'Open rate · average per post',v:sb.tiles.open!=null?sb.tiles.open+'%':null},
            {l:'Engagement rate · average per post',v:sb.tiles.eng!=null?sb.tiles.eng+'%':null},{l:'Posts in cohort',v:sb.tiles.posts||0}],
  series:sb.trend,seriesLabelFmt:fmt,chartOpts:{baseline:'auto',area:false,unit:'views'},
  chartLabel:'Views to date, all cohort posts · one point per weekly capture',
  top:sb.top,topLabel:'Views to date per post'}));
{ const age=sb.latest?daysAgo(sb.latest):null;
  const sw=sb.weekly, sok=sw&&sw.ok;
  sumTile({id:'substack',name:'Substack',color:C.substack,
    big:sok?(sw.thisWeek>0?'+':'')+fmt(sw.thisWeek):null,label:sok?'views gained · week to '+fmtDate(sb.latest):BUILDING,
    second:`<b>${fmt(sb.tiles.total||0)}</b> views to date`+(sb.tiles.open!=null?` · <b>${sb.tiles.open}%</b> open rate`:'')+` · <b>${sb.tiles.posts||0}</b> posts`,
    delta:sok?weekDeltaOr(sw,'views'):null,series:sb.trend,
    warn:(sb.failedSince&&sb.failedSince.length)?{level:'red',text:'weekly pull failed'}:(age!=null&&age>8)?{level:'amber',text:`last capture ${age} days ago`}:null}); }

// What came after the line's last complete day: the export's partial day
// (pageviews, not plotted, since it always reads low) and today's live count
// (visitors, a different unit, from the hourly stats API).
function siteAfterLine(st, lvDays){
  const parts=[];
  const pd=st.partialDay;
  if(pd) parts.push(`${fmtDate(pd.day)} so far: <b>${fmt(pd.views)}</b> pageview${pd.views===1?'':'s'} <span class="wmuted">(export only reaches ${pd.through}, so not plotted)</span>`);
  const lt=lvDays.length?lvDays[lvDays.length-1]:null;
  const ok=st.live&&st.live.status==='ok';
  if(lt) parts.push(`${ok?'Today, ':''}${fmtDate(lt.day)}: <b>${fmt(lt.visitors)}</b> visitor${lt.visitors===1?'':'s'} <span class="wmuted">(${ok?'live, hourly':'the last good live count'}; visitors, not pageviews)</span>`);
  return parts.length?parts.join('<br>'):null;
}
const st=DATA.site, lv=st.live;
const sPre=[];
const sUpd=[updatedLine(st.updated, 'pageview log: daily export (oat-analytics CI)', 30)];
if(lv && lv.status!=='no-key') sUpd.push(updatedLine(lv.fetched, 'live visitor counts: hourly', 2));
// Key missing: an amber line in place of the usual one, from when it went missing.
if(lv && lv.status==='no-key' && lv.noKeySince){ const d=document.createElement('div'); d.className='fresh upd amber';
  const t=new Date(lv.noKeySince);
  d.textContent='live visitor counts: no API key since '+t.toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
  sUpd.push(d); }
if(lv && lv.status==='error') sPre.push(warnLine(`live counts: last hourly fetch failed (${lv.error}) — showing the last good ones`));
if(!lv || lv.status==='no-key') sPre.push(noteLine('Live hourly visitor counts are off: no GoatCounter API key in the keyring. Add one with <code>secret-tool store --label="OAT stats GoatCounter API key" service oat-stats account goatcounter-api-key</code>.'));
const lvDays=(lv&&lv.days)||[];
// "today" only when the last hourly fetch worked; else the day the numbers are from.
function liveLabels(lv){
  const d=lv&&lv.days&&lv.days.length?lv.days[lv.days.length-1].day:null;
  return lv&&lv.status==='ok'?{day:'today',tile:'Visitors today · live',week:'Visitors, last 7 days · live'}
    :{day:'on '+fmtDate(d),tile:`Visitors on ${fmtDate(d)} · last good live count`,week:`Visitors, 7 days to ${fmtDate(d)} · last good live count`}; }
const rf=st.refs;
// Referrers (visitors) today and last 7 days, Reddit and HN added up, and
// utm_campaign counts: goatcounter_refs.py, hourly and at Refresh now.
function refsBlock(rf){
  const box=document.createElement('div'); box.className='weekly';
  box.innerHTML='<div class="wlabel">Where visitors come from · GoatCounter referrers, visitors</div>';
  if(!rf || !rf.week){ const n=document.createElement('div'); n.className='wnote';
    n.textContent=rf&&rf.status==='no-key'?'no GoatCounter API key, so no referrers':'no referrer pull yet — run goatcounter_refs.py'; box.appendChild(n); return box; }
  if(rf.status==='error') box.appendChild(warnLine(`last referrer pull failed (${rf.error}) — showing the last good one`));
  const g=k=>`Reddit <b>${fmt(rf[k].groups.reddit)}</b> · HN <b>${fmt(rf[k].groups.hn)}</b>`;
  const kv=document.createElement('div'); kv.className='kv';
  kv.innerHTML=`<span>Today</span><span>${g('today')}</span><span>Last 7 days</span><span>${g('week')}</span>`;
  if(rf.linkedin){ const L=rf.linkedin;
    kv.innerHTML+=`<span>LinkedIn · 7 days</span><span>referrer <b>${fmt(L.refWeek)}</b> (today <b>${fmt(L.refToday)}</b>) · tagged links <b>${fmt(L.campaignsWeek)}</b>`+
      (L.campaigns.length?' ('+L.campaigns.map(c=>escH(c.name)+' '+fmt(c.count)).join(', ')+')':'')+'</span>'; }
  box.appendChild(kv);
  const cap=t=>{ const d=document.createElement('div'); d.className='clabel'; d.textContent=t; return d; };
  const top=a=>a.slice(0,10).map(r=>({label:r.name,value:r.count}));
  box.appendChild(cap('Top 10 today')); box.appendChild(topList(top(rf.today.refs),C.site));
  box.appendChild(cap('Top 10 · last 7 days')); box.appendChild(topList(top(rf.week.refs),C.site));
  // Full table: every referrer in the 7 days, today's count beside it.
  box.appendChild(cap(`All referrers · last 7 days (${rf.week.refs.length})`));
  const tb=document.createElement('table'); tb.className='rtab';
  const td=(tr,t,tag)=>{ const c=document.createElement(tag||'td'); c.textContent=t; tr.appendChild(c); };
  const hr=document.createElement('tr'); ['Referrer','Today','7 days'].forEach(t=>td(hr,t,'th')); tb.appendChild(hr);
  const tmap=Object.fromEntries(rf.today.refs.map(r=>[r.name,r.count]));
  [['Reddit (all)','reddit'],['Hacker News (all)','hn']].forEach(([n,k])=>{ const tr=document.createElement('tr'); tr.className='grp';
    td(tr,n); td(tr,fmt(rf.today.groups[k])); td(tr,fmt(rf.week.groups[k])); tb.appendChild(tr); });
  rf.week.refs.forEach(r=>{ const tr=document.createElement('tr'); td(tr,r.name); td(tr,fmt(tmap[r.name]||0)); td(tr,fmt(r.count)); tb.appendChild(tr); });
  box.appendChild(tb);
  box.appendChild(cap('Campaigns (utm_campaign) · last 7 days'));
  box.appendChild(topList((rf.campaigns||[]).map(r=>({label:r.name,value:r.count})),C.site));
  const n=document.createElement('div'); n.className='wnote';
  n.textContent='Today starts at midnight Central. "(direct)" = no referrer. Reddit = reddit.com, old.reddit.com and other *.reddit.com, redd.it; HN = news.ycombinator.com.'+(rf.fetched?' Pulled '+new Date(rf.fetched).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'})+'.':'');
  box.appendChild(n);
  return box;
}
const siteExtra=document.createElement('div');
siteExtra.appendChild(refsBlock(rf));
// Top pages: the stats API's last 7 days, the same window and pull as the
// referrers above (hourly). The daily export's own 7 complete days are the
// fallback, for a refs file from before pages were pulled.
const wkPages=rf&&rf.week&&rf.week.pages;
if(wkPages){ const cl=document.createElement('div'); cl.className='clabel';
  cl.textContent='Top pages · last 7 days, the same window as the referrers · visitors';
  siteExtra.appendChild(cl);
  siteExtra.appendChild(topList(wkPages.map(p=>({label:p.title?`${p.path} · ${p.title}`:p.path,value:p.count})),C.site)); }
else if(st.topWeek){ const cl=document.createElement('div'); cl.className='clabel';
  cl.textContent=`Top pages · ${fmtDate(st.topWeek.from)} to ${fmtDate(st.topWeek.to)}, the last 7 complete days · pageviews`;
  siteExtra.appendChild(cl);
  siteExtra.appendChild(topList(st.topWeek.pages.map(p=>({label:p.title?`${p.label} · ${p.title}`:p.label,value:p.value})),C.site)); }
siteExtra.appendChild(weeklyBlock(st.weekly, C.site, 'pageviews, complete days', 'pageviews'));
if(st.coveredTo) sPre.push(freshLine(`exported through ${fmtDate(st.coveredTo.slice(0,10))} ${st.coveredTo.slice(11)} Central`, daysAgo(st.coveredTo), 1));
// The export runs once a day; past staleHours (48) without one it is stuck,
// and everything built on it (the headline, the line, per-page totals) is old.
const exportStale=st.exportStale || !st.updated || (Date.now()-Date.parse(st.updated))/36e5>(st.staleHours||48);
if(exportStale){ const x=document.createElement('div'); x.className='xline';
  x.textContent=st.updated?`✗ The daily export hasn't run since ${ctWhen(st.updated)} — check the oat-analytics "Export visitor data" workflow`:'✗ No export found — check the oat-analytics "Export visitor data" workflow';
  sPre.push(x); }
if(st.fromLocalClone) sPre.push(warnLine("couldn't read oat-analytics origin/main at build time — using the local clone's files, which may be behind"));
else if(st.source==='remote-cached') sPre.push(noteLine("The export is GitHub's copy as of the last successful fetch (this build's fetch failed)."));
grid.appendChild(card({id:'site',name:'OAT site (owensappliedthinking.com)',color:C.site,
  hint:'referrers, campaigns, weekly change, pageviews per day, per page',
  meta:'GoatCounter · counted from the clean-slate reset, Nov 23 8:43pm Central',
  updated:sUpd, pre:sPre,
  tileDefs:[{l:'Pageviews since reset',v:fmt(st.tiles.views||0)},{l:'First visits since reset',v:fmt(st.tiles.visitors||0)}]
    .concat(lvDays.length?[{l:liveLabels(lv).tile,v:fmt(lvDays[lvDays.length-1].visitors)},
                           {l:liveLabels(lv).week,v:fmt(lvDays.reduce((a,d)=>a+d.visitors,0))}]:[]),
  post:[noteLine("GoatCounter's own totals run higher: they still include the 24 self-test pageviews from Nov 22–23 that the reset dropped from this log. Days are Central time, like GoatCounter.")],
  extra:siteExtra,
  series:st.trend,seriesLabelFmt:fmt,chartOpts:{baseline:'zero',area:true,unit:'pageviews'},
  chartLabel:'Pageviews per day · Central time'+(st.fullTo?' · through '+fmtDate(st.fullTo)+', the last complete day':''),
  chartNote:siteAfterLine(st, lvDays),
  top:st.top,topLabel:'Pageviews per page · since the reset',
  empty:st.empty,emptyMsg:'No visits since the reset yet (your own devices are ignored).'}));
{ const w=st.weekly, ok=w&&w.ok;
  let warn=null;
  if(exportStale) warn={level:'red',text:st.updated?`export stale · last ran ${ctWhen(st.updated)}`:'no export found'};
  else if(lv && lv.status==='error') warn={level:'red',text:'live counts: last fetch failed'};
  else if(!lv || lv.status==='no-key') warn={level:'amber',text:'live counts off: no API key'};
  else if(st.fromLocalClone) warn={level:'amber',text:'export from the local clone'};
  if(!warn && rf && rf.status==='error') warn={level:'amber',text:'referrers: last pull failed'};
  const src=rf&&rf.today?`Reddit <b>${fmt(rf.today.groups.reddit)}</b> · HN <b>${fmt(rf.today.groups.hn)}</b> today`
           :'referrers: no pull yet';
  sumTile({id:'site',name:'OAT site',color:C.site,
    big:ok?fmt(w.thisWeek):null,label:ok?(w.partial?`pageviews · ${w.partial.days} days`:'pageviews · last 7 complete days'):BUILDING,
    second:src,
    third:`<b>${fmt(st.tiles.views||0)}</b> since the reset`+(lvDays.length?` · <b>${fmt(lvDays[lvDays.length-1].visitors)}</b> visitors ${liveLabels(lv).day}`:''),
    delta:weekDeltaOr(w,'pageviews'),series:st.trend,warn}); }

// Pages & sources: the site's top pages over the same 7 complete days as the
// site tile (daily export), its top referrers over the last 7 days (hourly
// stats API), and LinkedIn's share: visitors with a LinkedIn referrer plus
// visitors on LinkedIn-tagged links (utm_campaign linkedin, linkedin-*,
// featured). Opens the site panel.
(function(){
  const tw=st.topWeek, rf=st.refs, lk=rf&&rf.linkedin;
  const rows=[], wp=rf&&rf.week&&rf.week.pages;
  if(wp&&wp.length){
    rows.push({h:'Top pages · last 7 days'});
    wp.slice(0,3).forEach(p=>rows.push({k:p.path,v:fmt(p.count),title:(p.title?p.title+' — ':'')+p.path+': '+p.count+' visitors'}));
  } else if(tw&&tw.pages.length){
    rows.push({h:`Top pages · ${fmtDate(tw.from)}–${fmtDate(tw.to)}`});
    tw.pages.slice(0,3).forEach(p=>rows.push({k:p.label,v:fmt(p.value),title:(p.title?p.title+' — ':'')+p.label+': '+p.value+' pageviews'}));
  }
  if(rf&&rf.week){
    const refs=rf.week.refs.filter(r=>r.name!=='(direct)').slice(0,3);
    if(refs.length){ rows.push({h:'Top referrers · last 7 days'});
      refs.forEach(r=>rows.push({k:r.name,v:fmt(r.count),title:`${r.name}: ${r.count} visitors`})); }
  }
  if(lk&&lk.campaigns.length){ rows.push({h:'LinkedIn-tagged links · last 7 days'});
    lk.campaigns.slice(0,3).forEach(c=>rows.push({k:c.name,v:fmt(c.count),title:`utm_campaign=${c.name}: ${c.count} visitors`})); }
  let warn=null;
  if(!rf||rf.status==='no-key') warn={level:'amber',text:'referrers off: no API key'};
  else if(rf.status==='error') warn={level:'amber',text:'referrers: last pull failed'};
  else if(!wp&&!tw) warn={level:'amber',text:'no top pages yet'};
  const direct=rf&&rf.week?(rf.week.refs.find(r=>r.name==='(direct)')||{}).count||0:null;
  sumTile({id:'sources',panel:'site',name:'Site pages & sources',color:C.site,
    big:lk?fmt(lk.refWeek+lk.campaignsWeek):null,label:lk?'from LinkedIn · last 7 days (referrer + tagged links)':'no referrer pull yet',
    second:lk?`referrer <b>${fmt(lk.refWeek)}</b> · tagged links <b>${fmt(lk.campaignsWeek)}</b>`+(direct!=null?` · direct <b>${fmt(direct)}</b>`:''):null,
    rows,warn});
})();

// Failed GitHub Actions runs across all repos (local-routines/bin/build_watch.py, daily).
// Branch and workflow names are shown with textContent.
(function(){
  const B=DATA.builds, F=B.failures, name='Build failures', color='var(--brass)';
  const old=B.checked&&Date.now()-new Date(B.checked)>26*3600000;
  const rows=list=>{ const w=document.createElement('div'); w.className='work';
    list.forEach(f=>{
      const row=document.createElement('div'); row.className='wi';
      const tag=document.createElement('span'); tag.className='pri P0'; tag.textContent='failed';
      const a=document.createElement('a'); a.className='t'; a.href=f.url||'#'; a.target='_blank'; a.rel='noopener'; a.textContent=`${f.repo}: ${f.workflow}`;
      const m=document.createElement('div'); m.className='m'; m.textContent=`${f.branch} · ${f.commit} · ${ctWhen(f.time)}`;
      row.append(tag,a,m); w.appendChild(row); });
    return w; };
  const pre=[];
  if(B.checked) pre.push(updatedLine(B.checked,'checked daily',26));
  if(!B.checked) pre.push(warnLine('Not checked yet: is oat-build-watch.timer on?'));
  if(B.errors.length) pre.push(warnLine(`Couldn't read ${B.errors.length} repo${B.errors.length===1?'':'s'}: ${B.errors.join('; ')}`));
  const none=document.createElement('div'); none.className='empty'; none.textContent=`No failed run left on a main branch or an open PR, from the last ${B.hours} hours.`;
  grid.appendChild(card({id:'builds',name,color,meta:`GitHub Actions · ${B.repos} repos · the ${B.hours} hours before each check`,
    pre,head:!B.checked?[]:F.length?[rows(F.slice(0,6))]:[none],extra:F.length>6?rows(F.slice(6)):null,hint:'older failures',top:null}));
  sumTile({id:'builds',name,color,big:B.checked?fmt(F.length):null,label:`failed run${F.length===1?'':'s'} in ${B.hours} hours`,
    second:F.length?escH([...new Set(F.map(f=>f.repo))].slice(0,4).join(', ')):null,
    warn:!B.checked?{level:'amber',text:'not checked yet'}:F.length?{level:'red',text:'open to see them'}:old?{level:'amber',text:'last check is over a day old'}:
      B.errors.length?{level:'amber',text:'some repos not read'}:null});
})();

// One comment waiting, any other count comments; the tile and the count after a click both use it.
const commentsLabel=n=>n===1?'comment waiting':'comments waiting';
// Site comments waiting for approval: the hourly count (comments_stats.py),
// and, when the page is served by dashboard-server.py, the comments
// themselves with Approve and Reject. The server makes those calls to the
// comments Worker with the admin token from ~/.oat-comments-admin-token; the
// token never reaches this page. Commenters' words are shown with textContent.
(function(){
  const cm=DATA.comments||{status:'no-token'}, name='Site comments';
  const n=typeof cm.pending==='number'?cm.pending:null;
  const pre=[];
  const xline=t=>{ const x=document.createElement('div'); x.className='xline'; x.textContent=t; return x; };
  if(cm.status==='no-token') pre.push(xline('✗ No admin token in ~/.oat-comments-admin-token — the count is not being pulled'));
  else if(cm.status==='error') pre.push(xline(`✗ Last count failed ${ctWhen(cm.errorAt)}: ${cm.error||'error'}`+(n!=null?` — showing the count from ${ctWhen(cm.countedAt)}`:'')));
  const box=document.createElement('div'); box.className='cmts';
  const link=document.createElement('a'); link.href=cm.admin; link.target='_blank'; link.rel='noreferrer';
  link.textContent='Open the moderation page'; 
  const top=document.createElement('div'); top.className='cnote';
  top.append(link,' (it asks for the token; the list here needs no token in the page)');
  const msg=document.createElement('div'); msg.className='wnote'; msg.setAttribute('aria-live','polite');
  const list=document.createElement('ul'); list.className='clist';
  box.append(top,msg,list);
  grid.appendChild(card({id:'comments',name,color:C.site,
    meta:'Comments Worker · held for approval · counted hourly',
    pre,tileDefs:[{l:'Waiting for approval',v:n!=null?fmt(n):'—'}],head:[box],top:null}));
  sumTile({id:'comments',name,color:C.site,big:n!=null?fmt(n):null,
    label:commentsLabel(n),
    second:n?'open to approve or reject':null,
    warn:cm.status==='no-token'?{level:'red',text:'no admin token'}:cm.status==='error'?{level:'red',text:'last count failed'}:null});
  // Live list: only from the dashboard server (same checks as Refresh now).
  if(!/^https?:$/.test(location.protocol)){ msg.textContent='Open the dashboard from its server (127.0.0.1:8790) to see and approve comments here.'; return; }
  const H={'X-OAT-Refresh':'1'};
  const setCount=c=>{ if(typeof c!=='number') return;
    document.querySelectorAll('#p-comments .tile .n, a.stile[href="#p-comments"] .sn').forEach(e=>{ e.textContent=fmt(c); });
    document.querySelectorAll('a.stile[href="#p-comments"] .sl').forEach(e=>{ e.textContent=commentsLabel(c); }); };
  const el=(tag,cls,text)=>{ const e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; return e; };
  async function load(){
    msg.textContent='Loading…';
    let r, d;
    try{ r=await fetch('/comments/pending',{headers:H,cache:'no-store'}); d=await r.json(); }
    catch(e){ msg.textContent='The dashboard server did not answer.'; return; }
    if(!r.ok){ msg.textContent=d.error||('HTTP '+r.status); return; }
    list.textContent='';
    setCount(d.count);
    msg.textContent=d.count?`${d.count} waiting`:'Nothing waiting.';
    for(const p of d.pending){
      const li=el('li');
      const head=el('div','chead');
      const a=el('a',null,p.slug); a.href='https://owensappliedthinking.com/'+p.slug+'/'; a.target='_blank'; a.rel='noreferrer';
      head.append(el('b',null,p.name),' · ',el('span',null,new Date(p.created_at).toLocaleString()),' · ',a);
      li.append(head,el('p','cbody',p.body));
      const act=el('div','cact');
      for(const [what,label] of [['approve','Approve'],['reject','Reject']]){
        const b=el('button','cbtn '+what,label);
        b.onclick=async()=>{
          act.querySelectorAll('button').forEach(x=>x.disabled=true);
          try{
            const res=await fetch('/comments/'+encodeURIComponent(p.id)+'/'+what,{method:'POST',headers:H,cache:'no-store'});
            const out=await res.json().catch(()=>({}));
            if(!res.ok) throw new Error(out.error||('HTTP '+res.status));
            li.remove(); setCount(out.count);
            msg.textContent=`${what==='approve'?'Approved':'Rejected'}.`+(typeof out.count==='number'?` ${out.count} waiting.`:'');
          }catch(e){ msg.textContent=e.message; act.querySelectorAll('button').forEach(x=>x.disabled=false); }
        };
        act.append(b);
      }
      li.append(act); list.append(li);
    }
  }
  fetch('/status',{cache:'no-store'}).then(r=>{ if(r.ok) load(); else msg.textContent=''; }).catch(()=>{ msg.textContent=''; });
})();

// Newsletter (Kit): subscribers to the site's signup box (form 10310461).
// A missing key is a red ✗, not a quiet gap: the hourly pull logs it too.
(function(){
  const k=DATA.kit||{status:'no-key'}, name='Newsletter (Kit)';
  const meta='Kit API v4 · hourly · signup box on owensappliedthinking.com (form 10310461)';
  const when=iso=>new Date(iso).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
  const upd=[], pre=[];
  if(k.status==='no-key'){
    const x=document.createElement('div'); x.className='xline';
    x.textContent='✗ No Kit API key in the keyring'+(k.noKeySince?' since '+when(k.noKeySince):'')+' — newsletter counts are not being pulled';
    pre.push(x);
    pre.push(noteLine('Add it with <code>secret-tool store --label="OAT stats Kit API key" service oat-stats account kit-api-key</code> (a v4 key from Kit: Settings › Developer).'));
  } else upd.push(updatedLine(k.fetched, 'hourly', 2));
  if(k.status==='error') pre.push(warnLine(`last Kit pull failed (${k.error})${k.confirmed!=null?' — showing the last good numbers':''}`));
  const kWarn=k.status==='no-key'?{level:'red',text:'no Kit API key'}:k.status==='error'?{level:'amber',text:'last pull failed'}:null;
  if(k.confirmed==null){
    sumTile({id:'kit',name,color:C.site,big:null,label:'no numbers yet',warn:kWarn});
    grid.appendChild(card({id:'kit',name,color:C.site,meta,updated:upd,pre,tileDefs:[],empty:true,
      emptyMsg:'No newsletter numbers yet — run kit_stats.py (see the stats-scraper README).'}));
    return;
  }
  const daily=k.daily||[], week=daily.slice(-7).reduce((a,d)=>a+d.n,0);
  const post=[noteLine(`Includes my own test signup, which counts as 1 confirmed.${k.form?` Form 10310461: <b>${fmt(k.form.total)}</b> signups, confirmed or not.`:''} Unconfirmed = signed up but hasn't clicked the confirmation email yet.`)];
  const kw=week7(daily.map(d=>d.n));
  sumTile({id:'kit',name,color:C.site,big:(week>0?'+':'')+fmt(week),label:'new confirmed · last 7 days',
    second:`<b>${fmt(k.confirmed)}</b> confirmed all time · <b>${fmt(k.unconfirmed)}</b> unconfirmed`,
    delta:weekDeltaOr(kw,'new'),
    series:daily.map(d=>({x:d.day,y:d.n})),warn:kWarn});
  grid.appendChild(card({id:'kit',name,color:C.site,meta,updated:upd,pre,hint:'signups per day, notes',
    tileDefs:[{l:'Confirmed subscribers',v:fmt(k.confirmed)},{l:'New confirmed · last 7 days',v:fmt(week)},
              {l:'Unconfirmed',v:fmt(k.unconfirmed)}],
    post, series:daily.map(d=>({x:d.day,y:d.n})),seriesLabelFmt:fmt,chartOpts:{baseline:'zero',area:true,unit:'new confirmed'},
    chartLabel:'New confirmed subscribers per day · last 30 days · by signup day',top:null}));
})();

const cw=DATA.cws||{empty:true};
if(cw.empty){
  sumTile({id:'cws',name:'Search Grid',color:C.cws,big:null,label:'no pull yet'});
  grid.appendChild(card({id:'cws',name:'Search Grid (Chrome Web Store)',color:C.cws,meta:'official Chrome Web Store API · daily',
    tileDefs:[],empty:true,emptyMsg:'No pull yet — run cws_stats.py (see the stats-scraper README).'}));
} else {
  const ct=cw.tiles, cPre=[];
  cPre.push(freshLine(`pulled ${fmtDate(cw.pulled)} · data through ${fmtDate(cw.through)}`, daysAgo(cw.pulled), 1));
  if(cw.failedSince && cw.failedSince.length) cPre.push(warnLine(`daily pull failed on ${cw.failedSince.map(fmtDate).join(', ')} — numbers are from ${fmtDate(cw.pulled)}; see ~/.local/state/stats-scraper/logs/failures.log`));
  const cPost=[];
  const rm=cw.removed||{}, cl=cw.cleaned||[];
  if(!cw.hasCountry) cPost.push(warnLine("no country split in this pull, so Romania (my VPN testing) couldn't be removed — every figure includes it"));
  else if(cw.perDay) cPost.push(noteLine(`Romania (my own VPN testing) is taken out of installs and active users, day by day: <b>${fmt(rm.installs||0)}</b> installs removed. The store never splits <b>listing page views</b> by country, so those, the page-view line and the source/medium lists <b>include my testing</b>.`));
  else cPost.push(noteLine(`Romania (my own VPN testing) is subtracted from total installs (<b>${fmt(rm.installs||0)}</b> removed), but the store gave it only as a period total, so daily lines <b>include my testing</b>. Listing page views can't be split by country at all, so they include it too.`));
  const lists=document.createElement('div');
  const h=(t)=>{const d=document.createElement('div'); d.className='wlabel'; d.style.marginTop='14px'; d.textContent=t; return d;};
  if(cw.installsTrend && cw.installsTrend.length){ lists.appendChild(h('New installs per day · Romania removed')); lists.appendChild(lineChart(cw.installsTrend, C.cws, {baseline:'zero', area:false, labelFmt:fmt, unit:'installs'})); }
  lists.appendChild(weeklyBlock(cw.weekly, C.cws, 'listing page views · incl. my testing', 'page views'));
  lists.appendChild(h('Listing page views by source (utm_source) · all days, incl. my testing'));
  lists.appendChild(topList(cw.sources||[], C.cws));
  lists.appendChild(h('Listing page views by medium (utm_medium) · all days, incl. my testing'));
  lists.appendChild(topList(cw.mediums||[], C.cws));
  const cwi=week7((cw.installsTrend||[]).map(d=>d.y));
  sumTile({id:'cws',name:'Search Grid',color:C.cws,big:cwi?fmt(cwi.thisWeek):null,
    label:cwi?'installs · 7 days to '+fmtDate(cw.through):BUILDING,
    second:`<b>${fmt(ct.installs||0)}</b> installs all days · <b>${fmt(ct.users||0)}</b> active users`,
    delta:weekDeltaOr(cwi,'installs'),
    series:cw.installsTrend&&cw.installsTrend.length?cw.installsTrend:cw.trend,
    warn:(cw.failedSince&&cw.failedSince.length)?{level:'red',text:'daily pull failed'}
        :!cw.hasCountry?{level:'amber',text:'includes my VPN testing'}
        :daysAgo(cw.pulled)>1?{level:'amber',text:`pulled ${fmtDate(cw.pulled)}`}:null});
  grid.appendChild(card({id:'cws',name:'Search Grid (Chrome Web Store)',color:C.cws,
    hint:'Romania note, page views and installs per day, weekly change, sources',
    meta:`official Chrome Web Store API · ${cw.span} · daily listing page views (incl. my testing)`,
    updated:[updatedLine(cw.updated, 'daily, 4am', 30)], pre:cPre,
    tileDefs:[{l:'Installs · all days',v:fmt(ct.installs||0)},{l:'Active users · latest day',v:fmt(ct.users||0)},
              {l:'Active users · 7 days to latest day',v:fmt(ct.users7||0)},{l:'Listing page views · all days, incl. my testing',v:fmt(ct.pageViews||0)}],
    post:cPost, after:lists,
    series:cw.trend,seriesLabelFmt:fmt,chartOpts:{baseline:'zero',area:true,unit:'page views'},
    chartLabel:'Listing page views per day · incl. my testing',top:null}));
}

// Two stores on one date axis, cumulative totals at the end of each day,
// with a dashed line at the release date (drawn even before the first row).
function storeChart(daily, lines, marker){
  const W=400,H=150,padT=16,padB=22,padL=8,padR=10, ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg'); svg.setAttribute('viewBox',`0 0 ${W} ${H}`);
  const day=s=>Date.UTC(+s.slice(0,4),+s.slice(5,7)-1,+s.slice(8,10));
  const xs=daily.map(d=>day(d.x)).concat(marker?[day(marker.date)]:[]);
  let x0=Math.min(...xs), x1=Math.max(...xs); if(x1===x0) x1=x0+86400000;
  const vals=daily.flatMap(d=>lines.map(l=>d[l.key]).filter(v=>v!=null));
  const hi=Math.max(1,...vals)*1.15;
  const X=t=>padL+(t-x0)/(x1-x0)*(W-padL-padR), Y=v=>padT+(1-v/hi)*(H-padT-padB);
  const el=(tag,attrs,text)=>{const e=document.createElementNS(ns,tag); for(const k in attrs) e.setAttribute(k,attrs[k]); if(text!=null) e.textContent=text; svg.appendChild(e); return e;};
  el('line',{x1:padL,x2:W-padR,y1:H-padB,y2:H-padB,stroke:'var(--grid)','stroke-width':1});
  if(marker){ const mx=X(day(marker.date));
    el('line',{x1:mx,x2:mx,y1:padT-4,y2:H-padB,stroke:'var(--faint)','stroke-width':1,'stroke-dasharray':'3 3'});
    el('text',{x:mx+4,y:padT+4,class:'axis','text-anchor':'start'},`${marker.version} released ${fmtDate(marker.date)}`); }
  lines.forEach(l=>{
    const pts=daily.filter(d=>d[l.key]!=null).map(d=>[X(day(d.x)),Y(d[l.key])]);
    if(!pts.length) return;
    if(pts.length>1) el('path',{d:'M '+pts.map(p=>p.join(' ')).join(' L '),fill:'none',stroke:l.color,'stroke-width':2,'stroke-linejoin':'round','stroke-linecap':'round'});
    pts.forEach(p=>el('circle',{cx:p[0],cy:p[1],r:3,fill:l.color}));
    const last=daily.filter(d=>d[l.key]!=null).slice(-1)[0], lp=pts[pts.length-1];
    el('text',{x:lp[0]-6,y:Math.max(11,lp[1]-7),'text-anchor':'end',fill:l.color,'font-size':11,'font-weight':650},fmt(last[l.key]));
  });
  el('text',{x:padL,y:H-6,class:'axis','text-anchor':'start'},shortDate(new Date(x0).toISOString()));
  el('text',{x:W-padR,y:H-6,class:'axis','text-anchor':'end'},shortDate(new Date(x1).toISOString()));
  svg.addEventListener('pointermove',e=>{
    const r=svg.getBoundingClientRect(), rel=(e.clientX-r.left)/r.width*W;
    let best=null,bd=1e9; daily.forEach(d=>{const dd=Math.abs(X(day(d.x))-rel); if(dd<bd){bd=dd;best=d;}});
    if(!best) return;
    tip.innerHTML=fmtDate(best.x)+'<br>'+lines.map(l=>`${l.label}: <b>${best[l.key]==null?'—':fmt(best[l.key])}</b>`).join('<br>');
    tip.style.left=(e.clientX+12)+'px'; tip.style.top=(e.clientY-10)+'px'; tip.style.opacity=1;
  });
  svg.addEventListener('pointerleave',()=>{tip.style.opacity=0;});
  return svg;
}

const vx=DATA.vscode||{empty:true};
const vxMeta='OAT Cheatsheets VS Code extension · Marketplace + Open VSX public APIs';
if(vx.empty){
  const vPre=[];
  if(vx.status && !vx.status.ok) vPre.push(warnLine(`pull failed (${vx.status.error}) — no good pull on record yet`));
  sumTile({id:'vscode',name:'Cheatsheets',color:C.mkt,big:null,label:'no pull yet',
    warn:vx.status&&!vx.status.ok?{level:'red',text:'pull failed'}:null});
  grid.appendChild(card({id:'vscode',name:'Cheatsheets (VS Code stores)',color:C.mkt,meta:vxMeta,pre:vPre,
    tileDefs:[],empty:true,emptyMsg:'No pull yet — run vscode_stats.py pull (see the stats-scraper README).'}));
} else {
  const L=vx.latest||{}, vPre=[], vs=vx.status;
  if(vs && !vs.ok){ const t=new Date(vs.at).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
    vPre.push(warnLine(`stale: the last pull failed ${t} (${vs.error}) — showing the last good one`)); }
  if(vx.failedSince && vx.failedSince.length) vPre.push(warnLine(`daily pull failed on ${vx.failedSince.map(fmtDate).join(', ')}; see ~/.local/state/stats-scraper/logs/failures.log`));
  const sign=n=>n==null?'—':(n>0?'+':'')+fmt(n);
  const chg=(label,c,need)=>{ const d=document.createElement('div'); d.className='chg';
    d.innerHTML=c?`${label}: Marketplace <b>${sign(c.marketplace)}</b> downloads · Open VSX <b>${sign(c.openvsx)}</b> downloads <span class="wmuted">(since ${fmtDate(c.since.slice(0,10))})</span>`
                 :`${label}: <span class="wmuted">${need}</span>`; return d; };
  const box=document.createElement('div'); box.className='weekly';
  box.innerHTML='<div class="wlabel">Change in the totals</div>';
  box.appendChild(chg('Last 24 hours', vx.change24h, 'needs a pull from about a day before the latest'));
  box.appendChild(chg('Last 7 days', vx.change7d, 'needs a pull from about a week before the latest'));
  const lines=[{key:'marketplace',label:'Marketplace downloads',color:C.mkt},{key:'openvsx',label:'Open VSX downloads',color:C.ovsx}];
  const lg=document.createElement('div'); lg.className='legend';
  lg.innerHTML=lines.map(l=>`<span><i style="background:${l.color}"></i>${l.label}</span>`).join('');
  box.appendChild(lg);
  box.appendChild(storeChart(vx.daily||[], lines, vx.release));
  const n=document.createElement('div'); n.className='wnote';
  n.textContent=`Running download totals as of each day's last pull, one point per day, since the first pull (${fmtDate(vx.first.slice(0,10))}).`; box.appendChild(n);
  const vPost=[noteLine(`Both stores are counted in <b>downloads</b>. Marketplace also reports <b>installs</b>, a separate, smaller count: <b>${fmt(vx.marketplaceInstalls??0)}</b> to date. That is the figure its listing shows. Open VSX reports downloads only.`)];
  const c7=vx.change7d;
  sumTile({id:'vscode',name:'Cheatsheets',color:C.mkt,big:c7?sign(c7.openvsx):null,
    label:c7?'Open VSX downloads · 7 days':BUILDING,
    second:`<b>${fmt(L.marketplace??0)}</b> Marketplace · <b>${fmt(L.openvsx??0)}</b> Open VSX downloads to date${vx.version?' · v'+vx.version:''}`,
    delta:c7?`Marketplace <b>${sign(c7.marketplace)}</b> downloads in 7 days`:null,
    series:(vx.daily||[]).filter(d=>d.openvsx!=null).map(d=>({x:d.x,y:d.openvsx})),
    warn:(vs&&!vs.ok)?{level:'red',text:'last pull failed'}:(vx.failedSince&&vx.failedSince.length)?{level:'red',text:'daily pull failed'}:null});
  grid.appendChild(card({id:'vscode',name:'Cheatsheets (VS Code stores)',color:C.mkt,
    hint:'change in the totals, store chart, notes',
    meta:`${vxMeta} · ${vx.rows} pull${vx.rows===1?'':'s'}`,
    updated:[updatedLine(vx.updated, 'daily, 4:15am', 30)], pre:vPre,
    tileDefs:[{l:'Marketplace downloads · total to date',v:fmt(L.marketplace??0)},{l:'Open VSX downloads · total to date',v:fmt(L.openvsx??0)},
              {l:'Version',v:vx.version?'v'+vx.version:null}],
    post:vPost, extra:box, top:null}));
}

// Fallacy Detector: the web demo's Worker (runs, spend against its caps) and
// the PyPI package. Spend goes amber at 50% of its cap and red at 80%.
(function(){
  const F=DATA.fallacy||{}, w=F.worker, ws=F.workerStatus, py=F.pypi, ps=F.pypiStatus, pg=F.page;
  const name='Fallacy Detector', meta='web demo Worker /stats (hourly) · PyPI (daily, 4:20am) · demo page views from the GoatCounter export';
  const when=iso=>new Date(iso).toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'});
  const usd=v=>v==null?'—':'$'+(v<1?v.toFixed(v<0.1?3:2):v.toFixed(2));
  const level=(v,cap)=>{ if(v==null||!cap) return ''; const r=v/cap; return r>=0.8?'red':r>=0.5?'amber':''; };
  const upd=[];
  if(ws && ws.state!=='ok'){ const d=document.createElement('div'); d.className='fresh upd amber';
    d.textContent=ws.state==='no-token'?'Worker stats: no stats token since '+when(ws.since)
                                       :'Worker stats: unreachable since '+when(ws.since);
    upd.push(d); }
  if(w) upd.push(updatedLine(w.at, 'Worker stats: hourly', 2));
  const pre=[];
  if(ws && ws.state==='no-token') pre.push(noteLine(`${ws.error}. The dashboard reads the Worker's stats token from <code>~/.fallacy-stats-token</code> (mode 600); fd-stats has the same value in the keyring.`));
  else if(ws && ws.state==='error') pre.push(warnLine(`last /stats call failed (${ws.error})${w?' — showing the last good numbers':''}`));
  if(w && (w.todayCapHit||w.monthCapHit)) pre.push(warnLine(`${w.monthCapHit?'monthly':'daily'} spending cap hit: the demo is handing visitors the copy-the-prompt mode`));
  const fdWarn=(w&&(w.todayCapHit||w.monthCapHit))?{level:'red',text:`${w.monthCapHit?'monthly':'daily'} cap hit`}
    :(ws&&ws.state==='no-token')?{level:'amber',text:'no Worker stats token'}
    :(ws&&ws.state!=='ok')?{level:'amber',text:'Worker stats unreachable'}:null;
  if(!w){
    sumTile({id:'fallacy',name,color:C.fd,big:null,label:'no Worker stats yet',warn:fdWarn});
    grid.appendChild(card({id:'fallacy',name,color:C.fd,meta,updated:upd,pre,tileDefs:[],empty:true,
      emptyMsg:'No Worker stats yet — run fallacy_stats.py worker (see the stats-scraper README).'}));
    return;
  }
  const monthLv=level(w.monthSpent,w.monthCap), dayLv=level(w.todaySpent,w.todayCap);
  const tl=tiles([{l:'Analyze runs · last 7 days'+(w.weekApprox?' (approx.)':''),v:fmt(w.weekRuns)},
                  {l:'Spend this month · cap '+usd(w.monthCap),v:`${usd(w.monthSpent)} <small>/ ${usd(w.monthCap)}</small>`}]);
  const nEl=tl.querySelectorAll('.n'); if(monthLv&&nEl[1]) nEl[1].classList.add(monthLv);
  const box=document.createElement('div');
  box.appendChild(tl);
  const m=document.createElement('div'); m.className='meter';
  const pct=Math.min(100,(w.todaySpent||0)/w.todayCap*100);
  m.innerHTML=`<div class="mtop"><span>Spend today (${fmtDate(w.day)}, UTC)</span><span><b>${usd(w.todaySpent)}</b> of ${usd(w.todayCap)} · ${Math.round(pct)}%</span></div>`+
    `<div class="mbar"><div class="mfill ${dayLv}" style="width:${Math.max(pct,pct>0?1.5:0)}%"></div>`+
    `<div class="mtick" style="left:50%"></div><div class="mtick" style="left:80%"></div></div>`;
  box.appendChild(m);
  // In view: the two numbers and today's spend meter. Under Details: the rest.
  const box2=document.createElement('div');
  const kv=document.createElement('div'); kv.className='kv';
  const runs=n=>n===1?'Analyze run':'Analyze runs';
  // Both kinds of refusal, when the Worker reports them. On the day it began
  // to, some earlier refusals have no kind; they're said to be missing one.
  const kinds=(all,rate,cap)=>{ if(rate==null||cap==null||!all) return '';
    const none=all-rate-cap;
    return ` <span class="wmuted">(${fmt(rate)} by visitor limits, ${fmt(cap)} by spending caps${none>0?`, ${fmt(none)} not recorded`:''})</span>`; };
  const fromRows=w.weekSource!=='history', about=fromRows?' <span class="wmuted">(approx.)</span>':'';
  const visitors=n=>n===1?'visitor':'visitors';
  const visToday=w.todayVisitors==null?'<span class="wmuted">not reported by this version of the Worker</span>'
    :`<b>${fmt(w.todayVisitors)}</b> ${visitors(w.todayVisitors)}`;
  const visWeek=w.weekVisitors==null?'<span class="wmuted">not recorded yet</span>'
    :`<b>${fmt(w.weekVisitors)}</b>${about} <span class="wmuted">(added up day by day${fromRows&&w.weekVisitorsDays<7?`; ${w.weekVisitorsDays} of 7 days recorded`:''})</span>`;
  const rows=[['Runs today',`<b>${fmt(w.todayRuns)}</b> ${runs(w.todayRuns)}`],
    ['Runs this month',`<b>${fmt(w.monthRuns)}</b> ${runs(w.monthRuns)}`],
    ['Runs since tracking began',`<b>${fmt(w.totalRuns)}</b> ${runs(w.totalRuns)} <span class="wmuted">(first pull ${fmtDate(w.first.slice(0,10))})</span>`],
    ['Visitors today',visToday],
    ['Visitors, last 7 days',visWeek],
    ['Turned away today',`<b>${fmt(w.todayAway)}</b>${kinds(w.todayAway,w.todayRateLimited,w.todayCapRefused)}`],
    ['Turned away, last 7 days',`<b>${fmt(w.weekAway)}</b>${about}${kinds(w.weekAway,w.weekRateLimited,w.weekCapRefused)}`]];
  if(w.capHitDays && w.capHitDays.length) rows.push(['Daily cap hit',w.capHitDays.map(fmtDate).join(', ')]);
  kv.innerHTML=rows.map(([k,v])=>`<span>${k}</span><span>${v}</span>`).join('');
  kv.style.marginTop='0';
  box2.appendChild(kv);
  // PyPI, site visits, version
  const more=document.createElement('div'); more.className='weekly';
  let pyHtml;
  if(!py) pyHtml='<span class="wmuted">no pull yet</span>';
  else if(py.noData) pyHtml='<span class="wmuted">no data yet</span> <span class="wmuted">(pypistats has nothing for a new package until its daily import catches up)</span>';
  else pyHtml=`<b>${fmt(py.last_day)}</b> downloads last day · <b>${fmt(py.last_week)}</b> last week · <b>${fmt(py.last_month)}</b> last month`;
  let pyStale='';
  if(ps && ps.state==='error') pyStale=` <span style="color:var(--p0)">· last pull failed ${when(ps.at)} (${ps.error})</span>`;
  const pgHtml=pg?`<b>${fmt(pg.week)}</b> pageviews last 7 days · <b>${fmt(pg.views)}</b> since the reset (${fmt(pg.firstVisits)} first visits)`+
      (pg.coveredTo?` <span class="wmuted">· export through ${fmtDate(pg.coveredTo.slice(0,10))}</span>`:''):'<span class="wmuted">no site export</span>';
  more.innerHTML='<div class="wlabel">Package and page</div><div class="kv">'+
    `<span>PyPI downloads</span><span>${pyHtml}${pyStale}</span>`+
    `<span>Demo page views</span><span>${pgHtml}</span>`+
    `<span>PyPI version</span><span>${py&&py.version?'<b>v'+py.version+'</b>':'—'}${py?` <span class="wmuted">(checked ${when(py.at)})</span>`:''}</span>`+
    '</div>';
  if(F.pypiFailedSince && F.pypiFailedSince.length) more.appendChild(warnLine(`daily PyPI pull failed on ${F.pypiFailedSince.map(fmtDate).join(', ')}; see ~/.local/state/stats-scraper/logs/failures.log`));
  box2.appendChild(more);
  const post=[noteLine(`Spend is the Worker's own estimate (${w.model||'model unknown'} at list price), usually a little above the real bill. Amber at 50% of a cap, red at 80%. Days are UTC, as the Worker counts them.`)];
  post[0].style.margin='12px 0 0';
  const lvRank={'':0,amber:1,red:2}, worst=lvRank[dayLv]>lvRank[monthLv]?dayLv:monthLv;
  sumTile({id:'fallacy',name,color:C.fd,big:fmt(w.weekRuns),label:'Analyze runs · last 7 days'+(w.weekApprox?' (approx.)':''),
    second:`<b>${usd(w.monthSpent)}</b> of ${usd(w.monthCap)} this month · today <b>${usd(w.todaySpent)}</b>`,
    meter:{pct:w.monthCap?(w.monthSpent||0)/w.monthCap*100:0,level:worst},warn:fdWarn});
  const c=card({id:'fallacy',name,color:C.fd,meta:meta+` · ${w.rows} pull${w.rows===1?'':'s'}`,updated:upd,pre,tileDefs:[],
    head:[box],extra:box2,top:null,after:post[0],hint:'runs, visitors, turned away, PyPI, demo page, spend note'});
  grid.appendChild(c);
})();

document.getElementById('foot').textContent=
  'Self-contained snapshot — rebuilt hourly (GitHub, live site counts and referrers, Stripe, Buy Me a Coffee, Kit, LinkedIn exports picked up from Downloads), at 4am (Chrome Web Store, plus a backup commit) and after the Sunday Substack pull; the Cheatsheets VS Code store counts are pulled at 4:15am and the Fallacy Detector PyPI numbers at 4:20am, and show from the next hourly rebuild; the Fallacy Detector Worker stats are pulled hourly. Ages are measured from when you open the page. Data stays on this machine. Refresh now (at '+((DATA.refresh||{}).server||'the local server')+') pulls only the free sources, at most once every 5 minutes.';

renderSummary();
// "Mark seen": the server copies the tile numbers this page was built from
// to baseline.json and rebuilds; the page then reloads to show no changes.
// Shown only when the page is served by dashboard-server.py.
(function(){
  const b=document.getElementById('markseen'), msg=document.getElementById('chmsg');
  const say=(t,err)=>{ msg.textContent=t||''; msg.className='cmsg'+(err?' err':''); };
  fetch('/status',{cache:'no-store'}).then(r=>{ if(r.ok) b.hidden=false; }).catch(()=>{});
  b.onclick=async()=>{
    b.disabled=true; b.textContent='Saving…'; say('');
    try{
      const res=await fetch('/baseline',{method:'POST',headers:{'X-OAT-Refresh':'1'},cache:'no-store'});
      const body=await res.json().catch(()=>({error:'HTTP '+res.status}));
      if(res.ok){ location.reload(); return; }
      say(body.error||('HTTP '+res.status), true);
    }catch(e){ say('The dashboard server didn’t answer: '+e.message, true); }
    b.disabled=false; b.textContent='Mark seen';
  };
})();
// Expand all / Collapse all: every panel's Details, remembered like a single toggle.
function setAll(open){ document.querySelectorAll('details.more').forEach(d=>{ d.open=open; }); }
document.getElementById('openall').onclick=()=>setAll(true);
document.getElementById('closeall').onclick=()=>setAll(false);
// Opened at #p-<panel> (a bookmark, or a tile clicked before a reload): open that panel's Details.
{ const m=/^#p-([\w-]+)$/.exec(location.hash||''); const d=m&&document.querySelector(`#p-${m[1]} details.more`);
  if(d && !d.open) d.open=true; }

// Header timers: time since the free sources last refreshed (counting up) and
// until the hourly timer next fires (counting down), both from DATA.refresh.
(function(){
  const r=DATA.refresh||{}, el=document.getElementById('timers');
  const last=r.last?new Date(r.last):null, every=(r.every||0)*1000;
  let next=r.next?new Date(r.next):null;
  const pad=n=>String(n).padStart(2,'0');
  function since(){ if(!last) return 'unknown';
    const m=Math.max(0,Math.floor((Date.now()-last)/60000));
    return m<1?'just now':m<60?m+' min ago':m<48*60?Math.floor(m/60)+' h '+(m%60)+' min ago':Math.floor(m/1440)+' days ago'; }
  function until(){ if(!next) return 'unknown';
    let approx=false;
    while(every && next<=Date.now()){ next=new Date(+next+every); approx=true; }
    const s=Math.max(0,Math.round((next-Date.now())/1000));
    if(s===0) return 'due now';
    const h=Math.floor(s/3600), mm=Math.floor(s%3600/60), ss=s%60;
    return (approx?'~':'')+(h?h+':'+pad(mm):mm)+':'+pad(ss); }
  function tick(){ el.innerHTML=`Last refresh: <b>${since()}</b> · Next refresh in: <b>${until()}</b>`; }
  tick(); setInterval(tick,1000);
})();

// Refresh button: only when served by the local dashboard server (bin/dashboard-server.py),
// which runs the free pulls and rebuilds. Opened as a file, the page can't start them, so it's hidden.
// POST /refresh starts a background job; the page polls /refresh/status about once a second and
// shows each step (spinner, check, or a red X with the error). All done: reload. Any failed: the
// checklist stays up so the error can be read.
(function(){
  if(!/^https?:$/.test(location.protocol)) return;
  const b=document.getElementById('refresh'), msg=document.getElementById('rmsg'), list=document.getElementById('steps');
  const say=(t,err)=>{ msg.textContent=t||''; msg.className='rmsg'+(err?' err':''); };
  let polling=false, misses=0, cool=null;
  const busy=on=>{ b.disabled=on; b.textContent=on?'Refreshing…':'Refresh now'; };
  // Built once per job and updated in place, so the running step's spinner keeps
  // turning (re-creating it every poll restarted its animation each second).
  const rows={};
  const mmss=t=>{ t=Math.max(0,Math.round(t)); return Math.floor(t/60)+':'+String(t%60).padStart(2,'0'); };
  function render(steps){
    list.hidden=!steps.length;
    if(Object.keys(rows).join()!==steps.map(s=>s.key).join()){
      list.textContent=''; for(const k in rows) delete rows[k];
      for(const st of steps){
        const li=document.createElement('li'), mark=document.createElement('span'), name=document.createElement('span'),
              el=document.createElement('span'), why=document.createElement('span');
        mark.className='st'; el.className='el'; why.className='why'; why.hidden=true;
        name.append(document.createTextNode(st.name+' '),el); li.append(mark,name,why); list.append(li);
        rows[st.key]={li,mark,el,why,state:null,st};
      }
    }
    for(const st of steps){
      const r=rows[st.key]; r.st=st;
      if(r.state!==st.state){
        r.state=st.state; r.li.className=st.state; r.mark.textContent='';
        if(st.state==='running'){ const s=document.createElement('span'); s.className='spin'; s.setAttribute('aria-label','running'); r.mark.append(s); }
        else r.mark.textContent=st.state==='done'?'✓':st.state==='failed'?'✗':'·';
      }
      r.why.hidden=!(st.state==='failed'&&st.error); r.why.textContent=st.state==='failed'?(st.error||''):'';
    }
    tickElapsed();
  }
  // The running step's elapsed time, against how long it took last time.
  function tickElapsed(){
    for(const k in rows){ const {st,el}=rows[k];
      if(st.state==='running'&&st.startedAt) el.textContent=mmss((Date.now()-Date.parse(st.startedAt))/1000)+(st.typical?' / ~'+mmss(st.typical):'');
      else if(st.state==='done'&&st.seconds!=null) el.textContent='('+mmss(st.seconds)+')';
      else el.textContent='';
    }
  }
  setInterval(tickElapsed,500);
  async function poll(){
    if(polling) return; polling=true; misses=0; busy(true); say('');
    while(true){
      let st=null;
      try{ const r=await fetch('/refresh/status',{cache:'no-store'}); if(r.ok) st=await r.json(); }catch(e){}
      if(!st){ if(++misses>=5){ say('Lost touch with the dashboard server.',true); break; } }
      else{
        misses=0; render(st.steps||[]);
        if(!st.running){
          const failed=(st.steps||[]).filter(x=>x.state==='failed');
          if(!failed.length){ say('Done. Reloading…'); location.reload(); return; }
          const rebuilt=(st.steps||[]).some(x=>x.key==='rebuild'&&x.state==='done');
          say(failed.length+' step'+(failed.length>1?'s':'')+' failed.'+(rebuilt?' The dashboard was rebuilt with the rest; reload to see it.':''),true);
          break;
        }
      }
      await new Promise(res=>setTimeout(res,1000));
    }
    polling=false; busy(false);
  }
  function cooldown(secs){
    clearInterval(cool);
    const until=Date.now()+secs*1000;
    const tick=()=>{ const s=Math.ceil((until-Date.now())/1000);
      if(s<=0){ clearInterval(cool); say('You can refresh now.'); return; }
      say('Refreshed less than 5 minutes ago. Allowed again in '+Math.floor(s/60)+':'+String(s%60).padStart(2,'0')+'.'); };
    tick(); cool=setInterval(tick,1000);
  }
  fetch('/refresh/status',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(st=>{
    if(!st) return;
    b.hidden=false;
    if(st.running) poll();
  }).catch(()=>{});
  b.onclick=async()=>{
    clearInterval(cool); busy(true); say('');
    try{
      const res=await fetch('/refresh',{method:'POST',headers:{'X-OAT-Refresh':'1'},cache:'no-store'});
      const body=await res.json().catch(()=>({error:'HTTP '+res.status}));
      if(res.ok||res.status===409){ poll(); return; }
      busy(false);
      if(res.status===429&&body.retryAfter){ cooldown(body.retryAfter); return; }
      say(body.error||('HTTP '+res.status), true);
    }catch(e){ busy(false); say('The dashboard server didn’t answer: '+e.message, true); }
  };
})();

// LinkedIn "Get new export": only when served by the dashboard server. The server opens
// LinkedIn's content analytics page in the browser and watches ~/Downloads for 10 minutes;
// you pick Past 365 days and click Export there yourself. Nothing here touches LinkedIn.
// When the export has been imported and the dashboard rebuilt, the page says so (it has
// no live update, so: reload).
(function(){
  if(!/^https?:$/.test(location.protocol)) return;
  const panel=document.getElementById('p-linkedin'); if(!panel) return;
  const box=document.createElement('div'); box.className='lxget'; box.hidden=true;
  box.innerHTML='<div class="row"><button class="refresh" type="button">Get new export</button><span class="rmsg" aria-live="polite"></span></div>'
    +'<div class="lxsteps">Pick Past 365 days, click Export, leave the file in Downloads.</div>';
  const meta=panel.querySelector('.meta'); (meta||panel.querySelector('h2')).after(box);
  const b=box.querySelector('button'), msg=box.querySelector('.rmsg');
  const say=(h,err)=>{ msg.innerHTML=h||''; msg.className='rmsg'+(err?' err':''); };
  const clock=iso=>new Date(iso).toLocaleTimeString('en-US',{timeZone:'America/Chicago',hour:'numeric',minute:'2-digit'});
  let timer=null;
  function show(st){
    if(st.state==='watching'){ b.disabled=false; say('Watching Downloads for the export until '+clock(st.until)+'.'); return true; }
    if(st.state==='importing'){ b.disabled=true; say('Importing '+(st.file||'the export')+'…'); return true; }
    b.disabled=false;
    if(st.state==='imported') say('Imported, <a href="">reload</a>');
    else if(st.state==='timeout') say('No export arrived in 10 minutes. Press again when you’re ready.',true);
    else if(st.state==='failed') say(st.message||'The import failed.',true);
    return false;
  }
  async function poll(){
    clearTimeout(timer);
    let st=null;
    try{ const r=await fetch('/linkedin/status',{cache:'no-store'}); if(r.ok) st=await r.json(); }catch(e){}
    if(!st){ say('Lost touch with the dashboard server.',true); b.disabled=false; return; }
    if(show(st)) timer=setTimeout(poll,3000);
  }
  fetch('/linkedin/status',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(st=>{
    if(!st) return;
    box.hidden=false;
    if(st.state==='watching'||st.state==='importing') poll();
  }).catch(()=>{});
  b.onclick=async()=>{
    b.disabled=true; say('Opening LinkedIn…');
    try{
      const res=await fetch('/linkedin/export',{method:'POST',headers:{'X-OAT-Refresh':'1'},cache:'no-store'});
      const body=await res.json().catch(()=>({error:'HTTP '+res.status}));
      if(!res.ok){ b.disabled=false; say(body.error||('HTTP '+res.status),true); return; }
      poll();
    }catch(e){ b.disabled=false; say('The dashboard server didn’t answer: '+e.message,true); }
  };
})();

// Font-size control: scales the whole page via CSS zoom; remembered per viewer.
(function(){
  const root=document.documentElement;
  let z=1.3;
  try{ const s=localStorage.getItem('oat-dash-zoom'); if(s){ const p=parseFloat(s); if(p) z=p; } }catch(e){}
  const clamp=v=>Math.min(2.2,Math.max(0.8,Math.round(v*20)/20));
  const apply=()=>{ z=clamp(z); root.style.setProperty('--zoom',z);
    try{ localStorage.setItem('oat-dash-zoom',z); }catch(e){} };
  apply();
  document.getElementById('fup').onclick=()=>{ z+=0.1; apply(); };
  document.getElementById('fdn').onclick=()=>{ z-=0.1; apply(); };
})();
</script>
</body>
</html>
"""


def daily_strip():
    """The "Daily" row of links at the top of the page, from daily-links.json:
    a list of {label, url}. No file or no links: no row. A file that can't be
    read, or an entry without a label and an http(s) url, is reported and
    skipped, so a typo there never stops the build."""
    try:
        with open(DAILY_LINKS, encoding="utf-8") as f:
            text = f.read()
        links = json.loads(text) if text.strip() else []
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as e:
        print(f"daily links: can't read {DAILY_LINKS}: {e}", file=sys.stderr)
        return ""
    if not isinstance(links, list):
        print(f"daily links: {DAILY_LINKS} isn't a list", file=sys.stderr)
        return ""
    row = []
    for link in links:
        label, url = (link.get("label"), link.get("url")) if isinstance(link, dict) else (None, None)
        if not (isinstance(label, str) and label.strip() and isinstance(url, str)
                and re.match(r"https?://", url)):
            print(f"daily links: skipped {link!r} (needs a label and an http(s) url)", file=sys.stderr)
            continue
        row.append(f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(label)}</a>')
    if not row:
        return ""
    return '<nav class="daily" aria-label="Daily"><span>Daily:</span>' + "".join(row) + "</nav>\n"


# "<" escaped: referrer names come from the web, and "</script>" in one
# would end the data block early. JSON.parse reads \u003c back as "<".
out_html = HTML.replace("__DAILY__", daily_strip()).replace("__DATA__", json.dumps(DATA).replace("<", "\\u003c"))
with open(OUT, "w") as f:
    f.write(out_html)
print(f"wrote {OUT} ({len(out_html):,} bytes)")
print("sources:",
      "stats" if os.path.exists(STATS) else "stats:MISSING",
      "github" if os.path.exists(GH) else "github:MISSING",
      "site" if os.path.exists(PV) else "site:MISSING")

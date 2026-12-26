#!/usr/bin/env python3
"""Where OAT site visitors come from: GoatCounter referrers and campaigns.

Reads GoatCounter's stats API (4 requests a run; the limit is 4 a second):
  GET /stats/toprefs?start=<local midnight>&end=<next hour>&limit=100    today
  GET /stats/toprefs?start=<6 days before local midnight>&end=...         last 7 days
  GET /stats/campaigns?start=<7 days>&end=...                            utm_campaign counts
  GET /stats/hits?start=<7 days>&end=...&limit=20                        top pages, same window
Times are sent in UTC, rounded to the hour as the API asks; "today" starts at
this machine's local midnight (Central for the site), like GoatCounter's days.
GoatCounter names a visit with no referrer "" (direct); it's shown as
"(direct)". Counts are visitors, not pageviews.

Reddit (reddit.com, old.reddit.com, any *.reddit.com, redd.it), Hacker
News (news.ycombinator.com, GoatCounter's "Hacker News") and LinkedIn
(linkedin.com, any *.linkedin.com, lnkd.in, the Android app's
com.linkedin.android, GoatCounter's "LinkedIn") are
added up under those names, for the site tile's "Reddit N · HN N today" and
the Pages & sources tile. linkedin_campaign() says which utm_campaign values
are LinkedIn's (oat-standards standards/utm-campaign-tags.md).

Writes ~/oat-data/stats/goatcounter-refs.json (override with --out):
  {"fetched": "<UTC ISO>", "status": "ok" | "no-key" | "error",
   "today": {"from": "<UTC ISO>", "refs": [{"name", "count"}, ...], "groups": {"reddit": N, "hn": N, "linkedin": N}},
   "week":  {"from": "<UTC ISO>", "refs": [...], "groups": {...},
             "pages": [{"path", "title", "count"}, ...]},   # visitors per page, most first
   "campaigns": [{"name", "count"}, ...],    # last 7 days
   "error": "...", "errorAt": "...", "noKeySince": "..."}
refs hold up to 100 rows, most first; the tile and panel show the top 10 and
the full table. On an error the last good numbers are kept, marked with it.

Uses the same keyring key as goatcounter_recent.py (service oat-stats,
account goatcounter-api-key). A missing key writes status "no-key" and exits 0
(1 with --require-key, for Refresh now); goatcounter_recent.py already raises
the one missing-key alert, so this one doesn't repeat it.
Overrides (for tests): GOATCOUNTER_API, GOATCOUNTER_TEST_KEY.

Usage: python3 -I goatcounter_refs.py [--dry-run] [--require-key] [--out DIR]
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SITE = os.environ.get("GOATCOUNTER_SITE", "owensappliedthinking")
API = os.environ.get("GOATCOUNTER_API", f"https://{SITE}.goatcounter.com/api/v0")
DEFAULT_OUT = Path.home() / "oat-data" / "stats"
FILE = "goatcounter-refs.json"
KEY_ACCOUNT = os.environ.get("GOATCOUNTER_KEY_ACCOUNT") or "goatcounter-api-key"
KEPT = ("today", "week", "campaigns", "fetched")
GAP = 0.3  # seconds between requests: under GoatCounter's 4 a second


def keyring_key():
    if os.environ.get("GOATCOUNTER_TEST_KEY"):  # tests against a stub only
        return os.environ["GOATCOUNTER_TEST_KEY"]
    try:
        r = subprocess.run(["secret-tool", "lookup", "service", "oat-stats", "account", KEY_ACCOUNT],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None


def get(key, path, params, attempts=3):
    if not (key.isascii() and key.isprintable()) or " " in key:
        # http.client would refuse it with a message that has the whole key in it.
        raise RuntimeError("the GoatCounter API key in the keyring has a space, a line break or an odd character in it; store it again")
    url = f"{API}{path}?" + urllib.parse.urlencode(params)
    for i in range(attempts):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}",
                                                   "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            hint = {401: " (key missing or wrong)", 403: " (key lacks permission to read stats)"}.get(e.code, "")
            raise RuntimeError(f"GoatCounter answered {e.code}{hint} for {path}") from None
        except urllib.error.URLError as e:
            if i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"couldn't reach GoatCounter: {e.reason}") from None


def group(name):
    """'reddit', 'hn', 'linkedin' or None for a GoatCounter referrer name."""
    n = (name or "").strip().lower()
    host = n.split("/", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    if host in ("reddit", "redd.it") or host == "reddit.com" or host.endswith(".reddit.com"):
        return "reddit"
    if host == "news.ycombinator.com" or n in ("hacker news", "hackernews"):
        return "hn"
    if (host in ("linkedin", "linkedin.com", "lnkd.in") or host.endswith(".linkedin.com")
            or host.startswith("com.linkedin.")):   # the Android app (android-app://com.linkedin.android)
        return "linkedin"
    return None


# utm_campaign values that mean LinkedIn: "linkedin" (posts and carousels),
# "linkedin-<place>" (linkedin-profile: the profile's website link), and
# "featured" (the profile's Featured section, tagged Dec 17).
LINKEDIN_CAMPAIGNS = ("featured",)


def linkedin_campaign(name):
    n = (name or "").strip().lower()
    return n == "linkedin" or n.startswith("linkedin-") or n.startswith("linkedin_") or n in LINKEDIN_CAMPAIGNS


def rows(resp, what):
    stats = resp.get("stats")
    if not isinstance(stats, list):
        raise RuntimeError(f"unexpected reply from {what} (keys: {sorted(resp)})")
    out = [{"name": s.get("name") or "(direct)", "count": int(s.get("count") or 0)} for s in stats]
    return sorted(out, key=lambda r: -r["count"])


def pages(resp):
    """Top pages from /stats/hits: [{"path", "title", "count"}], most first.
    Events (event: true) aren't pages; counts are visitors, like the refs."""
    hits = resp.get("hits")
    if not isinstance(hits, list):
        raise RuntimeError(f"unexpected reply from /stats/hits (keys: {sorted(resp)})")
    out = [{"path": h.get("path") or "/", "title": h.get("title") or "", "count": int(h.get("count") or 0)}
           for h in hits if not h.get("event")]
    return sorted((p for p in out if p["count"]), key=lambda p: (-p["count"], p["path"]))


def groups(refs):
    g = {"reddit": 0, "hn": 0, "linkedin": 0}
    for r in refs:
        k = group(r["name"])
        if k:
            g[k] += r["count"]
    return g


def windows(now, tz):
    """UTC ISO start of today (local midnight), of 7 local days, and the next whole hour."""
    f = lambda t: t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    midnight = dt.datetime.combine(now.astimezone(tz).date(), dt.time(), tz)
    end = (now + dt.timedelta(hours=1)).astimezone(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    return f(midnight), f(midnight - dt.timedelta(days=6)), f(end)


def pull(key, now, tz):
    today_from, week_from, end = windows(now, tz)
    today = rows(get(key, "/stats/toprefs", {"start": today_from, "end": end, "limit": 100}), "/stats/toprefs")
    time.sleep(GAP)
    week = rows(get(key, "/stats/toprefs", {"start": week_from, "end": end, "limit": 100}), "/stats/toprefs")
    time.sleep(GAP)
    camps = rows(get(key, "/stats/campaigns", {"start": week_from, "end": end, "limit": 100}), "/stats/campaigns")
    time.sleep(GAP)
    top = pages(get(key, "/stats/hits", {"start": week_from, "end": end, "limit": 20}))
    return {"today": {"from": today_from, "refs": today, "groups": groups(today)},
            "week": {"from": week_from, "to": end, "refs": week, "groups": groups(week), "pages": top},
            "campaigns": camps}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)


def main(argv=None, now=None, tz=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--dry-run", action="store_true", help="say what would be fetched; no network, no writes")
    ap.add_argument("--require-key", action="store_true", help="exit 1 when the keyring has no API key (still writes status no-key)")
    a = ap.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    tz = tz or dt.datetime.now().astimezone().tzinfo
    path = a.out / FILE
    key = keyring_key()
    if a.dry_run:
        t, w, e = windows(now, tz)
        print(f"goatcounter-refs: key in keyring: {'yes' if key else 'NO (would write status no-key)'}")
        print(f"goatcounter-refs: would GET {API}/stats/toprefs (from {t} and {w} to {e}), /stats/campaigns and /stats/hits -> {path}")
        return 0
    try:
        prev = json.loads(path.read_text())
    except Exception:
        prev = {}
    fetched = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not key:
        since = prev.get("noKeySince") if prev.get("status") == "no-key" else None
        write(path, {**{k: prev[k] for k in KEPT if k in prev and k != "fetched"},
                     "fetched": fetched, "status": "no-key", "noKeySince": since or fetched})
        print(f"goatcounter-refs FAILED: no API key in the keyring (service oat-stats, account {KEY_ACCOUNT})")
        return 1 if a.require_key else 0
    try:
        data = pull(key, now, tz)
    except Exception as e:
        write(path, {**{k: prev[k] for k in KEPT if k in prev},
                     "status": "error", "error": str(e), "errorAt": fetched})
        print(f"goatcounter-refs: {e}", file=sys.stderr)
        return 1
    write(path, {"fetched": fetched, "status": "ok", **data})
    g = data["today"]["groups"]
    print(f"goatcounter-refs: {len(data['week']['refs'])} referrer(s) in 7 days; today Reddit {g['reddit']} · HN {g['hn']}; "
          f"{len(data['campaigns'])} campaign(s) -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

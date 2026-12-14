#!/usr/bin/env python3
"""Pull install counts for the OAT Cheatsheets VS Code extension
(owencorpening.oat-cheatsheets) from its two stores. Stdlib only, no keys.

  VS Code Marketplace  POST the public gallery extensionquery API; reads
                       statistics "install" (what the listing page shows as
                       installs), "updateCount" and "downloadCount". The API
                       leaves a statistic out until it's non-zero (on
                       2026-12-03 there was no updateCount or averagerating),
                       so a missing one counts as 0.
  Open VSX             GET https://open-vsx.org/api/owencorpening/oat-cheatsheets;
                       reads downloadCount and version.

Each pull appends one row to ~/oat-data/stats/vscode/history.csv (override
with --out): timestamp_utc, marketplace_installs, marketplace_updates,
openvsx_downloads, version, marketplace_downloads. version is the
Marketplace's (Open VSX's if the Marketplace gave none). Rows are cumulative
totals, so the dashboard reads changes from the difference between rows.

Each store gets 3 attempts, 5 then 10 seconds apart. If either still fails,
nothing is appended (the last good row stands) and status.json records the
error, so the dashboard marks the panel stale; the exit code is 1.

Run daily at 04:15 by stats-vscode.timer (bin/stats-vscode-pull.sh), and by
the dashboard's Refresh now with --force.

Guard (pull_guard.py, shared with the other pulls): a run on the same day as
vscode.lastRun does nothing. --force ignores it and records
vscode.lastForcedRun instead, so a manual pull never makes the scheduled one
a no-op. --dry-run shows the guard decision and what would be fetched,
without calling either store or writing; --today pretends it's another date.
"""

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
# Run as `python3 -I`, which leaves the script's own directory off sys.path;
# add it back for pull_guard only.
sys.path.insert(0, str(HERE))
import pull_guard  # noqa: E402

CONFIG = HERE / "config.local.json"
DEFAULT_OUT = Path.home() / "oat-data" / "stats" / "vscode"
EXTENSION = "owencorpening.oat-cheatsheets"
PUBLISHER, NAME = EXTENSION.split(".", 1)

MARKETPLACE_URL = ("https://marketplace.visualstudio.com/_apis/public/gallery/"
                   "extensionquery?api-version=7.2-preview.1")
MARKETPLACE_HEADERS = {"Content-Type": "application/json",
                       "Accept": "application/json;api-version=7.2-preview.1"}
# filterType 7 = extension name; flags 914 = versions, files, categories,
# statistics, latest version only.
MARKETPLACE_BODY = {"filters": [{"criteria": [{"filterType": 7, "value": EXTENSION}]}], "flags": 914}
OPENVSX_URL = f"https://open-vsx.org/api/{PUBLISHER}/{NAME}"

FIELDS = ["timestamp_utc", "marketplace_installs", "marketplace_updates",
          "openvsx_downloads", "version", "marketplace_downloads"]
ATTEMPTS = 3
RELEASE = ("2026-12-01", "0.2.0")   # first store release, drawn on the dashboard chart
LOCAL_TZ = ZoneInfo("America/Chicago")  # dashboard days, as for the site panel
USER_AGENT = "oat-stats/1 (stats-scraper vscode_stats.py)"


class VscodeStatsError(Exception):
    pass


# ---------- parsers (tested against saved responses, testdata/) ----------

def parse_marketplace(data):
    """{installs, updates, downloads, version, rating} from an extensionquery answer."""
    try:
        exts = data["results"][0]["extensions"]
    except (KeyError, IndexError, TypeError):
        raise VscodeStatsError("Marketplace answer has no results[0].extensions") from None
    ext = next((e for e in exts
                if f"{(e.get('publisher') or {}).get('publisherName', '')}.{e.get('extensionName', '')}".lower()
                == EXTENSION), None)
    if ext is None:
        raise VscodeStatsError(f"Marketplace doesn't list {EXTENSION}")
    if "statistics" not in ext:
        raise VscodeStatsError("Marketplace answer has no statistics (wrong flags?)")
    stats = {s.get("statisticName"): s.get("value") for s in ext["statistics"] or []}

    def count(name):
        try:
            return int(float(stats.get(name) or 0))
        except (TypeError, ValueError):
            raise VscodeStatsError(f"Marketplace statistic {name} isn't a number: {stats.get(name)!r}") from None

    versions = ext.get("versions") or []
    rating = stats.get("averagerating")
    return {"installs": count("install"), "updates": count("updateCount"),
            "downloads": count("downloadCount"),
            "version": (versions[0].get("version") if versions else "") or "",
            "rating": float(rating) if rating is not None else None}


def parse_openvsx(data):
    """{downloads, version} from the Open VSX extension endpoint."""
    if not isinstance(data, dict):
        raise VscodeStatsError("Open VSX answer isn't a JSON object")
    if data.get("error"):
        raise VscodeStatsError(f"Open VSX: {data['error']}")
    if f"{data.get('namespace', '')}.{data.get('name', '')}".lower() != EXTENSION:
        raise VscodeStatsError(f"Open VSX answered for {data.get('namespace')}.{data.get('name')}, not {EXTENSION}")
    if "downloadCount" not in data:
        raise VscodeStatsError("Open VSX answer has no downloadCount")
    try:
        downloads = int(data["downloadCount"])
    except (TypeError, ValueError):
        raise VscodeStatsError(f"Open VSX downloadCount isn't a number: {data['downloadCount']!r}") from None
    return {"downloads": downloads, "version": data.get("version") or ""}


# ---------- network ----------

def fetch_json(url, body=None, headers=None, attempts=ATTEMPTS, sleep=time.sleep):
    """GET (or POST body as JSON) and parse; every failure is retried, up to
    `attempts` tries, 5 then 10 seconds apart."""
    last = None
    for i in range(attempts):
        req = urllib.request.Request(
            url, data=json.dumps(body).encode() if body is not None else None,
            headers={"User-Agent": USER_AGENT, **(headers or {})},
            method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
        except urllib.error.URLError as e:
            last = f"couldn't connect ({e.reason})"
        except (ValueError, OSError) as e:
            last = f"bad answer ({e})"
        if i < attempts - 1:
            sleep(5 * (i + 1))
    raise VscodeStatsError(f"{url.split('/')[2]}: {last} after {attempts} tries")


def fetch_both(fetch=fetch_json):
    mp = parse_marketplace(fetch(MARKETPLACE_URL, MARKETPLACE_BODY, MARKETPLACE_HEADERS))
    ov = parse_openvsx(fetch(OPENVSX_URL))
    return mp, ov


def make_row(mp, ov, now):
    return {"timestamp_utc": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "marketplace_installs": mp["installs"], "marketplace_updates": mp["updates"],
            "openvsx_downloads": ov["downloads"], "version": mp["version"] or ov["version"],
            "marketplace_downloads": mp["downloads"]}


# ---------- files ----------

def read_history(path):
    if not Path(path).exists():
        return []
    with Path(path).open(newline="") as f:
        return list(csv.DictReader(f))


def append_row(out, row):
    """Append to history.csv, writing the header for a new file."""
    out.mkdir(parents=True, exist_ok=True)
    path = out / "history.csv"
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return path


def write_status(out, ok, at, error=None):
    """status.json: the last attempt and, separately, the last good pull."""
    out.mkdir(parents=True, exist_ok=True)
    path = out / "status.json"
    try:
        prev = json.loads(path.read_text())
    except (OSError, ValueError):
        prev = {}
    status = {"ok": ok, "at": at, "error": error,
              "lastGood": at if ok else prev.get("lastGood")}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(status) + "\n")
    os.replace(tmp, path)
    return status


# ---------- summary for the dashboard ----------

def _ts(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def summarize(rows, tz=LOCAL_TZ):
    """Panel data from history rows: latest totals, change over ~24 hours and
    ~7 days per store, and one point per local day (that day's last row).

    A change compares the latest row with the row nearest 24 h (or 7 days)
    before it, if one lies within 3 h (or 12 h) of that time, so a pull at
    04:13 still pairs with yesterday's at 04:17; otherwise the change is None
    (not enough history), never a stretched guess."""
    pts = sorted(((_ts(r["timestamp_utc"]), r) for r in rows if r.get("timestamp_utc")), key=lambda p: p[0])
    if not pts:
        return None
    # Downloads from both stores, so the two lines and changes compare like
    # with like; Marketplace installs (a separate, smaller count) ride along.
    keys = {"marketplace": "marketplace_downloads", "openvsx": "openvsx_downloads"}
    t_last, last = pts[-1]

    def change(hours, slack):
        target = t_last - dt.timedelta(hours=hours)
        near = [p for p in pts[:-1] if abs(p[0] - target) <= dt.timedelta(hours=slack)]
        if not near:
            return None
        t0, r0 = min(near, key=lambda p: abs(p[0] - target))
        out = {"since": t0.strftime("%Y-%m-%dT%H:%M:%SZ")}
        for k, col in keys.items():
            a, b = _int(r0.get(col)), _int(last.get(col))
            out[k] = None if a is None or b is None else b - a
        return out

    daily = {}
    for t, r in pts:  # ascending, so each day keeps its last row
        daily[t.astimezone(tz).date().isoformat()] = r
    return {
        "latest": {k: _int(last.get(col)) for k, col in keys.items()},
        "marketplaceInstalls": _int(last.get("marketplace_installs")),
        "marketplaceUpdates": _int(last.get("marketplace_updates")),
        "version": last.get("version") or "",
        "at": t_last.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "first": pts[0][0].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows": len(pts),
        "change24h": change(24, 3),
        "change7d": change(24 * 7, 12),
        "daily": [{"x": d, **{k: _int(r.get(col)) for k, col in keys.items()}} for d, r in sorted(daily.items())],
        "release": {"date": RELEASE[0], "version": RELEASE[1]},
    }


# ---------- CLI ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", nargs="?", default="pull", choices=["pull"])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--force", action="store_true",
                    help="ignore the guard; recorded as vscode.lastForcedRun, so the guard's clock doesn't move")
    ap.add_argument("--dry-run", action="store_true",
                    help="show the guard decision and what would be fetched and written; no network, no writes")
    ap.add_argument("--today", type=dt.date.fromisoformat, default=None, help="pretend today is this date")
    args = ap.parse_args(argv)
    today = args.today or dt.date.today()
    try:
        cfg = pull_guard.load(CONFIG)
    except (OSError, ValueError) as e:
        print(f"vscode: can't read {CONFIG.name}: {e}", file=sys.stderr)
        return 1
    if args.force:
        print("vscode: --force, guard ignored; the guard's clock won't move.")
    else:
        ok, msg = pull_guard.check(cfg, "vscode", today)
        print(msg)
        if not ok:
            return 0
    if args.dry_run:
        print(f"would POST {MARKETPLACE_URL} and GET {OPENVSX_URL}")
        print(f"would append a row to {args.out / 'history.csv'} and set "
              f"{'vscode.lastForcedRun' if args.force else 'vscode.lastRun'} = {today}")
        return 0
    now = dt.datetime.now(dt.timezone.utc)
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        mp, ov = fetch_both()
    except VscodeStatsError as e:
        write_status(args.out, False, at, str(e))
        print(f"vscode: {e}; kept the last good row", file=sys.stderr)
        return 1
    row = make_row(mp, ov, now)
    path = append_row(args.out, row)
    write_status(args.out, True, at)
    pull_guard.record("vscode", today, args.force, CONFIG)
    print(f"vscode: Marketplace {row['marketplace_installs']} installs ({row['marketplace_downloads']} downloads, "
          f"{row['marketplace_updates']} updates), Open VSX {row['openvsx_downloads']} downloads, "
          f"v{row['version']} -> {path}")
    if ov["version"] and mp["version"] and ov["version"] != mp["version"]:
        print(f"vscode: note: Open VSX has v{ov['version']}, the Marketplace v{mp['version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Fallacy Detector numbers for the dashboard: the web demo's Worker and the
PyPI package. Stdlib only.

Two pulls, each appending one row per run to a CSV in
~/oat-data/stats/fallacy/ (override with --out):

  worker   GET https://fallacy-detector.owencorpening.workers.dev/stats with
           the stats token. The Worker reports today (UTC day) and this
           month: runs, estimated spend against its caps ($0.25/day,
           $3/month), checks turned away (per-visitor limits and caps
           together) and whether a cap is hit. Rows go to worker.csv.
           From the version with a daily history (fallacy-detector #39), also
           today's visitors, the two kinds of refusal, and the last 7 full
           UTC days; the days go to worker-history.json, replaced each time.
           Run hourly by stats-hourly.sh and by Refresh now.
  pypi     pypistats.org "recent" downloads (last day/week/month) and the
           current version from pypi.org/pypi/fallacy-detector/json. Rows go
           to pypi.csv. A 404 or empty answer from pypistats is normal for a
           new package: the row is written with blank download counts and
           the dashboard says "no data yet". Run daily at 04:20 by
           stats-fallacy-pypi.timer and by Refresh now (--force).

The last-7-days numbers come from the Worker's history once it covers the
whole window. Until then (a Worker without one, or one that began counting
less than 7 days ago) they are worked out from worker.csv. "Runs since tracking
began" always is: the Worker's history goes back 7 days only. See
summarize_worker. A number the Worker didn't report is blank, never 0.

The stats token is read from ~/.fallacy-stats-token (override with
FALLACY_STATS_TOKEN_FILE), which must be mode 600. It's never printed or
logged. The same value is in the keyring for fd-stats (service
fallacy-detector, account stats-token; fallacy-detector docs/demo-worker.md).

Each pull's last attempt is in worker-status.json / pypi-status.json:
  {"state": "ok" | "no-token" | "error", "at", "error", "lastGood",
   "since" (when the current not-ok state began; null when ok)}
A failed pull appends nothing, so the dashboard shows the last good row,
marked stale. For the Worker, a missing token or an unreachable /stats is
alerted once, on the change from ok, with a failures.log line and a critical
desktop notification (the stats-scraper alert pattern, as for the GoatCounter
key); it isn't repeated hourly. --require-token (Refresh now) makes a missing
token exit 1; the hourly job leaves it off and exits 0.

The pypi pull uses pull_guard's "pypi" clock (pypi.lastRun, 1 day); --force
ignores it and records pypi.lastForcedRun instead.

Usage: python3 -I fallacy_stats.py worker [--require-token] [--out DIR]
       python3 -I fallacy_stats.py pypi [--force] [--dry-run] [--out DIR]
"""

import argparse
import csv
import datetime as dt
import fcntl
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pull_guard  # noqa: E402

CONFIG = HERE / "config.local.json"
DEFAULT_OUT = Path.home() / "oat-data" / "stats" / "fallacy"
TOKEN_FILE = Path(os.environ.get("FALLACY_STATS_TOKEN_FILE") or Path.home() / ".fallacy-stats-token")
WORKER_URL = os.environ.get("FALLACY_WORKER_URL") or "https://fallacy-detector.owencorpening.workers.dev/stats"
PACKAGE = "fallacy-detector"
PYPISTATS_URL = f"https://pypistats.org/api/packages/{PACKAGE}/recent"
PYPI_URL = f"https://pypi.org/pypi/{PACKAGE}/json"
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or Path.home() / ".local/state/stats-scraper/logs/failures.log")
USER_AGENT = "oat-stats/1 (stats-scraper fallacy_stats.py)"
ATTEMPTS = 3
WORKER_LAUNCH = "2026-12-03"   # deployed (fallacy-detector docs/demo-worker.md)

WORKER_FIELDS = ["timestamp_utc", "day", "today_runs", "today_spent_usd", "today_cap_usd",
                 "today_turned_away", "today_cap_hit", "month", "month_runs", "month_spent_usd",
                 "month_cap_usd", "month_cap_hit", "model",
                 # Added later, so at the end. Blank in older rows, and when
                 # the Worker doesn't report them.
                 "today_visitors", "today_rate_limited", "today_cap_refused"]
HISTORY_FIELDS = ["runs", "visitors", "rate_limited", "cap_refused", "turned_away"]
PYPI_FIELDS = ["timestamp_utc", "last_day", "last_week", "last_month", "version"]


class StatsError(Exception):
    pass


class NoData(Exception):
    """pypistats has nothing for the package yet (404 or empty)."""


# ---------- parsers (tested against saved answers in testdata/) ----------

def parse_worker(data):
    """A worker.csv row's values from a /stats answer."""
    if not isinstance(data, dict):
        raise StatsError("/stats answer isn't a JSON object")
    if data.get("error"):
        raise StatsError(f"/stats answered {data['error']!r}"
                         + (" (the token doesn't match the Worker's)" if data["error"] == "not_found" else ""))
    missing = [k for k in ("day", "today_runs", "today_spent_usd", "month", "month_runs", "month_spent_usd")
               if k not in data]
    if missing:
        raise StatsError(f"/stats answer has no {', '.join(missing)}")
    try:
        return {"day": str(data["day"]), "today_runs": int(data["today_runs"]),
                "today_spent_usd": float(data["today_spent_usd"]),
                "today_cap_usd": float(data.get("today_cap_usd") or 0.25),
                "today_turned_away": int(data.get("today_turned_away") or 0),
                "today_cap_hit": bool(data.get("today_cap_hit")),
                "month": str(data["month"]), "month_runs": int(data["month_runs"]),
                "month_spent_usd": float(data["month_spent_usd"]),
                "month_cap_usd": float(data.get("month_cap_usd") or 3),
                "month_cap_hit": bool(data.get("month_cap_hit")),
                "model": str(data.get("model") or ""),
                **{k: "" if data.get(k) is None else int(data[k])
                   for k in ("today_visitors", "today_rate_limited", "today_cap_refused")}}
    except (TypeError, ValueError) as e:
        raise StatsError(f"/stats answer has a value that isn't a number ({e})") from None


def parse_history(data):
    """The /stats answer's days as [{date, runs, visitors, ...}], oldest first.
    None when it has none, or one that can't be read: the panel then works
    the 7 days out from worker.csv."""
    days = data.get("history") if isinstance(data, dict) else None
    if not isinstance(days, list) or not days:
        return None
    try:
        out = [{"date": dt.date.fromisoformat(d["date"]).isoformat(), **{k: int(d[k]) for k in HISTORY_FIELDS}}
               for d in days]
    except (KeyError, TypeError, ValueError):
        return None
    if len({d["date"] for d in out}) != len(out):
        return None
    return sorted(out, key=lambda d: d["date"])


def parse_pypistats(data):
    """{last_day, last_week, last_month} from pypistats' "recent" answer.
    Raises NoData when it has nothing yet."""
    if not isinstance(data, dict) or not isinstance(data.get("data"), dict) or not data["data"]:
        raise NoData()
    d = data["data"]
    try:
        return {k: int(d[k]) if d.get(k) is not None else None for k in ("last_day", "last_week", "last_month")}
    except (TypeError, ValueError):
        raise StatsError(f"pypistats answer has a count that isn't a number: {d}") from None


def parse_pypi(data):
    try:
        return str(data["info"]["version"])
    except (KeyError, TypeError):
        raise StatsError("pypi.org answer has no info.version") from None


# ---------- network ----------

def fetch_json(url, headers=None, attempts=ATTEMPTS, sleep=time.sleep, not_found=None, waits=(5, 10)):
    """GET and parse JSON; every failure is retried, up to `attempts` tries.
    A 404 raises `not_found` at once when given. A 429 waits 60 s first."""
    last = None
    for i in range(attempts):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        wait = waits[min(i, len(waits) - 1)]
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404 and not_found is not None:
                raise not_found() from None
            last = f"HTTP {e.code}" + (" (rate limited)" if e.code == 429 else "")
            if e.code == 429:
                wait = max(wait, 60)
        except urllib.error.URLError as e:
            last = f"couldn't connect ({e.reason})"
        except (ValueError, OSError) as e:
            last = f"bad answer ({e})"
        if i < attempts - 1:
            sleep(wait)
    raise StatsError(f"{url.split('/')[2]}: {last} after {attempts} tries")


def read_token(path=TOKEN_FILE):
    """The token, or (None, reason). Refuses a file other users can read."""
    try:
        st = path.stat()
    except FileNotFoundError:
        return None, f"no token file ({path})"
    except OSError as e:
        return None, f"can't read the token file: {e.strerror}"
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        return None, f"{path} is readable by other users; run chmod 600 {path}"
    try:
        token = path.read_text().strip()
    except OSError as e:
        return None, f"can't read the token file: {e.strerror}"
    return (token, None) if token else (None, f"{path} is empty")


# ---------- files ----------

def read_rows(path):
    if not Path(path).exists():
        return []
    with Path(path).open(newline="") as f:
        return list(csv.DictReader(f))


def append_row(path, fields, row):
    """Append a row. A file from before a column existed gets the column first,
    at the end and blank in its old rows; nothing else in it changes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = os.open(path.parent, os.O_RDONLY)  # the hourly job and Refresh now can meet here
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        new = not path.exists() or path.stat().st_size == 0
        columns = list(fields) if new else _add_columns(path, fields)
        with path.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=columns)
            if new:
                w.writeheader()
            w.writerow(row)
    finally:
        os.close(lock)
    return path


def _add_columns(path, fields):
    """The file's columns, after adding any of `fields` it lacks."""
    with path.open(newline="") as f:
        columns = next(csv.reader(f))
        added = [c for c in fields if c not in columns]
        if not added:
            return columns
        n = len(columns)
        tmp = path.with_suffix(".csv.tmp")
        with tmp.open("w", newline="") as out:
            w = csv.writer(out)
            w.writerow(columns + added)
            for r in csv.reader(f):
                w.writerow(r + [""] * (n + len(added) - len(r)))
            out.flush()
            os.fsync(out.fileno())
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    return columns + added


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data) + "\n")
    os.replace(tmp, path)


def read_status(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def write_status(path, state, at, error=None):
    """Record this attempt; keeps lastGood and the start of a not-ok spell."""
    prev = read_status(path)
    since = None
    if state != "ok":
        since = prev.get("since") if prev.get("state") == state else None
        since = since or at
    status = {"state": state, "at": at, "error": error,
              "lastGood": at if state == "ok" else prev.get("lastGood"), "since": since}
    write_json(path, status)
    return prev, status


def alert(title, msg):
    """The stats-scraper alert: one failures.log line and a critical notification."""
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] fallacy worker FAILED: {msg}\n")
    except OSError as e:
        print(f"fallacy: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)
    try:
        subprocess.run(["notify-send", "-u", "critical", title, msg], timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


# ---------- pulls ----------

def _now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pull_worker(out, require_token=False, fetch=fetch_json, token_file=None):
    at = _now()
    status_path = out / "worker-status.json"
    token, why = read_token(token_file or TOKEN_FILE)
    if not token:
        prev, _ = write_status(status_path, "no-token", at, why)
        if prev.get("state") == "ok":
            alert("Fallacy Detector stats stopped", f"no stats token: {why}")
        print(f"fallacy worker: {why}", file=sys.stderr if require_token else sys.stdout)
        return 1 if require_token else 0
    try:
        answer = fetch(WORKER_URL, {"Authorization": f"Bearer {token}"})
        row = parse_worker(answer)
    except StatsError as e:
        prev, _ = write_status(status_path, "error", at, str(e))
        if prev.get("state") == "ok":
            alert("Fallacy Detector stats unreachable", str(e))
        print(f"fallacy worker: {e}", file=sys.stderr)
        return 1
    history = parse_history(answer)
    if history:
        write_json(out / "worker-history.json", {"at": at, "days": history})
    path = append_row(out / "worker.csv", WORKER_FIELDS, {"timestamp_utc": at, **row})
    write_status(status_path, "ok", at)
    print(f"fallacy worker: today {row['today_runs']} run(s) ${row['today_spent_usd']:.4f}, "
          f"month {row['month_runs']} run(s) ${row['month_spent_usd']:.4f} -> {path}")
    return 0


def pull_pypi(out, fetch=fetch_json):
    at = _now()
    status_path = out / "pypi-status.json"
    try:
        version = parse_pypi(fetch(PYPI_URL))
        try:
            counts = parse_pypistats(fetch(PYPISTATS_URL, not_found=NoData, waits=(60, 120)))
        except NoData:
            counts = {"last_day": None, "last_week": None, "last_month": None}
    except StatsError as e:
        write_status(status_path, "error", at, str(e))
        print(f"fallacy pypi: {e}; kept the last good row", file=sys.stderr)
        return 1
    blank = lambda v: "" if v is None else v
    row = {"timestamp_utc": at, **{k: blank(v) for k, v in counts.items()}, "version": version}
    path = append_row(out / "pypi.csv", PYPI_FIELDS, row)
    write_status(status_path, "ok", at)
    dl = ("no download data yet" if counts["last_month"] is None else
          f"{counts['last_day']}/{counts['last_week']}/{counts['last_month']} downloads (day/week/month)")
    print(f"fallacy pypi: v{version}, {dl} -> {path}")
    return 0


# ---------- summary for the dashboard ----------

def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _week_from_history(history, last, window):
    """The window's totals from the Worker's own days, or None unless they came
    with the latest row and cover every day of the window."""
    if not history or history.get("at") != last["timestamp_utc"]:
        return None  # from an older pull: the Worker stopped sending it
    days = {d["date"]: d for d in history.get("days") or []}
    if any(d not in days for d in window):
        return None
    return {k: sum(days[d][k] for d in window) for k in HISTORY_FIELDS}


def _daily_max(pts, field, window):
    """{day: highest value seen} for the window's days that have a value."""
    out = {}
    for r in pts:
        v = _int(r.get(field))
        if v is not None and r["day"] in window:
            out[r["day"]] = max(out.get(r["day"], 0), v)
    return out


def summarize_worker(rows, history=None):
    """Panel data from worker.csv rows and worker-history.json: the latest
    answer, plus runs, visitors and turned-away checks over the last 7 Worker
    (UTC) days, today included, and runs since tracking began.

    When the history covers all 7 days they are its totals (weekSource
    "history", nothing approximate). Otherwise weekSource is "rows" and they
    are worked out as below. Visitors and the two kinds of refusal are None
    when no row in the window has them: not measured is not 0. Visitors are
    counted per day, so someone who came on two days counts twice.

    From the rows: runs come from the Worker's month counter. At any row,
    month_runs - today_runs is exactly the month's runs before that day, so a
    row on day S gives the running total at the start of S. "Since tracking"
    adds each earlier month's highest month_runs (a check in the last hour of
    a month can be missed). The 7-day figure is the running total now minus
    the one at the start of the first day of the window; when no row is on
    that day, the last row before it is used (approx: true). Before the first
    row the total counts as 0, which is exact while the window reaches back
    to the Worker's launch (WORKER_LAUNCH; its month counter holds every run
    since) and approx otherwise. Turned-away checks have no month counter: the highest
    today_turned_away seen each day, summed (approx)."""
    pts = []
    for r in rows:
        runs, mruns = _int(r.get("today_runs")), _int(r.get("month_runs"))
        if r.get("day") and r.get("month") and runs is not None and mruns is not None:
            pts.append(r)
    if not pts:
        return None
    pts.sort(key=lambda r: r["timestamp_utc"])
    last = pts[-1]
    month_max = {}
    for r in pts:
        month_max[r["month"]] = max(month_max.get(r["month"], 0), _int(r["month_runs"]))
    months = sorted(month_max)

    def before(month):
        return sum(month_max[m] for m in months if m < month)

    def cum(r):  # runs since tracking, as of row r
        return before(r["month"]) + _int(r["month_runs"])

    total = cum(last)
    end = dt.date.fromisoformat(last["day"])
    start = end - dt.timedelta(days=6)
    on_start = [r for r in pts if r["day"] == start.isoformat()]
    earlier = [r for r in pts if r["day"] < start.isoformat()]
    approx = False
    if on_start:
        r = on_start[0]
        base = before(r["month"]) + _int(r["month_runs"]) - _int(r["today_runs"])
    elif earlier:
        base, approx = cum(earlier[-1]), True
    else:
        # No row on or before the window's first day. Exact only if every run
        # before the first row is in its month counter and inside the window:
        # the Worker went live in that month, on or after the window began.
        first = pts[0]
        base = 0
        approx = not (first["month"] == WORKER_LAUNCH[:7] and WORKER_LAUNCH >= start.isoformat())
    week_runs = total - base

    away = {}
    for r in pts:
        away[r["day"]] = max(away.get(r["day"], 0), _int(r.get("today_turned_away")) or 0)
    window = [(start + dt.timedelta(days=i)).isoformat() for i in range(7)]
    week = _week_from_history(history, last, window)
    if week:
        week_runs, approx = week["runs"], False
        visitors_days = 7
    else:
        seen = {k: _daily_max(pts, f"today_{k}", window) for k in ("visitors", "rate_limited", "cap_refused")}
        week = {k: sum(v.values()) if v else None for k, v in seen.items()}
        week["turned_away"] = sum(away.get(d, 0) for d in window)
        visitors_days = len(seen["visitors"])
    cap_days = sorted({r["day"] for r in pts if r["day"] in window and r.get("today_cap_hit") == "True"})
    return {
        "at": last["timestamp_utc"], "day": last["day"], "month": last["month"],
        "todayRuns": _int(last["today_runs"]), "todaySpent": _float(last["today_spent_usd"]),
        "todayCap": _float(last.get("today_cap_usd")) or 0.25,
        "todayAway": _int(last.get("today_turned_away")) or 0,
        "todayCapHit": last.get("today_cap_hit") == "True",
        "monthRuns": _int(last["month_runs"]), "monthSpent": _float(last["month_spent_usd"]),
        "monthCap": _float(last.get("month_cap_usd")) or 3.0,
        "monthCapHit": last.get("month_cap_hit") == "True",
        "model": last.get("model") or "",
        "weekRuns": week_runs, "weekApprox": approx, "weekFrom": start.isoformat(),
        "weekAway": week["turned_away"], "weekSource": "history" if "runs" in week else "rows",
        "weekVisitors": week["visitors"], "weekVisitorsDays": visitors_days,
        "weekRateLimited": week["rate_limited"], "weekCapRefused": week["cap_refused"],
        "todayVisitors": _int(last.get("today_visitors")),
        "todayRateLimited": _int(last.get("today_rate_limited")),
        "todayCapRefused": _int(last.get("today_cap_refused")),
        "capHitDays": cap_days,
        "totalRuns": total, "first": pts[0]["timestamp_utc"], "rows": len(pts),
    }


def summarize_pypi(rows):
    pts = sorted((r for r in rows if r.get("timestamp_utc")), key=lambda r: r["timestamp_utc"])
    if not pts:
        return None
    last = pts[-1]
    counts = {k: _int(last.get(k)) for k in ("last_day", "last_week", "last_month")}
    return {"at": last["timestamp_utc"], "version": last.get("version") or "",
            "noData": counts["last_month"] is None, **counts, "rows": len(pts)}


def load(out=DEFAULT_OUT):
    """Everything the dashboard needs, from the files only (no network)."""
    out = Path(out)
    return {"worker": summarize_worker(read_rows(out / "worker.csv"), read_status(out / "worker-history.json")),
            "workerStatus": read_status(out / "worker-status.json") or None,
            "pypi": summarize_pypi(read_rows(out / "pypi.csv")),
            "pypiStatus": read_status(out / "pypi-status.json") or None}


# ---------- CLI ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["worker", "pypi"])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--require-token", action="store_true",
                    help="worker: exit 1 when there's no usable token file (Refresh now)")
    ap.add_argument("--force", action="store_true",
                    help="pypi: ignore the daily guard; recorded as pypi.lastForcedRun")
    ap.add_argument("--dry-run", action="store_true", help="pypi: show the guard decision; no network, no writes")
    ap.add_argument("--today", type=dt.date.fromisoformat, default=None, help="pretend today is this date")
    a = ap.parse_args(argv)
    if a.command == "worker":
        return pull_worker(a.out, a.require_token)
    today = a.today or dt.date.today()
    try:
        cfg = pull_guard.load(CONFIG)
    except (OSError, ValueError) as e:
        print(f"fallacy pypi: can't read {CONFIG.name}: {e}", file=sys.stderr)
        return 1
    if a.force:
        print("fallacy pypi: --force, guard ignored; the guard's clock won't move.")
    else:
        ok, msg = pull_guard.check(cfg, "pypi", today)
        print(msg)
        if not ok:
            return 0
    if a.dry_run:
        print(f"would GET {PYPI_URL} and {PYPISTATS_URL}, append to {a.out / 'pypi.csv'}")
        return 0
    rc = pull_pypi(a.out)
    if rc == 0:
        pull_guard.record("pypi", today, a.force, CONFIG)
    return rc


if __name__ == "__main__":
    sys.exit(main())

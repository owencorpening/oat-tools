#!/usr/bin/env python3
"""Ghost Tracker usage counts for the dashboard's Ghost Tracker panel.

One GET a run to the Apps Script Web App's read-only stats endpoint
(ghost-tracker docs/dashboard-stats.md): <gas_url>?action=stats&key=<token>.
It answers counts only (accounts, paying, new and active senders, tracked
emails, opens, Apple's automatic fetches counted apart, 30 daily rows in
Chicago days); no addresses, ids or email labels. Stdlib only.

Where things come from, all on this machine, none in this repo:
  URL    gas_url in ~/dev/ghost-tracker/config.json (that repo's single
         source of truth for its deployment URL; override the file with
         GHOST_TRACKER_CONFIG, or the URL itself with GHOST_TRACKER_STATS_URL)
  token  ~/.ghost-tracker-stats-token, mode 600 (override with
         GHOST_TRACKER_STATS_TOKEN_FILE); the same value is the Web App's
         STATS_TOKEN Script Property. Apps Script can't read request headers,
         so the token goes in the query string; neither it nor the URL is
         ever printed, logged or saved.

Writes ~/oat-data/stats/ghost-tracker.json (override with --out):
  {"fetched": "<UTC ISO>", "status": "ok" | "no-token" | "error",
   ...the endpoint's answer (users, week, prevWeek, last30, allTime,
      loadersLast30, daily, firstEventDay, lastEventDay, today, tz),
   "why": "...", "noTokenSince": "...", "error": "...", "errorAt": "..."}
Zero is a real number: no opens is status ok with zeros. On an error the
last good numbers are kept, marked with the error. "no-token" covers both a
missing token file and a missing config.json (the panel says which).

A missing token, or the change from working to failing, adds one line to the
stats failures log and a desktop notification, once, not every hour. The
hourly job exits 0 on a missing token; --require-token (Refresh now) exits 1.
A failed fetch exits 1 either way.

Usage: python3 -I ghost_tracker_stats.py [--require-token] [--dry-run] [--out DIR]
"""
import argparse
import datetime as dt
import json
import os
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_OUT = Path.home() / "oat-data" / "stats"
FILE = "ghost-tracker.json"
CONFIG = Path(os.environ.get("GHOST_TRACKER_CONFIG") or Path.home() / "dev" / "ghost-tracker" / "config.json")
TOKEN_FILE = Path(os.environ.get("GHOST_TRACKER_STATS_TOKEN_FILE") or Path.home() / ".ghost-tracker-stats-token")
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or Path.home() / ".local/state/stats-scraper/logs/failures.log")
USER_AGENT = "oat-stats/1 (stats-scraper ghost_tracker_stats.py)"
VERSION = 1
KEPT = ("users", "week", "prevWeek", "last30", "allTime", "loadersLast30", "daily",
        "firstEventDay", "lastEventDay", "today", "tz", "fetched")
NEEDED = ("users", "week", "prevWeek", "last30", "allTime", "daily")


def read_token(path):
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


def stats_url(config=None):
    """The endpoint without the key, or (None, reason)."""
    if os.environ.get("GHOST_TRACKER_STATS_URL"):
        return os.environ["GHOST_TRACKER_STATS_URL"], None
    path = Path(config or CONFIG)
    try:
        gas = json.loads(path.read_text()).get("gas_url")
    except FileNotFoundError:
        return None, f"no Ghost Tracker config ({path})"
    except (OSError, ValueError, AttributeError) as e:
        return None, f"can't read gas_url from {path}: {e}"
    if not gas or not str(gas).startswith("https://"):
        return None, f"no https gas_url in {path}"
    return gas, None


def fetch(url, token, attempts=3, sleep=time.sleep):
    """The endpoint's JSON. Raises RuntimeError with a message that holds
    neither the URL nor the token."""
    full = url + ("&" if "?" in url else "?") + urllib.parse.urlencode({"action": "stats", "key": token})
    for i in range(attempts):
        req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:   # follows Apps Script's 302
                body = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < attempts - 1:
                sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"the Web App answered HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if i < attempts - 1:
                sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"couldn't reach the Web App: {getattr(e, 'reason', e)}") from None
    try:
        data = json.loads(body)
    except ValueError:
        raise RuntimeError("the Web App sent a page, not JSON: the stats endpoint is probably "
                           "not deployed yet (ghost-tracker: npm run deploy)") from None
    return parse(data)


def parse(data):
    if not isinstance(data, dict):
        raise RuntimeError("unexpected answer from the stats endpoint")
    if data.get("error") == "not_found":
        raise RuntimeError("the stats endpoint said not_found: the token doesn't match the "
                           "STATS_TOKEN Script Property, STATS_TOKEN isn't set (32+ characters), "
                           "or there were 30 wrong keys this hour")
    if data.get("error"):
        raise RuntimeError(f"the stats endpoint failed ({data['error']})")
    if data.get("version") != VERSION or any(k not in data for k in NEEDED):
        raise RuntimeError(f"unexpected answer from the stats endpoint (version {data.get('version')!r})")
    return {k: data[k] for k in KEPT if k in data and k != "fetched"}


def alert(msg):
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] ghost tracker FAILED: {msg}\n")
    except OSError as e:
        print(f"ghost tracker: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)
    try:
        subprocess.run(["notify-send", "-u", "critical", "Ghost Tracker usage counts stopped",
                        msg + ". See ghost_tracker_stats.py."], timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)


def main(argv=None, now=None, get=fetch):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--dry-run", action="store_true", help="say what would be fetched; no network, no writes")
    ap.add_argument("--require-token", action="store_true",
                    help="exit 1 when there's no usable token or config (Refresh now)")
    a = ap.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    path = a.out / FILE
    token, why_t = read_token(TOKEN_FILE)
    url, why_u = stats_url()
    why = why_u or why_t
    if a.dry_run:
        print(f"ghost tracker: config: {'ok' if url else why_u}; token: {'ok' if token else why_t}")
        print(f"ghost tracker: would GET the Web App's stats endpoint -> {path}")
        return 0
    try:
        prev = json.loads(path.read_text())
    except Exception:
        prev = {}
    fetched = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if why:
        since = prev.get("noTokenSince") if prev.get("status") == "no-token" else None
        write(path, {**{k: prev[k] for k in KEPT if k in prev and k != "fetched"},
                     "fetched": fetched, "status": "no-token", "why": why, "noTokenSince": since or fetched})
        if prev.get("status") != "no-token":   # first run, or it was working: alert once
            alert(why)
        print(f"ghost tracker FAILED: {why}; see ghost_tracker_stats.py",
              file=sys.stderr if a.require_token else sys.stdout)
        return 1 if a.require_token else 0
    try:
        data = get(url, token)
    except Exception as e:
        write(path, {**{k: prev[k] for k in KEPT if k in prev},
                     "status": "error", "error": str(e), "errorAt": fetched})
        if prev.get("status") == "ok":   # the change from working: alert once
            alert(str(e))
        print(f"ghost tracker FAILED: {e}", file=sys.stderr)
        return 1
    write(path, {"fetched": fetched, "status": "ok", **data})
    u, w = data["users"], data["week"]
    print(f"ghost tracker: {u.get('total', 0)} account(s), {u.get('paying', 0)} paying; last 7 days "
          f"{w.get('emails', 0)} email(s), {w.get('opens', 0)} open(s), {w.get('apple', 0)} Apple fetch(es) -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

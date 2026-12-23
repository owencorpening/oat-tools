#!/usr/bin/env python3
"""How many site comments are waiting for approval, for the dashboard, and a
desktop pop-up when that number goes up.

Reads the comments Worker's admin list (one request a run):
  GET https://oat-comments.owencorpening.workers.dev/admin/pending
  Authorization: Bearer <the admin token in ~/.oat-comments-admin-token>
and keeps only the count. Names, emails, comment text and articles are never
saved, printed or shown: the Worker's own /admin page is where they're read.

Writes ~/oat-data/stats/comments.json (override with --out):
  {"fetched": "<UTC ISO>", "status": "ok" | "no-token" | "error",
   "pending": N, "countedAt": "<UTC ISO of the last good count>",
   "error": "...", "errorAt": "...", "failingSince": "..."}
On a failure the last good count is kept, marked with the error.

When the count is higher than the last good count (or there was none yet and
it's above 0): notify-send "OAT comments" "N comment(s) waiting".

A missing token file or an error (network, a refused token) is logged once,
on the change from working to failing: one line in the stats failures log.
The dashboard tile shows a red ✗ while it lasts. The hourly job always gets
exit 0, so this can't fail it; with --strict (Refresh now) a failure exits
1, so the refresh checklist shows ✗.

Overrides (for tests): COMMENTS_API (base URL), COMMENTS_TOKEN_FILE,
STATS_FAILURES_LOG, and notify-send found on PATH.

Usage: python3 -I comments_stats.py [--strict] [--out DIR]
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("COMMENTS_API", "https://oat-comments.owencorpening.workers.dev")
TOKEN_FILE = Path(os.environ.get("COMMENTS_TOKEN_FILE") or Path.home() / ".oat-comments-admin-token")
DEFAULT_OUT = Path.home() / "oat-data" / "stats"
FILE = "comments.json"
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or Path.home() / ".local/state/stats-scraper/logs/failures.log")


def read_token(path=None):
    try:
        return (path or TOKEN_FILE).read_text().strip() or None
    except OSError:
        return None


def pending_count(token, attempts=3, sleep=None):
    """The number of pending comments. Only the length of the list is used."""
    sleep = sleep or time.sleep
    req = urllib.request.Request(f"{API}/admin/pending",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                          "User-Agent": "oat-stats"})
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (429, 500, 502, 503, 504) and i < attempts - 1:
                sleep(5 * (i + 1))
                continue
            # The Worker answers a wrong token with 404, so it looks like nothing is there.
            hint = " (token not accepted)" if e.code in (401, 403, 404) else ""
            raise RuntimeError(f"the comments Worker answered {e.code}{hint}") from None
        except urllib.error.URLError as e:
            if i < attempts - 1:
                sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"couldn't reach the comments Worker: {e.reason}") from None
        except ValueError:
            raise RuntimeError("the comments Worker's answer wasn't JSON") from None
    items = data.get("pending") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("the comments Worker's answer had no pending list")
    return len(items)


def notify(n):
    try:
        subprocess.run(["notify-send", "OAT comments", f"{n} comment{'' if n == 1 else 's'} waiting"],
                       timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def log_failure(msg):
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] comments FAILED: {msg}\n")
    except OSError as e:
        print(f"comments: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--strict", action="store_true", help="exit 1 on a missing token or an error (Refresh now)")
    a = ap.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    fetched = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    path = a.out / FILE
    try:
        prev = json.loads(path.read_text())
    except Exception:
        prev = {}
    kept = {k: prev[k] for k in ("pending", "countedAt") if k in prev}

    token = read_token()
    if not token:
        status, err = "no-token", f"no admin token in {TOKEN_FILE}"
    else:
        try:
            n = pending_count(token)
            status, err = "ok", None
        except Exception as e:
            status, err = "error", str(e)

    if status != "ok":
        since = prev.get("failingSince") if prev.get("status") == status else None
        write(path, {**kept, "fetched": fetched, "status": status, "error": err, "errorAt": fetched,
                     "failingSince": since or fetched})
        if prev.get("status") != status:   # log once, on the change
            log_failure(err)
        print(f"comments FAILED: {err}")
        return 1 if a.strict else 0

    before = prev.get("pending") if isinstance(prev.get("pending"), int) else 0
    write(path, {"fetched": fetched, "status": "ok", "pending": n, "countedAt": fetched})
    if n > before:
        notify(n)
    print(f"comments: {n} waiting" + (f" (was {before}; pop-up sent)" if n > before else "") + f" -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Newsletter subscriber counts from Kit (kit.com) API v4, for the dashboard.

The newsletter signup box on owensappliedthinking.com posts to Kit form
10310461. This reads, each run (4 requests; Kit allows 120 a minute per key):
  GET /v4/subscribers?status=active&include_total_count=true     confirmed total
  GET /v4/subscribers?status=inactive&include_total_count=true   unconfirmed total
  GET /v4/subscribers?status=active&created_after=<30 days ago>   new confirmed per day
  GET /v4/forms/10310461/subscribers?status=all&include_total_count=true
Kit's docs list no "unconfirmed" state; a double opt-in signup that hasn't
clicked the confirmation link comes back as state "inactive" (checked on
2026-12-09 against a real pending signup). The per-day count is by the day a
subscriber signed up (created_at, in this machine's time zone), counting only
those confirmed now; Kit gives no confirmation date.

Writes ~/oat-data/stats/kit.json (override with --out):
  {"fetched": "<UTC ISO>", "status": "ok" | "no-key" | "error",
   "confirmed": N, "unconfirmed": N, "form": {"id": 10310461, "total": N},
   "daily": [{"day": "YYYY-MM-DD", "n": N}, ...]   # 30 days, oldest first, zeros kept
   "error": "...", "errorAt": "...", "noKeySince": "..."}
On an error the last good numbers are kept, marked with the error.

The API key (v4, from Kit's Settings > Developer) is read from the keyring,
never a file, never printed:
  secret-tool store --label="OAT stats Kit API key" service oat-stats account kit-api-key
Without one the run writes status "no-key" (the panel shows a red ✗), prints
why (into the hourly log), and on the first run without it, or the change from
working to missing, adds one line to the stats failures log and a desktop
notification. The hourly job exits 0 so it doesn't alert every hour; with
--require-key (Refresh now) it exits 1, so the refresh checklist shows ✗.
Overrides (for tests): KIT_API (base URL), KIT_TEST_KEY, KIT_KEY_ACCOUNT,
STATS_FAILURES_LOG.

Usage: python3 -I kit_stats.py [--dry-run] [--require-key] [--out DIR]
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

API = os.environ.get("KIT_API", "https://api.kit.com/v4")
FORM_ID = 10310461
DAYS = 30
DEFAULT_OUT = Path.home() / "oat-data" / "stats"
FILE = "kit.json"
KEY_ACCOUNT = os.environ.get("KIT_KEY_ACCOUNT") or "kit-api-key"
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or Path.home() / ".local/state/stats-scraper/logs/failures.log")
KEPT = ("confirmed", "unconfirmed", "form", "daily", "fetched")


def keyring_key():
    if os.environ.get("KIT_TEST_KEY"):  # tests against a stub only
        return os.environ["KIT_TEST_KEY"]
    try:
        r = subprocess.run(["secret-tool", "lookup", "service", "oat-stats", "account", KEY_ACCOUNT],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None


def get(key, path, params, attempts=3):
    if not (key.isascii() and key.isprintable()) or " " in key:
        # http.client would refuse it with a message that has the whole key in it.
        raise RuntimeError("the Kit API key in the keyring has a space, a line break or an odd character in it; store it again")
    url = f"{API}{path}?" + urllib.parse.urlencode(params)
    for i in range(attempts):
        req = urllib.request.Request(url, headers={"X-Kit-Api-Key": key, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(10 * (i + 1))  # Kit's 429 has no Retry-After; its window is 60 s
                continue
            hint = {401: " (key missing, wrong or not a v4 key)"}.get(e.code, "")
            raise RuntimeError(f"Kit answered {e.code}{hint} for {path}") from None
        except urllib.error.URLError as e:
            if i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"couldn't reach Kit: {e.reason}") from None


def total(resp, what):
    n = (resp.get("pagination") or {}).get("total_count")
    if not isinstance(n, int):
        raise RuntimeError(f"Kit gave no total_count for {what}")
    return n


def local_day(ts, tz):
    t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return t.astimezone(tz).date().isoformat()


def daily_counts(subscribers, today, tz):
    """DAYS days ending today (local), oldest first, with zero days kept."""
    days = [(today - dt.timedelta(days=i)).isoformat() for i in range(DAYS - 1, -1, -1)]
    counts = dict.fromkeys(days, 0)
    for s in subscribers:
        d = local_day(s["created_at"], tz)
        if d in counts:
            counts[d] += 1
    return [{"day": d, "n": counts[d]} for d in days]


def pull(key, now, tz):
    today = now.astimezone(tz).date()
    start_local = dt.datetime.combine(today - dt.timedelta(days=DAYS - 1), dt.time(), tz)
    after = start_local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    confirmed = total(get(key, "/subscribers", {"status": "active", "include_total_count": "true", "per_page": 1}),
                      "confirmed subscribers")
    unconfirmed = total(get(key, "/subscribers", {"status": "inactive", "include_total_count": "true", "per_page": 1}),
                        "unconfirmed subscribers")
    form = total(get(key, f"/forms/{FORM_ID}/subscribers",
                     {"status": "all", "include_total_count": "true", "per_page": 1}), f"form {FORM_ID}")
    recent, cursor = [], None
    for _ in range(50):  # 50 pages of 1,000 is far past any real month
        params = {"status": "active", "created_after": after, "per_page": 1000, "slim": "true"}
        if cursor:
            params["after"] = cursor
        resp = get(key, "/subscribers", params)
        recent += resp.get("subscribers") or []
        pg = resp.get("pagination") or {}
        if not pg.get("has_next_page"):
            break
        cursor = pg.get("end_cursor")
    return {"confirmed": confirmed, "unconfirmed": unconfirmed, "form": {"id": FORM_ID, "total": form},
            "daily": daily_counts(recent, today, tz)}


def alert_key_missing(since):
    msg = f"Kit API key missing from the keyring since {since} (service oat-stats, account {KEY_ACCOUNT})"
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] kit FAILED: {msg}\n")
    except OSError as e:
        print(f"kit: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)
    try:
        subprocess.run(["notify-send", "-u", "critical", "Kit newsletter counts stopped",
                        msg + ". See kit_stats.py for how to add it."], timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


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
        print(f"kit: key in keyring: {'yes' if key else 'NO (would write status no-key)'}")
        print(f"kit: would read {API}/subscribers (confirmed, unconfirmed, last {DAYS} days) "
              f"and /forms/{FORM_ID}/subscribers -> {path}")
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
        if prev.get("status") != "no-key":  # first run, or it was working: alert once, on the change
            alert_key_missing(fetched)
        print(f"kit FAILED: no API key in the keyring (service oat-stats, account {KEY_ACCOUNT}); see kit_stats.py")
        return 1 if a.require_key else 0
    try:
        data = pull(key, now, tz)
    except Exception as e:
        write(path, {**{k: prev[k] for k in KEPT if k in prev},
                     "status": "error", "error": str(e), "errorAt": fetched})
        print(f"kit: {e}", file=sys.stderr)
        return 1
    write(path, {"fetched": fetched, "status": "ok", **data})
    print(f"kit: {data['confirmed']} confirmed, {data['unconfirmed']} unconfirmed, "
          f"{sum(d['n'] for d in data['daily'])} new in {DAYS} days -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

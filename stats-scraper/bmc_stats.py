#!/usr/bin/env python3
"""Buy Me a Coffee supporters and money, from the bmc-webhook Worker, for the dashboard's Money panel.

Buy Me a Coffee retired its developer API, so its webhooks feed a small
Cloudflare Worker (stats-scraper/bmc-worker/, oat-tools #87) that keeps a
ledger of payments and memberships. This reads it, one request a run:
  GET <worker>/stats   Authorization: Bearer <read token>
Counted: live (not test) payments that weren't refunded; amounts in cents of
the most common currency; supporters = distinct BMC supporter ids. Days are
this machine's time zone. Webhooks don't replay the past, so "all time"
means since the webhooks were connected (trackingSince, the first good pull).

Writes ~/oat-data/stats/bmc.json (override with --out):
  {"fetched": "<UTC ISO>", "status": "ok" | "no-key" | "error",
   "currency": "USD", "trackingSince": "YYYY-MM-DD",
   "allTime": {"supporters": N, "amount": cents, "payments": N},
   "week": {"supporters": N, "amount": cents, "payments": N, "from": "YYYY-MM-DD"},
   "prevWeek": {"amount": cents, "payments": N},
   "members": N,                       # memberships / monthly support now active
   "events": {"live": N, "test": N, "lastLive": "<UTC ISO>", "lastTest": "<UTC ISO>"},
   "error": "...", "errorAt": "...", "noKeySince": "..."}
Zero is a real number: no deliveries yet is status ok with zeros.

The read token is in the keyring, never a file, never printed (it's the
Worker's READ_TOKEN secret too):
  secret-tool store --label="OAT stats BMC Worker read token" service oat-stats account bmc-read-token
Without it: status "no-key", a red ✗ on the Money tile, one failures.log line
and desktop notification on the change; hourly exit 0, --require-key exit 1.
Overrides (for tests): BMC_WORKER, BMC_TEST_KEY, BMC_KEY_ACCOUNT, STATS_FAILURES_LOG.

Usage: python3 -I bmc_stats.py [--dry-run] [--require-key] [--out DIR]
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
from collections import Counter
from pathlib import Path

WORKER = os.environ.get("BMC_WORKER", "https://bmc-webhook.owencorpening.workers.dev")
DEFAULT_OUT = Path.home() / "oat-data" / "stats"
FILE = "bmc.json"
KEY_ACCOUNT = os.environ.get("BMC_KEY_ACCOUNT") or "bmc-read-token"
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or Path.home() / ".local/state/stats-scraper/logs/failures.log")
KEPT = ("currency", "trackingSince", "allTime", "week", "prevWeek", "members", "events", "fetched")


def keyring_key():
    if os.environ.get("BMC_TEST_KEY"):  # tests against a stub only
        return os.environ["BMC_TEST_KEY"]
    try:
        r = subprocess.run(["secret-tool", "lookup", "service", "oat-stats", "account", KEY_ACCOUNT],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None


def get(key, attempts=3):
    if not (key.isascii() and key.isprintable()) or " " in key:
        # http.client would refuse it with a message that has the whole key in it.
        raise RuntimeError("the Buy Me a Coffee Worker token in the keyring has a space, a line break or an odd character in it; store it again")
    req_url = f"{WORKER}/stats"
    for i in range(attempts):
        req = urllib.request.Request(req_url, headers={"Authorization": f"Bearer {key}",
                                                       "User-Agent": "oat-stats"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            hint = {401: " (read token missing or wrong)"}.get(e.code, "")
            raise RuntimeError(f"bmc-webhook Worker answered {e.code}{hint}") from None
        except urllib.error.URLError as e:
            if i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"couldn't reach the bmc-webhook Worker: {e.reason}") from None


def iso_ms(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ms else None


def summarize(resp, now, tz):
    if not isinstance(resp.get("payments"), list):
        raise RuntimeError(f"unexpected reply from /stats (keys: {sorted(resp)})")
    good = [p for p in resp["payments"] if p.get("live") is not False and not p.get("refunded") and p.get("created")]
    cur = Counter(p.get("currency") or "USD" for p in good).most_common(1)
    currency = cur[0][0] if cur else "USD"
    main = [p for p in good if (p.get("currency") or "USD") == currency]
    today = now.astimezone(tz).date()
    day = lambda p: dt.datetime.fromtimestamp(p["created"], tz).date()
    wk_from, pw_from = today - dt.timedelta(days=6), today - dt.timedelta(days=13)
    week = [p for p in main if wk_from <= day(p) <= today]
    prev = [p for p in main if pw_from <= day(p) < wk_from]
    who = lambda ps: len({p.get("supporter") or p["id"] for p in ps})
    amt = lambda ps: sum(int(p.get("amount") or 0) for p in ps)
    ev = resp.get("events") or {}
    return {
        "currency": currency,
        "allTime": {"supporters": who(main), "amount": amt(main), "payments": len(main)},
        "week": {"supporters": who(week), "amount": amt(week), "payments": len(week), "from": wk_from.isoformat()},
        "prevWeek": {"amount": amt(prev), "payments": len(prev)},
        "members": sum(1 for s in resp.get("subs") or [] if s.get("live") is not False and s.get("status") == "active"),
        "events": {"live": int(ev.get("live") or 0), "test": int(ev.get("test") or 0),
                   "lastLive": iso_ms(ev.get("lastLive")), "lastTest": iso_ms(ev.get("lastTest"))},
    }


def alert_key_missing(since):
    msg = f"BMC Worker read token missing from the keyring since {since} (service oat-stats, account {KEY_ACCOUNT})"
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] bmc FAILED: {msg}\n")
    except OSError as e:
        print(f"bmc: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)
    try:
        subprocess.run(["notify-send", "-u", "critical", "Buy Me a Coffee counts stopped",
                        msg + ". See bmc_stats.py for how to add it."], timeout=10, capture_output=True)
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
    ap.add_argument("--require-key", action="store_true", help="exit 1 when the keyring has no token (still writes status no-key)")
    a = ap.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    tz = tz or dt.datetime.now().astimezone().tzinfo
    path = a.out / FILE
    key = keyring_key()
    if a.dry_run:
        print(f"bmc: read token in keyring: {'yes' if key else 'NO (would write status no-key)'}")
        print(f"bmc: would GET {WORKER}/stats -> {path}")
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
        if prev.get("status") != "no-key":
            alert_key_missing(fetched)
        print(f"bmc FAILED: no Worker read token in the keyring (service oat-stats, account {KEY_ACCOUNT}); see bmc_stats.py")
        return 1 if a.require_key else 0
    try:
        data = summarize(get(key), now, tz)
    except Exception as e:
        write(path, {**{k: prev[k] for k in KEPT if k in prev},
                     "status": "error", "error": str(e), "errorAt": fetched})
        print(f"bmc: {e}", file=sys.stderr)
        return 1
    since = prev.get("trackingSince") or now.astimezone(tz).date().isoformat()
    write(path, {"fetched": fetched, "status": "ok", "trackingSince": since, **data})
    at = data["allTime"]
    print(f"bmc: {at['supporters']} supporter(s), {at['payments']} payment(s) since {since}; "
          f"{data['events']['live']} live / {data['events']['test']} test event(s) -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Ghost Tracker revenue from Stripe (read-only restricted key), for the dashboard's Money panel.

Everything in this Stripe account is treated as Ghost Tracker. Each run pages
through GET /v1/charges (100 a page; Stripe's read limit is 100 requests a
second, far above this) and counts only charges that succeeded and weren't
fully refunded. Amounts are net of partial refunds, in each currency's
smallest unit (cents). Days are this machine's time zone.

Paying customers = distinct payers on those charges: the Stripe customer id,
or the billing email when a charge has no customer. Emails are only compared
in memory, never written.

Writes ~/oat-data/stats/stripe.json (override with --out):
  {"fetched": "<UTC ISO>", "status": "ok" | "no-key" | "error",
   "currency": "usd",                 # the currency the headline numbers use
   "allTime": {"customers": N, "revenue": cents, "charges": N},
   "week": {"customers": N, "revenue": cents, "charges": N, "from": "YYYY-MM-DD"},
   "prevWeek": {"revenue": cents, "charges": N},
   "daily": [{"day": "YYYY-MM-DD", "revenue": cents}, ...],   # 30 days, zeros kept
   "otherCurrencies": {"eur": cents, ...},                      # all-time, if any
   "error": "...", "errorAt": "...", "noKeySince": "..."}
Zero is a real number here: no charges is status ok with zeros, not a gap.
On an error the last good numbers are kept, marked with the error.

The key is a restricted key (rk_live_...) with Charges: Read and Customers:
Read and nothing else, read from the keyring, never a file, never printed:
  secret-tool store --label="OAT stats Stripe read-only key" service oat-stats account stripe-read-key
Without one the run writes status "no-key" (the Money tile shows a red ✗),
prints why, and on the first run without it, or the change from working to
missing, adds one line to the stats failures log and a desktop notification.
The hourly job exits 0; with --require-key (Refresh now) it exits 1.
Overrides (for tests): STRIPE_API, STRIPE_TEST_KEY, STRIPE_KEY_ACCOUNT,
STATS_FAILURES_LOG.

Usage: python3 -I stripe_stats.py [--dry-run] [--require-key] [--out DIR]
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
from collections import Counter
from pathlib import Path

API = os.environ.get("STRIPE_API", "https://api.stripe.com/v1")
DAYS = 30
DEFAULT_OUT = Path.home() / "oat-data" / "stats"
FILE = "stripe.json"
KEY_ACCOUNT = os.environ.get("STRIPE_KEY_ACCOUNT") or "stripe-read-key"
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or Path.home() / ".local/state/stats-scraper/logs/failures.log")
KEPT = ("currency", "allTime", "week", "prevWeek", "daily", "otherCurrencies", "fetched")
MAX_PAGES = 200  # 20,000 charges: far past this account; a loop guard, not a limit in practice


def keyring_key():
    if os.environ.get("STRIPE_TEST_KEY"):  # tests against a stub only
        return os.environ["STRIPE_TEST_KEY"]
    try:
        r = subprocess.run(["secret-tool", "lookup", "service", "oat-stats", "account", KEY_ACCOUNT],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None


def get(key, path, params, attempts=3):
    if not (key.isascii() and key.isprintable()) or " " in key:
        # http.client would refuse it with a message that has the whole key in it.
        raise RuntimeError("the Stripe key in the keyring has a space, a line break or an odd character in it; store it again")
    url = f"{API}{path}?" + urllib.parse.urlencode(params)
    for i in range(attempts):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            hint = {401: " (key missing or wrong)",
                    403: " (key lacks Charges: Read)"}.get(e.code, "")
            raise RuntimeError(f"Stripe answered {e.code}{hint} for {path}") from None
        except urllib.error.URLError as e:
            if i < attempts - 1:
                time.sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"couldn't reach Stripe: {e.reason}") from None


def all_charges(key):
    out, after = [], None
    for _ in range(MAX_PAGES):
        params = {"limit": 100}
        if after:
            params["starting_after"] = after
        resp = get(key, "/charges", params)
        page = resp.get("data")
        if not isinstance(page, list):
            raise RuntimeError(f"unexpected reply from /charges (keys: {sorted(resp)})")
        out += page
        if not resp.get("has_more") or not page:
            return out
        after = page[-1]["id"]
    raise RuntimeError(f"more than {MAX_PAGES * 100} charges; raise MAX_PAGES")


def counted(c):
    """A charge that brought money in: succeeded, paid, not fully refunded."""
    return (c.get("status") == "succeeded" and c.get("paid") is not False
            and not c.get("refunded") and (c.get("amount") or 0) > (c.get("amount_refunded") or 0))


def payer(c):
    if c.get("customer"):
        cu = c["customer"]
        return "cus:" + (cu["id"] if isinstance(cu, dict) else str(cu))
    email = ((c.get("billing_details") or {}).get("email") or c.get("receipt_email") or "").strip().lower()
    return "email:" + email if email else "charge:" + c.get("id", "")


def summarize(charges, now, tz):
    good = [c for c in charges if counted(c)]
    cur = Counter((c.get("currency") or "usd").lower() for c in good).most_common(1)
    currency = cur[0][0] if cur else "usd"
    today = now.astimezone(tz).date()
    day = lambda c: dt.datetime.fromtimestamp(c["created"], tz).date()
    net = lambda c: (c.get("amount") or 0) - (c.get("amount_refunded") or 0)
    main = [c for c in good if (c.get("currency") or "usd").lower() == currency]
    wk_from, pw_from = today - dt.timedelta(days=6), today - dt.timedelta(days=13)
    week = [c for c in main if wk_from <= day(c) <= today]
    prev = [c for c in main if pw_from <= day(c) < wk_from]
    days = [(today - dt.timedelta(days=i)) for i in range(DAYS - 1, -1, -1)]
    by_day = Counter()
    for c in main:
        by_day[day(c)] += net(c)
    other = Counter()
    for c in good:
        k = (c.get("currency") or "usd").lower()
        if k != currency:
            other[k] += net(c)
    return {
        "currency": currency,
        "allTime": {"customers": len({payer(c) for c in main}), "revenue": sum(map(net, main)), "charges": len(main)},
        "week": {"customers": len({payer(c) for c in week}), "revenue": sum(map(net, week)),
                 "charges": len(week), "from": wk_from.isoformat()},
        "prevWeek": {"revenue": sum(map(net, prev)), "charges": len(prev)},
        "daily": [{"day": d.isoformat(), "revenue": by_day.get(d, 0)} for d in days],
        "otherCurrencies": dict(other),
    }


def alert_key_missing(since):
    msg = f"Stripe read key missing from the keyring since {since} (service oat-stats, account {KEY_ACCOUNT})"
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] stripe FAILED: {msg}\n")
    except OSError as e:
        print(f"stripe: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)
    try:
        subprocess.run(["notify-send", "-u", "critical", "Stripe revenue counts stopped",
                        msg + ". See stripe_stats.py for how to add it."], timeout=10, capture_output=True)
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
    ap.add_argument("--require-key", action="store_true", help="exit 1 when the keyring has no key (still writes status no-key)")
    a = ap.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    tz = tz or dt.datetime.now().astimezone().tzinfo
    path = a.out / FILE
    key = keyring_key()
    if a.dry_run:
        print(f"stripe: key in keyring: {'yes' if key else 'NO (would write status no-key)'}")
        print(f"stripe: would page through {API}/charges -> {path}")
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
        print(f"stripe FAILED: no read key in the keyring (service oat-stats, account {KEY_ACCOUNT}); see stripe_stats.py")
        return 1 if a.require_key else 0
    try:
        data = summarize(all_charges(key), now, tz)
    except Exception as e:
        write(path, {**{k: prev[k] for k in KEPT if k in prev},
                     "status": "error", "error": str(e), "errorAt": fetched})
        print(f"stripe: {e}", file=sys.stderr)
        return 1
    write(path, {"fetched": fetched, "status": "ok", **data})
    at = data["allTime"]
    print(f"stripe: {at['customers']} paying customer(s), {at['charges']} charge(s) all time; "
          f"{data['week']['charges']} in 7 days -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

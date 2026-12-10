#!/usr/bin/env python3
"""Tests for stripe_stats.py: which charges count (succeeded, not fully
refunded, net of partial refunds), paying customers (customer id, else
billing email), the 7-day and week-before windows in local days, zeros as
real numbers, paging with starting_after, the no-key rules (hourly exit 0,
Refresh now exit 1, one alert), keeping the last good numbers on an error,
and neither the key nor a billing email ever printed or saved.

No network: every request is a stub. HOME-independent: the output folder and
the failures log are in temp dirs.

Run: python3 -m unittest test_stripe_stats (in stats-scraper/).
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stripe_stats as ss  # noqa: E402

CENTRAL = dt.timezone(dt.timedelta(hours=-6))
NOW = dt.datetime(2026, 12, 10, 2, 0, tzinfo=dt.timezone.utc)   # Dec 9, 8pm Central
SECRET = "rk_test_must_not_be_printed"
EMAIL = "payer@example.com"


def ts(y, m, d, h=12):
    """Unix time of a Central-time moment."""
    return int(dt.datetime(y, m, d, h, tzinfo=CENTRAL).timestamp())


def charge(i, created, amount=500, customer=None, email=None, status="succeeded",
           refunded=False, amount_refunded=0, currency="usd"):
    return {"id": f"ch_{i}", "object": "charge", "amount": amount, "amount_refunded": amount_refunded,
            "currency": currency, "paid": status == "succeeded", "status": status, "refunded": refunded,
            "customer": customer, "created": created, "billing_details": {"email": email}}


CHARGES = [
    charge(1, ts(2026, 12, 9), customer="cus_A"),                      # this week
    charge(2, ts(2026, 12, 3, 1), customer="cus_A"),                   # this week (Dec 3 is day 1 of 7)
    charge(3, ts(2026, 12, 8), email=EMAIL, amount=1000, amount_refunded=300),  # this week, net 700
    charge(4, ts(2026, 12, 1), customer="cus_B"),                      # week before
    charge(5, ts(2026, 11, 1), customer="cus_C", amount=2000),         # older
    charge(6, ts(2026, 12, 9), customer="cus_D", status="failed"),     # not counted
    charge(7, ts(2026, 12, 9), customer="cus_E", refunded=True, amount_refunded=500),  # not counted
    charge(8, ts(2026, 12, 9), customer="cus_F", currency="eur", amount=900),  # other currency
]


def fake_stripe(charges=CHARGES, per_page=3):
    """A stub for stripe_stats.get: newest first, starting_after paging."""
    calls = []
    ordered = sorted(charges, key=lambda c: -c["created"])

    def get(key, path, params, attempts=3):
        calls.append((path, dict(params)))
        start = 0
        if "starting_after" in params:
            start = [c["id"] for c in ordered].index(params["starting_after"]) + 1
        page = ordered[start:start + per_page]
        return {"object": "list", "data": page, "has_more": start + per_page < len(ordered)}
    return get, calls


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "stats"
        self.log = Path(self.tmp.name) / "failures.log"
        patches = [mock.patch.object(ss, "FAILURES_LOG", self.log),
                   mock.patch.object(ss.subprocess, "run", side_effect=self.fake_run)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.notified = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_run(self, cmd, **kw):
        if cmd[0] == "notify-send":
            self.notified.append(cmd)
        return mock.Mock(stdout="", returncode=0)

    def run_main(self, *args, key=SECRET, get=None):
        env = {"STRIPE_TEST_KEY": key} if key else {}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            if not key:
                os.environ.pop("STRIPE_TEST_KEY", None)
            with mock.patch.object(ss, "get", get or fake_stripe()[0]):
                rc = ss.main(["--out", str(self.out), *args], now=NOW, tz=CENTRAL)
        return rc, out.getvalue()

    def saved(self):
        return json.loads((self.out / ss.FILE).read_text())


class Summary(unittest.TestCase):
    def test_counts_and_windows(self):
        d = ss.summarize(CHARGES, NOW, CENTRAL)
        self.assertEqual(d["currency"], "usd")
        self.assertEqual(d["week"], {"customers": 2, "revenue": 1700, "charges": 3, "from": "2026-12-03"})
        self.assertEqual(d["prevWeek"], {"revenue": 500, "charges": 1})
        self.assertEqual(d["allTime"], {"customers": 4, "revenue": 4200, "charges": 5})
        self.assertEqual(d["otherCurrencies"], {"eur": 900})
        self.assertEqual(len(d["daily"]), 30)
        self.assertEqual(d["daily"][-1], {"day": "2026-12-09", "revenue": 500})

    def test_no_charges_is_zero_not_missing(self):
        d = ss.summarize([], NOW, CENTRAL)
        self.assertEqual(d["allTime"], {"customers": 0, "revenue": 0, "charges": 0})
        self.assertEqual(d["week"]["revenue"], 0)
        self.assertTrue(all(x["revenue"] == 0 for x in d["daily"]))


class Pull(Tmp):
    def test_pages_through_and_writes(self):
        get, calls = fake_stripe()
        rc, out = self.run_main(get=get)
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(calls), 3)               # 8 charges, 3 a page
        first = sorted(CHARGES, key=lambda c: -c["created"])[:3]
        self.assertEqual(calls[1][1]["starting_after"], first[-1]["id"])
        d = self.saved()
        self.assertEqual((d["status"], d["allTime"]["revenue"]), ("ok", 4200))

    def test_error_keeps_last_good(self):
        self.run_main()
        def boom(key, path, params, attempts=3):
            raise RuntimeError("Stripe answered 403 (key lacks Charges: Read) for /charges")
        rc, _ = self.run_main(get=boom)
        d = self.saved()
        self.assertEqual(rc, 1)
        self.assertEqual((d["status"], d["allTime"]["revenue"]), ("error", 4200))
        self.assertIn("403", d["error"])

    def test_key_and_emails_never_printed_or_saved(self):
        _, out = self.run_main()
        text = (self.out / ss.FILE).read_text()
        for s in (SECRET, EMAIL):
            self.assertNotIn(s, out)
            self.assertNotIn(s, text)


class NoKey(Tmp):
    def test_hourly_exits_0_refresh_exits_1_and_says_so(self):
        rc, out = self.run_main(key=None)
        self.assertEqual(rc, 0)
        self.assertIn("stripe FAILED: no read key", out)
        self.assertEqual(self.saved()["status"], "no-key")
        rc, _ = self.run_main("--require-key", key=None)
        self.assertEqual(rc, 1)

    def test_alerts_once_not_every_hour(self):
        self.run_main(key=None)
        since = self.saved()["noKeySince"]
        self.run_main(key=None)
        self.assertEqual(self.saved()["noKeySince"], since)
        self.assertEqual(self.log.read_text().count("stripe FAILED"), 1)
        self.assertEqual(len(self.notified), 1)

    def test_key_gone_after_working_keeps_numbers(self):
        self.run_main()
        self.run_main(key=None)
        d = self.saved()
        self.assertEqual((d["status"], d["allTime"]["revenue"]), ("no-key", 4200))


if __name__ == "__main__":
    unittest.main()

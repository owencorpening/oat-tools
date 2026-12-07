#!/usr/bin/env python3
"""Cadence guard shared by the weekly pulls (stdlib only).

Four pulls, four clocks in config.local.json:
  linkedin  top-level lastRun        (the weekly pull, prompt-template.md; Substack
                                     only since 2026-12-07, the name is kept)
  cws       cws.lastRun              (Chrome Web Store, cws_stats.py)
  vscode    vscode.lastRun           (VS Code Marketplace + Open VSX, vscode_stats.py)
  pypi      pypi.lastRun             (Fallacy Detector on PyPI, fallacy_stats.py pypi)

Rule: a pull proceeds when its clock is empty or GUARD_DAYS[pull] or more
days old:
  linkedin  3 days. The Sunday timer is the normal caller, so last Sunday's
            pull (7 days back) never blocks it, and neither does a manual
            pull from Thursday or earlier.
  cws       1 day. The nightly 04:00 job and the Sunday 03:00 job both call
            it, so it pulls once a day: Sunday's 04:00 call skips because
            03:00 already pulled.
  vscode    1 day. stats-vscode.timer calls it at 04:15; public APIs, no key.
  pypi      1 day. stats-fallacy-pypi.timer calls it at 04:20; public APIs.

Forced pulls (manual, guard ignored) don't move the clock: they're recorded
as lastForcedRun for the record, and the guard never reads that. So a manual
--force pull midweek can't make the scheduled Sunday run a no-op.

Why not "once per ISO week": ISO weeks run Monday to Sunday, so Sunday is the
last day of its week, and any Monday-Saturday pull would block it.

CLI (used by step 0 and step 5 of prompt-template.md):
  pull_guard.py check  {linkedin|cws|vscode|pypi} [--today YYYY-MM-DD]   exit 0 = go, 3 = skip
  pull_guard.py record {linkedin|cws|vscode|pypi} [--force] [--today YYYY-MM-DD]
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import sys
import tempfile
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config.local.json"
# Days a pull must wait after the last unforced one. LinkedIn stays at 3
# (account safety, see prompt-template.md "Cadence"); the Chrome Web Store
# API is official and free, so it runs daily.
GUARD_DAYS = {"linkedin": 3, "cws": 1, "vscode": 1, "pypi": 1}
SKIP = 3  # exit code for "guard says skip"
PULLS = ("linkedin", "cws", "vscode", "pypi")


def _section(cfg, pull):
    if pull in ("cws", "vscode", "pypi"):
        return cfg.setdefault(pull, {})
    return cfg


def load(config=CONFIG):
    with Path(config).open() as f:
        return json.load(f)


def check(cfg, pull, today):
    """Return (proceed, message) for `pull` on date `today`."""
    last = _section(cfg, pull).get("lastRun")
    if not last:
        return True, f"{pull}: no previous pull on record; go."
    days = GUARD_DAYS[pull]
    gap = (today - dt.date.fromisoformat(last)).days
    if gap >= days:
        return True, f"{pull}: last pull {last}, {gap} day(s) ago (guard {days}); go."
    nxt = dt.date.fromisoformat(last) + dt.timedelta(days=days)
    return False, f"{pull}: last pull {last}, {gap} day(s) ago; next allowed {nxt}. Nothing to do."


def record(pull, today, force, config=CONFIG):
    """Write today's date to the clock, or to lastForcedRun when forced.

    Refresh now runs the cws, vscode and pypi pulls at the same time, and
    each one records here. So the read-change-write holds a lock on a file
    beside the config (config.local.json.lock), and each writer uses its own
    temp file: with one shared .tmp name, one writer's rename could take the
    file out from under another (FileNotFoundError), and an unlocked
    read-change-write could drop another pull's date.
    """
    config = Path(config)
    with open(config.with_name(config.name + ".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cfg = load(config)
        _section(cfg, pull)["lastForcedRun" if force else "lastRun"] = today.isoformat()
        fd, tmp = tempfile.mkstemp(dir=config.parent, prefix=config.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(json.dumps(cfg, indent=2) + "\n")
            os.chmod(tmp, config.stat().st_mode & 0o777)
            os.replace(tmp, config)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["check", "record"])
    ap.add_argument("pull", choices=PULLS)
    ap.add_argument("--force", action="store_true", help="record: a forced pull (doesn't move the clock)")
    ap.add_argument("--today", type=dt.date.fromisoformat, default=None, help="pretend today is this date")
    args = ap.parse_args(argv)
    today = args.today or dt.date.today()
    if args.action == "check":
        ok, msg = check(load(), args.pull, today)
        print(msg)
        return 0 if ok else SKIP
    record(args.pull, today, args.force)
    print(f"{args.pull}: recorded {'forced ' if args.force else ''}pull on {today.isoformat()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

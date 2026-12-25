#!/usr/bin/env python3
"""Weekly credential lifecycle check — reads credentials-inventory.md
directly (single source of truth, no parallel data file to drift out of
sync) and flags rows that are expiring soon, overdue for rotation, or
missing the data needed to judge either.

Exit status: 0 all clear, 1 something flagged, 2 couldn't check.
"""
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from inventory import COLUMNS, InventoryError, read_inventory

INVENTORY = Path.home() / "dev/oat-standards/credentials-inventory.md"
WARN_DAYS = 14

DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
DAYS_RE = re.compile(r"(\d+)\s*days?", re.IGNORECASE)


def parse_date(cell):
    """The first date in the cell, or None if there is none or it isn't a real day."""
    m = DATE_RE.search(cell)
    try:
        return date.fromisoformat(m.group(1)) if m else None
    except ValueError:  # 2026-02-30
        return None


def is_na(cell):
    # "n/a"/"none", or either followed by explanatory text (e.g.
    # "N/A — retired, project deleted"), means tracking doesn't apply
    # here at all — distinct from "unknown", which means we should know
    # but don't. Prefix match, not exact — the inventory's own style is
    # "N/A — reasoning", never a bare "n/a".
    return re.match(r"[\s*_`]*(n/a|none)\b", cell, re.IGNORECASE) is not None


def check_row(row, today):
    flags = []

    if not is_na(row["expiry"]):
        exp = parse_date(row["expiry"])
        if exp is None:
            # A token renewed every few days has no date to write down.
            if not re.search(r"\brolling\b", row["expiry"], re.IGNORECASE):
                flags.append("can't read the Expiry date (write YYYY-MM-DD, none, or rolling)")
        else:
            days_left = (exp - today).days
            if days_left < 0:
                flags.append(f"EXPIRED {-days_left}d ago (expiry {exp.isoformat()})")
            elif days_left <= WARN_DAYS:
                flags.append(f"expiring in {days_left}d (expiry {exp.isoformat()})")

    if is_na(row["last_rotated"]):
        return flags  # explicitly not tracked, nothing to check further

    # Missing data — checked independent of whether a rotation policy
    # even applies, per the SOP: no parseable Last-rotated date means
    # the ledger itself is incomplete for that row. Based on whether a
    # real date can actually be extracted, not on substring-matching
    # "unknown"/"not rotated" — a cell can legitimately contain "not
    # rotated" as descriptive history (e.g. "2026-08-16 (= issued —
    # deliberately not rotated)") while still carrying a real date;
    # matching the phrase regardless of that date was a real bug, not
    # a hypothetical one — caught it live on pexels-access-key. Still
    # flagged even when a fallback baseline lets the overdue check
    # proceed below — "we're missing a real record" and "here's our
    # best-effort overdue guess" are two different facts, not
    # alternatives.
    baseline, baseline_label = parse_date(row["last_rotated"]), "last rotated"
    if baseline is None:
        flags.append("Missing data (no Last rotated date)")
        # Fall back to Issued (verified or assumed) as the rotation
        # clock's starting point — better than never checking at all,
        # since a credential that's never been rotated has its issue
        # date as the true last time it was set.
        baseline, baseline_label = parse_date(row["issued"]), "issued (no Last rotated on record)"

    # Rotation-policy overdue (only when a policy applies)
    if is_na(row["rotation_policy"]):
        return flags
    policy_match = DAYS_RE.search(row["rotation_policy"])
    if not policy_match:
        flags.append("can't read the Rotation policy (write a number of days, or N/A)")
        return flags
    policy_days = int(policy_match.group(1))

    if baseline:
        age_days = (today - baseline).days
        if age_days < 0:
            flags.append(f"date in the future: {baseline_label} {baseline.isoformat()}")
        elif age_days > policy_days:
            flags.append(f"rotation overdue ({age_days}d since {baseline_label}, policy {policy_days}d)")

    return flags


def notify(title, body):
    try:
        subprocess.run(["notify-send", title, body[:300], "-u", "critical"], check=False)
    except OSError as e:  # the exit status still says it
        print(f"(no desktop notification: {e.strerror})", file=sys.stderr)


def main():
    today = date.today()
    try:
        rows = [dict(zip(COLUMNS, cells)) for _, cells in read_inventory(INVENTORY)]
    except InventoryError as e:
        print(f"Credential lifecycle: COULD NOT CHECK: {e}", file=sys.stderr)
        notify("Credential lifecycle: could not check", str(e))
        return 2

    lines = [f"{row['name']}: {'; '.join(flags)}" for row in rows if (flags := check_row(row, today))]
    if not lines:
        print(f"Credential lifecycle: all clear, {len(rows)} checked, nothing expiring or overdue.")
        return 0
    print("\n".join(lines))
    notify(f"Credential lifecycle: {len(lines)} flagged", "\n".join(lines))
    return 1


if __name__ == "__main__":
    sys.exit(main())

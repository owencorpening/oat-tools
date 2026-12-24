#!/usr/bin/env python3
"""Show one reminder: remind.py backlog | linkedin-export | search-console."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from desktop import notify  # noqa: E402

REMINDERS = {
    "backlog": ("Weekly backlog review",
                "Time to sort the OAT Backlog. Run oat-backlog in a terminal."),
    "linkedin-export": ("LinkedIn export", "Download this week's LinkedIn analytics export into Downloads."),
    "search-console": ("Search Console check", "Check Google Search Console."),
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in REMINDERS:
        sys.exit(f"usage: remind.py {' | '.join(REMINDERS)}")
    notify(*REMINDERS[sys.argv[1]])

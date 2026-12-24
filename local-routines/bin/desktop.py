"""Desktop notifications that wait for a desktop.

The user services start at boot, before anyone logs in, so a catch-up run
(Persistent=true) can fire with nothing on the bus to show a notification.
notify() waits for the notification service, then calls notify-send."""
import html
import subprocess
import time

WAIT_SECONDS = 12 * 3600


def _ready():
    r = subprocess.run(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                        "org.freedesktop.DBus", "NameHasOwner", "s", "org.freedesktop.Notifications"],
                       capture_output=True, text=True)
    return r.stdout.strip() == "b true"


def notify(title, body, urgency="critical"):
    """Critical notifications stay on screen until dismissed."""
    end = time.monotonic() + WAIT_SECONDS
    while not _ready():
        if time.monotonic() > end:
            raise RuntimeError("no desktop to show the notification on")
        time.sleep(30)
    subprocess.run(["notify-send", "-a", "OAT routines", "-u", urgency, "--", title, html.escape(body, quote=False)],
                   check=True, timeout=30)

"""Loaded into every Python test: only this computer can be reached. Anything
else fails and is written down, so a test that hides the error still fails."""
import os
import sys

_HERE = ("localhost", "::1", "::", "0.0.0.0", "")


def _check(event, args):
    if event == "socket.getaddrinfo":
        host = args[0]
    elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    host = host.decode() if isinstance(host, bytes) else str(host or "")
    if host in _HERE or host.startswith("127."):
        return
    log = os.environ.get("OFFLINE_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(host + "\n")
    raise OSError(f"Tests must not use the network ({host})")


sys.addaudithook(_check)

#!/usr/bin/env python3
"""Local server for the OAT dashboard: serves dashboard.html and runs the
free pulls on request, so the page's "Refresh now" button works.

  GET  /  or /dashboard.html   the dashboard, read fresh from disk
  GET  /status                 {"running": bool, "lastRefresh": iso|null, "nextAllowed": iso|null}
  POST /refresh                runs bin/stats-manual-refresh.sh: GitHub traffic,
                               GoatCounter, cws_stats.py pull --force, then a
                               dashboard rebuild. Never the LinkedIn/Substack pull.

Bound to 127.0.0.1 only (stdlib, no dependencies). One refresh at a time, and
at most one every COOLDOWN seconds, remembered across restarts, so the APIs
aren't hammered. A web page in the browser can also send requests to
127.0.0.1, so /refresh needs the X-OAT-Refresh header (which a cross-site
page can't send without a CORS preflight this server never approves), a
same-origin Origin if any, and a Host of 127.0.0.1 or localhost (against DNS
rebinding).

Run by the stats-dashboard-server.service systemd user unit. Port: 8790, or
OAT_DASHBOARD_PORT.
"""
import json
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path.home()
HERE = Path(__file__).resolve().parent
DASHBOARD = Path(os.environ.get("OAT_DASHBOARD_OUT") or HOME / "oat-data/stats/dashboard.html")
REFRESH_SCRIPT = HERE / "stats-manual-refresh.sh"
STATE = Path(os.environ.get("OAT_DASHBOARD_SERVER_STATE") or HOME / ".local/state/stats-scraper/manual-refresh.json")
HOST = "127.0.0.1"
PORT = int(os.environ.get("OAT_DASHBOARD_PORT") or 8790)
COOLDOWN = int(os.environ.get("OAT_REFRESH_COOLDOWN") or 300)   # seconds between refreshes
TIMEOUT = 15 * 60                                                 # give up on a stuck refresh

_lock = threading.Lock()
_running = False


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _last_start():
    try:
        return float(json.loads(STATE.read_text()).get("lastStart") or 0)
    except (OSError, ValueError):
        return 0.0


def _save(**fields):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(STATE.read_text())
    except (OSError, ValueError):
        data = {}
    data.update(fields)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, STATE)


def _failure_lines(output):
    """The lines that say what failed, for the page; the whole tail if none do."""
    lines = [l for l in output.splitlines() if l.strip()]
    bad = [l for l in lines if "FAILED" in l or "Error" in l or "error:" in l.lower()]
    return "\n".join((bad or lines)[-8:])[-1200:]


class Handler(BaseHTTPRequestHandler):
    server_version = "oat-dashboard/1"

    def log_message(self, fmt, *args):  # quieter journal: requests only
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def _send(self, status, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self._host_ok():
            return self._send(421, {"error": "wrong host"})
        path = self.path.split("?", 1)[0]
        if path in ("/", "/dashboard.html"):
            try:
                return self._send(200, DASHBOARD.read_bytes(), "text/html; charset=utf-8")
            except OSError:
                return self._send(404, {"error": f"{DASHBOARD} doesn't exist yet; run bin/stats-refresh-dashboard.sh"})
        if path == "/status":
            last = _last_start()
            return self._send(200, {"running": _running, "lastRefresh": _iso(last),
                                    "nextAllowed": _iso(last + COOLDOWN) if last else None})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        global _running
        if self.path.split("?", 1)[0] != "/refresh":
            return self._send(404, {"error": "not found"})
        origin = self.headers.get("Origin")
        if (not self._host_ok() or self.headers.get("X-OAT-Refresh") != "1"
                or (origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"))):
            return self._send(403, {"error": "refresh only from the dashboard page itself"})
        if not _lock.acquire(blocking=False):
            return self._send(409, {"error": "A refresh is already running."})
        try:
            wait = _last_start() + COOLDOWN - time.time()
            if wait > 0:
                m, s = divmod(int(wait) + 1, 60)
                return self._send(429, {"error": f"Refreshed less than {COOLDOWN // 60} minutes ago. Try again in {m}:{s:02d}."})
            _running = True
            start = time.time()
            _save(lastStart=start)
            try:
                run = subprocess.run([str(REFRESH_SCRIPT)], capture_output=True, text=True, timeout=TIMEOUT)
                out, rc = run.stdout + run.stderr, run.returncode
            except subprocess.TimeoutExpired:
                out, rc = f"timed out after {TIMEOUT // 60} minutes", -1
            _save(lastEnd=time.time(), lastResult="ok" if rc == 0 else f"failed rc={rc}")
            if rc != 0:
                return self._send(500, {"error": "Refresh failed:\n" + _failure_lines(out)})
            return self._send(200, {"ok": True, "seconds": round(time.time() - start, 1)})
        finally:
            _running = False
            _lock.release()


def main():
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"OAT dashboard at http://{HOST}:{PORT}/ (serving {DASHBOARD})", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()

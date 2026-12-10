#!/usr/bin/env python3
"""Local server for the OAT dashboard: serves dashboard.html and runs the
free pulls on request, so the page's "Refresh now" button works.

  GET  /  or /dashboard.html   the dashboard, read fresh from disk
  GET  /status                 {"running": bool, "lastRefresh": iso|null, "nextAllowed": iso|null}
  POST /refresh                starts a refresh in a background job and answers
                               at once (202). The job takes the shared stats
                               lock, then runs bin/stats-manual-refresh.sh
                               --step for each step: GitHub traffic,
                               GoatCounter, Chrome Web Store (cws_stats.py
                               pull --force) and the VS Code stores
                               (vscode_stats.py pull --force), and Fallacy
                               Detector's Worker stats and PyPI numbers
                               (fallacy_stats.py worker / pypi --force), and
                               LinkedIn exports picked up from ~/Downloads
                               (linkedin_exports.py import, no network) at
                               the same time, then the dashboard rebuild once
                               all seven have finished.
                               A failed step doesn't stop the rest. Never the
                               Substack pull, and nothing contacts LinkedIn. 409 while one runs; 429
                               with retryAfter (seconds) inside the cooldown.
  GET  /refresh/status         the current or last job: {"running", "started",
                               "finished", "steps": [{"key", "name", "state":
                               waiting|running|done|failed, "error",
                               "seconds", "startedAt", "typical" (seconds the
                               step took last time it succeeded, or null)}],
                               "lastRefresh", "nextAllowed"}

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
import fcntl
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path.home()
HERE = Path(__file__).resolve().parent
DASHBOARD = Path(os.environ.get("OAT_DASHBOARD_OUT") or HOME / "oat-data/stats/dashboard.html")
REFRESH_SCRIPT = Path(os.environ.get("OAT_REFRESH_SCRIPT") or HERE / "stats-manual-refresh.sh")
STATS_LOCK = HOME / ".local/state/stats-scraper/stats.lock"   # shared with the hourly and 04:00 jobs
STATE = Path(os.environ.get("OAT_DASHBOARD_SERVER_STATE") or HOME / ".local/state/stats-scraper/manual-refresh.json")
HOST = "127.0.0.1"
PORT = int(os.environ.get("OAT_DASHBOARD_PORT") or 8790)
COOLDOWN = int(os.environ.get("OAT_REFRESH_COOLDOWN") or 300)   # seconds between refreshes
STEP_TIMEOUT = 10 * 60                                            # give up on a stuck step
LOCK_WAIT = 300                                                   # wait this long for another stats job
# The steps as of this server's start. Each refresh asks the refresh script
# for its current list (--list) and uses this only if that fails, so a step
# added by a git pull runs without restarting the server.
STEPS = [("github", "GitHub traffic"), ("goatcounter", "GoatCounter"), ("refs", "Site referrers"),
         ("kit", "Newsletter (Kit)"), ("stripe", "Money (Stripe)"), ("bmc", "Money (Buy Me a Coffee)"),
         ("cws", "Chrome Web Store"), ("vscode", "Cheatsheets (VS Code stores)"),
         ("fdworker", "Fallacy Detector (Worker)"), ("fdpypi", "Fallacy Detector (PyPI)"),
         ("linkedin", "LinkedIn exports"), ("rebuild", "Rebuild dashboard")]

_lock = threading.Lock()   # held for the whole job: one refresh at a time
_running = False
_job = None                # the current or last job, for /refresh/status


def _steps():
    """[(key, name)] from the refresh script's --list, or STEPS if it can't say.
    The rebuild stays last."""
    try:
        run = subprocess.run([str(REFRESH_SCRIPT), "--list"], capture_output=True, text=True, timeout=10)
        steps = [tuple(line.split("\t", 1)) for line in run.stdout.splitlines() if "\t" in line]
        steps = [(k.strip(), n.strip()) for k, n in steps if re.fullmatch(r"[a-z0-9]+", k.strip())]
    except (OSError, subprocess.TimeoutExpired):
        steps = []
    if any(k == "rebuild" for k, _ in steps):
        return [s for s in steps if s[0] != "rebuild"] + [s for s in steps if s[0] == "rebuild"]
    return STEPS


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _last_start():
    try:
        return float(json.loads(STATE.read_text()).get("lastStart") or 0)
    except (OSError, ValueError):
        return 0.0


def _typical():
    """How long each step took the last time it succeeded, {key: seconds}."""
    try:
        return dict(json.loads(STATE.read_text()).get("stepSeconds") or {})
    except (OSError, ValueError, TypeError):
        return {}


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


def _step_error(output, rc):
    """What failed, for the page: the script's "<step> FAILED: ..." line, minus
    the step name (the checklist shows it), or the output's last line."""
    lines = [l.strip() for l in output.splitlines() if l.strip()]
    bad = [l for l in lines if "FAILED" in l]
    if bad:
        return bad[-1].split("FAILED:", 1)[-1].strip()[-600:] or f"exit code {rc}"
    return (lines[-1] if lines else f"exit code {rc}")[-600:]


def _take_stats_lock():
    """The stats lock the hourly and 04:00 jobs use, as an open file (closing
    it releases the lock), or None after LOCK_WAIT seconds."""
    STATS_LOCK.parent.mkdir(parents=True, exist_ok=True)
    f = open(STATS_LOCK, "w")
    deadline = time.time() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            if time.time() >= deadline:
                f.close()
                return None
            time.sleep(1)


def _run_step(st, env):
    """Run one step through the refresh script, updating st in place."""
    t0 = time.time()
    st.update(state="running", startedAt=_iso(t0))
    try:
        run = subprocess.run([str(REFRESH_SCRIPT), "--step", st["key"]], capture_output=True,
                             text=True, timeout=STEP_TIMEOUT, env=env)
        out, rc = run.stdout + run.stderr, run.returncode
    except subprocess.TimeoutExpired:
        out, rc = f"FAILED: timed out after {STEP_TIMEOUT // 60} minutes", -1
    except OSError as e:
        out, rc = f"FAILED: {e}", -1
    st["seconds"] = round(time.time() - t0, 1)
    if rc == 0:
        st["state"] = "done"
    else:
        st.update(state="failed", error=_step_error(out, rc))


def _run_job(job):
    """Run the pulls at the same time (they write separate files), then the
    rebuild once they've all finished, updating job in place. Releases _lock
    at the end."""
    global _running
    try:
        lockf = _take_stats_lock()
        if lockf is None:
            for st in job["steps"]:
                st.update(state="failed", error="another stats job held the lock for 5 minutes; try again shortly")
            return
        try:
            env = dict(os.environ, STATS_LOCK_HELD="1")
            pulls = [st for st in job["steps"] if st["key"] != "rebuild"]
            with ThreadPoolExecutor(max_workers=len(pulls)) as pool:
                list(pool.map(lambda st: _run_step(st, env), pulls))
            for st in job["steps"]:
                if st["key"] == "rebuild":
                    _run_step(st, env)
        finally:
            if lockf is not None:
                lockf.close()
    except Exception as e:  # never leave the job "running" forever
        for st in job["steps"]:
            if st["state"] in ("waiting", "running"):
                st.update(state="failed", error=f"dashboard server error: {e}")
    finally:
        job["finished"] = _iso(time.time())
        failed = [st["key"] for st in job["steps"] if st["state"] == "failed"]
        typical = _typical()
        typical.update({st["key"]: st["seconds"] for st in job["steps"] if st["state"] == "done"})
        _save(lastEnd=time.time(), lastResult="ok" if not failed else "failed: " + ", ".join(failed),
              stepSeconds=typical)
        _running = False
        _lock.release()


def _status():
    last = _last_start()
    return {"running": _running, "lastRefresh": _iso(last), "nextAllowed": _iso(last + COOLDOWN) if last else None}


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
            return self._send(200, _status())
        if path == "/refresh/status":
            job = _job or {"started": None, "finished": None, "steps": []}
            return self._send(200, {**job, **_status()})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        global _running, _job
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
                secs = int(wait) + 1
                m, sec = divmod(secs, 60)
                _lock.release()
                return self._send(429, {"error": f"Refreshed less than {COOLDOWN // 60} minutes ago. Allowed again in {m}:{sec:02d}.",
                                        "retryAfter": secs})
            start = time.time()
            _save(lastStart=start)
            typical = _typical()
            job = {"started": _iso(start), "finished": None,
                   "steps": [{"key": k, "name": n, "state": "waiting", "error": None, "seconds": None,
                              "startedAt": None, "typical": typical.get(k)} for k, n in _steps()]}
            _job, _running = job, True
            threading.Thread(target=_run_job, args=(job,), daemon=True).start()
        except BaseException:
            _running = False
            _lock.release()
            raise
        return self._send(202, {"ok": True, "started": job["started"]})


def main():
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"OAT dashboard at http://{HOST}:{PORT}/ (serving {DASHBOARD})", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()

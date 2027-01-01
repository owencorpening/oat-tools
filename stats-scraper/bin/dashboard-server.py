#!/usr/bin/env python3
"""Local server for the OAT dashboard: serves dashboard.html and runs the
free pulls on request, so the page's "Refresh now" button works.

  GET  /  or /dashboard.html   the dashboard, read fresh from disk
  GET  /hn-desk/               the HN desk page (local-routines/bin/hn_desk.py)
  GET  /hn-desk/desk.js        its script (local-routines/bin/hn_desk.js)
  GET  /hn-desk/mine           my notes, commented threads and karma log, from
                               mine.json next to the page
                               (local-routines/bin/desk_state.py)
  POST /hn-desk/note           {"id", "title", "note"}, /hn-desk/commented
                               {"id", "title", "commented": bool} or
                               /hn-desk/karma {"karma"}: saves to mine.json and
                               answers with the new state. These and GET mine
                               answer only the page (the checks below).
  GET  /map/                   the map of everything I've written
                               (local-routines/bin/body_map.py)
  GET  /status                 {"running": bool, "lastRefresh": iso|null, "nextAllowed": iso|null}
  POST /refresh                starts a refresh in a background job and answers
                               at once (202). The job takes the shared stats
                               lock, then runs bin/stats-manual-refresh.sh
                               --step for each step: GitHub traffic,
                               GoatCounter, Chrome Web Store (cws_stats.py
                               pull --force) and the VS Code stores
                               (vscode_stats.py pull --force), and Fallacy
                               Detector's Worker stats and PyPI numbers
                               (fallacy_stats.py worker / pypi --force) at
                               the same time, then the dashboard rebuild once
                               all have finished. A failed step doesn't stop
                               the rest. 409 while one runs; 429
                               with retryAfter (seconds) inside the cooldown.
  GET  /refresh/status         the current or last job: {"running", "started",
                               "finished", "steps": [{"key", "name", "state":
                               waiting|running|done|failed, "error",
                               "seconds", "startedAt", "typical" (seconds the
                               step took last time it succeeded, or null)}],
                               "lastRefresh", "nextAllowed"}

  POST /baseline               "Mark seen": copies the tile numbers the last
                               build saved (tile-values.json) to baseline.json
                               with the time, then runs the rebuild step, so
                               the page shows changes from now on (see
                               tile_changes.py). 409 while a refresh runs.

  GET  /comments/pending       the site comments waiting for approval:
                               {"pending": [{"id", "slug", "name",
                               "created_at", "body"}], "count"}. The server
                               asks the comments Worker (GET /admin/pending)
                               with the admin token from
                               ~/.oat-comments-admin-token; the token never
                               reaches the page, and emails are left out.
  POST /comments/<id>/approve  or .../reject: the same, through the Worker's
                               POST /admin/<id>/approve|reject; then the
                               count is pulled again (comments_stats.py, so
                               comments.json and the tile agree):
                               {"ok", "id", "status", "count"}.
                               The comments routes, GET included, answer only
                               the dashboard page (the same checks as
                               /refresh): the list holds names and text.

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
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tile_changes  # noqa: E402  (stats-scraper/tile_changes.py)
import comments_stats  # noqa: E402  (stats-scraper/comments_stats.py: the Worker's address and the token file)
sys.path.append(str(Path(__file__).resolve().parents[2] / "local-routines/bin"))
import desk_state  # noqa: E402  (local-routines/bin/desk_state.py)
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

HOME = Path.home()
HERE = Path(__file__).resolve().parent
DASHBOARD = Path(os.environ.get("OAT_DASHBOARD_OUT") or HOME / "oat-data/stats/dashboard.html")
HN_DESK = Path(os.environ.get("OAT_HN_DESK") or HOME / "oat-data/hn-desk/index.html")
HN_DESK_JS = HERE.parents[1] / "local-routines/bin/hn_desk.js"
MAP = Path(os.environ.get("OAT_MAP") or HOME / "oat-data/map") / "index.html"
HN_ACTION = re.compile(r"^/hn-desk/(note|commented|karma)$")
BODY_MAX = 64 * 1024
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
         ("kit", "Newsletter (Kit)"), ("comments", "Site comments"), ("stripe", "Money (Stripe)"), ("gt", "Ghost Tracker usage"), ("bmc", "Money (Buy Me a Coffee)"),
         ("cws", "Chrome Web Store"), ("vscode", "Cheatsheets (VS Code stores)"),
         ("fdworker", "Fallacy Detector (Worker)"), ("fdpypi", "Fallacy Detector (PyPI)"),
         ("rebuild", "Rebuild dashboard")]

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


# ---------- site comments (the comments Worker's admin API) ----------
COMMENT_ACTION = re.compile(r"^/comments/(\d{1,12})/(approve|reject)$")
COMMENT_FIELDS = ("id", "slug", "name", "created_at", "body")   # never the email


class CommentsError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _worker(path, method="GET"):
    """A call to the comments Worker's admin API with the token from its file."""
    token = comments_stats.read_token()
    if not token:
        raise CommentsError(503, f"no admin token in {comments_stats.TOKEN_FILE}")
    req = urllib.request.Request(f"{comments_stats.API}{path}", method=method, data=b"" if method == "POST" else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                          "User-Agent": "oat-dashboard"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        e.close()
        if path.startswith("/admin/pending") and e.code == 404:
            raise CommentsError(502, "the comments Worker didn't accept the admin token") from None
        if e.code == 404:
            raise CommentsError(404, "no such comment (already handled?)") from None
        raise CommentsError(502, f"the comments Worker answered {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise CommentsError(502, f"couldn't reach the comments Worker: {getattr(e, 'reason', e)}") from None


def _comments_pending():
    d = _worker("/admin/pending")
    items = d.get("pending") if isinstance(d, dict) else None
    if not isinstance(items, list):
        raise CommentsError(502, "the comments Worker's answer had no pending list")
    pending = [{k: c.get(k) for k in COMMENT_FIELDS} for c in items if isinstance(c, dict)]
    return {"pending": pending, "count": len(pending)}


def _comments_recount():
    """Pull the count again the way the hourly job does, so comments.json (and
    the tile) match. Its output goes nowhere: it names nothing personal anyway."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        comments_stats.main([])
    try:
        d = json.loads((comments_stats.DEFAULT_OUT / comments_stats.FILE).read_text())
        return d.get("pending") if d.get("status") == "ok" else None
    except (OSError, ValueError):
        return None


def _status():
    last = _last_start()
    return {"running": _running, "lastRefresh": _iso(last), "nextAllowed": _iso(last + COOLDOWN) if last else None}


class Handler(BaseHTTPRequestHandler):
    server_version = "oat-dashboard/1"

    def log_message(self, fmt, *args):  # quieter journal: requests only
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def _send(self, status, body, ctype="application/json", headers=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in headers:
            self.send_header(name, value)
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
        if path in ("/hn-desk", "/hn-desk/"):
            # Its titles come from the web and it shares this origin with the refresh button: no scripts
            # but our own file, which may talk to this server only.
            try:
                return self._send(200, HN_DESK.read_bytes(), "text/html; charset=utf-8",
                                  [("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; "
                                    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")])
            except OSError:
                return self._send(404, {"error": f"{HN_DESK} doesn't exist yet; run: systemctl --user start oat-hn-desk.service"})
        if path == "/hn-desk/desk.js":
            return self._send(200, HN_DESK_JS.read_bytes(), "text/javascript; charset=utf-8")
        if path == "/hn-desk/mine":
            return self._hn_desk(lambda f: desk_state.load(f))
        if path in ("/map", "/map/"):
            # Its script is inline and only filters the list: it may not fetch or load anything.
            try:
                return self._send(200, MAP.read_bytes(), "text/html; charset=utf-8",
                                  [("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                    "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")])
            except OSError:
                return self._send(404, {"error": f"{MAP} doesn't exist yet; run: systemctl --user start oat-map.service"})
        if path == "/status":
            return self._send(200, _status())
        if path == "/refresh/status":
            job = _job or {"started": None, "finished": None, "steps": []}
            return self._send(200, {**job, **_status()})
        if path == "/comments/pending":
            if not self._from_page():
                return self._send(403, {"error": "only from the dashboard page itself"})
            try:
                return self._send(200, _comments_pending())
            except CommentsError as e:
                return self._send(e.status, {"error": str(e)})
        return self._send(404, {"error": "not found"})

    def _from_page(self):
        """The request came from the dashboard page (see the module docstring)."""
        origin = self.headers.get("Origin")
        return (self._host_ok() and self.headers.get("X-OAT-Refresh") == "1"
                and not (origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")))

    def _hn_desk(self, work):
        """Answer with work(mine.json's path): the state, or what went wrong."""
        if not self._from_page():
            return self._send(403, {"error": "only from the HN desk page itself"})
        try:
            return self._send(200, work(HN_DESK.parent / desk_state.FILE))
        except TypeError as e:
            return self._send(400, {"error": str(e)})
        except (OSError, ValueError) as e:
            return self._send(500, {"error": str(e)})

    def _body(self):
        """The request's JSON body. TypeError if it's missing, too long or not JSON."""
        size = self.headers.get("Content-Length") or ""
        if not re.fullmatch(r"[0-9]{1,9}", size) or int(size) > BODY_MAX:
            raise TypeError(f"expected a JSON body of at most {BODY_MAX} bytes")
        try:
            return json.loads(self.rfile.read(int(size)))
        except ValueError:
            raise TypeError("the body isn't JSON") from None

    def _mark_seen(self):
        if not self._from_page():
            return self._send(403, {"error": "only from the dashboard page itself"})
        if not _lock.acquire(blocking=False):
            return self._send(409, {"error": "A refresh is running; mark seen once it's done."})
        try:
            try:
                base = tile_changes.mark_seen()
            except ValueError as e:
                return self._send(409, {"error": str(e)})
            rc, err = _rebuild()
            if rc:
                return self._send(500, {"error": f"saved the baseline, but the rebuild failed: {err}", "at": base["at"]})
            return self._send(200, {"ok": True, "at": base["at"]})
        finally:
            _lock.release()

    def do_POST(self):
        global _running, _job
        path = self.path.split("?", 1)[0]
        if path == "/baseline":
            return self._mark_seen()
        m = HN_ACTION.match(path)
        if m:
            return self._hn_desk(lambda f: desk_state.change(f, m.group(1), self._body()))
        m = COMMENT_ACTION.match(path)
        if m:
            if not self._from_page():
                return self._send(403, {"error": "only from the dashboard page itself"})
            try:
                r = _worker(f"/admin/{m.group(1)}/{m.group(2)}", method="POST")
            except CommentsError as e:
                return self._send(e.status, {"error": str(e)})
            return self._send(200, {"ok": True, "id": int(m.group(1)), "status": r.get("status"),
                                    "count": _comments_recount()})
        if path != "/refresh":
            return self._send(404, {"error": "not found"})
        if not self._from_page():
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


def _rebuild():
    """The refresh job's rebuild step on its own (it takes the stats lock itself)."""
    r = subprocess.run([str(REFRESH_SCRIPT), "--step", "rebuild"], capture_output=True, text=True, timeout=STEP_TIMEOUT)
    return r.returncode, _step_error(r.stdout + r.stderr, r.returncode) if r.returncode else None


def main():
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"OAT dashboard at http://{HOST}:{PORT}/ (serving {DASHBOARD})", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()

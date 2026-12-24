#!/usr/bin/env python3
"""GitHub Actions runs that failed in the last 25 hours, across all my repos.

Prints one line per failure, writes ~/oat-data/build-watch/latest.json (read
by the dashboard's Build failures panel) and shows a desktop notification only
for failures the previous file didn't have. No AI. Uses the local gh sign-in."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

OWNER = "owencorpening"
HOURS = 25  # an hour more than the timer's day, so runs can't fall between two checks
OUT = Path(os.environ.get("OAT_BUILD_WATCH") or Path.home() / "oat-data/build-watch/latest.json")


def when(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def parse_runs(repo, payload, now):
    """The failed runs of one repo that started within HOURS of `now`."""
    out = []
    for r in payload.get("workflow_runs") or []:
        started = r.get("run_started_at") or r.get("created_at")
        if r.get("conclusion") != "failure" or not started or when(started) < now - timedelta(hours=HOURS):
            continue
        out.append({"id": r["id"], "attempt": r.get("run_attempt") or 1, "repo": repo,
                    "workflow": r.get("name") or "(unnamed)", "branch": r.get("head_branch") or "",
                    "commit": (r.get("head_sha") or "")[:7], "time": started, "url": r.get("html_url") or ""})
    return out


def new_failures(current, previous):
    seen = {(f.get("id"), f.get("attempt")) for f in (previous or {}).get("failures", [])}
    return [f for f in current if (f["id"], f["attempt"]) not in seen]


def line(f):
    return f"{f['repo']} · {f['workflow']} · {f['branch']} · {f['commit']} · {when(f['time']).astimezone():%b %-d %-I:%M %p}"


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:300] or f"gh exited {r.returncode}")
    return json.loads(r.stdout)


def check(repo, now):
    try:
        return parse_runs(repo, gh("api", f"repos/{OWNER}/{repo}/actions/runs?status=failure&per_page=100"), now), None
    except (RuntimeError, ValueError, subprocess.SubprocessError) as e:
        return [], f"{repo}: {e}"


def main():
    now = datetime.now(timezone.utc)
    repos = [r["name"] for r in gh("repo", "list", OWNER, "--limit", "1000", "--no-archived", "--json", "name")]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda r: check(r, now), repos))
    failures = sorted((f for fs, _ in results for f in fs), key=lambda f: f["time"], reverse=True)
    errors = [e for _, e in results if e]
    if repos and len(errors) == len(repos):
        sys.exit(f"couldn't read any repo; {errors[0]}")
    try:
        previous = json.loads(OUT.read_text())
    except (OSError, ValueError):
        previous = None
    new = new_failures(failures, previous)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"checked": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "hours": HOURS, "repos": len(repos),
                               "failures": failures, "errors": errors}, indent=1))
    tmp.replace(OUT)
    for f in failures:
        print(line(f))
    print(f"{len(failures)} failed run(s) in {HOURS} hours across {len(repos)} repos, {len(new)} new")
    for e in errors:
        print(f"not read: {e}", file=sys.stderr)
    if new:
        from desktop import notify
        more = f"\n…and {len(new) - 5} more" if len(new) > 5 else ""
        notify(f"{len(new)} new build failure{'' if len(new) == 1 else 's'}", "\n".join(map(line, new[:5])) + more)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()

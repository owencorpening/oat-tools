#!/usr/bin/env python3
"""GitHub Actions runs that failed in the last 25 hours and still matter, across
all my repos: on a default branch or a branch with an open PR, with no later run
of the same workflow on that branch that passed.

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
from urllib.parse import quote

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


def watched(runs, repo, default, prs):
    """The runs on the default branch or on an open PR's branch. A fork's branch
    can share a name with one of mine, so the repo it is in counts too."""
    live = {(f"{OWNER}/{repo}".lower(), default)}
    for p in prs:
        head = p.get("head") or {}
        live.add((((head.get("repo") or {}).get("full_name") or "").lower(), head.get("ref")))
    return [r for r in runs if (((r.get("head_repository") or {}).get("full_name") or "").lower(), r.get("head_branch")) in live]


def still_failing(runs, passed):
    """The runs with no later pass. `passed` gives the number of the last run that
    passed, by workflow, branch and head repo. Run numbers go up by one per
    workflow, and a re-run keeps its number: re-running an old commit until it
    passes doesn't clear a newer failure."""
    return [r for r in runs if r["run_number"] > passed.get(run_key(r), 0)]


def run_key(r):
    return r["workflow_id"], r.get("head_branch"), (r.get("head_repository") or {}).get("full_name")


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


def last_pass(repo, key):
    """The number of the last passed run for this workflow, branch and head repo, or 0."""
    workflow, branch, head = key
    runs = gh("api", f"repos/{OWNER}/{repo}/actions/workflows/{workflow}/runs?branch={quote(branch, safe='')}&status=success&per_page=100")
    return max((r["run_number"] for r in runs.get("workflow_runs") or [] if run_key(r) == key), default=0)


def check(repo, default, now):
    try:
        runs = gh("api", f"repos/{OWNER}/{repo}/actions/runs?status=failure&per_page=100").get("workflow_runs") or []
        recent = {f["id"] for f in parse_runs(repo, {"workflow_runs": runs}, now)}
        runs = [r for r in runs if r["id"] in recent]
        if runs:  # most repos have none, and need no more requests
            runs = watched(runs, repo, default, gh("api", f"repos/{OWNER}/{repo}/pulls?state=open&per_page=100"))
            runs = still_failing(runs, {k: last_pass(repo, k) for k in {run_key(r) for r in runs}})
        return parse_runs(repo, {"workflow_runs": runs}, now), None
    except (RuntimeError, ValueError, subprocess.SubprocessError) as e:
        return [], f"{repo}: {e}"


def main():
    now = datetime.now(timezone.utc)
    repos = [(r["name"], (r.get("defaultBranchRef") or {}).get("name"))
             for r in gh("repo", "list", OWNER, "--limit", "1000", "--no-archived", "--json", "name,defaultBranchRef")]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda r: check(*r, now), repos))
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
    print(f"{len(failures)} failed run(s) on live branches in {HOURS} hours across {len(repos)} repos, {len(new)} new")
    for e in errors:
        print(f"not read: {e}", file=sys.stderr)
    if new:
        from desktop import notify
        more = f"\n…and {len(new) - 5} more" if len(new) > 5 else ""
        notify(f"{len(new)} new build failure{'' if len(new) == 1 else 's'}", "\n".join(map(line, new[:5])) + more)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()

#!/usr/bin/env python3
"""Capture GitHub traffic (views, clones, referrers, paths) for my repos.

GitHub only keeps 14 days of traffic, so this runs daily (systemd user
timer) and accumulates the history in CSVs outside this public repo.

Uses the `gh` CLI (must be logged in). Stdlib only.

Outputs (default dir ~/oat-data/stats, override with --out):
  github-traffic-daily.csv      date, repo, views, unique_visitors, clones, unique_cloners
                                One row per repo per day. A rerun replaces
                                existing (date, repo) rows; older rows are kept.
  github-traffic-referrers.csv  captured_on, repo, referrer, count, uniques
  github-traffic-paths.csv      captured_on, repo, path, title, count, uniques
                                14-day-total snapshots as of captured_on. A
                                rerun on the same day replaces that day's
                                snapshot for the repo; other days are kept.
  github-traffic-weekly.csv     week, repo, views, uniques, full
                                Views per week (GitHub's per=week buckets; weeks
                                start Monday, UTC). Unlike the daily uniques,
                                a week's uniques count each visitor once. full=1
                                when the bucket starts on the Monday (the oldest
                                bucket starts mid-week, where the window does).
                                A rerun replaces a (week, repo) row unless the
                                kept one is more complete (see merge_weekly).
  github-traffic-totals.csv     captured_on, repo, views, uniques, clones, unique_cloners
                                14-day totals as of captured_on (snapshots,
                                replaced per day like the referrers).
  github-actions-clones.csv     run_id, date, workflow_repo, target_repo, clones
                                Clones made by my own GitHub Actions runs (each
                                checkout step, plus known `git clone` steps).
                                One row per run per cloned repo; runs already
                                listed are not fetched again. Lets the dashboard
                                separate my own workflows from outside clones.
  github-issues.json            Open issues (split by label: needs-owen,
                                runner, other) and open PRs per repo, for the
                                dashboard's Open issues panel (pull_issues).
                                Current counts only, replaced by each run; a
                                failed pull keeps the last good counts and
                                records the error beside them.

Speed: the API calls run WORKERS at a time (each one is ~0.8 s, mostly
GitHub's own latency, so a sequential run took ~3.5 minutes). Whether a repo
has any workflows at all is cached for the day in WORKFLOW_CACHE, so the
hourly runs skip that check. Output is the same as a sequential run.
"""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

OWNER = "owencorpening"
ALWAYS_RECORD = {"riffkit"}
DEFAULT_OUT = Path.home() / "oat-data" / "stats"
WORKERS = 8   # concurrent gh calls; modest, per GitHub's guidance on concurrency
# GitHub sometimes answers a traffic call with a 5xx (2026-12-06: oat-lab, HTTP 502).
# Such a call is tried again after these waits, in seconds, before the repo counts as failed.
RETRY_WAITS = (2, 5)
SERVER_ERROR = re.compile(r"HTTP 5\d\d")
# {repo: {"date": YYYY-MM-DD (UTC), "has": bool}}: does the repo have any
# workflows. Rechecked once a day per repo. Not data, so not in --out.
WORKFLOW_CACHE = Path.home() / ".local/state/stats-scraper/github-workflows.json"

DAILY_FIELDS = ["date", "repo", "views", "unique_visitors", "clones", "unique_cloners"]
WEEKLY_FIELDS = ["week", "repo", "views", "uniques", "full"]
TOTAL_FIELDS = ["captured_on", "repo", "views", "uniques", "clones", "unique_cloners"]
REF_FIELDS = ["captured_on", "repo", "referrer", "count", "uniques"]
PATH_FIELDS = ["captured_on", "repo", "path", "title", "count", "uniques"]
ACTION_FIELDS = ["run_id", "date", "workflow_repo", "target_repo", "clones"]

# Steps that clone a repo without being a checkout step: {step name: repo}.
# oat-content's "Publish site" clones oat-web over SSH to push the build.
EXTRA_CLONE_STEPS = {"Push the build to oat-web": "oat-web"}


def gh_json(*args):
    out = subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def list_repos():
    repos = gh_json("repo", "list", OWNER, "--limit", "1000", "--json", "name,isFork")
    return sorted(r["name"] for r in repos if not r["isFork"])


def gh_retry(*args, sleep=time.sleep):
    """gh_json, tried again after a GitHub 5xx."""
    for wait in (*RETRY_WAITS, None):
        try:
            return gh_json(*args)
        except subprocess.CalledProcessError as e:
            if wait is None or not SERVER_ERROR.search(e.stderr or ""):
                raise
            sleep(wait)


def traffic(repo, kind, sleep=time.sleep):
    return gh_retry("api", f"repos/{OWNER}/{repo}/traffic/{kind}", sleep=sleep)


ISSUES_FILE = "github-issues.json"


# One request for every repo. `gh repo list --json issues` gives totals only, so
# the label counts need GraphQL. A list of labels matches issues with any of them.
ISSUES_QUERY = """query($owner: String!) {
  repositoryOwner(login: $owner) {
    repositories(first: 100, ownerAffiliations: OWNER) {
      totalCount
      nodes {
        name
        issues(states: OPEN) { totalCount }
        needsOwen: issues(states: OPEN, labels: ["needs-owen"]) { totalCount }
        labelled: issues(states: OPEN, labels: ["needs-owen", "runner"]) { totalCount }
        pullRequests(states: OPEN) { totalCount }
      }
    }
  }
}"""


def parse_issues(answer):
    """ISSUES_QUERY's answer as {"issues", "needsOwen", "runner", "other",
    "prs", "repos": [{"repo", and the same five}]}: totals, and the repos with
    any open issue or PR, most needs-owen first (then most issues, most PRs, name).
    The three label counts add up to "issues": an issue with both labels counts
    as needs-owen only, and "other" has neither. An empty answer is an error,
    not zero issues (I have repos), and so is one that left repos out."""
    found = answer["data"]["repositoryOwner"]["repositories"]
    repos = found["nodes"]
    if not repos:
        raise ValueError("GitHub listed no repos")
    if len(repos) != found["totalCount"]:
        raise ValueError(f"GitHub listed {len(repos)} of {found['totalCount']} repos")
    rows = []
    for r in repos:
        total, needs, labelled, prs = (r[k]["totalCount"] for k in ("issues", "needsOwen", "labelled", "pullRequests"))
        rows.append({"repo": r["name"], "issues": total, "needsOwen": needs, "runner": labelled - needs,
                     "other": total - labelled, "prs": prs})
    return {**{k: sum(r[k] for r in rows) for k in ("issues", "needsOwen", "runner", "other", "prs")},
            "repos": sorted((r for r in rows if r["issues"] or r["prs"]),
                            key=lambda r: (-r["needsOwen"], -r["issues"], -r["prs"], r["repo"].lower()))}


def pull_issues(out):
    """Write github-issues.json; returns None, or what went wrong. "fetched" is
    the last good pull, whose counts a failed one keeps."""
    path = Path(out) / ISSUES_FILE
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    error = None
    try:
        data = {"status": "ok", "fetched": now, **parse_issues(
            gh_retry("api", "graphql", "-f", f"owner={OWNER}", "-f", f"query={ISSUES_QUERY}"))}
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError, TypeError) as e:
        error = (getattr(e, "stderr", None) or "").strip() or f"{type(e).__name__}: {e}"
        try:
            prev = json.loads(path.read_text())
        except (OSError, ValueError):
            prev = {}
        data = {**prev, "status": "error", "error": error, "errorAt": now}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data) + "\n")
    os.replace(tmp, path)
    return error


def weekly_rows(repo, weekly):
    """Rows for GitHub's per=week views buckets, keyed by the week's Monday.
    The oldest bucket starts where the 14-day window does (e.g. a Tuesday),
    so it holds only part of its week: full=0. Buckets that start on a
    Monday cover their week (so far): full=1."""
    rows = []
    for w in weekly.get("views") or []:
        start = dt.date.fromisoformat(w["timestamp"][:10])
        monday = start - dt.timedelta(days=start.weekday())
        rows.append({"week": monday.isoformat(), "repo": repo, "views": w["count"], "uniques": w["uniques"],
                     "full": int(start == monday)})
    return rows


def merge_weekly(old, new):
    """{(week, repo): row}: a new row replaces the kept one unless the kept one
    is more complete: it covered the whole week (full) where the new one
    doesn't, or, equally full, it has more uniques. A week's uniques only grow
    while the week runs, and an older week drops out of the 14-day window a
    few days at a time, so the larger figure is the truer one."""
    rank = lambda r: (int(r["full"]), int(r["uniques"]))
    merged = {(r["week"], r["repo"]): r for r in old}
    for r in new:
        k = (r["week"], r["repo"])
        if k not in merged or rank(r) >= rank(merged[k]):
            merged[k] = r
    return merged


def failure_line(failed):
    """The last line of the output when repos couldn't be read. Refresh now shows the
    last line on its red X, so it has to name what failed."""
    names = "; ".join(f"{repo} ({err})" for repo, err in failed)
    return (f"{len(failed)} repo(s) couldn't be read, so their numbers are from the last good pull: {names}")


def read_csv(path):
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def gh_paged(path, key):
    """All items of a paginated list endpoint (GitHub caps per_page at 100)."""
    items, page = [], 1
    while True:
        sep = "&" if "?" in path else "?"
        data = gh_json("api", f"{path}{sep}per_page=100&page={page}")
        batch = data.get(key, [])
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def checkout_target(step_name, own_repo, repos):
    """Which repo a step clones, or None. Checkout steps clone their own repo
    unless the step name names another one, e.g. "Check out the site builder
    (oat-tools)"."""
    if step_name in EXTRA_CLONE_STEPS:
        return EXTRA_CLONE_STEPS[step_name]
    n = step_name.lower()
    if n.startswith("post ") or not (n.startswith("run actions/checkout") or
                                     n.startswith("checkout") or n.startswith("check out")):
        return None
    named = [r for r in repos if r != own_repo and r.lower() in n]
    return named[0] if named else own_repo


def load_workflow_cache(path=WORKFLOW_CACHE):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_workflow_cache(cache, path=WORKFLOW_CACHE):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def has_workflows(repo, cache, today):
    """Whether `repo` has any workflows, from today's cache entry or the API.
    Updates `cache` (each repo is its own key, so threads don't collide)."""
    hit = cache.get(repo)
    if hit and hit.get("date") == today:
        return hit["has"]
    has = bool(gh_json("api", f"repos/{OWNER}/{repo}/actions/workflows")["total_count"])
    cache[repo] = {"date": today, "has": has}
    return has


def repo_action_clones(repo, repos, since, seen, wf_cache, today):
    """(rows, error) for one repo's completed runs since `since` not in `seen`."""
    try:
        if not has_workflows(repo, wf_cache, today):
            return [], None
        runs = gh_paged(f"repos/{OWNER}/{repo}/actions/runs?created=%3E%3D{since}", "workflow_runs")
    except subprocess.CalledProcessError as e:
        return [], f"{repo}: actions ERROR {e.stderr.strip()}"
    new = []
    for run in runs:
        rid = str(run["id"])
        if rid in seen or run["status"] != "completed":
            continue
        counts = {}
        for job in gh_paged(f"repos/{OWNER}/{repo}/actions/runs/{rid}/jobs", "jobs"):
            for step in job.get("steps") or []:
                if step.get("conclusion") in (None, "skipped"):
                    continue
                target = checkout_target(step["name"], repo, repos)
                if target:
                    counts[target] = counts.get(target, 0) + 1
        day = (run.get("run_started_at") or run["created_at"])[:10]
        if not counts:  # remember the run anyway so it isn't fetched again
            counts = {repo: 0}
        for target, n in counts.items():
            new.append({"run_id": rid, "date": day, "workflow_repo": repo,
                        "target_repo": target, "clones": n})
    return new, None


def own_action_clones(repos, since, cache_rows, today, pool):
    """Rows for completed runs since `since` (YYYY-MM-DD) not already cached,
    in repo order (one repo per worker)."""
    seen = {r["run_id"] for r in cache_rows}
    wf_cache = load_workflow_cache()
    results = list(pool.map(lambda r: repo_action_clones(r, repos, since, seen, wf_cache, today), repos))
    try:
        save_workflow_cache({r: wf_cache[r] for r in repos if r in wf_cache})
    except OSError as e:
        print(f"workflow cache not saved: {e}", file=sys.stderr)
    new = []
    for rows, err in results:
        if err:
            print(err, file=sys.stderr)
        new += rows
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"output directory (default {DEFAULT_OUT})")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    daily_new, refs_new, paths_new, weekly_new, totals_new = {}, [], [], [], []
    captured_repos = set()
    failed = []

    # First, so a traffic failure can't stop it.
    issues_error = pull_issues(args.out)
    if issues_error:
        print(f"open issues: ERROR {issues_error}")

    all_repos = list_repos()
    kinds = ("views", "clones", "popular/referrers", "popular/paths", "views?per=week")
    pool = ThreadPoolExecutor(max_workers=WORKERS)

    def fetch(job):
        repo, kind = job
        try:
            return traffic(repo, kind), None
        except subprocess.CalledProcessError as e:
            return None, e.stderr.strip()

    # Every (repo, kind) call at once, WORKERS at a time; results come back in order.
    fetched = iter(pool.map(fetch, [(r, k) for r in all_repos for k in kinds]))
    for repo in all_repos:
        got = [next(fetched) for _ in kinds]
        err = next((e for _, e in got if e is not None), None)
        if err is not None:
            failed.append((repo, err))
            print(f"{repo}: ERROR {err}")
            continue
        views, clones, refs, paths, weekly = (d for d, _ in got)

        has_traffic = views["count"] or clones["count"] or refs or paths
        if not has_traffic and repo not in ALWAYS_RECORD:
            continue
        captured_repos.add(repo)

        days = {}
        for v in views["views"]:
            d = days.setdefault(v["timestamp"][:10], dict.fromkeys(DAILY_FIELDS[2:], 0))
            d["views"], d["unique_visitors"] = v["count"], v["uniques"]
        for c in clones["clones"]:
            d = days.setdefault(c["timestamp"][:10], dict.fromkeys(DAILY_FIELDS[2:], 0))
            d["clones"], d["unique_cloners"] = c["count"], c["uniques"]
        if not days:  # ALWAYS_RECORD repo with nothing: still log today as zeros
            days[today] = dict.fromkeys(DAILY_FIELDS[2:], 0)
        for date, d in days.items():
            daily_new[(date, repo)] = {"date": date, "repo": repo, **d}

        weekly_new += weekly_rows(repo, weekly)
        totals_new.append({"captured_on": today, "repo": repo, "views": views["count"], "uniques": views["uniques"],
                           "clones": clones["count"], "unique_cloners": clones["uniques"]})

        for r in refs:
            refs_new.append({"captured_on": today, "repo": repo, "referrer": r["referrer"],
                             "count": r["count"], "uniques": r["uniques"]})
        for p in paths:
            paths_new.append({"captured_on": today, "repo": repo, "path": p["path"], "title": p["title"],
                              "count": p["count"], "uniques": p["uniques"]})

        top = f", top referrer {refs[0]['referrer']} ({refs[0]['count']})" if refs else ""
        print(f"{repo}: {views['count']} views ({views['uniques']} unique), "
              f"{clones['count']} clones ({clones['uniques']} unique) over 14d{top}")

    # Daily: replace (date, repo) rows we just fetched, keep everything else.
    daily_path = args.out / "github-traffic-daily.csv"
    merged = {(r["date"], r["repo"]): r for r in read_csv(daily_path)}
    merged.update(daily_new)
    write_csv(daily_path, DAILY_FIELDS, sorted(merged.values(), key=lambda r: (r["date"], r["repo"])))

    # Weekly: one row per (week, repo), the most complete kept.
    weekly_path = args.out / "github-traffic-weekly.csv"
    wmerged = merge_weekly(read_csv(weekly_path), weekly_new)
    write_csv(weekly_path, WEEKLY_FIELDS, sorted(wmerged.values(), key=lambda r: (r["week"], r["repo"])))

    # My own Actions clones, from the earliest traffic day we hold.
    since = min((k[0] for k in merged), default=today)
    actions_path = args.out / "github-actions-clones.csv"
    cached = read_csv(actions_path)
    added = own_action_clones(all_repos, since, cached, today, pool)
    pool.shutdown()
    write_csv(actions_path, ACTION_FIELDS,
              sorted(cached + added, key=lambda r: (r["date"], r["workflow_repo"], r["run_id"], r["target_repo"])))
    own = sum(int(r["clones"]) for r in added)
    print(f"actions: {len({r['run_id'] for r in added})} new run(s), {own} clone(s) by my own workflows")

    # Snapshots: drop today's earlier snapshot for repos we just captured, then append.
    for name, fields, new in (("github-traffic-referrers.csv", REF_FIELDS, refs_new),
                              ("github-traffic-paths.csv", PATH_FIELDS, paths_new),
                              ("github-traffic-totals.csv", TOTAL_FIELDS, totals_new)):
        path = args.out / name
        kept = [r for r in read_csv(path)
                if not (r["captured_on"] == today and r["repo"] in captured_repos)]
        write_csv(path, fields, kept + new)

    # The status file is about the traffic only; github-issues.json has its own.
    line = failure_line(failed) if failed else None
    write_status(args.out, not failed, line)
    problems = [line] if line else []
    if issues_error:
        problems.append(f"open issues couldn't be read: {issues_error}")
    if problems:
        print(" · ".join(problems))
        return 1
    return 0


STATUS_FILE = "github-traffic-status.json"


def write_status(out, ok, error):
    """github-traffic-status.json: {"ok", "at", "error", "lastGood"} for the
    dashboard's "last pulled" line. lastGood moves only on a clean run."""
    path = Path(out) / STATUS_FILE
    try:
        prev = json.loads(path.read_text())
    except (OSError, ValueError):
        prev = {}
    at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status = {"ok": ok, "at": at, "error": error, "lastGood": at if ok else prev.get("lastGood")}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(status) + "\n")
    os.replace(tmp, path)


def run():
    """main(), recording a crash (e.g. gh not signed in) as a failed pull too."""
    try:
        return main()
    except SystemExit:
        raise
    except Exception as e:
        try:
            write_status(DEFAULT_OUT, False, f"{type(e).__name__}: {e}")
        except OSError:
            pass
        raise


if __name__ == "__main__":
    sys.exit(run())

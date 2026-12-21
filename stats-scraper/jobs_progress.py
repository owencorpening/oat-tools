#!/usr/bin/env python3
"""Jobs in flight: pull-request progress for the dashboard's Jobs tile and panel.

A job is a piece of work spread over one or more repos, listed in a small JSON
file on this machine (not in this repo, which is public):

  ~/oat-data/stats/jobs.json   (override with OAT_JOBS_CONFIG)
  {"jobs": [
    {"name": "Draftsman 1.0", "repos": ["draftsman"], "since": "2026-12-21",
     "due": "2027-01-12"},
    {"name": "CNG Part 3 graphics", "repos": ["site-content", "site-images"],
     "since": "2026-12-21", "match": ["part 3", "part-3"]}
  ]}

  name   what the tile and panel call it
  repos  repo names; "owner/name" for a repo outside owencorpening
  since  YYYY-MM-DD, Central time: PRs merged on or after this day count
  due    optional YYYY-MM-DD: the panel counts the days left
  match  optional words: only PRs whose title or branch holds one of them
         (any case) count, for a job that shares a repo with other work
  done   optional true: kept in the file, left off the dashboard

For each job: the open PRs (waiting on a merge; drafts marked) and the PRs
merged since `since`. One `gh api .../pulls?state=all` call per repo, through
the local `gh` login, at each dashboard build. The answers are cached in
~/oat-data/stats/jobs-prs.json, so a build where gh can't answer (no network,
locked keyring) still shows the last good list, marked as cached.

Stdlib only. Tested by test_jobs_progress.py.
"""
import datetime as dt
import json
import os
import subprocess
from zoneinfo import ZoneInfo

HOME = os.path.expanduser("~")
CONFIG = os.environ.get("OAT_JOBS_CONFIG") or os.path.join(HOME, "oat-data/stats/jobs.json")
CACHE = os.environ.get("OAT_JOBS_CACHE") or os.path.join(HOME, "oat-data/stats/jobs-prs.json")
OWNER = "owencorpening"
TZ = ZoneInfo("America/Chicago")
PER_PAGE = 100     # newest-updated first: plenty for a few weeks of work


def _iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _time(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def full_name(repo):
    repo = str(repo).strip().strip("/")
    return repo if "/" in repo else f"{OWNER}/{repo}"


def load_config(path=None):
    """(jobs, problem). jobs: the valid, not-done entries, cleaned up; problem:
    None, or a sentence for the panel when the file is missing or unreadable."""
    path = path or CONFIG
    try:
        with open(path) as f:
            raw = json.load(f)
    except FileNotFoundError:
        return [], f"no job list yet ({path})"
    except (OSError, ValueError) as e:
        return [], f"can't read {path}: {e}"
    entries = raw.get("jobs") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return [], f"{path} has no \"jobs\" list"
    jobs, bad = [], []
    for i, j in enumerate(entries, 1):
        if not isinstance(j, dict) or not j.get("name") or not j.get("repos"):
            bad.append(str(i))
            continue
        if j.get("done"):
            continue
        repos = j["repos"] if isinstance(j["repos"], list) else [j["repos"]]
        job = {"name": str(j["name"]), "repos": [full_name(r) for r in repos if str(r).strip()],
               "since": None, "due": None, "match": [str(m).lower() for m in j.get("match") or [] if str(m).strip()]}
        for k in ("since", "due"):
            if j.get(k):
                try:
                    job[k] = dt.date.fromisoformat(str(j[k])).isoformat()
                except ValueError:
                    bad.append(f"{i} ({k})")
        jobs.append(job)
    return jobs, (f"skipped entries in {path}: {', '.join(bad)}" if bad else None)


def fetch_repo(repo, timeout=30):
    """The repo's PRs, newest-updated first, trimmed to what the panel uses;
    None when gh can't answer."""
    cmd = ["gh", "api", f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page={PER_PAGE}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    try:
        prs = json.loads(r.stdout)
    except ValueError:
        return None
    if not isinstance(prs, list):
        return None
    return [trim(p) for p in prs if isinstance(p, dict)]


def trim(p):
    return {"number": p.get("number"), "title": p.get("title") or "", "url": p.get("html_url") or "",
            "state": p.get("state"), "draft": bool(p.get("draft")), "branch": (p.get("head") or {}).get("ref") or "",
            "created": p.get("created_at"), "merged": p.get("merged_at"), "closed": p.get("closed_at")}


def read_cache(path=None):
    try:
        with open(path or CACHE) as f:
            c = json.load(f)
        return c if isinstance(c.get("repos"), dict) else {"repos": {}}
    except (OSError, ValueError, AttributeError):
        return {"repos": {}}


def write_cache(cache, path=None):
    path = path or CACHE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(cache, f, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def pull(repos, now, fetch=fetch_repo, cache_path=None):
    """{repo: {"prs": [...], "fetched": iso, "cached": bool}}. Each repo is
    fetched; one that fails keeps its last good answer from the cache."""
    cache = read_cache(cache_path)
    out, changed = {}, False
    for repo in repos:
        prs = fetch(repo)
        if prs is not None:
            cache["repos"][repo] = {"prs": prs, "fetched": _iso(now)}
            out[repo] = {**cache["repos"][repo], "cached": False}
            changed = True
        elif repo in cache["repos"]:
            out[repo] = {**cache["repos"][repo], "cached": True}
        else:
            out[repo] = {"prs": [], "fetched": None, "cached": True, "never": True}
    if changed:
        try:
            write_cache(cache, cache_path)
        except OSError:
            pass
    return out


def _matches(pr, words):
    if not words:
        return True
    text = f"{pr.get('title', '')} {pr.get('branch', '')}".lower()
    return any(w in text for w in words)


def days_left(due, now):
    """Calendar days from today (Central) to `due`; negative once it's passed."""
    if not due:
        return None
    return (dt.date.fromisoformat(due) - now.astimezone(TZ).date()).days


def summarize(job, pulled, now):
    """One job's panel entry: open PRs oldest first, merged PRs newest first."""
    since = dt.datetime.combine(dt.date.fromisoformat(job["since"]), dt.time(), TZ) if job.get("since") else None
    open_, merged, cached, never = [], [], False, []
    for repo in job["repos"]:
        got = pulled.get(repo) or {"prs": [], "cached": True, "never": True}
        cached = cached or got.get("cached", False)
        if got.get("never"):
            never.append(repo)
        short = repo.split("/", 1)[1] if repo.startswith(OWNER + "/") else repo
        for p in got.get("prs") or []:
            if not _matches(p, job.get("match")):
                continue
            row = {"repo": short, "number": p.get("number"), "title": p.get("title"), "url": p.get("url"),
                   "draft": p.get("draft", False)}
            if p.get("state") == "open":
                c = _time(p.get("created"))
                row["created"] = p.get("created")
                row["ageDays"] = (now - c).days if c else None
                open_.append(row)
            elif p.get("merged"):
                m = _time(p.get("merged"))
                if m and (since is None or m >= since):
                    row["merged"] = p.get("merged")
                    merged.append(row)
    open_.sort(key=lambda r: r.get("created") or "")
    merged.sort(key=lambda r: r.get("merged") or "", reverse=True)
    fetched = [pulled[r]["fetched"] for r in job["repos"] if (pulled.get(r) or {}).get("fetched")]
    return {"name": job["name"], "repos": [r.split("/", 1)[1] if r.startswith(OWNER + "/") else r for r in job["repos"]],
            "since": job.get("since"), "due": job.get("due"), "daysLeft": days_left(job.get("due"), now),
            "match": job.get("match") or [],
            "open": open_, "waiting": sum(1 for r in open_ if not r["draft"]), "drafts": sum(1 for r in open_ if r["draft"]),
            "merged": merged, "cached": cached, "never": never,
            "fetched": min(fetched) if fetched else None}


def load(now=None, config=None, cache_path=None, fetch=fetch_repo):
    """Everything the dashboard needs: {"jobs": [...], "problem", "cached", "fetched"}."""
    now = now or dt.datetime.now(dt.timezone.utc)
    jobs, problem = load_config(config)
    repos = list(dict.fromkeys(r for j in jobs for r in j["repos"]))
    pulled = pull(repos, now, fetch=fetch, cache_path=cache_path) if repos else {}
    out = [summarize(j, pulled, now) for j in jobs]
    fetched = [j["fetched"] for j in out if j["fetched"]]
    return {"jobs": out, "problem": problem, "config": config or CONFIG,
            "cached": any(j["cached"] for j in out), "fetched": min(fetched) if fetched else None,
            "waiting": sum(j["waiting"] for j in out), "merged": sum(len(j["merged"]) for j in out)}


if __name__ == "__main__":
    print(json.dumps(load(), indent=1))

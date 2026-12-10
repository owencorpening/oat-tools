#!/usr/bin/env python3
"""Flags for the dashboard's Work tile: open Project items that may be done.

For each GitHub Project "OAT" item In progress or Next, the linked issue or
PR is checked:
  - "maybe done": the issue is closed, or the PR is merged or closed.
  - "stale": neither the item nor its issue/PR has changed in STALE_DAYS days.
Nothing here changes a Project item; the dashboard only lists them.

states() reads every item's issue/PR state and last change in one GraphQL
query (paged, 100 at a time) through local `gh`; flag() applies the rules.
"""
import datetime as dt
import json
import subprocess

STALE_DAYS = 14
QUERY = """query($cursor:String){user(login:"owencorpening"){projectV2(number:2){items(first:100,after:$cursor){
pageInfo{hasNextPage endCursor}
nodes{updatedAt content{__typename ... on Issue{url state updatedAt} ... on PullRequest{url state updatedAt}
... on DraftIssue{updatedAt}}}}}}}"""


def states(timeout=30):
    """{url: {"state": OPEN|CLOSED|MERGED, "changed": "<UTC ISO>"}} for every
    item with an issue or PR; None if gh can't answer."""
    out, cursor = {}, None
    for _ in range(20):
        cmd = ["gh", "api", "graphql", "-f", f"query={QUERY}"]
        if cursor:
            cmd += ["-f", f"cursor={cursor}"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode != 0:
            return None
        try:
            items = json.loads(r.stdout)["data"]["user"]["projectV2"]["items"]
        except (ValueError, KeyError, TypeError):
            return None
        for n in items["nodes"]:
            c = n.get("content") or {}
            if c.get("url"):
                out[c["url"]] = {"state": c.get("state"), "changed": max(filter(None, (n.get("updatedAt"), c.get("updatedAt"))))}
        if not items["pageInfo"]["hasNextPage"]:
            return out
        cursor = items["pageInfo"]["endCursor"]
    return out


def flag(url, st, now):
    """"maybe done", "stale" or None for one item, from its states() entry."""
    if not st:
        return None
    if st.get("state") in ("CLOSED", "MERGED"):
        return "maybe done"
    changed = st.get("changed")
    if changed:
        t = dt.datetime.fromisoformat(changed.replace("Z", "+00:00"))
        if now - t > dt.timedelta(days=STALE_DAYS):
            return "stale"
    return None

#!/usr/bin/env python3
"""LinkedIn numbers for the dashboard, from the analytics files Owen exports
by hand. Stdlib only. Nothing here signs in to LinkedIn or fetches anything:
LinkedIn's User Agreement bans scraping and automated access, and the weekly
browser pull that used to read the LinkedIn pages was turned off 2026-12-07.

The two exports it reads (both .xlsx, downloaded from LinkedIn in a browser):

  content export  Creator analytics (linkedin.com/analytics/creator/content/),
                  the Export button at the top. One workbook per date range.
                  Read from it:
                    - a "Date" / "Impressions" table (the ENGAGEMENT sheet):
                      impressions per day, which gives the weekly figure;
                    - the "Post URL" / "Post publish date" / "Impressions"
                      and "... / Engagements" tables (the TOP POSTS sheet,
                      up to 50 posts): impressions and engagements per post
                      *within the export's date range*.
  post export     One post's analytics page (Export, top right): label/value
                  rows (Impressions, Members reached, Reactions, Comments,
                  Reposts, ...) for that post, to date, on the day it was
                  downloaded.

Sheet names, header rows and column positions are NOT relied on: every sheet
is scanned for those header labels, so a reordered or renamed sheet still
reads. The layouts above were not confirmed against a real file when this was
written; if a real export doesn't read, `python3 -I linkedin_exports.py
inspect FILE` prints what was found in it.

A post's in-range impressions equal its impressions to date only when it was
published on or after the range's first day, so only those become snapshot
rows (pick "Past 365 days" when exporting and that's every recent post).
Older posts in the export are counted as "partial" and left out of the
cohort, never added in as if they were totals.

Commands:
  import   Move LinkedIn export files from ~/Downloads (OAT_DOWNLOADS) into
           ~/oat-data/stats/linkedin/ (OAT_LINKEDIN_DIR), then update
           status.json. A file is moved only if it reads as a LinkedIn
           export; anything else is left where it is. A byte-for-byte copy
           of a file already imported (a second download) is removed from
           Downloads. Run hourly by stats-hourly.sh and by Refresh now.
  status   Print the newest export's date and whether it's stale.
  inspect  Print what was read from one file (for checking a real export).

Staleness: status.json holds {"state": "ok" | "stale" | "none", "newest",
"at", "since"}. "stale" means the newest export's data is more than
STALE_DAYS (7) days old. It's alerted once, on the change from ok (a
failures.log line and a critical desktop notification, the stats-scraper
alert pattern), not every hour; "none" (nothing imported yet) never alerts.

Usage: python3 -I linkedin_exports.py import [--downloads DIR] [--dir DIR]
       python3 -I linkedin_exports.py status [--dir DIR]
       python3 -I linkedin_exports.py inspect FILE
"""

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
DEFAULT_DIR = Path(os.environ.get("OAT_LINKEDIN_DIR") or HOME / "oat-data" / "stats" / "linkedin")
DEFAULT_DOWNLOADS = Path(os.environ.get("OAT_DOWNLOADS") or HOME / "Downloads")
FAILURES_LOG = Path(os.environ.get("STATS_FAILURES_LOG")
                    or HOME / ".local/state/stats-scraper/logs/failures.log")
TZ = ZoneInfo("America/Chicago")
STALE_DAYS = 7
MANIFEST = "imported.json"
STATUS = "status.json"
EXTS = (".xlsx", ".csv")
MAX_BYTES = 10 * 1024 * 1024          # bigger than any analytics export
MAX_MEMBER = 40 * 1024 * 1024         # uncompressed size of one sheet's XML
RECENT_DAYS = 14                      # Downloads: files this new are checked even with an odd name
NAME_HINT = re.compile(r"(?i)(linkedin|content|post.?analytics|creator|analytics)")
URN = re.compile(r"urn:li:(activity|share|ugcPost):(\d{10,})")
LONG_ID = re.compile(r"(?<!\d)(\d{18,20})(?!\d)")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}


class NotAnExport(Exception):
    """The file doesn't read as a LinkedIn analytics export."""


# ---------- reading files ----------

def _col(ref):
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def _xml(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_MEMBER:
        raise NotAnExport(f"{name} is too big to be an analytics export")
    return ET.fromstring(z.read(name))


def read_xlsx(path):
    """{sheet name: [[cell, ...], ...]}, cells as str, float or None."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise NotAnExport(f"not an .xlsx file ({e})")
    with z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in _xml(z, "xl/sharedStrings.xml").findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        if "xl/workbook.xml" not in names:
            raise NotAnExport("no workbook in the file")
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in _xml(z, "xl/_rels/workbook.xml.rels").findall("pr:Relationship", NS):
                t = r.get("Target", "")
                t = t.lstrip("/") if t.startswith("/") else "xl/" + t
                rels[r.get("Id")] = t
        sheets = {}
        for i, s in enumerate(_xml(z, "xl/workbook.xml").iter(f"{{{NS['m']}}}sheet")):
            target = rels.get(s.get(f"{{{NS['r']}}}id")) or f"xl/worksheets/sheet{i + 1}.xml"
            if target not in names:
                continue
            grid = {}
            for row in _xml(z, target).iter(f"{{{NS['m']}}}row"):
                for c in row.findall("m:c", NS):
                    ref, t = c.get("r", ""), c.get("t")
                    rnum = int(re.sub(r"\D", "", ref) or row.get("r") or 0) - 1
                    v = c.find("m:v", NS)
                    if t == "s" and v is not None:
                        val = shared[int(v.text)] if v.text and int(v.text) < len(shared) else None
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                    elif v is None or v.text is None:
                        val = None
                    elif t in ("str", "e"):
                        val = v.text
                    elif t == "b":
                        val = v.text == "1"
                    else:
                        try:
                            val = float(v.text)
                        except ValueError:
                            val = v.text
                    if rnum >= 0:
                        grid.setdefault(rnum, {})[_col(ref)] = val
            rows = []
            for r in range(max(grid) + 1 if grid else 0):
                cells = grid.get(r, {})
                rows.append([cells.get(c) for c in range(max(cells) + 1)] if cells else [])
            sheets[s.get("name") or f"Sheet{i + 1}"] = rows
        return sheets


def read_any(path):
    path = Path(path)
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
            return {"csv": [[c if c != "" else None for c in r] for r in csv.reader(f)]}
    return read_xlsx(path)


# ---------- values ----------

def _norm(v):
    return re.sub(r"\s+", " ", str(v)).strip().lower() if isinstance(v, str) else ""


def to_int(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    s = str(v).strip().replace(",", "")
    if s.endswith("%"):
        return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y",
                "%Y/%m/%d", "%m-%d-%Y")


def to_date(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, (int, float)):
        if 30000 <= v <= 80000:  # an Excel serial day (1982-2119)
            return dt.date(1899, 12, 30) + dt.timedelta(days=int(v))
        return None
    s = str(v).strip()
    s = re.sub(r"[T ]\d{1,2}:\d{2}.*$", "", s)
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


KINDS = ("activity", "share", "ugcPost")
# /posts/<handle>_<slug>-share-<id>-<code> and -ugcPost-<id>-: the URL form
# LinkedIn's content export uses
SLUG_ID = re.compile(r"[-_](activity|share|ugcPost)-(\d{15,})(?:-|$|[/?#])")


def post_key(text):
    """A stable key for a post from any URL or text naming it, such as
    "activity:<id>" or "share:<id>"."""
    t = str(text or "")
    m = URN.search(t) or SLUG_ID.search(t)
    if m:
        return f"{m.group(1)}:{m.group(2)}"
    m = re.search(r"activity[-:](\d{15,})", t)
    if m:
        return f"activity:{m.group(1)}"
    return None


def key_ms(key):
    """Milliseconds since 1970 from a post key's Snowflake-style ID, or None."""
    try:
        kind, ident = key.split(":", 1)
        return int(ident) >> 22 if kind in KINDS else None
    except (AttributeError, ValueError):
        return None


def unify_keys(keys, window_ms=120_000):
    """{share or ugcPost key: activity key} for keys naming the same post.

    The content export names a post by its share (or ugcPost) ID; the scraped
    rows and a post's own page use the activity ID. They're different numbers,
    but both are Snowflake-style and made at the moment the post was
    published, so their timestamps match to within seconds. A share key is
    tied to the activity key nearest in time, if within window_ms."""
    acts = sorted((key_ms(k), k) for k in set(keys) if k and k.startswith("activity:") and key_ms(k) is not None)
    out = {}
    for k in set(keys):
        ms = key_ms(k) if k else None
        if ms is None or k.startswith("activity:") or not acts:
            continue
        diff, best = min((abs(a - ms), ak) for a, ak in acts)
        if diff <= window_ms:
            out[k] = best
    return out


def canonical_url(key, fallback=""):
    """The feed URL for an activity key. A share or ugcPost key keeps the URL
    it came with (the /posts/ link from the export), since that's the one
    LinkedIn gave."""
    if key and ":" in key:
        kind, ident = key.split(":", 1)
        if kind == "activity" or not fallback:
            return f"https://www.linkedin.com/feed/update/urn:li:{kind}:{ident}/"
    return fallback


def slug_title(url):
    """A readable title from a /posts/ URL's slug ("I built a tool that…"),
    or None. The slug is the start of the post's text, cut by LinkedIn."""
    m = re.search(r"/posts/[^_/]+_([A-Za-z0-9-]+?)-(?:activity|share|ugcPost)-\d{15,}", str(url or ""))
    if not m:
        return None
    words = m.group(1).replace("-", " ").strip()
    return (words[:1].upper() + words[1:] + "…") if words else None


def _all_text(sheets):
    for rows in sheets.values():
        for r in rows:
            for c in r:
                if isinstance(c, str) and c.strip():
                    yield c


# ---------- parsing an export ----------

POST_LABELS = {
    "impressions": "impressions",
    "members reached": "reached",
    "reactions": "reactions",
    "comments": "comments",
    "reposts": "reposts",
    "saves": "saves",
    "sends on linkedin": "sends",
    "social engagements": "engagements",
    "engagements": "engagements",
    "post url": "url",
    "post link": "url",
    "post date": "published",
    "post publish date": "published",
    "post publish time": None,
    "published": "published",
    "profile viewers from this post": "profileViews",
    "followers gained from this post": "followersGained",
}


def _tables(sheets):
    """Per-post rows from "Post URL" tables, and a {date: impressions} series
    from "Date" + "Impressions" tables, wherever they sit."""
    posts, daily = {}, {}
    for rows in sheets.values():
        for ri, row in enumerate(rows):
            labels = [_norm(c) for c in row]
            # Post tables: one "Post URL" column, then a date and one metric.
            for ci, lab in enumerate(labels):
                if lab not in ("post url", "post link"):
                    continue
                pub_col = metric_col = metric = None
                for cj in range(ci + 1, min(ci + 5, len(labels))):
                    l2 = labels[cj]
                    if not l2:
                        break
                    if "publish" in l2 or l2 in ("post date", "date"):
                        pub_col = cj
                    elif l2 in ("impressions", "engagements"):
                        metric_col, metric = cj, l2
                if metric is None:
                    continue
                for row2 in rows[ri + 1:]:
                    url = row2[ci] if ci < len(row2) else None
                    if not isinstance(url, str) or not url.strip():
                        break
                    if "linkedin.com" not in url and "urn:li:" not in url:
                        continue
                    key = post_key(url) or url.strip()
                    p = posts.setdefault(key, {"key": key, "url": url.strip()})
                    if pub_col is not None and pub_col < len(row2):
                        p["published"] = p.get("published") or to_date(row2[pub_col])
                    val = to_int(row2[metric_col]) if metric_col < len(row2) else None
                    if val is not None:
                        p[metric] = val
            # Daily series: a "Date" column and an "Impressions" column, no URL column.
            if "date" in labels and "impressions" in labels and not any(
                    l in ("post url", "post link") for l in labels):
                dc, ic = labels.index("date"), labels.index("impressions")
                for row2 in rows[ri + 1:]:
                    d = to_date(row2[dc]) if dc < len(row2) else None
                    if d is None:
                        if not any(c not in (None, "") for c in row2):
                            break
                        continue
                    v = to_int(row2[ic]) if ic < len(row2) else None
                    if v is not None:
                        daily[d] = v
    return posts, daily


def _pairs(sheets):
    """Label -> value from label/value layouts (value to the right, or below)."""
    found = {}
    for rows in sheets.values():
        for ri, row in enumerate(rows):
            for ci, c in enumerate(row):
                lab = _norm(c).rstrip(":")
                if lab not in POST_LABELS or POST_LABELS[lab] is None:
                    continue
                field = POST_LABELS[lab]
                if field in found:
                    continue
                # the value sits to the right, or below when the cell to the
                # right is another label (a header row over a value row)
                cands = [next((x for x in row[ci + 1:] if x not in (None, "")), None)]
                if ri + 1 < len(rows) and ci < len(rows[ri + 1]):
                    cands.append(rows[ri + 1][ci])
                for val in cands:
                    if val in (None, "") or _norm(val).rstrip(":") in POST_LABELS:
                        continue
                    if field == "url":
                        if isinstance(val, str) and ("linkedin.com" in val or "urn:li:" in val):
                            found[field] = val.strip()
                    elif field == "published":
                        d = to_date(val)
                        if d:
                            found[field] = d
                    else:
                        n = to_int(val)
                        if n is not None:
                            found[field] = n
                    if field in found:
                        break
    return found


def _range(name, sheets, daily):
    m = re.findall(r"(\d{4}-\d{2}-\d{2})", name)
    if len(m) >= 2:
        a, b = to_date(m[0]), to_date(m[1])
        if a and b:
            return min(a, b), max(a, b)
    pat = re.compile(r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})\s*[-–—]\s*(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})")
    for t in _all_text(sheets):
        mm = pat.search(t)
        if mm:
            a, b = to_date(mm.group(1)), to_date(mm.group(2))
            if a and b:
                return min(a, b), max(a, b)
    if daily:
        return min(daily), max(daily)
    return None, None


def parse_export(path, downloaded=None):
    """What one export file holds. downloaded: the local date it was
    downloaded (for a post export, the day its numbers are from)."""
    path = Path(path)
    sheets = read_any(path)
    text = " ".join(_all_text(sheets))
    has_link = "linkedin.com" in text or "urn:li:" in text
    sheet_names = {_norm(n) for n in sheets}
    content_sheets = len(sheet_names & {"discovery", "engagement", "top posts", "followers", "demographics"}) >= 2
    posts, daily = _tables(sheets)
    pairs = _pairs(sheets)
    if daily and not posts and "url" in pairs:
        daily = {}            # one post's own day-by-day chart: not the account's total
    if daily and not posts and not (has_link or content_sheets):
        daily = {}            # a "Date / Impressions" table from something else
    if posts or daily:
        start, end = _range(path.name, sheets, daily)
        end = end or downloaded
        out_posts, partial = [], 0
        for p in posts.values():
            pub = p.get("published")
            if pub and start and pub < start:
                partial += 1
                continue
            out_posts.append({"key": p["key"], "url": p["url"], "published": pub,
                              "impressions": p.get("impressions"), "engagements": p.get("engagements"),
                              "comments": None})
        return {"kind": "content", "file": path.name, "captured": end, "rangeStart": start,
                "daily": {d.isoformat(): v for d, v in sorted(daily.items())},
                "posts": out_posts, "partial": partial}
    if "impressions" in pairs and ("url" in pairs or "reached" in pairs):
        key = post_key(pairs.get("url")) or post_key(path.name)
        if not key:
            m = LONG_ID.search(path.name)
            key = f"activity:{m.group(1)}" if m else f"file:{path.stem}"
        return {"kind": "post", "file": path.name, "captured": downloaded, "rangeStart": None,
                "daily": {}, "partial": 0,
                "posts": [{"key": key, "url": pairs.get("url") or canonical_url(key),
                           "published": pairs.get("published"), "impressions": pairs["impressions"],
                           "engagements": pairs.get("engagements"), "comments": pairs.get("comments"),
                           "reactions": pairs.get("reactions")}]}
    raise NotAnExport("no post table, daily impressions or post impressions found")


# ---------- the stored exports ----------

def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _local_date(ts):
    return dt.datetime.fromtimestamp(ts, TZ).date()


def read_manifest(d):
    try:
        return json.loads((Path(d) / MANIFEST).read_text())
    except (OSError, ValueError):
        return {}


def load_exports(d=DEFAULT_DIR):
    """Every readable export in the folder, oldest data first, plus files
    that didn't read ([(name, reason)])."""
    d = Path(d)
    man = read_manifest(d)
    out, bad = [], []
    if not d.is_dir():
        return out, bad
    for p in sorted(d.iterdir()):
        if p.suffix.lower() not in EXTS or not p.is_file():
            continue
        info = man.get(p.name) or {}
        downloaded = to_date(info.get("downloaded")) or _local_date(p.stat().st_mtime)
        try:
            e = parse_export(p, downloaded)
        except (NotAnExport, ET.ParseError, OSError, KeyError, ValueError) as err:
            bad.append((p.name, str(err)))
            continue
        e["downloaded"] = downloaded
        out.append(e)
    out.sort(key=lambda e: (e["captured"] or dt.date.min, e["file"]))
    return out, bad


def newest_date(exports):
    ds = [e["captured"] for e in exports if e.get("captured")]
    return max(ds) if ds else None


# ---------- import from Downloads ----------

def _candidates(downloads, now):
    try:
        entries = list(Path(downloads).iterdir())
    except OSError:
        return []
    out = []
    for p in entries:
        try:
            if not p.is_file() or p.is_symlink() or p.suffix.lower() not in EXTS:
                continue
            st = p.stat()
        except OSError:
            continue
        if st.st_size > MAX_BYTES:
            continue
        recent = now - st.st_mtime <= RECENT_DAYS * 86400
        if NAME_HINT.search(p.name) or recent:
            out.append(p)
    return sorted(out)


def import_downloads(downloads=DEFAULT_DOWNLOADS, d=DEFAULT_DIR, now=None):
    """Move LinkedIn exports from downloads into d. Returns a list of lines."""
    import time
    now = time.time() if now is None else now
    d = Path(d)
    man = read_manifest(d)
    known = {v.get("sha256"): k for k, v in man.items() if v.get("sha256")}
    log = []
    for p in _candidates(downloads, now):
        downloaded = _local_date(p.stat().st_mtime)
        try:
            parse_export(p, downloaded)
        except (NotAnExport, ET.ParseError, OSError, KeyError, ValueError):
            continue          # not a LinkedIn export: leave it alone
        sha = _sha(p)
        if sha in known and (d / known[sha]).exists():
            p.unlink()
            log.append(f"linkedin: {p.name} is a copy of {known[sha]}, removed from Downloads")
            continue
        d.mkdir(parents=True, exist_ok=True)
        dest = d / p.name
        n = 2
        while dest.exists():
            dest = d / f"{p.stem}-{n}{p.suffix}"
            n += 1
        shutil.move(str(p), str(dest))
        man[dest.name] = {"downloaded": downloaded.isoformat(), "sha256": sha,
                          "imported": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        known[sha] = dest.name
        log.append(f"linkedin: imported {p.name} -> {dest}")
    if log:
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / (MANIFEST + ".tmp")
        tmp.write_text(json.dumps(man, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, d / MANIFEST)
    return log


# ---------- staleness ----------

def alert(title, msg):
    """The stats-scraper alert: one failures.log line and a critical notification."""
    try:
        FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FAILURES_LOG.open("a") as f:
            f.write(f"[{dt.datetime.now().astimezone().isoformat(timespec='seconds')}] linkedin export STALE: {msg}\n")
    except OSError as e:
        print(f"linkedin: couldn't write {FAILURES_LOG}: {e}", file=sys.stderr)
    try:
        subprocess.run(["notify-send", "-u", "critical", title, msg], timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def update_status(d=DEFAULT_DIR, today=None, exports=None):
    d = Path(d)
    today = today or dt.datetime.now(TZ).date()
    if exports is None:
        exports, _ = load_exports(d)
    newest = newest_date(exports)
    try:
        prev = json.loads((d / STATUS).read_text())
    except (OSError, ValueError):
        prev = {}
    if newest is None:
        state = "none"
    elif (today - newest).days > STALE_DAYS:
        state = "stale"
    else:
        state = "ok"
    since = None
    if state == "stale":
        since = prev.get("since") if prev.get("state") == "stale" else None
        since = since or today.isoformat()
        if prev.get("state") == "ok":
            alert("LinkedIn numbers are getting old",
                  f"newest LinkedIn export is from {newest} ({(today - newest).days} days ago): "
                  "export again from LinkedIn's creator analytics page")
    status = {"state": state, "newest": newest.isoformat() if newest else None,
              "at": today.isoformat(), "since": since}
    if d.is_dir():
        tmp = d / (STATUS + ".tmp")
        tmp.write_text(json.dumps(status) + "\n")
        os.replace(tmp, d / STATUS)
    return status


# ---------- for the dashboard ----------

def snapshot_rows(exports, titles=None, alias=None):
    """Rows in stats-log.csv's shape (Platform, Title, Date, Views, Comments,
    URL, Captured At) plus Engagements and Source, one per post per export day.
    A post export beats a content export for the same post and day (its
    number is to date, not within a range)."""
    titles, alias = titles or {}, alias or {}
    best = {}
    for e in exports:
        cap = e.get("captured")
        if not cap:
            continue
        for p in e["posts"]:
            if p.get("impressions") is None:
                continue
            key = alias.get(p["key"], p["key"])
            k = (key, cap)
            rank = 1 if e["kind"] == "post" else 0
            old = best.get(k)
            if old and (old[0], int(old[1]["Views"])) >= (rank, p["impressions"]):
                continue
            pub = p.get("published")
            if pub is None and key_ms(key) is not None:
                try:  # LinkedIn IDs are Snowflake-style: the top bits are ms since 1970
                    pub = dt.datetime.fromtimestamp(key_ms(key) / 1000, TZ).date()
                except (ValueError, OverflowError, OSError):
                    pub = None
            title = (titles.get(key) or titles.get(p["key"]) or slug_title(p.get("url"))
                     or (f"Post of {pub.isoformat()}" if pub else "LinkedIn post"))
            best[k] = (rank, {"Platform": "LinkedIn", "Title": title,
                              "Date": pub.isoformat() if pub else "",
                              "Views": str(p["impressions"]),
                              "Comments": "" if p.get("comments") is None else str(p["comments"]),
                              "Engagements": "" if p.get("engagements") is None else str(p["engagements"]),
                              "URL": canonical_url(key, p.get("url", "") if key == p["key"] else ""),
                              "Captured At": cap.isoformat(), "Source": e["kind"]})
    return [r for _, r in sorted(best.values(), key=lambda x: (x[1]["Captured At"], x[1]["URL"]))]


def daily_impressions(exports):
    """{date_str: impressions} across content exports; a later export wins a day."""
    out = {}
    for e in exports:                     # oldest first, so newer overwrite
        out.update(e.get("daily") or {})
    return out


def daily_coverage(exports):
    """(start, end) of the unbroken stretch of content-export ranges that ends
    at the newest day with daily numbers, or None."""
    spans = []
    for e in exports:
        days = sorted(e.get("daily") or {})
        if not days:
            continue
        a = e.get("rangeStart") or to_date(days[0])
        b = e.get("captured") or to_date(days[-1])
        b = min(b, to_date(days[-1])) if b else to_date(days[-1])
        if a and b and a <= b:
            spans.append((a, b))
    if not spans:
        return None
    spans.sort(key=lambda x: x[1])
    start, end = spans[-1]
    changed = True
    while changed:
        changed = False
        for a, b in spans:
            if a < start and b >= start - dt.timedelta(days=1):
                start, changed = a, True
    return start, end


# ---------- CLI ----------

def _print_export(e):
    print(f"{e['file']}: {e['kind']} export, numbers as of {e['captured']}"
          + (f", range from {e['rangeStart']}" if e.get("rangeStart") else ""))
    if e["daily"]:
        ks = sorted(e["daily"])
        print(f"  daily impressions: {len(ks)} days, {ks[0]} to {ks[-1]}, total {sum(e['daily'].values())}")
    for p in e["posts"]:
        print(f"  {p['key']}  published {p.get('published')}  impressions {p.get('impressions')}"
              f"  engagements {p.get('engagements')}  comments {p.get('comments')}")
    if e.get("partial"):
        print(f"  {e['partial']} post(s) published before the range: left out (their number isn't to date)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("import")
    a.add_argument("--downloads", type=Path, default=DEFAULT_DOWNLOADS)
    a.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    s = sub.add_parser("status")
    s.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    i = sub.add_parser("inspect")
    i.add_argument("file", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "inspect":
        try:
            _print_export(parse_export(args.file, _local_date(args.file.stat().st_mtime)))
        except (NotAnExport, ET.ParseError, OSError) as e:
            print(f"{args.file.name}: doesn't read as a LinkedIn export: {e}")
            return 1
        return 0
    if args.cmd == "import":
        for line in import_downloads(args.downloads, args.dir):
            print(line)
    exports, bad = load_exports(args.dir)
    for name, why in bad:
        print(f"linkedin: {name} in {args.dir} doesn't read: {why}")
    st = update_status(args.dir, exports=exports)
    if st["state"] == "none":
        print("linkedin: no exports yet")
    else:
        print(f"linkedin: newest export {st['newest']} ({st['state']}), {len(exports)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

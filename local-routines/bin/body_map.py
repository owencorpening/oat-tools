#!/usr/bin/env python3
"""The map: one local page listing every markdown file I've written, in every repo of mine under ~/dev.

Plain code: no AI, no network. It reads each repo as it is on disk, so a clone that hasn't been pulled
shows its older files. Private repos are on the page too, so the page is local only: never publish it.

Reads   ~/dev/*                          clones whose origin belongs to OWNER: tracked .md files, and new
                                         ones git doesn't ignore
        oat-content/site/series.json     the series names
        oat-standards/product-inventory.md, and each repo's brand/banner/ or docs/competitors.md:
                                         which repos are products
Writes  ~/oat-data/map/index.html        served at http://127.0.0.1:8790/map/
        ~/oat-data/map/map.json          the same rows, and the files with no title or no summary"""
import base64
import html
import json
import os
import re
import subprocess
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

OWNER = "owencorpening"
DEV = Path(os.environ.get("OAT_DEV") or Path.home() / "dev")
OUT = Path(os.environ.get("OAT_MAP") or Path.home() / "oat-data/map")
CONTENT, STANDARDS = "oat-content", "oat-standards"
BADGE = "oat-assets/brand/oat-cornerstone/exports/oat-badge-square-400.png"
SUMMARY_MAX = 140
# Folders that hold other people's or generated files, in any repo.
SKIP_DIRS = {"node_modules", ".venv", "venv", "vendor", "vendored", "third_party", "site-packages", "generated",
             "dist", "build", ".agents"}
LICENSE = re.compile(r"(licen[cs]e|copying)([-_.].*)?\.md$", re.I)
SECTIONS = ["Series", "Products", "Standards", "Other"]
KINDS = {"published": "Published article", "draft": "Draft or stub", "product": "Product doc", "sop": "SOP",
         "readme": "README", "other": "Other"}
# Article folders in oat-content, by series id. A folder that isn't here is a group of its own.
FOLDERS = {"water-series": "water", "cng": "cng", "family-history": "family", "standalone": "vectors",
           "taking-inventory-2026": "vectors"}
LABEL = re.compile(r"\*\*[^*]{1,30}(:\*\*|\*\*:)\s*")
# Lines that open many pieces and say nothing about this one.
STOCK = re.compile(r"exploring the hidden logic|(owen's applied thinking\W+)?it's not activism|new to this series\?|live: |article stub\b|"
                   r"[a-z]+_[a-z]+: ", re.I)
PUB_TAG = re.compile(r"pub/([a-z0-9-]+)/([a-z0-9-]+)/\d{4}-\d{2}-\d{2}(\.\d+)?$")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, errors="replace",
                          check=True).stdout


# ---------- which repos and files ----------
def find_repos(dev):
    """[(folder, GitHub name)] for my clones: no links, worktrees or other owners, and one clone per repo
    (the one in the folder named after it, if any)."""
    best = {}
    for d in sorted(p for p in dev.iterdir() if (p / ".git").is_dir() and not p.is_symlink()):
        try:
            url = git(d, "remote", "get-url", "origin").strip()
        except subprocess.CalledProcessError:
            continue
        m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(\.git)?/?$", url)
        if not m or m[1].lower() != OWNER:
            continue
        name = m[2]
        if name not in best or d.name == name:
            best[name] = d
    return [(d, name) for name, d in best.items()]


def wanted(path):
    *folders, name = path.split("/")
    return name.lower().endswith(".md") and not LICENSE.match(name) and not SKIP_DIRS & {f.lower() for f in folders}


def last_changed(repo):
    """{path: YYYY-MM-DD}: the day of the newest commit that touched each file."""
    dates, day = {}, ""
    for part in git(repo, "log", "--format=%x01%ad", "--date=short", "--name-only", "--no-renames", "-z").split("\0"):
        part = part.strip("\n")
        if part.startswith("\x01"):
            day, _, part = part[1:].partition("\n")
            part = part.strip("\n")
        if part:
            dates.setdefault(part, day)
    return dates


def on_github(repo):
    """(default branch, the files it had at the last fetch)."""
    for ref in ("origin/HEAD", "origin/main", "origin/master"):
        try:
            branch = git(repo, "rev-parse", "--abbrev-ref", ref).strip().removeprefix("origin/")
            return branch, set(git(repo, "ls-tree", "-r", "-z", "--name-only", f"origin/{branch}").split("\0"))
        except subprocess.CalledProcessError:
            continue
    return "main", set()


# ---------- what a file says ----------
def front_matter(text):
    """(flat key: value front matter, the rest), as the site's frontMatter.js reads it."""
    lines = text.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
    if lines[0].strip() != "---":
        return {}, "\n".join(lines)
    end = next((i for i, l in enumerate(lines[1:], 1) if l.strip() == "---"), None)
    if end is None:
        return {}, "\n".join(lines)
    data = {}
    for l in lines[1:end]:
        m = re.match(r"([A-Za-z_][\w-]*):\s*(.*)$", l)
        if m:
            v = m[2].strip()
            data[m[1].lower()] = v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else v
    return data, "\n".join(lines[end + 1:])


def clean(s):
    """Markdown or HTML as plain text."""
    s = re.sub(r"!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])", " ", s)
    s = re.sub(r"\[([^\]]*)\](\([^)]*\)|\[[^\]]*\])", r"\1", s)
    s = re.sub(r"</?[a-zA-Z][^>]*>", " ", s)
    s = re.sub(r"\*+|`+|~~|(?<!\w)_+|_+(?!\w)", "", s)
    s = re.sub(r"\\([\\`*_{}\[\]()#+.!$|>~-])", r"\1", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def readable(body):
    """The body without comments, code blocks and figures: what a reader would read."""
    body = re.sub(r"\A\s*```(markdown|md)[ \t]*\n(.*?)(\n```\s*)?\Z", r"\2", body, flags=re.S)  # a whole file pasted as code
    body = re.sub(r"<!--.*?(-->|\Z)", "", body, flags=re.S)
    body = re.sub(r"^ {0,3}(```+|~~~+).*?(^ {0,3}\1[`~]*[ \t]*$|\Z)", "", body, flags=re.S | re.M)
    return re.sub(r"<(figure|picture|style|script)\b.*?</\1>", "", body, flags=re.S | re.I)


def heading(body):
    m = re.search(r"^ {0,3}#[ \t]+(.+?)[ \t]*#*[ \t]*$|^([^\s#>|*-].*)\n=+[ \t]*$|<h1\b[^>]*>(.*?)</h1>", body, re.M | re.S | re.I)
    return clean((m[1] or m[2] or m[3]).split("\n")[0] if not m[3] else m[3]) if m else ""


def first_sentence(text):
    for m in re.finditer(r"[.!?][\"'”’)]*\s+(?=[\"'“‘(]?[A-Z0-9])", text):
        said = text[:m.end()].strip()
        if len(said) >= 25 and not re.search(r"(\b(Dr|Mr|Mrs|Ms|St|vs|No|Inc|Jr|Sr|etc)|\b[A-Z]|e\.g|i\.e)\.$", said):
            return said
    return text


def trim(text):
    return text if len(text) <= SUMMARY_MAX else text[:SUMMARY_MAX].rsplit(" ", 1)[0].rstrip(" ,;:—-") + "…"


def summarize(body, title=""):
    """The first plain sentence. Paragraphs first; then quotes; then list items; a stock line only if that's all."""
    found = {"text": "", "quote": "", "list": "", "stock": ""}
    for block in re.split(r"\n\s*\n", body):
        lines, kind = [], "text"
        for l in block.split("\n"):
            s = l.strip()
            if re.match(r"#{1,6}(\s|$)|[-=*_ ]{3,}$|\||:?-+:?\||\[[^\]]+\]:\s", s) or re.match(r"!?\[?!\[[^\]]*\]", s) \
                    or re.match(r"(\*\*)?\[?(TODO|IMAGE)\b", s, re.I) or re.match(r"\*\*[^*]{1,40}:?\*\*:?\s*\S{0,60}$", s) \
                    or LABEL.match(s) and len(s) < 100:
                if lines:
                    break
                continue
            if not lines:
                label = LABEL.match(s)  # "**Core idea:** ...": better than a list item, not as good as a paragraph
                s = s[label.end():] if label else s
                kind = "quote" if label or s.startswith(">") else "list" if re.match(r"([-*+]|\d+[.)])\s", s) else "text"
            elif kind == "list" and re.match(r"([-*+]|\d+[.)])\s", s):
                break
            lines.append(re.sub(r"^(>\s?)+|^([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?", "", s))
        said = clean(" ".join(lines))
        if STOCK.match(said.replace("’", "'")):
            kind = "stock"
        if len(re.findall(r"[^\W\d_]{2,}", re.sub(r"https?://\S+", "", said))) >= 4 and said.lower() != title.lower() and not found[kind]:
            found[kind] = said
            if kind == "text":
                break
    return trim(first_sentence(found["text"] or found["quote"] or found["list"] or found["stock"]))


# ---------- where it belongs ----------
def series_id(value):
    """As the site counts it: no series, or the old name "standalone", is vectors."""
    return "vectors" if value in ("", "standalone") else value


def products(repos, dev):
    """The GitHub names of the product repos."""
    try:
        text = (dev / STANDARDS / "product-inventory.md").read_text(encoding="utf-8")
    except OSError:
        text = ""
    listed = set()
    for row in re.findall(r"^\|([^|]+)\|", text.split("\n## Not products")[0], re.M):
        listed |= set(re.findall(rf"github\.com/{OWNER}/([\w.-]+)", row)) | set(re.findall(r"`([\w.-]+)`", row))
    return {name for d, name in repos if name not in (CONTENT, STANDARDS)
            and (name in listed or (d / "brand/banner").is_dir() or (d / "docs/competitors.md").is_file()
                 or (d / "docs/Product_Specification.md").is_file())}


def is_stub(path):
    return bool(re.search(r"(^|[-_/])(stub|draft)s?([-_/.]|\d|$)", path, re.I))


def place(name, path, data, series, tags, product_names):
    """(section, group, kind) for one file."""
    parts = path.split("/")
    file, top = parts[-1].lower(), parts[0].lower()
    for_tools = file in ("agents.md", "claude.md", "skill.md", "gemini.md") or "fixtures" in parts
    kind = "readme" if re.match(r"readme\b", file) else "sop" if not for_tools and (
        "sops" in parts or len(parts) == 1 and file.startswith("sop-")) else ""
    if name == STANDARDS:
        if top == "queue" and len(parts) > 2:
            return "Other", f"{name}: queue jobs", "other"
        return "Standards", name, kind or "other"
    if name in product_names:
        return "Products", product_names[name], kind or ("other" if for_tools else "draft" if "drafts" in parts else "product")
    if name != CONTENT or top not in ("drafts", "published", "linkedin-published") or (len(parts) > 2 and parts[1] in ("research", "_as-published")):
        return "Other", name, kind or ("draft" if is_stub(path) and not for_tools and name != CONTENT else "other")

    # An article, or something that goes with one.
    sid = series_id(data.get("series", ""))
    tagged = (sid, data.get("slug")) in tags and data.get("text_status") == "published"
    folder = parts[1] if len(parts) > 2 and top != "linkedin-published" else ""
    if "series" in data and sid in series or tagged:
        group = series.get(sid, sid)
    elif folder:
        fid = FOLDERS.get(folder.lower())
        group = series.get(fid, fid) if fid else folder
    elif top == "linkedin-published":
        group = series.get(sid, sid)
    else:  # loose in drafts/ or published/: by its name
        group = next((n for i, n in series.items() if file.startswith(i)), "Loose pieces")
    deck = data.get("marp", "").lower() == "true" or file.startswith("header-")
    if kind or for_tools or deck:
        return "Series", group, kind or "other"
    return "Series", group, "published" if tagged else "draft" if top == "drafts" else "other"


# ---------- put together ----------
def scan_repo(repo, name, series, tags, product_names):
    tracked = [p for p in git(repo, "ls-files", "-z").split("\0") if wanted(p)]
    new = [p for p in git(repo, "ls-files", "-z", "--others", "--exclude-standard").split("\0") if wanted(p)]
    if not tracked and not new:
        return []
    dates, (branch, online) = last_changed(repo) if tracked else {}, on_github(repo)
    rows = []
    for path in dict.fromkeys(tracked + new):
        f = repo / path
        if f.is_symlink() or not f.is_file():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        data, body = front_matter(text)
        body = readable(body)
        title = clean(data.get("title", "")) or heading(body)
        said = next((clean(data[k]) for k in ("description", "subtitle") if clean(data.get(k, ""))), "")
        section, group, kind = place(name, path, data, series, tags, product_names)
        rows.append({
            "title": title or f.stem, "titled": bool(title), "summary": trim(said) if said else summarize(body, title),
            "section": section, "group": group, "kind": kind, "repo": name, "path": path, "local": str(f),
            "changed": dates.get(path) or datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d"),
            "words": len(re.findall(r"\w[\w'’.,-]*", clean(body))),
            "url": f"https://github.com/{OWNER}/{name}/blob/{branch}/{urllib.parse.quote(path)}" if path in online else ""})
    return rows


def scan(dev):
    repos = find_repos(dev)
    where = {name: d for d, name in repos}
    series, tags = {"vectors": "Vectors"}, set()
    if CONTENT in where:
        try:
            series = {s["id"]: s["name"] for s in json.loads((where[CONTENT] / "site/series.json").read_text(encoding="utf-8"))} | series
        except FileNotFoundError:
            pass
        tags = {(series_id(m[1]), m[2]) for m in map(PUB_TAG.match, git(where[CONTENT], "tag", "--list", "pub/*").split()) if m}
    names = {}
    for name in products(repos, dev):
        readme = next((p for p in where[name].glob("*.md") if p.name.lower() == "readme.md"), None)
        said = heading(readable(front_matter(readme.read_text(encoding="utf-8", errors="replace"))[1])) if readme else ""
        names[name] = re.sub(r"^\W+", "", said) or name  # no emoji in front
    twice = Counter(names.values())
    names = {k: f"{v} ({k})" if twice[v] > 1 else v for k, v in names.items()}
    with ThreadPoolExecutor(8) as pool:
        rows = [r for found in pool.map(lambda x: scan_repo(*x, series, tags, names), repos) for r in found]
    order = list(series.values())
    return grouped(rows, order), len(repos)


def grouped(rows, series_order=()):
    """[(section, [(group, rows newest first)])], every section in SECTIONS that has files."""
    groups = {}
    for r in sorted(sorted(rows, key=lambda r: (r["title"].lower(), r["local"])), key=lambda r: r["changed"], reverse=True):
        groups.setdefault((r["section"], r["group"]), []).append(r)
    rank = {n: i for i, n in enumerate(series_order)}
    keys = sorted(groups, key=lambda k: (rank.get(k[1], 99) if k[0] == "Series" else 0, k[1].lower()))
    return [(s, [(k[1], groups[k]) for k in keys if k[0] == s]) for s in SECTIONS if any(k[0] == s for k in keys)]


CSS = """:root{color-scheme:light dark;--bg:light-dark(#F4F1EA,#1E2226);--ink:light-dark(#1E2226,#F4F1EA);--sub:light-dark(#4A5056,#D9D6CF);--line:light-dark(#D9D6CF,#4A5056);--panel:light-dark(#FFFFFF,#282D32);--link:light-dark(#005F73,#94D2BD);--mark:light-dark(#7A5A07,#D9A93A)}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Inter,system-ui,sans-serif}
h1,h2,summary b{font-family:"Source Serif 4","Source Serif Pro",Georgia,serif;font-weight:600}
.mast{background:#1E2226;color:#F4F1EA;border-bottom:4px solid #B8860B}.mast>div,main,.tools>div{max-width:1040px;margin:0 auto;padding-left:16px;padding-right:16px}
.mast>div{padding-top:16px;padding-bottom:16px;display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center}.mast img{width:60px;height:60px}.mast h1{font-size:28px;line-height:1.2;margin:0}
.mast p{margin:2px 0 0;color:#D9D6CF;font-size:14px}.mast nav{margin-left:auto;display:flex;gap:16px}.mast a{color:#D9A93A}
.tools{position:sticky;top:0;z-index:1;background:var(--bg);border-bottom:1px solid var(--line)}.tools>div{padding-top:12px;padding-bottom:12px;display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center}
#q{flex:1 1 280px;min-width:0;font:inherit;padding:9px 12px;color:var(--ink);background:var(--panel);border:1px solid var(--sub);border-radius:4px}
.kinds{border:0;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px}.kinds label{cursor:pointer;white-space:nowrap}.kinds input{accent-color:#005F73;margin:0 5px 0 0}
#shown{flex-basis:100%;margin:0;color:var(--sub);font-size:14px}main{padding-top:8px;padding-bottom:48px}
.jump{display:grid;grid-template-columns:7em 1fr;gap:8px 12px;margin:16px 0;font-size:14px}.jump dt{font-weight:700}.jump dd{margin:0;display:flex;flex-wrap:wrap;gap:4px 16px}
a{color:var(--link)}h2{font-size:26px;margin:36px 0 8px;padding-bottom:4px;border-bottom:2px solid #B8860B}.n{color:var(--sub);font:400 14px Inter,system-ui,sans-serif;margin-left:6px}
details{scroll-margin-top:var(--top,150px)}summary{cursor:pointer;padding:10px 0;font-size:20px}ol{list-style:none;margin:0 0 16px;padding:0}li{border-top:1px solid var(--line);padding:10px 0}
.t{font-weight:700;overflow-wrap:anywhere}.k{color:var(--mark);font-size:13px;font-weight:700;margin-left:8px;white-space:nowrap}li p{margin:2px 0}.m{color:var(--sub);font-size:13px;overflow-wrap:anywhere}
code{font:13px "DejaVu Sans Mono",monospace;user-select:all}:focus-visible{outline:3px solid var(--mark);outline-offset:2px}
@media(max-width:600px){.mast nav{margin-left:0}.tools{position:static}.jump{grid-template-columns:1fr;gap:2px}.jump dd{margin-bottom:8px}}"""

JS = """'use strict';
const q = document.querySelector('#q'), boxes = [...document.querySelectorAll('.kinds input')], out = document.querySelector('#shown');
const groups = [...document.querySelectorAll('details')].map(d => ({d, n: d.querySelector('.n'), link: document.querySelector('.jump a[href="#' + d.id + '"]'), open: d.open,
  rows: [...d.querySelectorAll('li')].map(li => ({li, kind: li.dataset.k, text: (d.dataset.g + ' ' + li.textContent).toLowerCase()}))}));
const total = groups.reduce((n, g) => n + g.rows.length, 0);
let was = false;
function filter() {
  const words = q.value.toLowerCase().split(/\\s+/).filter(Boolean), kinds = new Set(boxes.filter(b => b.checked).map(b => b.value));
  const on = words.length > 0 || kinds.size > 0;
  let all = 0;
  for (const g of groups) {
    if (on && !was) g.open = g.d.open;
    let n = 0;
    for (const r of g.rows) {
      const hit = (!kinds.size || kinds.has(r.kind)) && words.every(w => r.text.includes(w));
      r.li.hidden = !hit;
      n += hit;
    }
    g.n.textContent = on ? n + ' of ' + g.rows.length : g.rows.length;
    g.d.hidden = !n;
    g.link.parentElement.hidden = !n;
    if (on) g.d.open = n > 0; else if (was) g.d.open = g.open;
    all += n;
  }
  for (const s of document.querySelectorAll('section')) s.hidden = !s.querySelector('details:not([hidden])');
  for (const dd of document.querySelectorAll('.jump dd')) dd.hidden = dd.previousElementSibling.hidden = !dd.querySelector('span:not([hidden])');
  out.textContent = on ? (all ? all + ' of ' + total + ' files' : 'No files match. Try fewer words or another kind.') : total + ' files';
  was = on;
}
q.addEventListener('input', filter);
boxes.forEach(b => b.addEventListener('change', filter));
document.querySelector('.jump').addEventListener('click', e => { const a = e.target.closest('a'); if (a) document.querySelector(a.getAttribute('href')).open = true; });
const bar = document.querySelector('.tools'), room = () => document.documentElement.style.setProperty('--top', bar.offsetHeight + 8 + 'px');
addEventListener('resize', room); room();
filter();"""


def page(sections, now, badge=b""):
    e = html.escape
    home = str(Path.home())
    rows = [r for _, groups in sections for _, g in groups for r in g]
    kinds = Counter(r["kind"] for r in rows)

    def row(r):
        title = (f'<a class="t" href="{e(r["url"])}" target="_blank" rel="noopener">{e(r["title"])}</a>' if r["url"]
                 else f'<span class="t">{e(r["title"])}</span>')
        local = "~" + r["local"][len(home):] if r["local"].startswith(home + "/") else r["local"]
        day = datetime.strptime(r["changed"], "%Y-%m-%d")
        return (f'<li data-k="{r["kind"]}">{title}<span class="k">{KINDS[r["kind"]]}</span>'
                + (f'<p>{e(r["summary"])}</p>' if r["summary"] else "")
                + f'<div class="m">{e(r["repo"])} · {day:%b %-d, %Y} · {r["words"]:,} words{"" if r["url"] else " · not on GitHub yet"}<br>'
                f'<code>{e(local)}</code></div></li>')

    jump, body, i = "", "", 0
    for section, groups in sections:
        links = ""
        body += f"<section><h2>{section}</h2>"
        for name, g in groups:
            i += 1
            links += f'<span><a href="#g{i}">{e(name)}</a> {len(g)}</span>'
            body += (f'<details id="g{i}" data-g="{e(section + " " + name)}"{"" if name.endswith("queue jobs") else " open"}><summary><b>{e(name)}</b>'
                     f'<span class="n">{len(g)}</span></summary><ol>{"".join(map(row, g))}</ol></details>')
        body += "</section>"
        jump += f"<dt>{section}</dt><dd>{links}</dd>"
    img = f'<img src="data:image/png;base64,{base64.b64encode(badge).decode()}" alt="OAT badge">' if badge else ""
    checks = "".join(f'<label><input type="checkbox" value="{k}">{label} ({kinds[k]})</label>' for k, label in KINDS.items() if kinds[k])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Map: everything I've written</title><style>{CSS}</style></head><body>
<header class="mast"><div>{img}<div><h1>Everything I've written</h1><p>Owen's Applied Thinking · built {datetime.fromtimestamp(now):%A, %b %-d, %-I:%M %p} · local only</p></div>
<nav aria-label="Local pages"><a href="/">Dashboard</a><a href="/hn-desk/">HN desk</a></nav></div></header>
<div class="tools"><div><input id="q" type="search" placeholder="Title, summary, repo or path" aria-label="Search the map" autocomplete="off" autofocus>
<fieldset class="kinds" aria-label="Kind">{checks}</fieldset><p id="shown" role="status">{len(rows)} files</p></div></div>
<main><dl class="jump">{jump}</dl>{body}</main><script>{JS}</script></body></html>
"""


def main():
    now = time.time()
    sections, repos = scan(DEV)
    rows = [r for _, groups in sections for _, g in groups for r in g]
    if not rows:
        raise SystemExit(f"no markdown files found in {OWNER}'s repos under {DEV}; the last page was kept")
    no_title, no_summary = [r["local"] for r in rows if not r["titled"]], [r["local"] for r in rows if not r["summary"]]
    try:
        badge = (DEV / BADGE).read_bytes()
    except OSError:
        badge = b""
    OUT.mkdir(parents=True, exist_ok=True)
    data = {"updated": int(now), "no_title": no_title, "no_summary": no_summary, "files": rows}
    for name, text in (("map.json", json.dumps(data, ensure_ascii=False, indent=1)), ("index.html", page(sections, now, badge))):
        tmp = OUT / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(OUT / name)
    for section, groups in sections:
        print(f"{section}: {sum(len(g) for _, g in groups)} (" + ", ".join(f"{n} {len(g)}" for n, g in groups) + ")")
    print("; ".join(f"{KINDS[k]} {n}" for k, n in Counter(r["kind"] for r in rows).most_common()))
    print(f"{len(rows)} files in {repos} repos; {len(no_title)} with no title, {len(no_summary)} with no summary")


if __name__ == "__main__":
    main()

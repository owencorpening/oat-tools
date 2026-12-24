"""What I add to the HN desk: a note per thread, "I commented", and a karma log.

One file, ~/oat-data/hn-desk/mine.json:
  {"threads": {"<HN id>": {"title", "note", "commented": "YYYY-MM-DD"}}, "karma": [["YYYY-MM-DD", 123], ...]}
The dashboard server (stats-scraper/bin/dashboard-server.py) writes it when I use the page; hn_desk.py only
reads it, to leave commented threads out. Notes are never sent anywhere, the scoring prompt included."""
import json
import os
import re
import threading
from datetime import date

FILE = "mine.json"
NOTE_MAX, TITLE_MAX, KARMA_MAX = 10_000, 300, 10_000_000
_lock = threading.Lock()


def load(path):
    """The saved state; empty if there's no file yet. A damaged file raises
    ValueError, so nothing goes on to replace it with an empty one."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"threads": {}, "karma": []}
    except ValueError as e:
        raise ValueError(f"{path} is damaged: {e}") from None
    if not isinstance(d, dict) or not isinstance(d.get("threads"), dict) or not isinstance(d.get("karma"), list):
        raise ValueError(f"{path} is damaged: not the expected shape")
    return d


def commented(state):
    return {id for id, t in state["threads"].items() if t.get("commented")}


def noted(state):
    return {id for id, t in state["threads"].items() if t.get("note")}


def _thread(state, body):
    id = body.get("id")
    if not isinstance(id, str) or not re.fullmatch(r"[0-9]{1,12}", id):
        raise TypeError("id must be a Hacker News item number")
    t = state["threads"].setdefault(id, {})
    if isinstance(body.get("title"), str) and body["title"].strip():
        t["title"] = body["title"].strip()[:TITLE_MAX]
    return id, t


def _note(state, body, today):
    note = body.get("note")
    if not isinstance(note, str) or len(note) > NOTE_MAX:
        raise TypeError(f"note must be text of at most {NOTE_MAX} characters")
    _, t = _thread(state, body)
    t["note"] = note if note.strip() else ""


def _commented(state, body, today):
    if not isinstance(body.get("commented"), bool):
        raise TypeError("commented must be true or false")
    _, t = _thread(state, body)
    t["commented"] = (t.get("commented") or today) if body["commented"] else ""


def _karma(state, body, today):
    n = body.get("karma")
    if isinstance(n, bool) or not isinstance(n, int) or abs(n) > KARMA_MAX:
        raise TypeError("karma must be a whole number")
    state["karma"] = sorted([k for k in state["karma"] if k[0] != today] + [[today, n]])   # one a day: the last wins


ACTIONS = {"note": _note, "commented": _commented, "karma": _karma}


def change(path, action, body, today=None):
    """Apply one change from the page and save. Returns the new state. TypeError: bad input."""
    if not isinstance(body, dict):
        raise TypeError("expected a JSON object")
    with _lock:
        state = load(path)
        ACTIONS[action](state, body, today or date.today().isoformat())
        state["threads"] = {id: t for id, t in state["threads"].items() if t.get("note") or t.get("commented")}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return state

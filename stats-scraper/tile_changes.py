"""What changed on the dashboard's summary tiles since I last looked.

Each summary tile tracks one running number (METRICS below). The build saves
the current values to tile-values.json; "Mark seen" on the page asks
dashboard-server.py to copy them to baseline.json with a timestamp. The next
build compares each tile with that baseline: the change, its direction, a
rate (per day when the baseline is over 24 h old, per hour otherwise),
whether that direction is good or bad for the tile, and how big the change
is relative to the baseline value (small, medium, large: the glow strength).

With no baseline yet, the comparison is with each value 24 hours ago, read
from the tiles' own history (CSV rows and daily series); a tile with no
history that far back shows no change.

Stdlib only. Tested by test_tile_changes.py.
"""
import json
import os
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
BASELINE = os.environ.get("OAT_BASELINE") or os.path.join(HOME, "oat-data/stats/baseline.json")
TILE_VALUES = os.environ.get("OAT_TILE_VALUES") or os.path.join(HOME, "oat-data/stats/tile-values.json")

# The number each tile tracks, its unit, and whether up is good or bad.
# Edit here: tile id -> (what it counts, unit, "good" or "bad" when it goes up).
# Units: count, cents (money in cents), usd (dollars, may be fractions of a cent).
METRICS = {
    "work":     ("open items (in progress and next)", "count", "good"),
    "money":    ("received, all time", "cents", "good"),
    "gt":       ("Ghost Tracker opens to date (not Apple fetches)", "count", "good"),
    "gtusers":  ("Ghost Tracker accounts", "count", "good"),
    "sources":  ("LinkedIn visitors, last 7 days (referrer + tagged links)", "count", "good"),
    "jobs":     ("PRs merged on jobs in flight", "count", "good"),
    "github":   ("GitHub unique visitors, daily counts added up, all days", "count", "good"),
    "linkedin": ("impressions to date", "count", "good"),
    "substack": ("views to date", "count", "good"),
    "site":     ("pageviews since the reset", "count", "good"),
    "kit":      ("confirmed subscribers", "count", "good"),
    "cws":      ("installs, all days", "count", "good"),
    "vscode":   ("downloads to date, both stores", "count", "good"),
    "fallacy":  ("Claude spend this month", "usd", "bad"),
}

# What a tile tracked before baselines recorded their metrics (Dec 22): a
# baseline with no "metrics" is read as measuring these. A tile whose metric
# has changed since the baseline shows as new, not as a jump between two
# different numbers.
LEGACY_METRICS = {"github": "repo page views, all days"}


def metric_names():
    """{tile: what it counts}, saved with the tile values and the baseline."""
    return {tile: m[0] for tile, m in METRICS.items()}


# Relative change (|change| / |baseline|) at or above which the glow is
# medium or large; below the first it's small. A change from 0 is large.
BUCKETS = ((0.25, "large"), (0.05, "medium"))


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(s):
    """An ISO time (Z or offset) as an aware datetime, or None."""
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def value_at(points, t):
    """The value of a running total at time t: the last point at or before t.
    points: [(aware datetime, value)], in any order. None if none is that old."""
    best = None
    for when, v in points:
        if when <= t and v is not None and (best is None or when >= best[0]):
            best = (when, v)
    return best[1] if best else None


def day_end(day, tz):
    """A daily figure for `day` (YYYY-MM-DD) is complete at the next local midnight."""
    d = datetime.fromisoformat(day).replace(tzinfo=tz)
    return d + timedelta(days=1)


def daily_points(per_day, total, tz):
    """Running-total points from per-day counts that end in `total` now:
    after day D the total was `total` minus every later day's count."""
    days = sorted(per_day)
    pts, later = [], 0
    for d in reversed(days):
        pts.append((day_end(d, tz), total - later))
        later += per_day[d] or 0
    return pts


def bucket(rel):
    for floor, name in BUCKETS:
        if rel >= floor:
            return name
    return "small"


def fmt_amount(unit, x, signed=True):
    """+12, -3, +$1.50 (cents), +$0.004 (usd)."""
    sign = ("+" if x > 0 else "-" if x < 0 else "") if signed else ("-" if x < 0 else "")
    a = abs(x)
    if unit == "cents":
        return f"{sign}${a / 100:,.2f}"
    if unit == "usd":
        return f"{sign}${a:,.3f}" if a < 1 else f"{sign}${a:,.2f}"
    if a == int(a):
        return f"{sign}{int(a):,}"
    return f"{sign}{a:,.1f}"


def fmt_rate(unit, r):
    if unit in ("cents", "usd"):
        return fmt_amount(unit, r)
    a = abs(r)
    s = f"{a:,.0f}" if a >= 10 else f"{a:.1f}"
    return ("+" if r > 0 else "-" if r < 0 else "") + s


def change(tile, now_value, base_value, base_at, now):
    """One tile's change since base_at. state: changed, same, new (no
    baseline value for this tile), none (no current value)."""
    label, unit, up = METRICS.get(tile, (tile, "count", "good"))
    out = {"metric": label, "unit": unit, "up": up}
    if now_value is None:
        return {**out, "state": "none"}
    if base_value is None:
        return {**out, "state": "new"}
    delta = now_value - base_value
    if abs(delta) < 1e-9:
        return {**out, "state": "same"}
    hours = max((now - base_at).total_seconds() / 3600, 1.0)   # under an hour reads as one hour
    per_day = hours > 24
    rate = delta / (hours / 24) if per_day else delta / hours
    rel = abs(delta) / abs(base_value) if base_value else float("inf")
    direction = "up" if delta > 0 else "down"
    return {**out, "state": "changed", "delta": round(delta, 6), "direction": direction,
            "good": (direction == "up") == (up == "good"),
            "rel": None if rel == float("inf") else round(rel, 4), "bucket": bucket(rel),
            "rate": round(rate, 6), "per": "day" if per_day else "hour",
            "deltaText": fmt_amount(unit, delta),
            "rateText": fmt_rate(unit, rate) + ("/day" if per_day else "/h")}


def compare(current, baseline, ago24, now):
    """All tiles' changes. current: {tile: value}; baseline: {"at", "values"}
    or None; ago24: {tile: value 24 h ago or None}, used when there's no
    baseline. Returns {"source": "mark"|"24h", "since": iso, "tiles": {...}}."""
    if baseline and parse_time(baseline.get("at")) and isinstance(baseline.get("values"), dict):
        since, values, source = parse_time(baseline["at"]), dict(baseline["values"]), "mark"
        then = baseline.get("metrics") if isinstance(baseline.get("metrics"), dict) else LEGACY_METRICS
        for tile, label in then.items():
            if tile in METRICS and METRICS[tile][0] != label:
                values.pop(tile, None)   # a different number then: nothing to compare with
    else:
        since, values, source = now - timedelta(hours=24), ago24 or {}, "24h"
    tiles = {}
    for tile, v in current.items():
        c = change(tile, v, values.get(tile), since, now)
        if c["state"] == "new" and source == "24h":
            c["state"] = "none"      # no history 24 h back: nothing to compare, not "new"
        tiles[tile] = c
    return {"source": source, "since": _iso(since), "tiles": tiles}


def read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json(path, data):
    """Write atomically (temp file, then rename), so a reader never sees half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def mark_seen(values_path=None, baseline_path=None, now=None):
    """Copy the last build's tile values to the baseline. Returns the baseline,
    or raises ValueError when there are no values to copy."""
    values_path, baseline_path = values_path or TILE_VALUES, baseline_path or BASELINE
    cur = read_json(values_path)
    if not cur or not isinstance(cur.get("values"), dict):
        raise ValueError(f"no tile values in {values_path} yet; rebuild the dashboard first")
    base = {"at": _iso(now or datetime.now(timezone.utc)), "valuesAt": cur.get("at"), "values": cur["values"]}
    if isinstance(cur.get("metrics"), dict):   # values from before Dec 22 carry none: LEGACY_METRICS applies
        base["metrics"] = cur["metrics"]
    write_json(baseline_path, base)
    return base

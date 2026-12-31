"""What the HN threads (hn_desk.py) and the news picks (news_desk.py) share: fetching, the one way
of asking Claude, and the fit rule both are scored by."""
import html
import json
import os
import re
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

MODEL = os.environ.get("OAT_HN_MODEL") or "haiku"
MAX_BYTES = 8_000_000
FIT = """0-100, how much this person's first-hand experience could add to this {what}. Score low for policy fights,
  flame wars and topics where they know no more than the {what} does."""


def fetch(url, tries=(5, 20, 60)):
    """The bytes at a URL; waits and retries, since a run can start before Wi-Fi is up."""
    for delay in (*tries, None):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "hn-desk/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read(MAX_BYTES)
        except (OSError, ValueError):
            if delay is None:
                raise
            time.sleep(delay)


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def parse_answer(text):
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError(f"no JSON in the answer: {text[:200]!r}")
    return json.loads(text[a:b + 1])


def ask_claude(prompt, system, cwd):
    """One call on the signed-in plan. An API key in the environment would bill per token, so it's dropped."""
    exe = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE")}
    r = subprocess.run([exe, "-p", "--model", MODEL, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                        "--no-session-persistence", "--output-format", "json", "--system-prompt", system],
                       input=prompt, capture_output=True, text=True, timeout=600, env=env, cwd=cwd)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(f"claude -p exited {r.returncode}: {(r.stderr or r.stdout).strip()[:300]}") from None
    if r.returncode or d.get("is_error"):
        raise RuntimeError(f"claude -p failed: {str(d.get('result'))[:300]}")
    u = d.get("usage") or {}
    tokens = {"input": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
              "output": u.get("output_tokens") or 0, "model": ", ".join(d.get("modelUsage") or {}) or MODEL}
    return d.get("result") or "", tokens

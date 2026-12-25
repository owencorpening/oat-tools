#!/usr/bin/env python3
"""add-utm — tag links to Owen's Applied Thinking site with ?utm_campaign=<channel>.

Appends `utm_campaign=<channel>` to every link that points at the OAT site, and
leaves every other link untouched. Use it when preparing a post/caption for a
given channel, so clicks from that channel show up in GoatCounter.

The OAT site is matched by host (same site, two URL forms):
  - owensappliedthinking.com (and www.)       — the custom domain
  - owencorpening.github.io/oat-web/...        — the raw GitHub Pages form

Everything else — Substack, LinkedIn, GitHub repos, external citations — is
left exactly as-is.

Usage:
  python3 add-utm.py linkedin < post.md > post.linkedin.md     # stdin -> stdout
  python3 add-utm.py substack post.md > post.substack.md       # file  -> stdout
  python3 add-utm.py buffer -i caption.md                      # edit in place

The transform is idempotent: an existing utm_campaign is replaced (so you can
re-tag the same text for a different channel), other query params and the #fragment
are preserved. Code, pictures' own addresses and mailto: links are left alone. Channel values should come from
oat-standards/standards/utm-campaign-tags.md.
"""
import sys
import re
import argparse
from urllib.parse import quote, urlsplit

# Approved channel tags — kept in sync with oat-standards utm-campaign-tags.md.
KNOWN_CHANNELS = {
    "linkedin", "substack", "buffer", "x", "bluesky", "email", "instagram",
}

# A web address: http(s):// up to the first space, quote, angle bracket, square
# bracket, pipe, backtick or long dash. Round brackets belong to it only in pairs,
# as in ".../Tower_(structure)". Punctuation after it is trimmed separately.
_CHAR = r"""[^\s<>"'`|()\[\]“”‘’«»…—–]"""
_URL = rf"https?://(?:{_CHAR}|\((?:{_CHAR}|\({_CHAR}*\))*\))+"

# What to tag, and before it everything to step over whole: a reader can't click
# code or a picture's own address, and an address inside a mailto: link is text.
TOKEN_RE = re.compile(rf"""
    ^[ \t>]*(?:[-*+]|\d+[.)])?[ \t]*(?P<fence>`{{3,}}(?=[^`\n]*$)|~{{3,}}).*?(?:^[ \t>]*(?P=fence)[`~]*[ \t]*\r?$|\Z)
  | (?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t\r]*\n).)+?(?<!`)(?P=ticks)(?!`)
  | <(?P<tag>pre|code)\b.*?</(?P=tag)\s*>
  | <img\b[^>]*>
  | !\[[^\]]*\]\((?:[^()\n]|\([^()\n]*\))*\)
  | mailto:[^\s<>"')\]]+
  | (?P<url>{_URL})
""", re.VERBOSE | re.DOTALL | re.MULTILINE | re.IGNORECASE)


def is_oat_site(url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:  # not an address at all, e.g. "http://[draft"
        return False
    if host in ("owensappliedthinking.com", "www.owensappliedthinking.com"):
        return True
    return host == "owencorpening.github.io" and (parts.path + "/").startswith("/oat-web/")


def tag_url(url, channel):
    """The address with our tag in its query, and every other character as it was."""
    if not is_oat_site(url):
        return url
    rest, hash_mark, fragment = url.partition("#")
    base, _, query = rest.partition("?")
    tag = "utm_campaign=" + quote(channel, safe="")
    # In HTML the "&" between parameters may be written "&amp;"; keep to what's there.
    joiner = "&amp;" if "&amp;" in query else "&"
    params, tagged = [], False
    for param in re.split(r"&(?:amp;)?", query) if query else []:
        if param.partition("=")[0].lower() != "utm_campaign":
            params.append(param)
        elif not tagged:
            params.append(tag)
            tagged = True
    if not tagged:
        params.append(tag)
    return base + "?" + joiner.join(params) + hash_mark + fragment


def transform(text, channel):
    def repl(m):
        url = m.group("url")
        if url is None:
            return m.group(0)
        # Sentence punctuation and the end of **bold** or _italic_ aren't the link's.
        link = url.rstrip(".,;:!?*_~")
        return tag_url(link, channel) + url[len(link):]
    return TOKEN_RE.sub(repl, text)


def read(path):
    # newline="" keeps Windows line endings as they are.
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser(
        description="Append ?utm_campaign=<channel> to OAT-site links only.")
    ap.add_argument("channel", help="channel tag, e.g. linkedin / substack / buffer")
    ap.add_argument("files", nargs="*", help="input files (default: stdin)")
    ap.add_argument("-i", "--in-place", action="store_true",
                    help="rewrite the given files in place instead of writing to stdout")
    args = ap.parse_args()

    channel = args.channel.strip().lower()
    if channel not in KNOWN_CHANNELS:
        print(f"add-utm: warning: '{channel}' is not an approved channel "
              f"({', '.join(sorted(KNOWN_CHANNELS))}); tagging anyway. "
              f"See oat-standards utm-campaign-tags.md.", file=sys.stderr)

    if args.in_place and not args.files:
        ap.error("--in-place needs one or more files")

    # Read everything first, so a file that can't be read stops the run before any is changed.
    try:
        texts = [read(p) for p in args.files] or [sys.stdin.buffer.read().decode("utf-8")]
    except (OSError, UnicodeDecodeError) as e:
        name = f"{e.filename}: {e.strerror}" if isinstance(e, OSError) else f"not UTF-8 text ({e})"
        sys.exit(f"add-utm: can't read {name}. Nothing was changed.")

    if args.in_place:
        for path, text in zip(args.files, texts):
            out = transform(text, channel)
            if out != text:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(out)
        return
    sys.stdout.buffer.write(transform("".join(texts), channel).encode("utf-8"))


if __name__ == "__main__":
    main()

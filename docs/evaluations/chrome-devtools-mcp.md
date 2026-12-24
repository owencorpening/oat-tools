# Chrome DevTools MCP for extension and web debugging

Checked 2026-12-24 for [issue #49](https://github.com/owencorpening/oat-tools/issues/49),
with version 1.17.0 and Chrome 156. It is already connected in Claude Code, so
the question is whether to keep it, and for what.

## What it does

[Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp),
from Google's Chrome DevTools team, lets Claude open a Chrome window and read
what DevTools shows: console, network requests, performance traces and memory.
It can also click, type and take screenshots.

By default it uses its own profile (`~/.cache/chrome-devtools-mcp/chrome-profile`),
not your everyday Chrome. That profile is kept between sessions, so any site
signed in to there stays signed in. `--isolated` uses a temporary profile
instead.

## Licence

[BSD-3-Clause](https://github.com/ChromeDevTools/chrome-devtools-mcp/blob/main/LICENSE).
Nothing from it goes into this repo.

## Cost

Free, no account. The other costs:

- **Usage statistics, on by default.** Google
  [collects](https://github.com/ChromeDevTools/chrome-devtools-mcp#usage-statistics)
  which tools run, whether they worked, how long they took, and details of the
  setup. In the 1.17.0 code, typed text and page addresses are sent only as
  approximate lengths, plus whether the page is on localhost. Turn it off with
  `--no-usage-statistics`.
- **Performance traces** may send the page's address to Google's CrUX service.
  Turn that off with `--no-performance-crux`.
- **Context:** its 38 tool descriptions come to about 40,000 characters, twice
  Playwright's 19,000 for 24 tools. Claude Code can load them only when needed.

## Fit for this repo

I tested the issue's three uses in temporary, headless browsers.

| Use | Result |
|---|---|
| Console and network | Works. It listed logs, warnings, an uncaught error and every request with its headers. |
| Failed CORS preflight | Works, and it was the clearest tool. It showed the `OPTIONS` request: the page asked for `content-type,x-token` and the server allowed only `content-type`. |
| Unpacked extension | Works, but only with `--categoryExtensions`, which is off by default. |

**Extensions in detail.** With that flag it loaded a copy of Search Grid, ran it
on a live YouTube search (results in a grid, Hide buttons added), opened its
popup and reloaded it. With a small test extension it also read the background
service worker's console and ran code inside it.

**Which tool to use:**

| Job | Tool |
|---|---|
| CORS, request headers, performance, memory, extension debugging | Chrome DevTools MCP |
| Repeatable page checks and screenshots, and the stats scraper | Playwright |
| A page that needs your own sign-in | Claude in Chrome, which [shares your browser's logins](https://code.claude.com/docs/en/chrome) |

On the same CORS page, Playwright showed the browser's error message, which
names the blocked header, but didn't list the `OPTIONS` request. I didn't run
Claude in Chrome, because it works in the everyday browser.

## Recommendation

**Adopt: keep it, for debugging.** It shows the preflight request that
Playwright leaves out, and it can load and inspect an extension.

It is connected with no flags today, so statistics are on and the extension
tools are missing. Suggested arguments, for Owen to set (I changed no settings):

```json
"args": ["-y", "chrome-devtools-mcp@latest", "--isolated",
         "--no-usage-statistics", "--no-performance-crux", "--categoryExtensions"]
```

Leave out `--isolated` if a sign-in should last between sessions.

**What I ran:** the three tests above, and Playwright on the same CORS page.
**What I only read:** the licence, the docs and the statistics code.
**Not tried:** performance and memory tools, the Image Attribution Logger, and
the live Ghost Tracker, which was out of bounds for this test.

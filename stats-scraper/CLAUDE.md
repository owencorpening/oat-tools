# stats-scraper

Part of `oat-tools`. Pulls Substack post performance stats via an isolated
Playwright MCP browser session (own-account dashboard only, no credential
scraping, no third-party data broker). LinkedIn numbers come from LinkedIn's
own exports, which Owen downloads by hand; `linkedin_exports.py` picks them up
from ~/Downloads. Nothing here opens linkedin.com.

## Status

- **State:** Operational — first successful run 2026-08-06, both platforms.
  Runs so far: 2026-08-06 (backfill), 2026-09-15, 2026-11-07.
- **Last updated:** 2026-12-07
- **Owner:** Owen Corpening

> **2026-12-07: LinkedIn is no longer scraped.** LinkedIn's user agreement
> bans scraping and automated access, even of your own analytics. The weekly
> pull is Substack only (its prompt says not to open linkedin.com), and the
> LinkedIn panel reads hand-downloaded exports (README, "LinkedIn exports").
> Real export layouts weren't seen when the parser was written: if a real
> file isn't picked up, run `python3 -I linkedin_exports.py inspect FILE` and
> fix the parser against it. The note below is history.

> **LinkedIn re-platformed the activity feed before the 2026-11-07 run** (new
> "SDUI" stack, obfuscated class names). The scrape was repaired in place and
> `prompt-template.md`'s gotchas section was rewritten to match — read it
> before touching selectors. Substack is unchanged apart from the archive
> page's pagination; see the same file. Expect further drift: nothing here
> selects on a documented API.

## What it does

Drives a dedicated, isolated Chrome profile through `@playwright/mcp` to
read the analytics pages you're already logged into (LinkedIn Creator
Analytics, Substack Stats) and extract post-level metrics into CSV.

## Dependencies

- `@playwright/mcp` installed globally (`npm i -g @playwright/mcp`) — runs as
  the `playwright-mcp` binary. Not via npx: `npx @latest` re-resolves against
  the registry on every launch and is noticeably slower to start.
- One-time manual login to Substack inside the isolated profile

## Files

- `bin/stats-mcp` — wrapper that pins the browser profile (mode 555)
- `mcp-config.json` — MCP server config; invokes the wrapper, not
  `playwright-mcp` directly
- `config.example.json` — settings template (committed)
- `config.local.json` — real handle/subdomain/output path (gitignored)
- `prompt-template.md` — the extraction prompt + setup notes + known risks
- `linkedin_exports.py` — imports LinkedIn exports from ~/Downloads into
  ~/oat-data/stats/linkedin/ and parses them for the dashboard (stdlib only:
  zipfile + xml for .xlsx); `test_linkedin_exports.py`, fixtures in testdata/
- `README.md` — human-facing overview

Output goes to `outputPath` from `config.local.json`, default
`~/oat-data/stats/stats-log.csv`. **Not** in this repo — `oat-tools` is a
public GitHub repo, and the CSV holds Owen's own performance numbers. An
earlier version was committed and pushed here; removed and scrubbed from
history 2026-08-06.

## Next steps

- [x] Add `mcp-config.json` to Claude Code MCP settings
- [x] One-time login inside isolated profile
- [x] First test run against real LinkedIn/Substack accounts
- [x] Add LinkedIn alongside Substack (both platforms pulling)
- [ ] #1, the CSV in a Google Sheet: recommended against on 2026-12-25 (docs/evaluations/stats-to-sheet.md). Owen decides
- [ ] Set weekly cadence (manual trigger or scheduled)

## Notes

Setup gotchas found during the first run:

- The binary `@playwright/mcp` installs is `playwright-mcp`, **not**
  `mcp-server-playwright`.
- `--isolated` and `--user-data-dir` conflict — pass one or the other, not
  both. Use `--user-data-dir` here, since the persisted login session is the
  whole point.
- Don't add profile flags to `mcp-config.json` — `bin/stats-mcp` rejects
  `--user-data-dir`, `--isolated`, `--config`, and `--storage-state` and exits
  64. Change the pinned path in the wrapper itself (`chmod u+w` first).

Deliberately avoids the community LinkedIn scraper MCPs (cookie-based,
ToS-risk to the account) in favor of browsing your own dashboards through
an official, isolated Playwright session. See `prompt-template.md` for the
full risk rundown as researched 2026-08-03.

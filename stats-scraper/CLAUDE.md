# stats-scraper

Part of `oat-tools`. The OAT stats dashboard and the pulls that feed it.

> **2026-12-30: LinkedIn and Substack aren't tracked any more** (Owen's call).
> Their panels, `linkedin_exports.py` and the Sunday Substack pull are off;
> `stats-weekly-pull.timer` stays disabled. The old data is kept in
> `~/oat-data/stats/`. `prompt-template.md` still works for a pull by hand.
> LinkedIn as a *referrer* to the site is still counted. Notes below about
> scraping are history.

## Status

- **State:** Operational — first successful run 2026-08-06, both platforms.
  Runs so far: 2026-08-06 (backfill), 2026-09-15, 2026-11-07.
- **Last updated:** 2026-12-07
- **Owner:** Owen Corpening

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

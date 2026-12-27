# stats-scraper

Pulls Substack post performance into a single CSV, by driving a dedicated
Playwright browser profile through your own analytics dashboard. LinkedIn
numbers come from LinkedIn's own exports, downloaded by hand once a week (see
[LinkedIn exports](#linkedin-exports)); nothing here opens linkedin.com.

Part of `oat-tools`. Feeds post-level metrics into the Ghost Tracker workflow
so OAT publishing decisions run on real numbers instead of vibes.

## Why this approach

*(Since 2026-12-07 this applies to Substack only. LinkedIn's user agreement
bans scraping and automated access, even of your own analytics, so LinkedIn
moved to its Export button.)*

There are off-the-shelf LinkedIn scraper MCPs, and they all work by taking your
session cookies. That puts the account itself at risk, and it violates
LinkedIn's terms.

This does something narrower: it opens a browser you're already logged into,
visits pages you're allowed to see, and reads them. No credentials are stored
by the tool, no third-party data broker is involved, and nothing touches
accounts other than your own. The browser profile is separate from your
everyday Chrome, so a hostile page can't reach your other logged-in sessions.

The tradeoff is fragility — see [Limits](#limits).

## Requirements

- `@playwright/mcp` installed globally: `npm i -g @playwright/mcp`
  (provides the `playwright-mcp` binary — **not** `mcp-server-playwright`)
- A Substack publication you own (and, for the LinkedIn panel, a LinkedIn
  account to export from by hand)

## Setup (one-time)

1. **Register the MCP server** at user scope, so it's available from any
   directory. The one-liner (equivalent to the server in `mcp-config.json`):

   ```sh
   claude mcp add --scope user playwright-stats -- \
     /home/owen/dev/oat-tools/stats-scraper/bin/stats-mcp
   ```

   It defines one server, `playwright-stats`, pointed at a dedicated profile
   directory (`~/.playwright-stats-profile`).

   **This registration gets lost.** It is NOT committed to this repo (it lives
   in your local Claude Code config, e.g. `~/.claude.json`), so a config reset,
   a new machine, or a stray edit drops it — and then a stats pull fails with
   "the `playwright-stats` MCP server isn't available in this session" even
   though every file here is intact. Confirmed missing and re-added 2026-11-23.
   To check it's there: `claude mcp list` should show `playwright-stats`.

   After adding it: **restart Claude Code** (MCP servers load at startup, not
   mid-session) and **approve** the server when prompted — a locally-launched
   stdio server first appears as "⏸ Pending approval". The tool permissions
   (`mcp__playwright-stats__browser_*`) are already in `~/.claude/settings*`.

   Note: `--user-data-dir` and `--isolated` are mutually exclusive. This config
   uses `--user-data-dir` on purpose — the persisted login session is the whole
   point of the tool.

2. **Save your settings.** Copy `config.example.json` to `config.local.json`
   and fill in your Substack subdomain and output path (the LinkedIn handle
   is no longer used). The
   prompt reads this file, so you never re-enter them.

   `config.local.json` is gitignored — this repo is public, and `outputPath`
   points at your own performance data.

3. **Log in once.** Start the server and manually log into Substack in the
   browser window it opens (not LinkedIn: nothing here visits it any more). The session persists in the profile
   directory, so you only do this once (until the platforms expire it).

4. **Never point this profile at your everyday Chrome profile.** Isolation is
   what keeps a prompt-injection attempt on a page from reaching anything else.
   This one is enforced, not just advised — see below.

## The profile guard

`bin/stats-mcp` is a wrapper that pins the browser profile and refuses any
attempt to relocate it. `mcp-config.json` invokes the wrapper rather than
`playwright-mcp` directly, so the profile path is no longer a string sitting in
a config file waiting to be edited.

It rejects `--user-data-dir`, `--isolated`, `--config`, and `--storage-state`
(a config file can set `userDataDir` just as well as the flag can), and
sanity-checks its own hardcoded path against known browser profile locations.
The file is mode 555; `chmod u+w` first if you need to change it.

The wrapper also passes `--sandbox`, because `playwright-mcp` launches Chrome
with `--no-sandbox` by default. That default disables the renderer sandbox —
the thing that contains a malicious page — and this browser reads other
people's LinkedIn comments, which is the real injection surface. It also
passes `--block-service-workers`, which nothing here needs.

Backing that up, `~/.claude/settings.json` denies reads of
`~/.config/google-chrome/**` and edits to the wrapper and `mcp-config.json`.

**What this does and doesn't do.** It reliably stops the realistic failure —
someone or something quietly editing the profile path. It is *not* a sandbox:
both profiles are owned by the same Unix user, so any process running as you
can still read either one. Kernel-enforced isolation would mean running the
browser under `bwrap` with `~/.config` unmounted, which isn't set up here.

## Running a pull

Paste the prompt from `prompt-template.md` into **Claude Code**. Not claude.ai
— the MCP server and browser profile are both local, so only a locally-running
client can reach them.

The server is registered at user scope, so it works from any directory, and
the prompt uses an absolute path to `config.local.json`. Nothing to fill in.

Run it **weekly, not continuously.** Less exposure to markup drift breaking a
run midway, and it avoids traffic patterns that look automated to LinkedIn.
(See the Cadence section in `prompt-template.md` for the full reasoning — the
binding limit is LinkedIn's automated-access detection against a logged-in
account.)

### The dashboard page and "Refresh now"

Open **http://127.0.0.1:8790/** (bookmark it). `bin/dashboard-server.py`
(stdlib only, bound to 127.0.0.1, run by `stats-dashboard-server.service`)
serves `~/oat-data/stats/dashboard.html` and backs its **Refresh now** button:
`POST /refresh` starts a background job and answers at once. The job takes
the shared stats lock and runs `bin/stats-manual-refresh.sh --step` for each
step: GitHub traffic, GoatCounter, Kit (`kit_stats.py --require-key`), Chrome Web Store
(`cws_stats.py pull --force`), the VS Code stores
(`vscode_stats.py pull --force`), and Fallacy Detector's Worker stats and
PyPI numbers (`fallacy_stats.py worker --require-token`, `fallacy_stats.py
pypi --force`) and the LinkedIn export import (`linkedin_exports.py import`)
at the same time, then a rebuild without committing once all eight have
finished. A failed step doesn't stop the others. It never runs the Substack
pull, and nothing in it contacts LinkedIn. The server asks the script for its
step list (`--list`) at every refresh, so a step added by a `git pull` runs
without a restart; a change to `dashboard-server.py` itself still needs
`systemctl --user restart stats-dashboard-server.service`.
`GET /refresh/status` returns each step's state (waiting, running, done,
failed with the error); the page polls it about once a second and shows a
checklist under the button, reloads when every step is done, and leaves the
checklist up if one failed. A press inside the cooldown shows a countdown to
when it's allowed again. One
refresh at a time, at most one every 5 minutes (counted from the start of the
last one, kept in `~/.local/state/stats-scraper/manual-refresh.json`). The
forced Chrome Web Store pull records `cws.lastForcedRun`, so the guard's
`cws.lastRun` doesn't move. `/refresh` also needs the page's own
`X-OAT-Refresh` header, origin and host, so other web pages can't trigger it.

Beside the button, the header shows "Last refresh" (the newest of the free sources' update
times) and "Next refresh in" (when `stats-hourly.timer` next fires, read from
systemd at build time). Opened as a file, the page keeps both timers but hides
the button. Log: `~/.local/state/stats-scraper/logs/manual-YYYY-MM-DD.log`.

### Install the schedule (new or rebuilt machine)

The five jobs' systemd user units live in [`systemd/`](systemd/):

| Timer | When | Runs |
|---|---|---|
| `stats-hourly.timer` | hourly, first 10 min | `bin/stats-hourly.sh`: `github_traffic.py` + `goatcounter_recent.py` + `fallacy_stats.py worker` + `linkedin_exports.py import`, then rebuild the dashboard (no commit) |
| `stats-dashboard.timer` | daily 04:00 | `bin/stats-refresh-dashboard.sh --with-cws`: Chrome Web Store pull, rebuild, back up (commit) |
| `stats-vscode.timer` | daily 04:15 | `bin/stats-vscode-pull.sh`: OAT Cheatsheets counts from the VS Code Marketplace and Open VSX (no rebuild; the next hourly one shows it) |
| `stats-fallacy-pypi.timer` | daily 04:20 | `bin/stats-fallacy-pypi-pull.sh`: Fallacy Detector PyPI downloads and version (no rebuild) |
| `stats-weekly-pull.timer` | Sun 03:00 | `bin/stats-weekly-pull.sh` (Substack, then Chrome Web Store; LinkedIn until 2026-12-07) |

None of the hourly or daily jobs use Claude; only the Sunday pull does. A
shared lock (`~/.local/state/stats-scraper/stats.lock`) keeps the jobs from
running at the same moment; one that waits 30 minutes for it gives up and says
so in `failures.log`. The Sunday pull has a lock of its own, because it can take
that long, and only its rebuild at the end takes the shared one.

A failed step never stops the ones after it. The job then exits with an error
(`systemctl --user --failed` lists it), and `failures.log` names what failed:
one line for an hourly run, with no pop-up, and one line each for the rest. A
failed rebuild is there too, since the page then still shows the old numbers.

Why these intervals (checked 2026-11-27):

| Source | Limit | Use |
|---|---|---|
| GitHub REST API | 5,000 calls/hour | about 220 a run (44 repos × 4 traffic calls, plus Actions runs) |
| GoatCounter stats API | 4 requests/second | 1 a run |
| Kit API v4 | 120 requests/minute per key | 4 a run (hourly, plus each Refresh now) |
| GoatCounter export | one export an hour | stays in oat-analytics' daily CI, not here: an hourly local export would take CI's slot, and a refused export can use up the hour |
| Chrome Web Store API | Google API quota | 4 queries a day |
| VS Code Marketplace, Open VSX | public, unauthenticated | 1 request each a day, plus each Refresh now |
| Fallacy Detector Worker `/stats` | my own Worker, no Anthropic cost | 1 a run (hourly, plus each Refresh now) |
| pypistats.org | rate-limited, asks clients to be gentle (it answered 429 to a first request on 2026-12-04) | 1 a day, plus each Refresh now; a 429 waits 60 s before retrying |
| LinkedIn | user agreement bans scraping and automated access | none: you export by hand, weekly; the hourly job only reads files in Downloads |

The units use `%h` (your home directory), so this repo must be at
`~/dev/oat-tools`. Install and start them:

```sh
cp ~/dev/oat-tools/stats-scraper/systemd/*.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now stats-hourly.timer stats-dashboard.timer stats-vscode.timer stats-fallacy-pypi.timer stats-weekly-pull.timer
systemctl --user enable --now stats-dashboard-server.service   # the dashboard at http://127.0.0.1:8790/
systemctl --user disable --now github-traffic.timer 2>/dev/null   # replaced by stats-hourly.timer (2026-11-27)
loginctl enable-linger "$USER"     # run even when you're not logged in
systemctl --user list-timers       # check the next run times
```

The scripts also expect, from the rest of this README: `gh` logged in; the
`oat-stats` repo cloned at `~/oat-data/stats` and `oat-analytics` at
`~/dev/oat-analytics`; `config.local.json` (Setup above); and, for the weekly
pull only, the `claude` CLI with the `playwright-stats` MCP server and a
Substack login in its browser profile. Edit a unit here, then
repeat the `cp` and `daemon-reload` lines.

### Automated schedule (set up 2026-11-23)

A **systemd user timer** runs the pull unattended every **Sunday 03:00
America/Chicago** (`~/.config/systemd/user/stats-weekly-pull.{timer,service}`):

```ini
# stats-weekly-pull.timer
OnCalendar=Sun *-*-* 03:00:00
Persistent=true          # a run missed while asleep/off fires on next wake/boot
RandomizedDelaySec=300   # small jitter so the time isn't mechanically identical
```

A systemd timer was chosen over cron specifically so a **missed run is caught
up**: plain cron silently skips a job if the machine is suspended or off at the
scheduled time and never backfills it. With `Persistent=true` the run fires
when the machine next wakes or boots. Lingering is enabled
(`loginctl enable-linger owen`) so the timer runs even with no active login,
just as cron did.

Manage it with `systemctl --user {status,start,list-timers} stats-weekly-pull.timer`.

The timer runs [`bin/stats-weekly-pull.sh`](bin/stats-weekly-pull.sh) from
this repo (moved here from `~/.local/bin` on 2026-11-25; the systemd unit's
`ExecStart` points at the repo path). It hardcodes this machine's paths and runs
`claude -p ... --dangerously-skip-permissions` headless: it loads node via
nvm, runs the prompt above against the `playwright-stats` server, and
commits/pushes the data repo (step 6). The guard (`pull_guard.py`, 3 days)
lets Sunday's run go ahead unless an unforced pull happened Friday or
Saturday; a forced manual pull never moves the guard's clock (it's recorded
as `lastForcedRun`). Logs:
`~/.local/state/stats-scraper/logs/` (outside the data repo, so they're never
committed); failures also append to `failures.log` there. If the Substack login
expires, an unattended run fails — re-log into the isolated profile and the
next run recovers.

### Dashboard

`bin/build-dashboard.py` reads all the data CSVs (`stats-log.csv`,
`github-traffic-*.csv`, and `oat-analytics`'s `pageviews.csv`) and writes one
self-contained `~/oat-data/stats/dashboard.html` — GitHub, LinkedIn, Substack,
and the OAT site on a single offline page, data baked in, light/dark aware.

A **Work** panel (brass/granite, top of the page) lists the open items from the
"OAT" GitHub Project (number 2) — Status *In progress* then *Next*, sorted by
Priority, each title linking to its issue. It's pulled via local `gh` at
generation time (no token in the page); a good pull is cached to
`~/oat-data/stats/project-items.json` (gitignored) so the headless 04:00 run
still renders the panel even if the `gh` keyring is locked. The first five
items stay in view; the rest fold under the panel's **Details**.

**Daily links.** The row of links at the very top comes from
[`daily-links.json`](daily-links.json), a list of `{"label", "url"}`: add an
entry and it shows at the next rebuild. With no file or an empty list there is
no row. "HN desk (local)" is `~/oat-data/hn-desk/index.html`, written by
[`local-routines/`](../local-routines/README.md) and served here at `/hn-desk/`.
This server also saves that page's notes, commented threads and karma log, in
`~/oat-data/hn-desk/mine.json`.

**Build failures.** Failed GitHub Actions runs across all repos, on main or an
open PR's branch and not yet followed by a pass, from
`~/oat-data/build-watch/latest.json`, which `local-routines/bin/build_watch.py`
writes daily at 7:41 AM. The panel changes at the next hourly rebuild.

**Summary grid and Details.** Below that, the top of the page is a grid of summary tiles,
one per panel: its headline number, a second line, a sparkline where the panel
has a daily series (a spend meter for Fallacy Detector), the change against the
7 days before where the panel computes one, and the panel's warning if it has
one (red: a missing key, a failed pull, a spending cap hit, a Work item past its
target date; amber: stale or partial data). Clicking a tile opens that panel's
Details and scrolls to it. Each panel keeps its header, freshness lines,
warnings and headline numbers in view; its weekly block, charts, per-post and
per-page lists and long notes sit under a **Details** fold, closed by default.
Open and closed are remembered per panel in this browser (`localStorage` key
`oat-dash-open`); **Expand all** / **Collapse all** sit above the panels, and
opening the page at `#p-<panel>` (e.g. `#p-github`) opens that panel.

Run it by hand anytime with `python3 -I bin/build-dashboard.py` (reads the local
`oat-analytics` checkout for the site panel; set `OAT_PAGEVIEWS=/path/to/pageviews.csv`
to point it elsewhere).

**Rebuilt hourly; backed up nightly.** GitHub traffic and the live site
visitor counts refresh **hourly** (`stats-hourly.timer`), the Chrome Web Store
**daily at 04:00**, the full site pageview log **daily** (oat-analytics' CI
export, 03:17 plus a catch-up), Substack **weekly**, and LinkedIn whenever you
download an export (picked up within the hour). Every run goes through
[`bin/stats-refresh-dashboard.sh`](bin/stats-refresh-dashboard.sh), which
fetches the latest pageviews from `oat-analytics`'s remote (read-only `git show
origin/main:…` into a temp file — never touches that repo's working tree) and
regenerates. If the fetch fails (GitHub answers 5xx now and then), it still
reads `origin/main` as last fetched, at most an hour behind; the clone's own
working tree, which nothing pulls, is only the last resort and the site panel
says so. Run by hand, `build-dashboard.py` reads `origin/main` the same way.
The site tile turns **red** when the daily export is more than 48 hours old
(it's scheduled for 03:17 Central, but GitHub has started it up to ~17 hours
late). The hourly run passes `--no-commit`; the 04:00 run commits **only
if the data changed** (the dashboard plus the GitHub traffic CSVs,
`github-actions-clones.csv`, `goatcounter-recent.json` and `cws/`, which
nothing else backs up), so that's at most one backup commit a day. The weekly
Substack pull calls the same script at the end, so a fresh scrape shows up
immediately too.

**Each panel says how fresh it is**: "updated <time> · <age> · <cadence>",
where the time is when that source last refreshed (the file's write time, or
the export's `last_run` for the site's pageview log) and the age is counted
when you open the page. It turns red once it's older than its cadence allows
(2 h for hourly, 30 h for daily, 8 days for weekly). The header's "data
through" is still the freshest data date across sources.

**Close the browser when the run finishes.** The login persists in
`Default/Cookies` on disk, so nothing is lost by closing it — and a window
left open is a logged-in session sitting there between runs for no reason.

## Output

Results are appended to the CSV at `outputPath` — one row per post, both
platforms in one file. The default is `~/oat-data/stats/stats-log.csv`,
deliberately **outside this repo**, which is public. Open it in VS Code with
rainbow-csv, or import it to Sheets.

```csv
Platform,Title,Date,Audience,Views,Comments,Engagement Rate,Free Subs,Paid Subs,Estimated Value,Open Rate,URL
```

The two platforms expose different metrics, so each leaves the other's columns
blank (`-`):

| | LinkedIn | Substack |
|---|---|---|
| Views / impressions | ✓ | ✓ |
| Comments | ✓ | — |
| Open rate, engagement rate | — | ✓ |
| Subscriber and revenue columns | — | ✓ |

It stays a CSV. To look at it in a Google Sheet, import it by hand: the steps, and
why there is no script for it, are in
[docs/evaluations/stats-to-sheet.md](../docs/evaluations/stats-to-sheet.md).

## Live site counts

`goatcounter_recent.py` reads visitor counts (per day, and per hour for the
latest day) for the last 7 days from GoatCounter's stats API
(`GET /api/v0/stats/total`), hourly, into `~/oat-data/stats/goatcounter-recent.json`.
The OAT site panel shows them as "live" tiles beside the pageview totals,
which still come from the daily export. GoatCounter counts **visitors** here,
the log counts **pageviews**, so the two don't match and aren't meant to.

It needs an API key in the keyring, never in a file:

```sh
secret-tool store --label="OAT stats GoatCounter API key" service oat-stats account goatcounter-api-key
```

(paste the key at the prompt; any key for the site that can read stats).
Without one it writes `"status": "no-key"`, exits 0, and the panel says the
live counts are off. It also records `noKeySince` (when the key went
missing), which the site card shows as an amber "no API key since <time>"
line, and it alerts once (a line in `~/.local/state/stats-scraper/logs/failures.log`
plus a critical desktop notification) only on the change from working to
no-key, so the hourly job doesn't alert every hour; `noKeySince` is dropped
as soon as a key is found again. Refresh now runs it with `--require-key`,
which also exits 1 (a red X in the checklist). On an API error it keeps the last good numbers and the
panel shows the error. `--dry-run` says what it would fetch.

## Newsletter (Kit)

`kit_stats.py` runs hourly (in `stats-hourly.sh`, after GoatCounter) and in
Refresh now. It reads Kit's API v4 (`https://api.kit.com/v4`, header
`X-Kit-Api-Key`) for the newsletter signup box on the site (Kit form
10310461) and writes `~/oat-data/stats/kit.json`, which the 04:00 job backs up:

| Number | Request |
|---|---|
| Confirmed subscribers | `GET /subscribers?status=active&include_total_count=true` → `pagination.total_count` |
| Unconfirmed | `GET /subscribers?status=inactive&include_total_count=true` (a double opt-in signup that hasn't confirmed is `inactive`; checked 2026-12-09) |
| New confirmed per day, 30 days | `GET /subscribers?status=active&created_after=…`, paged, counted by signup day in local time |
| Form 10310461 signups | `GET /forms/10310461/subscribers?status=all&include_total_count=true` |

The key (v4, from Kit's Settings › Developer) lives in the keyring, never a file:

```
secret-tool store --label="OAT stats Kit API key" service oat-stats account kit-api-key
```

Without it the run writes status `no-key`, the panel shows a red ✗ with the
time it went missing, the hourly log says so every run, and the first miss
(or the change from working to missing) adds one line to `failures.log` and
a desktop notification. The hourly job exits 0 then; Refresh now's
`--require-key` exits 1, a ✗ in the checklist. On an API error it keeps the
last good numbers and the panel shows the error. The panel counts my own
test signup (1 confirmed).

## Money (Stripe)

`stripe_stats.py` runs hourly and in Refresh now. It pages through Stripe's
`GET /v1/charges` with a read-only restricted key and writes
`~/oat-data/stats/stripe.json` (backed up at 04:00). Everything in the Stripe
account counts as Ghost Tracker. A charge counts if it succeeded and wasn't
fully refunded, net of partial refunds. Paying customers = distinct customer
ids, or billing emails when there's no customer; emails are compared in
memory and never written. The tile shows revenue for the last 7 days with the
change against the 7 days before, and the all-time totals on the second line.
Zero is shown as $0.00, not hidden.

The key is a restricted key (Charges: Read, Customers: Read, nothing else),
kept in the keyring:

```
secret-tool store --label="OAT stats Stripe read-only key" service oat-stats account stripe-read-key
```

A missing key works like Kit's: status `no-key`, a red ✗ on the tile and the
panel, one `failures.log` line plus a desktop notification, hourly exit 0 and
Refresh now exit 1.

## Ghost Tracker usage

`ghost_tracker_stats.py` runs hourly and in Refresh now. It makes one GET to
the Ghost Tracker Web App's read-only stats endpoint
(`<gas_url>?action=stats&key=<token>`, set up in the ghost-tracker repo's
`docs/dashboard-stats.md`) and writes `~/oat-data/stats/ghost-tracker.json`.
The endpoint answers counts only: accounts, paying, new and active senders,
tracked emails, opens, and Apple's automatic fetches counted apart (never
called opens), for the last 7 days, the 7 before, 30 days and all time, plus
30 daily rows in Chicago days. The tile shows opens in the last 7 days. A
second tile, **Ghost Tracker sign-ups**, shows new accounts in the last 7 days
with accounts, paying (the Web App's own count) and Stripe's paying customers
this week; it opens the same panel.

Nothing about it is in this repo: the URL is `gas_url` in
`~/dev/ghost-tracker/config.json`, and the token is
`~/.ghost-tracker-stats-token` (mode 600), the same value as the Web App's
`STATS_TOKEN` Script Property. Apps Script can't read request headers, so the
token rides in the query string; it's never printed, logged or saved.

```
(umask 077; openssl rand -hex 32 > ~/.ghost-tracker-stats-token)
```

A missing token file or config works like a missing key: status `no-token`,
a red ✗ on the tile and the panel with the reason, one `failures.log` line
plus a desktop notification, hourly exit 0 and Refresh now exit 1. Before the
endpoint is deployed the Web App answers with a page, not JSON, and the pull
says so.

### Buy Me a Coffee (webhooks)

Buy Me a Coffee retired its developer API, so its webhooks go to a small
Cloudflare Worker, `bmc-worker/` (deployed as
`https://bmc-webhook.owencorpening.workers.dev`, oat-tools #87):

- `POST /webhook`: Buy Me a Coffee delivers events here. Each is checked
  against `x-signature-sha256`, the hex HMAC-SHA256 of the raw body keyed with
  the webhook's signing secret. Unsigned or wrongly signed requests get 401.
  Payments and membership statuses go into a Durable Object ledger, deduped by
  event id. The ledger keeps no names, emails or messages, only BMC's numeric
  supporter id.
- `GET /stats`: the ledger, with `Authorization: Bearer <READ_TOKEN>`.

`bmc_stats.py` reads `/stats` hourly and in Refresh now, and writes
`~/oat-data/stats/bmc.json`. Webhooks don't replay the past, so "all time"
means since the first good pull (`trackingSince`). Test events from Buy Me a
Coffee's dashboard are counted on their own and left out of the money.

Secrets, never in the repo:

```
# read token: in the keyring and the Worker (set up 2026-12-10)
secret-tool store --label="OAT stats BMC Worker read token" service oat-stats account bmc-read-token
secret-tool lookup service oat-stats account bmc-read-token | wrangler secret put READ_TOKEN
# signing secret from the webhook's page in Buy Me a Coffee
secret-tool store --label="OAT stats BMC webhook signing secret" service oat-stats account bmc-webhook-secret
secret-tool lookup service oat-stats account bmc-webhook-secret | wrangler secret put WEBHOOK_SECRET
```

Run `wrangler` from `bmc-worker/`. Worker tests: `npm test` there.

## Site comments

`comments_stats.py` runs hourly and in Refresh now. It reads the admin token
from `~/.oat-comments-admin-token` and asks the comments Worker
(`comments-worker/`) for `GET /admin/pending`, keeping only how many are
waiting and when it counted: `~/oat-data/stats/comments.json`. Names, emails,
comment text and articles are never saved. When the count goes up it pops up
a desktop notice, "OAT comments: N comment(s) waiting". (The Worker also
sends a phone push through ntfy for each new comment; see its README.)

A missing token file or a failed request (network, refused token) is logged
once, on the change, to the stats failures log, and the tile shows a red ✗
until it works again, with the last good count. It never fails the hourly
job; in Refresh now (`--strict`) it shows as a failed step.

The **Site comments** tile shows the count. Its panel, when the page comes
from the dashboard server, lists each waiting comment (article, name, time,
text, shown as plain text) with Approve and Reject. The server does those
calls itself, with the token from the file, so the token never reaches the
page; the list leaves out emails. After a click the server counts again, so
the tile and `comments.json` agree. The panel also links to the Worker's own
`/admin` page, which asks for the token.

## Site referrers

`goatcounter_refs.py` runs hourly and in Refresh now, using the same keyring
key as the live counts. It makes 4 stats API requests: `GET /stats/toprefs`
for today (from local midnight) and for the last 7 days,
`GET /stats/campaigns` (utm_campaign) for the last 7 days, and `GET
/stats/hits` (top pages, events left out) for the same 7 days. It writes
`~/oat-data/stats/goatcounter-refs.json`. Reddit (reddit.com, old.reddit.com,
other `*.reddit.com`, redd.it) and Hacker News (news.ycombinator.com) are added
up by name for the site tile ("Reddit N · HN N today"), and so is LinkedIn
(linkedin.com, `*.linkedin.com`, lnkd.in, the Android app's
com.linkedin.android). The site panel's Details show the top 10 for each
window, the full referrer table and the campaign counts.

The **Site pages & sources** tile (it opens the site panel) shows visitors
from LinkedIn in the last 7 days: LinkedIn referrers plus visitors on
LinkedIn-tagged links, the utm_campaign values `linkedin`, `linkedin-*` and
`featured` (`linkedin_campaign()` in `goatcounter_refs.py`). Under that: the
top 3 pages over the last 7 days (visitors, the same window and hourly pull as
the referrers), the top 3 referrers other than direct, and the LinkedIn
campaigns. The site panel's Details list the top pages for that window. Until
the first pull with pages, both fall back to the daily export's last 7
complete days (pageviews).

## Jobs in flight

The **Jobs in flight** tile and panel follow a few pieces of work across
their repos. The job list is a small file on this machine, not in this
public repo, edited by hand: `~/oat-data/stats/jobs.json`.

```json
{"jobs": [
  {"name": "Draftsman 1.0", "repos": ["draftsman"], "since": "2026-12-21", "due": "2027-01-12"},
  {"name": "CNG Part 3 graphics", "repos": ["site-content", "site-images"], "since": "2026-12-21",
   "match": ["part 3", "part-3"]}
]}
```

`since` (Central days) is when PRs start counting as merged for the job;
`due` adds a days-left count, red on the tile inside 7 days while PRs or
board items are open; `match` keeps only PRs whose title or branch names one
of the words, for a repo shared with other work; `"done": true` hides a job.
At each rebuild `jobs_progress.py` reads each repo's PRs with
`gh api repos/<owner>/<repo>/pulls?state=all` (one call per repo, the local gh
login) and caches the answers in `~/oat-data/stats/jobs-prs.json`, so a build
where gh can't answer shows the last good list, marked cached. For each job:
PRs waiting on a merge (drafts apart), PRs merged since `since`, and its open
items on the OAT Project board (the Work list). The tile's number is the PRs
waiting on a merge.

## Tile time spans

Each tile's headline covers the last 7 days wherever the source has daily
data, with the change against the 7 days before; all-time totals go on the
second line. Substack and the Cheatsheets stores only report running totals,
so their 7-day figure is the difference between saved snapshots about a week
apart. Until there's enough history the tile says "7-day change: building"
rather than show an all-time number as the headline. The Work tile flags open
Project items whose issue is closed or whose PR is merged ("maybe done"), or
which haven't changed in 14 days ("stale"), using `work_flags.py`. It never
changes the Project.

## Changes since "Mark seen"

Above the tiles: "Changes since <time>" and a **Mark seen** button. Each tile
tracks one running number (`METRICS` in `tile_changes.py`: views to date,
installs, downloads, subscribers, money received, open Work items, Fallacy
Detector spend this month). Every build saves the current numbers to
`~/oat-data/stats/tile-values.json`; Mark seen (`POST /baseline` on the
dashboard server) copies them to `~/oat-data/stats/baseline.json` with the
time and rebuilds. Until the first Mark seen, tiles compare with their value
24 hours ago, from the tiles' own history (daily series and the pull logs).

A changed tile shows the change, an arrow and a rate (per day when the
baseline is over 24 h old, per hour otherwise), and glows: green when it
moved the good way, magenta the bad way. `METRICS` says which way is good
for each tile; up is bad only for Fallacy Detector spend.
The glow is small, medium or large by the change relative to the baseline
(under 5%, under 25%, 25% or more; `BUCKETS`). Changed tiles pulse three
times on load, not at all under reduced motion; when anything changed, the
others dim a little. `test_tile_changes.py` and
`tests/test_mark_seen_server.py` cover it.

## GitHub traffic

`github_traffic.py` records views, clones, referrers and popular paths for
every non-fork repo I own, using `gh` (no browser, no scraping). **GitHub only
keeps 14 days of traffic data**, so the hourly job (`stats-hourly.timer`,
`Persistent=true`) runs it to build up the history and keep today's partial
numbers current. Running it by hand any time is safe: same-day reruns replace
rows rather than adding them.

It writes to `~/oat-data/stats/` (`--out` to change), outside this repo:

| File | Contents |
|------|----------|
| `github-traffic-daily.csv` | `date, repo, views, unique_visitors, clones, unique_cloners`. One row per repo per day. A rerun replaces matching rows, because today's numbers are partial. Older rows are never deleted. |
| `github-traffic-referrers.csv` | `captured_on, repo, referrer, count, uniques`. A **snapshot** of the 14-day totals on `captured_on`, not a daily count. |
| `github-traffic-paths.csv` | `captured_on, repo, path, title, count, uniques`. The same kind of snapshot, for the most-viewed pages. |
| `github-traffic-weekly.csv` | `week, repo, views, uniques, full`. GitHub's `per=week` buckets, keyed by the week's Monday (UTC): a week's uniques count each visitor once, unlike the daily ones added up. The oldest bucket starts mid-week, where the 14-day window does (`full=0`); a rerun keeps the most complete row per week. Older rows are never deleted. |
| `github-traffic-totals.csv` | `captured_on, repo, views, uniques, clones, unique_cloners`. A snapshot of each repo's 14-day totals, like the referrers. |
| `github-issues.json` | Open issues and open PRs per repo, and the totals, from one GraphQL call (`gh api graphql`). Open issues are split by label: `needsOwen`, `runner` and `other` (neither label) add up to `issues`, and an issue with both labels counts as `needsOwen`. Current counts only: each run replaces them. A failed pull keeps the last good counts and adds the error. |

The dashboard's GitHub tile leads with **unique visitors per week** (the last
full week, Monday to Sunday UTC, summed over repos), from the weekly file;
weeks from before it existed are the daily uniques added up, marked ≈. Its
panel lists where visitors came from (the newest referrer snapshot, summed
over repos, top 5 by unique visitors) and ranks repos by their 14-day unique
visitors. Clones get one line: they're mostly automated.

The **Open issues** panel reads `github-issues.json`: the totals, then
the repos that have any open issue or PR, with Needs Owen, Runner, Other and
Open PRs, most Needs Owen first. The Needs Owen count opens that repo's
`needs-owen` issues on GitHub. The tile leads with how many need Owen.
If the last pull failed it says so, with the last good counts dated, or dashes
if there are none. The same step pulls both, so the hourly job and Refresh now
("GitHub traffic") cover it.

Repos with no traffic in the window are skipped, except `riffkit`, which
always gets daily rows.

## Chrome Web Store

`cws_stats.py` pulls stats for my extension, Search Grid & Recency Filter for
YouTube, through the official Chrome Web Store API v2
([`publishers.items.queryMetrics`](https://developer.chrome.com/docs/webstore/api/reference/rest/v2/publishers.items/queryMetrics)),
with the read-only scope `chromewebstore.readonly`. No browser, no scraping:
the API has installs, uninstalls, daily and 7-day users, impressions and
listing page views, sliced by one dimension at a time (country, or a UTM tag).

**Setup (one-time).** The Google Cloud project "OAT stats" has the Chrome Web
Store API enabled and a Desktop OAuth client, also named "OAT stats".
`config.local.json` holds `cws.clientId`, `cws.publisherId` and `cws.itemId`
(identifiers, not secrets). The client secret and the refresh token live only
in the keyring:

```sh
secret-tool store --label="OAT stats CWS client secret" service oat-stats account cws-client-secret
python3 cws_stats.py sign-in    # once: opens the browser, saves the refresh token
```

**Schedule.** Daily: the 04:00 dashboard job runs it
(`stats-refresh-dashboard.sh --with-cws`), and on Sunday
`bin/stats-weekly-pull.sh` runs it at 03:00 after the Substack pull.
The guard (`pull_guard.py`) is 1 day on `cws.lastRun`, so it pulls once a day
and Sunday's 04:00 call skips. (The Substack pull's guard, still named "linkedin", stays at 3 days.) `--force` ignores it and is recorded as `cws.lastForcedRun`,
so it doesn't move the clock. `--dry-run [--today YYYY-MM-DD]` shows what a
run would do without signing in or writing anything. A failure goes to `failures.log` as `cws pull FAILED`,
and the dashboard flags it on the Chrome Web Store panel. The script retries
network errors and 429/5xx answers twice before giving up. The keyring must be
unlocked, as it is for `gh`, which holds while the desktop session is logged in.

**Output**, in `~/oat-data/stats/cws/` (backed up by the dashboard refresh):
`daily.csv`, `country.csv`, `utm-source.csv` and `utm-medium.csv`, plus
`pulled.json` with the day of the last pull. Each pull merges in: days the
pull returns replace the old rows (the store revises recent days), and days
it no longer returns are kept. Until 2026-12-01 each pull wrote a dated
`cws-<pull date>-*.csv` set repeating the whole history; the next pull folds
any of those in and removes them.

**Romania is my own VPN testing.** The dashboard takes it out of every figure
the API can split by country, day by day. The source/medium breakdown can't be
split by country (one dimension per query), so those lists still include it,
and the panel says so.

## VS Code extension (OAT Cheatsheets)

`vscode_stats.py` pulls install counts for `owencorpening.oat-cheatsheets`
from both stores' public APIs (no key, no browser):

- **VS Code Marketplace**: `POST` the gallery `extensionquery` API (filter by
  name, flags 914) and read `statistics`: `install` (the count the listing
  shows), `updateCount` and `downloadCount`. The API leaves a statistic out
  until it's non-zero, so a missing one counts as 0.
- **Open VSX**: `GET https://open-vsx.org/api/owencorpening/oat-cheatsheets`,
  reading `downloadCount` and `version`.

```sh
python3 vscode_stats.py pull            # guarded: once a day
python3 vscode_stats.py pull --force    # ignores the guard (Refresh now uses this)
python3 vscode_stats.py pull --dry-run  # guard decision and what it would do; no network
```

**Schedule.** Daily at 04:15 by `stats-vscode.timer`
(`bin/stats-vscode-pull.sh`), after the 04:00 Chrome Web Store job, and on
Refresh now. Guard: 1 day on `vscode.lastRun`; `--force` records
`vscode.lastForcedRun` instead. Each store gets 3 tries. If either still
fails, no row is written, `status.json` records the error and the dashboard
marks the Cheatsheets panel stale over the last good row; the 04:15 job also
logs `vscode pull FAILED` to `failures.log`.

**Output**, in `~/oat-data/stats/vscode/` (backed up by the 04:00 job):
`history.csv`, one row per pull (`timestamp_utc, marketplace_installs,
marketplace_updates, openvsx_downloads, version, marketplace_downloads`,
cumulative totals), and `status.json` (last attempt, last good pull). The
panel compares downloads in both stores (Marketplace installs, a separate,
smaller count, are mentioned in its notes). It shows each store's download
total, the change over about 24 hours and 7 days
(against the pull nearest that far back, within 3 or 12 hours), and a daily
chart from the first row with a line at the 0.2.0 release, Dec 1, 2026.

## Fallacy Detector

`fallacy_stats.py` has two pulls, both stdlib only. Details are in its
docstring.

- **`worker`** (hourly and on Refresh now) calls the web demo Worker's
  `GET /stats` with the stats token from `~/.fallacy-stats-token`. The file
  must be mode 600 and hold the same value as the keyring entry `fd-stats`
  uses (fallacy-detector `docs/demo-worker.md`). If they differ, `/stats`
  answers `not_found`. To copy the keyring value into the file:
  `secret-tool lookup service fallacy-detector account stats-token > ~/.fallacy-stats-token`.
  The Worker reports today (UTC) and this month: runs, estimated spend
  against its $0.25/day and $3/month caps, checks turned away, and whether a
  cap is hit. Once the version with a daily history is deployed
  (fallacy-detector #39), it also reports today's visitors, refusals by kind
  (visitor limits, spending caps) and the last 7 full days. The 7-day numbers
  come from that history when it covers all 7 days; otherwise they are worked
  out from `worker.csv` and marked approximate where they can't be exact (see
  `summarize_worker`). Visitors are counted per day: someone who comes on two
  days counts twice. A number the Worker didn't report is blank, not 0.
- **`pypi`** (daily 04:20 and on Refresh now with `--force`) reads
  pypistats.org's recent downloads (day/week/month) and the version from
  pypi.org. A 404 or an empty answer from pypistats means "no data yet",
  which is normal for a new package, not an error. Guard: 1 day on
  `pypi.lastRun`.

**Output**, in `~/oat-data/stats/fallacy/` (backed up by the 04:00 job):
`worker.csv` and `pypi.csv` (one row per pull), `worker-history.json` (the
Worker's days, from the last pull that had them), plus `worker-status.json`
and `pypi-status.json` (last attempt, last good pull, and since when it has
been failing). A failed pull writes no row.

**Missing token or unreachable `/stats`:** the panel shows an amber
"no stats token since" or "unreachable since" line. One alert, a
`failures.log` line plus a critical notification, fires only on the change
from working. The hourly job exits 0 without a token; Refresh now counts it
as a failure.

**Panel:** Analyze runs over the last 7 days and spend this month against
$3 as big numbers, a bar for today's spend against $0.25, then runs,
visitors, turned-away checks by kind, PyPI downloads, visits to `/tools/fallacy-detector/`
(counted from the site's GoatCounter export, with no extra calls) and the
PyPI version. Spend turns amber at 50% of its cap and red at 80%.

## LinkedIn exports

LinkedIn's numbers come from files you download from LinkedIn yourself. Once
a week:

1. On LinkedIn, open **Analytics** (your profile's analytics, the
   "Content" tab: linkedin.com/analytics/creator/content/).
2. Pick **Past 365 days** (or at least the past 28) and press **Export**.
   LinkedIn downloads an .xlsx to `~/Downloads`.
3. Optional: for a single post's own numbers (members reached, reactions,
   comments, to date), open the post's **View analytics** page and press
   **Export** there too.

That's all. `linkedin_exports.py import` runs hourly (and as a step of
Refresh now): it looks in `~/Downloads` for spreadsheets that read as a
LinkedIn content or post export, moves them to `~/oat-data/stats/linkedin/`,
and leaves every other file alone. A second download of a file it already
has is removed from Downloads; nothing is ever deleted from the linkedin
folder. `imported.json` there keeps each file's download day, which is the
date a post export's numbers are "as of".

The LinkedIn panel reads every file in that folder on each rebuild:

- **This week** is a real 7-day impression count from the content export's
  daily series, up to the newest export's last day. Only the unbroken stretch
  of export ranges counts, so a gap between exports isn't read as zero.
- **Impressions to date** and the per-post list come from the newest export's
  top-posts table. A post published before the export's date range is left
  out (its number in that export isn't to date) and the panel says how many.
  A post's own export beats the content export for the same day.
- **New posts** shows each post's impressions at the export nearest its 7th
  day (within 5 days), so it fills in as you keep exporting weekly.
- Scraped rows in `stats-log.csv` from before 2026-12-07 stay as history and
  supply post titles. The export names a post by a `/posts/…-share-<id>` link
  and the scrape used the activity ID; the two IDs differ but carry the same
  timestamp, so a post is matched across them within 2 minutes. A post with
  no scraped row takes its title from the link's words ("I built a tool
  that…").

When the newest export is more than 7 days old the panel says so, and
`failures.log` gets one "linkedin export STALE" line with a desktop
notification, once per lapse (like the other stale notices).

Check how a real file reads, without importing it:

```bash
python3 -I linkedin_exports.py inspect ~/Downloads/<file>.xlsx
python3 -I linkedin_exports.py status
```

## Limits

**(History, LinkedIn is no longer scraped.) LinkedIn's feed actively resists straightforward scraping.** Post cards live
in shadow DOM, and the feed unmounts off-screen posts as you scroll — so a
single DOM read silently *undercounts*, returning a partial set with no error.
Getting a complete, correctly ordered list requires incremental scrolling with
a deduplicating accumulator and sorting by activity ID. `prompt-template.md`
documents the specific failure modes and the working approach; read it before
debugging a run that returned suspiciously few posts.

**Both platforms can change their markup at any time** and break extraction.
That's inherent to scraping — this approach just avoids the account risk of the
credential-based alternatives.

**Page content is a prompt-injection vector.** Keep the profile isolated and
single-purpose.

**Keep `@playwright/mcp` current.** CVE-2025-9611 (DNS rebinding) was patched
after 0.0.40. Since this runs a globally installed binary rather than
`npx @latest`, updates are manual: `npm i -g @playwright/mcp@latest`.

## Files

| File | Purpose |
|------|---------|
| `mcp-config.json` | MCP server definition — isolated profile, own user-data-dir |
| `config.example.json` | Settings template — copy to `config.local.json` |
| `config.local.json` | Your handle, subdomain, output path (gitignored) |
| `prompt-template.md` | The extraction prompt, setup notes, and scrape gotchas |
| `CLAUDE.md` | Working notes and project status for Claude Code |
| `github_traffic.py` | Hourly GitHub traffic capture (see [GitHub traffic](#github-traffic)) |
| `cws_stats.py` | Daily Chrome Web Store stats through the official API (see [Chrome Web Store](#chrome-web-store)) |
| `goatcounter_recent.py` | Hourly OAT site visitor counts from GoatCounter's stats API (see [Live site counts](#live-site-counts)) |
| `comments_stats.py` | Hourly count of site comments waiting for approval, with a desktop pop-up when it goes up (see [Site comments](#site-comments)) |
| `kit_stats.py` | Hourly newsletter subscriber counts from Kit's API v4 (see [Newsletter (Kit)](#newsletter-kit)) |
| `vscode_stats.py` | Daily OAT Cheatsheets downloads (and Marketplace installs) from the VS Code Marketplace and Open VSX (see [VS Code extension](#vs-code-extension-oat-cheatsheets)) |
| `fallacy_stats.py` | Fallacy Detector: the demo Worker's `/stats` hourly and PyPI daily (see [Fallacy Detector](#fallacy-detector)) |
| `daily-links.json` | The "Daily" links at the top of the dashboard (see [Dashboard](#dashboard)) |
| `jobs_progress.py` | Jobs in flight: each job's PRs from GitHub, through gh at each rebuild (see [Jobs in flight](#jobs-in-flight)) |
| `linkedin_exports.py` | Moves LinkedIn exports from Downloads into `~/oat-data/stats/linkedin/` and reads them for the dashboard (see [LinkedIn exports](#linkedin-exports)) |
| `testdata/` | Saved store answers the tests parse |
| `tests/test_dashboard_page.py` | Builds the dashboard from fixtures in a temp dir and runs `node --check` on its inline script (needs node). All tests: `python3 -m unittest discover` |
| `pull_guard.py` | Cadence guard: 3 days for the Substack pull (still named "linkedin"), 1 day for the Chrome Web Store, the VS Code stores and PyPI |

Results live outside the repo at the configured `outputPath`.

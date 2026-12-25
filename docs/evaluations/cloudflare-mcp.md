# Cloudflare's MCP server: keep it, and for what?

Checked 2026-12-25 for [issue #50](https://github.com/owencorpening/oat-tools/issues/50).
It has been connected in Owen's Claude Code since 2026-12-24, but with almost no
permissions: listing Workers and databases was refused with a request to sign in
again. I didn't sign in. **So its account tools are judged from the docs, not
from use.** Its docs search, its API search and wrangler I did run.

## What it does

[One server](https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/)
(page updated 2026-12-14) reaches the whole Cloudflare API: Claude writes a small
script, and it runs at Cloudflare. It also has a docs search and ready-made tools
for read-only D1 queries, DNS records and a map of a Worker's connections.
Cloudflare also runs separate servers (docs, containers, browser, device
monitoring, security checks) and says most people need only the main one.

| Job | wrangler, run today | The MCP server, from its docs |
|---|---|---|
| Why did a Worker fail? | `wrangler tail` shows only what happens while it runs | Can search stored logs, **if the Worker stores them** |
| D1 tables and row counts | `wrangler d1 execute <db> --remote --command "SELECT …"`: right, about 2 seconds a query | `d1_studio`: read-only SQL, refuses writes, returns 20 rows at most |
| What is a Worker connected to? | `wrangler versions view <id> --name <worker>`: names its databases, secrets and settings, but takes two commands and doesn't show its addresses or which Workers call it | `workers_diagram`: one call, with addresses, schedules and callers |

- **Logs are the catch.** `oat-comments` and `fallacy-detector` have
  `observability` set to `enabled = false` in their config, so there are no past
  logs for any tool to find.
- **`wrangler d1 list` was wrong:** it said 0 tables for all three databases,
  which have 2, 2 and 7. Counting with a `SELECT` was right. This was wrangler
  4.99.0; 4.177.0 is out. The MCP server may get the same number from the API.
- I didn't start `wrangler tail`, because it creates a log session.

## Licence

[Apache 2.0](https://github.com/cloudflare/mcp). The hosted service falls under
Owen's existing Cloudflare terms, which I didn't review.

**Permissions.** You choose them when signing in. The
[source](https://github.com/cloudflare/mcp/blob/main/src/auth/scopes.ts) has
three sets: Minimal (the default, and what this connection behaves like), Read
only and Full access. Claude Code then asks for more when a call needs it. You
can also use an API token limited to what you pick.

- **Read only stops changes, not reading.** It would still let Claude read rows,
  including comments and email data.
- **Read only may not cover logs.** The API description lists only "write"
  permissions for the log search. I couldn't test that.
- **wrangler already has more power:** its sign-in here can write to Workers,
  D1, KV and billing.

**What is sent where:** the script and any SQL go to Cloudflare, which holds the
data already. The answers come back into the conversation, so they go to
Anthropic too, as wrangler's output does. The server also has a tool that sends
feedback to Cloudflare. I found no statement on how long the server keeps queries.

## Cost

I found no charge for the server itself. What it does counts towards the normal limits. On the free plan
that is [5 million D1 rows read a day](https://developers.cloudflare.com/d1/platform/pricing/)
and, if you store logs,
[0.5 GB a day, kept for up to 7 days](https://developers.cloudflare.com/workers/observability/logs/workers-logs/)
(updated 2026-12-22).

**In every session:** its instructions are short, about 450 characters. It also
adds 25 skill descriptions, very roughly 7,000 characters, and many repeat skills
already installed here. The tool descriptions, very roughly 20,000 characters,
load only when needed; Cloudflare's "about 1,000 tokens" covers just two of them.
One docs search returned very roughly 40,000 characters, mostly one page repeated
for different coding tools.

## Fit for this repo

Weak today. There are a few small Workers and three small databases, and
wrangler answers the D1 questions in seconds. The
[Context7 evaluation](context7-mcp.md) already recommends this server's docs
search for Cloudflare questions, and that works with the permissions it has now.

## Recommendation

**Later** for Workers and D1. wrangler already does those jobs, and the one real
gain, searching past failures, needs stored logs, which two of the Workers have
turned off.

- **Meanwhile:** leave it connected as it is, for docs. It can change nothing
  with these permissions. If Claude Code asks for more, say no, or pick **Read
  only**; never Full access.
- **What would change this:** a Worker that fails when nobody is watching. Then
  turn on its logs, first checking that they hold no private data, and try the
  log search for a week.

**What I ran:** the server's docs and API searches, one refused account call, and
wrangler with `SELECT` counts and settings names. **What I only read:** everything
about the server's D1, log and Worker map tools. No settings or data were changed.

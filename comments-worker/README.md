# Comments Worker

Comments on the site's article pages, held for Owen's approval. A Cloudflare
Worker with a D1 database, and Cloudflare Turnstile as the bot check.

- **Public:** `GET /comments?slug=writing/<series>/<article>` returns that
  article's approved comments (name, text, time), oldest first.
  `POST /comments` saves a new one as **pending**. Both answer only pages
  from `https://owensappliedthinking.com`.
- **Checks on a post:** name 1–60 characters, email optional, comment 1–2,000
  characters; a Turnstile answer, verified with Cloudflare from the Worker;
  at most 5 posts an hour and 20 a day from one IP address.
- **Kept:** the name, the email (for Owen only, never returned publicly), the
  comment, the time, the status, and a salted SHA-256 of the IP address. The
  IP address itself is never stored. Workers Logs are off and the code logs
  nothing.
- **Plain text everywhere:** comments are stored as typed, and the article
  page and the admin page show them with `textContent`, so tags and links
  are shown as text, never run or linked.
- **Moderation:** `/admin` is a page with no data in it. It asks for the admin
  token (or takes it from the address's `#token=` part, which the browser
  never sends to a server), keeps it for that tab only, and lists the pending
  comments with Approve and Reject buttons. Those call
  `GET /admin/pending` and `POST /admin/<id>/approve|reject` with
  `Authorization: Bearer <token>`. A wrong token gets 404.
- **Telling Owen:** each comment saved as pending sends a phone push through
  [ntfy](https://ntfy.sh) to the topic in `NTFY_TOPIC`, titled "OAT comments",
  always the same text: "1 new comment on your site". It never carries the
  name, email, comment or article. No topic set: no push. A failed push never
  fails the post. (The hourly stats job also pops up a desktop notice and
  shows the count on the dashboard: `stats-scraper/comments_stats.py`.)

Code: `src/index.js`. Schema: `migrations/0001_comments.sql`. Tests:
`npm test` (D1 is stood in for by Node's built-in SQLite; Turnstile and
ntfy are stubbed; no network).

## Settings

`wrangler.toml` `[vars]`: `ALLOWED_ORIGINS`, `TURNSTILE_HOSTNAME`,
`POSTS_PER_HOUR` (5), `POSTS_PER_DAY` (20).

Secrets (`wrangler secret put`, never in a file):

| Secret | What it is |
| --- | --- |
| `TURNSTILE_SECRET` | The Turnstile widget's secret key |
| `ADMIN_TOKEN` | The moderation token; Owen keeps a copy in `~/.oat-comments-admin-token` (mode 600) |
| `IP_SALT` | A random value mixed into the IP hash. Changing it resets the posting limits |
| `NTFY_TOPIC` | The ntfy topic for the phone push; Owen keeps a copy in `~/.oat-comments-ntfy-topic` (mode 600). A secret because ntfy.sh topics are public: anyone who knows the name can read the pushes (and send to it). Optional: unset means no push |

## Turnstile widget

In the Cloudflare dashboard: **Turnstile → Add widget**.

- **Widget name:** OAT comments
- **Hostnames:** `owensappliedthinking.com`
- **Widget mode:** Managed
- **Pre-clearance:** No

It shows a **site key** (public; it goes in `TURNSTILE_SITEKEY` in
`tools/site/build-site.js`) and a **secret key** (goes in the Worker as
`TURNSTILE_SECRET`).

## Setup, once

From `comments-worker/`:

```
npm install
npx wrangler d1 create oat-comments
# put the database_id it prints into wrangler.toml, then:
npx wrangler d1 migrations apply oat-comments --remote
npx wrangler secret put TURNSTILE_SECRET        # paste the widget's secret key
openssl rand -hex 32 > ~/.oat-comments-admin-token && chmod 600 ~/.oat-comments-admin-token
tr -d "\n" < ~/.oat-comments-admin-token | npx wrangler secret put ADMIN_TOKEN
openssl rand -hex 32 | npx wrangler secret put IP_SALT
npx wrangler deploy
```

Then set `TURNSTILE_SITEKEY` in `tools/site/build-site.js` and publish the
site.

## Phone push (ntfy), once

From `comments-worker/`, make a hard-to-guess topic and give it to the Worker:

```
echo "oat-comments-$(openssl rand -hex 12)" > ~/.oat-comments-ntfy-topic && chmod 600 ~/.oat-comments-ntfy-topic
tr -d "\n" < ~/.oat-comments-ntfy-topic | npx wrangler secret put NTFY_TOPIC
npx wrangler deploy
cat ~/.oat-comments-ntfy-topic      # the topic to subscribe to
```

On the phone: install **ntfy** (Play Store, F-Droid or the App Store), tap
**+** (Subscribe to topic), type the topic exactly, leave the server as
`ntfy.sh`, and subscribe. Allow its notifications. On iPhone, ntfy.sh
delivers through Apple's push service, so it works with the app closed. A test
comment (post one, then reject it in `/admin`) should buzz the phone within
seconds.

To change the topic, repeat the three commands and resubscribe; the old
topic then gets nothing.

## Moderating

```
xdg-open "https://oat-comments.owencorpening.workers.dev/admin#token=$(cat ~/.oat-comments-admin-token)"
```

The page removes the token from the address as soon as it loads. Or open
`/admin` without it and paste the token.

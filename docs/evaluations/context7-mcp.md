# Context7: keep it connected, and for what?

Checked 2026-12-24 for [issue #48](https://github.com/owencorpening/oat-tools/issues/48).
Context7 is already connected in Owen's Claude Code, without a key.

## What it does

It looks up current library documentation. One tool finds the library, the other
returns passages from its docs with source links.

**The test:** one easily missed detail for each API the issue names, asked
without a key and checked against the official pages.

| Question | Context7's answer | Verdict |
|---|---|---|
| Chrome: how often can an extension alarm repeat? | At most once a second, from the current reference; another library entry also gave 30 seconds | Matches Google's pages, which disagree with each other |
| Cloudflare D1: how many bound parameters in a query, and does `BEGIN TRANSACTION` work? | 100; no, use `batch()` | Right |
| Apps Script: which values does `everyMinutes(n)` take? | 1, 5, 10, 15 or 30 | Right |

- **One stale figure:** a D1 passage gave 32 arguments per SQL function.
  [Cloudflare's page](https://developers.cloudflare.com/d1/platform/limits/)
  says 127. I hadn't asked about that, but it sat beside the right answer.
- **The Chrome conflict is Google's:** the
  [alarms reference](https://developer.chrome.com/docs/extensions/reference/api/alarms)
  (updated December 4, 2026) says one second, while the
  [service worker page](https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle)
  says 30. I didn't test it in Chrome. Until someone does, 30 seconds is the
  safer choice.
- **Which library entry you get matters.** Chrome has several, and only one of
  the two I queried showed both figures.

**The alternatives did as well on these questions:**

- **Cloudflare's own docs tool**, also connected, gave the D1 parameter limit
  and the right 127. In one search it didn't answer the transaction question.
- **Web search** limited to Google's sites got Apps Script right. For Chrome it
  found both figures, but its summary wrongly called the newer page outdated.

## Licence

The [npm package](https://www.npmjs.com/package/@upstash/context7-mcp) (4.9.19)
is MIT. The service behind it is private, and its
[terms](https://upstash.com/trust/context7addendum.pdf) cover development,
educational and evaluation use. They tell you to check answers before
production use, and the
[README](https://github.com/upstash/context7) doesn't guarantee accuracy.

**What a query sends out**, from its
[privacy page](https://context7.com/docs/security/data-privacy):

- The question as Claude words it, the library name, the client's name and
  version, and a session ID. It says your full prompt, code and conversation
  aren't sent.
- Questions go to outside AI providers for ranking, and are stored anonymously
  to measure accuracy. Logs are kept for 30 days.
- The terms say inputs aren't used for model training without consent.

So a question should never contain private code, names or keys.

## Cost

Free without a key, with "low rate limits"; its
[docs](https://context7.com/docs/api-guide) give no number. My 13 lookups
weren't limited. A free account gets
[1,000 calls a month](https://context7.com/docs/plans-pricing), and Pro is $10 a
seat a month. Neither is needed now.

**In every session:** about 1,800 characters of instructions, very roughly 450
tokens. The two tool descriptions add about 6,000 characters when loaded. Each
docs answer was 2,900 to 5,100 characters.

The instructions are pushy: Claude "MUST" call Context7 before stating any fact
about a library, and should prefer it to web search. That means extra lookups on
small questions. They also say your own instructions take priority.

## Fit for this repo

Good. The tools here use Apps Script and Chrome extensions, and neither has its
own docs tool connected. For Cloudflare, use Cloudflare's.

## Recommendation

**Adopt:** keep it connected, without a key.

- **Use it for** Apps Script, Chrome extensions and npm or Python libraries.
- **Use Cloudflare's docs tool for** Workers and D1.
- **Open the linked page** before relying on a limit or a number.

If the extra lookups get annoying, one line in `CLAUDE.md` can narrow it: "Use
Context7 only for Apps Script, Chrome extensions and unfamiliar libraries."

**What I ran:** the hosted server without a key, Cloudflare's docs tool and web
search, on three questions. That's a spot check, not an accuracy score. **What I
only read:** the licence, terms, privacy and pricing pages. Upstash's general
privacy policy PDF had no readable text, so I haven't checked it. No settings
were changed.

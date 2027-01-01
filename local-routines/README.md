# local-routines

Scheduled routines that run on Owen's Linux box as systemd user timers. They
replace the Duet cloud routines (Duet credit ends 2027-01-09). Times are
America/Chicago. A run missed while the machine was off happens at the next
start, and notifications wait for the desktop.

| Timer | When | What |
|---|---|---|
| `oat-build-watch` | daily 7:41 AM | Failed GitHub Actions runs of the last 25 hours in every repo, on the default branch or a branch with an open PR, until a later run of the same workflow on that branch passes. Tags (releases) aren't covered. Writes `~/oat-data/build-watch/latest.json` (dashboard: Build failures); notifies only about new ones. No AI. |
| `oat-hn-desk` | 7:13 AM and 4:13 PM | HN threads worth a comment, and news picks with drafts for X and LinkedIn, at <http://127.0.0.1:8790/hn-desk/>. Three or four `claude -p` calls. |
| `oat-map` | daily 6:50 AM | The map: every markdown file in my repos, with search, at <http://127.0.0.1:8790/map/>. No AI, no network. |
| `oat-reminder-backlog` | Mondays 4:12 PM | Weekly backlog review: says to run `oat-backlog` |
| `oat-reminder-linkedin-export` | Sundays 2:43 PM | Download the LinkedIn analytics export. Off since 2026-12-30 (`disabled.txt`) |
| `oat-reminder-search-console` | once, 2026-12-31 10:00 AM | Search Console check |

Reminders and new build failures stay on screen until dismissed.

```bash
./install.sh                                   # copy the units and oat-backlog, turn on new timers (safe to repeat)
./install.sh --enable oat-map                  # the same, and turn on one that is off
oat-backlog                                    # list the Backlog items of the OAT Command project, as repo#number title
systemctl --user start oat-hn-desk.service     # run one now
journalctl --user -u oat-hn-desk.service       # its output
python3 -m unittest discover -s tests          # tests, no network
```

`install.sh` updates every unit file but leaves a timer off if it's off now, or
if it's new and listed in `disabled.txt`, and says so. To turn one off for good,
run `systemctl --user disable --now <name>.timer` and add it to `disabled.txt`,
so a new machine leaves it off too.

Run `install.sh` again after changing anything in `systemd/` or
`bin/oat-backlog`, which is copied to `~/.local/bin`. The other scripts run
from this checkout, so a change to them needs only a `git pull`. A run that
fails goes to `~/oat-data/job-failures.log` and a notification
(`notify-failure@.service`, from the dotfiles repo).

After changing `bin/desk_state.py`, also restart the dashboard server, which
imports it: `systemctl --user restart stats-dashboard-server.service`.

## HN desk

This repo is public, so personal settings live outside it, in
`~/.config/oat-routines/` (chmod 600):

- `profile.md`: the background the scoring uses.
- `hn-interests.txt`: one search phrase per line.

### HN threads

`bin/hn_desk.py` takes the front page plus a search per phrase, keeps stories
over 15 points and under 36 hours old (at most 40), and fetches each one's
first comments. Then one `claude -p` call, with no tools, scores them all. The
comments are fetched for every candidate because the pick isn't known until
that one call answers. It uses Haiku on the signed-in plan; `OAT_HN_MODEL`
changes the model.

HN forbids AI-written comments. The prompt asks for questions only, and the
script drops any angle or gap that isn't a question.

On the page, each thread has a notes box (saved as you type) and an "I
commented" button, and "Your record" at the bottom keeps the karma log, one
number a day, and the commented threads. "I commented" leaves that thread out
of later runs; Undo brings it back while HN's searches still find it. All of it
is saved in `mine.json` by the dashboard server (`bin/desk_state.py`,
`bin/hn_desk.js`) and goes nowhere else: no account, and no note is in the
scoring prompt. A noted thread stays on the page for the 72 hours whatever its
fit; its note stays in `mine.json` after that.

### News picks, with drafts for X and LinkedIn

Under the HN pick, `bin/news_desk.py` adds the 2 or 3 news stories Owen could
best speak to. Each has its source, its age, a one-line angle, a draft for X, a
draft for LinkedIn and Copy buttons. **Nothing is ever posted:** there is no X or
LinkedIn API, key or account here. Owen checks the facts, edits and posts by hand.

1. **Sources:** the feeds below, up to 72 hours old and 8 stories each, plus the
   HN threads that scored 50 or more. A story drafted in the last 72 hours is
   left out.
2. **Scoring:** the same fit rule as for HN (`FIT` in `bin/desk_common.py`), plus
   the lanes in `LANES`. The best 2 are shown, and a third if it scores 50 or more.
3. **Drafts:** written from the headline and what the feed carries, sometimes only
   a teaser. For an HN story, that's its title alone.
4. **Rules:** `problems()` checks each draft: X at most 270 characters, LinkedIn 80
   to 150 words with an opening line on its own, no links or hashtags, no em
   dashes, "natural gas" and never "gas", acronyms spelled out at first use. A
   draft that breaks one is rewritten once. If it still does, the page says what to
   fix. The code can't check facts.
5. **Reply link:** one of the articles listed on owensappliedthinking.com, if one
   fits, tagged `?utm_campaign=x` or `?utm_campaign=linkedin`.

| Feed | Covers |
|---|---|
| [Circle of Blue](https://www.circleofblue.org/feed/) | water, drought, aquifers |
| [WaterWorld](https://www.waterworld.com/) | water utilities and engineering |
| [The Guardian, water](https://www.theguardian.com/environment/water/rss) | water worldwide |
| [Inside Climate News](https://insideclimatenews.org/feed/) | water and energy, with Texas reporters |
| [NPR, environment](https://feeds.npr.org/1025/rss.xml) | water and environment |
| [The Texas Tribune](https://feeds.texastribune.org/feeds/main/) | Texas |
| [Houston Public Media](https://www.houstonpublicmedia.org/feed/) | Texas infrastructure, Houston |
| [Engineering News-Record](https://www.enr.com/rss/articles) | US infrastructure and construction |
| [Utility Dive](https://www.utilitydive.com/feeds/news/) | energy |
| [IEEE Spectrum](https://spectrum.ieee.org/feeds/feed.rss) | engineering |
| [Ars Technica, AI](https://arstechnica.com/ai/feed/) | AI tools |
| [The Verge, AI](https://www.theverge.com/rss/ai-artificial-intelligence/index.xml) | AI tools |

To change them, edit `FEEDS` in `bin/news_desk.py`. A feed that doesn't answer is
named on the page. If the news part fails, the HN part is still written, the page
says why, and the run counts as failed.

### Output

In `~/oat-data/hn-desk/`: `index.html`, `threads.json` (every thread scored in the
last 72 hours), `news.json` (the news picks of the last 72 hours; the earlier ones
are folded up on the page) and `runs.jsonl` (tokens per Claude call). If the HN
part fails, the last good page stays; its header says when it was made.

## Map

`bin/body_map.py` lists every `.md` file in the repos under `~/dev` whose origin
is `owencorpening`, grouped by series, product, standards and other, newest
first. **Local only: it lists private repos too, so never publish it or commit
its output.**

- **Left out:** worktrees, links and second clones of a repo, other people's
  repos, licenses, and the folders in `SKIP_DIRS` (`node_modules`, `third_party`,
  `generated` and so on).
- **Title:** front matter `title`, else the first H1, else the file name.
  **Summary:** front matter `description` or `subtitle`, else the first plain
  sentence, cut at 140 characters.
- **Published article:** it says `text_status: published` and has a `pub/` tag
  for its series and slug. "As live" copies, carousels and header images' files
  are Other.
- **Products:** repos named in the first column of `product-inventory.md`
  (oat-standards), or with a `brand/banner/` folder, `docs/competitors.md` or
  `docs/Product_Specification.md`.
- **Date:** the last commit that touched the file, or the file's own date if it
  isn't committed.
- It reads the clones as they are on disk: no pull, so a stale clone shows stale
  files. A file that isn't on GitHub's default branch has no link.

Output in `~/oat-data/map/`: `index.html` and `map.json` (the same rows, plus
`no_title` and `no_summary`).

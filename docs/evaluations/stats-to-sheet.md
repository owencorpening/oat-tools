# Does the stats CSV still need a Google Sheet?

Checked 2026-12-25 for [issue #1](https://github.com/owencorpening/oat-tools/issues/1), from the code and the shape of the file. No Sheet was made and nobody signed in.

**Recommendation: no. Close the issue, and import the file by hand on the day you want a pivot table.** That takes about a minute, needs no code, no key and no permission, and gives the same Sheet.

## What has changed since the issue

- **The dashboard shows these numbers now:** totals, trend, change against the week before, and the eight posts with most views. It refreshes itself and says when a number is old.
- **The file grows by one batch a week.** LinkedIn rows stopped on 2026-12-06, when you switched to downloading exports. Only Sunday's Substack pull still adds to it. LinkedIn's newer numbers aren't in this file, so a Sheet would show an old LinkedIn beside a current Substack.
- **Ghost Tracker's import isn't a shortcut.** The issue suggests its Apps Script, but that belongs to a product, and your own stats don't belong in it.

## What a Sheet would still add

| | Dashboard | Sheet |
|---|---|---|
| Every post in one list, to sort by open rate or engagement | No: top posts by views, and one average for the rates | Yes |
| One post's numbers week by week | No | Yes, with a pivot table |
| Your own notes beside a post | No | Yes |
| On your phone, away from home | No: it's only on this computer | Yes |

If you miss the first row often, a sortable list of posts on the dashboard is the better fix: the data is already there, and it stays up to date by itself.

## Ways to get the file there

All are free and need no server.

| | Needs from you | Upkeep |
|---|---|---|
| **By hand** (recommended) | About a minute each time | None |
| Apps Script fetches it from the private repo every week | A GitHub token that can read that one repo, kept in the script; permission for the script to edit this Sheet, connect to other sites and run on a schedule | Renew the token when it expires. Anyone who can edit the Sheet's script can read it |
| A job on this computer sends it to an Apps Script web app | A web app open to anyone with the address, guarded by a secret we'd have to add | The stats job changes too. The table script like it was [retired](../../extensions/table-tools/gas/promote-tables.gs) for being open with no such guard |
| A sync tool copies it to Google Drive, and Apps Script reads it there | Google sign-in for the sync tool, and permission for the script to read your Drive | Two parts that can stop without notice |
| `=IMPORTDATA(address)` in a cell | An address that opens without signing in | Not possible: the repo is private, and should stay so |

The second is the one to build if you change your mind. It would match rows by platform, address and capture date, which is unique for every row in the file today. I didn't write it: a script nobody needs still holds a key and still has to be kept working.

## By hand

1. In a Google Sheet, on an empty tab: **File > Import > Upload**, and choose `~/oat-data/stats/stats-log.csv`.
2. Import location: **Replace current sheet** ([Google's page](https://support.google.com/docs/answer/40608?hl=en)). Next time, do the same on that tab. It replaces the old rows, so nothing doubles.
3. Keep notes, charts and pivot tables on **another tab**, because the import replaces everything on this one. To show a note beside a post, look it up by the post's address.

A title that starts with `=`, `+`, `-` or `@` could be taken for a formula. None does today; `-` alone, which the file uses for "no number", is harmless.

## What would change the answer

- You find yourself importing it most weeks, or you want the numbers on your phone.
- Somebody else needs to see them.

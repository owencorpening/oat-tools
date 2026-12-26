# OAT Publishing Tools

This directory holds local tools that are reusable across content repos and
publishing workflows. It is for productized or near-productized utilities, not
one-off article drafts, private notes, generated outputs, or credential-bearing
scripts.

## Tools

| Tool | Purpose |
|------|---------|
| `assets/validate-provenance.js` | Checks final asset folders for required provenance files. |
| `assets/replaced-assets-report.js` | Lists image folders in oat-assets that nothing seems to use. It only reports. See `assets/README.md`. |
| `carousels/export-carousel.js` | Exports Marp carousel markdown to PDF with the OAT content standards theme. |
| `blockiness/blockiness-report.js` | Scores articles for text-blockiness to triage pullquote candidates; `--max-run=300` gives pass/fail against the SOP blockiness line; optional `--classify-lists` pass flags bullet lists that are actually disguised tables/arguments/paragraphs. |
| `pullquotes/add-pullquotes.js` | Picks verbatim pull quotes for a draft or a folder of drafts, renders the cards into oat-assets and places them. See `pullquotes/README.md`. |
| `brand-kit/` | Builds a product's brand kit (icon, wordmark, banners, 3D hero, platform exports, motion loops) from its entry in `products.py`. See `brand-kit/README.md`. |
| `site/build-site.js` | Builds the public OAT site from published, tagged articles in oat-content, behind the publish gate. See `site/README.md`. |
| `content-links/check-links.js` | Finds dead and moved links in oat-content's articles. See [Finding dead links](#finding-dead-links). |
| `run-tests/run-tests.js` | `npm test`: finds and runs every test in the repo. See `run-tests/README.md`. |
| `image-pipeline/` | Owen's watcher and `file-images`: files CreditLine captures from `~/Downloads/CreditLine` into the oat-assets inbox, then into each draft's folder. See `image-pipeline/README.md`. |

Blockquote/pullquote rendering moved to the `table-tools` VS Code extension
(`OAT Tables: Promote Selection as Pullquote` / `Promote All Pullquotes in
Document`) — see `blockquotes/README.md`.

## Finding dead links

`content-links/check-links.js` reads the articles in an oat-content checkout and
reports dead and moved links, by article, with the line and the link's words.
It only reports: it never changes an article.

```bash
cd ~/dev/oat-content
node ~/dev/oat-tools/tools/content-links/check-links.js              # all of drafts/ and published/
node ~/dev/oat-tools/tools/content-links/check-links.js published/CNG  # a folder or a file
```

| Answer | Means |
|---|---|
| GONE | 404, 410, or the site no longer exists. GitHub also says 404 for a private repo |
| NO SUCH FILE, NO SUCH PART, EMPTY LINK, BAD ADDRESS | A local file or a `#part` isn't there, or the link goes nowhere |
| MOVED | It redirects for good; the new address is shown. "Only tidied" needs no change |
| Closed to scripts | The site refuses programs, or shows a bot check. Not dead: open it yourself |
| Too slow, went wrong, not checked | It couldn't tell. The next run asks again |

- **Left out:** `_as-published/`, files ending in `-as-live.md`, code and comments.
- **oat-assets images** are looked up in the checkout beside oat-content (or
  `--assets <folder>`), and on the web only if they aren't there.
- **`#parts`** are checked in plain HTML pages and articles, not in pages that a script fills in.
- **It is polite:** one request at a time for each site, `--pause 1` second
  between them, and it stops asking a site that keeps saying "too many requests".
- **Limits:** `--timeout 20` seconds for a page, `--minutes 30` for the run.
- **Second runs are quick.** Answers are kept in `~/.cache/oat-content-links/`:
  two weeks for pages that are fine or moved, a week for closed ones, a day for
  dead ones. `--fresh` asks again.
- **`--json <file>`** saves every link and its answer. **Exit code:** 0 none
  dead, 1 some dead, 2 it couldn't run.

## Boundaries

Keep tools here when they:

- Are reusable across more than one article or repo.
- Operate on content, assets, or publishing workflow state.
- Can be documented and tested without private data.
- Do not require committed credentials, cookies, or private audience records.

Do not keep tools here when they:

- Are exploratory prototypes. Put those in the lab repo.
- Are private archive utilities.
- Require browser cookies, local-only secrets, or uncommitted credentials.
- Produce generated context dumps, logs, or temporary exports.

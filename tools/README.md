# OAT Publishing Tools

This directory holds local tools that are reusable across content repos and
publishing workflows. It is for productized or near-productized utilities, not
one-off article drafts, private notes, generated outputs, or credential-bearing
scripts.

## Tools

| Tool | Purpose |
|------|---------|
| `assets/validate-provenance.js` | Checks final asset folders for required provenance files. |
| `carousels/export-carousel.js` | Exports Marp carousel markdown to PDF with the OAT content standards theme. |
| `blockiness/blockiness-report.js` | Scores articles for text-blockiness to triage pullquote candidates; `--max-run=300` gives pass/fail against the SOP blockiness line; optional `--classify-lists` pass flags bullet lists that are actually disguised tables/arguments/paragraphs. |
| `pullquotes/add-pullquotes.js` | Picks verbatim pull quotes for a draft or a folder of drafts, renders the cards into oat-assets and places them. See `pullquotes/README.md`. |
| `brand-kit/` | Builds a product's brand kit (icon, wordmark, banners, 3D hero, platform exports, motion loops) from its entry in `products.py`. See `brand-kit/README.md`. |
| `site/build-site.js` | Builds the public OAT site from published, tagged articles in oat-content, behind the publish gate. See `site/README.md`. |
| `run-tests/run-tests.js` | `npm test`: finds and runs every test in the repo. See `run-tests/README.md`. |
| `image-pipeline/` | Owen's watcher and `file-images`: files CreditLine captures from `~/Downloads/CreditLine` into the oat-assets inbox, then into each draft's folder. See `image-pipeline/README.md`. |

Blockquote/pullquote rendering moved to the `table-tools` VS Code extension
(`OAT Tables: Promote Selection as Pullquote` / `Promote All Pullquotes in
Document`) — see `blockquotes/README.md`.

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

fuck. how to start
# OAT Tools VS Code Extensions

Owen's Applied Thinking content production tools for VS Code.

This repo is a monorepo with two separately installable extensions:

- `OAT Table Tools` for markdown table promotion
- `OAT Image Staging` for multi-provider image search, staging, and placement

---

## Quick Start: Image Staging

Set up a local test environment:

```bash
export PEXELS_ACCESS_KEY=your_api_key
extensions/image-staging/test-data/setup-test.sh
```

This creates an isolated test repo with:
- Local D1 ledger (SQLite on port 8787)
- Test images in ~/Downloads
- VSCode instance with extension loaded

**Workflow:**
1. Open OAT Images panel
2. Browse Downloads or search Pexels
3. Stage images (added to ledger)
4. Open markdown file and click Place Figure
5. Image inserts with auto-numbered figure + caption

When done: `extensions/image-staging/test-data/teardown-test.sh`

Inspect database: `extensions/image-staging/test-data/db-status.sh`

---

For the fastest image ledger walkthrough, see
[docs/user/image-pipeline-quickstart.md](docs/user/image-pipeline-quickstart.md). For how
image provenance is determined and auto-staged, see
[docs/user/image-provenance.md](docs/user/image-provenance.md). For the workflow-level
guide to what each tool is for and how to use it, see
[docs/user/use-cases.md](docs/user/use-cases.md). For the working architecture target that
reconciles these extensions with the content standards, see
[docs/dev/image-pipeline-architecture.md](docs/dev/image-pipeline-architecture.md). For
the provider-search plan that keeps bookmarklet and Downloads intake, see
[docs/dev/image-provider-search-plan.md](docs/dev/image-provider-search-plan.md). For the inventory of
tool-like files being migrated from the current content workspace, see
[docs/dev/tool-migration-inventory.md](docs/dev/tool-migration-inventory.md).

---

## Extensions

### OAT Table Tools

Location: `extensions/table-tools/`

Commands:

- `OAT Tables: Promote All Tables in Document`
- `OAT Tables: Extract Tables to CSV`
- `OAT Tables: Render Tables from CSV`
- `OAT Tables: Repair and Renumber Figures`
- `OAT Tables: Promote Selection as Pullquote`
- `OAT Tables: Promote All Pullquotes in Document`

**Promote All Tables in Document** scans the active markdown file, finds every markdown table, and for each one:

1. Calls the Cloudflare Worker (`oat-promote-tables`) to create a styled Google Sheet
2. Screenshots the table as a PNG via a local HTML render and headless browser
3. Commits and pushes the PNG to the `owencorpening/oat-assets` repo
4. Replaces the markdown table in the editor with a `<figure>` embed, captioned
   with a brief structurally-inferred description (`"{first header} vs. {last
   header}"` — never a fabricated interpretation of the data, just the column
   names) plus the "View full data table" link
5. Auto-runs figure renumbering (see below) across the whole document, so
   every figure — old and new — ends up sequentially numbered without a
   separate step

The inferred caption is meant as a starting point, not a final one — edit it
by hand for anything that deserves real framing.

### Tables from CSV

Two commands do the same job with no Google Sheet, Worker or token. They are the
planned replacement for Promote All Tables, which still works as before.

1. **Extract Tables to CSV** writes each markdown table to `tables/<name>.csv`
   beside the article and leaves the article alone. The CSV is now the source.
   A CSV that already holds something else is kept unless you say otherwise.
2. **Render Tables from CSV** renders each one to a PNG at 2x, puts PNG and CSV in
   `oat-assets/generated/<series>/part-<NN>/`, commits and pushes both, and swaps
   the markdown table for a figure under a marker:

   ```html
   <!-- oat-table: tables/part09-table-stream.csv -->
   <figure>…</figure>
   ```

To change a table, edit its CSV and render again: the figure is updated in place,
and a caption or alt text you wrote in the article stays. If nothing changed,
nothing is written. A marker with no figure under it also works, as a placeholder.
If a table and its CSV differ, neither is picked; the message says how to choose.

`tables/<name>.meta.json` is optional: `{"caption": "…", "alt": "…", "totalRow": true}`.
The last row is styled as a total only with `totalRow`. Row 1 is white and row 2
tinted, as the table standard says (Promote All Tables does the opposite).

From a terminal, where `--push` is what commits and pushes:

```bash
npm run tables:extract -- path/to/article.md --part 09        # or --part article-slug
npm run tables:render -- path/to/article.md --series water-series [--push]
npm run tables:compare   # manifest CSVs against the PNGs in oat-assets (reads only; needs ImageMagick)
```

Links show as their words in the picture and stay whole in the CSV. Cells are not
wrapped, so a column of long text makes a very wide picture.

**Repair and Renumber Figures** walks every `<figure>` block in the active markdown
file and renumbers `Figure N —` captions sequentially. Any figure whose caption
is just a bare "View full data table" link with no description gets a
`Figure N — [Add description]` placeholder; a caption that already has
descriptive text (whether inferred by Promote All Tables or hand-written)
keeps that text and is just renumbered. `Promote All Tables` calls this
automatically now, but it's still available standalone for fixing numbering
drift from manual edits.

**Promote Selection as Pullquote** takes the current editor selection (a
blockquote or any short passage, `>` markdown prefix optional), renders it as a
styled PNG — light-teal background, navy italic text, decorative quote mark,
`owencorpening.substack.com` watermark — and pushes it to the images repo the
same way tables are pushed. The original selected text is left untouched; the
`<img>` tag (alt text = verbatim quote) is inserted as a new paragraph
immediately after the paragraph containing the selection.

**Promote All Pullquotes in Document** is the batch counterpart: scans the
active markdown file for every `>` blockquote (multi-line blockquotes are
joined into one quote) and promotes each one, same as Promote All Tables does
for tables — except, like the single-selection command, it leaves each
blockquote's text in place and inserts the rendered `<img>` right after it,
rather than replacing it. This replaced the old
`tools/blockquotes/blockquote-renderer.py` CLI, which required manually
copying each rendered PNG's URL into the doc — these commands do that part
automatically.

Settings:

| VS Code setting | Required | Description |
|-----------------|----------|-------------|
| `oatTables.workerUrl` | Yes | Cloudflare Worker URL for sheet creation |
| `oatTables.imagesRepoPath` | No | Local images repo. Defaults to `~/dev/oat-assets` |
| `oatTables.screenshotScriptPath` | No | Local screenshot script. Defaults to `scripts/screenshot-html.sh` in the extension if present, then `~/dev/wraith/scripts/screenshot-html.sh` |

Cards and tables are rendered at 2x, so the PNG has twice the pixels of the
size it shows at; the `width` in the embed keeps the size on the page the same.
The script's fifth argument sets another scale:
`screenshot-html.sh in.html out.png 900 .pullquote-frame 1`.

For transition, Table Tools also reads the old `oat.*` setting names as fallbacks.

### OAT Image Staging

Location: `extensions/image-staging/`

Activity bar view:

- `OAT Image Staging`

Commands:

- `OAT Images: Refresh Image Panel`
- `OAT Images: Intake URL`
- `OAT Images: Intake Local File`
- `OAT Images: Create Review Image Need`
- `OAT Images: List Open Image Needs`
- `OAT Images: List Staged Notebook Images`
- `OAT Images: List Planned Image Placements`
- `OAT Images: Prepare Planned Placement Run`

The panel can search likely image files in local `~/Downloads` from VS Code. It
reads staged assets from the image ledger Worker and stages selected results
when `oatImages.ledgerApiUrl` is configured. The image pipeline is clean-slate
D1; it does not use Google Sheets for staging, placement, or discard state.

In this stack, the image ledger is backed by Cloudflare D1. Ledger-native image
work can intake URL/local assets, create review image needs, plan placements,
list planned placements, prepare placement instructions, execute guarded local
placement, and mark staged assets discarded.

Settings:

| VS Code setting | Required | Description |
|-----------------|----------|-------------|
| `oatImages.ledgerApiUrl` | Yes | D1 ledger Worker API URL |
| `oatImages.ledgerApiToken` | No | Bearer token for the D1 ledger Worker |
| `oatImages.imagesRepoPath` | No | Local images repo. Defaults to `~/dev/oat-assets` |
| `oatImages.unsplashAccessKey` | No | Unsplash API key for thumbnail previews |

---

## Local Install

Install each extension separately:

```bash
cd ~/.vscode/extensions
ln -s ~/dev/oat-tools/extensions/table-tools oat-table-tools-0.1.0
ln -s ~/dev/oat-tools/extensions/image-staging oat-image-staging-0.1.0
```

Reload VS Code. The table command appears in the Command Palette, and the image
staging panel appears in the activity bar.

---

## Cloudflare Worker

The table-promotion Worker lives in `extensions/table-tools/worker/`. It handles
Google Sheets creation and OAT styling, keeping table-promotion credentials out
of the extension.

Table promotion uses an OAuth refresh token so generated Sheets are created as
your Google user and use your Drive quota.

Create or use an OAuth 2.0 Client ID, then run:

```bash
node extensions/table-tools/scripts/get-refresh-token.js
```

The script asks for `client_id` and `client_secret`, opens a browser consent flow,
and sets these Worker secrets automatically:

| Secret | Description |
|--------|-------------|
| `GOOGLE_CLIENT_ID` | OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | OAuth client secret |
| `GOOGLE_REFRESH_TOKEN` | Refresh token for Sheets/Drive access |

Deploy:

```bash
cd extensions/table-tools/worker
npx wrangler deploy
```

---

## Tests

```bash
npm test
```

This finds and runs every JavaScript and Python test in the repo, the same as the
`Tests` check on pull requests. Run part of it with a folder:
`npm test -- stats-scraper`. See `tools/run-tests/README.md`.

VS Code, Google API, screenshot, and Git workflows should be smoke-tested manually.

---

## File Structure

```text
oat-tools/
├── extensions/
│   ├── table-tools/
│   │   ├── extension.js
│   │   ├── package.json
│   │   ├── lib/
│   │   ├── scripts/
│   │   ├── test/
│   │   ├── gas/
│   │   └── worker/
│   └── image-staging/
│       ├── extension.js
│       ├── package.json
│       ├── lib/
│       ├── views/
│       ├── media/
│       └── scripts/
├── docs/
│   ├── user/                        # workflow guides for daily use
│   ├── dev/                         # architecture and technical reference
│   └── archive/                     # completed plans
├── tools/
│   ├── assets/
│   ├── blockquotes/
│   └── carousels/
└── package.json
```

---

## Dependencies

The extensions use only Node.js built-ins and the VS Code API. No `npm install`
is required for extension runtime code.

External workflow dependencies still apply: `git`, `bash`, a screenshot script
and browser setup, `wrangler` for Worker deployment, and Google credentials for
table promotion.

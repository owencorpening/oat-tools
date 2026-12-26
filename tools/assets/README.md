# Asset Provenance Validator

Checks final asset folders for required OAT provenance files.

Required files:

- `url.txt`
- `license.txt`
- `photographer.txt`

## Usage

```bash
npm run validate:assets
```

Check a specific asset root:

```bash
npm run validate:assets -- ~/dev/oat-assets
```

Check a section:

```bash
npm run validate:assets -- ~/dev/oat-assets --section water-series/part-09
```

JSON output:

```bash
npm run validate:assets -- ~/dev/oat-assets --json
```

Defaults:

- Asset root: `OAT_ASSET_REPO_PATH`, then `~/dev/oat-assets`

The validator only checks directories that contain image files. One set of files
covers every image in its folder. It exits with a non-zero status when any asset
folder is missing a required file or has an empty one, or when a folder can't be
read. The files being there doesn't mean they're right: it doesn't read what they
say, and other files, such as JSON, don't count.

`photographer.txt` is always asked for. For an AI-generated image the
[pre-publish review](https://github.com/owencorpening/oat-standards/blob/main/sops/actions/sop-pre-publish-review.md)
lets you leave it out, so that one line in the report is fine.

# Unused Image Report

Draftsman's Review leaves the old image folder in place when it replaces a
picture ([#8](https://github.com/owencorpening/oat-tools/issues/8)). This lists
the folders in oat-assets that nothing seems to use. It changes nothing and has
no option to delete.

```bash
npm run report:replaced-assets                             # without the ledger: calls nothing safe
npm run report:replaced-assets -- --ledger ~/ledger.json   # all three rules
npm run report:replaced-assets -- --kept                   # and why each other folder is kept
```

A folder is listed, with its size and last commit date, only if:

1. **Nothing names it.** Searched: every text file in oat-content (drafts,
   carousels, `_as-published`, CSV and all), this repo, and the rest of
   oat-assets. A file in the folder counts too, so a CSV linked from an article
   keeps its folder. Any form of address counts: raw.githubusercontent.com,
   github.com, the old repo name `images`, a local path, `%20`, `&amp;`, or the
   file name alone. In code, naming a folder above it is enough.
2. **No placement in the ledger uses it**, unless that placement is `removed`.
3. **It has no uncommitted changes**, new and ignored files included.

`brand/`, `template/`, `docs/`, `scripts/` and pictures at the top level are
never listed. `docs/provenance-*` in oat-assets names every folder there is, so
being on it doesn't count. When in doubt a folder is kept.

| Option | |
|---|---|
| `--ledger <file>` | A saved export of the ledger. The live one is never asked |
| `--also <folder>` | Search another folder for names too, such as another repo. Can be repeated |
| `--assets`, `--content` | Other checkouts than `~/dev/oat-assets` and `~/dev/oat-content` |
| `--kept`, `--json` | Say why each folder is kept; print it all as JSON |

The ledger export is a JSON file with both tables:
`{ "asset": [rows], "asset_placement": [rows] }`. What this prints works as it is
(it needs your Cloudflare sign-in):

```bash
npx wrangler d1 execute oat-publishing-ledger --remote --json \
  --config tools/d1/worker/wrangler.jsonc \
  --command "SELECT id, asset_path, raw_asset_url FROM asset; SELECT id, asset_id, status, snippet, draft_location_json FROM asset_placement" > ~/ledger.json
```

If a placement doesn't say which folder it uses, rule 2 can't be settled and
nothing is called safe.

It can't see: pages already published elsewhere, branches that aren't checked
out, text inside PDFs and pictures, or whether a folder was replaced or never
used at all.

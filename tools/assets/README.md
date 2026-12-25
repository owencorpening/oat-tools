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

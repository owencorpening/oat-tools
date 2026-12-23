# Image pipeline (Owen's own)

Files the images Owen saves with [CreditLine](https://github.com/owencorpening/oat-creditline) into the oat-assets inbox, and from there into the folder of the draft that uses them. Moved here from the CreditLine repo on 2026-12-23, when CreditLine 2.0 dropped the Google Sheet and started saving to `~/Downloads/CreditLine/`.

| File | What it does |
| ---- | ------------ |
| `watch-images.py` | Watches `~/Downloads/CreditLine/` and moves each image into the inbox, `~/dev/oat-assets/_inbox/<imageName>/`, writing `url.txt`, `license.txt` and `photographer.txt` from its `.json` sidecar, then deleting the sidecar |
| `image-watch.service` | The systemd user unit that runs it |
| `file-images` | Files each inbox image into the folder of the draft that uses it (dry run by default; `--apply` to move) |
| `tests/` | `python3 -m unittest discover -s tests -p 'test_*.py'`, from this folder |

The asset folder (`IMAGES_BASE` in `watch-images.py`, and the `--assets` and `--content` defaults in `file-images`) are Owen's paths. `CREDITLINE_DIR` makes the watcher watch another folder.

Once Owen places images with Draftsman, which reads `~/Downloads/CreditLine` itself, the watcher can be turned off: it moves captures out of that folder.

## Install or update the watcher

The watcher used to be installed from the CreditLine repo by its `npm run deploy`. From this folder:

```bash
cp watch-images.py ~/.local/bin/watch-images
chmod +x ~/.local/bin/watch-images
mkdir -p ~/.config/systemd/user
cp image-watch.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now image-watch
systemctl --user restart image-watch
systemctl --user status image-watch
```

Moves are logged to `~/.image-watch.log`.

## The sidecar

CreditLine saves `<name>-<6 hex>.<ext>`, then `<name>-<6 hex>.json`:

```json
{
  "license": "unsplash",
  "title": "Harbor light at dusk",
  "creator": "Ann Lee",
  "creatorUrl": "https://unsplash.com/@annlee",
  "sourceUrl": "https://unsplash.com/photos/harbor-light-abc123",
  "imageUrl": "https://images.unsplash.com/photo-123",
  "capturedAt": "2027-01-20T15:04:05.000Z",
  "capturedWith": "CreditLine 2.0.0"
}
```

`url.txt` gets `sourceUrl`; `photographer.txt` gets `creator` (left out when there is none); `license.txt` gets the license in the words it always used: `Unsplash License`, `Pexels License`, `Pixabay Content License`, `CC BY-SA 4.0` (from `cc-by-sa` and `licenseVersion`), `CC0 1.0`, `Public Domain Mark 1.0`, and `MANUAL CHECK REQUIRED` for `unknown`. An older `.meta.json`-style record (`url`, `photographer`, `license`) still reads the same way.

## File routing

Every image lands in `~/dev/oat-assets/_inbox/<imageStem>/`, with its provenance files beside it.

Once a draft in `~/dev/oat-content/drafts/` mentions an image's file name, file it:

```bash
tools/image-pipeline/file-images            # dry run: planned moves, and the diff of any draft link it would fix
tools/image-pipeline/file-images --apply    # move the folders and fix the links
```

- The folder follows the draft, the same rule the OAT Image Staging extension uses: `drafts/water-series/part-10-gwetc-execution/…md` → `water-series/part-10/<imageStem>/`; `drafts/<series>/<file>.md` → `<series>/<file>/`.
- An image two drafts use is filed with the first (by path), and the second is listed as a warning.
- Nothing a published article mentions is moved, nothing under `published/` is rewritten, and a folder that already exists at the destination is left alone.
- Drafts that link to the inbox address (`…/_inbox/<imageStem>/…`) are rewritten to the new folder; links by file name only are left as they are.
- It doesn't commit or push. Push oat-assets before the drafts that link to the new addresses.

## No more Sheet or ledger mirror

CreditLine's Apps Script web app used to append each capture to the Google Sheet and forward it to the D1 ledger Worker (`tools/d1/`). CreditLine 2.0 sends nothing anywhere, so new captures reach neither; the Sheet and the ledger keep what they have.

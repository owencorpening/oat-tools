# Carousel Export

Exports Marp carousel markdown to PDF with the OAT themes.

## Usage

From the top of this repo:

```bash
npm run export:carousel -- path/to/article-carousel.md
```

For a deck with pictures on this computer:

```bash
npm run export:carousel -- path/to/article-carousel.md --allow-local-files
```

Dry run:

```bash
npm run export:carousel -- path/to/article-carousel.md --dry-run
```

Defaults:

- Theme: the one the deck names in `theme:`, `oat` or `applied-thinking`, from
  `oat-standards` (`templates/oat-graphics/` and `standards/`). A deck that
  names none gets `oat`. `--theme <css>` uses that file whatever the deck says.
- `oat-standards`: `OAT_STANDARDS_PATH`, then `~/dev/oat-standards`
- Output: same directory and basename as the input, with `.pdf`
- Marp executable: `MARP_BIN`, then `marp`

It stops with an error, and makes no PDF, when the deck, its theme or one of its
pictures on this computer isn't there, when such a deck is exported without
`--allow-local-files`, and when Marp fails. Marp alone would leave the picture
out and report success. A PDF from an earlier export is kept as it was, and the
error gives its date. Pictures on the web aren't checked.

This wrapper does not install Marp (`npm install -g @marp-team/marp-cli`). It
standardizes the command used by the publishing workflow.

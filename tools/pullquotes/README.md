# Add pull quotes

    npm run add-pullquotes -- <draft.md | folder>... [--dry-run] [--force] [--variant=navy]

Picks 2 to 4 verbatim sentences per draft, about 600 words apart, renders the
cards into `oat-assets` and places them in the draft. Run with no arguments
for every option.

- Claude (`claude -p`, on your subscription) returns sentence numbers only; the words come from the draft.
- A second check (`standalone-check.md`) sees each line without the article and drops any that needs it.
- `--not="WORDS"` vetoes a line you do not like; the next best pick takes its place.
- Sentences with a figure and no citation on the sentence are never offered.
- A card never sits within two paragraphs of the line it quotes. It goes a few paragraphs before the line if it can, else in a different section, else well after; never in the series header, under a heading, after a line ending in a colon, inside or in front of a run of parallel items, beside an image or card, or in the end matter. Cards are spaced by where they land.
- Answers are saved in `~/.cache/oat-pullquotes`, so a run after a dry run places the same picks.
- A folder run leaves out carousels, headers, stubs, `_archive`, `_source` and files in `drafts/.pullquoteignore`. Naming a file runs it anyway.
- It never commits. Push the cards before the drafts, or the image links 404.

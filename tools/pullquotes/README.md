# Add pull quotes

    npm run add-pullquotes -- <draft.md | folder>... [--dry-run] [--force] [--variant=navy]

Picks 2 to 4 verbatim sentences per draft, about 600 words apart, renders the
cards into `oat-assets` and places them in the draft. Run with no arguments
for every option.

- Claude (`claude -p`, on your subscription) returns sentence numbers only; the words come from the draft.
- A second check (`standalone-check.md`) sees each line without the article and drops any that needs it.
- `--not="WORDS"` vetoes a line you do not like; the next best pick takes its place.
- Sentences with a figure and no citation on the sentence are never offered.
- Answers are saved in `~/.cache/oat-pullquotes`, so a run after a dry run places the same picks.
- A folder run leaves out carousels, headers, stubs, `_archive`, `_source` and files in `drafts/.pullquoteignore`. Naming a file runs it anyway.
- Each card goes at least two paragraphs from its sentence, in another section where possible, preferably a few paragraphs before it (oat-standards `sops/formatting/sop-pullquote-placement.md`). A pick with no such place is dropped.
- It never commits. Push the cards before the drafts, or the image links 404.

## Move cards already placed

    npm run place-pullquotes -- <draft.md | folder>... [--dry-run]

Moves each card that sits within two paragraphs of its sentence to a place the
rule allows. Only the card moves; no words change. Cards that already meet the
rule stay where they are.

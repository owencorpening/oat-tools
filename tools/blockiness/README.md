# Text-Blockiness Report

Scores markdown articles for "text-blockiness" — how much unbroken prose sits
between visual breaks (headings, images, tables, blockquotes, code fences,
horizontal rules, collapsed `<details>` blocks, or existing pullquotes). A
`<details>` block counts as one break and adds none of its words to a run,
since readers see only its summary line until they open it.
HTML comments are ignored: readers never see them.

Purpose: triage a backlog of published articles to find which ones would
benefit most from pullquotes, before reprocessing everything.

## Usage

```bash
npm run report:blockiness -- ~/dev/oat-content/drafts
```

JSON output:

```bash
npm run report:blockiness -- ~/dev/oat-content/drafts --json
```

Custom pullquote marker (default `>>`):

```bash
npm run report:blockiness -- path/to/article.md --pullquote-marker=">>"
```

Accepts one or more markdown files or directories (directories are recursed,
skipping `node_modules` and dotfolders); every path given is scored. A path
that doesn't exist is an error that names it, and nothing is scored. Ranks
results by blockiness score, highest first, and lists the top 5 candidates
for `add-pullquotes`. `node tools/blockiness/blockiness-report.js` with no
path prints the full option list.

## Pass/fail: the blockiness line (`--max-run`)

```bash
npm run report:blockiness -- path/to/a.md path/to/b.md --max-run=300
```

The report alone only ranks articles. `--max-run=<words>` adds a PASS or
FAIL per file: a file fails when its longest unbroken run of prose ("Worst
unbroken stretch") is over `<words>`, and passes at or under it. The command
exits 1 if any file fails, so it can gate a script or CI step. With `--json`,
each result also carries `maxRun` and `pass`. Without the flag, the output
and exit code are unchanged.

The line to use is the **blockiness line, 300 words**, from
[`oat-standards/sops/guardrails/sop-pullquote-selection.md`](https://github.com/owencorpening/oat-standards/blob/main/sops/guardrails/sop-pullquote-selection.md).
The SOP's other line, the **image-gap line (800 words)**, is checked by
`--image-gaps --limit=800` below, not by `--max-run`; the two can't be
combined in one run.

## Comparing with an older version of the script

```bash
node tools/blockiness/compare-scores.js <old-commit> <list.txt> <content-repo>
```

Scores the same articles with the script as it was at `<old-commit>` and as it
is now, and prints a Markdown table with ranks and both pass/fail lines. The
last run is in [`docs/blockiness-rescore.md`](../../docs/blockiness-rescore.md).

## Bullet list classification (opt-in)

```bash
npm run report:blockiness -- path/to/article.md --classify-lists
```

Separate, opt-in pass: for every bullet list found, calls Claude (via
`claude -p` — draws on your Claude Code login/subscription, not a separate
API key) against
[`oat-standards/sops/guardrails/sop-bullet-list-classification.md`](https://github.com/owencorpening/oat-standards/blob/main/sops/guardrails/sop-bullet-list-classification.md)
to flag lists that are actually disguised tables, arguments, or paragraphs,
and suggests a conversion (table, comparison block, or prose). Unlike the
rest of this report, it's not instant or free — one model call per list —
and it never edits the article; suggestions are printed for manual review
only.

Override the model (default `claude-sonnet-5`):

```bash
npm run report:blockiness -- path/to/article.md --classify-lists --model=claude-opus-5
```

## Image gaps (opt-in)

```bash
npm run report:blockiness -- path/to/articles --image-gaps [--limit=800] [--json]
```

A separate measure: the longest stretch of words with no image, chart or
figure, per file, and the section where it starts. Only an image ends a
stretch. Headings, lists, tables, blockquotes and rules count as text, and a
pull quote neither ends a stretch nor adds words (it repeats words already
counted). Front matter is skipped. Files with a stretch over `--limit` words
(default 800) are marked `OVER`. With `--json`, each file also lists every
stretch's length.

Images are `<img>` tags (other than `oat-pullquote`), Markdown `![]()`, and
Substack's linked form `[![]()](...)`, including one inside a blockquote.

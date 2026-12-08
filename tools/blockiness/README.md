# Text-Blockiness Report

Scores markdown articles for "text-blockiness" — how much unbroken prose sits
between visual breaks (headings, images, tables, blockquotes, code fences,
horizontal rules, collapsed `<details>` blocks, or existing pullquotes). A
`<details>` block counts as one break and adds none of its words to a run,
since readers see only its summary line until they open it.

Purpose: triage a backlog of published articles to find which ones would
benefit most from pullquotes, before reprocessing everything.

## Usage

```bash
npm run report:blockiness -- ~/dev/oat-content/substack-published
```

JSON output:

```bash
npm run report:blockiness -- ~/dev/oat-content/substack-published --json
```

Custom pullquote marker (default `>>`):

```bash
npm run report:blockiness -- path/to/article.md --pullquote-marker=">>"
```

Accepts a single markdown file or a directory (recursed, skipping
`node_modules` and dotfolders). Ranks results by blockiness score, highest
first, and lists the top 5 candidates for `add-pullquotes`.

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

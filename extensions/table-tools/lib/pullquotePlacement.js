'use strict';

// Where a pull quote card goes in a markdown draft.
//
// The rule (oat-standards sops/formatting/sop-pullquote-placement.md):
// a card never sits right beside the sentence it quotes, where it reads as an
// echo. At least MIN_BETWEEN whole paragraphs stand between the card and the
// paragraph its sentence is in, and the card sits in a different section
// (sections split by headings and rules), as Owen placed them by hand in The
// Christmas Final. Only a draft with nowhere legal outside the sentence's own
// section keeps a card in it. Preferably a few paragraphs before the line (a
// teaser) or well after it.
//
// Pure functions over an array of lines, so the VS Code command and the batch
// tool (tools/pullquotes) place cards the same way. A blockquote is the one
// exception: a card made from a `>` quote stands in for it (sop-blockquote-image.md),
// so it still goes right after the quote.

const MIN_BETWEEN = 3;        // whole paragraphs between a card and its sentence
const MAX_SECTIONS_AHEAD = 1; // a teaser sits in its line's section or the one before
const MIN_BETWEEN_CARDS = 2;  // whole paragraphs between two cards
const TEASER_REACH = 4;       // a teaser this many paragraphs ahead or nearer costs nothing
const AFTER_REACH = 6;        // nor does a card this many paragraphs after the line
const FAR = 10;               // past this, a card has lost its line: only when nothing nearer works
const SAME_SECTION = 1000;    // outweighs every other cost: the sentence's own section is a last resort

const PULLQUOTE_CARD_RE =
  /class="oat-pullquote"|<img\b[^>]*\bsrc="[^"]*(?:pullquote-|\/blockquotes\/blockquote-)[^"]*"|!\[[^\]]*\]\([^)]*(?:pullquote-|\/blockquotes\/blockquote-)[^)]*\)/;

const END_MATTER_WORDS =
  '[^\\p{L}\\p{N}]*(?:sources?|references?|bibliography|citations?|further reading|works cited|endnotes|footnotes|about the author|professional standard of practice)\\b';
const END_MATTER_RE = new RegExp(`^(?:#{1,6}\\s*|\\*\\*)${END_MATTER_WORDS}`, 'iu');
const END_MATTER_SUMMARY_RE = new RegExp(`^${END_MATTER_WORDS}`, 'iu');

const FIGURE_PLACEHOLDER_RE = /^\s*<!--\s*(?:FIGURE|IMAGE|CHART|DIAGRAM|MAP|TABLE)\b/i;
const RULE_RE = /^\s*(?:[-*_]\s*){3,}$/;
const HEADING_RE = /^\s{0,3}#{1,6}\s/;
const HTML_BLOCK_RE = /^\s*<(figure|details|table|style|script|div|picture)\b/i;

// Is lines[start..end] a <details> block whose <summary> names end matter
// (Sources, References...)? Markup inside the summary doesn't matter.
function isEndMatterDetails(lines, start, end) {
  const text = lines.slice(start, end + 1).join(' ');
  const summary = /^\s*<details\b[^>]*>\s*<summary\b[^>]*>(.*?)<\/summary>/i.exec(text);
  return !!summary && END_MATTER_SUMMARY_RE.test(summary[1].replace(/<[^>]*>|&#?\w+;/g, ' ').trim());
}

// Splits the draft into blocks: { start, end, kind, section, endMatter }.
// kind is text (a paragraph or list), quote (a > blockquote), heading, rule,
// card (a pull quote card), or other (images, tables, code, html).
function parseBlocks(lines) {
  const blocks = [];
  let section = 0;
  let endMatter = false;
  let i = 0;
  if (lines[0] === '---') {
    const close = lines.indexOf('---', 1);
    if (close > 0) i = close + 1;
  }
  const push = (start, end, kind) => {
    if (kind === 'heading' || kind === 'rule') section++;
    if ((kind === 'heading' && END_MATTER_RE.test(lines[start].trim())) || isEndMatterDetails(lines, start, end)) {
      endMatter = true;
      // The rule that opens the end matter belongs to it.
      const last = blocks[blocks.length - 1];
      if (last && last.kind === 'rule') last.endMatter = true;
    }
    if (kind === 'text' && start === end && END_MATTER_RE.test(lines[start].trim())) endMatter = true;
    const list = kind === 'text' && /^\s*(?:[-*+]|\d+[.)])\s/.test(lines[start]);
    const leadIn = kind === 'text' && /:\**\s*$/.test(lines[end]);
    blocks.push({ start, end, kind, section, endMatter, list, leadIn });
  };

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    const fence = /^\s*(```|~~~)/.exec(line);
    if (fence) {
      const end = scanTo(lines, i + 1, l => l.trim().startsWith(fence[1]));
      push(i, end, 'other');
      i = end + 1;
      continue;
    }
    if (/^\s*<!--/.test(line)) {
      // A figure placeholder is a figure to come: no card goes beside it.
      // Other comments are invisible and take no part.
      const end = scanTo(lines, i, l => l.includes('-->'));
      if (FIGURE_PLACEHOLDER_RE.test(line)) push(i, end, 'other');
      i = end + 1;
      continue;
    }
    const html = HTML_BLOCK_RE.exec(line);
    if (html) {
      const end = scanTo(lines, i, l => l.toLowerCase().includes(`</${html[1].toLowerCase()}>`));
      push(i, end, isCard(lines.slice(i, end + 1).join('\n')) ? 'card' : 'other');
      i = end + 1;
      continue;
    }

    // A run of non-blank lines; headings and rules inside it stand alone.
    let runEnd = i;
    while (runEnd + 1 < lines.length && lines[runEnd + 1].trim()) runEnd++;
    let start = null;
    for (let j = i; j <= runEnd; j++) {
      const text = lines[j];
      if (HEADING_RE.test(text) || RULE_RE.test(text)) {
        if (start !== null) push(start, j - 1, kindOf(lines, start, j - 1));
        push(j, j, HEADING_RE.test(text) ? 'heading' : 'rule');
        start = null;
        // Html straight under a heading or rule is its own block.
        if (j < runEnd && HTML_BLOCK_RE.test(lines[j + 1])) runEnd = j;
      } else if (start === null) start = j;
    }
    if (start !== null) push(start, runEnd, kindOf(lines, start, runEnd));
    i = runEnd + 1;
  }
  markHeader(lines, blocks);
  markFooter(lines, blocks);
  return blocks;
}

const HEADER_RE = /exploring the hidden logic|it['’]s not activism|new to this series/i;

// The series header before the article (title, subtitle, cover image, the
// italic tagline lines, the rule under them) is not the article: no card goes
// there, and the first place for a card is after the first body paragraph.
function markHeader(lines, blocks) {
  let k = 0;
  while (k < blocks.length) {
    const block = blocks[k];
    const text = lines.slice(block.start, block.end + 1).join(' ').trim();
    const header = block.kind !== 'text' && block.kind !== 'quote'
      || /^[*_][^*_].*[*_]$/.test(text) || HEADER_RE.test(text);
    if (!header || block.kind === 'card') break;
    k++;
  }
  if (k === blocks.length) return; // nothing but header-like lines: leave it alone
  for (let i = 0; i < k; i++) blocks[i].header = true;
}

const FOOTER_RE = /it['’]s not activism|subscribe|where reasoning meets the real world|owensappliedthinking|substack\.com/i;

// The sign-off after the last rule (italic notes, the tagline, a subscribe
// line) is not the article: no card goes there.
function markFooter(lines, blocks) {
  for (let i = blocks.length - 1; i >= 0; i--) {
    const block = blocks[i];
    if (block.kind === 'rule') {
      for (let j = i; j < blocks.length; j++) blocks[j].endMatter = true;
      return;
    }
    const text = lines.slice(block.start, block.end + 1).join(' ').trim();
    const signOff = block.kind === 'other' || /^[*_].*[*_]$/.test(text) || FOOTER_RE.test(text);
    if (!signOff) return;
  }
}

function kindOf(lines, start, end) {
  const text = lines.slice(start, end + 1).join('\n');
  if (isCard(text)) return 'card';
  if (lines.slice(start, end + 1).every(l => /^\s*(?:>|&gt;)/.test(l))) return 'quote';
  if (lines.slice(start, end + 1).every(l => /^\s*(?:!\[|<img\b|\|)/.test(l))) return 'other';
  return 'text';
}

function isCard(text) {
  return PULLQUOTE_CARD_RE.test(text);
}

function scanTo(lines, from, isEnd) {
  let i = from;
  while (i < lines.length && !isEnd(lines[i])) i++;
  return Math.min(i, lines.length - 1);
}

const isParagraph = block => block.kind === 'text' || block.kind === 'quote';

function blockAt(blocks, line) {
  return blocks.findIndex(b => b.start <= line && line <= b.end);
}

// Whole paragraphs strictly between two positions. A block sits at its index;
// a card that goes after block b sits at b + 0.5.
function paragraphsBetween(blocks, a, b) {
  const [lo, hi] = a < b ? [a, b] : [b, a];
  let count = 0;
  for (let i = Math.floor(lo) + 1; i < hi; i++) if (isParagraph(blocks[i])) count++;
  return count;
}

// How many sections ahead of its line a teaser sits: 0 in the same section, 1
// in the one before. Only sections with paragraphs count, so a rule with a
// heading right under it is one step, not two.
function sectionsAhead(blocks, at, s) {
  const from = blocks[Math.floor(at)].section;
  const seen = new Set();
  for (let i = Math.floor(at) + 1; i <= s; i++) {
    if (isParagraph(blocks[i]) && blocks[i].section !== from) seen.add(blocks[i].section);
  }
  return seen.size;
}

// Every place a card could go: after block b, scored by the rule. Lower is
// better; null when nothing in the draft is far enough away.
//
// sourceLine is any line of the paragraph the quoted sentence is in.
// options.reserved: line numbers after which other new cards will be inserted
// (cards not in `lines` yet), so two cards never land side by side.
function findSlot(lines, sourceLine, options = {}) {
  const minBetween = options.minBetween ?? MIN_BETWEEN;
  const minBetweenCards = options.minBetweenCards ?? MIN_BETWEEN_CARDS;
  const blocks = options.blocks || parseBlocks(lines);
  const s = blockAt(blocks, sourceLine);
  if (s < 0) return null;
  const source = blocks[s];
  const firstParagraph = blocks.findIndex(b => isParagraph(b) && !b.header);

  const cards = blocks.map((b, i) => (b.kind === 'card' ? i : null)).filter(i => i !== null);
  for (const line of options.reserved || []) {
    const b = blockEndingAt(blocks, line);
    if (b >= 0) cards.push(b + 0.5);
  }

  let best = null;
  for (let b = firstParagraph; b >= 0 && b < blocks.length; b++) {
    const here = blocks[b];
    if (here.endMatter) break;
    if (here.kind === 'card' || (blocks[b + 1] && blocks[b + 1].kind === 'card')) continue;
    if (slotProblem(lines, blocks, b)) continue;
    const at = b + 0.5;
    const between = paragraphsBetween(blocks, at, s);
    if (between < minBetween) continue;
    if (cards.some(c => c === at || paragraphsBetween(blocks, at, c) < minBetweenCards)) continue;

    const before = at < s;
    if (before && sectionsAhead(blocks, at, s) > MAX_SECTIONS_AHEAD) continue;
    const sameSection = here.section === source.section;
    const score = (sameSection ? SAME_SECTION : 0) +
      (before ? Math.max(0, between - TEASER_REACH) * 3 : 2 + Math.max(0, between - AFTER_REACH) * 3) +
      (between > FAR ? 200 : 0) +
      between * 0.1; // nearer wins a tie
    if (!best || score < best.score) {
      best = { afterLine: here.end, between, before, sameSection, score };
    }
  }
  return best;
}

const SERIES_NOTE_RE = /read the (?:full |\w+ )?series|coming in part|new to this series|next in (?:the|this) series|previously in/i;

// Why a card cannot go right after block b, or null when it can. Shared by
// findSlot and checkPlacement, so a card already in a bad spot gets moved.
function slotProblem(lines, blocks, b) {
  const here = blocks[b];
  const next = blocks[b + 1];
  const after = blocks[b + 2];
  const textOf = block => lines.slice(block.start, block.end + 1).join(' ').trim();
  const bold = block => block && block.kind === 'text' && textOf(block).startsWith('**');
  // An all-bold line ("**Honest limits.**") heads what follows, like a heading:
  // a card may sit above it, so it is not a one-line punch however short.
  const allBold = block => block && block.kind === 'text' && /^\*\*[^*]+\*\*[.:]?$/.test(textOf(block));
  const short = block => block && block.kind === 'text' && !allBold(block) && (textOf(block).match(/[\p{L}\p{N}][\p{L}\p{N}'’.,-]*/gu) || []).length <= 3;
  if (!here || here.header || here.endMatter) return 'header or end matter';
  if (here.kind === 'heading') return 'between a heading and its first line';
  if (here.kind === 'rule') return 'right after a rule, which opens a section';
  if (here.leadIn) return 'after a lead-in line';
  if (here.list && next && next.list) return 'inside a list';
  if (next && next.list) return 'between a list and the line that introduces it';
  if (here.kind === 'other' || (next && next.kind === 'other')) return 'touching an image, table or code block';
  // "**Phase 1**" and its list, then "**Phase 2**" and its list, are one run,
  // with or without a blank line under each label.
  const hasList = block => block && block.kind === 'text' && lines.slice(block.start, block.end + 1).some(l => /^\s*(?:[-*+]|\d+[.)])\s/.test(l));
  let label = b;
  while (label > 0 && blocks[label].list) label--;
  if (hasList(here) && bold(blocks[label]) && bold(next) && (hasList(next) || hasList(after))) return 'between two bold-labelled lists';
  if (bold(here) && bold(next)) return 'inside a run of bold-led items';
  if (bold(next) && bold(after)) return 'between a run of bold-led items and its intro';
  if (short(next)) return 'before a one-line punch';
  if (here.kind === 'quote' || (next && next.kind === 'quote')) return 'touching a blockquote';
  if (allBold(here)) return 'after an all-bold line, which heads what follows';
  if ([here, next].some(block => block && SERIES_NOTE_RE.test(textOf(block)))) return 'beside a series note';
  return null;
}

function blockEndingAt(blocks, line) {
  for (let i = blocks.length - 1; i >= 0; i--) if (blocks[i].start <= line) return i;
  return -1;
}

// Is a card already in the draft far enough from its sentence?
// cardLine is any line of the card; sourceLine any line of the sentence's paragraph.
function checkPlacement(lines, cardLine, sourceLine, options = {}) {
  const minBetween = options.minBetween ?? MIN_BETWEEN;
  const blocks = parseBlocks(lines);
  const c = blockAt(blocks, cardLine);
  const s = blockAt(blocks, sourceLine);
  if (c < 0 || s < 0) return { ok: false, between: 0, sameSection: true };
  const between = paragraphsBetween(blocks, c, s);
  const sameSection = blocks[c].section === blocks[s].section;
  // The spot itself: the card's neighbours, as if it were not there.
  const without = blocks.filter((_, i) => i !== c);
  const problem = c > 0 ? slotProblem(lines, without, c - 1) : 'above the first paragraph';
  if (problem) return { ok: false, between, sameSection, problem };
  if (c < s && sectionsAhead(blocks, c, s) > MAX_SECTIONS_AHEAD) {
    return { ok: false, between, sameSection, problem: 'more than one section before its line' };
  }
  if (between < minBetween || !sameSection) return { ok: between >= minBetween, between, sameSection };
  // In the sentence's own section only when findSlot, which prefers any allowed
  // place outside it, has none there once this card is lifted out.
  const slot = findSlot(lines, sourceLine, { ...options, blocks: without });
  return { ok: !slot || slot.sameSection, between, sameSection };
}

// Long prose paragraphs separated by a single newline render as one
// paragraph, so a draft written that way cannot be placed by paragraph count.
// Returns the line numbers (0-based) where one long prose line runs straight
// into the next, but only when there are at least MIN_BREAKS of them: a single
// slip, a run-in bold label or a short rhetorical line does not count.
const MIN_BREAKS = 3;
const LONG_LINE = 120;
const SENTENCE_END_RE = /[.!?…:]["”’)*_]*$/;
const NOT_PROSE_RE = /^\s*(?:[-*+]\s|\d+[.)]\s|>|&gt;|\||<|!\[|#|\*\*)/;
function singleNewlineBreaks(lines, blocks = parseBlocks(lines)) {
  const found = [];
  for (const block of blocks) {
    if (block.kind !== 'text') continue;
    for (let j = block.start; j < block.end; j++) {
      const line = lines[j].trim();
      const next = lines[j + 1].trim();
      if (line.length < LONG_LINE || next.length < LONG_LINE) continue;
      if (NOT_PROSE_RE.test(line) || NOT_PROSE_RE.test(next)) continue;
      if (/ {2}$|\\$/.test(lines[j])) continue; // a deliberate hard line break
      if (SENTENCE_END_RE.test(line) && /^[*_“"‘']*[\p{Lu}\p{N}]/u.test(next)) found.push(j);
    }
  }
  return found.length >= MIN_BREAKS ? found : [];
}

// True when the source is a > blockquote: the card stands in for it and goes
// right after it (sop-blockquote-image.md).
function isBlockquoteSource(lines, sourceLine) {
  const blocks = parseBlocks(lines);
  const s = blockAt(blocks, sourceLine);
  return s >= 0 && blocks[s].kind === 'quote';
}

module.exports = {
  parseBlocks, isEndMatterDetails, findSlot, checkPlacement, isBlockquoteSource, isCard, singleNewlineBreaks,
  MIN_BETWEEN, MIN_BETWEEN_CARDS, PULLQUOTE_CARD_RE
};

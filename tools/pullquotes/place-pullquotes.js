#!/usr/bin/env node
'use strict';

// Moves pull quote cards already in drafts so none sits fewer than three paragraphs
// of the sentence it quotes (oat-standards sops/formatting/sop-pullquote-placement.md).
// Only the card's place changes: the card's markup and the draft's words stay
// as they are. A card that already meets the rule is left alone.

const fs = require('fs');
const path = require('path');
const { toPlainText, insertEmbeds } = require('./lib/draftText');
const { collectDrafts } = require('./lib/draftFiles');
const { parseBlocks, findSlot, checkPlacement, singleNewlineBreaks, isBlockquoteSource } = require('../../extensions/table-tools/lib/pullquotePlacement');

const USAGE = `Usage: npm run place-pullquotes -- <draft.md | folder>... [--dry-run]

  Moves each pull quote card closer than three paragraphs to its sentence, or in
  its sentence's section when another section has a place for it.
  --dry-run   list the moves; change nothing`;

const ENTITIES = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'", '&apos;': "'" };

// Quote marks are folded to one: a card may set nested quotes as single
// (‘software engineer’) where the text has double (“software engineer”).
function normalize(text) {
  return text.replace(/[‘’“”"']/g, "'").replace(/\s+/g, ' ').trim();
}

function altOf(text) {
  const match = /\balt="([^"]*)"/.exec(text);
  return match ? match[1].replace(/&[#a-z0-9]+;/gi, e => ENTITIES[e] || e) : null;
}

// The line of the paragraph whose words contain the card's quote.
function sourceLineFor(lines, blocks, quote) {
  const wanted = normalize(quote);
  for (const block of blocks) {
    if (block.kind !== 'text' && block.kind !== 'quote') continue;
    const plain = normalize(toPlainText(lines.slice(block.start, block.end + 1).join(' ')));
    if (plain.includes(wanted)) return block.end;
  }
  return null;
}

// Returns { text, moves, unplaced, cardOnly, refused } for one draft's text.
// A card with no allowed place stays exactly where it is: the others are then
// placed again around it.
function placeCards(markdown) {
  const stuck = new Set();
  for (;;) {
    const result = placeOnce(markdown, stuck);
    const more = result.unplaced.filter(u => !stuck.has(u.start));
    if (!more.length) return result;
    for (const u of more) stuck.add(u.start);
  }
}

function placeOnce(markdown, stuck) {
  const eol = markdown.includes('\r\n') ? '\r\n' : '\n';
  let lines = markdown.split(/\r?\n/);
  const moves = [];
  const unplaced = [];
  const cardOnly = [];

  let blocks = parseBlocks(lines);
  if (!blocks.some(b => b.kind === 'card')) return { text: markdown, moves, unplaced, cardOnly };

  // 0. Paragraphs split by single newlines render as one: counting them would
  // put cards in the wrong place, so the draft is left alone.
  const breaks = singleNewlineBreaks(lines, blocks);
  if (breaks.length) {
    return {
      text: markdown, moves, unplaced, cardOnly,
      refused: `paragraphs split by single newlines (from line ${breaks[0] + 1}, ${breaks.length} in all): add blank lines between paragraphs first`
    };
  }

  // 1. Which cards break the rule.
  const wrong = [];
  for (const block of blocks.filter(b => b.kind === 'card')) {
    const embed = lines.slice(block.start, block.end + 1);
    const quote = altOf(embed.join('\n'));
    const source = quote && sourceLineFor(lines, blocks, quote);
    if (source === null || source === undefined) {
      // A line that exists only on its card cannot echo anything.
      cardOnly.push({ quote });
      continue;
    }
    if (isBlockquoteSource(lines, source)) continue; // a > quote's card stands in for it, right after it
    if (checkPlacement(lines, block.start, source).ok) continue;
    if (stuck.has(block.start)) unplaced.push({ quote, start: block.start, reason: 'no place far enough from its sentence; left where it was' });
    else wrong.push({ block, embed, quote });
  }
  if (!wrong.length) return { text: markdown, moves, unplaced, cardOnly };

  // 2. Take them out (with the blank line above each), last first.
  for (const { block } of [...wrong].sort((a, b) => b.block.start - a.block.start)) {
    const from = block.start > 0 && !lines[block.start - 1].trim() ? block.start - 1 : block.start;
    lines.splice(from, block.end - from + 1);
  }

  // 3. Put each back where the rule allows, keeping new cards apart.
  blocks = parseBlocks(lines);
  const placements = [];
  for (const card of wrong) {
    const source = sourceLineFor(lines, blocks, card.quote);
    const slot = source === null ? null : findSlot(lines, source, { blocks, reserved: placements.map(p => p.endLine) });
    if (!slot) {
      unplaced.push({ quote: card.quote, start: card.block.start }); // placeCards tries again without moving it
      continue;
    }
    placements.push({ endLine: slot.afterLine, embed: card.embed.join('\n') });
    moves.push({ quote: card.quote, between: slot.between, before: slot.before, sameSection: slot.sameSection });
  }
  return { text: insertEmbeds({ lines, eol }, placements), moves, unplaced, cardOnly };
}

function main(argv) {
  const dryRun = argv.includes('--dry-run');
  const targets = argv.filter(a => a !== '--dry-run');
  if (!targets.length || targets.some(a => a.startsWith('--'))) throw new Error(USAGE);
  const files = [];
  for (const target of targets.map(t => path.resolve(t))) {
    if (fs.statSync(target).isDirectory()) files.push(...collectDrafts(target, target).drafts);
    else files.push(target);
  }
  for (const file of files) {
    const before = fs.readFileSync(file, 'utf8');
    const { text, moves, unplaced, cardOnly, refused } = placeCards(before);
    const name = path.relative(process.cwd(), file);
    if (refused) {
      console.log(`${name}: left alone, ${refused}`);
      continue;
    }
    if (!moves.length && !unplaced.length && !cardOnly.length) continue;
    console.log(`${name}: ${moves.length} moved`);
    for (const m of moves) {
      console.log(`    ${m.between} paragraphs ${m.before ? 'before' : 'after'} its line${m.sameSection ? '' : ', another section'}: ${m.quote}`);
    }
    for (const u of unplaced) console.log(`    not moved (${u.reason}): ${u.quote}`);
    for (const c of cardOnly) console.log(`    card-only line, nothing to check (its words are not in the text): ${c.quote}`);
    if (!dryRun && text !== before) fs.writeFileSync(file, text);
  }
}

if (require.main === module) {
  try { main(process.argv.slice(2)); } catch (err) { console.error(err.message); process.exit(1); }
}

module.exports = { placeCards };

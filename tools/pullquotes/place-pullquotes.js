#!/usr/bin/env node
'use strict';

// Moves pull quote cards already in drafts so none sits within two paragraphs
// of the sentence it quotes (oat-standards sops/formatting/sop-pullquote-placement.md).
// Only the card's place changes: the card's markup and the draft's words stay
// as they are. A card that already meets the rule is left alone.

const fs = require('fs');
const path = require('path');
const { toPlainText, insertEmbeds } = require('./lib/draftText');
const { collectDrafts } = require('./lib/draftFiles');
const { parseBlocks, findSlot, checkPlacement } = require('../../extensions/table-tools/lib/pullquotePlacement');

const USAGE = `Usage: npm run place-pullquotes -- <draft.md | folder>... [--dry-run]

  Moves each pull quote card that sits within two paragraphs of its sentence.
  --dry-run   list the moves; change nothing`;

const ENTITIES = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'", '&apos;': "'" };

function normalize(text) {
  return text.replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/\s+/g, ' ').trim();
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

// Returns { lines, moves, unplaced } for one draft's text.
function placeCards(markdown) {
  const eol = markdown.includes('\r\n') ? '\r\n' : '\n';
  let lines = markdown.split(/\r?\n/);
  const moves = [];
  const unplaced = [];

  // 1. Which cards break the rule.
  let blocks = parseBlocks(lines);
  const wrong = [];
  for (const block of blocks.filter(b => b.kind === 'card')) {
    const embed = lines.slice(block.start, block.end + 1);
    const quote = altOf(embed.join('\n'));
    const source = quote && sourceLineFor(lines, blocks, quote);
    if (source === null || source === undefined) {
      unplaced.push({ quote, reason: 'its sentence is not in the draft' });
      continue;
    }
    if (!checkPlacement(lines, block.start, source).ok) wrong.push({ block, embed, quote });
  }
  if (!wrong.length) return { text: markdown, moves, unplaced };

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
      // Nowhere far enough: put it back where it was rather than lose it.
      unplaced.push({ quote: card.quote, reason: 'no place far enough from its sentence; left where it was' });
      placements.push({ endLine: blockEndBefore(lines, blocks, source ?? card.block.start), embed: card.embed.join('\n') });
      continue;
    }
    placements.push({ endLine: slot.afterLine, embed: card.embed.join('\n') });
    moves.push({ quote: card.quote, between: slot.between, before: slot.before, sameSection: slot.sameSection });
  }
  return { text: insertEmbeds({ lines, eol }, placements), moves, unplaced };
}

function blockEndBefore(lines, blocks, line) {
  const block = blocks.find(b => b.start <= line && line <= b.end);
  return block ? block.end : Math.min(line, lines.length - 1);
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
    const { text, moves, unplaced } = placeCards(before);
    const name = path.relative(process.cwd(), file);
    if (!moves.length && !unplaced.length) continue;
    console.log(`${name}: ${moves.length} moved`);
    for (const m of moves) {
      console.log(`    ${m.between} paragraphs ${m.before ? 'before' : 'after'} its line${m.sameSection ? '' : ', another section'}: ${m.quote}`);
    }
    for (const u of unplaced) console.log(`    not moved (${u.reason}): ${u.quote}`);
    if (!dryRun && text !== before) fs.writeFileSync(file, text);
  }
}

if (require.main === module) {
  try { main(process.argv.slice(2)); } catch (err) { console.error(err.message); process.exit(1); }
}

module.exports = { placeCards };

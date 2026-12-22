'use strict';

// Where a card goes. A card printed beside the sentence it quotes makes the
// reader read the same words twice, so it never sits within two paragraphs
// of its source. In order of preference it goes a few paragraphs before the
// line, in a different section, or well after.

const MIN_BETWEEN = 3; // paragraphs between card and source: "never within two"
const FEW_BEFORE = 5; // "a few paragraphs before"
const WELL_AFTER = 4;

const counts = block => block.kind === 'text' || block.kind === 'media';

// Every gap between two blocks where a card may go, as the block it follows.
// Not above the opening paragraph or in the series header, not under a
// heading, not between a lead-in and its list, not inside or in front of a run
// of parallel items, not touching an image, table, card or header line, not in
// the end matter.
// `bodyStart` is the first block holding a body sentence: taglines and
// bylines above it are the header, not the article.
function slotsOf(blocks, bodyStart = blocks.findIndex(b => b.kind === 'text' && !b.ended)) {
  let first = bodyStart;
  for (let k = 0; k < blocks.length / 2; k++) if (blocks[k].header) first = Math.max(first, k + 1);
  if (first === -1) return { slots: [], sectionOf: [] };
  const slots = [];
  let section = 0;
  const sectionOf = [];
  blocks.forEach(b => { if (b.kind === 'heading') section++; sectionOf.push(section); });
  for (let k = first; k < blocks.length; k++) {
    const here = blocks[k];
    const next = blocks[k + 1];
    if (here.ended || (next && next.ended && next.kind !== 'heading')) continue;
    if (here.kind === 'heading' || here.kind === 'hidden' || here.kind === 'media' || here.kind === 'rule') continue;
    if (here.leadIn) continue; // a line ending in a colon belongs with what follows it
    if (here.header || (next && next.header)) continue;
    // Not inside a run of parallel items, and not between a run and its intro.
    if (next && here.shape && here.shape === next.shape) continue;
    if (next && next.shape === 'short') continue; // a one-line punch belongs to what comes before it
    const after = blocks[k + 2];
    if (next && after && next.shape && next.shape !== 'short' && next.shape === after.shape) continue;
    if (next && next.kind === 'media') continue;
    slots.push({ after: k, line: here.end, words: here.words, section: sectionOf[k] });
  }
  return { slots, sectionOf };
}

// Paragraphs (text and media blocks) strictly between the source block and a
// card placed after block k.
function between(blocks, source, k) {
  const [from, to] = k >= source ? [source + 1, k] : [k + 1, source - 1];
  let n = 0;
  for (let i = from; i <= to; i++) if (counts(blocks[i])) n++;
  return n;
}

// The best slot for a card quoting a sentence in block `source`, or null.
function placeFor(blocks, source, layout = slotsOf(blocks)) {
  const { slots, sectionOf } = layout;
  let best = null;
  for (const slot of slots) {
    const n = between(blocks, source, slot.after);
    if (n < MIN_BETWEEN) continue;
    const before = slot.after < source;
    const otherSection = slot.section !== sectionOf[source];
    let tier;
    if (before && !otherSection && n <= FEW_BEFORE) tier = 0;
    else if (otherSection) tier = 1;
    else if (!before && n >= WELL_AFTER) tier = 2;
    else if (before) tier = 3;
    else tier = 4;
    const rank = [tier, n, before ? 0 : 1];
    if (!best || compare(rank, best.rank) < 0) {
      best = { ...slot, between: n, before, otherSection, rank };
    }
  }
  if (!best) return null;
  const { rank, ...place } = best;
  return place;
}

function compare(a, b) {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i];
  return 0;
}

module.exports = { slotsOf, placeFor, between, MIN_BETWEEN };

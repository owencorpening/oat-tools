'use strict';

// The pull quote placement rule (oat-standards
// sops/formatting/sop-pullquote-placement.md): a card never sits within two
// paragraphs of the sentence it quotes.

const assert = require('assert');
const { parseBlocks, findSlot, checkPlacement, isBlockquoteSource, singleNewlineBreaks } = require('../lib/pullquotePlacement');

const para = n => `Paragraph ${n} says something.`;
const CARD = '<figure>\n  <img class="oat-pullquote" src="https://x/a-pullquote-b.png" width="600" alt="x">\n</figure>';

// Build a draft from a list of items: numbers are paragraphs, strings are lines as given.
function draft(items) {
  return items.map(item => (typeof item === 'number' ? para(item) : item)).join('\n\n').split('\n');
}
const lineOf = (lines, n) => lines.indexOf(para(n));
// Index of the paragraph a card inserted after `afterLine` would follow.
const paragraphBefore = (lines, afterLine) => Number(/Paragraph (\d+)/.exec(lines[afterLine])[1]);

// The rule itself: whatever the draft, the chosen place has at least two
// whole paragraphs between the card and its sentence's paragraph.
function assertRule(lines, sourceLine, slot) {
  assert(slot, 'expected a place for the card');
  const out = lines.slice();
  out.splice(slot.afterLine + 1, 0, '', ...CARD.split('\n'));
  const shifted = sourceLine > slot.afterLine ? sourceLine + CARD.split('\n').length + 1 : sourceLine;
  const check = checkPlacement(out, slot.afterLine + 2, shifted);
  assert(check.ok, `card has only ${check.between} paragraphs between it and its sentence`);
  assert(check.between >= 3);
}

// 1. Never the paragraph right after (the Christmas Final bug), nor right before.
{
  const lines = draft(['# Title', 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  for (let n = 1; n <= 9; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (!slot) continue;
    assertRule(lines, lineOf(lines, n), slot);
    const after = paragraphBefore(lines, slot.afterLine);
    assert.notStrictEqual(after, n, `card for paragraph ${n} placed right after it`);
    assert.notStrictEqual(after, n - 1, `card for paragraph ${n} placed right before it`);
  }
}

// 2. Prefers a teaser a few paragraphs ahead, in another section.
{
  const lines = draft(['# Title', 1, 2, 3, 4, '## Two', 5, 6, 7, 8]);
  const slot = findSlot(lines, lineOf(lines, 6));
  assertRule(lines, lineOf(lines, 6), slot);
  assert.strictEqual(slot.before, true);
  assert.strictEqual(slot.sameSection, false);
  assert.strictEqual(paragraphBefore(lines, slot.afterLine), 2); // 3, 4 and 5 stand between
}

// 3. When nothing ahead works, it goes well after, still out of the section if it can.
{
  const lines = draft(['# Title', 1, 2, 3, '## Two', 4, 5, 6]);
  const slot = findSlot(lines, lineOf(lines, 1));
  assertRule(lines, lineOf(lines, 1), slot);
  assert.strictEqual(slot.before, false);
  assert.strictEqual(slot.sameSection, false);
}

// 4. A draft too short for the rule gets no place rather than a bad one.
{
  const lines = draft(['# Title', 1, 2, 3]);
  assert.strictEqual(findSlot(lines, lineOf(lines, 2)), null);
}

// 5. Never between a heading and its first line, never in Sources or the sign-off.
{
  const lines = draft(['# Title', 1, 2, 3, 4, 5, 6, '## Sources', 7, 8, 9, 10, '---', '*Where reasoning meets the real world.*']);
  for (let n = 1; n <= 6; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (!slot) continue;
    assert(slot.afterLine < lines.indexOf('## Sources'), `card for ${n} landed in Sources`);
    assert(!/^#/.test(lines[slot.afterLine]));
  }
}

// 5b. Never after a lead-in line ("What happened:") or inside a list.
{
  const lines = draft(['# Title', 1, 2, 3, '**What happened:**', '- one item here', '- two item here', '- three item', 4, 5, 6, 7]);
  for (let n = 1; n <= 7; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (!slot) continue;
    assert(!/:\**$/.test(lines[slot.afterLine]), `card for ${n} after a lead-in`);
    assert(!/^- (one|two)/.test(lines[slot.afterLine]), `card for ${n} inside a list`);
  }
}

// 6. Two cards never land side by side: an existing card and a reserved one both count.
{
  const lines = draft(['# Title', 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  const first = findSlot(lines, lineOf(lines, 6));
  const second = findSlot(lines, lineOf(lines, 7), { reserved: [first.afterLine] });
  assertRule(lines, lineOf(lines, 7), second);
  const gap = Math.abs(paragraphBefore(lines, first.afterLine) - paragraphBefore(lines, second.afterLine));
  assert(gap >= 2, 'two cards too close together');

  const withCard = draft(['# Title', 1, 2, 3, CARD, 4, 5, 6, 7, 8, 9, 10]);
  const slot = findSlot(withCard, lineOf(withCard, 7));
  assert.notStrictEqual(paragraphBefore(withCard, slot.afterLine), 4);
  assert.notStrictEqual(paragraphBefore(withCard, slot.afterLine), 3);
}

// 7. checkPlacement catches the echo the old commands made, and two paragraphs
// is still too close.
{
  const lines = draft(['# Title', 1, 2, 3, 4, CARD, 5]);
  const card = lines.findIndex(l => l.includes('oat-pullquote'));
  assert.strictEqual(checkPlacement(lines, card, lineOf(lines, 4)).ok, false);
  assert.strictEqual(checkPlacement(lines, card, lineOf(lines, 5)).ok, false);
  assert.strictEqual(checkPlacement(lines, card, lineOf(lines, 2)).ok, false, 'two paragraphs between is too close');
  assert.strictEqual(checkPlacement(lines, card, lineOf(lines, 1)).ok, true, 'one section only: three paragraphs is enough');
}

// 7b. The Christmas Final rule: in a draft with sections, the card goes in
// another section, even when a same-section teaser is nearer.
{
  const lines = draft(['# Title', 1, 2, 3, 4, 5, 6, 7, 8, '---', 9, 10, 11, 12]);
  const slot = findSlot(lines, lineOf(lines, 5));
  assertRule(lines, lineOf(lines, 5), slot);
  assert.strictEqual(slot.sameSection, false);

  const withCard = draft(['# Title', 1, 2, 3, 4, CARD, 5, 6, 7, 8, '---', 9, 10, 11]);
  const card = withCard.findIndex(l => l.includes('oat-pullquote'));
  assert.strictEqual(checkPlacement(withCard, card, lineOf(withCard, 8)).ok, false, 'same section fails when another has a place');
  // Two paragraphs after the rule are too few: nowhere outside, so it may stay (#175).
  const noRoom = draft(['# Title', 1, 2, 3, 4, CARD, 5, 6, 7, 8, '---', 9, 10]);
  assert.strictEqual(checkPlacement(noRoom, card, lineOf(noRoom, 8)).ok, true);
  assert.strictEqual(checkPlacement(withCard, card, lineOf(withCard, 9)).ok, true);
}

// 8. A > blockquote is the exception: its card stands in for it.
{
  const lines = draft(['# Title', 1, '> A quoted line from a source.', 2]);
  assert.strictEqual(isBlockquoteSource(lines, lines.indexOf('> A quoted line from a source.')), true);
  assert.strictEqual(isBlockquoteSource(lines, lineOf(lines, 1)), false);
}

// 9. Blocks: front matter skipped, multi-line paragraphs and cards are one block each.
{
  const lines = ['---', 'title: x', '---', '# T', '', 'One', 'still one.', '', ...CARD.split('\n'), '', 'Two.'];
  assert.deepStrictEqual(parseBlocks(lines).map(b => b.kind), ['heading', 'text', 'card', 'text']);
}

// Never in the series header: nothing before the first body paragraph
// (armand-bayou-protest put a card under the tagline).
{
  const lines = draft(['# Title', "*Exploring the hidden logic of everyday life.*", "*It's not activism. It's not theory. It's engineering.*", '---', 1, 2, 3, 4, 5, 6, 7, 8]);
  const first = lineOf(lines, 1);
  for (let n = 1; n <= 8; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (slot) assert(slot.afterLine >= first, `card for ${n} went into the header`);
  }
  assert(parseBlocks(lines).slice(0, 4).every(b => b.header));
  assert(!parseBlocks(lines)[4].header);
}

// Never directly after a rule, and the rule that opens the end matter is end
// matter (medi-ai-hearing put a card between that rule and its heading).
{
  const lines = draft([1, 2, 3, '---', 4, 5, 6, 7, 8, '---', '## ⚖️ Professional Standard of Practice', 'A note about the analysis.']);
  const rules = lines.map((l, i) => (l === '---' ? i : -1)).filter(i => i >= 0);
  for (let n = 1; n <= 8; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (!slot) continue;
    assert(!rules.includes(slot.afterLine), `card for ${n} placed right after a rule`);
    assert(slot.afterLine < rules[1], `card for ${n} placed in the end matter`);
  }
  const blocks = parseBlocks(lines);
  assert(blocks.find(b => b.start === rules[1]).endMatter);
  assert(!blocks.find(b => b.start === rules[0]).endMatter);
}

// Prose paragraphs split by single newlines (pipeline-lies) are found; a slip
// or two, run-in bold labels and short lines are not.
{
  const long = n => `Sentence ${n} goes on for long enough to be a whole paragraph of prose, the way a real draft paragraph runs on and on for a while.`;
  assert.deepStrictEqual(singleNewlineBreaks([long(1), long(2), long(3), long(4)]), [0, 1, 2]);
  assert.deepStrictEqual(singleNewlineBreaks([long(1), long(2), '', long(3), long(4)]), []);
  assert.deepStrictEqual(singleNewlineBreaks(['**The fire drill.**', long(1), '**The commute.**', long(2), '**Lunch.**', long(3)]), []);
  assert.deepStrictEqual(singleNewlineBreaks(['Why are children dying?', 'Unsafe water.', 'Who pays?', 'Nobody.']), []);
  assert.deepStrictEqual(singleNewlineBreaks([`${long(1)}  `, long(2), `${long(3)}  `, long(4), `${long(5)}  `, long(6)]), [], 'hard breaks are deliberate');
}

// Never inside a run of bold-led items, before a one-line punch, or touching a
// table; and checkPlacement flags a card already sitting in such a spot.
{
  const lines = draft(['# Title', 1, 2, 3, '**Stage 1.** The barge arrives at the port.', '**Stage 2.** Rail moves the water inland.', '**Stage 3.** Towers hold it.', 4, 'One ship.', 'One day.', 5, '| a | b |\n|---|---|\n| 1 | 2 |', 6, '---', 7, 8, 9, 10]);
  const at = text => lines.findIndex(l => l.startsWith(text));
  const bad = [at('**Stage 1.**'), at('**Stage 2.**'), lineOf(lines, 3), at('One ship.'), lineOf(lines, 4), lineOf(lines, 5), at('| 1 | 2 |')];
  for (const n of [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (slot) assert(!bad.includes(slot.afterLine), `card for ${n} after line ${slot.afterLine}: ${lines[slot.afterLine]}`);
  }
  const placed = draft(['# Title', 1, 2, 3, 4, '---', 5, 'One ship.', CARD, 'One day.', 6, 7]);
  const card = placed.findIndex(l => l.includes('oat-pullquote'));
  const check = checkPlacement(placed, card, lineOf(placed, 1));
  assert.strictEqual(check.ok, false);
  assert.match(check.problem, /punch/);
}

// Not beside series notes or blockquotes, not under an all-bold line.
{
  const lines = draft(['# Title', 1, 2, 3, '> A quoted example from the spec.', 4, '**The design variable is siting.**', 5, 6, '---', 7, 8, 9, '*Coming in Part 2: the worker transition.*', '**Read the full series:**', '---', '*Sign-off.*']);
  const at = text => lines.findIndex(l => l.startsWith(text));
  const bad = [lineOf(lines, 3), at('> A quoted'), at('**The design'), lineOf(lines, 9), at('*Coming in Part 2')];
  for (const n of [1, 2, 3, 4, 5, 6, 7, 8, 9]) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (slot) assert(!bad.includes(slot.afterLine), `card for ${n} after: ${lines[slot.afterLine]}`);
  }
}

// A short all-bold line heads what follows (oat-tools #150): a card may sit
// right above it, though never right under it.
{
  const placed = draft(['# Title', 1, 2, 3, 4, '---', 5, 6, CARD, '**Honest limits.**', '- War economies have beneficiaries.', '- Spillover is not automatic.', 7]);
  const card = placed.findIndex(l => l.includes('oat-pullquote'));
  assert.strictEqual(checkPlacement(placed, card, lineOf(placed, 1)).ok, true);
  const under = draft(['# Title', 1, 2, 3, 4, '---', 5, '**Honest limits.**', CARD, 6, 7]);
  const c2 = under.findIndex(l => l.includes('oat-pullquote'));
  assert.match(checkPlacement(under, c2, lineOf(under, 1)).problem, /all-bold/);
}

// A <!-- FIGURE: ... --> placeholder is a figure to come: no card beside it,
// and checkPlacement flags a card already there. Other comments take no part.
{
  const lines = draft(['# Title', 1, 2, 3, 4, '<!-- FIGURE: corridor map -->', '---', 5, 6, 7, 8]);
  const placeholder = lines.indexOf('<!-- FIGURE: corridor map -->');
  assert.strictEqual(parseBlocks(lines).find(b => b.start === placeholder).kind, 'other');
  for (let n = 1; n <= 8; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (slot) assert.notStrictEqual(slot.afterLine, lineOf(lines, 4), `card for ${n} beside the placeholder`);
  }
  const placed = draft(['# Title', 1, 2, 3, 4, CARD, '<!-- FIGURE: corridor map -->', '---', 5, 6, 7, 8]);
  const card = placed.findIndex(l => l.includes('oat-pullquote'));
  const check = checkPlacement(placed, card, lineOf(placed, 8));
  assert.strictEqual(check.ok, false);
  assert.match(check.problem, /image/);
  assert(!parseBlocks(draft([1, '<!-- note to self -->', 2])).some(b => b.kind === 'other'));
}

// Never between a list and the line that introduces it, colon or not
// ("Messy, but not absent." then its list, Water Part XI).
{
  const lines = draft(['# Title', 1, 2, 3, 4, '---', 'Messy, but not absent at all here.', '- one item here', '- two item here', 5, 6, 7]);
  const intro = lines.indexOf('Messy, but not absent at all here.');
  for (let n = 1; n <= 7; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (slot) assert.notStrictEqual(slot.afterLine, intro, `card for ${n} between the intro and its list`);
  }
}

// A <details> Sources block is end matter, like a Sources heading: with the
// rule that opens it, or with none, and whatever markup the summary has. One
// about anything else stays part of the body (oat-tools #159).
{
  const details = summary => `<details>\n<summary>${summary}</summary>\n\n- A source.\n\n</details>`;
  const after = ['A note about the series one.', 'A note about the series two.', 'A note about the series three.', 'A note about the series four.'];
  const check = (items, start, isEnd, label) => {
    const lines = draft(items);
    const from = lines.indexOf(start);
    for (const b of parseBlocks(lines)) {
      assert.strictEqual(b.endMatter, isEnd && b.start >= from, `${label}: line ${b.start}`);
    }
    const slots = [1, 2, 3, 4, 5].map(n => findSlot(lines, lineOf(lines, n))).filter(Boolean);
    assert.strictEqual(slots.some(slot => slot.afterLine >= from), !isEnd, `${label}: a card after it`);
  };
  const body = ['# Title', 1, 2, 3, 4, 5];
  for (const summary of ['Sources', '<strong>Sources</strong>', '📚 <b>Further reading</b>', 'References', '&nbsp;Works cited', 'Sources & rabbit holes — for the curious']) {
    check([...body, '---', details(summary), ...after], '---', true, `rule, ${summary}`);
    check([...body, details(summary), ...after], '<details>', true, `no rule, ${summary}`);
  }
  check([...body, '---\n' + details('Sources'), ...after], '---', true, 'rule with no blank line under it');
  check([...body, '---', '<details open>\n  <summary>\n    Sources\n  </summary>\n\n- A source.\n\n</details>', ...after], '---', true, 'summary over several lines');
  for (const summary of ['How the pump works', 'Where the sources disagree', 'Resources']) {
    check([...body, '---', details(summary), ...after], '---', false, `body, ${summary}`);
  }

  // A card already sitting after the block is flagged.
  const placed = draft([...body, '---', details('Sources'), after[0], CARD, after[1]]);
  const card = placed.findIndex(l => l.includes('oat-pullquote'));
  assert.match(checkPlacement(placed, card, lineOf(placed, 1)).problem, /end matter/);
}

// Never between two bold-labelled lists ("Phase 1" and its list, "Phase 2" and
// its list), blank line under the label or not. Above the first is fine.
for (const gap of ['\n\n', '\n']) {
  const phase = n => `**Phase ${n}: Work**${gap}- one item\n- two item`;
  const at = items => {
    const lines = draft(items);
    return checkPlacement(lines, lines.findIndex(l => l.includes('oat-pullquote')), lineOf(lines, 1));
  };
  assert.match(at(['# Title', 1, 2, 3, 4, '---', 5, phase(1), CARD, phase(2), 6]).problem, /bold-/);
  assert.strictEqual(at(['# Title', 1, 2, 3, 4, '---', 5, 6, CARD, phase(1), 7]).ok, true);
  const lines = draft(['# Title', 1, 2, 3, 4, '---', 5, phase(1), phase(2), 6, 7, 8]);
  for (let n = 1; n <= 8; n++) {
    const slot = findSlot(lines, lineOf(lines, n));
    if (slot) assert(!(lines[slot.afterLine] === '- two item' && /Phase 2/.test(lines[slot.afterLine + 2])), `card for ${n} between the phases`);
  }
}

// A teaser goes at most one section before its line. A rule with a heading
// under it is one step; a card after its line has no such limit.
{
  const items = ['# Title', 1, 2, 3, '---', '## Two', 4, 5, 6, '---', '## Three', 7, 8, 9];
  const lines = draft(items);
  const slot = findSlot(lines, lineOf(lines, 9));
  assert(slot.before && slot.afterLine > lines.indexOf('## Two'), 'teaser in the section before');
  const at = (after, source) => {
    const placed = draft(items.flatMap(x => (x === after ? [x, CARD] : [x])));
    return checkPlacement(placed, placed.findIndex(l => l.includes('oat-pullquote')), lineOf(placed, source));
  };
  assert.match(at(2, 8).problem, /more than one section before/);
  assert.strictEqual(at(4, 8).ok, true);
  assert.strictEqual(at(8, 1).ok, true);
}

console.log('pullquotePlacement tests passed');

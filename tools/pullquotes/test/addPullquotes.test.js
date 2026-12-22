'use strict';

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { parseDraft, toPlainText, hasPullquotes, insertEmbeds, splitSentences } = require('../lib/draftText');
const { resolveCandidates, chooseSpread, dropFailures } = require('../lib/pickQuotes');
const { collectDrafts, assetLocation } = require('../lib/draftFiles');
const { slotsOf, placeFor } = require('../lib/placeCards');
const { parseArgs, processDraft } = require('../add-pullquotes');

const reasons = md => Object.fromEntries(parseDraft(md).sentences.map(s => [s.text, s.reject]));

// Sentences
assert.deepStrictEqual(
  splitSentences('Dr. Smith built the U.S. grid. It failed. [1] Then it rained.'),
  ['Dr. Smith built the U.S. grid.', 'It failed. [1]', 'Then it rained.']
);
assert.strictEqual(toPlainText('**Water** is _never_ free\\! See [the map](https://x.org).'), 'Water is never free! See the map.');

// A figure needs a citation on its own sentence; an own-site link is not one.
const figures = reasons([
  'Rivers lose 40 percent of their water to leaks.',
  'Rivers lose 41 percent of their water to leaks.[^1]',
  'Rivers lose [42 percent](https://usgs.gov/x) of their water to leaks.',
  'Rivers lose [43 percent](https://owencorpening.substack.com/p/x) of their water to leaks.',
  'Eleven million people lost their water supply.'
].join('\n\n'));
assert.strictEqual(figures['Rivers lose 40 percent of their water to leaks.'], 'figure without a citation');
assert.strictEqual(figures['Rivers lose 41 percent of their water to leaks.'], null);
assert.strictEqual(figures['Rivers lose 42 percent of their water to leaks.'], null);
assert.strictEqual(figures['Rivers lose 43 percent of their water to leaks.'], 'figure without a citation');
assert.strictEqual(figures['Eleven million people lost their water supply.'], 'figure without a citation');

// Only body prose is offered.
const parsed = parseDraft([
  '---', 'title: "Not this line at all."', '---', '# Not this heading here.', '',
  '> Not this quoted block here.', '', '- Not this list item here.', '',
  '<details>', '', 'Not this hidden source line.', '', '</details>', '',
  '*Not this italic byline here.*', '', 'Only this sentence is body prose.', '',
  '## Sources', '', 'Not this source line either.'
].join('\n'));
assert.deepStrictEqual(parsed.sentences.map(s => s.text), ['Only this sentence is body prose.']);

// Picks come back as the draft's own words, or not at all.
const two = parseDraft('Pipes outlast the people who lay them. Budgets do not.\n\nThey never talk about the leaks.\n\nRivers lose 40 percent to leaks.');
const pick = (...ids) => ({ ids, score: 8 });
assert.deepStrictEqual(resolveCandidates(two, [pick(1, 2)]).map(c => c.text), []); // the payoff alone is under the minimum
assert.deepStrictEqual(resolveCandidates(two, [pick(1), pick(3), pick(4), pick(99), pick(1)]).map(c => c.text),
  ['Pipes outlast the people who lay them.']);

// Spacing and count
const at = (words, score) => ({ words, score, text: `${words}` });
const spread = (list, opts) => chooseSpread(list, { gap: 600, max: 4, ...opts }).map(c => c.words);
assert.deepStrictEqual(spread([at(0, 7), at(300, 9), at(600, 7), at(1200, 7)]), [0, 600, 1200]);
assert.deepStrictEqual(spread([0, 1, 2, 3, 4, 5].map(n => at(n * 600, 7))).length, 4);
assert.deepStrictEqual(spread([at(0, 9), at(700, 5)]), [0]);
assert.deepStrictEqual(spread([at(0, 9), at(700, 9)], { taken: [500] }), []);
assert.deepStrictEqual(
  dropFailures([{ text: 'We replaced them.' }, { text: 'Pipes leak.' }], [{ line: 1, word: 'them' }, { line: 2, word: 'they' }]).map(c => c.text),
  ['Pipes leak.']
);

// Placement: own block, one blank line each side, everything else untouched.
const source = 'One.\n\nTwo\nstill two.\n\nThree.\n';
const placed = insertEmbeds(parseDraft(source), [{ endLine: 3, embed: '<figure>\n</figure>' }]);
assert.strictEqual(placed, 'One.\n\nTwo\nstill two.\n\n<figure>\n</figure>\n\nThree.\n');

// Card placement: never within two paragraphs of the line it quotes.
{
  const para = name => /^P\d+\.$/.test(name) ? `${name} A paragraph long enough to read.` : name;
  const doc = ['# T', 'P0.', 'P1.', 'P2.', 'P3.', 'P4.', 'P5.', 'P6.', '## Two', 'P7.', 'P8.', '![chart](c.png)', 'P9.', 'P10.', '## Sources', 'S1.'].map(para).join('\n\n');
  const { blocks } = parseDraft(doc);
  const at = name => blocks.findIndex(b => doc.split('\n')[b.start] === para(name));
  const after = place => doc.split('\n')[blocks[place.after].start].split(' A paragraph')[0];
  // A few paragraphs before, nearest first.
  assert.strictEqual(after(placeFor(blocks, at('P6.'))), 'P2.');
  assert.deepStrictEqual([placeFor(blocks, at('P6.')).between, placeFor(blocks, at('P6.')).before], [3, true]);
  // Too early for "before" in its section: another section wins over "after".
  const early = placeFor(blocks, at('P1.'));
  assert.strictEqual(early.otherSection, true);
  assert.strictEqual(after(early), 'P7.');
  // Never under a heading, beside an image, or in the end matter.
  const slots = slotsOf(blocks).slots.map(s => after(s));
  assert(!slots.includes('# T') && !slots.includes('## Two') && !slots.includes('P8.') && !slots.includes('![chart](c.png)'));
  assert(!slots.includes('S1.'));
  // Every placement is at least three paragraphs from its line.
  for (const name of ['P0.', 'P3.', 'P7.', 'P10.']) {
    const place = placeFor(blocks, at(name));
    if (place) assert(place.between >= 3, name);
  }
  // Never between a lead-in and what it introduces.
  const lead = parseDraft('A.\n\nB.\n\nYou learn three things:\n\n**One.** x\n\nC.\n\nD.');
  assert(!slotsOf(lead.blocks).slots.some(s => s.after === 2));
  // Nothing above the first body sentence.
  assert(!slotsOf(lead.blocks, 2).slots.some(s => s.after < 2));
  // Not in the header, not inside or in front of a series.
  const series = parseDraft(['Exploring the hidden logic of things.', "It's not activism. It's not theory. It's engineering.",
    'Open with a paragraph of some length.', 'Three facts follow from that here.', '**One.** a b c d e', '**Two.** a b c d e', '**Three.** a b c d e',
    'One ship.', 'One day.', 'Close with a paragraph of some length.'].join('\n\n'));
  const open = slotsOf(series.blocks, 0).slots.map(s => s.after);
  assert.deepStrictEqual(open, [2, 8, 9]);
  // Not between a rule and the heading under it.
  const ruled = parseDraft('A paragraph of some length.\n\n---\n\n## Next\n\nAnother paragraph of some length.');
  assert.deepStrictEqual(slotsOf(ruled.blocks, 0).slots.map(s => s.after), [0, 3]);
  // A two-paragraph draft has nowhere to put a card.
  const short = parseDraft('A one.\n\nA two.');
  assert.strictEqual(placeFor(short.blocks, 1), null);
}

// Both generations of card count as existing pull quotes; other images do not.
assert(hasPullquotes('<img class="oat-pullquote" src="x.png">'));
assert(hasPullquotes('<img src="https://x/standalone/seq/pullquote-usbc.png" width="700">'));
assert(hasPullquotes('<img src="https://x/standalone/u/blockquotes/blockquote-01.png">'));
assert(!hasPullquotes('<img src="https://x/chart.png" alt="not a pullquote-">'));

// Asset folders match the ones already in oat-assets.
const where = file => assetLocation(path.join('/d', file), '/d');
assert.deepStrictEqual(where('water-series/part-12-x/water-doctrine-part-12-x.md'), { dir: 'generated/water-series/part-12', prefix: 'part12' });
assert.deepStrictEqual(where('water-series/implementations/baja/water-baja-part-01-smr.md'),
  { dir: 'generated/water-series/water-baja-part-01-smr', prefix: 'water-baja-part-01-smr' });
assert.deepStrictEqual(where('CNG/cng-part-06-california/cng-part-06-california.md'), { dir: 'generated/CNG/part-06', prefix: 'part06' });
assert.strictEqual(where('family-history/christmasFinal.md').dir, 'generated/family-history/christmas-final');

assert.throws(() => parseArgs(['--variant=pink', 'x.md']), /light or navy/);
assert.throws(() => parseArgs([]), /Usage/);

(async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'pullquotes-test-'));
  try {
    const filler = 'filler '.repeat(620).trim();
    const text = `Pipes outlast the people who lay them.\n\nOne more words go here.\n\nTwo more words go here.\n\nThree more words go here.\n\n- ${filler}\n\nFour more words go here.\n\nFive more words go here.\n\nEvery leak is a decision somebody postponed.\n`;
    const draft = path.join(root, 'leaks.md');
    fs.writeFileSync(draft, text);
    fs.writeFileSync(path.join(root, 'leaks-carousel.md'), 'x');
    fs.writeFileSync(path.join(root, 'later_stub.md'), 'x');
    fs.writeFileSync(path.join(root, 'notes.md'), 'x');
    fs.writeFileSync(path.join(root, '.pullquoteignore'), '# notes\nnotes.md\n');
    const found = collectDrafts(root, root);
    assert.deepStrictEqual(found.drafts, [draft]);
    assert.strictEqual(found.leftOut.length, 3);

    const sop = path.join(root, 'sop.txt');
    fs.writeFileSync(sop, 'sop');
    const options = { ...parseArgs([draft, '--dry-run']), draftsRoot: root, assets: root, sop, cache: path.join(root, 'cache') };
    const rendered = [];
    let asked = 0;
    const deps = {
      ask: async ({ userText }) => { asked++; return userText.includes('ARTICLE START') ? '[{"ids":[1],"score":8},{"ids":[7],"score":8}]' : '[]'; },
      render: async (quote, variant, png) => rendered.push(png)
    };
    const planned = await processDraft(draft, options, deps);
    assert.strictEqual(planned.status, 'planned');
    assert.strictEqual(fs.readFileSync(draft, 'utf8'), text, 'a dry run changes nothing');
    assert.strictEqual(rendered.length, 0);

    const vetoed = await processDraft(draft, { ...options, not: ['Every leak'] }, deps);
    assert.strictEqual(vetoed.status, 'skipped');

    const added = await processDraft(draft, { ...options, dryRun: false }, deps);
    assert.strictEqual(asked, 2, 'the real run reuses the dry run\'s picks');
    assert.deepStrictEqual(added.quotes.map(q => q.text), planned.quotes.map(q => q.text));
    assert.strictEqual(rendered.length, 2);
    const after = fs.readFileSync(draft, 'utf8');
    // The opening line's card goes well after it; the closing line's goes
    // a few paragraphs before it. Neither sits beside its own line.
    assert(after.startsWith('Pipes outlast the people who lay them.\n\nOne more words go here.\n\nTwo more words go here.\n\nThree more words go here.\n\n<figure>'));
    assert(after.includes('Three more words go here.\n\n<figure>\n  <img class="oat-pullquote" src="https://raw.githubusercontent.com/owencorpening/oat-assets/main/generated/standalone/leaks/leaks-pullquote-everyLeakIsADecisionSomebody.png"'));
    assert(after.includes('filler\n\n<figure>\n  <img class="oat-pullquote" src="https://raw.githubusercontent.com/owencorpening/oat-assets/main/generated/standalone/leaks/leaks-pullquote-pipesOutlastThePeopleWhoLay.png" width="600" alt="Pipes outlast the people who lay them.">\n</figure>\n\nFour more words go here.'));

    const again = await processDraft(draft, { ...options, dryRun: false }, deps);
    assert.strictEqual(again.reason, 'already has pull quotes');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
  console.log('addPullquotes tests passed');
})().catch(err => { console.error(err); process.exit(1); });

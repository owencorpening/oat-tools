'use strict';

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { parseDraft, toPlainText, hasPullquotes, insertEmbeds, splitSentences } = require('../lib/draftText');
const { resolveCandidates, chooseSpread, dropFailures } = require('../lib/pickQuotes');
const { collectDrafts, assetLocation } = require('../lib/draftFiles');
const { parseArgs, processDraft } = require('../add-pullquotes');
const { checkPlacement } = require('../../../extensions/table-tools/lib/pullquotePlacement');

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
// Nothing after a <details> Sources block is offered; after any other one it is.
const afterDetails = summary => parseDraft(
  `Pipes outlast the people who lay them.\n\n---\n\n<details>\n<summary>${summary}</summary>\n\n- A source.\n\n</details>\n\nThis note follows the block.`
).sentences.length;
assert.strictEqual(afterDetails('Sources'), 1);
assert.strictEqual(afterDetails('How a pump works'), 2);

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
    const text = `Pipes outlast the people who lay them.\n\n*Aside a runs on for a while.*\n\n*Aside b runs on for a while.*\n\n*Aside c runs on for a while.*\n\n- ${filler}\n\n## Later\n\n*Aside d runs on for a while.*\n\n*Aside e runs on for a while.*\n\nEvery leak is a decision somebody postponed.\n\n*Aside f runs on for a while.*\n\n*Aside g runs on for a while.*\n\n*Aside h runs on for a while.*\n`;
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
      ask: async ({ userText }) => { asked++; return userText.includes('ARTICLE START') ? '[{"ids":[1],"score":8},{"ids":[2],"score":8}]' : '[]'; },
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
    // Never beside its line (sop-pullquote-placement.md): three paragraphs
    // stand between, and each card is in the other section.
    const sectionOf = (all, i) => all.slice(0, i).filter(l => l.startsWith('## ')).length;
    const lines = after.split('\n');
    for (const quote of ['Pipes outlast', 'Every leak']) {
      const card = lines.findIndex(l => l.includes('oat-pullquote') && l.includes(`alt="${quote}`));
      const source = lines.findIndex(l => l.startsWith(quote));
      assert(checkPlacement(lines, card, source).ok, `${quote} card is beside its line`);
      assert.notStrictEqual(sectionOf(lines, card), sectionOf(lines, source), `${quote} card is in its own section`);
    }

    // A draft with no place far enough from the line gets no card at all.
    const short = path.join(root, 'short.md');
    fs.writeFileSync(short, `Pipes outlast the people who lay them.\n\n- ${filler}\n\nEvery leak is a decision somebody postponed.\n`);
    const none = await processDraft(short, { ...options, dryRun: false }, deps);
    assert.strictEqual(none.status, 'skipped');
    assert(!fs.readFileSync(short, 'utf8').includes('oat-pullquote'));

    const again = await processDraft(draft, { ...options, dryRun: false }, deps);
    assert.strictEqual(again.reason, 'already has pull quotes');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
  console.log('addPullquotes tests passed');
})().catch(err => { console.error(err); process.exit(1); });

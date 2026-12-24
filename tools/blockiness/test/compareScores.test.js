const test = require('node:test');
const assert = require('node:assert');
const { ranks, compare, table } = require('../compare-scores');

test('equal scores share a rank', () => {
  assert.deepStrictEqual(ranks([50, 90, 50, 10]), [2, 1, 2, 4]);
});

test('rows are in new-rank order, with both lines marked', () => {
  const docs = { 'long.md': Array(400).fill('word').join(' '), 'short.md': Array(300).fill('word').join(' ') };
  const rows = compare(['short.md', 'long.md'], (f) => docs[f], (md, f) => ({ blockinessScore: f === 'short.md' ? 200 : 100 }));
  assert.deepStrictEqual(rows.map((r) => [r.file, r.newRank, r.oldRank, r.run]), [['long.md', 1, 2, 400], ['short.md', 2, 1, 300]]);
  const text = table(rows);
  assert.match(text, /400 \*\*FAIL\*\* \| 400 pass \| `long\.md`/);
  assert.match(text, /300 pass \| 300 pass \| `short\.md`/);
});

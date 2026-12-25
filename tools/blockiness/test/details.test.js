'use strict';
// A collapsed <details> block is one break, not a run of prose.
const assert = require('assert');
const { parseBlocks, scoreFile } = require('../blockiness-report');

const words = (n, w = 'word') => Array(n).fill(w).join(' ');

// 120 words of prose, then a <details> block holding 3 x 150 words, then 120 more.
const md = [
  words(120),
  '<details>\n<summary>Sources</summary>',
  words(150), words(150), words(150),
  '</details>',
  words(120),
].join('\n\n');

const blocks = parseBlocks(md);
assert.deepStrictEqual(blocks.map((b) => b.type), ['text', 'details', 'text']);
assert.strictEqual(blocks[1].startLine, 3);
assert.strictEqual(blocks[2].startLine, 14, 'line numbers keep counting through the block');

const r = scoreFile(md, 'x.md');
assert.strictEqual(r.longestUnbrokenStretch.words, 120, 'the details block breaks the run and adds none of its words');

// Without <details>, the same paragraphs are one 690-word run.
const plain = md.replace(/<\/?details>\n?|<summary>Sources<\/summary>/g, '');
assert.ok(scoreFile(plain, 'x.md').longestUnbrokenStretch.words > 600);

// An unclosed <details> still counts as collapsed to the end of the file.
const open = parseBlocks([words(10), '<details>', words(400)].join('\n\n'));
assert.deepStrictEqual(open.map((b) => b.type), ['text', 'details']);

console.log('blockiness details tests passed');
require('assert').strictEqual(1, 2, 'broken on purpose: JavaScript');

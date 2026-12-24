const test = require('node:test');
const assert = require('node:assert');
const { scoreFile, classifyBlock, imageGapsForFile } = require('../blockiness-report');

const words = (n) => Array(n).fill('word').join(' ');
const run = (md) => scoreFile(md, 'a.md', '>>').longestUnbrokenStretch;

test('an HTML comment is not prose, even with blank lines or a heading in it', () => {
  const md = `${words(10)}\n\n<!-- STATUS\n## Status\n\n${words(50)}\n\n- note -->\n\n${words(5)}`;
  assert.deepStrictEqual(run(md), { words: 15, paragraphs: 2 });
  assert.strictEqual(scoreFile(md, 'a.md', '>>').headingCount, 0);
});

test('text next to a comment still counts', () => {
  assert.strictEqual(run(`${words(3)} <!-- why --> ${words(4)}`).words, 7);
});

test('an image inside a comment does not end an image-free run', () => {
  const md = `${words(10)}\n\n<!--\n<img src="x.png">\n-->\n\n${words(5)}`;
  assert.strictEqual(imageGapsForFile(md, 'a.md').longestImageFreeRun, 15);
});

test('an <img or <figure alone on its line is an image', () => {
  assert.strictEqual(classifyBlock('<img  \n  src="x.png"\n  width="600">'), 'image');
  assert.strictEqual(classifyBlock('<figure\n  id="a">\n<img class="oat-pullquote" src="x.png"></figure>'), 'pullquote');
});

'use strict';

// The Fallacy Detector page's file reader (static/tools/fallacy-detector/transcript.js).
// fixtures/fallacy-transcript-cases.json holds the inputs of oat-fallacy-detector's
// tests/test_transcript.py and a few more, with what its Python code answers
// (null: "nothing to check"), written 2026-12-24 from commit bbab158.

const test = require('node:test');
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const PAGE = path.join(__dirname, '..', 'static', 'tools', 'fallacy-detector');
const { parseTranscript, readFile, firstPart, TranscriptError, MAX_BYTES } = require(path.join(PAGE, 'transcript.js'));
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'fallacy-transcript-cases.json'), 'utf8'));

const file = (name, data) => new File([data], name);
const problem = (promise) => promise.then(() => assert.fail('it was read'), (e) => {
  assert.ok(e instanceof TranscriptError, String(e));
  return e.message;
});

for (const c of cases) {
  test(`same as the Python code: ${c.name}`, () => {
    const bytes = new Uint8Array(Buffer.from(c.bytes, 'base64'));
    if (c.text === null) assert.throws(() => parseTranscript(bytes, c.captions), TranscriptError);
    else assert.strictEqual(parseTranscript(bytes, c.captions), c.text);
  });
}

test('the ending decides whether a file must be captions', async () => {
  assert.strictEqual(await readFile(file('Notes.TXT', 'just words')), 'just words');
  assert.strictEqual(await readFile(file('notes', 'just words')), 'just words');
  assert.strictEqual(await problem(readFile(file('talk.srt', 'just words'))), 'has no captions with text in it.');
});

test('files that can\'t be used say why', async () => {
  assert.strictEqual(await problem(readFile(file('a.txt', ''))), 'is empty.');
  assert.strictEqual(await problem(readFile(file('a.txt', ' \n'))), 'has no words to check.');
  assert.strictEqual(await problem(readFile(file('a.pdf', '%PDF-1.7'))), "isn't a .txt, .srt or .vtt file.");
  assert.match(await problem(readFile(file('a.txt', new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0, 1])))), /isn't plain text/);
  assert.match(await problem(readFile(file('a.txt', new Uint8Array([0x43, 0x61, 0x66, 0xe9])))), /UTF-8/, 'Latin-1');
  assert.match(await problem(readFile(file('a.txt', new Uint8Array(MAX_BYTES + 1)))), /too big \(5\.0 MB\)/);
  assert.match(await problem(readFile({ name: 'folder', size: 0, arrayBuffer: () => Promise.reject(new Error('x')) })), /couldn't be opened/);
});

test('the first part ends at a line, sentence or word, and never over the limit', () => {
  assert.strictEqual(firstPart('short', 100), 'short');
  const words = 'word '.repeat(50);
  assert.strictEqual(firstPart(words, 98), 'word '.repeat(19).trim());
  assert.strictEqual(firstPart('a'.repeat(92) + '. ' + 'b'.repeat(50), 100), 'a'.repeat(92) + '.');
  assert.strictEqual(firstPart('a'.repeat(91) + '\nb. c d e f g h', 100), 'a'.repeat(91));
  assert.strictEqual(firstPart('a'.repeat(200), 100).length, 100);
  assert.strictEqual(firstPart('a'.repeat(99) + '😀'.repeat(9), 100), 'a'.repeat(99), 'no half emoji');
  assert.strictEqual(firstPart('a'.repeat(100) + ' b', 100).length, 100);
});

test('the page loads the reader and has no other way to send a file', () => {
  const html = fs.readFileSync(path.join(PAGE, 'index.html'), 'utf8');
  assert.ok(/<script src="transcript\.js\?v=\d+"><\/script>/.test(html));
  assert.strictEqual(html.match(/\bfetch\(/g).length, 1, 'one request: Analyze');
  assert.ok(!/fetch|XMLHttpRequest|sendBeacon|https?:/.test(fs.readFileSync(path.join(PAGE, 'transcript.js'), 'utf8')));
});

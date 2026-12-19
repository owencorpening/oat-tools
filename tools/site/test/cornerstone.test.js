'use strict';

// The home page's cornerstone swap (lib/cornerstone.js). The pick is tested
// directly; the page script runs against a small stand-in DOM.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { VARIANTS, FILES, ALT, LAST_KEY, SCRIPT, chooseCornerstone, heroHtml } = require('../lib/cornerstone');

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

const ids = VARIANTS.map((v) => v.id);
const RANDS = Array.from({ length: 20 }, (_, i) => i / 20);
const picks = (o) => new Set(RANDS.map((rand) => chooseCornerstone(VARIANTS, { ...o, rand }).id));

test('never the same variant twice in a row, and every other one can come up', () => {
  for (const last of [null, ...ids]) {
    const got = picks({ month: 1, day: 10, last, override: null });
    assert.ok(!got.has(last), `repeated ${last}`);
    assert.deepStrictEqual([...got].sort(), ids.filter((id) => id !== last).sort(), `after ${last}`);
  }
});

test('snow only from Dec 1 to Feb 28', () => {
  const inSeason = [[12, 1], [12, 31], [1, 15], [2, 28]];
  const outOfSeason = [[11, 30], [2, 29], [3, 1], [7, 4]];
  for (const [month, day] of inSeason) assert.ok(picks({ month, day, last: null }).has('snow'), `${month}/${day}`);
  for (const [month, day] of outOfSeason) {
    const got = picks({ month, day, last: null });
    assert.ok(!got.has('snow'), `${month}/${day}`);
    assert.deepStrictEqual([...got].sort(), ['day', 'neon', 'spotlight', 'storm']);
  }
});

test('?cornerstone=name shows that variant in any season, even if it was the last one', () => {
  assert.strictEqual(chooseCornerstone(VARIANTS, { month: 7, day: 4, last: 'snow', override: 'snow', rand: 0 }).id, 'snow');
  assert.strictEqual(chooseCornerstone(VARIANTS, { month: 7, day: 4, last: 'day', override: 'day', rand: 0 }).id, 'day');
  assert.notStrictEqual(chooseCornerstone(VARIANTS, { month: 7, day: 4, last: 'day', override: 'bogus', rand: 0 }).id, 'day', 'unknown name falls back to a random pick');
});

// A stand-in for the few DOM calls the script makes.
function el(tag, attrs = {}) {
  return {
    tag, attrs: { ...attrs }, children: [], classes: new Set(), dataset: {},
    get alt() { return this.attrs.alt; },
    set className(c) { this.classes = new Set(c.split(' ')); },
    get classList() { const s = this.classes; return { add: (c) => s.add(c) }; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    appendChild(c) { this.children.push(c); },
    replaceChildren(...c) { this.children = c; },
    querySelector(sel) { return this.children.find((c) => c.tag === sel) || null; }
  };
}
function run({ search = '', stored = null, reduce = false, month = 7, rand = 0 }) {
  const img = el('img', { src: 'brand/cornerstone.jpg', alt: ALT });
  const fig = el('figure'); fig.children = [img];
  const store = new Map(stored ? [[LAST_KEY, stored]] : []);
  const RealDate = Date;
  const ctx = {
    document: { getElementById: (id) => (id === 'cornerstone' ? fig : null), createElement: (t) => el(t) },
    location: { search }, URLSearchParams,
    window: { localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) } },
    matchMedia: (q) => ({ matches: reduce && q.includes('reduce') }),
    Date: class extends RealDate { constructor() { super(2026, month - 1, 10); } },
    Math: Object.create(Math, { random: { value: () => rand } })
  };
  vm.runInNewContext(SCRIPT, ctx);
  return { fig, store };
}

test('the page script swaps in a video variant with its still as poster', () => {
  const { fig, store } = run({ search: '?cornerstone=storm' });
  const [video, still] = fig.children;
  assert.strictEqual(video.tag, 'video');
  for (const a of ['autoplay', 'muted', 'loop', 'playsinline']) assert.ok(a in video.attrs, a);
  assert.strictEqual(video.attrs.poster, 'brand/cornerstone-storm.jpg');
  assert.strictEqual(video.attrs['aria-label'], ALT);
  assert.deepStrictEqual(video.children[0].attrs, { src: 'brand/cornerstone-storm.mp4', type: 'video/mp4' });
  assert.strictEqual(still.attrs.src, 'brand/cornerstone-storm.jpg');
  assert.strictEqual(still.attrs.alt, ALT);
  assert.ok(still.classes.has('still') && fig.classes.has('hero-motion'));
  assert.strictEqual(store.size, 0, 'a test override is not remembered');
});

test('under reduced motion a video variant shows only its still', () => {
  const { fig } = run({ search: '?cornerstone=snow', reduce: true });
  assert.strictEqual(fig.children.length, 1);
  assert.strictEqual(fig.children[0].tag, 'img');
  assert.strictEqual(fig.children[0].attrs.src, 'brand/cornerstone-snow.jpg');
});

test('a random pick is remembered, and the next visit picks another', () => {
  const first = run({ rand: 0 });
  const id = first.store.get(LAST_KEY);
  assert.strictEqual(id, 'day');
  assert.strictEqual(first.fig.children[0].attrs.src, 'brand/cornerstone.jpg', 'day leaves the HTML as it is');
  const second = run({ stored: id, rand: 0 });
  assert.notStrictEqual(second.store.get(LAST_KEY), id);
  assert.strictEqual(second.fig.dataset.variant, second.store.get(LAST_KEY));
});

test('the HTML shows the day photo; the script is inline and asks for nothing outside', () => {
  const html = heroHtml();
  assert.ok(html.startsWith(`<figure class="hero" id="cornerstone"><img src="brand/cornerstone.jpg" alt="${ALT}" width="1200" height="800"></figure>`));
  assert.ok(!/https?:|import\(|fetch\(|XMLHttpRequest|\.innerHTML/.test(SCRIPT), 'no outside requests, no HTML strings');
  assert.strictEqual((html.match(/<\/script/g) || []).length, 1);
});

test('every variant file is committed', () => {
  for (const f of FILES) assert.ok(fs.existsSync(path.join(__dirname, '..', 'brand', f)), f);
});

let failed = 0;
for (const t of tests) {
  try { t.fn(); console.log(`  ok  ${t.name}`); } catch (err) {
    failed++;
    console.log(`  FAIL ${t.name}\n       ${err.message.split('\n').join('\n       ')}`);
  }
}
if (failed) {
  console.error(`cornerstone: ${failed} of ${tests.length} failed`);
  process.exit(1);
}
console.log(`cornerstone tests passed (${tests.length})`);

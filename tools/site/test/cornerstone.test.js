'use strict';

// The home page's cornerstone swap (lib/cornerstone.js). The pick is tested
// directly; the page script runs against a small stand-in DOM.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const os = require('os');
const { ALT, LAST_KEY, loadCornerstone, chooseCornerstone, cornerstoneScript, heroHtml } = require('../lib/cornerstone');

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

const { variants: VARIANTS } = loadCornerstone();
const SCRIPT = cornerstoneScript(VARIANTS);
const ids = VARIANTS.map((v) => v.id);
const RANDS = Array.from({ length: 40 }, (_, i) => i / 40);
const picks = (o, variants = VARIANTS) => new Set(RANDS.map((rand) => chooseCornerstone(variants, { ...o, rand }).id));

// A throwaway brand/cornerstone/ folder: day.jpg is copied from the real one.
const DAY = fs.readFileSync(path.join(loadCornerstone().dir, 'day.jpg'));
const made = [];
function folder(files) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-cornerstone-'));
  made.push(dir);
  for (const [name, body] of Object.entries({ 'day.jpg': DAY, ...files })) if (body !== null) fs.writeFileSync(path.join(dir, name), body);
  return dir;
}

test('the folder is the list: day first, then the rest, videos where an mp4 sits beside the still', () => {
  assert.deepStrictEqual(ids, ['day', 'drone', 'neon', 'snow', 'spotlight', 'storm']);
  assert.deepStrictEqual(VARIANTS.filter((v) => v.video).map((v) => v.id), ['drone', 'snow', 'spotlight', 'storm']);
  for (const v of VARIANTS) assert.deepStrictEqual([v.width, v.height], [1200, 800], v.id);
  assert.deepStrictEqual(VARIANTS.find((v) => v.id === 'snow').season, [1201, 228]);
});

test('dropping files in adds a variant: a still, a video, a seasonal one', () => {
  const dir = folder({ 'fog.jpg': DAY, 'rain.jpg': DAY, 'rain.mp4': 'x', 'pumpkin.jpg': DAY, 'seasons.json': '{"pumpkin": ["10-15", "10-31"]}' });
  const { variants, files } = loadCornerstone(dir);
  assert.deepStrictEqual(variants.map((v) => v.id), ['day', 'fog', 'pumpkin', 'rain']);
  assert.strictEqual(variants.find((v) => v.id === 'rain').video, 'rain.mp4');
  assert.ok(!files.includes('seasons.json'));
  assert.ok(picks({ month: 10, day: 20, last: null }, variants).has('pumpkin'));
  assert.ok(!picks({ month: 11, day: 1, last: null }, variants).has('pumpkin'));
  assert.ok(!picks({ month: 10, day: 14, last: null }, variants).has('pumpkin'));
});

test('a folder mistake fails the build instead of dropping a variant', () => {
  const bad = [
    [{ 'day.jpg': null }, /day\.jpg is missing/],
    [{ 'fog.mp4': 'x' }, /fog\.mp4 has no still/],
    [{ 'Fog Night.jpg': DAY }, /isn't <name>/],
    [{ 'fog.gif': DAY }, /isn't <name>/],
    [{ 'fog.jpg': DAY, 'fog.png': DAY }, /two stills/],
    [{ 'seasons.json': '{"fog": ["12-01", "02-28"]}' }, /names fog, which has no files/],
    [{ 'fog.jpg': DAY, 'seasons.json': '{"fog": ["Dec 1", "Feb 28"]}' }, /MM-DD/],
    [{ 'seasons.json': '{"day": ["12-01", "02-28"]}' }, /can't have a season/],
    [{ 'fog.jpg': 'not an image' }, /can't read the size/]
  ];
  for (const [files, re] of bad) assert.throws(() => loadCornerstone(folder(files)), re, JSON.stringify(Object.keys(files)));
});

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
    assert.deepStrictEqual([...got].sort(), ids.filter((id) => id !== 'snow').sort());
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
  const img = el('img', { src: 'brand/cornerstone/day.jpg', alt: ALT });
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
  assert.strictEqual(video.attrs.poster, 'brand/cornerstone/storm.jpg');
  assert.strictEqual(video.attrs['aria-label'], ALT);
  assert.deepStrictEqual(video.children[0].attrs, { src: 'brand/cornerstone/storm.mp4', type: 'video/mp4' });
  assert.strictEqual(still.attrs.src, 'brand/cornerstone/storm.jpg');
  assert.strictEqual(still.attrs.alt, ALT);
  assert.ok(still.classes.has('still') && fig.classes.has('hero-motion'));
  assert.strictEqual(store.size, 0, 'a test override is not remembered');
});

test('under reduced motion a video variant shows only its still', () => {
  const { fig } = run({ search: '?cornerstone=snow', reduce: true });
  assert.strictEqual(fig.children.length, 1);
  assert.strictEqual(fig.children[0].tag, 'img');
  assert.strictEqual(fig.children[0].attrs.src, 'brand/cornerstone/snow.jpg');
});

test('a random pick is remembered, and the next visit picks another', () => {
  const first = run({ rand: 0 });
  const id = first.store.get(LAST_KEY);
  assert.strictEqual(id, 'day');
  assert.strictEqual(first.fig.children[0].attrs.src, 'brand/cornerstone/day.jpg', 'day leaves the HTML as it is');
  const second = run({ stored: id, rand: 0 });
  assert.notStrictEqual(second.store.get(LAST_KEY), id);
  assert.strictEqual(second.fig.dataset.variant, second.store.get(LAST_KEY));
});

test('the HTML shows the day photo; the script is inline and asks for nothing outside', () => {
  const html = heroHtml(VARIANTS);
  assert.ok(html.startsWith(`<figure class="hero" id="cornerstone"><img src="brand/cornerstone/day.jpg" alt="${ALT}" width="1200" height="800"></figure>`));
  assert.ok(!/https?:|import\(|fetch\(|XMLHttpRequest|\.innerHTML/.test(SCRIPT), 'no outside requests, no HTML strings');
  assert.strictEqual((html.match(/<\/script/g) || []).length, 1);
});

let failed = 0;
for (const t of tests) {
  try { t.fn(); console.log(`  ok  ${t.name}`); } catch (err) {
    failed++;
    console.log(`  FAIL ${t.name}\n       ${err.message.split('\n').join('\n       ')}`);
  }
}
for (const d of made) fs.rmSync(d, { recursive: true, force: true });
if (failed) {
  console.error(`cornerstone: ${failed} of ${tests.length} failed`);
  process.exit(1);
}
console.log(`cornerstone tests passed (${tests.length})`);

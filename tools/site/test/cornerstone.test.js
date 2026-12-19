'use strict';

// The home page's rotating cornerstone hero (lib/cornerstone.js).

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { VARIANTS, FILES, ALT, pickCornerstone, heroHtml, localDate, dayOfYear } = require('../lib/cornerstone');

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

function datesOf(year) {
  const out = [];
  for (let t = Date.UTC(year, 0, 1); t < Date.UTC(year + 1, 0, 1); t += 86400000) out.push(new Date(t).toISOString().slice(0, 10));
  return out;
}

test('the same day always gives the same variant', () => {
  for (const d of ['2026-03-14', '2026-12-18', '2027-01-01']) assert.strictEqual(pickCornerstone(d).id, pickCornerstone(d).id);
});

test('every variant appears over a year; snow only Dec 1 to the end of Feb', () => {
  for (const year of [2026, 2027, 2028]) {
    const seen = new Set();
    for (const d of datesOf(year)) {
      const v = pickCornerstone(d);
      seen.add(v.id);
      const m = +d.slice(5, 7);
      if (v.id === 'snow') assert.ok(m === 12 || m <= 2, `snow on ${d}`);
    }
    assert.deepStrictEqual([...seen].sort(), VARIANTS.map((v) => v.id).sort(), `all variants in ${year}`);
  }
});

test('every variant appears in winter and in the rest of the year', () => {
  const winter = new Set(); const rest = new Set();
  for (const d of [...datesOf(2026), ...datesOf(2027)]) {
    const m = +d.slice(5, 7);
    (m === 12 || m <= 2 ? winter : rest).add(pickCornerstone(d).id);
  }
  assert.strictEqual(winter.size, 5);
  assert.deepStrictEqual([...rest].sort(), ['day', 'neon', 'spotlight', 'storm']);
});

test('index is day of year mod the variants in season', () => {
  assert.strictEqual(dayOfYear(localDate('2026-01-01')), 1);
  assert.strictEqual(dayOfYear(localDate('2026-12-31')), 365);
  assert.strictEqual(dayOfYear(localDate('2028-12-31')), 366);
  assert.strictEqual(pickCornerstone('2026-01-05').id, 'day');      // 5 % 5
  assert.strictEqual(pickCornerstone('2026-01-04').id, 'snow');     // 4 % 5
  assert.strictEqual(pickCornerstone('2026-03-04').id, 'storm');    // 63 % 4, no snow in March
});

test('the date is taken in Austin time', () => {
  // 03:00 UTC on Jan 1 is still Dec 31 in Austin.
  assert.deepStrictEqual(localDate(new Date('2027-01-01T03:00:00Z')), { y: 2026, m: 12, d: 31 });
  assert.deepStrictEqual(localDate(new Date('2027-01-01T12:00:00Z')), { y: 2027, m: 1, d: 1 });
  assert.throws(() => localDate('Dec 18'), /bad date/);
});

test('stills are plain images; videos are muted loops with the still as poster and reduced-motion fallback', () => {
  for (const v of VARIANTS) {
    const html = heroHtml(v);
    assert.ok(html.includes(`<img class="still" src="brand/${v.still}" alt="${ALT}"`) || html.includes(`<img src="brand/${v.still}" alt="${ALT}"`), v.id);
    if (v.video) {
      assert.ok(html.includes(`<video autoplay muted loop playsinline poster="brand/${v.still}"`), v.id);
      assert.ok(html.includes(`aria-label="${ALT}"`) && html.includes(`<source src="brand/${v.video}" type="video/mp4">`), v.id);
    } else {
      assert.ok(!html.includes('<video'), v.id);
    }
  }
});

test('every variant file is committed', () => {
  for (const f of FILES) assert.ok(fs.existsSync(path.join(__dirname, '..', 'brand', f)), f);
});

let failed = 0;
for (const t of tests) {
  try { t.fn(); } catch (err) {
    failed++;
    console.log(`  FAIL ${t.name}\n       ${err.message.split('\n').join('\n       ')}`);
  }
}
if (failed) {
  console.error(`cornerstone: ${failed} of ${tests.length} failed`);
  process.exit(1);
}
console.log(`cornerstone tests passed (${tests.length})`);

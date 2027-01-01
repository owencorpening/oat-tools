// Tests for check-live.js: a site built by writeSite, "served" through a stub
// fetch that reads the build folder, so no network is needed.
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { writeSite } = require('../lib/writeSite');
const live = require('../check-live');

const BASE = 'https://owensappliedthinking.com/';
const tests = [];
const test = (name, fn) => tests.push({ name, fn });
const tmpRoots = [];
function tmpDir(prefix) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  tmpRoots.push(dir);
  return dir;
}

const SERIES = new Map([['water', { id: 'water', name: 'Water Resilience', description: 'Water engineering.', order: 1 }]]);
const article = {
  series: 'water', slug: 'part-01', title: 'Title part-01', published: '2025-11-12', type: 'substack-article', part: '01',
  description: null, substackUrl: null, linkedinUrl: null,
  body: '# Title part-01\n\nThis is the opening paragraph of part-01, long enough to be a description.',
  tag: 'pub/water/part-01/2025-11-12', commit: 'abc', sourcePath: 'part-01.md'
};

// One build, copied per test so a test can break its copy.
let built;
async function site() {
  if (!built) {
    built = path.join(tmpDir('oat-live-'), 'site');
    await writeSite([article], built, { series: SERIES, baseUrl: BASE });
  }
  const dir = path.join(tmpDir('oat-live-'), 'site');
  fs.cpSync(built, dir, { recursive: true });
  return dir;
}

// A fetch that serves `served` (a folder) for site addresses, ignoring the
// cache-busting query. hooks.page(url, round) may replace a page's body;
// hooks.file(rel) may replace any response.
function stubFetch(served, hooks = {}) {
  const calls = { pages: 0 };
  const fetchImpl = async (url) => {
    const u = new URL(url);
    const rel = decodeURI(u.pathname).replace(/^\//, '');
    if (hooks.file) { const r = hooks.file(rel); if (r) return r; }
    const file = path.join(served, rel.endsWith('/') || rel === '' ? rel + 'index.html' : rel);
    if (!u.href.startsWith(BASE) || !fs.existsSync(file)) return new Response('not found', { status: 404 });
    if (file.endsWith('.html')) {
      calls.pages++;
      let body = fs.readFileSync(file, 'utf8');
      if (hooks.page) body = hooks.page(`${u.origin}${u.pathname}`, body) ?? body;
      return new Response(body, { status: 200, headers: { 'content-type': 'text/html' } });
    }
    const type = file.endsWith('.png') ? 'image/png' : file.endsWith('.jpg') ? 'image/jpeg' : 'application/octet-stream';
    return new Response(fs.readFileSync(file), { status: 200, headers: { 'content-type': type } });
  };
  return { fetchImpl, calls };
}

const quiet = { sleep: async () => {}, log: () => {} };
const opts = (dir, wait = 0) => ({ siteDir: dir, base: BASE, wait });

test('a live site that matches the build passes, with short article descriptions only noted', async () => {
  const dir = await site();
  const result = await live.run(opts(dir), { ...quiet, fetchImpl: stubFetch(dir).fetchImpl });
  assert.deepStrictEqual(result.errors, []);
  assert.ok(result.pages > 10, `checked ${result.pages} pages`);
  assert.ok(result.images >= 4, 'the default card and the product cards were fetched');
  // Section pages have full descriptions since 2026-12-10; a short article
  // description is still only noted.
  assert.ok(!result.notes.some((n) => n.startsWith(BASE + 'about/')), 'About has a full description');
  assert.ok(result.notes.some((n) => n.startsWith(BASE + 'writing/')), `a short article description is noted: ${result.notes.join(' | ')}`);
  assert.ok(!result.notes.some((n) => n.includes('/tools/cheatsheets/')), 'product pages pass the length rule');
});

test('waits while Pages still serves the old build, then checks', async () => {
  const dir = await site();
  let rounds = 0;
  const { fetchImpl } = stubFetch(dir, { page: (url, body) => (url === BASE && rounds < 2 ? body.replace('</body>', 'old</body>') : null) });
  let slept = 0;
  const result = await live.run(opts(dir, 600), { log: () => {}, fetchImpl, sleep: async () => { slept++; rounds++; } });
  assert.deepStrictEqual(result.errors, []);
  assert.strictEqual(slept, 2, 'polled until the home page matched');
});

test('fails when the new build never goes live', async () => {
  const dir = await site();
  const { fetchImpl } = stubFetch(dir, { page: (url, body) => (url === BASE + 'about/' ? body + ' ' : null) });
  const result = await live.run(opts(dir, 0), { ...quiet, fetchImpl });
  assert.strictEqual(result.errors.length, 1);
  assert.match(result.errors[0], /isn't serving the new build for 1 page/);
  assert.match(result.errors[0], /about\/ \(old content\)/);
});

test('fails when a preview image is missing, not an image, or the wrong size', async () => {
  const dir = await site();
  for (const [hook, want] of [
    [(rel) => (rel === 'brand/og-default.png' ? new Response('', { status: 404 }) : null), /og-default\.png answers HTTP 404 \(used by \d+ pages/],
    [(rel) => (rel === 'brand/cheatsheets-og.png' ? new Response('<html>', { status: 200, headers: { 'content-type': 'text/html' } }) : null), /cheatsheets-og\.png is served as text\/html, not an image/],
    [(rel) => (rel === 'brand/search-grid-og.png' ? new Response(fs.readFileSync(path.join(dir, 'brand/oat-mark.png')), { status: 200, headers: { 'content-type': 'image/png' } }) : null), /search-grid-og\.png is \d+×\d+, but the page says 1200×630/]
  ]) {
    const result = await live.run(opts(dir), { ...quiet, fetchImpl: stubFetch(dir, { file: hook }).fetchImpl });
    assert.strictEqual(result.errors.length, 1, result.errors.join('\n'));
    assert.match(result.errors[0], want);
  }
});

test('fails on a product page with a short description or a missing tag', async () => {
  const dir = await site();
  const f = path.join(dir, 'tools/cheatsheets/index.html');
  let html = fs.readFileSync(f, 'utf8');
  html = html.replace(/(<meta property="og:description" content=")[^"]*"/, '$1Too short."').replace(/<meta name="twitter:card"[^>]*>\n?/, '');
  fs.writeFileSync(f, html);
  const result = await live.run(opts(dir), { ...quiet, fetchImpl: stubFetch(dir).fetchImpl });
  assert.deepStrictEqual(result.errors.sort(), [
    `${BASE}tools/cheatsheets/: description is 10 characters (100–160 wanted)`,
    `${BASE}tools/cheatsheets/: no twitter:card`
  ]);
});

test('og:url and the canonical link must be the page\'s own address', () => {
  const problems = live.checkTags(BASE + 'about/', {
    'og:title': 't', 'og:description': 'x'.repeat(120), 'og:url': BASE, 'og:image': 'i', 'twitter:card': 'c', 'twitter:image': 'i', canonical: BASE + 'other/'
  }, BASE).map((p) => p.text);
  assert.deepStrictEqual(problems, [`og:url is ${BASE}, not the page's address`, `canonical link is ${BASE}other/, not the page's address`]);
});

test('reads image sizes from PNG and JPEG headers', () => {
  const png = Buffer.alloc(32); png.writeUInt32BE(0x89504e47, 0); png.writeUInt32BE(1200, 16); png.writeUInt32BE(630, 20);
  assert.deepStrictEqual(live.imageSize(png), { width: 1200, height: 630 });
  // SOI, an APP0 segment to skip, then SOF0 with height 627 and width 1200.
  const jpg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x04, 0x00, 0x00, 0xff, 0xc0, 0x00, 0x11, 0x08, 0x02, 0x73, 0x04, 0xb0, 0x03, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
  assert.deepStrictEqual(live.imageSize(jpg), { width: 1200, height: 627 });
  assert.strictEqual(live.imageSize(Buffer.from('not an image')), null);
});

test('takes the address from the checkout\'s CNAME, and rejects bad options', () => {
  const dir = tmpDir('oat-live-');
  fs.writeFileSync(path.join(dir, 'CNAME'), 'example.org\n');
  assert.strictEqual(live.parseArgs(['--site-dir', dir]).base, 'https://example.org/');
  assert.strictEqual(live.parseArgs(['--site-dir', dir, '--base', 'https://a.test']).base, 'https://a.test/');
  assert.throws(() => live.parseArgs([]), /--site-dir is required/);
  assert.throws(() => live.parseArgs(['--site-dir', dir, '--wait', 'soon']), /--wait/);
});

(async () => {
  let failed = 0;
  for (const t of tests) {
    try {
      await t.fn();
      console.log(`  ok  ${t.name}`);
    } catch (err) {
      failed += 1;
      console.log(`  FAIL ${t.name}\n       ${err.message.split('\n').join('\n       ')}`);
    }
  }
  for (const dir of tmpRoots) fs.rmSync(dir, { recursive: true, force: true });
  if (failed) {
    console.error(`checkLive: ${failed} of ${tests.length} failed`);
    process.exit(1);
  }
  console.log(`checkLive tests passed (${tests.length})`);
})();

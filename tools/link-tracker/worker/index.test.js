'use strict';
// Link tracker Worker tests. A real SQLite database in memory (node:sqlite),
// made from the real migrations, stands in for D1. Nothing touches the network.

const { test, before } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { DatabaseSync } = require('node:sqlite');

const HOST = 'https://tracker.example';
const TOKEN = 'admin-s3cret';
const DEST = 'https://owencorpening.substack.com/p/some-article';

let worker;
before(async () => {
  worker = (await import('./index.js')).default;
});

// The parts of the D1 API the Worker uses. fail(sql) makes that statement throw.
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const dir = path.join(__dirname, '../migrations');
  for (const file of fs.readdirSync(dir).sort()) db.exec(fs.readFileSync(path.join(dir, file), 'utf8'));
  const d1 = { raw: db, fail: () => false };
  const run = (sql, use) => async () => {
    if (d1.fail(sql)) throw new Error('D1_ERROR: database is down');
    return use(db.prepare(sql));
  };
  const statement = (sql, args = []) => ({
    bind: (...values) => statement(sql, values),
    first: run(sql, s => s.get(...args) ?? null),
    all: run(sql, s => ({ results: s.all(...args) })),
    run: run(sql, s => ({ success: true, meta: { changes: Number(s.run(...args).changes) } }))
  });
  d1.prepare = sql => statement(sql);
  return d1;
}

function setup({ env = {}, links = [] } = {}) {
  const DB = fakeD1();
  for (const [slug, url, label = slug, created = '2026-01-01T00:00:00.000Z'] of links) {
    DB.raw.prepare('INSERT INTO links VALUES (?, ?, ?, ?)').run(slug, url, label, created);
  }
  const vars = { DB, ADMIN_TOKEN: TOKEN, ...env };
  return {
    DB,
    call: (url, init) => worker.fetch(new Request(HOST + url, { redirect: 'manual', ...init }), vars),
    clicks: () => DB.raw.prepare('SELECT * FROM clicks ORDER BY id').all().map(r => ({ ...r })),
    links: () => DB.raw.prepare('SELECT * FROM links').all().map(r => ({ ...r }))
  };
}

// Keeps an expected error out of the test output, and returns what was logged.
async function quietly(fn) {
  const real = console.error;
  const logged = [];
  console.error = (...args) => logged.push(args.join(' '));
  try {
    return { result: await fn(), logged };
  } finally {
    console.error = real;
  }
}

const create = (body, token = TOKEN) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json', ...(token === null ? {} : { Authorization: 'Bearer ' + token }) },
  body: typeof body === 'string' ? body : JSON.stringify(body)
});
const GOOD = { slug: 'x-post-1', destination_url: DEST, campaign_label: 'x-post-1' };

// ── Following a link ───────────────────────────────────────────────────────

test('a known link sends the reader on and stores one click', async () => {
  const t = setup({ links: [['x-post-1', DEST]] });
  const res = await t.call('/x-post-1?utm_source=x&utm_medium=social&utm_campaign=water', { headers: { referer: 'https://t.co/abc' } });
  assert.strictEqual(res.status, 302);
  assert.strictEqual(res.headers.get('location'), DEST);
  const [click, ...more] = t.clicks();
  assert.strictEqual(more.length, 0);
  assert.ok(Math.abs(Date.now() - Date.parse(click.timestamp)) < 60000);
  assert.deepStrictEqual({ ...click, timestamp: '' }, {
    id: 1, slug: 'x-post-1', timestamp: '', referrer: 'https://t.co/abc',
    utm_source: 'x', utm_medium: 'social', utm_campaign: 'water'
  });
});

test('the clicks table holds what the README says, and nothing else about the visitor', async () => {
  const t = setup({ links: [['a', DEST]] });
  await t.call('/a?fbclid=person-123&utm_term=x', { headers: {
    'cf-connecting-ip': '203.0.113.5', 'user-agent': 'Phone', cookie: 'id=7', 'accept-language': 'en-US'
  } });
  const [click] = t.clicks();
  const readme = fs.readFileSync(path.join(__dirname, '../README.md'), 'utf8');
  const documented = /`clicks \(([^)]+)\)`/.exec(readme)[1].split(',').map(s => s.trim());
  assert.deepStrictEqual(Object.keys(click).sort(), documented.sort());
  assert.doesNotMatch(JSON.stringify(click), /203\.0\.113\.5|Phone|id=7|en-US|person-123/);
  assert.strictEqual(click.referrer, null);
});

test('a destination with a query, a fragment and odd characters arrives whole', async () => {
  const url = "https://example.com/a%20b/caf%C3%A9?q=1&r=a%26b&s='x'#part-2";
  const t = setup({ links: [['odd', url]] });
  assert.strictEqual(new URL((await t.call('/odd')).headers.get('location')).href, new URL(url).href);
});

test('an unknown link is a 404 and stores nothing', async () => {
  const t = setup({ links: [['a', DEST]] });
  for (const p of ['/nope', '/a%20b', '/%E0%A4%A', "/a'--", '/a/b', '/A%00']) {
    assert.strictEqual((await t.call(p)).status, 404, p);
  }
  assert.strictEqual((await t.call('/')).status, 400);
  assert.deepStrictEqual(t.clicks(), []);
});

test('a slash added to the end of a link still works', async () => {
  const t = setup({ links: [['a', DEST]] });
  assert.strictEqual((await t.call('/a/')).status, 302);
  assert.strictEqual(t.clicks()[0].slug, 'a');
  assert.match(await (await t.call('/ig/')).text(), /No active campaigns/);
});

test('only a GET counts as a click: a HEAD is sent on uncounted, anything else is refused', async () => {
  const t = setup({ links: [['a', DEST]] });
  const head = await t.call('/a', { method: 'HEAD' });
  assert.deepStrictEqual([head.status, head.headers.get('location')], [302, DEST]);
  assert.strictEqual((await t.call('/a', { method: 'POST', body: 'x' })).status, 405);
  assert.deepStrictEqual(t.clicks(), []);
});

// ── When the database fails ────────────────────────────────────────────────

test('a click that cannot be stored does not stop the reader', async () => {
  const t = setup({ links: [['a', DEST]] });
  t.DB.fail = sql => /INSERT INTO clicks/.test(sql);
  const { result, logged } = await quietly(() => t.call('/a'));
  assert.deepStrictEqual([result.status, result.headers.get('location')], [302, DEST]);
  assert.match(logged.join(), /click not stored.*a.*database is down/i);
});

test('a link that cannot be looked up tells the reader to try again, without the error', async () => {
  const t = setup({ links: [['a', DEST]] });
  t.DB.fail = () => true;
  for (const p of ['/a', '/ig']) {
    const { result } = await quietly(() => t.call(p));
    assert.strictEqual(result.status, 503, p);
    assert.strictEqual(result.headers.get('cache-control'), 'no-store');
    const text = await result.text();
    assert.match(text, /try again/i);
    assert.doesNotMatch(text, /D1_ERROR/);
  }
});

test('the admin parts say when the database fails', async () => {
  const t = setup();
  t.DB.fail = () => true;
  for (const [p, init] of [['/admin/create', create(GOOD)], ['/admin/export', { headers: { Authorization: 'Bearer ' + TOKEN } }]]) {
    const { result } = await quietly(() => t.call(p, init));
    assert.strictEqual(result.status, 503, p);
    assert.match((await result.json()).error, /database/i);
  }
});

test('a stored address that is not a web address is not followed', async () => {
  const t = setup({ links: [['js', 'javascript:alert(1)'], ['bare', 'example.com/x']] });
  for (const p of ['/js', '/bare']) {
    const { result } = await quietly(() => t.call(p));
    assert.strictEqual(result.status, 500, p);
    assert.strictEqual(result.headers.get('location'), null);
    assert.match(await result.text(), /broken/i);
  }
});

// ── Admin ──────────────────────────────────────────────────────────────────

test('creating and exporting need the right token', async () => {
  const t = setup();
  for (const token of [null, '', 'wrong', TOKEN + 'x', TOKEN.slice(0, -1), 'undefined']) {
    assert.strictEqual((await t.call('/admin/create', create(GOOD, token))).status, 401, String(token));
    assert.strictEqual((await t.call('/admin/export', { headers: create('', token).headers })).status, 401, String(token));
  }
  const basic = { headers: { Authorization: 'Basic ' + TOKEN } };
  assert.strictEqual((await t.call('/admin/export', basic)).status, 401);
  assert.deepStrictEqual(t.links(), []);
  assert.strictEqual((await t.call('/admin/create', create(GOOD))).status, 200);
});

test('with no token set on the Worker, nobody gets in', async () => {
  for (const ADMIN_TOKEN of [undefined, '']) {
    const t = setup({ env: { ADMIN_TOKEN } });
    for (const token of ['undefined', 'null', '', 'x']) {
      assert.strictEqual((await t.call('/admin/create', create(GOOD, token))).status, 401, `${ADMIN_TOKEN}/${token}`);
      assert.strictEqual((await t.call('/admin/export', { headers: create('', token).headers })).status, 401);
    }
    assert.deepStrictEqual(t.links(), []);
  }
});

test('a created link is stored, answers with its address, and works', async () => {
  const t = setup();
  const destination_url = 'https://example.com/?a=1&b=two%20words';
  const res = await t.call('/admin/create', create({ ...GOOD, destination_url }));
  assert.deepStrictEqual(await res.json(), {
    slug: 'x-post-1', tracked_url: HOST + '/x-post-1', destination_url, campaign_label: 'x-post-1'
  });
  assert.strictEqual((await t.call('/x-post-1')).headers.get('location'), destination_url);
});

test('a link can only point to an http or https address', async () => {
  const t = setup();
  for (const destination_url of ['javascript:alert(1)', 'data:text/html,x', 'ftp://example.com/x', 'file:///etc/passwd', 'example.com/x', '/x', 'https://', 'mailto:a@example.com']) {
    const res = await t.call('/admin/create', create({ ...GOOD, destination_url }));
    assert.strictEqual(res.status, 400, destination_url);
    assert.match((await res.json()).error, /http/);
  }
  assert.deepStrictEqual(t.links(), []);
  assert.strictEqual((await t.call('/admin/create', create({ ...GOOD, destination_url: 'http://example.com/' }))).status, 200);
});

test('a bad request to create is a 400, and a taken slug a 409', async () => {
  const t = setup({ links: [['taken', DEST]] });
  const bad = [
    'not json', 'null', '[]', '"text"',
    { ...GOOD, slug: '' }, { ...GOOD, destination_url: undefined }, { ...GOOD, campaign_label: '' },
    { ...GOOD, slug: 'a b' }, { ...GOOD, slug: 'a/b' }, { ...GOOD, slug: 'a\n' }, { ...GOOD, slug: ['a'] },
    { ...GOOD, campaign_label: { a: 1 } },
    { ...GOOD, slug: 'ig' } // the landing page's own address
  ];
  for (const body of bad) assert.strictEqual((await t.call('/admin/create', create(body))).status, 400, JSON.stringify(body));
  assert.strictEqual((await t.call('/admin/create', create({ ...GOOD, slug: 'taken' }))).status, 409);
  assert.strictEqual(t.links().length, 1);
  assert.strictEqual(t.links()[0].destination_url, DEST);
});

test('the export lists clicks, newest first, with their campaign', async () => {
  const t = setup({ links: [['a', DEST, 'camp-a'], ['b', DEST, 'camp-b']] });
  t.DB.raw.exec(`INSERT INTO clicks (slug, timestamp) VALUES ('a', '2026-01-01'), ('b', '2026-01-02')`);
  const res = await t.call('/admin/export', { headers: { Authorization: 'Bearer ' + TOKEN } });
  const { clicks } = await res.json();
  assert.deepStrictEqual(clicks.map(c => [c.slug, c.campaign_label]), [['b', 'camp-b'], ['a', 'camp-a']]);
});

// ── Instagram landing page ─────────────────────────────────────────────────

test('/ig lists the three newest ig- links, with their labels as text', async () => {
  const t = setup({ links: [
    ['p1', DEST, 'ig-one', '2026-01-01'], ['p2', DEST, 'ig-two', '2026-01-02'],
    ['p3', DEST, 'ig-<b>"three"&', '2026-01-03'], ['p4', DEST, 'ig-four', '2026-01-04'], ['x', DEST, 'x-post', '2026-01-05']
  ] });
  const res = await t.call('/ig');
  assert.match(res.headers.get('content-type'), /text\/html/);
  const page = await res.text();
  assert.deepStrictEqual([...page.matchAll(/href="\/([^"]+)"/g)].map(m => m[1]), ['p4', 'p3', 'p2']);
  assert.match(page, /ig-&lt;b&gt;&quot;three&quot;&amp;/);
  assert.deepStrictEqual(t.clicks(), []);
});

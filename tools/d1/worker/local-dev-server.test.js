'use strict';

// Starts the dev server as npm run ledger:dev:node does, on a free port with a ledger in a temporary folder. The
// stand-in for D1 is asked the same questions as the D1 that comes with wrangler (Miniflare).
const assert = require('node:assert/strict');
const fs = require('fs');
const http = require('http');
const net = require('net');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const { DatabaseSync } = require('node:sqlite');
const { after, test } = require('node:test');
const { createD1Database } = require('./local-dev-server');

const SCRIPT = path.join(__dirname, 'local-dev-server.js');
const box = fs.mkdtempSync(path.join(os.tmpdir(), 'dev-server-'));
const running = new Set();
let ledgers = 0;
const newLedger = () => path.join(box, `ledger-${++ledgers}.sqlite`);
after(() => {
  for (const child of running) child.kill('SIGKILL');
  fs.rmSync(box, { recursive: true, force: true });
});

// Answers { port, out(), stop(signal), ended }. ended: { code, out, err }.
function run(env = {}) {
  const child = spawn(process.execPath, ['--disable-warning=ExperimentalWarning', SCRIPT], {
    env: { PATH: process.env.PATH, NODE_OPTIONS: process.env.NODE_OPTIONS || '', PORT: '0', LEDGER_SQLITE_PATH: newLedger(), ...env },
    stdio: ['ignore', 'pipe', 'pipe']
  });
  running.add(child);
  let out = '', err = '';
  child.stdout.on('data', d => { out += d; });
  child.stderr.on('data', d => { err += d; });
  const ended = new Promise(done => child.on('close', code => { running.delete(child); done({ code, out, err }); }));
  return { child, ended, out: () => out, err: () => err };
}
async function start(env) {
  const server = run(env);
  let over = null;
  server.ended.then(end => { over = end; });
  for (let i = 0; i < 400; i++) {
    const port = server.out().match(/listening at http:\/\/\S+:(\d+)\n[^]*\n/);
    if (port) return { ...server, port: Number(port[1]) };
    if (over) throw new Error(`it ended: ${over.err}`);
    await new Promise(done => setTimeout(done, 25));
  }
  throw new Error('it never listened');
}
const stop = async server => { server.child.kill('SIGINT'); return server.ended; };
const oneLine = (text, words) => { assert.match(text, words); assert.equal(text.trim().split('\n').length, 1, text); };

// Headers as given: fetch() doesn't let a test choose Host or Origin.
function ask(port, { method = 'GET', url = '/assets', headers = {}, body, host = '127.0.0.1' } = {}) {
  return new Promise((done, failed) => {
    const req = http.request({ host, port, method, path: url, headers }, res => {
      let text = '';
      res.on('data', d => { text += d; });
      res.on('end', () => done({ status: res.statusCode, headers: res.headers, body: text ? JSON.parse(text) : null }));
    });
    req.on('error', failed);
    req.end(body && JSON.stringify(body));
  });
}
const asset = (id, over) => ({ asset: { id, assetType: 'image', slug: id, displayName: id, status: 'staged', ...over } });
const canConnect = (host, port) => new Promise(done => {
  const socket = net.connect({ host, port }, () => { socket.destroy(); done(true); });
  socket.on('error', () => done(false));
});

test('it answers on 127.0.0.1 only, and keeps what is saved', async () => {
  const ledger = newLedger();
  let server = await start({ LEDGER_SQLITE_PATH: ledger });
  assert.match(server.out(), /listening at http:\/\/127\.0\.0\.1:/);
  // A server that is open to every address also answers on this computer's other ones.
  assert.equal(await canConnect('127.0.0.1', server.port), true);
  assert.equal(await canConnect('127.0.0.2', server.port), false);
  const made = await ask(server.port, { method: 'POST', body: asset('a', { sourceKind: 'downloads', provider: 'loc', requiresAttribution: true, licenseUrl: 'https://x.example/l' }) });
  assert.equal(made.status, 201, JSON.stringify(made.body));
  await stop(server);

  server = await start({ LEDGER_SQLITE_PATH: ledger });
  const [row] = (await ask(server.port)).body.assets;
  assert.deepEqual([row.id, row.source_kind, row.provider, row.requires_attribution, row.license_url], ['a', 'downloads', 'loc', 1, 'https://x.example/l']);
  await stop(server);
});

test('the routes the panel uses work on SQLite: place an image, and find it planned and then used', async () => {
  const server = await start();
  const post = (url, body) => ask(server.port, { method: 'POST', url, body });
  assert.equal((await post('/assets', asset('a'))).status, 201);
  const draft = { id: 'd', draftPath: 'draft.md', title: 'Water' };
  assert.equal((await post('/placements', { contentDraft: draft, placement: { id: 'p', assetId: 'a', contentDraftId: 'd', target: 'substack' }, saga: { id: 's' } })).status, 201);
  const planned = await ask(server.port, { url: '/placements/planned?contentDraftId=d' });
  assert.equal(planned.status, 200, JSON.stringify(planned.body));
  assert.deepEqual(planned.body.placements.map(p => [p.placement_id, p.asset_id, p.saga_id, p.draft_title]), [['p', 'a', 's', 'Water']]);
  assert.equal((await post('/assets/a/record-use', {})).status, 200);
  assert.equal((await post('/placements/p/placed', { assetId: 'a' })).status, 200);
  assert.equal((await ask(server.port)).body.assets[0].placement_status, 'placed');
  const twice = await post('/assets', asset('a'));
  assert.deepEqual([twice.status, twice.body.error], [500, 'D1_ERROR: UNIQUE constraint failed: asset.id: SQLITE_CONSTRAINT (extended: SQLITE_CONSTRAINT_PRIMARYKEY)']);
  await stop(server);
});

test('HOST can\'t open it to the network without a token', async () => {
  for (const HOST of ['0.0.0.0', '::', '192.168.1.5', 'my-laptop', '127.0.0.1.example.com']) {
    const ledger = newLedger();
    const { code, out, err } = await run({ HOST, LEDGER_SQLITE_PATH: ledger }).ended;
    assert.deepEqual([code, out], [1, ''], HOST);
    oneLine(err, /would let other computers use the ledger without a token/);
    assert.equal(fs.existsSync(ledger), false);
  }
  for (const HOST of ['localhost', '127.0.0.2', '']) await stop(await start({ HOST }));

  const open = await start({ HOST: '0.0.0.0', LEDGER_API_TOKEN: 'secret' });
  assert.match(open.out(), /Other computers can reach it/);
  assert.equal(await canConnect('127.0.0.2', open.port), true);
  assert.doesNotMatch(open.out(), /secret/);
  assert.equal((await ask(open.port, { headers: { host: 'my-laptop:8787' } })).status, 401);
  assert.equal((await ask(open.port, { headers: { host: 'my-laptop:8787', authorization: 'Bearer secret' } })).status, 200);
  await stop(open);
});

test('a token that is set is asked for, on every route', async () => {
  const server = await start({ LEDGER_API_TOKEN: 'secret' });
  for (const headers of [{}, { authorization: 'secret' }, { authorization: 'Bearer wrong' }, { authorization: 'Bearer ' }]) {
    assert.equal((await ask(server.port, { headers })).status, 401);
    assert.equal((await ask(server.port, { method: 'POST', headers, body: asset('no') })).status, 401);
  }
  // The bookmarklet, on another site's page: fine with the token.
  const site = { origin: 'https://unsplash.com', 'sec-fetch-site': 'cross-site' };
  assert.equal((await ask(server.port, { method: 'OPTIONS', headers: site })).status, 204);
  assert.equal((await ask(server.port, { method: 'POST', headers: { ...site, authorization: 'Bearer secret' }, body: asset('yes') })).status, 201);
  assert.deepEqual((await ask(server.port, { headers: { authorization: 'Bearer secret' } })).body.assets.map(a => a.id), ['yes']);
  await stop(server);
});

test('without a token, a page of another website can neither read nor write', async () => {
  const server = await start();
  await ask(server.port, { method: 'POST', body: asset('mine') });
  for (const headers of [
    { origin: 'https://evil.example' }, { origin: 'null' }, { origin: 'http://127.0.0.1.evil.example' }, { origin: 'http://localhost@evil.example' },
    { 'sec-fetch-site': 'cross-site' }, // an image or a link: no Origin
    { host: `evil.example:${server.port}` } // a site whose name leads to 127.0.0.1
  ]) {
    for (const asked of [{}, { method: 'OPTIONS' }, { method: 'POST', body: asset('theirs') }, { method: 'POST', url: '/assets/mine/discarded' }]) {
      const answer = await ask(server.port, { ...asked, headers: { 'content-type': 'text/plain', ...headers } });
      assert.equal(answer.status, 403, JSON.stringify([headers, asked]));
      assert.equal(answer.headers['access-control-allow-origin'], undefined);
    }
  }
  assert.match(server.err(), /Refused a request from a page of https:\/\/evil\.example\. To allow it, .*LEDGER_API_TOKEN/);

  // This computer's own pages, programs and address bar.
  for (const headers of [{}, { origin: 'http://localhost:3000', 'sec-fetch-site': 'same-site' }, { origin: 'http://[::1]:3000' }, { host: 'localhost' }, { 'sec-fetch-site': 'none' }]) {
    assert.deepEqual((await ask(server.port, { headers })).body.assets.map(a => [a.id, a.status]), [['mine', 'staged']]);
  }
  await stop(server);
});

test('a request that makes no sense gets an answer, and the server goes on', async () => {
  const server = await start();
  assert.equal((await ask(server.port, { url: '/nothing' })).status, 404);
  assert.equal((await ask(server.port, { method: 'POST' })).status, 400);
  assert.equal((await ask(server.port, { method: 'TRACE' })).status, 400);
  assert.equal((await ask(server.port, { url: '/assets/%E0%A4%A/record-use', method: 'POST' })).status, 500);
  assert.equal((await ask(server.port)).status, 200);
  await stop(server);
});

test('a missing folder, a file that is no ledger, a bad port: one line, and nothing is made', async () => {
  const missing = path.join(box, 'nowhere');
  let end = await run({ LEDGER_SQLITE_PATH: path.join(missing, 'ledger.sqlite') }).ended;
  assert.equal(end.code, 1);
  oneLine(end.err, /in a folder that doesn't exist: .*nowhere$/m);
  assert.equal(fs.existsSync(missing), false);

  const text = path.join(box, 'notes.txt');
  fs.writeFileSync(text, 'Not a ledger, just some notes. '.repeat(100));
  end = await run({ LEDGER_SQLITE_PATH: text }).ended;
  assert.equal(end.code, 1);
  oneLine(end.err, /Can't open the ledger .*notes\.txt: file is not a database/);
  assert.match(fs.readFileSync(text, 'utf8'), /^Not a ledger/);

  for (const PORT of ['abc', '-1', '70000', '80.5']) {
    end = await run({ PORT }).ended;
    assert.equal(end.code, 1);
    oneLine(end.err, /^PORT must be a number from 0 to 65535, not "/);
  }
});

test('a busy port: one line that says so, and the first server goes on', async () => {
  const first = await start();
  const { code, out, err } = await run({ PORT: String(first.port) }).ended;
  assert.deepEqual([code, out], [1, '']);
  oneLine(err, new RegExp(`^Port ${first.port} is already in use\\..* PORT=${first.port + 1}\\.`));
  assert.equal((await ask(first.port)).status, 200);
  await stop(first);
});

test('Ctrl+C, and being told to end, stop it with one line, even with a connection left open', async () => {
  for (const signal of ['SIGINT', 'SIGTERM']) {
    const server = await start();
    const socket = net.connect(server.port, '127.0.0.1');
    socket.on('error', () => {});
    await new Promise(done => socket.once('connect', done));
    socket.write('POST /assets HTTP/1.1\r\nHost: localhost\r\nContent-Length: 100\r\n\r\n{'); // never finished
    await ask(server.port);
    server.child.kill(signal);
    const { code, out, err } = await server.ended;
    assert.deepEqual([code, err], [0, '']);
    assert.equal(out.split('\n').slice(2).join('\n'), 'Stopped.\n');
    socket.destroy();
  }
});

test('an older ledger with only the first migration gets the others, and keeps its rows', async () => {
  const file = newLedger();
  const old = new DatabaseSync(file);
  old.exec(fs.readFileSync(path.join(__dirname, '../migrations/0001_image_pipeline.sql'), 'utf8'));
  old.exec("INSERT INTO asset (id, asset_type, slug, display_name) VALUES ('old', 'image', 'old', 'Old')");
  old.close();
  for (let i = 0; i < 2; i++) { // the second time there is nothing left to do
    const db = createD1Database(file);
    const row = await db.prepare('SELECT * FROM asset').first();
    assert.deepEqual([row.id, row.source_kind, row.license_url, row.provider], ['old', null, null, null]);
    assert.deepEqual((await db.prepare('SELECT name FROM d1_migrations ORDER BY id').all()).results.map(r => r.name),
      fs.readdirSync(path.join(__dirname, '../migrations')).sort());
    db.sqlite.close();
  }
});

// --- The stand-in and D1, side by side. This function runs in both: here, and as text inside D1's Worker. ---

async function questions(db) {
  const answers = {};
  const same = r => (r && r.meta ? { success: r.success, results: r.results, changes: r.meta.changes, last: r.meta.last_row_id, changed: r.meta.changed_db } : r);
  const ask = async (name, f) => {
    try {
      const answer = await f();
      answers[name] = Array.isArray(answer) ? answer.map(same) : same(answer);
    } catch (e) {
      answers[name] = `${e.name}: ${e.message}`.replace(/ at offset \d+/, ''); // node:sqlite doesn't say where
    }
  };
  const q = (sql, ...values) => (values.length ? db.prepare(sql).bind(...values) : db.prepare(sql));
  await db.batch([
    q('CREATE TABLE t (id TEXT PRIMARY KEY, n INTEGER CHECK (n < 100), u TEXT UNIQUE, r TEXT NOT NULL DEFAULT \'x\')'),
    q('CREATE TABLE c (id INTEGER PRIMARY KEY, t TEXT REFERENCES t(id) ON DELETE CASCADE)')
  ]);
  await ask('insert', () => q('INSERT INTO t (id, n) VALUES (?, ?)', 'a', 1).run());
  await ask('insert with all', () => q('INSERT INTO t (id, n) VALUES (?, ?)', 'b', 2).all());
  await ask('insert returning', () => q('INSERT INTO t (id) VALUES (?) RETURNING id, n', 'c').run());
  await ask('update', () => q('UPDATE t SET n = n + ? WHERE id = ?', 1, 'a').run());
  await ask('update of nothing', () => q('UPDATE t SET n = 5 WHERE id = ?', 'none').run());
  await ask('upsert', () => q('INSERT INTO t (id, n) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET n = excluded.n', 'a', 7).run());
  await ask('all', () => q('SELECT id, n FROM t ORDER BY id').all());
  await ask('all, empty', () => q('SELECT id FROM t WHERE id = ?', 'none').all());
  await ask('select with run', () => q('SELECT id FROM t WHERE id = ?', 'a').run());
  await ask('first', () => q('SELECT id, n FROM t ORDER BY id').first());
  await ask('first, one column', () => q('SELECT id, n FROM t ORDER BY id').first('n'));
  await ask('first, none', () => q('SELECT id FROM t WHERE id = ?', 'none').first());
  await ask('first, one column of none', () => q('SELECT id FROM t WHERE id = ?', 'none').first('id'));
  await ask('first, no such column', () => q('SELECT id FROM t').first('nope'));
  await ask('values', () => q('SELECT ? AS yes, ? AS no, ? AS nothing, ? AS whole, ? AS part, ? AS words, typeof(?4) AS kind', true, false, null, 5, 1.5, 'é "x"').all());
  await ask('bytes', () => q('SELECT ? AS a, ? AS b, ? AS c', new Uint8Array([1, 2]).buffer, new Uint8Array([3]), [4, 5]).all());
  for (const [name, value] of [['undefined', undefined], ['an object', {}], ['a big number', 5n]]) await ask(`bind ${name}`, () => q('SELECT ? AS a', value).all());
  await ask('bind refuses at once', () => { q('SELECT ? AS a', undefined); return 'it did not'; });
  await ask('too few values', () => q('INSERT INTO t (id, n) VALUES (?, ?)', 'few').run());
  await ask('no values', () => q('SELECT ? AS a').all());
  await ask('too many values', () => q('SELECT ? AS a', 1, 2).all());
  await ask('bind leaves the statement as it was', async () => {
    const one = q('SELECT ? AS a'), two = one.bind(2), three = one.bind(3);
    return [await two.first(), await three.first(), await two.first(), await one.first().catch(e => e.message)];
  });
  await ask('same key', () => q("INSERT INTO t (id) VALUES ('a')").run());
  await ask('not unique', () => q("INSERT INTO t (id, u) VALUES ('d', 'u'), ('e', 'u')").run());
  await ask('missing value', () => q("INSERT INTO t (id, r) VALUES ('d', NULL)").run());
  await ask('check', () => q("INSERT INTO t (id, n) VALUES ('d', 500)").run());
  await ask('points at nothing', () => q("INSERT INTO c (t) VALUES ('none')").run());
  await ask('no such table', () => q('SELECT * FROM nope').all());
  await ask('no such column', () => q('SELECT nope FROM t').all());
  await ask('bad SQL', () => q('SELEC 1').all());
  await ask('bad SQL is refused when it runs', () => { q('SELEC 1'); return 'yes'; });
  await ask('batch', () => db.batch([q('INSERT INTO t (id, n) VALUES (?, ?)', 'x', 9), q('SELECT id, n FROM t WHERE id = ?', 'x'), q("INSERT INTO c (t) VALUES ('x')")]));
  await ask('batch, one fails', () => db.batch([q("INSERT INTO t (id) VALUES ('y')"), q("DELETE FROM t WHERE id = 'b'"), q("INSERT INTO t (id) VALUES ('a')"), q("INSERT INTO t (id) VALUES ('z')")]));
  await ask('batch, one is bad SQL', () => db.batch([q("INSERT INTO t (id) VALUES ('y')"), q('SELEC')]));
  await ask('batch, one lacks a value', () => db.batch([q("INSERT INTO t (id) VALUES ('y')"), q('UPDATE t SET n = ?')]));
  await ask('a failed batch changed nothing', () => q('SELECT id, n FROM t ORDER BY id').all());
  await ask('batch of nothing', () => db.batch([]));
  await ask('it still writes after that', () => q("INSERT INTO t (id) VALUES ('later')").run());
  await ask('delete', () => q("DELETE FROM t WHERE id = 'x'").run());
  await ask('what pointed at it is gone too', () => q('SELECT COUNT(*) AS n FROM c').first('n'));
  return answers;
}

test('the stand-in answers as D1 does', { timeout: 60000 }, async () => {
  const { Miniflare } = require('miniflare'); // comes with wrangler
  const mf = new Miniflare({
    modules: true, compatibilityDate: '2026-06-07', d1Databases: ['DB'], cf: false,
    script: `${questions}\nexport default { async fetch(request, env) { return Response.json(await questions(env.DB)); } }`
  });
  let d1;
  try {
    d1 = await (await mf.dispatchFetch('http://ledger/')).json();
  } finally {
    await mf.dispose();
  }
  const db = createD1Database(newLedger());
  const ours = JSON.parse(JSON.stringify(await questions(db)));
  db.sqlite.close();
  assert.ok(Object.keys(d1).length > 35);
  for (const name of Object.keys(d1)) assert.deepEqual(ours[name], d1[name], name);
  assert.match(d1['batch, one fails'], /UNIQUE constraint failed/);
  assert.deepEqual(d1['a failed batch changed nothing'].results.map(r => r.id), ['a', 'b', 'c', 'x']);
});

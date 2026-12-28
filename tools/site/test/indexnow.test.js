// Tests for lastmod dates (lib/lastmod.js) and the IndexNow ping (indexnow.js),
// on throwaway git repos and a stub fetch: nothing goes over the network.
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');
const { writeSite } = require('../lib/writeSite');
const { lastmodFrom } = require('../lib/lastmod');
const { pageContent } = require('../lib/pageContent');
const { INDEXNOW_KEY } = require('../lib/indexNowKey');
const ping = require('../indexnow');

const BASE = 'https://owensappliedthinking.com/';
const tests = [];
const test = (name, fn) => tests.push({ name, fn });
const tmpRoots = [];
const tmpDir = () => { const d = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-indexnow-')); tmpRoots.push(d); return d; };
const page = (text, { style = '1', desc = 'About it.' } = {}) => `<html><head><title>T</title><meta name="description" content="${desc}"><link href="s.css?v=${style}"></head><body><header>v${style}</header><main><p>${text}</p>`
  + `<section class="signup"><p>Join ${style}</p></section><section class="comments" id="comments"><p>${style}</p></section><nav class="pager"><a href="../x${style}/">x</a></nav></main></body></html>`;

function repo() {
  const dir = tmpDir();
  const git = (args, date) => execFileSync('git', ['-C', dir, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', ...args],
    { encoding: 'utf8', env: { ...process.env, ...(date ? { GIT_AUTHOR_DATE: date, GIT_COMMITTER_DATE: date } : {}) } }).trim();
  git(['init', '-q', '-b', 'main']);
  const commit = (files, day) => {
    for (const [rel, text] of Object.entries(files)) {
      fs.mkdirSync(path.dirname(path.join(dir, rel)), { recursive: true });
      fs.writeFileSync(path.join(dir, rel), text);
    }
    git(['add', '-A']);
    git(['commit', '-q', '--allow-empty', '-m', day], `${day}T12:00:00Z`);
    return git(['rev-parse', 'HEAD']);
  };
  return { dir, git, commit };
}
const sitemap = (...rels) => `<urlset>${rels.map((r) => `<url><loc>${BASE}${r}</loc></url>`).join('')}</urlset>`;

test('pageContent sees words, pictures, links, title and description, not the furniture', () => {
  const p = page('Hello <a href="../y/">y</a>');
  assert.strictEqual(pageContent(p), pageContent(page('Hello <a href="../y/">y</a>', { style: '2' })), 'styles, boxes and pager');
  assert.strictEqual(pageContent(p), pageContent(p.replace('<p>Hello', '<!-- note --><p class="big">Hello')), 'comments and attributes');
  for (const other of [page('Hallo <a href="../y/">y</a>'), page('Hello <a href="../z/">y</a>'), page('Hello <a href="../y/">y</a>', { desc: 'New.' }), p.replace('</p>', '<img src="a.png"></p>')]) {
    assert.notStrictEqual(pageContent(p), pageContent(other));
  }
});

test('lastmod is the day the content last changed, today for new or changed pages', () => {
  const r = repo();
  r.commit({ 'a/index.html': page('one') }, '2026-01-01');
  r.commit({ 'a/index.html': page('two') }, '2026-01-05');
  r.commit({ 'a/index.html': page('two', { style: '2' }) }, '2026-01-09');
  const of = lastmodFrom(r.dir, Date.parse('2026-02-02T03:00:00Z'));
  assert.strictEqual(of('a/index.html', page('two', { style: '3' })), '2026-01-05');
  assert.strictEqual(of('a/index.html', page('three')), '2026-02-02');
  assert.strictEqual(of('b/index.html', page('new')), '2026-02-02');
  r.git(['rm', '-q', 'a/index.html']);
  r.commit({}, '2026-01-12');
  assert.strictEqual(of('a/index.html', page('two')), '2026-02-02', 'a page that comes back');
  const shallow = path.join(tmpDir(), 's');
  execFileSync('git', ['clone', '-q', '--depth', '1', `file://${r.dir}`, shallow]);
  assert.throws(() => lastmodFrom(shallow), /fetch-depth: 0/);
});

test('the build writes a lastmod for every page, and the key file at the root only', async () => {
  const out = path.join(tmpDir(), 'site');
  const seen = [];
  await writeSite([], out, { baseUrl: BASE, indexNowKey: INDEXNOW_KEY, lastmodOf: (f, html) => { assert.ok(html.includes('</html>')); seen.push(f); return '2026-01-05'; } });
  const xml = fs.readFileSync(path.join(out, 'sitemap.xml'), 'utf8');
  assert.strictEqual((xml.match(/<url><loc>[^<]+<\/loc><lastmod>2026-01-05<\/lastmod><\/url>/g) || []).length, (xml.match(/<url>/g) || []).length);
  assert.ok(seen.includes('index.html') && seen.includes('tools/search-grid/privacy/index.html') && seen.includes('tools/offprint/index.html'));
  assert.match(INDEXNOW_KEY, /^[A-Za-z0-9-]{8,128}$/);
  assert.strictEqual(fs.readFileSync(path.join(out, `${INDEXNOW_KEY}.txt`), 'utf8'), INDEXNOW_KEY);
  const sub = path.join(tmpDir(), 'site');
  await writeSite([], sub, { baseUrl: 'https://owencorpening.github.io/oat-web', indexNowKey: INDEXNOW_KEY });
  assert.ok(!fs.existsSync(path.join(sub, `${INDEXNOW_KEY}.txt`)));
});

// A site where /b/ changed, /c/ is new, /a/ only got a new style, and /old/ isn't in the sitemap.
function published() {
  const r = repo();
  const since = r.commit({ 'a/index.html': page('a'), 'b/index.html': page('b'), 'sitemap.xml': sitemap('a/', 'b/'), [`${INDEXNOW_KEY}.txt`]: INDEXNOW_KEY }, '2026-01-01');
  r.commit({ 'a/index.html': page('a', { style: '2' }), 'b/index.html': page('b2'), 'c/index.html': page('c'), 'old/index.html': page('moved'), 'sitemap.xml': sitemap('a/', 'b/', 'c/') }, '2026-01-02');
  return { ...r, opts: { siteDir: r.dir, since, base: BASE, wait: 0, dryRun: false } };
}
const serve = (dir, posts, answer = 200) => async (url, init) => {
  if (url === ping.ENDPOINT) { posts.push(init); return new Response('no', { status: answer }); }
  const rel = new URL(url).pathname.slice(1);
  const f = path.join(dir, rel.endsWith('/') ? `${rel}index.html` : rel);
  return fs.existsSync(f) ? new Response(fs.readFileSync(f)) : new Response('', { status: 404 });
};

test('sends the new and changed pages only, once they are live', async () => {
  const s = published();
  const posts = [];
  const log = [];
  await ping.run(s.opts, { fetchImpl: serve(s.dir, posts), log: (l) => log.push(l) });
  assert.strictEqual(posts.length, 1);
  assert.strictEqual(posts[0].method, 'POST');
  assert.strictEqual(posts[0].headers['Content-Type'], 'application/json; charset=utf-8');
  assert.deepStrictEqual(JSON.parse(posts[0].body), { host: 'owensappliedthinking.com', key: INDEXNOW_KEY, keyLocation: `${BASE}${INDEXNOW_KEY}.txt`, urlList: [`${BASE}b/`, `${BASE}c/`] });
  await ping.run(s.opts, { fetchImpl: serve(s.dir, posts, 202), log: (l) => log.push(l) });
  assert.ok(log.join('\n').includes('HTTP 202'));
});

test('sends nothing on a dry run, when nothing changed, when everything changed, or when the build is not live', async () => {
  const s = published();
  const posts = [];
  const log = [];
  const deps = { fetchImpl: serve(s.dir, posts), log: (l) => log.push(l) };
  await ping.run({ ...s.opts, dryRun: true }, { ...deps, fetchImpl: () => assert.fail('a dry run uses no network') });
  assert.ok(log[0].includes(`POST ${ping.ENDPOINT}`) && log[0].includes(`"${BASE}b/"`));
  await ping.run({ ...s.opts, since: 'HEAD' }, deps);
  assert.ok(log[1].includes('nothing to send'));
  const empty = s.git(['commit-tree', '-m', 'empty', '4b825dc642cb6eb9a060e54bf8d69288fbee4904']);
  await ping.run({ ...s.opts, since: empty }, deps);
  assert.ok(log[2].includes('all 3 pages changed; not sent'));
  await assert.rejects(ping.run(s.opts, { ...deps, fetchImpl: serve(tmpDir(), posts) }), /isn't serving the new build/);
  await assert.rejects(ping.run({ ...s.opts, since: 'nope' }, deps));
  assert.strictEqual(posts.length, 0);
});

test('a refused ping is an error, and the command logs problems and exits 1', async () => {
  const s = published();
  await assert.rejects(ping.run(s.opts, { fetchImpl: serve(s.dir, [], 403), log: () => {} }), /HTTP 403/);
  const r = spawnSync(process.execPath, [path.join(__dirname, '..', 'indexnow.js'), '--site-dir', s.dir, '--since', 'nope', '--base', BASE], { encoding: 'utf8', env: { ...process.env, GITHUB_ACTIONS: 'true' } });
  assert.strictEqual(r.status, 1);
  assert.match(r.stdout, /^::warning title=IndexNow ping failed::/);
});

(async () => {
  let failed = 0;
  for (const { name, fn } of tests) {
    try { await fn(); console.log(`ok - ${name}`); } catch (e) { failed++; console.error(`not ok - ${name}\n${e.stack}`); }
  }
  for (const d of tmpRoots) fs.rmSync(d, { recursive: true, force: true });
  process.exit(failed ? 1 : 0);
})();

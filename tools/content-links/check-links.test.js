'use strict';
// Dead-link checker tests. A server on this computer gives each kind of
// answer; made-up articles link to it. Nothing touches the network.

const { test, before, after, beforeEach } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const { findArticles, findLinks, partsOfMarkdown } = require('./find-links');
const { CLIENT } = require('./ask-web');
const { checkLinks, report, parseArgs } = require('./check-links');

const LONG = 'The kettle is on the shelf by the window. '.repeat(20);
let server;
let site;
let dir;
let seen; // { url, at, headers } per request
let openNow;
let mostOpen;
const busy = {}; // path -> how many more 429s to give

const page = (res, body, status = 200, headers = {}) => {
  res.writeHead(status, { 'Content-Type': 'text/html; charset=utf-8', ...headers });
  res.end(body);
};
const ANSWERS = {
  '/fine': res => page(res, `<title>Fine</title><h2 id="part-2">Two</h2><a name=old></a><h3 id="user-content-read-me">x</h3><p>${LONG}`),
  '/script-page': res => page(res, '<title>App</title><div id="root"></div><script>lots()</script>'),
  '/pdf': res => { res.writeHead(200, { 'Content-Type': 'application/pdf' }); res.end('%PDF'); },
  '/404': res => page(res, 'no', 404),
  '/410': res => page(res, 'no', 410),
  '/403': res => page(res, 'no', 403),
  '/999': res => page(res, 'no', 999),
  '/bot-200': res => page(res, '<html><title>Just a moment...</title>'),
  '/bot-503': res => page(res, '<title>Attention Required! | Cloudflare</title>', 503),
  '/500': res => page(res, 'oops', 500),
  '/slow': () => {},
  '/moved': res => { res.writeHead(301, { Location: '/moved-again' }); res.end(); },
  '/moved-again': res => { res.writeHead(308, { Location: '/fine' }); res.end(); },
  '/moved-then-login': res => { res.writeHead(301, { Location: '/for-now' }); res.end(); },
  '/for-now': res => { res.writeHead(302, { Location: '/fine' }); res.end(); },
  '/moved-to-404': res => { res.writeHead(301, { Location: '/404' }); res.end(); },
  '/moved-home': res => { res.writeHead(301, { Location: '/' }); res.end(); },
  '/forwards': res => page(res, '<meta http-equiv="refresh" content="0; url=fine"><p>This page has moved'),
  '/reloads': res => page(res, '<meta http-equiv="refresh" content="300">'),
  '/Tidy': res => { res.writeHead(301, { Location: '/tidy/' }); res.end(); },
  '/tidy/': res => page(res, 'x'),
  '/round': res => { res.writeHead(302, { Location: '/round' }); res.end(); },
  '/': res => page(res, `<title>Home</title>${LONG}`)
};

before(async () => {
  server = http.createServer((req, res) => {
    seen.push({ url: req.url, at: Date.now(), headers: req.headers });
    openNow++;
    mostOpen = Math.max(mostOpen, openNow);
    res.on('close', () => openNow--);
    if (busy[req.url]) {
      busy[req.url]--;
      return page(res, 'slow down', 429, { 'Retry-After': '0' });
    }
    return (ANSWERS[req.url] || ANSWERS['/404'])(res);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  site = `http://127.0.0.1:${server.address().port}`;
});
after(() => { server.closeAllConnections(); server.close(); });
beforeEach(() => {
  seen = [];
  openNow = mostOpen = 0;
  dir = fs.mkdtempSync(path.join(os.tmpdir(), 'links-'));
  for (const d of ['oat-content/drafts', 'oat-content/published', 'oat-assets']) fs.mkdirSync(path.join(dir, d), { recursive: true });
});

const write = (name, text) => {
  const file = path.join(dir, 'oat-content', name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  return file;
};
const check = (more = {}) => checkLinks({
  targets: [], content: path.join(dir, 'oat-content'), pause: 0, timeout: 0.4, minutes: 1,
  cache: path.join(dir, 'cache.json'), ...more
});
const states = result => Object.fromEntries(result.links.map(l => [l.url.replace(site, ''), l.answer.state]));

// ── Finding articles and links ─────────────────────────────────────────────

test('finds articles, without the as-published copies', () => {
  for (const f of ['published/a/one.md', 'published/a/one-as-live.md', 'published/_as-published/x/one.md',
    'drafts/two.md', 'drafts/node_modules/p/README.md', 'drafts/.hidden/x.md', 'drafts/notes.txt']) write(f, 'x');
  const root = path.join(dir, 'oat-content');
  assert.deepStrictEqual(findArticles(root).map(f => path.relative(root, f)), ['drafts/two.md', 'published/a/one.md']);
  assert.deepStrictEqual(findArticles(path.join(root, 'published/a/one-as-live.md')), []);
});

test('finds every way a link is written, with its line and words', () => {
  const links = findLinks([
    '---', 'canonical: https://a.example/front', '---',
    'A [plain *link*](https://a.example/1) and [two](https://a.example/2 "Title"), <https://a.example/3>.',
    'Bare https://a.example/4_(x), then (https://a.example/5).',
    '[![A chart](https://a.example/6.png)](https://a.example/7)',
    '<a class="x"', '   href="https://a.example/8?a=1&amp;b=2">html <b>link</b></a>',
    '<img width="6" alt="A > B" src=\'https://a.example/9.png\'>',
    '[ref][r]', '<source srcset="https://a.example/s.png 1x, https://a.example/t.png 2x">', '[r]: https://a.example/10', '[^1]: A note, https://a.example/11.',
    '[brackets](https://a.example/File:X_(1)_(2).jpg)', '[angle](<https://a.example/a b>)', '[local](../x.md#part)', '[none](#)'
  ].join('\n'));
  assert.deepStrictEqual(links.map(l => [l.line, l.url.replace('https://a.example/', ''), l.text.replace('https://a.example/', '')]), [
    [2, 'front', 'front'], [4, '1', 'plain link'], [4, '2', 'two'], [4, '3', '3'], [5, '4_(x)', '4_(x)'], [5, '5', '5'],
    [6, '7', 'A chart'], [6, '6.png', 'A chart'], [7, '8?a=1&b=2', 'html link'], [9, '9.png', 'A > B'],
    [11, 's.png', 'other size of an image'], [11, 't.png', 'other size of an image'], [12, '10', 'r'], [13, '11', '11'], [14, 'File:X_(1)_(2).jpg', 'brackets'], [15, 'a b', 'angle'],
    [16, '../x.md#part', 'local'], [17, '#', 'none']
  ]);
});

test('leaves out code and comments, and keeps the line numbers right', () => {
  const links = findLinks('<!-- https://a.example/1\n-->\n```\nhttps://a.example/2\n```\n`https://a.example/3` [x](https://a.example/4)\n~~~\n[y](z.md)\n');
  assert.deepStrictEqual(links, [{ url: 'https://a.example/4', text: 'x', line: 6 }]);
});

test('names headings as GitHub does', () => {
  assert.deepStrictEqual([...partsOfMarkdown('# What it costs, in 2026\n## Más: *agua*\n## Same\n## Same ##\n<a id="here"></a>')],
    ['here', 'what-it-costs-in-2026', 'más-agua', 'same', 'same-1']);
});

// ── Answers ────────────────────────────────────────────────────────────────

test('tells gone, moved, blocked, slow and fine apart', async () => {
  const paths = ['/fine', '/pdf', '/404', '/410', '/403', '/999', '/bot-200', '/bot-503', '/500', '/slow',
    '/moved', '/moved-then-login', '/moved-to-404', '/moved-home', '/for-now', '/round', '/forwards', '/reloads', '/Tidy'];
  write('drafts/a.md', paths.map(p => `[x](${site}${p})`).join('\n'));
  const result = await check();
  assert.deepStrictEqual(states(result), {
    '/fine': 'fine', '/pdf': 'fine', '/404': 'gone', '/410': 'gone', '/403': 'blocked', '/999': 'blocked',
    '/bot-200': 'blocked', '/bot-503': 'blocked', '/500': 'unsure', '/slow': 'slow', '/moved': 'moved',
    '/moved-then-login': 'moved', '/moved-to-404': 'gone', '/moved-home': 'moved', '/for-now': 'fine', '/round': 'unsure',
    '/forwards': 'moved', '/reloads': 'fine', '/Tidy': 'moved'
  });
  const to = Object.fromEntries(result.links.map(l => [l.url.replace(site, ''), l.answer.to?.replace(site, '')]));
  assert.strictEqual(to['/moved'], '/fine');
  assert.strictEqual(to['/forwards'], '/fine');
  assert.strictEqual(to['/moved-then-login'], '/for-now'); // only as far as it is for good
  const { text, dead } = report(result);
  assert.strictEqual(dead, 3);
  assert.match(text, /drafts\/a\.md\n {2}line 3 {2}GONE \(404\) {2}"x"\n {6}http.*\/404\n/);
  assert.match(text, /MOVED \(same page, the address is only tidied\) {2}"x"\n.*\/Tidy\n.*-> .*\/tidy\//);
  assert.match(text, /MOVED \(to a front page, so the page itself may be gone\)/);
  assert.match(text, /Closed to scripts, so open these yourself:\n.*\/403 {2}\(403\)\n {6}drafts\/a\.md:5/);
  assert.match(text, /Dead: 3\. Moved for good: 5\. Blocked: 4\. Slow: 1\. Unsure: 2\. Not checked: 0\. Fine: 4\./);
});

test('checks #parts only where the HTML can settle it', async () => {
  const urls = ['/fine#part-2', '/fine#old', '/fine#read-me', '/fine#nope', '/fine#:~:text=kettle', '/fine#L10',
    '/script-page#nope', '/pdf#page=3', '/moved#nope'];
  write('drafts/a.md', urls.map(u => `<${site}${u}>`).join('\n'));
  const result = await check();
  assert.deepStrictEqual(Object.entries(states(result)).filter(([, s]) => s !== 'fine'),
    [['/fine#nope', 'missing part'], ['/moved#nope', 'missing part']]);
  assert.strictEqual(seen.filter(r => r.url === '/script-page').length, 1);
});

test('a site that no longer exists is gone; a computer that is offline is an error', async t => {
  const real = globalThis.fetch;
  t.after(() => { globalThis.fetch = real; });
  globalThis.fetch = (url, init) => (new URL(url).hostname.endsWith('.invalid')
    ? Promise.reject(Object.assign(new TypeError('fetch failed'), { cause: { code: 'ENOTFOUND' } })) : real(url, init));
  write('drafts/a.md', `https://old.invalid/x ${site}/fine`);
  const result = await check();
  assert.deepStrictEqual(result.links.map(l => [l.answer.state, l.answer.detail]), [['gone', 'no such site'], ['fine', '200']]);

  const dns = require('dns/promises');
  t.mock.method(dns, 'lookup', async () => { throw new Error('no DNS'); });
  write('drafts/a.md', 'https://old.invalid/x');
  await assert.rejects(check({ fresh: true }), /offline/);
  assert.deepStrictEqual(JSON.parse(fs.readFileSync(path.join(dir, 'cache.json'))).pages, {});
});

test('checks files, images and parts inside the checkout', async () => {
  write('drafts/b c.md', '# A heading\n');
  write('drafts/img/x.png', '');
  write('drafts/a.md', ['[1](b%20c.md)', '[2](b%20c.md#a-heading)', '[3](b%20c.md#nope)', '![4](img/x.png)', '![5](img/y.png)',
    '[6](/drafts/img/)', '[7](#here)', '[8](#gone)', '[9](#)', '[10](mailto:a@example.com)', '## Here', '[11](https://)'].join('\n'));
  const result = await check();
  assert.deepStrictEqual(result.links.map(l => l.answer.state), ['fine', 'fine', 'missing part', 'fine', 'missing file',
    'fine', 'fine', 'missing part', 'empty', 'fine', 'bad address']);
  assert.strictEqual(seen.length, 0);
  assert.strictEqual(report(result).dead, 5);
});

test('oat-assets images are looked up in the checkout, and only unknown ones on the web', async t => {
  const asked = [];
  const real = globalThis.fetch;
  t.after(() => { globalThis.fetch = real; });
  globalThis.fetch = async url => { asked.push(url); return new Response('', { status: 404 }); };
  fs.mkdirSync(path.join(dir, 'oat-assets/w'));
  fs.writeFileSync(path.join(dir, 'oat-assets/w/a b.png'), '');
  const raw = 'https://raw.githubusercontent.com/owencorpening/oat-assets/main/w/';
  write('drafts/a.md', `![1](${raw}a%20b.png) ![2](${raw}no.png) [3](https://github.com/owencorpening/oat-assets/blob/main/w/a%20b.png)`);
  const result = await check();
  assert.deepStrictEqual(result.links.map(l => l.answer.state), ['fine', 'gone', 'fine']);
  assert.deepStrictEqual(asked, [`${raw}no.png`]);
});

// ── Being polite ───────────────────────────────────────────────────────────

test('asks a site one thing at a time, with a pause, and says nothing personal', async () => {
  write('drafts/a.md', ['/fine', '/pdf', '/404', '/fine#part-2'].map(p => `<${site}${p}>`).join('\n'));
  await check({ pause: 0.15 });
  assert.strictEqual(mostOpen, 1);
  assert.deepStrictEqual(seen.map(r => r.url).sort(), ['/404', '/fine', '/pdf']); // /fine once
  for (let i = 1; i < seen.length; i++) assert.ok(seen[i].at - seen[i - 1].at >= 140);
  for (const { headers } of seen) {
    assert.strictEqual(headers['user-agent'], CLIENT);
    assert.doesNotMatch(JSON.stringify(headers), /owen|oat|cookie|referer|from"/i);
  }
});

test('waits when told to slow down, and leaves a site that keeps saying so', async () => {
  write('drafts/a.md', `<${site}/fine>`);
  busy['/fine'] = 1;
  assert.strictEqual((await check()).links[0].answer.state, 'fine');
  assert.strictEqual(seen.length, 2);

  seen = [];
  write('drafts/a.md', `<${site}/pdf> <${site}/404>`);
  busy['/pdf'] = 2;
  const result = await check({ fresh: true });
  assert.deepStrictEqual(result.links.map(l => l.answer.state), ['blocked', 'blocked']);
  assert.strictEqual(seen.length, 2);
  // That isn't remembered: the next run asks again.
  assert.deepStrictEqual((await check()).links.map(l => l.answer.state), ['fine', 'gone']);
});

test('a second run uses the cache, except for what went wrong', async () => {
  write('drafts/a.md', ['/fine', '/404', '/403', '/moved', '/500'].map(p => `<${site}${p}>`).join('\n'));
  const first = await check();
  seen = [];
  const second = await check();
  assert.deepStrictEqual(states(second), states(first));
  assert.deepStrictEqual(seen.map(r => r.url), ['/500']);
  // A #part nobody asked about before needs the page again.
  write('drafts/a.md', `<${site}/fine#nope>`);
  assert.strictEqual((await check()).links[0].answer.state, 'missing part');
  seen = [];
  await check({ fresh: true });
  assert.strictEqual(seen.length, 1);
});

test('stops asking when the time is up, and says what it left', async () => {
  write('drafts/a.md', `<${site}/fine>`);
  const result = await check({ minutes: -1 });
  assert.strictEqual(seen.length, 0);
  assert.match(report(result).text, /Not checked: the time ran out/);
});

// ── The command ────────────────────────────────────────────────────────────

const run = (args, cwd) => new Promise(resolve => {
  const child = spawn(process.execPath, [path.join(__dirname, 'check-links.js'), ...args], { cwd, env: { ...process.env, XDG_CACHE_HOME: path.join(dir, 'c') } });
  let out = '';
  let err = '';
  child.stdout.on('data', d => { out += d; });
  child.stderr.on('data', d => { err += d; });
  child.on('close', code => resolve({ code, out, err }));
});

test('runs on a file or a folder from inside the checkout, and changes no article', async () => {
  const text = `[gone](${site}/404)\r\n`;
  const file = write('published/a/one.md', text);
  write('drafts/two.md', `<${site}/fine>`);
  const one = await run([file, '--pause', '0', '--json', path.join(dir, 'out.json')], path.join(dir, 'oat-content'));
  assert.strictEqual(one.code, 1, one.err);
  assert.match(one.out, /published\/a\/one\.md\n {2}line 1 {2}GONE/);
  assert.match(one.out, /1 articles, 1 links/);
  assert.strictEqual(JSON.parse(fs.readFileSync(path.join(dir, 'out.json')))[0].state, 'gone');
  assert.strictEqual(fs.readFileSync(file, 'utf8'), text);
  assert.ok(fs.existsSync(path.join(dir, 'c/oat-content-links/answers.json')));
  assert.strictEqual((await run(['drafts', '--pause', '0'], path.join(dir, 'oat-content'))).code, 0);
});

test('says what is wrong with a command it cannot run', async () => {
  assert.strictEqual((await run([], dir)).code, 2);
  assert.match((await run(['nope.md', '--content', 'oat-content'], dir)).err, /doesn't exist/);
  assert.throws(() => parseArgs(['--pause', 'x']), /needs a number/);
  assert.throws(() => parseArgs(['--what']), /unknown option/);
});

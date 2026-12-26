'use strict';
// On made-up folders in a temporary git repo. Nothing real is read.

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { test } = require('node:test');

const SCRIPT = path.join(__dirname, '../replaced-assets-report.js');
const { names, plain, readLedger, report } = require(SCRIPT);

const write = (dir, files) => {
  for (const [name, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(dir, name)), { recursive: true });
    fs.writeFileSync(path.join(dir, name), text);
  }
};
const git = (dir, ...args) => {
  const run = spawnSync('git', ['-C', dir, '-c', 'user.name=Test', '-c', 'user.email=test@example.org', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', ...args], { encoding: 'utf8' });
  assert.strictEqual(run.status, 0, run.stderr);
};
const RAW = 'https://raw.githubusercontent.com/owencorpening/oat-assets/main';
const EMPTY = { asset: [], asset_placement: [] };

function setUp(t, { assets = {}, content = {}, tools = {} } = {}) {
  const top = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-replaced-'));
  t.after(() => fs.rmSync(top, { recursive: true, force: true }));
  const dirs = { assets: path.join(top, 'assets'), content: path.join(top, 'content'), tools: path.join(top, 'tools') };
  for (const dir of Object.values(dirs)) fs.mkdirSync(dir);
  write(dirs.assets, { 'zz/zip-line/zip-line.png': 'picture', 'zz/zip-line/url.txt': 'x', ...assets });
  write(dirs.content, { 'drafts/a.md': 'Nothing here.', ...content });
  write(dirs.tools, { 'tool.js': '// nothing', ...tools });
  git(dirs.assets, 'init', '-q');
  git(dirs.assets, 'add', '-A');
  git(dirs.assets, 'commit', '-q', '-m', 'made up');
  const ledger = data => {
    const file = path.join(top, 'ledger.json');
    fs.writeFileSync(file, JSON.stringify(data));
    return file;
  };
  const run = (data = EMPTY) => report({ ...dirs, ledger: data && readLedger(ledger(data)) });
  return { ...dirs, top, ledger, run };
}
const listed = r => r.listed.map(x => x.folder);
const why = (r, folder = 'zz/zip-line') => r.kept.find(x => x.folder === folder)?.why ?? [];

test('a folder that meets all three rules is listed, with its size and date', t => {
  const [row] = setUp(t).run().listed;
  assert.strictEqual(row.folder, 'zz/zip-line');
  assert.strictEqual(row.bytes, 'picture'.length + 1);
  assert.match(row.lastCommit, /^\d{4}-\d\d-\d\d$/);
});

test('rule 1 alone: every form of address in an article keeps the folder', t => {
  const encoded = encodeURIComponent(`${RAW}/zz/zip-line/zip-line.png`);
  const forms = {
    raw: `![a](${RAW}/zz/zip-line/zip-line.png)`,
    'raw with refs/heads': `![a](${RAW.replace('main', 'refs/heads/main')}/zz/zip-line/zip-line.png)`,
    'the old repo name': `![a](${RAW.replace('oat-assets', 'images')}/zz/zip-line/zip-line.png)`,
    'github.com blob': '[a](https://github.com/owencorpening/oat-assets/blob/main/zz/zip-line/zip-line.png?raw=true)',
    'github.com folder': 'See https://github.com/owencorpening/oat-assets/tree/main/zz/zip-line.',
    'img tag': `<img alt="a" src='${RAW}/zz/zip-line/zip-line.png' width="3">`,
    srcset: `<source srcset="${RAW}/zz/zip-line/zip-line.png 2x">`,
    'inside a longer address': `https://cdn.example.org/fetch/w_1456/${encoded}`,
    'encoded twice': encodeURIComponent(encoded),
    'JSON with \\/': JSON.stringify({ a: `${RAW}/zz/zip-line/zip-line.png` }).replace(/\//g, '\\/'),
    'a style in a carousel': `![bg right](${RAW}/zz/zip-line/zip-line.png)\n<style>section { background: url(${RAW}/zz/zip-line/zip-line.png) }</style>`,
    'a comment': `<!-- was ${RAW}/zz/zip-line/zip-line.png -->`,
    'a local path': 'cp ~/dev/oat-assets/zz/zip-line/zip-line.png .',
    'other capitals': `${RAW}/ZZ/Zip-Line/x.png`,
    'the file name alone': 'Use `zip-line.png` here.',
    'escaped for Markdown': 'zz/zip\\-line'
  };
  for (const [name, text] of Object.entries(forms)) {
    const r = setUp(t, { content: { 'drafts/a.md': text } }).run();
    assert.deepStrictEqual(listed(r), [], name);
    assert.deepStrictEqual([...new Set(why(r).map(w => w.rule))], [1], name);
  }
});

test('names with spaces and accents are found however they are written', t => {
  for (const text of ['zz/caf%C3%A9%20map/x', 'zz/café map/x', 'zz/cafe\u0301 map/x', 'zz/caf&#233;&nbsp;map/x', 'zz/caf\\u00e9 map/x']) {
    const r = setUp(t, { assets: { 'zz/café map/pic.png': 'p' }, content: { 'drafts/a.md': text } }).run();
    assert.ok(!listed(r).includes('zz/café map'), text);
  }
});

test('every kind of file in oat-content is searched', t => {
  for (const file of ['published/_as-published/2026-01-01-a/post.html', 'published/_as-published/2026-01-01-a/post.json', 'published/a/a-as-live.md', 'drafts/a/a-carousel.md', 'linkedin-published/p.txt', 'tables/t.csv', 'site/x.tsx', 'drafts/.hidden/n.md', 'no-extension']) {
    const r = setUp(t, { content: { [file]: `x ${RAW}/zz/zip-line/zip-line.png` } }).run();
    assert.match(why(r)[0]?.text ?? '', new RegExp(`oat-content/${file.replace(/[.]/g, '\\.')}`), file);
  }
});

test('a name that is part of another name is not a reference', t => {
  for (const text of ['zz/zip-line-2/a.png', 'zz/zip-lines', 'zz/zip-line_old', 'fuzz/zip-line', 'big-zip-line.png', 'zip-line.png.txt', 'zip-line', 'zip-line.jpg']) {
    assert.deepStrictEqual(listed(setUp(t, { content: { 'drafts/a.md': text } }).run()), ['zz/zip-line'], text);
  }
  const r = setUp(t, { assets: { 'zz/part-1/one.png': 'p', 'zz/part-10/ten.png': 'p' }, content: { 'drafts/a.md': 'zz/part-10/ten.png' } }).run();
  assert.deepStrictEqual(listed(r), ['zz/part-1', 'zz/zip-line']);
  assert.ok(names('see zz/part-1.', 'zz/part-1'));
  assert.ok(!names('zz/part-1.5', 'zz/part-1'));
});

test('a folder is kept for any file in it, such as a CSV, and not for its url.txt', t => {
  const assets = { 'zz/zip-line/zip-data.csv': 'a,b' };
  assert.deepStrictEqual(listed(setUp(t, { assets, content: { 'drafts/a.md': `[data](${RAW}/zz/other/zip-data.csv)` } }).run()), []);
  assert.deepStrictEqual(listed(setUp(t, { assets, content: { 'drafts/a.md': 'each has a url.txt and license.txt' } }).run()), ['zz/zip-line']);
});

test('what a README, a script or the site names is kept', t => {
  for (const [where, files] of [
    ['a README', { assets: { 'README.md': 'zz/zip-line' } }], ['another folder', { assets: { 'zz/other/page.html': '<img src="../zip-line/zip-line.png">' } }],
    ['a script', { tools: { 'x/run.py': 'open("zz/zip-line/zip-line.png")' } }], ['the site', { tools: { 'tools/site/lib/a.js': "const LOGO = 'zip-line.png'" } }],
    ['a script that reads the folder above', { assets: { 'yy/deep/zip/p.png': 'p' }, tools: { 'x.sh': 'ls zz/zip-line yy/deep/*.png' } }]
  ]) assert.deepStrictEqual(listed(setUp(t, files).run()), [], where);
  const article = setUp(t, { assets: { 'yy/deep/zip/p.png': 'p' }, content: { 'drafts/a.md': 'all of yy/deep/' } }).run();
  assert.ok(listed(article).includes('yy/deep/zip'), 'an article that names the folder above says nothing about this one');
});

test("a folder's own files, and the list of all folders, don't count as use", t => {
  const r = setUp(t, { assets: { 'zz/zip-line/url.txt': 'made by zz/zip-line/make.py', 'docs/provenance-before.json': '["zz/zip-line"]' } }).run();
  assert.deepStrictEqual(listed(r), ['zz/zip-line']);
});

test('brand art, the template and pictures at the top are never listed', t => {
  const r = setUp(t, { assets: { 'brand/x/icon.png': 'p', 'template/image.jpg': 'p', 'docs/shot.png': 'p', 'top.png': 'p', 'zz/words/only.txt': 'x' } }).run();
  assert.deepStrictEqual([r.folders, listed(r)], [1, ['zz/zip-line']]);
});

const placement = (asset, status = 'placed', more = {}) => ({ asset: [{ id: 'a1', ...asset }], asset_placement: [{ id: 'p1', asset_id: 'a1', status, ...more }] });

test('rule 2 alone: a placement that uses it keeps the folder, unless removed', t => {
  const s = setUp(t);
  for (const asset of [{ asset_path: 'zz/zip-line' }, { raw_asset_url: `${RAW}/zz/zip-line/zip-line.png` }]) {
    for (const status of ['planned', 'publishing', 'placed', 'published', 'failed']) {
      const r = s.run(placement(asset, status));
      assert.deepStrictEqual([listed(r), why(r).map(w => w.rule)], [[], [2]], status);
    }
    assert.deepStrictEqual(listed(s.run(placement(asset, 'removed'))), ['zz/zip-line']);
  }
  assert.deepStrictEqual(listed(s.run(placement({ asset_path: 'zz/zip-line-2' }))), ['zz/zip-line']);
  assert.deepStrictEqual(listed(s.run(placement({ asset_path: 'zz/other' }, 'placed', { snippet: `<img src="${RAW}/zz/zip-line/zip-line.png">` }))), []);
});

test('a placement that names no folder leaves rule 2 open', t => {
  const s = setUp(t);
  for (const data of [placement({}), { asset: [], asset_placement: [{ id: 'p1', asset_id: 'gone', status: 'placed' }] }]) {
    const r = s.run(data);
    assert.deepStrictEqual([r.ledgerChecked, r.unplaced], [false, ['p1']]);
  }
});

test('the form wrangler prints is read, and a broken export is refused', t => {
  const s = setUp(t);
  const { asset, asset_placement: placements } = placement({ asset_path: 'zz/zip-line' });
  assert.deepStrictEqual(listed(s.run([{ results: asset, success: true }, { results: placements, success: true }])), []);
  for (const bad of [{}, [], { asset }, { asset: [{}], asset_placement: [] }, { asset, asset_placement: [{ id: 'p' }] }, [{ results: asset, success: true }, { success: false }]]) {
    assert.throws(() => s.run(bad), /ledger export/, JSON.stringify(bad));
  }
});

test('rule 3 alone: a changed, new, staged, deleted or ignored file keeps the folder', t => {
  const changes = {
    changed: d => fs.writeFileSync(path.join(d, 'zz/zip-line/url.txt'), 'y'),
    new: d => fs.writeFileSync(path.join(d, 'zz/zip-line/new file.txt'), 'y'),
    'new, deeper': d => write(d, { 'zz/zip-line/more/x.txt': 'y' }),
    deleted: d => fs.rmSync(path.join(d, 'zz/zip-line/url.txt')),
    staged: d => { fs.writeFileSync(path.join(d, 'zz/zip-line/url.txt'), 'z'); git(d, 'add', '-A'); },
    'moved away': d => { fs.mkdirSync(path.join(d, 'yy')); git(d, 'mv', 'zz/zip-line/url.txt', 'yy/url.txt'); },
    ignored: d => { write(d, { '.git/info/exclude': '*.bak\n' }); fs.writeFileSync(path.join(d, 'zz/zip-line/a.bak'), 'y'); }
  };
  for (const [name, change] of Object.entries(changes)) {
    const s = setUp(t);
    change(s.assets);
    const r = s.run();
    assert.deepStrictEqual([listed(r), why(r).map(w => w.rule)], [[], [3]], name);
  }
  const s = setUp(t, { assets: { 'zz/zip-line-2/b.png': 'p' } });
  fs.writeFileSync(path.join(s.assets, 'zz/zip-line-2/b.png'), 'q');
  assert.deepStrictEqual(listed(s.run()), ['zz/zip-line'], 'a neighbour with a longer name');
});

// Everything in a folder, .git too: name, content and time of change.
const picture = dir => fs.readdirSync(dir, { recursive: true, withFileTypes: true }).map(e => {
  const full = path.join(e.parentPath, e.name), stat = fs.statSync(full);
  return [full, stat.mtimeMs, e.isFile() ? fs.readFileSync(full, 'base64') : ''];
}).sort();

test('the command writes nothing, says when the ledger was not checked, and knows no delete', t => {
  // The command also searches this repo, this file included: a name not in it.
  const name = `made-up-${process.pid}-${Date.now()}`;
  const s = setUp(t, { assets: { [`zz/${name}/${name}.png`]: 'picture' } });
  const ledger = s.ledger(EMPTY);
  // An old time stamp would make git want to refresh its index.
  fs.utimesSync(path.join(s.assets, 'zz/zip-line/url.txt'), 1e9, 1e9);
  const before = picture(s.top);
  const run = (...args) => spawnSync(process.execPath, [SCRIPT, '--assets', s.assets, '--content', s.content, ...args], { encoding: 'utf8' });
  const without = run();
  assert.strictEqual(without.status, 0, without.stderr);
  assert.match(without.stdout, /NOT checked/);
  assert.match(without.stdout, /nothing here is called safe/);
  assert.doesNotMatch(without.stdout, /meet all three/);
  const withLedger = run('--ledger', ledger);
  assert.match(withLedger.stdout, /1 image folder of 2 meets all three rules/);
  assert.match(withLedger.stdout, /1 KB {2}\d{4}-\d\d-\d\d {2}zz\/made-up-[\d-]+\n\s+not named anywhere, no placement, no uncommitted changes/);
  assert.match(run('--ledger', s.ledger(placement({})), '--kept').stdout, /Rule 2 can't be settled: 1 placement/);
  fs.writeFileSync(ledger, JSON.stringify(EMPTY));
  for (const option of ['--delete', '--force', '--yes', '--fix', 'zz/zip-line']) {
    const r = run(option);
    assert.strictEqual(r.status, 2, option);
    assert.match(r.stderr, /unknown option/);
  }
  assert.strictEqual(run('--ledger', path.join(s.top, 'none.json')).status, 2);
  assert.strictEqual(run('--also', path.join(s.top, 'none')).status, 2);
  assert.strictEqual(run('--assets', s.content).status, 2, 'not a git repo');
  const same = ([file]) => file !== ledger;
  assert.deepStrictEqual(picture(s.top).filter(same), before.filter(same));
});

test('--also searches another folder', t => {
  const s = setUp(t);
  const other = path.join(s.top, 'other');
  write(other, { 'page.html': `<img src="${RAW}/zz/zip-line/zip-line.png">` });
  assert.deepStrictEqual(listed(report({ ...s, also: [other], ledger: readLedger(s.ledger(EMPTY)) })), []);
});

test('plain() leaves broken codes alone', () => {
  assert.strictEqual(plain('100% %zz %E0%A4 &#99999999; ok'), '100% %zz %e0%a4 &#99999999; ok');
});

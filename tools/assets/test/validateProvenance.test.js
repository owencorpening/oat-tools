'use strict';

const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');

const SCRIPT = path.join(__dirname, '..', 'validate-provenance.js');
const FILES = { 'url.txt': 'https://example.com/photo', 'license.txt': 'CC0', 'photographer.txt': 'A. Lee' };

/** A folder of assets: { 'folder/file': contents }. */
function assets(t, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-provenance-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  for (const [name, contents] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, name)), { recursive: true });
    fs.writeFileSync(path.join(root, name), contents);
  }
  return root;
}
const inFolder = (folder, files) => Object.fromEntries(Object.entries(files).map(([name, c]) => [`${folder}/${name}`, c]));
const run = (args, env = {}) => spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8', env: { ...process.env, ...env } });
const report = (...args) => {
  const done = run([...args, '--json']);
  return { status: done.status, ...JSON.parse(done.stdout) };
};

test('a folder with all three files passes, and one set covers several pictures', (t) => {
  const root = assets(t, inFolder('dam', { ...FILES, 'a.png': 'x', 'b.JPG': 'x', 'c d.webp': 'x' }));
  const done = run([root]);
  assert.equal(done.status, 0);
  assert.equal(done.stdout, `Checked 1 asset folder under ${root}. 0 missing provenance.\n`);
});

for (const gone of Object.keys(FILES)) {
  test(`names ${gone} when it is the one missing, and every picture it leaves without`, (t) => {
    const { [gone]: _, ...rest } = FILES;
    const root = assets(t, { ...inFolder('dam', { ...rest, 'a.png': 'x', 'b.png': 'x' }), ...inFolder('ok', { ...FILES, 'c.png': 'x' }) });
    const done = run([root]);
    assert.equal(done.status, 1);
    assert.equal(done.stdout, `dam\n  images: a.png, b.png\n  missing: ${gone}\nChecked 2 asset folders under ${root}. 1 missing provenance.\n`);
  });
}

test('an empty file is not provenance', (t) => {
  const root = assets(t, inFolder('dam', { ...FILES, 'url.txt': '', 'license.txt': ' \n', 'a.png': 'x' }));
  const done = run([root]);
  assert.equal(done.status, 1);
  assert.match(done.stdout, /empty: url\.txt, license\.txt/);
  assert.deepEqual(report(root).failures[0].empty, ['url.txt', 'license.txt']);
});

test('a JSON file, broken or not, neither stands in for the three files nor stops the check', (t) => {
  for (const json of ['{"license":"CC0"}', '{"license":']) {
    const root = assets(t, { ...inFolder('dam', { 'a.png': 'x', 'a.png.provenance.json': json }), ...inFolder('ok', { ...FILES, 'b.png': 'x', 'b.json': json }) });
    const { status, failures, checkedAssetFolders } = report(root);
    assert.equal(status, 1);
    assert.equal(checkedAssetFolders, 2);
    assert.deepEqual(failures.map((f) => [f.relPath, f.missing]), [['dam', ['url.txt', 'license.txt', 'photographer.txt']]]);
  }
});

test('--section checks that folder only, as in the README', (t) => {
  const root = assets(t, { ...inFolder('water-series/part-09', { ...FILES, 'a.png': 'x' }), 'other/b.png': 'x' });
  assert.equal(run([root, '--section', 'water-series/part-09']).status, 0);
  assert.equal(run([root]).status, 1);
  assert.equal(run([], { OAT_ASSET_REPO_PATH: root }).status, 1);
});

test('a forgotten, wrong or non-folder section is an error, never a clean report', (t) => {
  const root = assets(t, { 'dam/a.png': 'x' });
  for (const [args, says] of [[['--section'], /needs a folder/], [['--section', '--json'], /needs a folder/], [['--section', 'nowhere'], /path not found/], [['--section', 'dam/a.png'], /not a folder/]]) {
    const done = run([root, ...args]);
    assert.notEqual(done.status, 0);
    assert.match(done.stderr, says);
    assert.doesNotMatch(done.stdout, /0 missing/);
  }
});

test('a folder that can’t be read is an error, not a clean one', { skip: process.getuid?.() === 0 && 'root can read every folder' }, (t) => {
  const root = assets(t, { 'dam/a.png': 'x' });
  fs.chmodSync(path.join(root, 'dam'), 0);
  const done = run([root]);
  fs.chmodSync(path.join(root, 'dam'), 0o755);
  assert.equal(done.status, 1);
  assert.match(done.stderr, /permission denied/);
});

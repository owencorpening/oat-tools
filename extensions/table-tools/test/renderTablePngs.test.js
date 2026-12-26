'use strict';

// scripts/render-table-pngs.sh, run from a copy in a temporary folder with
// stand-ins for curl (Google Sheets) and the browser. ImageMagick is real.

const { test, beforeEach, afterEach } = require('node:test');
const assert = require('node:assert');
const { spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const SCRIPTS = path.join(__dirname, '..', 'scripts');
const missing = ['bash', 'python3', 'convert', 'identify'].filter(t => spawnSync('bash', ['-c', `command -v ${t}`]).status !== 0);
const skip = missing.length ? `needs ${missing.join(' and ')}` : false;
const NAME = 'part09-table-year';

let dir, images, png;
beforeEach(() => {
  // Spaces, a % and an accent in every path.
  dir = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'oat-sheets-')), 'my 50% café');
  images = path.join(dir, 'pictures of tables');
  png = path.join(images, NAME, `${NAME}-preview.png`);
  const put = (file, text, mode) => {
    fs.mkdirSync(path.dirname(path.join(dir, file)), { recursive: true });
    fs.writeFileSync(path.join(dir, file), text, { mode });
  };
  // Only this copy: beside it there is no credentials folder, so no Google sign-in.
  let script = fs.readFileSync(path.join(SCRIPTS, 'render-table-pngs.sh'), 'utf8');
  const all = script.match(/declare -A SHEETS=\(\n[\s\S]*?\n\)/)[0];
  assert.match(all, /part09-table-year/);
  script = script.replace(all, `declare -A SHEETS=(\n  [${NAME}]=sheet-id\n)`); // one table is enough, and faster
  put('a/b/scripts/render-table-pngs.sh', script, 0o755);
  fs.copyFileSync(path.join(SCRIPTS, 'screenshot-html.sh'), path.join(dir, 'a/b/scripts/screenshot-html.sh'));
  put('bin/curl', '#!/bin/bash\nprintf "%s\\n" "$@" > "$FAKE/curl-args.txt"\n[ -f "$FAKE/values.json" ] || exit 22\ncat "$FAKE/values.json"\n', 0o755);
  // Draws a real one-colour PNG; keeps the page it was given.
  put('node_modules/puppeteer/index.js', `
    const fs = require('fs'), cp = require('child_process');
    const element = { evaluate: async () => null, boundingBox: async () => ({ width: 3000, height: 1200 }),
      screenshot: async ({ path }) => { if (process.env.BROWSER === 'halfway') return; cp.execFileSync('convert', ['-size', '3000x1200', 'xc:teal', 'png:' + path]); } };
    exports.launch = async () => {
      if (process.env.BROWSER === 'fails') throw new Error('the browser did not start');
      return { close: async () => {}, newPage: async () => ({ setViewport: async () => {}, $: async () => element,
        goto: async url => fs.copyFileSync(decodeURI(url.replace('file://', '')), process.env.FAKE + '/page.html') }) };
    };`);
});
afterEach(() => fs.rmSync(path.dirname(dir), { recursive: true, force: true }));

function run(values, env = {}) {
  if (values) fs.writeFileSync(path.join(dir, 'values.json'), JSON.stringify({ values }));
  return spawnSync('bash', [path.join(dir, 'a/b/scripts/render-table-pngs.sh'), images], {
    encoding: 'utf8',
    env: { ...process.env, PATH: `${dir}/bin:${process.env.PATH}`, FAKE: dir, TOKEN: 'made-up', PUPPETEER_DIR: dir, ...env }
  });
}
const cells = () => [...fs.readFileSync(path.join(dir, 'page.html'), 'utf8').matchAll(/<t[hd]>(.*?)<\/t[hd]>/gs)].map(m => m[1]);
const VALUES = [['Year', 'Cost'], ['2026', '−1,234.50']];

test('a picture the size of the table, however wide, in a folder with spaces', { skip }, () => {
  const { status, stdout, stderr } = run(VALUES);
  assert.strictEqual(status, 0, stdout + stderr);
  const bytes = fs.readFileSync(png);
  assert.deepStrictEqual([bytes.readUInt32BE(16), bytes.readUInt32BE(20)], [3020, 1220]); // 10 px of white around it
  assert.match(stdout, /PNG: 3020x1220 → /);
  assert.match(stdout, /All tables rendered/);
});

test('the cells are the sheet\'s: signs, line breaks, empty ends, every row and column', { skip }, () => {
  const rows = [['A', 'B & C'], ['1 < 2', 'one\ntwo', 'beyond the header'], ['<b>x</b>'], ...Array.from({ length: 150 }, (_, i) => [String(i), `$${i},000`])];
  assert.strictEqual(run(rows).status, 0);
  const seen = cells();
  assert.deepStrictEqual(seen.slice(0, 9), ['A', 'B &amp; C', '', '1 &lt; 2', 'one<br>two', 'beyond the header', '&lt;b&gt;x&lt;/b&gt;', '', '']);
  assert.strictEqual(seen.length, 3 * rows.length);
  // Google is asked for the whole sheet, not for its first 100 rows.
  assert.match(fs.readFileSync(path.join(dir, 'curl-args.txt'), 'utf8'), /\/values\/Sheet1$/m);
});

const FAILS = {
  'the browser fails': [VALUES, { BROWSER: 'fails' }, /screenshot error/],
  'the browser says it is done and there is no file': [VALUES, { BROWSER: 'halfway' }, /screenshot error/],
  'the sheet can\'t be read': [null, {}, /could not fetch values/],
  'the sheet is empty': [[], {}, /HTML generation error/]
};
for (const [name, [values, env, says]] of Object.entries(FAILS)) {
  test(`${name}: the old picture stays, and is not called new`, { skip }, () => {
    fs.mkdirSync(path.dirname(png), { recursive: true });
    spawnSync('convert', ['-size', '40x30', 'xc:red', `png:${png}`]);
    const old = fs.readFileSync(png), then = new Date('2026-01-01');
    fs.utimesSync(png, then, then);
    const { status, stdout } = run(values, env);
    assert.strictEqual(status, 1, stdout);
    assert.match(stdout, says);
    assert.match(stdout, /1 table\(s\) failed/);
    assert.doesNotMatch(stdout, /PNG: |All tables rendered/);
    assert.deepStrictEqual(fs.readFileSync(png), old);
    assert.strictEqual(+fs.statSync(png).mtime, +then);
  });
}

test('no picture yet and a browser that fails: none is made', { skip }, () => {
  assert.strictEqual(run(VALUES, { BROWSER: 'fails' }).status, 1);
  assert.ok(!fs.existsSync(png));
});

test('without a token or credentials it stops, and says so', { skip }, () => {
  const { status, stderr } = run(VALUES, { TOKEN: '', GOOGLE_OAUTH_TOKEN: '' });
  assert.strictEqual(status, 1);
  assert.match(stderr, /TOKEN env var not set/);
});

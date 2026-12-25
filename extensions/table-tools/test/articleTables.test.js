'use strict';

// Extract and render on made-up articles in a temporary folder, with a
// stand-in for the browser and a local git repo as the assets repo.

const assert = require('assert');
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { extractTables, renderTables, publishAssets } = require('../lib/articleTables');
const { parseCsv } = require('../lib/csv');
const { renderTableHtml, readStamp } = require('../lib/tableImage');
const { manifestCsvs, pngsFor } = require('../scripts/compare-tables');

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-article-tables-'));
let made = 0;

const ARTICLE = `# Title

| Stream | Revenue |
| --- | --- |
| **Gas**, transport | \\$151M |
| Water \\| sales | 9M<br>a "low" year |

Between.

<figure>
  <img width="10" src="x.png" alt="x">
  <figcaption>Figure 1 — An older one.<br><a href="#">View full data table</a></figcaption>
</figure>

| Stream | 收入 |
|---|---|
| [Rail](https://example.org/a) | 23 |

\`\`\`
| Not | A table |
|---|---|
\`\`\`
`;

function article(text = ARTICLE) {
  const dir = path.join(tmp, `a${++made}`);
  fs.mkdirSync(dir);
  const file = path.join(dir, 'article.md');
  fs.writeFileSync(file, text);
  const read = () => fs.readFileSync(file, 'utf8');
  const inTables = name => path.join(dir, 'tables', name);
  return { dir, file, read, inTables, assetsDir: path.join(dir, 'assets') };
}

// A real PNG's frame: signature, IHDR with the given width, IEND.
function browser() {
  const pages = [];
  const screenshot = async (html, out) => {
    pages.push(html);
    const png = Buffer.alloc(45);
    png.write('\x89PNG\r\n\x1a\n', 'latin1');
    png.writeUInt32BE(13, 8);
    png.write('IHDR', 12, 'latin1');
    png.writeUInt32BE(1625, 16);
    png.write('IEND', 37, 'latin1');
    fs.writeFileSync(out, png);
  };
  return { pages, screenshot };
}

const statuses = result => result.map(r => r.status);

async function main() {
  // ── The look ───────────────────────────────────────────────────────────────
  const rowClasses = html => [...html.matchAll(/<tr class="(\w+)">/g)].map(m => m[1]);
  const four = [['1'], ['2'], ['3'], ['4']];
  assert.deepStrictEqual(rowClasses(renderTableHtml(['A'], four)), ['odd', 'even', 'odd', 'even']); // odd is white
  assert.deepStrictEqual(rowClasses(renderTableHtml(['A'], four, { totalRow: true })), ['odd', 'even', 'odd', 'total']);
  assert.deepStrictEqual(rowClasses(renderTableHtml(['A'], four, { totalRow: true, firstRowTinted: true })),
    ['even', 'odd', 'even', 'total'], "Promote All Tables keeps today's look");
  assert.match(renderTableHtml(['<b>'], [['a\nb & <i>']]), /<th>&lt;b&gt;<\/th>.*<td>a<br>b &amp; &lt;i&gt;<\/td>/s);

  // ── Extract ────────────────────────────────────────────────────────────────
  const a = article();
  assert.throws(() => extractTables(a.file, {}), /part number/);
  assert.throws(() => extractTables(a.file, { part: '../x' }), /part number/);
  assert.deepStrictEqual(extractTables(a.file, { part: '09' }), [
    { line: 3, csv: 'tables/part09-table-stream.csv', status: 'written' },
    { line: 15, csv: 'tables/part09-table-stream2.csv', status: 'written' }
  ]);
  assert.strictEqual(a.read(), ARTICLE, 'the markdown is left alone');
  assert.deepStrictEqual(parseCsv(fs.readFileSync(a.inTables('part09-table-stream.csv'), 'utf8')),
    [['Stream', 'Revenue'], ['Gas, transport', '$151M'], ['Water | sales', '9M\na "low" year']]);
  assert.deepStrictEqual(statuses(extractTables(a.file, { part: '09' })), ['unchanged', 'unchanged']);

  // A CSV edited by hand is not overwritten unless asked.
  fs.appendFileSync(a.inTables('part09-table-stream.csv'), 'Power,193\r\n');
  assert.deepStrictEqual(statuses(extractTables(a.file, { part: '09' })), ['conflict', 'unchanged']);
  assert.match(fs.readFileSync(a.inTables('part09-table-stream.csv'), 'utf8'), /Power/);

  // ── Render ─────────────────────────────────────────────────────────────────
  const b = browser();
  const render = (from, options = {}) => renderTables(from.file, { assetsDir: from.assetsDir, screenshot: b.screenshot, ...options });

  // Two versions of the data: neither is picked, the other table still goes.
  let result = await render(a, { series: 'water-series' });
  assert.deepStrictEqual(statuses(result.tables), ['failed', 'rendered']);
  assert.match(result.tables[0].message, /differ/);
  assert.match(a.read(), /\| \*\*Gas\*\*/);
  assert.deepStrictEqual(statuses(extractTables(a.file, { part: '09', force: true })), ['written']);

  result = await render(a, { series: 'water-series' });
  assert.deepStrictEqual(statuses(result.tables), ['rendered', 'unchanged']);
  const base = 'owencorpening/oat-assets';
  const at = 'main/generated/water-series/part-09/part09-table-stream';
  assert.ok(a.read().startsWith(`# Title

<!-- oat-table: tables/part09-table-stream.csv -->
<figure>
  <img width="813" src="https://raw.githubusercontent.com/${base}/${at}.png" alt="Data table with the columns Stream, Revenue">
  <figcaption>Figure 1 — Stream vs. Revenue<br><a href="https://github.com/${base}/blob/${at}.csv">View full data table</a></figcaption>
</figure>

Between.
`), a.read());
  assert.match(a.read(), /Figure 2 — An older one/);
  assert.match(a.read(), /Figure 3 — Stream vs. 收入/);
  assert.match(a.read(), /\| Not \| A table \|/, 'a table in a code block is an example');
  assert.match(b.pages[0], /<td>Rail<\/td>/, 'a link shows as its words');
  assert.match(b.pages[1], /9M<br>a &quot;low&quot; year/);
  const folder = path.join(a.assetsDir, 'generated', 'water-series', 'part-09');
  assert.ok(fs.readFileSync(path.join(folder, 'part09-table-stream.csv')).equals(fs.readFileSync(a.inTables('part09-table-stream.csv'))));
  assert.match(readStamp(fs.readFileSync(path.join(folder, 'part09-table-stream.png'))), /^[0-9a-f]{64}$/);
  assert.match(fs.readFileSync(path.join(folder, 'photographer.txt'), 'utf8'), /Owen/);

  // Again with the same CSVs: no page rendered, no file touched, no series needed.
  const snapshot = dir => fs.readdirSync(dir, { recursive: true, withFileTypes: true }).filter(e => e.isFile())
    .map(e => path.join(e.parentPath, e.name)).sort().map(f => [f, fs.statSync(f).mtimeMs, fs.readFileSync(f, 'latin1')]);
  const before = snapshot(a.dir);
  const pages = b.pages.length;
  result = await render(a);
  assert.deepStrictEqual([result.changed, statuses(result.tables), b.pages.length], [false, ['unchanged', 'unchanged'], pages]);
  assert.deepStrictEqual(snapshot(a.dir), before);

  // A new table with a used name gets the next one; the figures keep theirs.
  fs.appendFileSync(a.file, '\n| Stream | New |\n|---|---|\n| x | 1 |\n');
  assert.deepStrictEqual(extractTables(a.file, { part: '09' }).map(r => [r.csv, r.status]), [['tables/part09-table-stream3.csv', 'written']]);

  // An edited CSV updates its figure in place and keeps the caption and alt written by hand.
  fs.writeFileSync(a.file, a.read().replace('Stream vs. Revenue', 'What gas earns, in $1').replace('Data table with the columns Stream, Revenue', 'By hand'));
  fs.appendFileSync(a.inTables('part09-table-stream.csv'), 'Total,160\r\n');
  fs.writeFileSync(path.join(folder, 'license.txt'), 'by hand');
  const text = a.read();
  result = await render(a, { series: 'water-series' });
  assert.deepStrictEqual(statuses(result.tables), ['rendered', 'unchanged', 'rendered']);
  assert.ok(a.read().startsWith(text.split('\n| Stream | New |')[0].trimEnd()));
  assert.strictEqual(fs.readFileSync(path.join(folder, 'license.txt'), 'utf8'), 'by hand');
  assert.ok(!b.pages.some(page => /class="total"/.test(page)), 'no total row unless asked');

  // meta.json: a total row, a caption and alt text.
  fs.writeFileSync(a.inTables('part09-table-stream.meta.json'), JSON.stringify({ totalRow: true, caption: 'Costs $5 & "up"', alt: 'A <table>' }));
  await render(a);
  assert.match(b.pages.at(-1), /<tr class="total"><td>Total/);
  assert.match(a.read(), /<figcaption>Figure 1 — Costs &#36;5 &amp; &quot;up&quot;<br><a /);
  assert.match(a.read(), /alt="A &lt;table&gt;"/);
  assert.strictEqual((await render(a)).changed, false);

  // ── A marker on its own, odd names, and what goes wrong ─────────────────────
  const c = article('Text.\r\n\r\n<!-- oat-table: tables/my-essay-table-x.csv -->\r\n\r\nMore.\r\n\r\n<!-- oat-table: tables/gone.csv -->\r\n<!-- oat-table: ../../secret.csv -->\r\n');
  fs.mkdirSync(path.join(c.dir, 'tables'));
  fs.writeFileSync(c.inTables('my-essay-table-x.csv'), 'X,Y\n1,2\n');
  result = await render(c);
  assert.match(result.tables[0].message, /series is needed the first time/);
  assert.match((await render(c, { series: '../up' })).tables[0].message, /folder name/);
  result = await render(c, { series: 'standalone' });
  assert.deepStrictEqual(statuses(result.tables), ['rendered', 'failed', 'failed']);
  assert.match(result.tables[1].message, /does not exist/);
  assert.match(result.tables[2].message, /outside the article/);
  assert.match(c.read(), /generated\/standalone\/my-essay\/my-essay-table-x\.png/);
  assert.ok(!/[^\r]\n/.test(c.read()), 'CRLF line ends are kept');

  for (const [content, message] of [['a,b\n"x', /never closed/], ['a,b\n1,2,3', /3 fields/], [Buffer.from([0x61, 0xff]), /not UTF-8/]]) {
    fs.writeFileSync(c.inTables('my-essay-table-x.csv'), content);
    const text = c.read();
    assert.match((await render(c)).tables[0].message, message);
    assert.strictEqual(c.read(), text);
  }

  const d = article('| A | B |\n|---|---|\n| 1 | 2 |\n');
  assert.match((await render(d, { series: 's' })).tables[0].message, /extract it first/);
  extractTables(d.file, { part: '1' });
  result = await render(d, { series: 's', screenshot: async () => { throw new Error('no Chrome'); } });
  assert.match(result.tables[0].message, /no Chrome/);
  assert.match(d.read(), /^\| A \| B \|/, 'the table stays if its picture could not be made');

  // ── Publish: only these files are committed ────────────────────────────────
  const git = (...args) => cp.execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@example.org', ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
  const remote = path.join(tmp, 'remote.git');
  const repo = path.join(tmp, 'repo');
  git('init', '-q', '--bare', '-b', 'main', remote);
  git('init', '-q', '-b', 'main', repo);
  git('-C', repo, 'config', 'user.name', 't');
  git('-C', repo, 'config', 'user.email', 't@example.org');
  git('-C', repo, 'config', 'core.hooksPath', '/dev/null');
  git('-C', repo, 'remote', 'add', 'origin', remote);
  git('-C', repo, 'config', 'push.autoSetupRemote', 'true');
  fs.writeFileSync(path.join(repo, 'someone-elses.txt'), 'staged');
  git('-C', repo, 'add', 'someone-elses.txt');
  result = await render(d, { series: 's', assetsDir: repo });
  assert.strictEqual(await publishAssets(repo, result.files, 'Tables for d'), true);
  assert.deepStrictEqual(git('-C', remote, 'ls-tree', '-r', '--name-only', 'main').trim().split('\n').map(f => path.basename(f)),
    ['license.txt', 'part1-table-a.csv', 'part1-table-a.png', 'photographer.txt', 'url.txt']);
  assert.match(git('-C', repo, 'status', '--porcelain'), /A {2}someone-elses\.txt/);
  assert.strictEqual(await publishAssets(repo, result.files, 'again'), false);

  // ── The comparison's reading of the manifest ───────────────────────────────
  assert.deepStrictEqual(manifestCsvs('| Name | CSV path(s) |\n|---|---|\n| a | `x/a.csv` `y/a.csv` |\n\n| Other |\n|---|\n| `no.csv` |'), ['x/a.csv', 'y/a.csv']);
  assert.deepStrictEqual(pngsFor('t-table-a', ['x/t-table-a.png', 't-table-a-preview.png', 't-table-a-25yr.png', 't-table-a-phone.png', 't-table-a2.png']),
    ['x/t-table-a.png', 't-table-a-preview.png', 't-table-a-25yr.png']);
}

main().then(
  () => console.log('articleTables tests passed'),
  err => { console.error(err); process.exitCode = 1; }
).finally(() => fs.rmSync(tmp, { recursive: true, force: true }));

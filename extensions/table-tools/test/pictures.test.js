'use strict';

// The words and numbers on cards and tables, read back and measured in a
// headless browser: are they the ones given, and are they all inside the
// picture? Made-up text, in a temporary folder. Nothing is published.

const { test, before, after } = require('node:test');
const assert = require('node:assert');
const { spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { PULLQUOTE_VARIANTS, pullquoteEmbed, escapeHtml } = require('../lib/pullquoteCard');
const { renderTableHtml } = require('../lib/tableImage');
const { renderTables } = require('../lib/articleTables');
const { readTable, stringifyCsv } = require('../lib/csv');

const TOOLS = path.join(__dirname, '..');
const SCRIPT = path.join(TOOLS, 'scripts', 'screenshot-html.sh');
// The test runner gives an empty HOME; the browser is in the real one.
process.env.PUPPETEER_CACHE_DIR ||= path.join(os.userInfo().homedir, '.cache', 'puppeteer');

const noBrowser = (() => {
  try {
    const { executablePath } = require('puppeteer');
    const probe = spawnSync(process.execPath, ['-e', `Promise.resolve(require(${JSON.stringify(require.resolve('puppeteer'))}).executablePath()).then(p => process.stdout.write(p))`], { encoding: 'utf8' });
    if (typeof executablePath === 'function' && fs.existsSync(probe.stdout)) return false;
    return 'no browser: run "npx puppeteer browsers install chrome" in extensions/table-tools';
  } catch {
    return 'puppeteer is not installed: run "npm ci" in extensions/table-tools';
  }
})();
const inBrowser = (name, run) => test(name, { skip: noBrowser }, run);

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-pictures-'));
let browser, page;
before(async () => {
  if (noBrowser) return;
  browser = await require('puppeteer').launch({ args: ['--no-sandbox'] });
  page = await browser.newPage();
  await page.setViewport({ width: 900, height: 800 });
});
after(async () => {
  if (browser) await browser.close();
  fs.rmSync(tmp, { recursive: true, force: true });
});

// The words of an element, and how far its text goes past its edges (0 or less is inside).
const measure = (frame, words) => page.evaluate((frame, words) => {
  const box = document.querySelector(frame).getBoundingClientRect();
  const texts = document.createTreeWalker(document.querySelector(frame), NodeFilter.SHOW_TEXT);
  let past = -Infinity;
  while (texts.nextNode()) {
    const range = document.createRange();
    range.selectNodeContents(texts.currentNode);
    for (const r of range.getClientRects()) {
      if (r.width) past = Math.max(past, box.left - r.left, r.right - box.right, box.top - r.top, r.bottom - box.bottom);
    }
  }
  return { past, words: [...document.querySelectorAll(words)].map(e => e.innerText) };
}, frame, words);

const LONG = 'The pipe was there before the town was, and the town grew around it without asking what it carried. '.repeat(8).trim();
const QUOTES = {
  'straight and curly quotes': `She said "no", then 'maybe', then “yes” — it’s ‘done’`,
  'dashes and signs': 'From 3–5 % — a −2 °C drop, ±1, $4.5M…',
  'accents and other alphabets': 'Zoë Ångström à São Paulo, 水, مرحبا',
  'what HTML would take as its own': 'R&D: a < b > c, <b>bold</b> &amp; &lt;',
  'a backslash': 'Look in C:\\new\\table for it',
  'one letter': 'I',
  'a very short quote': 'No.',
  'the longest in oat-content (702 characters), and a little more': LONG,
  'a word longer than the card': `See https://example.com/${'long-path/'.repeat(15)} now`,
  'a long word without a hyphen': 'x'.repeat(300)
};

for (const [variant, html] of Object.entries(PULLQUOTE_VARIANTS)) {
  inBrowser(`${variant} card: exactly the words given, all inside`, async () => {
    for (const [name, quote] of Object.entries(QUOTES)) {
      await page.setContent(html(quote));
      const { past, words } = await measure('.pullquote-frame', '.quote-text');
      assert.deepStrictEqual(words, [quote], name);
      assert.ok(past <= 0, `${name}: ${past} px past the edge`);
    }
  });
}

inBrowser('card: a line break separates words, and markdown\'s backslash goes', async () => {
  await page.setContent(PULLQUOTE_VARIANTS.light('one\ntwo, 5\\* and \\$4'));
  assert.deepStrictEqual((await measure('.pullquote-frame', '.quote-text')).words, ['one two, 5* and $4']);
});

inBrowser('card: the image\'s text says the same words', async () => {
  for (const [name, quote] of Object.entries(QUOTES)) {
    await page.setContent(pullquoteEmbed('data:,', quote));
    assert.strictEqual(await page.$eval('img', e => e.alt), quote, name);
  }
});

const cells = () => page.$$eval('tr', rows => rows.map(row => [...row.children].map(cell => cell.innerText)));
const twelve = Array.from({ length: 12 }, (_, i) => `Column ${i + 1}`);
const TABLES = {
  'the cells that go wrong': [['Item', 'Cost', 'Note'],
    ['Pipes, valves', '$1,234,567.89', 'two\nlines'], ['Change', '−4.2%', ''], ['', '-0.50', 'R&D <1 "low"'], ['Path', '007', 'C:\\new']],
  'one column': [['Year'], ['2026'], ['1,000'], ['']],
  'twelve columns': [twelve, twelve.map((_, i) => String(i * 1234.5)), twelve.map(() => 'a few words here')],
  'a very long word': [['Word', 'n'], ['x'.repeat(400), '12']]
};
for (const [name, rows] of Object.entries(TABLES)) {
  inBrowser(`table, ${name}: the picture's page says what the CSV says, all inside`, async () => {
    const { headers, rows: data } = readTable(stringifyCsv(rows));
    for (const look of [{}, { totalRow: true, firstRowTinted: true }]) {
      await page.setContent(renderTableHtml(headers, data, look));
      assert.deepStrictEqual(await cells(), rows);
      const { past } = await measure('.table-frame', 'td');
      assert.ok(past <= 0, `${past} px past the edge`);
    }
  });
}

// From the CSV beside an article to the page of its picture.
test('a link in a cell is its words in the picture, and whole in the CSV', async () => {
  const article = path.join(tmp, 'article');
  fs.mkdirSync(path.join(article, 'tables'), { recursive: true });
  const rows = [['Source', 'n'], ['See [the study](https://example.com/a?b=1&c=2), p. 4', '1'],
    ['[Foo](https://en.wikipedia.org/wiki/Foo_(bar)) too', '2'], ['[titled](https://example.com "A title")', '3'], ['[not a link] (really)', '4']];
  fs.writeFileSync(path.join(article, 'tables', 'part09-table-links.csv'), stringifyCsv(rows));
  fs.writeFileSync(path.join(article, 'a.md'), '# T\n\n<!-- oat-table: tables/part09-table-links.csv -->\n');
  let html;
  const result = await renderTables(path.join(article, 'a.md'), {
    series: 'test', assetsDir: path.join(tmp, 'assets'), screenshot: async page => { html = page; throw new Error('far enough'); }
  });
  assert.strictEqual(result.tables[0].message, 'far enough');
  const shown = [...html.matchAll(/<td>(.*?)<\/td>/g)].map(m => m[1]);
  assert.deepStrictEqual(shown, ['See the study, p. 4', '1', 'Foo too', '2', 'titled', '3', '[not a link] (really)', '4']);
});

test('escapeHtml: only markdown\'s own escapes lose their backslash', () => {
  assert.strictEqual(escapeHtml('\\$5 \\| C:\\new \\\\ <'), '$5 | C:\\new \\ &lt;');
});

const shoot = (name, html, selector, ...rest) => {
  const input = path.join(tmp, `${name} page.html`), output = path.join(tmp, `${name} picture.png`);
  fs.writeFileSync(input, html);
  const run = spawnSync('bash', [SCRIPT, input, output, '900', selector, ...rest], { encoding: 'utf8', env: { ...process.env, PUPPETEER_DIR: TOOLS } });
  return { ...run, output };
};

inBrowser('the picture is as big as the page says, a wide and a tall one too', () => {
  for (const [name, rows] of [['wide', [twelve, twelve.map(() => 'a few words here')]], ['tall', [['n'], ...Array.from({ length: 120 }, (_, i) => [String(i)])]]]) {
    const { status, stdout, stderr, output } = shoot(name, renderTableHtml(rows[0], rows.slice(1)), '.table-frame');
    assert.strictEqual(status, 0, stderr);
    const { width, height } = JSON.parse(stdout);
    const png = fs.readFileSync(output);
    // The size on the page is rounded up from a fraction of a pixel.
    const short = [width * 2 - png.readUInt32BE(16), height * 2 - png.readUInt32BE(20)];
    assert.ok(short.every(n => n >= 0 && n <= 2), `${name}: ${short} pixels less than the page`);
    assert.ok(name === 'wide' ? width > 1600 : height > 3000);
  }
});

inBrowser('text that would be cut off, or a picture too big to open, is refused, and the file there is left alone', () => {
  const cut = '<div class="f" style="width:100px;overflow:hidden;white-space:nowrap">These words do not fit in here</div>';
  fs.writeFileSync(path.join(tmp, 'cut picture.png'), 'old');
  const refused = shoot('cut', cut, '.f');
  assert.strictEqual(refused.status, 1);
  assert.match(refused.stderr, /^text would be cut off: "These words do not fit in here"$/m);
  assert.strictEqual(fs.readFileSync(refused.output, 'utf8'), 'old');

  const huge = shoot('huge', renderTableHtml(['A'], [['x'.repeat(2500)]]), '.table-frame');
  assert.strictEqual(huge.status, 1);
  assert.match(huge.stderr, /30000 is the most: shorten the longest cell/);
  assert.ok(!fs.existsSync(huge.output));
});

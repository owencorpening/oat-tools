'use strict';

// The bookmarklet as it is built, run on small made-up pages. Nothing leaves this computer: fetch is a stand-in.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { JSDOM } = require('jsdom');

const LEDGER = 'https://ledger.example';
const TOKEN = 'made-up%41token'; // the browser would decode a bare %41 to A
const PAGE = 'https://photos.example/river';

// Builds it the way the README says: fill in the address and the token, then run the build script.
function build(token = TOKEN) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bookmarklet-'));
  try {
    const source = fs.readFileSync(path.join(__dirname, 'image-capture-bookmarklet.js'), 'utf8')
      .replace('YOUR_LEDGER_API_URL_HERE', `${LEDGER}/`);
    fs.writeFileSync(path.join(dir, 'image-capture-bookmarklet.js'), token ? source.replace('YOUR_LEDGER_API_TOKEN_HERE', token) : source);
    fs.copyFileSync(path.join(__dirname, 'build-bookmarklet.js'), path.join(dir, 'build-bookmarklet.js'));
    return execFileSync(process.execPath, [path.join(dir, 'build-bookmarklet.js')], { encoding: 'utf8' }).trim();
  } finally {
    fs.rmSync(dir, { recursive: true });
  }
}
const BUILT = build();

// Clicks it on a page. answer: what the ledger says; section: what the helper on this computer says.
async function click(body, { url = PAGE, head = '<title>River</title>', built = BUILT, answer, section } = {}) {
  const { window } = new JSDOM(`<!DOCTYPE html><head>${head}</head><body>${body}</body>`, { url, runScripts: 'outside-only' });
  // jsdom loads no images, so their size comes from the page.
  for (const img of window.document.images) {
    for (const [size, name] of [['naturalWidth', 'width'], ['naturalHeight', 'height']]) {
      Object.defineProperty(img, size, { value: Number(img.getAttribute(name)) || 0 });
    }
  }
  const before = window.document.documentElement.outerHTML;
  const calls = [], errors = [];
  window.fetch = async (to, options) => {
    calls.push({ to: String(to), ...options });
    if (!String(to).startsWith(LEDGER)) {
      if (!section) throw new TypeError('Failed to fetch');
      return section();
    }
    const sent = JSON.parse(options.body);
    return answer ? answer(sent) : Response.json({ asset: { photographer: sent.photographer, license: sent.license, status: 'staged' } }, { status: 201 });
  };
  window.console.error = (...words) => errors.push(words.join(' '));
  const said = await new Promise(done => {
    window.alert = done;
    assert.match(built, /^javascript:void\(.*\)$/); // one line, as a bookmark's address has to be
    window.eval(decodeURIComponent(built.slice('javascript:'.length)));
  });
  const saves = calls.filter(call => call.to.startsWith(LEDGER));
  // Whatever happens, the token is in the header and nowhere else.
  const shown = [said, ...errors, window.document.documentElement.outerHTML, window.location.href, ...calls.map(c => c.to + c.body)].join('\n');
  assert.ok(!/made-up/.test(shown), 'the token got out');
  assert.equal(window.document.documentElement.outerHTML, before);
  window.close();
  return { said, saves, errors: errors.join('\n'), sent: saves[0] && JSON.parse(saves[0].body) };
}
const credit = async body => (await click(body)).sent.photographer;

test('saves the page, its title, the image and the photographer', async () => {
  const r = await click('<a rel="author">Ana Lima</a><img src="/big.jpg" width="900" height="600">');
  assert.equal(r.saves.length, 1);
  assert.deepEqual([r.saves[0].to, r.saves[0].method, r.saves[0].headers.Authorization], [`${LEDGER}/captures/image`, 'POST', `Bearer ${TOKEN}`]);
  const { id, ...rest } = r.sent;
  assert.match(id, /^asset-\w+-\w+$/);
  assert.deepEqual(rest, {
    name: 'river', displayName: 'River', sourceName: 'River', sourceUrl: PAGE, imageSrc: 'https://photos.example/big.jpg',
    photographer: 'Ana Lima', license: 'MANUAL CHECK REQUIRED', intakeSection: ''
  });
});

test('without a token in it, none is sent', async () => {
  const r = await click('', { built: build('') });
  assert.equal(r.saves[0].headers.Authorization, undefined);
});

test('photographer: the whole name, also with a "by" in it', async () => {
  assert.equal(await credit('<p class="byline">Photo by Libby Smith</p>'), 'Libby Smith');
  assert.equal(await credit('<p class="photo-author">Photo\n by  Toby\n Jones</p>'), 'Toby Jones');
  assert.equal(await credit('<p class="byline">BY O\'Brien &amp; Zoë "Zed" Müller 写真</p>'), 'O\'Brien & Zoë "Zed" Müller 写真');
});

test('photographer: a link around a portrait has no name, so the next one is read', async () => {
  assert.equal(await credit('<a href="/@ana"><img src="/a.jpg"></a><a href="/@ana">Ana Lima</a>'), 'Ana Lima');
  assert.equal(await credit('<a rel="author"> </a><p class="byline"></p><p class="byline">by Ana Lima</p>'), 'Ana Lima');
});

test('photographer: UNKNOWN when the page names nobody', async () => {
  for (const body of ['', '<p>by Ana Lima</p>', '<p class="author">Standby Photos</p>', '<p class="byline">Rugby club</p>', '<p class="byline">by </p>']) {
    assert.equal(await credit(body), 'UNKNOWN', body);
  }
});

test('license: left to the Worker on the three stock sites, a manual check everywhere else', async () => {
  for (const url of ['https://unsplash.com/photos/x', 'https://www.pexels.com/photo/x-1/', 'https://pixabay.com/photos/x']) {
    assert.equal((await click('', { url })).sent.license, undefined, url);
  }
  for (const url of ['https://www.google.com/search?q=site:unsplash.com+OR+site:pexels.com+dam', 'https://notunsplash.com/x', 'https://unsplash.com.example/x', 'https://blog.example/pexels.com-review']) {
    assert.equal((await click('', { url })).sent.license, 'MANUAL CHECK REQUIRED', url);
  }
});

test('image: the largest, and of one image the full address before the small copy', async () => {
  const image = async (body, options) => (await click(body, options)).sent.imageSrc;
  assert.equal(await image('<img src="/s.jpg" width="9" height="9"><img src="/l.jpg" width="90" height="90"><img src="/m.jpg" width="50" height="50">'), 'https://photos.example/l.jpg');
  assert.equal(await image('<img src="/wait.gif" data-src="/real.jpg" srcset="/tiny.jpg 100w, /real.jpg 900w" width="9" height="9">'), 'https://photos.example/real.jpg');
  const cdn = '<img src="https://images.unsplash.com/photo-1?w=800" width="5" height="5">';
  const og = '<meta property="og:image" content="/og.jpg">';
  assert.equal(await image(`<img src="/l.jpg" width="90" height="90">${cdn}`, { head: og }), 'https://images.unsplash.com/photo-1?w=800');
  assert.equal(await image('<img src="/l.jpg" width="90" height="90">', { head: og }), 'https://photos.example/og.jpg');
});

test('image: a page without one is still saved, with an empty address', async () => {
  for (const body of ['', '<img>', '<img src="data:image/png;base64,AAAA">', '<svg></svg>']) {
    const r = await click(body);
    assert.equal(r.sent.imageSrc, '');
    assert.match(r.said, /^OAT image captured/);
  }
});

test('names: odd characters in the title arrive as they are', async () => {
  const name = async title => (await click('', { head: `<title>${title}</title>` })).sent;
  const odd = await name('Zoë\'s "Dam" &amp; 100% &lt;b&gt;\n 写真 \\ 🌊');
  assert.equal(odd.displayName, 'Zoë\'s "Dam" & 100% <b> 写真 \\ 🌊');
  assert.match(odd.name, /^[a-zA-Z0-9]+$/);
  assert.deepEqual([(await name('写真')).name, (await name('')).displayName], ['capturedImage', 'Captured image']);
});

test('says what the ledger saved, not what the page said', async () => {
  const r = await click('<a rel="author">al</a>', {
    url: 'https://unsplash.com/photos/x',
    answer: () => Response.json({ asset: { photographer: 'Ana Lima', license: 'Unsplash License', status: 'needs-provenance' } }, { status: 201 })
  });
  assert.match(r.said, /Photographer: Ana Lima\nLicense: Unsplash License\nStatus: needs-provenance$/);
});

test('a refused save says so, and never that it was captured', async () => {
  for (const status of [401, 403, 500]) {
    const r = await click('', { answer: () => Response.json({ error: 'no' }, { status }) });
    assert.equal(r.said, `OAT image capture failed: Ledger returned HTTP ${status}`);
  }
  const down = await click('', { answer: () => { throw new TypeError('Failed to fetch'); } });
  assert.equal(down.said, 'OAT image capture failed: Failed to fetch');
});

test('without the ledger\'s address it says to set it, and sends nothing', async () => {
  const built = execFileSync(process.execPath, [path.join(__dirname, 'build-bookmarklet.js')], { encoding: 'utf8' }).trim();
  const r = await click('', { built });
  assert.match(r.said, /Set LEDGER_API_URL/);
  assert.equal(r.saves.length, 0);
});

test('section: from the helper on this computer, and empty when that is another program', async () => {
  const section = async answer => (await click('', { section: answer })).sent.intakeSection;
  assert.equal(await section(() => new Response(' water-series/part-09\n')), 'water-series/part-09');
  assert.equal(await section(() => new Response('<h1>Not found</h1>', { status: 404 })), '');
});

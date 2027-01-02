'use strict';

// Page types: Home, Series, Article, Not found; image copying; series file.
// All fixtures are made up. Images are served by a local HTTP server.

const assert = require('assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { WORD_PANEL_PAGES, writeSite, copyStatic, SCRIPT_EXCEPTIONS, BOOKMARKLET_PAGES } = require('../lib/writeSite');
const { loadCornerstone } = require('../lib/cornerstone');
const { readSeries } = require('../lib/series');
const { GateError } = require('../lib/gate');
const { firstParagraph } = require('../lib/render');

const PNG = Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8ffff3f0005fe02fea7d6a4ab0000000049454e44ae426082', 'hex');
const tmpRoots = [];

// The Word panel's files aren't the site's own pages: they are copied as they are, and have a test of their own.
const inWordPanel = (rel) => rel.split(path.sep).join('/').startsWith('draftsman/word-panel/');

function tmpDir(prefix) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  tmpRoots.push(dir);
  return dir;
}

function startImageServer() {
  const hits = [];
  let busy = 0;
  const server = http.createServer((req, res) => {
    hits.push(req.url);
    if (req.url.startsWith('/down') || (req.url.startsWith('/busy') && busy++ < 2)) {
      res.writeHead(503);
      res.end('Service Unavailable');
      return;
    }
    if (req.url.startsWith('/missing')) {
      res.writeHead(404);
      res.end();
      return;
    }
    res.writeHead(200, { 'content-type': 'image/png' });
    // /phone... is a different file, so its copy gets its own name.
    res.end(req.url.startsWith('/phone') ? Buffer.concat([PNG, Buffer.from([0])]) : PNG);
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      resolve({ base: `http://127.0.0.1:${server.address().port}`, hits, close: () => server.close() });
    });
  });
}

function art(series, slug, extra = {}) {
  return {
    series,
    slug,
    title: `Title ${slug}`,
    published: '2025-11-12',
    type: 'substack-article',
    part: null,
    description: null,
    substackUrl: null,
    linkedinUrl: null,
    body: `# Title ${slug}\n\nThis is the opening paragraph of ${slug}, long enough to be a description.`,
    tag: `pub/${series}/${slug}/2025-11-12`,
    commit: 'abc',
    sourcePath: `${slug}.md`,
    ...extra
  };
}

const SERIES = new Map([
  ['vectors', { id: 'vectors', name: 'Vectors', description: 'Single articles.', order: 1000 }],
  ['water', { id: 'water', name: 'Water Resilience', description: 'Water engineering.', order: 1 }],
  ['cng', { id: 'cng', name: 'CNG', description: 'Natural gas vehicles.', order: 2 }],
  ['planned', { id: 'planned', name: 'CANARY_PLANNED_SERIES', description: 'x', order: 3 }]
]);

// A page as written, minus its Content-Security-Policy line (checked on its
// own below), so the other tests can compare pages as before.
const CSP_LINE = /<meta http-equiv="Content-Security-Policy" content="[^"]*">\n/;
function read(out, rel) {
  return fs.readFileSync(path.join(out, rel), 'utf8').replace(CSP_LINE, '');
}
function readWithPolicy(out, rel) {
  return fs.readFileSync(path.join(out, rel), 'utf8');
}
function policyOf(html) {
  const m = /<meta http-equiv="Content-Security-Policy" content="([^"]*)">/.exec(html);
  return m ? m[1].replace(/&#39;/g, "'") : null;
}

// The home page's cornerstone swap is an approved script (lib/cornerstone.js); checks for other JavaScript skip it.
const noCornerstone = (html) => html.replace(/<script data-oat="cornerstone">[\s\S]*?<\/script>/, '');

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

test('builds home, series, article and not-found pages with no JavaScript when no counter is set', async () => {
  const img = await startImageServer();
  try {
    const articles = [
      art('water', 'part-02', { part: '02', published: '2025-11-18', substackUrl: 'https://owencorpening.substack.com/p/part-two' }),
      art('water', 'part-01', {
        part: '01',
        substackUrl: 'https://owencorpening.substack.com/p/part-one',
        body: `# Part one\n\nOpening paragraph of part one, which is long enough to describe it.\n\n![chart](${img.base}/chart.png)\n\n<img src="${img.base}/chart.png" width="400" alt="same chart again">\n\nNext: [part two](https://owencorpening.substack.com/p/part-two?r=1gha0n). See the [guide](https://owencorpening.substack.com/p/series-guide?r=1gha0n). Source: [WHO](https://www.who.int/report?r=keep).`
      }),
      art('water', 'manifesto', { part: 'manifesto', published: '2026-05-14' }),
      art('vectors', 'essay', { linkedinUrl: 'https://www.linkedin.com/posts/x', body: '<img src="' + img.base + '/chart.png">\n\n# Title essay\n\nEssay opening paragraph that is long enough to stand as a description.' })
    ];
    const out = path.join(tmpDir('oat-pages-'), 'site');
    await writeSite(articles, out, { series: SERIES, baseUrl: 'https://owencorpening.github.io/oat-web' });

    const files = [];
    (function walk(d) {
      for (const e of fs.readdirSync(d, { withFileTypes: true })) {
        const f = path.join(d, e.name);
        if (e.isDirectory()) walk(f); else if (!inWordPanel(path.relative(out, f))) files.push(path.relative(out, f));
      }
    })(out);
    const htmlFiles = files.filter((f) => f.endsWith('.html')).sort();
    assert.deepStrictEqual(htmlFiles, ['404.html', 'about/index.html', 'index.html', 'products/index.html', 'standalone/essay/index.html', 'standalone/index.html', 'tools/cheatsheets/index.html', 'tools/citation-capture/index.html', 'tools/creditline/feedback/index.html', 'tools/creditline/goodbye/index.html', 'tools/creditline/index.html', 'tools/cutrate/app/index.html', 'tools/cutrate/index.html', 'tools/draftsman/accessibility-pack/index.html', 'tools/draftsman/index.html', 'tools/draftsman/privacy/index.html', 'tools/fallacy-detector/index.html', 'tools/index.html', 'tools/oat-stats/index.html', 'tools/oat-stats/privacy/index.html', 'tools/offprint/index.html', 'tools/riffkit/index.html', 'tools/search-grid/feedback/index.html', 'tools/search-grid/goodbye/index.html', 'tools/search-grid/index.html', 'tools/search-grid/privacy/index.html', 'tools/sectionmark/index.html', 'tools/skillsinator/index.html', 'vectors/essay/index.html', 'vectors/index.html', 'w1/index.html', 'w2/index.html', 'water/index.html', 'water/manifesto/index.html', 'water/part-01/index.html', 'water/part-02/index.html', 'writing/index.html', 'writing/vectors/essay/index.html', 'writing/vectors/index.html', 'writing/water/index.html', 'writing/water/manifesto/index.html', 'writing/water/part-01/index.html', 'writing/water/part-02/index.html']);
    assert.strictEqual(files.filter((f) => f.startsWith('assets/')).length, 1, 'one image, copied once');
    assert.strictEqual(img.hits.length, 1, 'image downloaded once');
    assert.deepStrictEqual(files.filter((f) => f.startsWith('brand/cornerstone/')).sort(),
      loadCornerstone().files.map((f) => `brand/cornerstone/${f}`).sort(), 'every cornerstone variant copied, seasons.json not');
    assert.deepStrictEqual(files.filter((f) => f.startsWith('brand/') && !f.startsWith('brand/cornerstone/')).sort(),
      ['brand/apple-touch-icon.png', 'brand/cheatsheets-icon.png', 'brand/cheatsheets-og.png', 'brand/citation-capture-og.png', 'brand/creditline-icon.png', 'brand/creditline-og.png', 'brand/cutrate-icon.png', 'brand/cutrate-og.png', 'brand/draftsman-icon.png', 'brand/fallacy-detector-icon.png', 'brand/fallacy-detector-og.png', 'brand/favicon-32.png', 'brand/oat-mark.png', 'brand/offprint-og.png', 'brand/og-default.png', 'brand/product-row-dark.png', 'brand/product-row-light.png', 'brand/riffkit-icon.png', 'brand/riffkit-og.png', 'brand/search-grid-icon.png', 'brand/search-grid-og.png', 'brand/skillsinator-icon.png', 'brand/skillsinator-og.png'],
      'brand files copied from the repo, not downloaded');

    // Carousel short links: /wN/ forwards to water Part N with the campaign tag, no counter, not in the sitemap.
    for (const [w, slug, title] of [['w1', 'part-01', 'Title part-01'], ['w2', 'part-02', 'Title part-02']]) {
      const fwd = read(out, `${w}/index.html`);
      const target = `../writing/water/${slug}/?utm_campaign=linkedin-carousel`;
      assert.ok(!/<script/i.test(fwd), `${w} has no script`);
      assert.ok(fwd.includes(`<meta http-equiv="refresh" content="0; url=${target}">`), `${w} has a meta refresh fallback`);
      assert.ok(fwd.includes('<meta name="robots" content="noindex">'), `${w} is noindex`);
      assert.ok(fwd.includes(`<a href="${target}">Continue to ${title}</a>`), `${w} has a plain Continue link`);
      assert.ok(!/goatcounter/i.test(fwd), `${w} has no counter`);
      assert.ok(!/'sha256-/.test(readWithPolicy(out, `${w}/index.html`)), `${w} policy allows no inline script`);
    }
    assert.ok(!files.some((f) => /^w\d+\/./.test(f) && !f.endsWith('index.html')), 'short links are single pages');
    for (const f of files.filter((x) => x.endsWith('.html') && !SCRIPT_EXCEPTIONS.has(x))) {
      const html = noCornerstone(read(out, f));
      assert.ok(!/<script(?! type="application\/ld\+json")|<iframe|\son[a-z]+=/i.test(html), `${f} has no JavaScript (no GoatCounter code in this build)`);
      assert.ok(!html.includes('127.0.0.1'), `${f} loads nothing from outside`);
      assert.ok(!html.includes('CANARY_'), `${f} shows nothing from an empty series`);
    }

    const home = read(out, 'index.html');

    // Search Grid extension pages: the Chrome Web Store links to these fixed URLs.
    const grid = read(out, 'tools/search-grid/index.html');
    assert.ok(grid.includes('<a class="cta" href="https://chromewebstore.google.com/detail/search-grid-recency-filte/ljghjhddjnnnjmaakpimcbidjckddgdf">Add to Chrome</a>'), 'support page has the Add to Chrome store button');
    assert.ok(!grid.includes('coming soon'), 'no stale coming-soon wording');
    assert.ok(grid.includes('href="privacy/"'), 'support page links its privacy policy');
    assert.ok(grid.includes('<link rel="stylesheet" href="../../style.css'), 'support page finds the stylesheet');
    const privacy = read(out, 'tools/search-grid/privacy/index.html');
    assert.ok(privacy.includes('collects no personal information'));
    assert.ok(privacy.includes('The list of channels you hid') && !privacy.includes('two settings'), 'privacy page covers what 1.4.0 stores');
    assert.ok(privacy.includes('red bar') && privacy.includes('Hide watched videos starts with the first version after 1.4.0'), 'privacy page covers Hide watched videos and says when it starts');
    assert.ok(['Microsoft Edge', 'Google account in Chrome', 'Firefox'].every((b) => privacy.includes(b)) && !/Chrome's own|Chrome sync/.test(privacy), 'privacy page fits every browser, not only Chrome');
    assert.ok(['Spanish', 'Newest first', 'Hide channel'].every((t) => grid.includes(t)) && !grid.includes('when YouTube is set to English'), 'support page describes 1.4.0');
    assert.ok(privacy.includes('<link rel="canonical" href="https://owencorpening.github.io/oat-web/tools/search-grid/privacy/">'));
    assert.ok(read(out, 'about/index.html').includes('href="../tools/search-grid/"'), 'About links the extension page');

    // OAT stats OAuth app pages: Google's consent-screen Branding links to these fixed URLs.
    const stats = read(out, 'tools/oat-stats/index.html');
    assert.ok(stats.includes('<h1>OAT stats</h1>') && stats.includes('href="privacy/"'), 'app home page links its privacy policy');
    assert.ok(stats.includes('<link rel="canonical" href="https://owencorpening.github.io/oat-web/tools/oat-stats/">'));
    const statsPrivacy = read(out, 'tools/oat-stats/privacy/index.html');
    assert.ok(statsPrivacy.includes('chromewebstore.readonly') && statsPrivacy.includes('Limited Use requirements'), 'names the scope and the Limited Use statement');
    assert.ok(!read(out, 'tools/index.html').includes('oat-stats'), 'not listed as a free tool');
    // Draftsman OAuth client pages: Google's brand verification needs these fixed URLs.
    const dm = read(out, 'tools/draftsman/index.html');
    assert.ok(dm.includes('<h1>Draftsman</h1>') && dm.includes('href="privacy/"'), 'home page links its privacy policy');
    assert.ok(dm.includes('<link rel="canonical" href="https://owencorpening.github.io/oat-web/tools/draftsman/">'));
    const dmPrivacy = read(out, 'tools/draftsman/privacy/index.html');
    assert.ok(dmPrivacy.includes('auth/drive.file') && dmPrivacy.includes('Limited Use requirements'), 'names the scope and the Limited Use statement');
    // Listed as a free tool since it became an endorsed OAT tool (2026-12-20), linking its own page.
    assert.ok(read(out, 'tools/index.html').includes('<a href="../tools/draftsman/">Draftsman</a>'), 'listed as a free tool, linking its page');
    const writing = read(out, 'writing/index.html');
    assert.ok(writing.indexOf('Water Resilience') < writing.indexOf('Vectors'), 'series in order, vectors last');
    assert.ok(writing.includes('href="water/"') && writing.includes('href="vectors/"'));
    assert.ok(!writing.includes('href="standalone/"'), 'old series id is not listed');

    const moved = read(out, 'standalone/essay/index.html');
    assert.ok(moved.includes('<meta http-equiv="refresh" content="0; url=../../writing/vectors/essay/">'), 'old article URL redirects');
    assert.ok(moved.includes('<link rel="canonical" href="https://owencorpening.github.io/oat-web/writing/vectors/essay/">'));
    assert.ok(read(out, 'standalone/index.html').includes('url=../writing/vectors/'), 'old series URL redirects');
    assert.ok(read(out, 'water/part-01/index.html').includes('url=../../writing/water/part-01/'), 'pre-/writing/ article URL redirects');
    assert.ok(read(out, 'water/index.html').includes('url=../writing/water/'), 'pre-/writing/ series URL redirects');
    assert.ok(!writing.includes('CNG') && !home.includes('CNG'), 'a series with no published article is hidden');
    assert.ok(home.includes('<link rel="canonical" href="https://owencorpening.github.io/oat-web/">'));
    assert.ok(home.includes('<figure class="hero" id="cornerstone"><img src="brand/cornerstone/day.jpg" alt="OAT carved in a granite cornerstone" width="1200" height="800"></figure>'), 'day cornerstone in the HTML, for JavaScript off');
    assert.ok(home.includes('<script data-oat="cornerstone">'), 'the swap script follows it');
    assert.ok(/script-src [^;]*'sha256-/.test(readWithPolicy(out, 'index.html')), 'the home policy allows the swap by hash');
    assert.ok(!/style-src [^;]*'unsafe-inline'/.test(readWithPolicy(out, 'index.html')), 'the swap sets no inline styles, so the home policy allows none');
    assert.ok(home.includes('<h1 class="visually-hidden">'), 'home keeps its h1 for screen readers');
    assert.strictEqual(home.split('<body>')[1].split('Where reasoning meets the real world.').length - 1, 1, 'tagline shown once on the home page');
    assert.ok(home.includes('<p class="tagline"><span>Where reasoning meets the real world.</span></p>'), 'tagline under the hero, wrapped for its CSS-only animation');

    const series = read(out, 'writing/water/index.html');
    const order = ['part-01/', 'part-02/', 'manifesto/'].map((s) => series.indexOf(`href="${s}"`));
    assert.ok(order[0] < order[1] && order[1] < order[2], 'numbered parts first, then the rest');

    const p1 = read(out, 'writing/water/part-01/index.html');
    assert.ok(p1.includes('Opening paragraph of part one'), 'article text is in the HTML');
    assert.ok(!p1.includes('<h1>Part one</h1>'), 'leading title line is not repeated');
    assert.ok(/<img [^>]*src="\.\.\/\.\.\/\.\.\/assets\/[0-9a-f]{16}\.png"/.test(p1), 'image points at the copy');
    assert.ok(p1.includes('href="../../water/part-02/"'), 'link to a published article goes to its site page');
    assert.ok(p1.includes('href="https://www.who.int/report?r=keep"'), 'non-Substack links untouched');
    assert.ok(p1.includes('<a href="../">Water Resilience</a>') && p1.includes('Part 1'));
    assert.ok(p1.includes('<a class="next" href="../part-02/"><small>Next →</small>'), 'next button');
    assert.ok(!p1.includes('class="prev"'), 'no previous button on the first part');
    assert.ok(/<p class="meta">.*<\/p>\n<nav class="pager-top"[^>]*><a class="next" href="\.\.\/part-02\/"/.test(p1), 'short first part still gets the top Next button');
    const p2page = read(out, 'writing/water/part-02/index.html');
    assert.ok(p2page.includes('<a class="prev" href="../part-01/"><small>← Previous</small>'), 'previous button');
    assert.ok(/<p class="meta">.*<\/p>\n<nav class="pager-top"[^>]*><a class="prev" href="\.\.\/part-01\/" title="[^"]*">← Previous<\/a><a class="next" href="\.\.\/manifesto\/"/.test(p2page), 'compact buttons under the date line');
    assert.ok(p1.includes('<a href="../">guide</a>') && !p1.includes('series-guide'), 'series-guide link goes to the series page');
    assert.ok(p1.includes('Also on <a href="https://owencorpening.substack.com/p/part-one">Substack</a>'));
    assert.ok(p1.includes('<link rel="canonical" href="https://owencorpening.github.io/oat-web/writing/water/part-01/">'));
    assert.ok(/<link rel="stylesheet" href="\.\.\/\.\.\/\.\.\/style\.css\?v=[0-9a-f]{10}">/.test(p1), 'stylesheet link carries a version');
    assert.ok(p1.includes('<img src="../../../brand/oat-mark.png" alt="OAT"'), 'header logo on article pages');
    assert.ok(p1.includes('<link rel="icon" type="image/png" sizes="32x32" href="../../../brand/favicon-32.png">'));
    assert.ok(p1.includes('Owen Corpening · Austin, Texas') && !p1.includes('Corpening, PE'), 'sign-off in footer');
    assert.strictEqual(p1.split('<body>')[1].split('Where reasoning meets the real world.').length - 1, 1, 'tagline in the article footer');
    assert.ok(!p1.includes('brand/cornerstone'), 'hero only on the home page');

    const essay = read(out, 'writing/vectors/essay/index.html');
    assert.ok(essay.includes('<a href="../">Vectors</a>') && essay.includes('LinkedIn'));
    assert.strictEqual(essay.split('<h1>Title essay</h1>').length - 1, 1, 'title heading after a hero image is not repeated');

    const nf = read(out, '404.html');
    assert.ok(/href="\/oat-web\/style\.css\?v=[0-9a-f]{10}"/.test(nf) && nf.includes('href="/oat-web/"'));
    assert.ok(nf.includes('src="/oat-web/brand/oat-mark.png"'), '404 logo uses an absolute path');
    assert.ok(!nf.includes('part-01') && !nf.includes('rel="canonical"'), '404 lists nothing');
    assert.ok(!files.includes('CNAME'), 'no CNAME file on a github.io address');
    assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owencorpening.github.io/oat-web/writing/water/part-01/</loc>'), 'sitemap under the project path');
    assert.ok(!files.includes('robots.txt'), 'no robots.txt when the site is not at the host root');
  } finally {
    img.close();
  }
});

test('comments: on article pages only, after the newsletter box, with the Worker and Turnstile in the policy', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  const comments = { api: 'https://oat-comments.example.workers.dev', sitekey: '1x00000000000000000000AA' };
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat', comments });
  const page = read(out, 'writing/water/part-01/index.html');
  const sec = page.indexOf('<section class="comments" id="comments"');
  assert.ok(sec > page.indexOf('<section class="signup"'), 'after the newsletter box');
  assert.ok(page.includes('data-slug="writing/water/part-01"') && page.includes(`data-api="${comments.api}"`) && page.includes(`data-sitekey="${comments.sitekey}"`));
  assert.ok(page.includes('<h2 id="comments-h">Comments</h2>'));
  assert.ok(/<form class="comments-form" hidden/.test(page), 'the form waits for the script');
  assert.ok(/<script src="\.\.\/\.\.\/\.\.\/comments\.js\?v=[0-9a-f]{10}" defer><\/script>/.test(page));
  assert.ok(!page.includes('challenges.cloudflare.com/turnstile'), 'Turnstile is loaded by comments.js only when the form is used');
  const csp = policyOf(readWithPolicy(out, 'writing/water/part-01/index.html'));
  assert.ok(/connect-src [^;]*https:\/\/oat-comments\.example\.workers\.dev/.test(csp), csp);
  assert.ok(/script-src [^;]*https:\/\/challenges\.cloudflare\.com/.test(csp), csp);
  assert.ok(/frame-src https:\/\/challenges\.cloudflare\.com/.test(csp), csp);
  assert.ok(fs.existsSync(path.join(out, 'comments.js')));
  for (const f of ['index.html', 'writing/water/index.html', 'about/index.html', 'tools/index.html', '404.html']) {
    const html = read(out, f);
    assert.ok(!html.includes('id="comments"') && !html.includes('comments.js') && !html.includes('challenges.cloudflare.com'), `${f}: no comments`);
  }
  // The script never puts comment text into the page as HTML.
  const js = fs.readFileSync(path.join(out, 'comments.js'), 'utf8');
  assert.ok(!/innerHTML|insertAdjacentHTML|outerHTML|document\.write/.test(js));
  assert.ok(js.includes('Thanks, your comment will appear once Owen approves it.'));
  // Off unless both are set; a bad address or key fails the build.
  const off = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], off, { series: SERIES, comments: { api: comments.api, sitekey: '' } });
  assert.ok(!read(off, 'writing/water/part-01/index.html').includes('id="comments"'));
  assert.ok(!fs.existsSync(path.join(off, 'comments.js')));
  await assert.rejects(() => writeSite([], path.join(tmpDir('oat-pages-'), 'site'), { series: SERIES, comments: { api: 'http://x.example', sitekey: comments.sitekey } }), /bad comments Worker address/);
  await assert.rejects(() => writeSite([], path.join(tmpDir('oat-pages-'), 'site'), { series: SERIES, comments: { api: comments.api, sitekey: '"><script>' } }), /bad Turnstile site key/);
});

test('life stories page: beside the Family series, linked from it, with a private note box and no phone or email', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  const comments = { api: 'https://oat-comments.example.workers.dev', sitekey: '1x00000000000000000000AA' };
  const withFamily = new Map([...SERIES, ['family', { id: 'family', name: 'Family', description: 'Family history.', order: 4 }]]);
  await writeSite([art('family', 'christmas-final', { title: 'The Christmas Final' }), art('water', 'part-01', { part: '01' })], out, { series: withFamily, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat', comments });
  const rel = 'writing/family/life-stories/index.html';
  const html = read(out, rel);
  assert.ok(html.includes('<link rel="canonical" href="https://owensappliedthinking.com/writing/family/life-stories/">'));
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/writing/family/life-stories/</loc>'));
  assert.ok(read(out, 'writing/family/index.html').includes('<a href="life-stories/">Here\'s how it works</a>'), 'the Family series page links to it');
  assert.ok(!read(out, 'writing/water/index.html').includes('life-stories'), 'other series pages do not');
  assert.ok(html.includes('<a href="../christmas-final/">The Christmas Final</a>') && html.includes('<a href="../">Family series</a>'), 'links to the published stories');
  assert.ok(html.includes('$250') && html.includes('$700 to $1,200') && html.includes('$1,100 to $1,600'));
  assert.ok(/<p class="sig-line">Owen Corpening, Buda, Texas<\/p>\n<\/main>/.test(html), 'ends "Owen Corpening, Buda, Texas"');
  const text = html.replace(/<[^>]+>/g, ' ');
  assert.ok(!/mailto:|tel:|@|\(\d{3}\)|\d{3}[-. ]\d{3}[-. ]\d{4}/.test(text), 'no phone number or email address');
  assert.ok(!/gift/i.test(text), 'no gift certificates');
  // The note box: the comments form in note mode, with no list of comments.
  assert.ok(html.includes('data-mode="note"') && html.includes('data-slug="writing/family/life-stories"'));
  assert.ok(!html.includes('comments-list'), 'notes are never listed');
  assert.ok(/<input id="comments-email" name="email" type="email" maxlength="254" autocomplete="email" required>/.test(html));
  assert.ok(/<script src="\.\.\/\.\.\/\.\.\/comments\.js\?v=[0-9a-f]{10}" defer><\/script>/.test(html));
  const csp = policyOf(readWithPolicy(out, rel));
  assert.ok(/connect-src [^;]*https:\/\/oat-comments\.example\.workers\.dev/.test(csp), csp);
  const js = fs.readFileSync(path.join(out, 'comments.js'), 'utf8');
  assert.ok(js.includes('if (list) {') && js.includes('Your note came to me alone'));
  // Without comments switched on: no script, and the page says the box is off.
  const off = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('family', 'christmas-final')], off, { series: withFamily });
  const plain = read(off, rel);
  assert.ok(!plain.includes('<script') && plain.includes('The note box isn'));
  // No family series in the series file: no page. An article can't take its address.
  const none = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], none, { series: SERIES });
  assert.ok(!fs.existsSync(path.join(none, 'writing/family')));
  await assert.rejects(() => writeSite([art('family', 'life-stories')], path.join(tmpDir('oat-pages-'), 'site'), { series: withFamily }), /life stories page's address/);
});

test('a custom domain writes CNAME and serves from the root', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  assert.strictEqual(read(out, 'CNAME'), 'owensappliedthinking.com\n');
  assert.ok(read(out, 'index.html').includes('<link rel="canonical" href="https://owensappliedthinking.com/">'));
  assert.ok(read(out, 'writing/water/part-01/index.html').includes('<link rel="canonical" href="https://owensappliedthinking.com/writing/water/part-01/">'));
  const nf = read(out, '404.html');
  assert.ok(nf.includes('href="/"') && nf.includes('src="/brand/oat-mark.png"'), '404 uses root paths');
});

test('sitemap.xml lists every page at its canonical address, and no Moved page or 404', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' }), art('vectors', 'essay')], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const sitemap = read(out, 'sitemap.xml');
  assert.ok(sitemap.startsWith('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'));
  const locs = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);
  assert.strictEqual(new Set(locs).size, locs.length, 'no duplicates');

  // Every HTML file is either listed (its canonical, once) or a Moved page or the 404.
  const html = [];
  (function walk(dir) {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.name.endsWith('.html') && !inWordPanel(path.relative(out, p))) html.push(path.relative(out, p).split(path.sep).join('/'));
    }
  })(out);
  const expected = [];
  for (const rel of html) {
    const text = read(out, rel);
    if (rel === 'tools/cutrate/app/index.html') { // copied as it is; its product page is listed
      assert.ok(!sitemap.includes('tools/cutrate/app/'), `${rel} is not in the sitemap`);
      continue;
    }
    if (rel === '404.html' || text.includes('http-equiv="refresh"')) {
      const url = `https://owensappliedthinking.com/${rel.replace(/index\.html$/, '')}`;
      assert.ok(!locs.includes(url), `${rel} (Moved or 404) is not in the sitemap`);
      continue;
    }
    if (/^tools\/[a-z-]+\/goodbye\/index\.html$/.test(rel)) { // no canonical link, so its ?reason= is counted
      assert.ok(text.includes('<meta name="robots" content="noindex">') && !text.includes('rel="canonical"'), rel);
      assert.ok(!sitemap.includes('/goodbye/'), `${rel} is not in the sitemap`);
      continue;
    }
    const canon = /<link rel="canonical" href="([^"]+)">/.exec(text)[1];
    assert.strictEqual(canon, `https://owensappliedthinking.com/${rel.replace(/index\.html$/, '')}`, `${rel} canonical is its own address`);
    expected.push(canon);
  }
  assert.deepStrictEqual([...locs].sort(), expected.sort(), 'sitemap = the pages with a canonical');
  assert.ok(locs.includes('https://owensappliedthinking.com/writing/water/part-01/'));
  assert.ok(!locs.includes('https://owensappliedthinking.com/water/part-01/'), 'old address stays out');
  for (const u of locs) assert.ok(/^https:\/\/owensappliedthinking\.com\/(.*\/)?$/.test(u), `${u}: https, no www, trailing slash`);

  assert.strictEqual(read(out, 'robots.txt'), 'User-agent: *\nAllow: /\n\nSitemap: https://owensappliedthinking.com/sitemap.xml\n');
});

test('feedback and goodbye pages: free ways to write, and reasons GoatCounter counts one by one', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const settings = (html) => JSON.parse(html.match(/data-goatcounter-settings="([^"]*)"/)[1].replace(/&quot;/g, '"').replace(/&amp;/g, '&'));
  for (const [id, repo] of [['search-grid', 'oat-searchgrid'], ['creditline', 'oat-creditline']]) {
    const feedback = read(out, `tools/${id}/feedback/index.html`);
    assert.ok(feedback.includes(`href="https://github.com/owencorpening/${repo}/issues/new"`) && feedback.includes('linkedin.com/in/owencorpening/'), `${id}: GitHub and LinkedIn`);
    assert.strictEqual(settings(feedback).path, `/tools/${id}/feedback/`);
    const goodbye = read(out, `tools/${id}/goodbye/index.html`);
    assert.ok(goodbye.includes('<h1>Sorry to see you go</h1>'));
    assert.deepStrictEqual([...goodbye.matchAll(/<li><a href="\?reason=([a-z]+)#thanks"/g)].map((m) => m[1]), ['broken', 'expected', 'slow', 'done', 'other']);
    // count.js sends the visitor's own address, ?reason= included, only without a set path and a canonical link.
    assert.ok(!('path' in settings(goodbye)) && !goodbye.includes('rel="canonical"'), `${id}: the reason is counted`);
    assert.ok(goodbye.includes('data-goatcounter="https://oat.goatcounter.com/count"'));
    assert.ok(!/<form|<input|mailto:/.test(goodbye) && !/<form|mailto:/.test(feedback.split('<footer>')[0]), `${id}: no form of their own and no email address`);
  }
  for (const id of ['search-grid', 'creditline']) assert.ok(read(out, `tools/${id}/feedback/index.html`).includes('<a href="../">'), `${id}: feedback leads back to the tool's page`);
  assert.ok(read(out, 'tools/search-grid/privacy/index.html').includes('When you remove it'), 'the privacy page says what opens');
});

test('a GoatCounter code adds count.js, with a no-JavaScript image fallback, to each page', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const home = read(out, 'index.html');
  assert.ok(home.includes(`<noscript><img class="count" src="https://oat.goatcounter.com/count?p=/&amp;t=Owen's%20Applied%20Thinking" alt="" width="1" height="1"></noscript>`), home.match(/<noscript>.*<\/noscript>/));
  const script = home.match(/<script [^>]*><\/script>/);
  assert.ok(script, 'home page has the counter script');
  assert.ok(script[0].includes('data-goatcounter="https://oat.goatcounter.com/count"'), script[0]);
  assert.ok(script[0].includes('src="https://gc.zgo.at/count.v4.js"') && /integrity="sha384-[A-Za-z0-9+/=]+"/.test(script[0]) && script[0].includes('crossorigin="anonymous"'), 'pinned script with SRI');
  // Same path and short title as the image, so GoatCounter's page list stays the same.
  const settings = (html) => JSON.parse(html.match(/data-goatcounter-settings="([^"]*)"/)[1].replace(/&quot;/g, '"').replace(/&amp;/g, '&'));
  assert.deepStrictEqual(settings(home), { path: '/', title: "Owen's Applied Thinking" });
  assert.deepStrictEqual(settings(read(out, 'about/index.html')), { path: '/about/', title: 'About' });
  assert.strictEqual(settings(read(out, 'writing/water/part-01/index.html')).path, '/writing/water/part-01/');
  assert.ok(read(out, 'about/index.html').includes('&amp;t=About"'), 'fallback image title sent without the site name');
  assert.ok(!read(out, '404.html').includes('goatcounter'), 'not-found pages are not counted');
  for (const f of ['index.html', 'writing/water/part-01/index.html']) {
    const html = noCornerstone(read(out, f));
    assert.strictEqual((html.match(/<script(?! type="application\/ld\+json")/gi) || []).length, 1, `${f}: the counter is the only script (article data aside, which never runs)`);
    assert.ok(!/<img class="count"/.test(html.replace(/<noscript>[\s\S]*?<\/noscript>/g, '')), `${f}: image only inside <noscript>, so no double count`);
  }
  const plain = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], plain, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  assert.ok(!read(plain, 'index.html').includes('goatcounter'), 'no code, no counter');
  assert.ok(!/<script/i.test(noCornerstone(read(plain, 'index.html'))), 'no code, no JavaScript but the cornerstone swap');
  await assert.rejects(() => writeSite([], path.join(tmpDir('oat-pages-'), 'site'), { series: SERIES, goatcounter: 'evil.com/x?' }), /bad GoatCounter code/);
});

test('offprint is copied through unchanged, plus a canonical link, link-preview tags, the counter and a Free tools entry', async () => {
  const src = path.join(__dirname, '..', 'static', 'tools', 'offprint');
  const original = fs.readFileSync(path.join(src, 'index.html'), 'utf8');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });

  // Every file but index.html byte for byte.
  for (const f of ['data.json', 'favicon.ico', 'favicon.svg', 'apple-touch-icon.png', 'icon/offprint-icon-light.svg', 'icon/offprint-icon-dark.svg']) {
    assert.ok(fs.readFileSync(path.join(out, 'tools/offprint', f)).equals(fs.readFileSync(path.join(src, f))), `${f} copied unchanged`);
  }
  // index.html: the original with exactly three additions. Its own og:title,
  // og:description and og:type stay; the missing link-preview tags are added,
  // with offprint's own 1200x627 image.
  const page = read(out, 'tools/offprint/index.html');
  const canonical = '<link rel="canonical" href="https://owensappliedthinking.com/tools/offprint/">\n';
  const social = [
    `<meta property="og:site_name" content="Owen's Applied Thinking">`,
    '<meta property="og:url" content="https://owensappliedthinking.com/tools/offprint/">',
    '<meta property="og:image" content="https://owensappliedthinking.com/brand/offprint-og.png?v=2">',
    '<meta property="og:image:width" content="1200">',
    '<meta property="og:image:height" content="627">',
    '<meta name="twitter:card" content="summary_large_image">',
    '<meta name="twitter:image" content="https://owensappliedthinking.com/brand/offprint-og.png?v=2">',
  ].join('\n') + '\n';
  const counter = page.slice(page.indexOf('<script data-goatcounter='), page.lastIndexOf('</body>'));
  assert.strictEqual(page.replace(canonical, '').replace(social, '').replace(counter, ''), original, 'nothing else changed');
  assert.ok(page.includes(`${canonical}${social}</head>`));
  assert.strictEqual((page.match(/property="og:title"/g) || []).length, 1, "the page's own og:title, once");
  assert.ok(fs.existsSync(path.join(out, 'brand/offprint-og.png')), 'the preview image is published');
  assert.ok(/<script data-goatcounter="https:\/\/oat\.goatcounter\.com\/count" data-goatcounter-settings="[^"]*" async src="https:\/\/gc\.zgo\.at\/count\.v4\.js" integrity="sha384-[A-Za-z0-9+/=]+" crossorigin="anonymous"><\/script>\n<noscript>/.test(counter), counter);
  assert.ok(counter.includes('p=/tools/offprint/'), 'counted at its own path');
  assert.strictEqual((page.match(/gc\.zgo\.at/g) || []).length, 1, 'one counter');
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/offprint/</loc>'));

  // Listed on Free tools and About, with its own icon.
  const tools = read(out, 'tools/index.html');
  assert.ok(tools.includes('<img class="thumb" src="../tools/offprint/icon/offprint-icon-light.svg"') && tools.includes('<a href="../tools/offprint/">Offprint</a>'));
  assert.ok(read(out, 'about/index.html').includes('<a href="../tools/offprint/">Offprint</a>'));

  // Without a counter code the page is the original plus its canonical link.
  const plain = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], plain, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  assert.strictEqual(read(plain, 'tools/offprint/index.html').replace(canonical, '').replace(social, ''), original);
});

test('Fallacy Detector is copied through with its Worker set, plus the tags every page gets and a Free tools entry', async () => {
  const original = fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'fallacy-detector', 'index.html'), 'utf8');
  assert.ok(original.includes('const ANALYZE_URL="https://fallacy-detector.owencorpening.workers.dev/analyze";'), 'points at the deployed Worker');
  // Google reads a bare path in a script as a link on the site: that made /analyze a 404 in Search Console.
  assert.ok(!/[\s"'`(]\/analyze/.test(original), 'no bare /analyze path for Google to follow');
  assert.ok(!original.includes('YOUR-SUBDOMAIN'), 'no placeholder address');
  // A failed check never reads as a clean result.
  assert.ok(original.includes('unreadable_answer:"The check didn\'t finish, please try again."'));
  assert.ok(original.includes('res.unfinished?"No fallacies found in the parts that were checked."'));
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });

  // The original with only the added head tags and the counter: the page has
  // no link-preview tags of its own, so it gets them all, with its product card.
  const page = read(out, 'tools/fallacy-detector/index.html');
  const headEnd = page.indexOf('</head>');
  const added = page.slice(page.lastIndexOf('</style>\n', headEnd) + '</style>\n'.length, headEnd);
  for (const line of added.trim().split('\n')) {
    assert.ok(/^<(link rel="(canonical|icon|apple-touch-icon)"|meta (property="og:|name="twitter:))/.test(line), `only tags every page gets were added: ${line}`);
  }
  assert.ok(added.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/fallacy-detector/">'));
  assert.ok(added.includes('<meta property="og:image" content="https://owensappliedthinking.com/brand/fallacy-detector-og.png">'));
  assert.ok(added.includes('<meta property="og:image:height" content="630">'));
  const counter = page.slice(page.indexOf('<script data-goatcounter='), page.lastIndexOf('</body>'));
  assert.ok(counter.includes('p=/tools/fallacy-detector/'), 'counted at its own path');
  assert.strictEqual(page.replace(added, '').replace(counter, ''), original, 'nothing else changed');
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/fallacy-detector/</loc>'));

  // Listed on Free tools and About, with its icon.
  const tools = read(out, 'tools/index.html');
  assert.ok(tools.includes('<img class="thumb" src="../brand/fallacy-detector-icon.png"') && tools.includes('<a href="../tools/fallacy-detector/">Fallacy Detector</a>'));
  assert.ok(read(out, 'about/index.html').includes('<a href="../tools/fallacy-detector/">Fallacy Detector</a>'));
});

test('Citation Capture bookmarklet page is copied through, plus the tags every page gets, and stays off the Free tools list', async () => {
  const original = fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'sectionmark', 'index.html'), 'utf8');
  assert.ok(/<a id="cc-bookmarklet" href="javascript:[^"]+"/.test(original), 'has the bookmarklet button');
  assert.ok(!/<script/i.test(original), 'no script tag: the only JavaScript is the bookmarklet link');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });

  const page = read(out, 'tools/sectionmark/index.html');
  const headEnd = page.indexOf('</head>');
  const added = page.slice(page.lastIndexOf('</style>\n', headEnd) + '</style>\n'.length, headEnd);
  for (const line of added.trim().split('\n')) {
    assert.ok(/^<(link rel="(canonical|icon|apple-touch-icon)"|meta (property="og:|name="twitter:))/.test(line), `only tags every page gets were added: ${line}`);
  }
  assert.ok(added.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/sectionmark/">'));
  assert.ok(added.includes('<meta property="og:image" content="https://owensappliedthinking.com/brand/citation-capture-og.png">'));
  const counter = page.slice(page.indexOf('<script data-goatcounter='), page.lastIndexOf('</body>'));
  assert.ok(counter.includes('p=/tools/sectionmark/'), 'counted at its own path');
  assert.strictEqual(page.replace(added, '').replace(counter, ''), original, 'nothing else changed');
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/sectionmark/</loc>'));

  // Step 2's try-it links go only to CourtListener, the one source checked on live pages,
  // and open in a new tab so the install page stays open.
  // (The footer's Buy Me a Coffee link is the one other outside link.)
  const tryLinks = [...page.matchAll(/<a href="(https:[^"]+)"([^>]*)>/g)].filter(([, href]) => !href.startsWith('https://buymeacoffee.com/'));
  assert.strictEqual(tryLinks.length, 2);
  for (const [, href, rest] of tryLinks) {
    assert.match(href, /^https:\/\/www\.courtlistener\.com\/opinion\/\d+\/[a-z-]+\/$/);
    assert.ok(rest.includes('target="_blank" rel="noopener"'));
  }
  // The demo video: a plain <video>, nothing that plays or loads on its own.
  const video = original.match(/<video [^>]*>/);
  assert.ok(video, 'has the demo video');
  for (const a of ['controls', 'playsinline', 'preload="none"', 'poster="demo-poster.jpg"']) assert.ok(video[0].includes(a), `video has ${a}`);
  assert.ok(!/autoplay|<iframe|youtube/i.test(original), 'no autoplay, no embed');
  assert.ok(original.includes('<figcaption>One click on a case page copies the Bluebook citation.</figcaption>'));
  for (const f of ['demo.mp4', 'demo-poster.jpg']) {
    assert.ok(fs.readFileSync(path.join(out, 'tools/sectionmark', f)).equals(fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'sectionmark', f))), `${f} copied through`);
  }

  // Not listed until Owen says so.
  assert.ok(!read(out, 'tools/index.html').includes('sectionmark'), 'not on Free tools');
  assert.ok(!read(out, 'about/index.html').includes('sectionmark'), 'not on About');
});

test('Riffkit has its own page, with no script but the counter, listed on Free tools and About', async () => {
  const original = fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'riffkit', 'index.html'), 'utf8');
  assert.ok(!/<script|javascript:|\son\w+=/i.test(original), 'no JavaScript of its own');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const page = read(out, 'tools/riffkit/index.html');
  assert.strictEqual((page.match(/<script/g) || []).length, 1, 'only the counter');
  assert.ok(page.includes('p=/tools/riffkit/'), 'counted at its own path');
  assert.ok(page.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/riffkit/">'));
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/riffkit/</loc>'));
  for (const m of original.matchAll(/(?:src|href)="([^":#]+\.\w+)"/g)) {
    assert.ok(fs.existsSync(path.join(out, 'tools/riffkit', m[1])), `${m[1]} copied through`);
  }
  for (const f of ['tools/index.html', 'about/index.html']) {
    assert.ok(read(out, f).includes('<a href="../tools/riffkit/">Riffkit</a>'), `listed on ${f}`);
  }
});

test('Cutrate has its own page, with its warnings, listed on Free tools and About', async () => {
  const original = fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'cutrate', 'index.html'), 'utf8');
  assert.ok(!/<script|javascript:|\son\w+=/i.test(original), 'no JavaScript of its own');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const page = read(out, 'tools/cutrate/index.html');
  assert.strictEqual((page.match(/<script/g) || []).length, 1, 'only the counter');
  assert.ok(page.includes('p=/tools/cutrate/'), 'counted at its own path');
  assert.ok(page.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/cutrate/">'));
  for (const m of original.matchAll(/(?:src|srcset|href)="([^":#]+\.\w+)"/g)) {
    assert.ok(fs.existsSync(path.join(out, 'tools/cutrate', m[1])), `${m[1]} copied through`);
  }
  // The warnings stay, and the one about flashing lights comes before the link to the tool.
  for (const words of ['ask someone else to do this', "can't tell you that a picture is safe", 'not a medical or compliance test', 'red flashes, small flashing patches or striped patterns', "Accuracy against a hand count of cuts hasn't been measured yet.", "isn't recorded, saved or sent", 'Where reasoning meets the real world.']) {
    assert.ok(original.includes(words), words);
  }
  assert.ok(original.indexOf('If flashing lights can affect you') < original.indexOf('<a class="main" href="app/">Open Cutrate</a>'));
  const sitemap = read(out, 'sitemap.xml');
  assert.ok(sitemap.includes('<loc>https://owensappliedthinking.com/tools/cutrate/</loc>') && !sitemap.includes('cutrate/app'));
  for (const f of ['tools/index.html', 'about/index.html']) {
    assert.ok(read(out, f).includes('<a href="../tools/cutrate/">Cutrate</a>'), `listed on ${f}`);
  }
  assert.ok(read(out, 'tools/index.html').includes('src="../brand/cutrate-icon.png"'));
});

test('Skillsinator has its own page, listed on Free tools and About, and its article links to it', async () => {
  const original = fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'skillsinator', 'index.html'), 'utf8');
  assert.ok(!/<script|javascript:|\son\w+=/i.test(original), 'no JavaScript of its own');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  const series = new Map([...SERIES, ['vectors', { id: 'vectors', name: 'Vectors', description: 'Single pieces.', order: 9 }]]);
  await writeSite([art('water', 'part-01', { part: '01' }), art('vectors', 'skillsinator-in-a-day')], out, { series, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const page = read(out, 'tools/skillsinator/index.html');
  assert.strictEqual((page.match(/<script/g) || []).length, 1, 'only the counter');
  assert.ok(page.includes('p=/tools/skillsinator/'), 'counted at its own path');
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/skillsinator/</loc>'));
  for (const m of original.matchAll(/(?:src|srcset|href)="([^":#]+\.\w+)"/g)) {
    assert.ok(fs.existsSync(path.join(out, 'tools/skillsinator', m[1])), `${m[1]} copied through`);
  }
  for (const f of ['tools/index.html', 'about/index.html']) {
    assert.ok(read(out, f).includes('<a href="../tools/skillsinator/">Skillsinator</a>'), `listed on ${f}`);
  }
  // The page and its article link to each other; other articles carry no tool line.
  const article = 'writing/vectors/skillsinator-in-a-day/';
  assert.ok(original.includes(`href="../../${article}"`) && fs.existsSync(path.join(out, article, 'index.html')));
  assert.ok(read(out, `${article}index.html`).includes('<p class="also">The tool: <a href="../../../tools/skillsinator/">Skillsinator</a>, free.</p>'));
  assert.ok(!read(out, 'writing/water/part-01/index.html').includes('The tool:'));
});

test('CreditLine has its own page, which keeps its versions apart, listed on Free tools and About', async () => {
  const original = fs.readFileSync(path.join(__dirname, '..', 'static', 'tools', 'creditline', 'index.html'), 'utf8');
  assert.ok(!/<script|javascript:|\son\w+=/i.test(original), 'no JavaScript of its own');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const page = read(out, 'tools/creditline/index.html');
  assert.strictEqual((page.match(/<script/g) || []).length, 1, 'only the counter');
  assert.ok(page.includes('p=/tools/creditline/'), 'counted at its own path');
  assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/creditline/</loc>'));
  for (const m of original.matchAll(/(?:src|srcset|href)="([^":#]+\.\w+)"/g)) {
    assert.ok(fs.existsSync(path.join(out, 'tools/creditline', m[1])), `${m[1]} copied through`);
  }
  for (const f of ['tools/index.html', 'about/index.html']) {
    assert.ok(read(out, f).includes('<a href="../tools/creditline/">CreditLine</a>'), `listed on ${f}`);
  }
  // Until 2.0 is out, every version people can install needs a Google Sheet, and the page says so first.
  for (const words of ['In the Chrome Web Store: 1.0.1', 'On GitHub: 1.2.0', 'Not released yet: 2.0', 'your own Google Sheet']) assert.ok(original.includes(words), words);
  assert.ok(original.indexOf('your own Google Sheet') < original.indexOf('nothing to set up'));
});

test("Cutrate's tool is copied byte for byte, uses only its own folder, and is never counted", async () => {
  const src = path.join(__dirname, '..', 'static', 'tools', 'cutrate', 'app');
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const built = path.join(out, 'tools/cutrate/app');
  const files = fs.readdirSync(src, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => path.relative(src, path.join(e.parentPath, e.name))).sort();
  assert.deepStrictEqual(files, ['icons/apple-touch-icon-180.png', 'icons/favicon-32.png', 'icons/favicon.ico', 'icons/favicon.svg', 'icons/icon-192.png', 'icons/icon-512.png', 'icons/icon-maskable-512.png', 'icons/og-image-1200x630.png', 'index.html', 'js/camera.js', 'js/detector.js', 'js/main.js', 'js/report.js', 'manifest.webmanifest', 'style.css', 'sw.js']);
  for (const f of files) assert.ok(fs.readFileSync(path.join(built, f)).equals(fs.readFileSync(path.join(src, f))), `${f} unchanged`);

  const page = fs.readFileSync(path.join(built, 'index.html'), 'utf8');
  const policy = policyOf(page);
  for (const rule of ["default-src 'none'", "script-src 'self'", "connect-src 'none'", "worker-src 'self'", "manifest-src 'self'"]) assert.ok(policy.includes(rule), rule);
  assert.ok(!/https?:/.test(policy + page), 'names no other address');
  assert.ok(!/goatcounter/.test(page), 'no counter');
  // Everything it needs offline is there, by addresses inside its folder.
  const sw = fs.readFileSync(path.join(built, 'sw.js'), 'utf8');
  const offline = JSON.parse(/^const FILES = (\[.*\]);$/m.exec(sw)[1]);
  assert.deepStrictEqual(offline.toSorted(), ['./', ...files.filter((f) => f !== 'sw.js' && !f.includes('og-image'))].toSorted());
  const manifest = JSON.parse(fs.readFileSync(path.join(built, 'manifest.webmanifest'), 'utf8'));
  assert.deepStrictEqual([manifest.id, manifest.start_url, manifest.scope], [undefined, './', './'], 'the app is this folder, not the whole site');
  for (const { src: icon } of manifest.icons) assert.ok(files.includes(icon), icon);
});

// The Word panel's files as Draftsman builds them, in a folder of their own.
// Made up here: the real build isn't in this repo. WORD_PANEL_BUILD=<folder>
// uses a real one instead (Draftsman's npm run word-panel -- --out <folder>).
function wordPanel() {
  if (process.env.WORD_PANEL_BUILD) return process.env.WORD_PANEL_BUILD;
  const dir = tmpDir('oat-word-panel-');
  const office = '<script src="https://appsforoffice.microsoft.com/lib/1/hosted/office.js"></script>';
  const files = {
    // A line end of Windows and a byte that isn't UTF-8: a copy through text would change them.
    'taskpane.html': Buffer.concat([Buffer.from(`<!doctype html>\r\n<html lang="en"><head><meta charset="utf-8"><title>Draftsman</title>${office}<script src="taskpane.js" defer></script></head><body>`), Buffer.from([0xe9]), Buffer.from('</body></html>')]),
    'commands.html': `<!doctype html><html><head><meta charset="utf-8"><title>Draftsman</title>${office}</head><body></body></html>\n`,
    'taskpane.js': 'void 0;\n', 'taskpane.css': 'p{}\n', 'manifest.xml': '<OfficeApp/>\n', 'assets/icon-16.png': PNG
  };
  for (const [f, content] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(dir, f)), { recursive: true });
    fs.writeFileSync(path.join(dir, f), content);
  }
  return dir;
}

test("Draftsman's Word panel: its two pages are copied byte for byte, and the build works without them", async () => {
  assert.deepStrictEqual([...WORD_PANEL_PAGES], ['draftsman/word-panel/taskpane.html', 'draftsman/word-panel/commands.html']);
  assert.deepStrictEqual([...SCRIPT_EXCEPTIONS], ['tools/offprint/index.html', 'tools/fallacy-detector/index.html', 'tools/cutrate/app/index.html'], 'no other page is excepted');
  const panel = wordPanel();
  const staticSrc = tmpDir('oat-static-');
  fs.cpSync(path.join(__dirname, '..', 'static'), staticSrc, { recursive: true, filter: (f) => path.basename(f) !== 'word-panel' });
  const options = { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat', staticSrc };
  const without = path.join(tmpDir('oat-pages-'), 'site'), out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], without, options);
  assert.ok(!fs.existsSync(path.join(without, 'draftsman')), 'no panel, no folder');

  fs.cpSync(panel, path.join(staticSrc, 'draftsman/word-panel'), { recursive: true });
  await writeSite([art('water', 'part-01', { part: '01' })], out, options);
  const list = (dir) => fs.readdirSync(dir, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => path.relative(dir, path.join(e.parentPath, e.name))).sort();
  const files = list(panel);
  for (const f of ['taskpane.html', 'commands.html', 'taskpane.js', 'manifest.xml']) assert.ok(files.includes(f), f);
  assert.deepStrictEqual(list(path.join(out, 'draftsman/word-panel')), files);
  // So no counter, preview tags, canonical link, favicon or security policy was added either.
  for (const f of files) assert.ok(fs.readFileSync(path.join(out, 'draftsman/word-panel', f)).equals(fs.readFileSync(path.join(panel, f))), `${f} unchanged`);
  // And nothing else on the site changed: same files, same bytes, the sitemap among them.
  assert.deepStrictEqual(list(out).filter((f) => !f.startsWith('draftsman/')), list(without));
  for (const f of list(without)) assert.ok(fs.readFileSync(path.join(out, f)).equals(fs.readFileSync(path.join(without, f))), `${f} is the same with and without the panel`);
  assert.ok(!read(out, 'sitemap.xml').includes('word-panel'));
});

test('a script on any other static page stops the build, also beside the Word panel', async () => {
  const page = '<!doctype html><html><head><meta charset="utf-8"><title>x</title><script src="https://appsforoffice.microsoft.com/lib/1/hosted/office.js"></script></head><body></body></html>';
  for (const rel of ['draftsman/word-panel/index.html', 'draftsman/word-panel/other.html', 'draftsman/word-panel/assets/taskpane.html', 'draftsman/taskpane.html', 'word-panel/commands.html', 'tools/draftsman/word-panel/taskpane.html', 'tools/other/index.html']) {
    const staticSrc = tmpDir('oat-static-');
    fs.mkdirSync(path.join(staticSrc, path.dirname(rel)), { recursive: true });
    fs.writeFileSync(path.join(staticSrc, rel), page);
    await assert.rejects(() => writeSite([], path.join(tmpDir('oat-pages-'), 'site'), { series: SERIES, staticSrc }), (e) => e.message.startsWith(`static page ${rel} has a script; only `), rel);
  }
});

test('the old Citation Capture address redirects to /tools/sectionmark/, with no script, and stays out of the sitemap', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const page = read(out, 'tools/citation-capture/index.html');
  assert.ok(page.includes('<meta http-equiv="refresh" content="0; url=../../tools/sectionmark/">'), page);
  assert.ok(page.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/sectionmark/">'));
  assert.ok(page.includes('<meta name="robots" content="noindex">'));
  assert.ok(!/<script/i.test(page), 'no script');
  const sitemap = read(out, 'sitemap.xml');
  assert.ok(sitemap.includes('<loc>https://owensappliedthinking.com/tools/sectionmark/</loc>'));
  assert.ok(!sitemap.includes('tools/citation-capture/'), 'old address not in the sitemap');
});

test('a short link forwards with a meta refresh and a campaign tag, keeps its own og:url, and stays out of the sitemap', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat',
    shortLinks: [{ name: 'offprint-li', target: 'tools/offprint/', campaign: 'linkedin-featured-offprint' }] });
  const page = readWithPolicy(out, 'offprint-li/index.html');
  const offprint = read(out, 'tools/offprint/index.html');
  const tag = (html, key) => (new RegExp(`<meta (?:property|name)="${key}" content="([^"]*)">`).exec(html) || [])[1];
  const target = '../tools/offprint/?utm_campaign=linkedin-featured-offprint';
  assert.ok(page.includes(`<meta http-equiv="refresh" content="0; url=${target}">`), page);
  assert.ok(page.includes(`<a href="${target}">Continue to `), 'plain Continue link');
  assert.ok(page.includes('<meta name="robots" content="noindex">'), 'noindex');
  assert.ok(!/<script/i.test(page), 'no script');
  assert.ok(!/'sha256-/.test(page), 'policy allows no inline script');
  assert.ok(!/rel="canonical"/.test(page), 'no canonical');
  assert.ok(!/goatcounter\.com\/count|count\.js/.test(page), 'no counter');
  assert.strictEqual(tag(page, 'og:url'), 'https://owensappliedthinking.com/offprint-li/', 'own og:url');
  for (const k of ['og:title', 'og:description', 'og:image']) {
    assert.ok(tag(offprint, k), `Offprint has ${k}`);
    assert.strictEqual(tag(page, k), tag(offprint, k), `${k} copied from Offprint`);
  }
  assert.ok(!read(out, 'sitemap.xml').includes('offprint-li'), 'not in the sitemap');
  // The /wN/ carousel links get the same treatment: the part's preview tags, their own og:url, no canonical.
  const w1 = read(out, 'w1/index.html');
  const part = read(out, 'writing/water/part-01/index.html');
  assert.strictEqual(tag(w1, 'og:url'), 'https://owensappliedthinking.com/w1/', 'w1 has its own og:url');
  for (const k of ['og:title', 'og:description', 'og:image']) assert.strictEqual(tag(w1, k), tag(part, k), `w1 ${k} copied from Part 1`);
  assert.ok(!/rel="canonical"/.test(w1), 'w1 has no canonical');
  assert.ok(w1.includes('<meta http-equiv="refresh" content="0; url=../writing/water/part-01/?utm_campaign=linkedin-carousel">'), 'w1 still forwards with the tag');
  assert.ok(!read(out, 'sitemap.xml').includes('/w1/'), 'w1 not in the sitemap');
});

test('a short link to a page the build did not write fails the build', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await assert.rejects(writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com',
    shortLinks: [{ name: 'gone', target: 'tools/nothing-here/', campaign: 'x' }] }), /target \/tools\/nothing-here\/ is not a page/);
});

test('each tool page and the Free tools list carry the Buy Me a Coffee line, once', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const pages = {
    'tools/index.html': 'one of these tools',
    'tools/search-grid/index.html': 'Search Grid',
    'tools/cheatsheets/index.html': 'Cheatsheets',
    'tools/offprint/index.html': 'Offprint',
    'tools/fallacy-detector/index.html': 'Fallacy Detector',
    'tools/sectionmark/index.html': 'Sectionmark',
    'tools/riffkit/index.html': 'Riffkit',
    'tools/cutrate/index.html': 'Cutrate',
    'tools/skillsinator/index.html': 'Skillsinator',
    'tools/creditline/index.html': 'CreditLine',
  };
  for (const [rel, what] of Object.entries(pages)) {
    const page = read(out, rel);
    assert.strictEqual((page.match(/buymeacoffee\.com/g) || []).length, 1, `${rel}: one coffee link`);
    assert.ok(page.includes(`If ${what} is useful to you, you can <a href="https://buymeacoffee.com/owencorpening">buy me a coffee</a>.`), rel);
  }
  // Not on pages that aren't about a tool.
  for (const rel of ['index.html', 'about/index.html', 'tools/search-grid/privacy/index.html', 'tools/draftsman/index.html']) {
    assert.ok(!read(out, rel).includes('buymeacoffee'), `${rel}: no coffee link`);
  }
});

test('the newsletter signup: once on every generated page, at the article end on articles, no script', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01', substackUrl: 'https://owencorpening.substack.com/p/part-one' }), art('water', 'part-02', { part: '02' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const files = [];
  (function walk(d) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const f = path.join(d, e.name);
      if (e.isDirectory()) walk(f); else if (e.name.endsWith('.html')) files.push(path.relative(out, f));
    }
  })(out);
  const generated = files.filter((f) => !fs.existsSync(path.join(__dirname, '..', 'static', f)) && !/^(water|vectors)\//.test(f) && read(out, f).includes('<footer>'));
  assert.ok(generated.length > 10, `${generated.length} generated pages`);
  for (const rel of generated) {
    const page = read(out, rel);
    const footer = page.slice(page.indexOf('<footer>'));
    assert.ok(/<a href="[^"]+">owensappliedthinking\.com<\/a>/.test(footer) && !/substack/i.test(footer), `${rel}: the footer links to the site, not Substack`);
    const forms = page.match(/<form [^>]*>/g) || [];
    if (/\/goodbye\/index\.html$/.test(rel)) { assert.strictEqual(forms.length, 0, `${rel}: no form, as the page says`); continue; }
    assert.strictEqual(forms.length, 1, `${rel}: one signup form`);
    assert.strictEqual(forms[0], '<form action="https://app.kit.com/forms/10310461/subscriptions" method="post">', rel);
    assert.ok(page.includes('<input id="signup-') && page.includes('type="email" name="email_address"') && page.includes(' required>'), `${rel}: email field Kit reads`);
    assert.ok(page.includes('<button type="submit">Subscribe</button>'), rel);
    assert.ok(page.includes('Join the Newsletter') && page.includes("New pieces on water, engineering history and the tools I build, when they're published."), rel);
    assert.ok(!/convertkit|ck\.5\.js|data-sv-form|<script(?! type="application\/ld\+json")/i.test(noCornerstone(page)), `${rel}: none of Kit's script`);
    const where = page.indexOf('<section class="signup"');
    if (rel.startsWith('writing/water/part-')) {
      assert.ok(where > page.indexOf('</article>') && where < page.indexOf('<footer>'), `${rel}: after the article, not in the footer`);
      assert.ok(where > page.indexOf('<p class="also">') || !page.includes('<p class="also">'), `${rel}: after the Also on line`);
      assert.ok(page.includes('<h2 id="signup-article-h">Join the Newsletter</h2>'), rel);
    } else {
      assert.ok(where > page.indexOf('<footer>'), `${rel}: in the footer`);
    }
  }
  assert.ok(generated.includes('writing/water/part-01/index.html') && generated.includes('index.html'), 'articles and home covered');
  // The static tool pages keep their own footers, untouched.
  for (const rel of ['tools/offprint/index.html', 'tools/fallacy-detector/index.html', 'tools/sectionmark/index.html']) {
    assert.ok(!read(out, rel).includes('app.kit.com'), `${rel}: no signup`);
  }
});

test('only the bookmarklet page may carry a javascript: link', () => {
  assert.deepStrictEqual([...BOOKMARKLET_PAGES], ['tools/sectionmark/index.html']);
  const page = '<!doctype html><html><head><title>x</title></head><body><a href="javascript:alert(1)">x</a></body></html>';
  for (const rel of ['tools/other/index.html', 'tools/offprint/index.html']) {
    const src = tmpDir('oat-static-');
    fs.mkdirSync(path.join(src, path.dirname(rel)), { recursive: true });
    fs.writeFileSync(path.join(src, rel), page);
    assert.throws(() => copyStatic(src, tmpDir('oat-out-'), (r, h) => h), /has a javascript: link/, rel);
  }
  const src = tmpDir('oat-static-');
  fs.mkdirSync(path.join(src, 'tools/sectionmark'), { recursive: true });
  fs.writeFileSync(path.join(src, 'tools/sectionmark/index.html'), page);
  const out = tmpDir('oat-out-');
  copyStatic(src, out, (r, h) => h);
  assert.strictEqual(read(out, 'tools/sectionmark/index.html'), page);
});

test('every page has link-preview tags; pages without their own image get the default', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const home = read(out, 'index.html');
  for (const tag of [`<meta property="og:title" content="Owen's Applied Thinking">`,
    '<meta property="og:url" content="https://owensappliedthinking.com/">',
    '<meta property="og:image" content="https://owensappliedthinking.com/brand/og-default.png">',
    '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="627">',
    '<meta name="twitter:card" content="summary_large_image">',
    '<meta name="twitter:image" content="https://owensappliedthinking.com/brand/og-default.png">']) {
    assert.ok(home.includes(tag), `home has ${tag}`);
  }
  assert.ok(/<meta property="og:description" content="[^"]+">/.test(home), 'home has og:description');
  const article = read(out, 'writing/water/part-01/index.html');
  assert.ok(article.includes('<meta property="og:image" content="https://owensappliedthinking.com/brand/og-default.png">'), 'an article without a cover gets the default');
  assert.ok(/<meta property="og:title" content="[^"·]+">/.test(article), 'article og:title is the title alone, no site suffix');
  for (const f of ['about/index.html', 'tools/index.html', 'tools/search-grid/index.html', 'writing/index.html', 'products/index.html']) {
    const html = read(out, f);
    assert.strictEqual((html.match(/property="og:image"/g) || []).length, 1, `${f} has one og:image`);
    assert.ok(html.includes('name="twitter:card"'), `${f} has twitter:card`);
  }
});

test('the Accessibility and Brand Pack page: not on sale until both payment links are set, then two buy buttons', async () => {
  const build = async (packLinks) => {
    const out = path.join(tmpDir('oat-pages-'), 'site');
    await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', packLinks });
    return out;
  };
  const rel = 'tools/draftsman/accessibility-pack/index.html';
  for (const links of [undefined, { oneSeat: '', tenSeats: '' }]) {
    const out = await build(links);
    const page = read(out, rel);
    assert.ok(page.includes('Not on sale yet.'), 'says it is not on sale');
    assert.ok(!page.includes('class="cta"') && !/>Buy /.test(page), 'no buy button');
    assert.ok(!/January|Jan \d/.test(page), 'no date');
    assert.ok(page.includes('$149') && page.includes('$990') && page.includes('one-time payment') && page.includes('with no server'), 'prices, one-time payment, key check');
    assert.ok(!/refund/i.test(page), 'refund wording is left to Owen');
    assert.ok(read(out, 'tools/draftsman/index.html').includes('href="accessibility-pack/"'), 'the Draftsman page links to it');
    assert.ok(read(out, 'sitemap.xml').includes('<loc>https://owensappliedthinking.com/tools/draftsman/accessibility-pack/</loc>'), 'in the sitemap');
  }
  const sold = read(await build({ oneSeat: 'https://pay.example/one?a=1&b=2', tenSeats: 'https://pay.example/ten' }), rel);
  assert.ok(sold.includes('<a class="cta" href="https://pay.example/one?a=1&amp;b=2">Buy one seat, $149</a>'), 'one-seat button');
  assert.ok(sold.includes('<a class="cta" href="https://pay.example/ten">Buy ten seats, $990</a>'), 'ten-seat button');
  assert.ok(!/not on sale|isn't out yet/i.test(sold), 'the not-on-sale line is gone');
  for (const bad of [{ oneSeat: 'https://pay.example/one' }, { tenSeats: 'https://pay.example/ten' }, { oneSeat: 'http://pay.example/one', tenSeats: 'https://pay.example/ten' }]) {
    await assert.rejects(build(bad), /payment link must be an https address/);
  }
});

test('the Draftsman pages: one setting says whether 1.0 is out, and nothing calls it open source', async () => {
  const pages = ['tools/draftsman/index.html', 'tools/draftsman/privacy/index.html', 'tools/draftsman/accessibility-pack/index.html'];
  const build = async (draftsmanReleased) => {
    const out = path.join(tmpDir('oat-pages-'), 'site');
    await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', draftsmanReleased });
    const card = (rel) => read(out, rel).match(/>Draftsman<\/a><p>(.*?)<\/p>/)[1];
    return { home: read(out, pages[0]), privacy: read(out, pages[1]), pack: read(out, pages[2]), cards: [card('tools/index.html'), card('about/index.html')] };
  };
  const before = await build(undefined);
  const after = await build(true);
  for (const site of [before, after]) {
    for (const html of [site.home, site.privacy, site.pack, ...site.cards]) {
      assert.ok(!/\bMIT\b|open.source|free to copy/i.test(html), 'Draftsman is all rights reserved');
      assert.ok(!html.includes('undefined') && !html.includes('=>'), 'the setting leaves no code in the page');
    }
    for (const source of ['Wikimedia Commons', 'Pixabay', 'Openverse', 'Pexels', 'The Cleveland Museum of Art', 'The Metropolitan Museum of Art']) {
      assert.ok(site.home.includes(source) && site.privacy.includes(source), `both pages name ${source}`);
    }
    assert.ok(site.privacy.includes('<code>%LOCALAPPDATA%\\draftsman</code>'), 'the cache folder on Windows');
    for (const html of [site.home, site.privacy]) assert.ok(/doesn't work (on Windows )?yet/.test(html), 'no Google sign-in on Windows');
  }
  assert.ok(before.home.includes('First release planned for January 12, 2027') && before.home.includes('isn\'t offered yet'));
  assert.ok(before.pack.includes('isn\'t out yet'));
  for (const c of before.cards) assert.ok(c.startsWith('Coming January 12 · free · A publishing assistant'), c);
  for (const html of [after.home, after.pack, ...after.cards]) assert.ok(!/January 12|planned|isn't out yet|isn't offered yet|Coming/.test(html), 'no wording from before the release');
  assert.ok(after.pack.includes('Not on sale yet.'), 'the pack goes on sale by its own setting');
  for (const c of after.cards) assert.ok(c.startsWith('Free · A publishing assistant'), c);
  assert.strictEqual(after.privacy, before.privacy, 'the privacy policy does not depend on the release');
});

test('product pages show the product\'s own preview card', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const cards = {
    'tools/search-grid/index.html': 'search-grid-og.png',
    'tools/search-grid/privacy/index.html': 'search-grid-og.png',
    'tools/cheatsheets/index.html': 'cheatsheets-og.png',
    'tools/fallacy-detector/index.html': 'fallacy-detector-og.png',
    'tools/sectionmark/index.html': 'citation-capture-og.png',
    'tools/riffkit/index.html': 'riffkit-og.png',
    'tools/cutrate/index.html': 'cutrate-og.png',
    'tools/skillsinator/index.html': 'skillsinator-og.png',
    'tools/creditline/index.html': 'creditline-og.png',
    'tools/offprint/index.html': 'offprint-og.png?v=2',
    'tools/draftsman/index.html': 'og-default.png',
    'tools/index.html': 'og-default.png',
  };
  for (const [f, img] of Object.entries(cards)) {
    const html = read(out, f);
    assert.ok(html.includes(`<meta property="og:image" content="https://owensappliedthinking.com/brand/${img}">`), `${f} shows ${img}`);
    assert.strictEqual((html.match(/property="og:image"/g) || []).length, 1, `${f} has one og:image`);
    assert.ok(fs.existsSync(path.join(out, 'brand', img.split('?')[0])), `${img} is published`);
  }
});

test('product pages have share descriptions LinkedIn accepts (100 to 160 characters)', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  for (const p of ['search-grid', 'search-grid/privacy', 'search-grid/feedback', 'search-grid/goodbye', 'creditline', 'creditline/feedback', 'creditline/goodbye', 'oat-stats', 'oat-stats/privacy', 'draftsman', 'draftsman/privacy', 'draftsman/accessibility-pack', 'cheatsheets', 'fallacy-detector', 'sectionmark', 'offprint', 'riffkit', 'cutrate', 'skillsinator']) {
    const html = read(out, `tools/${p}/index.html`);
    const m = /<meta property="og:description" content="([^"]*)">/.exec(html);
    assert.ok(m, `tools/${p}/ has og:description`);
    const text = m[1].replace(/&amp;/g, '&').replace(/&#39;|&apos;/g, "'").replace(/&quot;/g, '"');
    assert.ok(text.length >= 100 && text.length <= 160, `tools/${p}/ description is ${text.length} characters: ${text}`);
  }
});

test('a series set to "oldest" lists unnumbered articles oldest first, and pages through them that way', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  const series = new Map([...SERIES,
    ['science', { id: 'science', name: 'Science', description: 'Builds on itself.', order: 4, sort: 'oldest' }],
    ['notes', { id: 'notes', name: 'Notes', description: 'Default order.', order: 5 }]]);
  await writeSite([
    art('science', 'third', { published: '2026-06-01' }),
    art('science', 'first', { published: '2026-05-08' }),
    art('science', 'second', { published: '2026-05-23' }),
    art('notes', 'old', { published: '2026-01-01' }),
    art('notes', 'new', { published: '2026-02-01' })
  ], out, { series });
  const sci = read(out, 'writing/science/index.html');
  const order = ['first/', 'second/', 'third/'].map((s) => sci.indexOf(`href="${s}"`));
  assert.ok(order[0] > 0 && order[0] < order[1] && order[1] < order[2], 'oldest first');
  const second = read(out, 'writing/science/second/index.html');
  assert.ok(second.includes('class="prev" href="../first/"') && second.includes('class="next" href="../third/"'), 'Previous is the older piece, Next the newer');
  const notes = read(out, 'writing/notes/index.html');
  assert.ok(notes.indexOf('href="new/"') < notes.indexOf('href="old/"'), 'a series with no sort stays newest first');
});

test('fails on an article whose series is not in the series file', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await assert.rejects(
    () => writeSite([art('unknown', 'a')], out, { series: SERIES }),
    (err) => err instanceof GateError && /series "unknown"/.test(err.message)
  );
  assert.ok(!fs.existsSync(out), 'nothing written');
});

test('fails on an article that carries a script', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await assert.rejects(
    () => writeSite([art('vectors', 'a', { body: 'Text <script>alert(1)</script>' })], out, { series: SERIES }),
    /no JavaScript besides its one analytics script/
  );
});

test('an <img> tag written across lines renders as an image and is copied', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-pages-'), 'site');
    const body = `Opening paragraph that is long enough to describe the piece.\n\n---\n\n<img \n  src="${img.base}/logo.png" \n  alt="Natural Gas Symbol" \n  style="width: 200px; float: right;"\n>\n\n## The Premise\n\nText.`;
    await writeSite([art('vectors', 'a', { body })], out, { series: SERIES });
    const page = read(out, 'writing/vectors/a/index.html');
    assert.ok(/<img src="\.\.\/\.\.\/\.\.\/assets\/[0-9a-f]{16}\.png" alt="Natural Gas Symbol" style="width: 200px; float: right;"( width="\d+" height="\d+")?>/.test(page), 'one-line tag pointing at the copy');
    assert.ok(!page.includes('&lt;img') && !/<blockquote>\s*<\/blockquote>/.test(page), 'no tag text, no empty quote');
  } finally {
    img.close();
  }
});

test('fails when raw HTML would show as text', async () => {
  const out = path.join(tmpDir('oat-pages-'), 'site');
  await assert.rejects(
    () => writeSite([art('vectors', 'a', { body: 'Text.\n\n<span \n  class="x"\n>\n\nMore.' })], out, { series: SERIES }),
    /raw HTML would show as text/
  );
});

test('fails when an image cannot be downloaded', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-pages-'), 'site');
    await assert.rejects(
      () => writeSite([art('vectors', 'a', { body: `![x](${img.base}/missing.png)` })], out, { series: SERIES }),
      /HTTP 404/
    );
    assert.strictEqual(img.hits.length, 1, 'a 404 is not retried');
  } finally {
    img.close();
  }
});

test('retries a busy image host, then gives up with the reason', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-pages-'), 'site');
    await writeSite([art('vectors', 'a', { body: `![x](${img.base}/busy.png)` })], out, { series: SERIES, retryDelaysMs: [0, 0] });
    assert.strictEqual(img.hits.length, 3, 'two 503s, then success');
    const out2 = path.join(tmpDir('oat-pages-'), 'site');
    await assert.rejects(
      () => writeSite([art('vectors', 'b', { body: `![x](${img.base}/down.png)` })], out2, { series: SERIES, retryDelaysMs: [0] }),
      /HTTP 503 \(Service Unavailable\) after 2 tries/
    );
  } finally {
    img.close();
  }
});

test('reads the series file from main', () => {
  const dir = tmpDir('oat-series-repo-');
  const git = (...a) => execFileSync('git', ['-C', dir, ...a], {
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, GIT_AUTHOR_NAME: 'T', GIT_AUTHOR_EMAIL: 't@example.invalid', GIT_COMMITTER_NAME: 'T', GIT_COMMITTER_EMAIL: 't@example.invalid' }
  });
  git('init', '-q', '-b', 'main');
  fs.mkdirSync(path.join(dir, 'site'));
  fs.writeFileSync(path.join(dir, 'site/series.json'), JSON.stringify([{ id: 'water', name: 'Water', description: 'W', order: 1 }]));
  git('add', '-A');
  git('commit', '-q', '-m', 'series');
  const s = readSeries(dir);
  assert.deepStrictEqual([...s.keys()].sort(), ['vectors', 'water']);

  assert.strictEqual(s.get('water').sort, 'newest', 'newest first unless the record says otherwise');

  fs.writeFileSync(path.join(dir, 'site/series.json'), JSON.stringify([{ id: 'water', name: 'Water', description: 'W', order: 1, sort: 'oldest' }]));
  git('commit', '-q', '-am', 'oldest');
  assert.strictEqual(readSeries(dir).get('water').sort, 'oldest');

  fs.writeFileSync(path.join(dir, 'site/series.json'), JSON.stringify([{ id: 'water', name: 'Water', description: 'W', order: 1, sort: 'backwards' }]));
  git('commit', '-q', '-am', 'bad sort');
  assert.throws(() => readSeries(dir), /use "newest" or "oldest"/);

  fs.writeFileSync(path.join(dir, 'site/series.json'), JSON.stringify([{ id: 'standalone', name: 'S', description: 'S', order: 9 }]));
  git('commit', '-q', '-am', 'old id');
  assert.throws(() => readSeries(dir), /old series id; use "vectors"/);

  fs.writeFileSync(path.join(dir, 'site/series.json'), '[{"id":"Bad Id"}]');
  git('commit', '-q', '-am', 'bad');
  assert.throws(() => readSeries(dir), /lowercase/);
});

test('captions skip the photo credit under the banner, not under other figures', () => {
  const figure = (file, credit) => `<figure>\n  <a href="https://example.com/x.jpg"><img src="https://example.com/${file}" alt=""></a>\n  <figcaption>${credit}</figcaption>\n</figure>\n\n`;
  const text = 'The first real paragraph, long enough to be used as the caption.';
  const banner = figure('brand/Bridge/bridge.jpg', 'Photo: somebody, CC0, via <a href="https://example.com/">Wikimedia Commons</a>');
  const chart = figure('chart.png', 'A chart with a caption long enough to be used here.');
  assert.strictEqual(firstParagraph(`# Title\n\n${banner}${text}\n`), text);
  assert.strictEqual(firstParagraph(`${chart}${banner}${text}\n`), 'A chart with a caption long enough to be used here.');
});

test('captions skip the brand block and keep hyphens', () => {
  const body = [
    '<img src="x.png" alt="It\'s not activism. It\'s not theory. It\'s engineering.">',
    '',
    '*Exploring the hidden logic and overlooked systems of everyday life, from the perspective of an engineer.*',
    '',
    '*It\u2019s not activism. It\u2019s not theory. It\u2019s engineering.*',
    '',
    'Sixty-four codons. Twenty amino acids. One code, from the Jordan-Euphrates-Nile corridor.',
    ''
  ].join('\n');
  assert.strictEqual(firstParagraph(body), 'Sixty-four codons. Twenty amino acids. One code, from the Jordan-Euphrates-Nile corridor.');
  assert.strictEqual(firstParagraph('- a list item that is long enough to be used as a caption here\n'),
    'a list item that is long enough to be used as a caption here');
});

test('cover_alt describes the cover on the page and in link previews, with the cover\'s size', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-cover-alt-'), 'site');
    await writeSite([art('vectors', 'essay', { cover: `${img.base}/cover-one.png`, coverAlt: 'A "chat" & a skill' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
    const html = read(out, 'writing/vectors/essay/index.html');
    const alt = 'A &quot;chat&quot; &amp; a skill';
    const fig = /<figure class="cover"><img src="[^"]+" alt="([^"]*)"(?: width="(\d+)" height="(\d+)")?>/.exec(html);
    assert.strictEqual(fig[1], alt);
    assert.ok(html.includes(`<meta property="og:image:alt" content="${alt}">`) && html.includes(`<meta name="twitter:image:alt" content="${alt}">`));
    assert.strictEqual((/og:image:width" content="(\d+)"/.exec(html) || [])[1], fig[2], 'og:image:width is the cover\'s own');
    assert.strictEqual((/og:image:height" content="(\d+)"/.exec(html) || [])[1], fig[3]);
  } finally {
    img.close();
  }
});

test('covers show on cards and above the article title; no cover gets the OAT tile', async () => {
  const img = await startImageServer();
  try {
    const articles = [
      art('water', 'part-01', { part: '01', cover: `${img.base}/cover-one.png` }),
      art('water', 'part-02', { part: '02' }),
      art('water', 'part-03', { part: '03', cover: `${img.base}/cover-one.png`, body: `# Three\n\nOpening paragraph of part three, long enough to describe it.\n\n![map](${img.base}/cover-one.png)` }),
      art('vectors', 'essay')
    ];
    const out = path.join(tmpDir('oat-cover-'), 'site');
    await writeSite(articles, out, { series: SERIES, baseUrl: 'https://owencorpening.github.io/oat-web' });
    const assets = fs.readdirSync(path.join(out, 'assets'));
    assert.strictEqual(assets.length, 1, 'cover copied into the site');
    const local = `assets/${assets[0]}`;

    const one = read(out, 'writing/water/part-01/index.html');
    assert.ok(new RegExp(`<figure class="cover"><img src="\\.\\./\\.\\./\\.\\./${local}" alt=""( width="\\d+" height="\\d+")?></figure>\n<h1>`).test(one), 'cover above the title');
    assert.ok(one.includes(`<meta property="og:image" content="https://owencorpening.github.io/oat-web/${local}">`), 'social preview image');
    assert.ok(!one.includes('127.0.0.1'), 'cover served from the site, not the original host');
    assert.ok(one.includes(`<meta name="twitter:image" content="https://owencorpening.github.io/oat-web/${local}">`), 'the same image for X');
    assert.ok(!one.includes('image:alt'), 'no alt tags without cover_alt');
    const two = read(out, 'writing/water/part-02/index.html');
    assert.ok(!two.includes('class="cover"'), 'no cover, no figure');
    assert.ok(two.includes('<meta property="og:image" content="https://owencorpening.github.io/oat-web/brand/og-default.png">'), 'no cover: the default preview image');

    const series = read(out, 'writing/water/index.html');
    assert.ok(series.includes(`<img class="thumb" src="../../${local}"`), 'thumbnail on the card');
    const three = read(out, 'writing/water/part-03/index.html');
    assert.ok(three.includes(`src="../../../${local}"`) && !three.includes('class="cover"'), 'a cover already in the article is not repeated above the title');
    assert.strictEqual(series.split('<span class="thumb none"').length - 1, 1, 'OAT tile for the piece without a cover');
    const writing = read(out, 'writing/index.html');
    assert.ok(writing.includes(`<img class="thumb" src="../${local}"`), 'series card uses its first cover');
    assert.ok(writing.includes('<span class="thumb none"'), 'series with no cover gets the tile');
    assert.ok(read(out, 'index.html').includes(`<img class="thumb" src="${local}"`), 'Writing door uses the first cover');
  } finally {
    img.close();
  }
});

test('OAT home has three doors; every page has the menu; sections get breadcrumbs', async () => {
  const out = path.join(tmpDir('oat-sections-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' }), art('water', 'part-02', { part: '02' }), art('vectors', 'essay')], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
  const home = read(out, 'index.html');
  const doors = home.split('<div class="doors">')[1];
  assert.ok(doors, 'home has the doors list');
  assert.ok(doors.includes('<a href="writing/">Writing</a><p>Water Resilience and Vectors · 3 articles</p>'), doors);
  assert.ok(doors.includes('<a href="tools/">Free tools</a><p>Search Grid, Riffkit, CreditLine, Draftsman, Cheatsheets, Offprint, Fallacy Detector, Cutrate and Skillsinator · 9 tools</p>'));
  assert.ok(doors.includes('<a href="products/">Products</a><p>Coming soon</p>'));
  assert.ok(!home.includes('class="crumbs"'), 'no breadcrumbs on the OAT home');
  assert.ok(home.includes('<a class="home" href="./">'), 'logo links to the OAT home');

  const nav = (html) => html.match(/<nav aria-label="Site">(.*?)<\/nav>/)[1];
  assert.strictEqual(nav(home), '<a href="writing/">Writing</a><a href="tools/">Free tools</a><a href="products/">Products</a><a href="about/">About</a>');
  const art1 = read(out, 'writing/water/part-01/index.html');
  assert.ok(art1.includes('<a class="home" href="../../../">'), 'article logo goes to the OAT home');
  assert.ok(nav(art1).includes('<a href="../../../writing/" aria-current="true">Writing</a>'), 'Writing marked in the menu');
  assert.ok(art1.includes('<nav class="crumbs" aria-label="Breadcrumb"><a href="../../../">OAT</a><span class="sep" aria-hidden="true">›</span><a href="../../">Writing</a><span class="sep" aria-hidden="true">›</span><a href="../">Water Resilience</a></nav>\n<main>'), 'breadcrumb band under the header');
  assert.ok(read(out, 'writing/water/index.html').includes('<a href="../">Writing</a><span class="sep" aria-hidden="true">›</span><span aria-current="page">Water Resilience</span></nav>'));
  assert.ok(nav(read(out, 'writing/index.html')).includes('aria-current="page">Writing'));

  const tools = read(out, 'tools/index.html');
  assert.ok(nav(tools).includes('<a href="../tools/" aria-current="page">Free tools</a>'));
  assert.ok(tools.includes('<a href="../tools/search-grid/">Search Grid') && tools.includes('src="../brand/search-grid-icon.png"'));
  assert.ok(tools.includes('<a href="../tools/riffkit/">Riffkit</a>') && tools.includes('<a href="../tools/creditline/">CreditLine</a>') && tools.includes('<a href="../tools/cheatsheets/">Cheatsheets</a>') && tools.includes('src="../brand/cheatsheets-icon.png"'));
  const sheets = read(out, 'tools/cheatsheets/index.html');
  assert.ok(sheets.includes('<a href="../">Free tools</a><span class="sep" aria-hidden="true">›</span><span aria-current="page">Cheatsheets</span>'));
  assert.ok(sheets.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/cheatsheets/">'), 'extension homepage URL fixed');
  assert.ok(sheets.includes('href="https://marketplace.visualstudio.com/items?itemName=owencorpening.oat-cheatsheets"') && !sheets.includes('coming soon'), 'Marketplace install link');
  assert.ok(sheets.includes('collects nothing, sends nothing') && sheets.includes('href="https://github.com/owencorpening/cheatsheets-vscode/issues"'));
  const grid = read(out, 'tools/search-grid/index.html');
  assert.ok(grid.includes('<a href="../">Free tools</a><span class="sep" aria-hidden="true">›</span><span aria-current="page">Search Grid</span>'));
  assert.ok(grid.includes('<link rel="canonical" href="https://owensappliedthinking.com/tools/search-grid/">'), 'extension page URL unchanged');
  assert.ok(read(out, 'products/index.html').includes('<h1>Products</h1>\n<p class="meta">Coming soon.</p>'));
  assert.ok(nav(read(out, 'about/index.html')).includes('aria-current="page">About'));
  const nf = read(out, '404.html');
  assert.ok(nav(nf).startsWith('<a href="/writing/">'), '404 menu uses root paths');
});

test('a series id that matches a site section fails the build', async () => {
  const series = new Map([...SERIES, ['tools', { id: 'tools', name: 'Tools', description: 'd', order: 5 }]]);
  await assert.rejects(() => writeSite([art('tools', 'a')], path.join(tmpDir('oat-pages-'), 'site'), { series }),
    (err) => err instanceof GateError && /series id "tools" is taken/.test(err.message));
});

test('every page carries a Content-Security-Policy worked out from what it loads', async () => {
  const out = path.join(tmpDir('oat-csp-'), 'site');
  await writeSite([art('water', 'part-01', { part: '01' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com', goatcounter: 'oat' });
  const pages = [];
  (function walk(d) { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const f = path.join(d, e.name); if (e.isDirectory()) walk(f); else if (e.name.endsWith('.html')) pages.push(path.relative(out, f)); } })(out);
  for (const rel of pages) {
    if (inWordPanel(rel)) continue; // copied as it is, with a test of its own
    if (rel === 'tools/cutrate/app/index.html') continue; // brings its own, stricter one (tested with Cutrate)
    const html = readWithPolicy(out, rel);
    const policy = policyOf(html);
    assert.ok(policy, `${rel}: has a policy`);
    assert.ok(/^<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy"/i.test(html), `${rel}: policy comes right after <meta charset>`);
    for (const d of ["default-src 'self'", "object-src 'none'", "base-uri 'self'"]) assert.ok(policy.includes(d), `${rel}: ${d}`);
    assert.ok(!/'unsafe-eval'|script-src[^;]*'unsafe-inline'/.test(policy), `${rel}: no unsafe scripts`);
    assert.ok(!/form-action/.test(policy), `${rel}: the Kit form may still post and redirect`);
  }
  const article = policyOf(readWithPolicy(out, 'writing/water/part-01/index.html'));
  assert.ok(article.includes("script-src 'self' https://gc.zgo.at;"), article);
  assert.ok(article.includes("connect-src 'self' https://oat.goatcounter.com;"), article);
  assert.ok(article.includes('img-src \'self\' data: https://oat.goatcounter.com;'), article);
  assert.ok(article.includes("style-src 'self';"), 'no inline styles allowed where none are used');
  const fd = readWithPolicy(out, 'tools/fallacy-detector/index.html');
  const fdPolicy = policyOf(fd);
  const inline = /<script>([\s\S]*?)<\/script>/.exec(fd)[1];
  const hash = require('crypto').createHash('sha256').update(inline, 'utf8').digest('base64');
  assert.ok(fdPolicy.includes(`'sha256-${hash}'`), 'its inline script by hash');
  assert.ok(/connect-src [^;]*https:\/\/fallacy-detector\.owencorpening\.workers\.dev/.test(fdPolicy), 'its Worker');
  assert.ok(/font-src [^;]*https:\/\/fonts\.gstatic\.com/.test(fdPolicy) && /style-src [^;]*https:\/\/fonts\.googleapis\.com/.test(fdPolicy), 'its Google Fonts');
  assert.ok(!/ null[ ;]/.test(fdPolicy), 'no "null" source from a data: image');
});

test('article images get their width and height; articles get schema.org data', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-size-'), 'site');
    const body = `Opening paragraph that is long enough to describe the piece.\n\n![logo](${img.base}/logo.png)\n\n<img src="${img.base}/logo.png" alt="half" width="1">\n\nEnd.`;
    await writeSite([art('vectors', 'a', { body, description: 'A short description of this piece.' })], out, { series: SERIES, baseUrl: 'https://owensappliedthinking.com' });
    const page = read(out, 'writing/vectors/a/index.html');
    const asset = fs.readdirSync(path.join(out, 'assets'))[0];
    const { imageSize } = require('../lib/images');
    const size = imageSize(fs.readFileSync(path.join(out, 'assets', asset)));
    assert.ok(size && size.width > 0 && size.height > 0, 'the test image has a readable size');
    assert.ok(page.includes(`alt="logo" width="${size.width}" height="${size.height}"`), 'markdown image gets its size');
    assert.ok(page.includes(`alt="half" width="1" height="${Math.round(size.height / size.width)}"`), 'a width alone gets the matching height');
    const ld = JSON.parse(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/.exec(page)[1]);
    assert.strictEqual(ld['@type'], 'Article');
    assert.strictEqual(ld.headline, 'Title a');
    assert.strictEqual(ld.author.name, 'Owen Corpening');
    assert.strictEqual(ld.mainEntityOfPage, 'https://owensappliedthinking.com/writing/vectors/a/');
    assert.strictEqual(ld.description, 'A short description of this piece.');
    assert.ok(/^\d{4}-\d{2}-\d{2}$/.test(ld.datePublished));
  } finally {
    await img.close();
  }
});

test('a phone version of an image in <picture> is copied, sized and served from the site', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-picture-'), 'site');
    const picture = (srcset) => `Opening paragraph that is long enough to describe the piece.\n\n<figure>\n  <picture>\n    <source media="(max-width:40rem)" srcset="${srcset}" width="10">\n    <img src="${img.base}/logo.png" alt="table" width="20">\n  </picture>\n</figure>\n\nEnd.`;
    await writeSite([art('vectors', 'a', { body: picture(`${img.base}/chart.png`) })], out, { series: SERIES });
    const page = read(out, 'writing/vectors/a/index.html');
    const m = /<source media="\(max-width:40rem\)" srcset="\.\.\/\.\.\/\.\.\/(assets\/[0-9a-f]{16}\.png)" width="10" height="\d+">/.exec(page);
    assert.ok(m, 'the source points at the site copy, with a matching height');
    assert.ok(fs.existsSync(path.join(out, m[1])), 'the phone image is in assets/');
    assert.ok(!page.includes(img.base), 'nothing loads from the original host, which the CSP blocks');

    await assert.rejects(
      writeSite([art('vectors', 'a', { body: picture(`${img.base}/chart.png 1x, ${img.base}/logo.png 2x`) })], path.join(tmpDir('oat-picture-'), 'site'), { series: SERIES }),
      /<source srcset> must be a single URL/
    );
  } finally {
    await img.close();
  }
});

test('article figures link to their full-size image; linked images, pull quotes, banners and covers do not', async () => {
  const img = await startImageServer();
  try {
    const out = path.join(tmpDir('oat-fullsize-'), 'site');
    const u = (name) => `${img.base}/${name}`;
    const body = [
      'Opening paragraph that is long enough to describe the piece.',
      `<img src="${u('logo.png?banner')}" alt="It's not activism. It's not theory. It's engineering." width="21">`,
      `<img src="${u('logo.png?/brand/x.png')}" alt="sign-off" width="22">`,
      `<figure>\n  <img src="${u('chart.png')}" alt="Chart of flows" width="23">\n  <figcaption>Figure 1. <a href="https://example.com/data">Data</a></figcaption>\n</figure>`,
      `<figure>\n  <picture>\n    <source media="(max-width:40rem)" srcset="${u('phone.png')}" width="10">\n    <img src="${u('logo.png')}" alt="Table" width="24">\n  </picture>\n</figure>`,
      `![bare table](${u('chart.png')})`,
      `[![linked table](${u('chart.png')})](https://example.com/sheet)`,
      `<a href="https://example.com/fig"><figure><img src="${u('chart.png')}" alt="linked figure" width="25"></figure></a>`,
      `<figure>\n  <img class="oat-pullquote" src="${u('chart.png')}" alt="A quote" width="26">\n</figure>`,
      `<img src="${u('chart.png?/blockquotes/blockquote-01.png')}" alt="An old quote" width="27">`
    ].join('\n\n');
    await writeSite([
      art('vectors', 'a', { body }),
      art('vectors', 'b', { cover: u('logo.png'), body: `Opening paragraph that is long enough to describe the piece.\n\n![opener](${u('logo.png')})\n\n<figure><img src="${u('logo.png')}" alt="captioned" width="28"><figcaption>Figure 1</figcaption></figure>` }),
      art('vectors', 'c', { cover: u('logo.png') })
    ], out, { series: SERIES });

    const article = (slug) => /<article>[\s\S]*<\/article>/.exec(read(out, `writing/vectors/${slug}/index.html`))[0];
    const links = (html) => [...html.matchAll(/<a class="full-size" href="([^"]+)">([\s\S]*?)<\/a>/g)];
    const a = article('a');
    const got = links(a);
    assert.deepStrictEqual(got.map((m) => /alt="([^"]*)"/.exec(m[2])[1]), ['Chart of flows', 'Table', 'bare table'], 'only the three figures are linked');
    for (const m of got) {
      const src = /<img\b[^>]*\ssrc="([^"]+)"/.exec(m[2])[1];
      assert.strictEqual(m[1], src, 'the link opens the <img> file');
      assert.ok(fs.existsSync(path.join(out, 'writing/vectors/a', m[1])), 'the linked file is on the site');
      assert.ok(m[2].endsWith('<span class="visually-hidden"> Open full-size image</span>'), 'the link says what it does');
    }
    const phone = /srcset="([^"]+)"/.exec(got[1][2])[1];
    assert.notStrictEqual(got[1][1], phone, 'not the phone version');
    assert.ok(/<a href="https:\/\/example\.com\/sheet"><img [^>]*alt="linked table"[^>]*><\/a>/.test(a), 'an existing image link is unchanged');
    assert.ok(/<a href="https:\/\/example\.com\/fig"><figure><img [^>]*><\/figure><\/a>/.test(a), 'also when the link holds the whole figure');

    assert.deepStrictEqual(links(article('b')).map((m) => /alt="([^"]*)"/.exec(m[2])[1]), ['captioned'], 'the cover as a plain opener is not linked, a captioned figure is');
    assert.ok(article('c').includes('<figure class="cover"><img ') && !links(article('c')).length, 'the cover above the title is not linked');

    const css = read(out, 'style.css');
    assert.ok(css.includes('@media (max-width:40rem){article figure{margin-left:0;margin-right:0}}'), 'no side margin on phones');
    assert.ok(css.includes('.full-size:focus-visible img{outline:3px solid'), 'visible keyboard focus');
    assert.ok(css.includes('a,code{overflow-wrap:break-word}\npre{overflow-x:auto}'), 'long addresses and code do not make the page scroll sideways');
  } finally {
    await img.close();
  }
});

// Every page the build makes itself, found by walking the output, so a new
// section page is covered too. Articles are left out: their descriptions are
// Owen's wording in oat-content.
async function sectionDescriptions(articles, series) {
  const out = path.join(tmpDir('oat-desc-'), 'site');
  await writeSite(articles, out, { series, baseUrl: 'https://owensappliedthinking.com' });
  const isArticle = new Set(articles.map((a) => `writing/${a.series}/${a.slug}/index.html`));
  const pages = fs.readdirSync(out, { recursive: true }).map((f) => f.split(path.sep).join('/'))
    .filter((f) => f.endsWith('.html') && !inWordPanel(f) && !isArticle.has(f) && !/http-equiv="refresh"/i.test(read(out, f)));
  return pages.map((rel) => {
    const text = (attr) => ((new RegExp(`<meta ${attr} content="([^"]*)">`).exec(read(out, rel)) || [])[1] || '')
      .replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, '&');
    return { rel, text: text('name="description"'), og: text('property="og:description"') };
  });
}
const fits = (d) => assert.ok(d.length >= 100 && d.length <= 160, `${d.length} characters: ${d}`);

test('every page the site makes itself has a description of 100 to 160 characters', async () => {
  // One article in each series, the life stories page, and series lines both
  // very short and too long for the usual wording.
  const series = new Map([...SERIES,
    ['family', { id: 'family', name: 'Family', description: 'Personal essays and family history.', order: 4 }],
    ['x', { id: 'x', name: 'X', description: 'X', order: 5 }],
    ['long', { id: 'long', name: 'Long line', description: 'Genomics, DNA sequencing, diagnostics and medicine from an engineer’s point of view, one at a time', order: 6 }]]);
  const pages = await sectionDescriptions([art('water', 'part-01', { part: '01' }), art('vectors', 'essay'), art('family', 'final'), art('x', 'y'), art('long', 'z')], series);
  const rels = pages.map((p) => p.rel);
  for (const rel of ['404.html', 'index.html', 'about/index.html', 'products/index.html', 'tools/index.html', 'writing/index.html',
    'writing/water/index.html', 'writing/vectors/index.html', 'writing/family/index.html', 'writing/family/life-stories/index.html', 'writing/x/index.html', 'writing/long/index.html']) {
    assert.ok(rels.includes(rel), `${rel} is checked`);
  }
  for (const p of pages) {
    if (p.rel === 'tools/cutrate/app/index.html') continue; // the tool, copied as it is; people share its product page
    assert.ok(p.og.length >= 100 && p.og.length <= 160, `${p.rel}: ${p.og.length} characters: ${p.og}`);
    // The static pages carry og:description only in some cases.
    if (p.text) assert.strictEqual(p.text, p.og, `${p.rel}: both descriptions agree`);
  }
});

test('the Writing description still fits with many series', async () => {
  const names = ['Bridges and Highways', 'Energy Storage', 'Desalination', 'Cartography', 'Music Practice', 'Software'];
  const series = new Map(names.map((name, i) => [`s${i}`, { id: `s${i}`, name, description: 'About it.', order: i }]));
  const pages = await sectionDescriptions(names.map((_, i) => art(`s${i}`, 'one')), series);
  fits(pages.find((p) => p.rel === 'writing/index.html').og);
});

(async () => {
  let failed = 0;
  for (const t of tests) {
    try {
      await t.fn();
      console.log(`  ok  ${t.name}`);
    } catch (err) {
      failed += 1;
      console.log(`  FAIL ${t.name}\n       ${err.message.split('\n').join('\n       ')}`);
    }
  }
  for (const dir of tmpRoots) fs.rmSync(dir, { recursive: true, force: true });
  if (failed) {
    console.error(`pages: ${failed} of ${tests.length} failed`);
    process.exit(1);
  }
  console.log(`pages tests passed (${tests.length})`);
})();

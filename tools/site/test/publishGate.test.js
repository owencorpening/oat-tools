'use strict';

// Proves the publish gate: unpublished text never reaches the build output.
//
// Every fixture is made up here, in a throwaway git repo. No real article or
// draft is used, because this repo is public. Each "CANARY_" string marks
// text that must never appear in the output.

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');
const { selectPublished, GateError } = require('../lib/gate');
const { writeSite } = require('../lib/writeSite');

const BUILD = path.join(__dirname, '..', 'build-site.js');
const tmpRoots = [];

function tmpDir(prefix) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  tmpRoots.push(dir);
  return dir;
}

function makeRepo() {
  const dir = tmpDir('oat-gate-repo-');
  const git = (...args) => execFileSync('git', ['-C', dir, ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: 'Test', GIT_AUTHOR_EMAIL: 'test@example.invalid',
      GIT_COMMITTER_NAME: 'Test', GIT_COMMITTER_EMAIL: 'test@example.invalid'
    }
  });
  git('init', '-q', '-b', 'main');
  git('config', 'commit.gpgsign', 'false');
  git('config', 'tag.gpgsign', 'false');
  return {
    dir,
    git,
    write(rel, content) {
      const full = path.join(dir, rel);
      fs.mkdirSync(path.dirname(full), { recursive: true });
      fs.writeFileSync(full, content);
    },
    commit(msg) {
      git('add', '-A');
      git('commit', '-q', '-m', msg);
    },
    tag(name) {
      git('tag', name);
    }
  };
}

function article(fields, body) {
  const header = Object.entries(fields)
    .filter(([, v]) => v !== undefined)
    .map(([k, v]) => `${k}: "${v}"`)
    .join('\n');
  return `---\n${header}\n---\n\n${body}\n`;
}

function good(slug, extra = {}) {
  return {
    title: `Title ${slug}`,
    text_status: 'published',
    published: '2025-11-12',
    slug,
    type: 'substack-article',
    ...extra
  };
}

function allFiles(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...allFiles(full));
    else out.push(full);
  }
  return out;
}

function assertNoCanary(outDir) {
  for (const file of allFiles(outDir)) {
    const text = fs.readFileSync(file, 'utf8');
    const m = /CANARY_[A-Z_]+/.exec(text);
    assert.strictEqual(m, null, `${path.relative(outDir, file)} contains ${m && m[0]}`);
  }
}

function assertGateFails(repo, expected) {
  assert.throws(
    () => selectPublished(repo.dir),
    (err) => err instanceof GateError && err.problems.some((p) => expected.test(p)),
    `expected the gate to fail with ${expected}`
  );
}

const noFetch = () => { throw new Error('no network in this test'); };

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

// ---------------------------------------------------------------------------

test('only tagged, published articles reach the output; drafts never do', async () => {
  const repo = makeRepo();

  // A: published twice. The older version and later main edits must not leak.
  repo.write('substack-published/water/a.md',
    article(good('part-01', { series: 'water', substack_url: 'https://owencorpening.substack.com/p/part-one' }),
      'Old text CANARY_SUPERSEDED_VERSION'));
  repo.commit('a v0');
  repo.tag('pub/water/part-01/2025-01-01');
  repo.write('substack-published/water/a.md',
    article(good('part-01', { series: 'water', substack_url: 'https://owencorpening.substack.com/p/part-one' }),
      'Published text of part one.'));
  repo.commit('a v1');
  repo.tag('pub/water/part-01/2025-02-01');

  // B: no series field, so the default series (vectors); tagged with the
  // old pub/standalone/ prefix, which still counts.
  repo.write('substack-published/standalone/b.md', article(good('b-essay'), 'Standalone essay text.'));
  repo.commit('b');
  repo.tag('pub/standalone/b-essay/2025-03-01');

  // F: tagged, then unpublished on main.
  repo.write('substack-published/water/f.md',
    article(good('part-02', { series: 'water' }), 'CANARY_UNPUBLISHED_LATER'));
  repo.commit('f');
  repo.tag('pub/water/part-02/2025-03-02');
  repo.write('substack-published/water/f.md',
    article(good('part-02', { series: 'water', text_status: 'drafting' }), 'CANARY_UNPUBLISHED_LATER'));
  repo.commit('unpublish f');

  // Drafts and notes in every risky place, none tagged.
  repo.write('substack-unpublished/water/c.md',
    article(good('part-03', { series: 'water', text_status: 'drafting' }), 'CANARY_DRAFT'));
  repo.write('substack-published/water/d.md',
    article(good('part-04', { series: 'water' }), 'CANARY_MARKED_BUT_UNTAGGED'));
  repo.write('corrections/part-10-draft.md', '# Notes\n\nCANARY_CORRECTIONS_NOTES\n');
  repo.write('content-inventory.md', '| Part X | CANARY_INVENTORY_TITLE | draft |\n');

  // Later edit to A on main, after its newest tag.
  repo.write('substack-published/water/a.md',
    article(good('part-01', { series: 'water', substack_url: 'https://owencorpening.substack.com/p/part-one' }),
      'Published text of part one. CANARY_EDIT_AFTER_TAG'));
  repo.commit('drafts, notes and an untagged edit');
  repo.tag('baseline-2026-10'); // not a pub/ tag: ignored

  const articles = selectPublished(repo.dir);
  assert.deepStrictEqual(articles.map((a) => `${a.series}/${a.slug}`), ['vectors/b-essay', 'water/part-01']);

  const out = path.join(tmpDir('oat-gate-out-'), 'site');
  await writeSite(articles, out, { series: new Map([['vectors', { id: 'vectors', name: 'Vectors', description: 'd', order: 2 }], ['water', { id: 'water', name: 'Water', description: 'd', order: 1 }]]), fetchImpl: noFetch });
  const files = allFiles(out).map((f) => path.relative(out, f)).sort();
  assert.deepStrictEqual(files.filter((f) => !f.startsWith('brand/cornerstone/') && !f.startsWith('draftsman/word-panel/')), ['404.html', 'about/index.html', 'brand/apple-touch-icon.png', 'brand/cheatsheets-icon.png', 'brand/cheatsheets-og.png', 'brand/citation-capture-og.png', 'brand/creditline-icon.png', 'brand/creditline-og.png', 'brand/cutrate-icon.png', 'brand/cutrate-og.png', 'brand/draftsman-icon.png', 'brand/fallacy-detector-icon.png', 'brand/fallacy-detector-og.png', 'brand/favicon-32.png', 'brand/oat-mark.png', 'brand/offprint-og.png', 'brand/og-default.png', 'brand/product-row-dark.png', 'brand/product-row-light.png', 'brand/riffkit-icon.png', 'brand/riffkit-og.png', 'brand/search-grid-icon.png', 'brand/search-grid-og.png', 'brand/skillsinator-icon.png', 'brand/skillsinator-og.png', 'index.html', 'products/index.html', 'standalone/b-essay/index.html', 'standalone/index.html', 'style.css', 'tools/cheatsheets/index.html', 'tools/citation-capture/index.html', 'tools/creditline/apple-touch-icon.png', 'tools/creditline/creditline-hero-dark.svg', 'tools/creditline/creditline-hero.svg', 'tools/creditline/favicon.ico', 'tools/creditline/favicon.svg', 'tools/creditline/feedback/index.html', 'tools/creditline/goodbye/index.html', 'tools/creditline/index.html', 'tools/cutrate/app/icons/apple-touch-icon-180.png', 'tools/cutrate/app/icons/favicon-32.png', 'tools/cutrate/app/icons/favicon.ico', 'tools/cutrate/app/icons/favicon.svg', 'tools/cutrate/app/icons/icon-192.png', 'tools/cutrate/app/icons/icon-512.png', 'tools/cutrate/app/icons/icon-maskable-512.png', 'tools/cutrate/app/icons/og-image-1200x630.png', 'tools/cutrate/app/index.html', 'tools/cutrate/app/js/camera.js', 'tools/cutrate/app/js/detector.js', 'tools/cutrate/app/js/main.js', 'tools/cutrate/app/js/report.js', 'tools/cutrate/app/manifest.webmanifest', 'tools/cutrate/app/style.css', 'tools/cutrate/app/sw.js', 'tools/cutrate/apple-touch-icon.png', 'tools/cutrate/cutrate-hero-dark.svg', 'tools/cutrate/cutrate-hero.svg', 'tools/cutrate/favicon.ico', 'tools/cutrate/favicon.svg', 'tools/cutrate/index.html', 'tools/draftsman/accessibility-pack/index.html', 'tools/draftsman/index.html', 'tools/draftsman/privacy/index.html', 'tools/fallacy-detector/index.html', 'tools/fallacy-detector/transcript.js', 'tools/index.html', 'tools/oat-stats/index.html', 'tools/oat-stats/privacy/index.html', 'tools/offprint/apple-touch-icon.png', 'tools/offprint/data.json', 'tools/offprint/favicon.ico', 'tools/offprint/favicon.svg', 'tools/offprint/icon/offprint-icon-dark.svg', 'tools/offprint/icon/offprint-icon-light.svg', 'tools/offprint/index.html', 'tools/riffkit/apple-touch-icon.png', 'tools/riffkit/favicon.ico', 'tools/riffkit/favicon.svg', 'tools/riffkit/index.html', 'tools/riffkit/riffkit-hero.svg', 'tools/search-grid/feedback/index.html', 'tools/search-grid/goodbye/index.html', 'tools/search-grid/index.html', 'tools/search-grid/privacy/index.html', 'tools/sectionmark/demo-poster.jpg', 'tools/sectionmark/demo.mp4', 'tools/sectionmark/index.html', 'tools/skillsinator/apple-touch-icon.png', 'tools/skillsinator/favicon.ico', 'tools/skillsinator/favicon.svg', 'tools/skillsinator/index.html', 'tools/skillsinator/skillsinator-hero-dark.svg', 'tools/skillsinator/skillsinator-hero.svg', 'vectors/b-essay/index.html', 'vectors/index.html', 'w1/index.html', 'water/index.html', 'water/part-01/index.html', 'writing/index.html', 'writing/vectors/b-essay/index.html', 'writing/vectors/index.html', 'writing/water/index.html', 'writing/water/part-01/index.html']);
  assertNoCanary(out);
  const page = fs.readFileSync(path.join(out, 'writing/water/part-01/index.html'), 'utf8');
  assert.ok(page.includes('Published text of part one.'), 'article text is in the page HTML');
});

test('fails when the tagged version is not marked published', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { text_status: 'ready' }), 'CANARY_NOT_PUBLISHED'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /text_status is "ready"/);
});

test('fails when the tagged commit is not on main', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a'), 'ok'));
  repo.commit('a');
  repo.git('checkout', '-q', '-b', 'side');
  repo.write('b.md', article(good('b'), 'CANARY_SIDE_BRANCH'));
  repo.commit('b');
  repo.tag('pub/standalone/b/2025-01-01');
  repo.git('checkout', '-q', 'main');
  assertGateFails(repo, /not on main/);
});

test('fails when a carousel is tagged', () => {
  const repo = makeRepo();
  repo.write('a-carousel.md', article(good('a', { marp: 'true' }), 'CANARY_CAROUSEL'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /carousel/);
});

test('fails when a required field is missing', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { title: undefined }), 'text'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /missing title/);
});

test('fails when cover is not a full image URL', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { cover: 'images/cover.png' }), 'text'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /cover must be a full http\(s\) image URL/);
});

test('fails when a published article links to an unpublished one', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { substack_url: 'https://owencorpening.substack.com/p/a-live' }),
    'See [the next part](https://owencorpening.substack.com/p/secret-draft?r=1gha0n).'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /secret-draft/);
});

test('fails on a reference-style link to an unpublished article', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a'), 'See the next part.[1]\n\n[1]: https://owencorpening.substack.com/p/ref-draft "Next"'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /ref-draft/);
});

test('fails on a placeholder link', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a'), 'See [the report](link).'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  assertGateFails(repo, /placeholder link/);
});

test('allows a series-guide link from a series article, not from a vectors one', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { series: 'water' }), 'See the [series guide](https://owencorpening.substack.com/p/series-guide?r=1gha0n).'));
  repo.write('b.md', article(good('b'), 'See the [series guide](https://owencorpening.substack.com/p/series-guide).'));
  repo.commit('a and b');
  repo.tag('pub/water/a/2025-01-01');
  assert.strictEqual(selectPublished(repo.dir).length, 1);
  repo.tag('pub/vectors/b/2025-01-01');
  assertGateFails(repo, /pub\/vectors\/b\/2025-01-01: links to https:\/\/owencorpening\.substack\.com\/p\/series-guide/);
});

test('allows links between published articles', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { substack_url: 'https://owencorpening.substack.com/p/a-live' }),
    'See [b](https://owencorpening.substack.com/p/b-live?r=1gha0n).'));
  repo.write('b.md', article(good('b', { substack_url: 'https://owencorpening.substack.com/p/b-live' }), 'B.'));
  repo.commit('a and b');
  repo.tag('pub/standalone/a/2025-01-01');
  repo.tag('pub/standalone/b/2025-01-01');
  assert.strictEqual(selectPublished(repo.dir).length, 2);
});

test('accepts a published date with a time, as LinkedIn headers have', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { published: '2026-04-07 14:15', type: 'linkedin-article' }), 'text'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2026-04-07');
  assert.strictEqual(selectPublished(repo.dir)[0].published, '2026-04-07');
});

test('fails on a malformed pub/ tag', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a'), 'text'));
  repo.commit('a');
  repo.tag('pub/Standalone/a');
  assertGateFails(repo, /tag pub\/Standalone\/a: name must be/);
});

test('fails when no file matches the tag', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a'), 'text'));
  repo.commit('a');
  repo.tag('pub/water/a/2025-01-01'); // a.md has no series, so it is standalone
  assertGateFails(repo, /found 0/);
});

test('the build command writes nothing when the gate fails', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a', { text_status: 'drafting' }), 'CANARY_CLI'));
  repo.commit('a');
  repo.tag('pub/standalone/a/2025-01-01');
  const out = path.join(tmpDir('oat-gate-out-'), 'site');
  const run = spawnSync(process.execPath, [BUILD, '--content', repo.dir, '--out', out], { encoding: 'utf8' });
  assert.strictEqual(run.status, 1, 'build exits with an error');
  assert.ok(!fs.existsSync(out), 'no output directory is created');
  assert.ok(!/CANARY_/.test(run.stdout), 'build log does not print draft text');
});

test('the build refuses a non-empty output directory', async () => {
  const out = tmpDir('oat-gate-out-');
  fs.writeFileSync(path.join(out, 'stale.html'), 'CANARY_STALE_PAGE');
  await assert.rejects(() => writeSite([], out), /not empty/);
});
test('a same-day .1 re-tag beats the plain date tag', () => {
  const repo = makeRepo();
  repo.write('substack-published/water/a.md', article(good('a', { series: 'water' }), 'Old text.'));
  repo.commit('a v0');
  repo.tag('pub/water/a/2025-01-01');
  repo.write('substack-published/water/a.md', article(good('a', { series: 'water' }), 'New text.'));
  repo.commit('a v1');
  repo.tag('pub/water/a/2025-01-01.1');
  const [a] = selectPublished(repo.dir);
  assert.strictEqual(a.tag, 'pub/water/a/2025-01-01.1');
});

test('old standalone tags and headers count as vectors; the newest tag wins across both', () => {
  const repo = makeRepo();
  repo.write('a.md', article(good('a'), 'Old text.'));
  repo.write('b.md', article(good('b', { series: 'standalone' }), 'B text.'));
  repo.commit('a v0, b');
  repo.tag('pub/standalone/a/2025-01-01');
  repo.tag('pub/vectors/b/2025-01-01');
  repo.write('a.md', article(good('a'), 'New text.'));
  repo.commit('a v1');
  repo.tag('pub/vectors/a/2025-02-01');
  const articles = selectPublished(repo.dir);
  assert.deepStrictEqual(articles.map((x) => `${x.series}/${x.slug}`), ['vectors/a', 'vectors/b']);
  assert.strictEqual(articles[0].tag, 'pub/vectors/a/2025-02-01');
  assert.ok(articles[0].body.includes('New text.'));
});

test('a moved article builds once, in its new series, with redirects from the old URLs', async () => {
  const repo = makeRepo();
  repo.write('g.md', article(good('genome', { series: 'family' }), 'Genome text.'));
  repo.write('u.md', article(good('code'), 'Code text.'));
  repo.write('v.md', article(good('stays'), 'Stays text.'));
  repo.commit('three pieces');
  repo.tag('pub/family/genome/2025-01-01');
  repo.tag('pub/standalone/code/2025-01-01');
  repo.tag('pub/vectors/stays/2025-01-01');
  repo.write('g.md', article(good('genome', { series: 'science' }), 'Genome text.'));
  repo.write('u.md', article(good('code', { series: 'science' }), 'Code text.'));
  repo.commit('move two pieces to science');
  repo.tag('pub/science/genome/2025-01-01'); // same date as the old tag
  repo.tag('pub/science/code/2025-02-01');

  const articles = selectPublished(repo.dir);
  assert.deepStrictEqual(articles.map((x) => `${x.series}/${x.slug}`), ['science/code', 'science/genome', 'vectors/stays']);
  assert.deepStrictEqual(articles.find((x) => x.slug === 'genome').formerSeries, ['family']);
  assert.deepStrictEqual(articles.find((x) => x.slug === 'code').formerSeries, ['vectors']);

  const out = path.join(tmpDir('oat-gate-out-'), 'site');
  const series = new Map([
    ['vectors', { id: 'vectors', name: 'Vectors', description: 'd', order: 3 }],
    ['science', { id: 'science', name: 'Science', description: 'd', order: 1 }],
    ['family', { id: 'family', name: 'Family', description: 'd', order: 2 }]
  ]);
  await writeSite(articles, out, { series, fetchImpl: noFetch });
  const files = allFiles(out).map((f) => path.relative(out, f)).sort().filter((f) => !f.startsWith('brand/') && !f.startsWith('draftsman/word-panel/'));
  assert.deepStrictEqual(files, ['404.html', 'about/index.html', 'family/genome/index.html', 'family/index.html', 'index.html', 'products/index.html', 'science/code/index.html', 'science/genome/index.html', 'science/index.html', 'standalone/code/index.html', 'standalone/index.html', 'standalone/stays/index.html', 'style.css', 'tools/cheatsheets/index.html', 'tools/citation-capture/index.html', 'tools/creditline/apple-touch-icon.png', 'tools/creditline/creditline-hero-dark.svg', 'tools/creditline/creditline-hero.svg', 'tools/creditline/favicon.ico', 'tools/creditline/favicon.svg', 'tools/creditline/feedback/index.html', 'tools/creditline/goodbye/index.html', 'tools/creditline/index.html', 'tools/cutrate/app/icons/apple-touch-icon-180.png', 'tools/cutrate/app/icons/favicon-32.png', 'tools/cutrate/app/icons/favicon.ico', 'tools/cutrate/app/icons/favicon.svg', 'tools/cutrate/app/icons/icon-192.png', 'tools/cutrate/app/icons/icon-512.png', 'tools/cutrate/app/icons/icon-maskable-512.png', 'tools/cutrate/app/icons/og-image-1200x630.png', 'tools/cutrate/app/index.html', 'tools/cutrate/app/js/camera.js', 'tools/cutrate/app/js/detector.js', 'tools/cutrate/app/js/main.js', 'tools/cutrate/app/js/report.js', 'tools/cutrate/app/manifest.webmanifest', 'tools/cutrate/app/style.css', 'tools/cutrate/app/sw.js', 'tools/cutrate/apple-touch-icon.png', 'tools/cutrate/cutrate-hero-dark.svg', 'tools/cutrate/cutrate-hero.svg', 'tools/cutrate/favicon.ico', 'tools/cutrate/favicon.svg', 'tools/cutrate/index.html', 'tools/draftsman/accessibility-pack/index.html', 'tools/draftsman/index.html', 'tools/draftsman/privacy/index.html', 'tools/fallacy-detector/index.html', 'tools/fallacy-detector/transcript.js', 'tools/index.html', 'tools/oat-stats/index.html', 'tools/oat-stats/privacy/index.html', 'tools/offprint/apple-touch-icon.png', 'tools/offprint/data.json', 'tools/offprint/favicon.ico', 'tools/offprint/favicon.svg', 'tools/offprint/icon/offprint-icon-dark.svg', 'tools/offprint/icon/offprint-icon-light.svg', 'tools/offprint/index.html', 'tools/riffkit/apple-touch-icon.png', 'tools/riffkit/favicon.ico', 'tools/riffkit/favicon.svg', 'tools/riffkit/index.html', 'tools/riffkit/riffkit-hero.svg', 'tools/search-grid/feedback/index.html', 'tools/search-grid/goodbye/index.html', 'tools/search-grid/index.html', 'tools/search-grid/privacy/index.html', 'tools/sectionmark/demo-poster.jpg', 'tools/sectionmark/demo.mp4', 'tools/sectionmark/index.html', 'tools/skillsinator/apple-touch-icon.png', 'tools/skillsinator/favicon.ico', 'tools/skillsinator/favicon.svg', 'tools/skillsinator/index.html', 'tools/skillsinator/skillsinator-hero-dark.svg', 'tools/skillsinator/skillsinator-hero.svg', 'vectors/code/index.html', 'vectors/index.html', 'vectors/stays/index.html', 'writing/family/life-stories/index.html', 'writing/index.html', 'writing/science/code/index.html', 'writing/science/genome/index.html', 'writing/science/index.html', 'writing/vectors/index.html', 'writing/vectors/stays/index.html']);
  const read = (rel) => fs.readFileSync(path.join(out, rel), 'utf8');
  assert.ok(read('family/genome/index.html').includes('url=../../writing/science/genome/'));
  assert.ok(read('family/index.html').includes('url=../writing/"'), 'empty former series redirects to the Writing index');
  assert.ok(read('vectors/code/index.html').includes('url=../../writing/science/code/'));
  assert.ok(read('standalone/code/index.html').includes('url=../../writing/science/code/'));
  assert.ok(read('vectors/stays/index.html').includes('url=../../writing/vectors/stays/'), 'pre-/writing/ address redirects');
  assert.ok(read('science/index.html').includes('url=../writing/science/'));
  assert.ok(read('writing/vectors/index.html').includes('Title stays'), 'remaining series page is still real');
  assert.ok(!read('writing/vectors/index.html').includes('code/'), 'moved piece is not listed in its old series');
  assert.ok(!read('writing/index.html').includes('href="family/"'), 'empty series is not on the Writing index');
  assert.ok(!fs.existsSync(path.join(out, 'writing/family/index.html')), 'empty series gets no page under /writing/');
  assert.deepStrictEqual(fs.readdirSync(path.join(out, 'writing/family')), ['life-stories'], 'only the life stories page, which stands without the series');
});

test('fails when main moves an article to a series it has no tag in yet', () => {
  const repo = makeRepo();
  repo.write('g.md', article(good('genome', { series: 'family' }), 'Genome text.'));
  repo.commit('g');
  repo.tag('pub/family/genome/2025-01-01');
  repo.write('g.md', article(good('genome', { series: 'science' }), 'Genome text.'));
  repo.commit('move on main only');
  assertGateFails(repo, /genome: main puts it in series "science" but it has no pub\/science\/genome/);
});

// ---------------------------------------------------------------------------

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
  console.error(`publishGate: ${failed} of ${tests.length} failed`);
  process.exit(1);
}
console.log(`publishGate tests passed (${tests.length})`);
})();

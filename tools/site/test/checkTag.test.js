'use strict';

// check-tag.js: what the gate would say about a tag that isn't made yet.
// Made-up articles in throwaway git repos, as in publishGate.test.js.

const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');
const { test } = require('node:test');

const CHECK = path.join(__dirname, '..', 'check-tag.js');
const TAG = 'pub/water/part-12/2025-12-29';

function makeRepo(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-check-tag-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const git = (...args) => execFileSync('git', ['-C', dir, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
    '-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false', ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
  git('init', '-q', '-b', 'main');
  const repo = {
    git,
    // An article with a good header, except for `fields`. undefined leaves one out.
    article(file, fields = {}, body = 'Text.\n\n## Sources\n\n- One') {
      const header = { title: 'Part twelve', text_status: 'published', published: '2025-12-29', slug: 'part-12', series: 'water', type: 'substack-article', ...fields };
      const lines = Object.entries(header).filter(([, v]) => v !== undefined).map(([k, v]) => `${k}: "${v}"`);
      fs.writeFileSync(path.join(dir, file), `---\n${lines.join('\n')}\n---\n\n${body}\n`);
    },
    commit() {
      git('add', '-A');
      git('commit', '-q', '-m', 'x');
      return git('rev-parse', 'HEAD');
    },
    // Runs the command, and checks that it changed nothing in the repo.
    check(...args) {
      const state = () => [git('for-each-ref'), git('status', '--porcelain')].join('\n');
      const before = state();
      const words = args.map((a) => (a.endsWith('.md') ? path.join(dir, a) : a));
      const run = spawnSync(process.execPath, [CHECK, ...words, ...(args.includes('--main') ? [] : ['--main', 'main'])], { encoding: 'utf8' });
      assert.equal(state(), before, 'no tag, no commit and no file was made or changed');
      return { status: run.status, said: run.stdout + run.stderr };
    }
  };
  return repo;
}

function refused(run, why) {
  assert.match(run.said, why);
  assert.equal(run.status, 1);
}

test('a good article: the gate takes it', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md');
  const commit = repo.commit();
  const run = repo.check('a.md', TAG);
  assert.equal(run.said, `The gate takes ${TAG} on ${commit.slice(0, 7)}: "Part twelve", published 2025-12-29, water/part-12\n`);
  assert.equal(run.status, 0);
});

test('the placeholder date is refused, as Part XII was on 2026-12-29', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md', { published: 'YYYY-MM-DD' });
  repo.commit();
  refused(repo.check('a.md', TAG), /\(a\.md\): published must be a YYYY-MM-DD date/);
});

test('a missing field is refused', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md', { title: undefined });
  repo.commit();
  refused(repo.check('a.md', TAG), /missing title/);
});

test('the wrong series is refused, on a first tag and on a later one', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md');
  repo.commit();
  refused(repo.check('a.md', 'pub/science/part-12/2025-12-29'), /main puts it in series "water"/);
  // With a good tag already there, the gate itself passes and drops the wrong one.
  repo.git('tag', TAG);
  refused(repo.check('a.md', 'pub/science/part-12/2025-12-30'), /the gate would ignore it/);
});

test('a commit that isn\'t on main is refused', (t) => {
  const repo = makeRepo(t);
  repo.article('b.md', { slug: 'other' });
  repo.commit();
  repo.git('switch', '-q', '-c', 'side');
  repo.article('a.md');
  repo.commit();
  refused(repo.check('a.md', TAG), /tagged commit is not on main/);
});

test('it reads the commit, not the file on disk, and says when they differ', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md', { published: 'YYYY-MM-DD' });
  const old = repo.commit();
  repo.article('a.md');
  const run = repo.check('a.md', TAG);
  refused(run, /published must be a YYYY-MM-DD date/);
  assert.match(run.said, /a\.md on disk differs from the commit/);
  repo.commit();
  assert.equal(repo.check('a.md', TAG).status, 0);
  refused(repo.check('a.md', TAG, '--commit', old), /published must be a YYYY-MM-DD date/);
});

test('a tag that is there already, an older one and a badly named one are refused', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md');
  repo.commit();
  repo.git('tag', TAG);
  refused(repo.check('a.md', TAG), /already exists/);
  refused(repo.check('a.md', 'pub/water/part-12/2025-12-01'), /the gate would ignore it/);
  refused(repo.check('a.md', 'pub/water/part-12/today'), /name must be pub\//);
  assert.equal(repo.check('a.md', `${TAG}.1`).status, 0);
});

test('a tag for another article than the one named is refused', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md');
  repo.article('b.md', { slug: 'other' });
  repo.commit();
  refused(repo.check('b.md', TAG), /is for a\.md, not b\.md/);
});

test('two articles that link to each other pass together, and not alone', (t) => {
  const repo = makeRepo(t);
  const link = (slug) => `See [the other](https://owencorpening.substack.com/p/${slug}).\n\n## Sources\n\n- One`;
  repo.article('a.md', { substack_url: 'https://owencorpening.substack.com/p/a-live' }, link('b-live'));
  repo.article('b.md', { slug: 'other', substack_url: 'https://owencorpening.substack.com/p/b-live' }, link('a-live'));
  repo.commit();
  refused(repo.check('a.md', TAG), /b-live, which is not a published article/);
  assert.equal(repo.check('a.md', TAG, 'b.md', 'pub/water/other/2025-12-29').status, 0);
});

test('wrong use is status 2', (t) => {
  const repo = makeRepo(t);
  repo.article('a.md');
  repo.commit();
  for (const args of [[], ['a.md'], ['gone.md', TAG], ['a.md', TAG, '--commit', 'nowhere'], ['a.md', TAG, '--push', 'x']]) {
    assert.equal(repo.check(...args).status, 2, args.join(' '));
  }
});

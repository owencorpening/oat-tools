'use strict';

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { sort } = require('./find-tests');

const problemsOf = (files, notTests = {}) => sort(Object.keys(files), f => files[f], notTests).problems;

test('finds both kinds, wherever they are', () => {
  const files = ['a/x.test.js', 'b/c/test_y.py', 'b/test_data.json', 'src/latest.js', 'README.md'];
  assert.deepStrictEqual(sort(files, () => '', {}), {
    tests: [{ file: 'a/x.test.js', kind: 'js' }, { file: 'b/c/test_y.py', kind: 'py' }], problems: [],
  });
});

test('a test the runner would skip is a problem', () => {
  for (const file of ['a/test/thing.js', 'a/thing_test.py', 'a/thing.spec.ts', 'a/test-thing.js', 'a/thingTest.js', 'a/thing.test.sh', 'tests/helper.py']) {
    assert.strictEqual(problemsOf({ [file]: '' }).length, 1, file);
  }
  assert.strictEqual(problemsOf({ 'a/checks.js': "const test = require('node:test');" }).length, 1);
  assert.strictEqual(problemsOf({ 'bin/checks': '#!/usr/bin/env python3\nimport unittest\n' }).length, 1);
  assert.deepStrictEqual(problemsOf({ 'a/latest.js': '', 'a/contest.py': '', 'a/protest.sh': '', 'test/notes.md': 'import unittest' }), []);
});

test('a listed exception must still exist', () => {
  assert.deepStrictEqual(problemsOf({ 'test/fake.js': '' }, { 'test/fake.js': 'a stand-in' }), []);
  assert.match(problemsOf({}, { 'test/fake.js': 'a stand-in' })[0], /doesn't exist/);
});

// The runner in a small repo of its own.
function repo(t, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-runner-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const own = path.join(root, 'tools/run-tests');
  fs.cpSync(__dirname, own, { recursive: true, filter: f => !f.endsWith('.test.js') });
  const finder = path.join(own, 'find-tests.js');
  fs.writeFileSync(finder, fs.readFileSync(finder, 'utf8').replace(/const NOT_TESTS = \{[^}]*\}/, 'const NOT_TESTS = {}'));
  for (const [name, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, name)), { recursive: true });
    fs.writeFileSync(path.join(root, name), text);
  }
  assert.strictEqual(spawnSync('git', ['init', '-q'], { cwd: root }).status, 0);
  return (...args) => {
    const env = { ...process.env, MY_TOKEN: 'secret' };
    delete env.INIT_CWD;
    const run = spawnSync(process.execPath, [path.join(own, 'run-tests.js'), ...args], { cwd: root, encoding: 'utf8', env });
    return { status: run.status, text: run.stdout + run.stderr };
  };
}

const PY = body => `import unittest\nclass T(unittest.TestCase):\n    ${body}\n`;

test('reports every failure of both kinds, and passes when they are gone', t => {
  const run = repo(t, {
    'a/one.test.js': "throw new Error('js broke');", 'a/two.test.js': '', 'b/test_three.py': PY("def test_x(self): self.fail('py broke')"),
    'b/test_empty.py': 'x = 1\n', 'c/four.test.js': 'process.exit(3);',
  });
  const all = run();
  assert.strictEqual(all.status, 1);
  assert.match(all.text, /js broke/);
  assert.match(all.text, /py broke/);
  assert.match(all.text, /1 passed, 4 failed/);
  assert.match(all.text, /test_empty\.py: .*no tests/);
  assert.strictEqual(run('a/two.test.js').status, 0);
  assert.match(run('a').text, /1 passed, 1 failed/);
  const none = run('nowhere');
  assert.strictEqual(none.status, 1);
  assert.match(none.text, /no tests at nowhere/);
});

test('a skipped file fails the run, a skipped test is printed with its reason', t => {
  const good = { 'a/x.test.js': "require('node:test')('needs Chrome', { skip: 'no Chrome here' }, () => {});", 'p/__init__.py': '', 'p/test_y.py': PY("@unittest.skip('no song here')\n    def test_x(self): pass") };
  const run = repo(t, good);
  const { status, text } = run();
  assert.strictEqual(status, 0, text);
  assert.match(text, /skipped: .*no Chrome here/);
  assert.match(text, /skipped: .*no song here/);
  const guarded = repo(t, { ...good, 'a/forgotten.spec.js': '' })();
  assert.strictEqual(guarded.status, 1);
  assert.match(guarded.text, /FAIL a\/forgotten\.spec\.js looks like a test/);
});

test('tests see no home, no tokens and no network, even if they hide it', t => {
  const run = repo(t, {
    'a/sealed.test.js': "const a = require('assert'); a.deepStrictEqual(require('fs').readdirSync(require('os').homedir()), []); a.strictEqual(process.env.MY_TOKEN, undefined);",
    'a/local.test.js': "const s = require('http').createServer((q, r) => r.end('hi')).listen(0, '127.0.0.1', async () => { const r = await fetch('http://127.0.0.1:' + s.address().port); if (await r.text() !== 'hi') process.exit(1); s.close(); s.closeAllConnections(); });",
    'b/fetch.test.js': "fetch('https://live.example/').catch(() => {});",
    'b/get.test.js': "require('https').get('https://live2.example/').on('error', () => {});",
    'b/test_url.py': PY('def test_x(self):\n        import http.client\n        try: http.client.HTTPConnection("live3.example").request("GET", "/")\n        except OSError: pass'),
  });
  assert.strictEqual(run('a').status, 0, run('a').text);
  const { text } = run('b');
  for (const host of ['live.example', 'live2.example', 'live3.example']) assert.match(text, new RegExp(`tried to reach ${host}`));
});

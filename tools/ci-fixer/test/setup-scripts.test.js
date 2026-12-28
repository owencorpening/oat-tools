'use strict';
// install-callers.sh and set-claude-token.sh tests. Stand-ins for gh and
// secret-tool come first in PATH, answer from a made-up GitHub in one file, and
// log what they were given. Nothing contacts GitHub or the keyring.

const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

// CI_FIXER_DIR runs the tests against another copy of the scripts.
const SCRIPTS = process.env.CI_FIXER_DIR || path.join(__dirname, '..');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ci-fixer-setup-'));
test.after(() => fs.rmSync(root, { recursive: true, force: true }));
const bin = path.join(root, 'bin');
fs.mkdirSync(bin);
const standIn = (name, text) => fs.writeFileSync(path.join(bin, name), text, { mode: 0o755 });

const CALLER = '.github/workflows/fix-failed-build.yml';
const FIXER = '.github/workflows/ci-fixer.yml';
const TOKEN = 'sk-ant-oat01-MadeUpForTheTests_0123456789';

// $WORLD: { repos: { name: { branch, workflows, files, fail: { step: status } } }, fail }.
// Like the real gh, an API error's JSON goes to stdout, unfiltered by -q, with a line on stderr and exit 1.
standIn('gh', `#!/usr/bin/env node
const fs = require('fs'), { spawnSync } = require('child_process');
const args = process.argv.slice(2);
const world = JSON.parse(fs.readFileSync(process.env.WORLD, 'utf8'));
const log = more => fs.appendFileSync(process.env.LOG, JSON.stringify({ cmd: 'gh', args, env: process.env, ...more }) + '\\n');
const refuse = status => {
  const message = status === 404 ? 'Not Found' : 'Server Error';
  process.stdout.write(JSON.stringify({ message, documentation_url: 'https://docs.github.com/rest', status: String(status) }));
  console.error('gh: ' + message + ' (HTTP ' + status + ')');
  process.exit(1);
};
const answer = body => {
  const q = args.indexOf('-q');
  const r = spawnSync('jq', ['-r', q < 0 ? '.' : args[q + 1]], { input: JSON.stringify(body), encoding: 'utf8' });
  process.stdout.write(r.stdout); process.stderr.write(r.stderr);
  process.exit(r.status ? 1 : 0);
};
if (args[0] === 'repo' && args[1] === 'list') {
  log();
  if (world.fail) refuse(world.fail);
  answer(Object.entries(world.repos).map(([name, r]) => ({ name, isFork: !!r.fork, isArchived: !!r.archived })));
}
if (args[0] === 'secret') {
  const input = fs.readFileSync(0, 'utf8');
  log({ input });
  const repo = args[args.indexOf('-R') + 1].split('/')[1];
  if ((world.repos[repo].fail || {}).secret) refuse(403);
  world.repos[repo].secret = input;
  fs.writeFileSync(process.env.WORLD, JSON.stringify(world));
  console.log('Set Actions secret for ' + repo);
  process.exit(0);
}
log();
if (args[0] !== 'api') process.exit(9);
const [, , name, ...rest] = args.find(a => a.startsWith('repos/')).split('?')[0].split('/');
const repo = world.repos[name];
if (!repo) refuse(404);
const fail = repo.fail || {};
const step = rest.join('/');
if (!step) fail.repo ? refuse(fail.repo) : answer({ default_branch: repo.branch || 'main' });
if (step === 'actions/workflows') {
  if (fail.workflows) refuse(fail.workflows);
  answer({ workflows: args.includes('--paginate') ? repo.workflows : repo.workflows.slice(0, 30) });
}
const file = step.replace(/^contents\\//, '');
const files = repo.files = repo.files || {};
const sha = text => require('crypto').createHash('sha1').update(text).digest('hex');
if (!args.includes('PUT')) {
  if (fail.contents) refuse(fail.contents);
  if (files[file] === undefined) refuse(404);
  answer({ sha: sha(files[file]), content: Buffer.from(files[file]).toString('base64').replace(/.{60}/g, '$&\\n') + '\\n' });
}
const field = f => (args.find(a => a.startsWith(f + '=')) || '').slice(f.length + 1);
if (fail.put) refuse(fail.put);
if (field('sha') !== (files[file] === undefined ? '' : sha(files[file]))) refuse(409);
files[file] = Buffer.from(field('content'), 'base64').toString('utf8');
repo.commits = [...(repo.commits || []), { file, branch: field('branch'), message: field('message') }];
fs.writeFileSync(process.env.WORLD, JSON.stringify(world));
answer({ commit: { sha: 'abcdef0123' } });
`);
standIn('secret-tool', `#!/usr/bin/env node
const fs = require('fs');
const args = process.argv.slice(2);
const input = args[0] === 'store' ? fs.readFileSync(0, 'utf8') : '';
fs.appendFileSync(process.env.LOG, JSON.stringify({ cmd: 'secret-tool', args, env: process.env, input }) + '\\n');
if (args[0] === 'store') process.exit(process.env.NO_KEYRING ? 1 : 0);
if (!process.env.KEPT) process.exit(1);
process.stdout.write(process.env.KEPT);
`);

let n = 0;
const wf = (name, file = name.toLowerCase().replace(/\W+/g, '-') + '.yml') => ({ name, path: file.includes('/') ? file : '.github/workflows/' + file });
function run(script, world, args, { env = {}, input = '', bash = [] } = {}) {
  const dir = path.join(root, `r${++n}`);
  for (const d of ['home', 'tmp', 'cwd']) fs.mkdirSync(path.join(dir, d), { recursive: true });
  const WORLD = path.join(dir, 'world.json'), LOG = path.join(dir, 'log.jsonl');
  fs.writeFileSync(WORLD, JSON.stringify(world));
  fs.writeFileSync(LOG, '');
  const r = spawnSync('bash', [...bash, path.join(SCRIPTS, script), ...args], {
    cwd: path.join(dir, 'cwd'), encoding: 'utf8', input,
    env: { PATH: bin + path.delimiter + process.env.PATH, HOME: path.join(dir, 'home'), TMPDIR: path.join(dir, 'tmp'), WORLD, LOG, ...env },
  });
  const left = ['home', 'tmp', 'cwd'].flatMap(d => fs.readdirSync(path.join(dir, d)));
  return { status: r.status, out: r.stdout, err: r.stderr, left, repos: JSON.parse(fs.readFileSync(WORLD, 'utf8')).repos,
    calls: fs.readFileSync(LOG, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l)) };
}

// --- install-callers.sh ---
const install = (repos, ...args) => run('install-callers.sh', { repos }, args);
const writes = r => r.calls.filter(c => c.args.includes('PUT') || c.args.includes('-X') || c.args.includes('--method'));
// The names a caller watches. JSON strings are YAML strings, so this reads the list as YAML would.
const watched = text => JSON.parse(text.match(/^    workflows: (\[.*\])$/m)[1]);
const installed = (repos, ...names) => install(repos, ...names).repos; // the same GitHub after a first run

test('--dry-run prints the caller and writes nothing, wherever it stands', () => {
  for (const args of [['--dry-run', 'a'], ['a', '--dry-run'], ['a', '--dry-run', 'b']]) {
    const r = install({ a: { workflows: [wf('CI')] }, b: { workflows: [wf('Site')] } }, ...args);
    assert.strictEqual(r.status, 0, r.err);
    assert.match(r.out, /^== a\n[\s\S]*workflows: \["CI"\]/);
    assert.deepStrictEqual(writes(r), []);
    assert.strictEqual(r.repos.a.files, undefined);
  }
});

test('an unknown option, an owner in the name or no repo stops it before anything is asked or written', () => {
  for (const args of [[], ['--dry-run'], ['a', '--dryrun'], ['-n', 'a'], ['a', 'owencorpening/a'], ['a', '..'], ['a', '']]) {
    const r = install({ a: { workflows: [wf('CI')] } }, ...args);
    assert.strictEqual(r.status, 2, args.join(' '));
    assert.match(r.err, /usage/);
    assert.deepStrictEqual(r.calls, []);
  }
});

test('a new caller goes to the default branch; the second run commits nothing', () => {
  const world = { a: { branch: 'trunk', workflows: [wf('CI'), wf('Site')] } };
  const first = install(world, 'a');
  assert.strictEqual(first.status, 0, first.err);
  assert.match(first.out, /a: committed abcdef0 to trunk/);
  assert.deepStrictEqual(first.repos.a.commits.map(c => [c.file, c.branch]), [[CALLER, 'trunk']]);
  assert.deepStrictEqual(watched(first.repos.a.files[CALLER]), ['CI', 'Site']);

  // GitHub now lists the caller too, and may list the others in another order.
  const again = install({ a: { ...first.repos.a, workflows: [wf('Site'), wf('Fix failed build', CALLER), wf('CI')] } }, 'a');
  assert.strictEqual(again.status, 0, again.err);
  assert.match(again.out, /a: up to date/);
  assert.deepStrictEqual(writes(again), []);
});

test('a renamed workflow is a new commit', () => {
  const { a } = installed({ a: { workflows: [wf('CI')] } }, 'a');
  const r = install({ a: { ...a, workflows: [wf('Tests', 'ci.yml')] } }, 'a');
  assert.strictEqual(r.status, 0, r.err);
  assert.strictEqual(r.repos.a.commits.length, 2);
  assert.deepStrictEqual(watched(r.repos.a.files[CALLER]), ['Tests']);
});

test('skipped repos and workflows stay out', () => {
  const r = install({ 'oat-web': { workflows: [wf('CI')] }, 'OAT-Web': { workflows: [wf('CI')] }, none: { workflows: [wf('Dependabot Updates', 'dynamic/dependabot/dependabot-updates')] },
    a: { workflows: [wf('CI'), wf('CI fixer', 'other.yml'), wf('Reusable', FIXER), wf('Fix failed build', CALLER),
      wf('Check live site'), wf('Dependency graph', 'dynamic/dependabot/update-graph'), wf('pages-build-deployment', 'dynamic/pages/pages-build-deployment')] } },
  'oat-web', 'OAT-Web', 'none', 'a');
  assert.strictEqual(r.status, 0, r.err);
  assert.match(r.out, /oat-web: skipped[\s\S]*OAT-Web: skipped[\s\S]*none: no workflows to watch/);
  assert.deepStrictEqual(watched(r.repos.a.files[CALLER]), ['CI', 'pages-build-deployment', 'pages build and deployment']);
  assert.strictEqual(writes(r).length, 1);
});

test('odd workflow names are watched exactly, and all of them past the first page', () => {
  const odd = ['Say "hi"', 'back\\slash \\n', 'a: b # c', "it's, [x]", '$(touch pwned) `id` $HOME ${{ x }}', '100% s', '日本 🚀', '- *', '.github/workflows/unnamed.yml', 'tab\there'];
  const many = Array.from({ length: 40 }, (_, i) => 'Job ' + i);
  const r = install({ a: { workflows: [...odd, ...many].map((name, i) => wf(name, `w${i}.yml`)) } }, 'a');
  assert.strictEqual(r.status, 0, r.err);
  assert.deepStrictEqual(watched(r.repos.a.files[CALLER]).sort(), [...odd, ...many].sort());
  assert.match(r.repos.a.files[CALLER], /run_id: \$\{\{ github\.event\.workflow_run\.id \}\}/);
  assert.deepStrictEqual(r.left, []);
  assert.match(install(r.repos, 'a').out, /up to date/);
});

test('an error on one repo is reported, writes nothing there, and the others still get theirs', () => {
  const ci = [wf('CI')];
  for (const step of ['workflows', 'repo', 'contents', 'put']) {
    const { bad } = installed({ bad: { workflows: [wf('Old')] } }, 'bad');
    const r = install({ bad: { ...bad, workflows: ci, fail: { [step]: 502 } }, good: { workflows: ci } }, 'bad', 'good');
    assert.strictEqual(r.status, 1, step);
    assert.match(r.err, /^bad: .*(nothing written|refused)/m, step);
    assert.match(r.err, /Not done: bad$/m, step);
    assert.doesNotMatch(r.out, /bad: (no workflows|committed|up to date)/, step);
    assert.strictEqual(r.repos.bad.commits.length, 1, step);
    assert.deepStrictEqual(watched(r.repos.good.files[CALLER]), ['CI'], step);
  }
  assert.strictEqual(install({}, 'gone').status, 1);
  assert.strictEqual(install({ a: { workflows: ci, fail: { workflows: 502 } } }, '--dry-run', 'a').status, 1);
});

test('the fixer’s own file, or any file this script didn’t write, isn’t overwritten', () => {
  const fixer = fs.readFileSync(path.join(__dirname, '../../..', FIXER), 'utf8');
  const both = install({ 'oat-tools': { workflows: [wf('CI'), wf('CI fixer', FIXER)], files: { [FIXER]: fixer } } }, 'oat-tools');
  assert.strictEqual(both.status, 0, both.err);
  assert.strictEqual(both.repos['oat-tools'].files[FIXER], fixer);
  assert.deepStrictEqual(both.repos['oat-tools'].commits.map(c => c.file), [CALLER]);

  // The fixer back at the caller's path, as on 2026-11-27, or someone's own workflow.
  for (const text of [fixer, 'name: Fix failed build\non: push\n']) {
    const r = install({ a: { workflows: [wf('CI')], files: { [CALLER]: text } } }, 'a');
    assert.strictEqual(r.status, 1);
    assert.match(r.err, /a: .*wasn't written by this script, left alone/);
    assert.deepStrictEqual(writes(r), []);
    assert.strictEqual(r.repos.a.files[CALLER], text);
  }
});

test('the caller in this repo is what the script writes', () => {
  const text = fs.readFileSync(path.join(__dirname, '../../..', CALLER), 'utf8');
  const r = install({ a: { workflows: watched(text).filter(w => w !== 'pages build and deployment').map((w, i) => wf(w, `w${i}.yml`)), files: { [CALLER]: text } } }, 'a');
  assert.match(r.out, /a: up to date/, r.err);
});

// --- set-claude-token.sh ---
const store = (repos, args, options = {}) => run('set-claude-token.sh', { repos, fail: options.fail }, args, { input: TOKEN + '\n', ...options });
const holders = r => Object.keys(r.repos).filter(k => r.repos[k].secret === TOKEN);
// Never shown, an argument, in another program's environment, or in a file.
function hidden(r) {
  assert.ok(!(r.out + r.err).includes(TOKEN.slice(12)), 'printed');
  for (const c of r.calls) {
    assert.ok(!JSON.stringify(c.args).includes(TOKEN.slice(12)), 'an argument of ' + c.cmd);
    assert.ok(!Object.entries(c.env).some(([k, v]) => k !== 'KEPT' && v.includes(TOKEN.slice(12))), 'in the environment of ' + c.cmd);
  }
  assert.deepStrictEqual(r.left, [], 'a file left behind');
}
const ci = [wf('CI')];

test('the token goes to gh and the keyring on stdin, and nowhere else', () => {
  const r = store({ a: { workflows: ci }, b: { workflows: ci } }, ['a', 'b']);
  assert.strictEqual(r.status, 0, r.err);
  assert.deepStrictEqual(holders(r), ['a', 'b']);
  assert.strictEqual(r.calls.find(c => c.args[0] === 'store').input, TOKEN);
  assert.match(r.out, /Got an OAuth token \(sk-ant-oat\.\.\., 41 characters\)/);
  hidden(r);
});

test('it stays hidden with bash -x, and when the caller exports a variable of the same name', () => {
  for (const options of [{ bash: ['-x'] }, { bash: ['-a'] }, { env: { token: 'old' } }]) {
    const r = store({ a: { workflows: ci } }, ['a'], options);
    assert.deepStrictEqual(holders(r), ['a'], r.err);
    hidden(r);
  }
});

test('it isn’t shown when pasted at a real terminal', () => {
  // Waits for the script to turn the terminal's echo off, then types.
  const dir = path.join(root, 'tty');
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, 'w.json'), JSON.stringify({ repos: { a: { workflows: ci } } }));
  const r = spawnSync('python3', ['-I', '-c', `
import os, pty, sys, termios, time
pid, fd = pty.fork()
if pid == 0: os.execvp('bash', ['bash', sys.argv[1], 'a'])
for _ in range(400):
    if not termios.tcgetattr(fd)[3] & termios.ECHO: break
    time.sleep(0.05)
else: sys.exit('echo was never turned off')
os.write(fd, sys.argv[2].encode() + b'\\r')
out = b''
try:
    while True:
        part = os.read(fd, 4096)
        if not part: break
        out += part
except OSError: pass
sys.stdout.write(out.decode())
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
`, path.join(SCRIPTS, 'set-claude-token.sh'), TOKEN], { encoding: 'utf8',
    env: { PATH: bin + path.delimiter + process.env.PATH, HOME: dir, WORLD: path.join(dir, 'w.json'), LOG: path.join(dir, 'l.jsonl') } });
  assert.strictEqual(r.status, 0, r.stdout + r.stderr);
  assert.match(r.stdout, /set in a/);
  assert.ok(!r.stdout.includes(TOKEN.slice(12)));
});

test('a failed step is reported, keeps the token hidden, and the other repos still get it', () => {
  const r = store({ a: { workflows: ci }, bad: { workflows: ci, fail: { secret: 403 } }, c: { workflows: ci } }, ['a', 'bad', 'c'], { env: { NO_KEYRING: '1' } });
  assert.strictEqual(r.status, 1);
  assert.deepStrictEqual(holders(r), ['a', 'c']);
  assert.match(r.err, /Couldn't keep it in the keyring/);
  assert.match(r.err, /Not done: bad\./);
  assert.doesNotMatch(r.out, /Done\.|set in bad/);
  hidden(r);
});

test('with no names it finds the repos with workflows, and says which it couldn’t check', () => {
  const repos = { a: { workflows: ci }, fork: { workflows: ci, fork: true }, old: { workflows: ci, archived: true }, empty: { workflows: [] },
    bot: { workflows: [wf('Dependabot', 'dynamic/dependabot/update-graph')] } };
  const all = store(repos, []);
  assert.strictEqual(all.status, 0, all.err);
  assert.deepStrictEqual(holders(all), ['a']);

  const some = store({ ...repos, unsure: { workflows: ci, fail: { workflows: 502 } } }, []);
  assert.strictEqual(some.status, 1);
  assert.deepStrictEqual(holders(some), ['a']);
  assert.match(some.err, /left out: unsure[\s\S]*Not done: unsure\./);

  const none = store(repos, [], { fail: 502 });
  assert.strictEqual(none.status, 1);
  assert.match(none.err, /Couldn't list the repos/);
  assert.deepStrictEqual(holders(none), []);
});

test('the kept token is used without asking; --new asks, wherever it stands', () => {
  const kept = store({ a: { workflows: ci } }, ['a'], { env: { KEPT: TOKEN }, input: '' });
  assert.deepStrictEqual([kept.status, holders(kept)], [0, ['a']]);
  assert.ok(!kept.calls.some(c => c.args[0] === 'store'));
  hidden(kept);
  for (const args of [['--new', 'a'], ['a', '--new']]) {
    const r = store({ a: { workflows: ci } }, args, { env: { KEPT: 'sk-ant-oat01-old' } });
    assert.deepStrictEqual([r.status, holders(r)], [0, ['a']], r.err);
  }
});

test('a token on the command line, a wrong one, or none: refused, nothing stored, not repeated', () => {
  for (const [args, input, says] of [[[TOKEN], '', /looks like a token/], [['a', '--token=' + TOKEN], '', /looks like a token/], [['--nwe', 'a'], TOKEN, /usage/],
    [['a'], TOKEN.replace('oat', 'api'), /doesn't look like/], [['a'], '', /No token entered/]]) {
    const r = store({ a: { workflows: ci } }, args, { input });
    assert.notStrictEqual(r.status, 0);
    assert.match(r.err, says);
    assert.ok(!r.calls.some(c => ['secret', 'store'].includes(c.args[0])));
    hidden(r);
  }
});

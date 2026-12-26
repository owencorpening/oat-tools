'use strict';
// triage.sh and apply.sh tests. Stand-ins for gh, curl and sleep come first in
// PATH and answer from made-up files; the repo and its remote are temporary
// folders. Nothing contacts GitHub.

const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

// CI_FIXER_DIR runs the tests against another copy of the scripts.
const SCRIPTS = process.env.CI_FIXER_DIR || path.join(__dirname, '..');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ci-fixer-'));
test.after(() => fs.rmSync(root, { recursive: true, force: true }));

const bin = path.join(root, 'bin');
fs.mkdirSync(bin);
const standIn = (name, text) => fs.writeFileSync(path.join(bin, name), text, { mode: 0o755 });

// Like the real gh: an API error's JSON goes to stdout, unfiltered by -q, with
// a line on stderr and exit 1. $API holds one file per answer: { status, body },
// or { status, raw } for an answer that isn't whole JSON.
standIn('gh', `#!/usr/bin/env node
const fs = require('fs'), { spawnSync } = require('child_process');
const args = process.argv.slice(2);
fs.appendFileSync(process.env.API + '/calls.jsonl', JSON.stringify(args) + '\\n');
const q = args.indexOf('-q');
if (args[0] === 'issue' && args[1] === 'list') answer(process.env.OPEN_ISSUES || '[]');
if (args[0] !== 'api') process.exit(0);
const url = args.find(a => a.startsWith('repos/')).split('?')[0];
let key = url.replace(/^repos\\/o\\/r\\/?/, '').replace(/\\//g, '_') || 'repo';
if (args.some(a => a.startsWith('created=<'))) key += '_before';
// The run is read twice: whole, and later just its status.
if (args.includes('-q') && fs.existsSync(process.env.API + '/' + key + '_q.json')) key += '_q';
const { status, body, raw } = JSON.parse(fs.readFileSync(process.env.API + '/' + key + '.json', 'utf8'));
const text = raw === undefined ? JSON.stringify(body) : raw;
if (status >= 400) {
  process.stdout.write(text);
  console.error('gh: ' + body.message + ' (HTTP ' + status + ')');
  process.exit(1);
}
answer(text);
function answer(text) {
  if (q < 0) { process.stdout.write(text); process.exit(0); }
  const r = spawnSync('jq', ['-r', args[q + 1]], { input: text, encoding: 'utf8' });
  process.stdout.write(r.stdout);
  process.stderr.write(r.stderr);
  process.exit(r.status ? 1 : 0);
}
`);
standIn('curl', `#!/bin/sh
[ -n "$JOB_LOG" ] || { echo 'curl: (22) The requested URL returned error: 404' >&2; exit 22; }
printf '%s\\n' "$JOB_LOG"
`);
standIn('sleep', '#!/bin/sh\nexit 0\n');

const env = extra => ({
  PATH: bin + path.delimiter + process.env.PATH, HOME: root, GH_TOKEN: 'tok', GIT_CONFIG_NOSYSTEM: '1',
  GIT_ALLOW_PROTOCOL: 'file', // so a push can only go to a folder
  GIT_AUTHOR_NAME: 'A Person', GIT_AUTHOR_EMAIL: 'a@example.com',
  GIT_COMMITTER_NAME: 'A Person', GIT_COMMITTER_EMAIL: 'a@example.com', ...extra,
});
function git(cwd, ...args) {
  const r = spawnSync('git', args, { cwd, env: env({ GIT_CONFIG_COUNT: '1', GIT_CONFIG_KEY_0: 'core.hooksPath', GIT_CONFIG_VALUE_0: '/dev/null' }), encoding: 'utf8' });
  assert.strictEqual(r.status, 0, r.stderr);
  return r.stdout.trim();
}

const REFUSED = { status: 403, body: {
  message: 'Resource not accessible by integration',
  documentation_url: 'https://docs.github.com/rest/actions/variables#get-a-repository-variable', status: '403' } };
const MISSING = { status: 404, body: {
  message: 'Not Found',
  documentation_url: 'https://docs.github.com/rest/actions/variables#get-a-repository-variable', status: '404' } };
const ok = body => ({ status: 200, body });

let n = 0;
const job = (name, label, more) => ({
  id: ++n, name, labels: [label], conclusion: 'failure', runner_id: 1, steps: [{ name: 'x' }], ...more });
const UBUNTU = job('publish', 'ubuntu-latest');
const WINDOWS = job('unit (win)', 'windows-latest');
const MAC = job('unit (mac)', 'macos-14');

// A repo with a commit that passed and one that failed, and GitHub's answers.
// history(h) builds other commits: it returns { good, bad } and anything else the test needs.
const twoCommits = (message, author) => h => ({ good: h.commit('good\n', 'Works'), bad: h.commit('bad\n', message, { author }) });
function scene({ jobs = [UBUNTU], message = 'Break it', author, history = twoCommits(message, author),
  wfPath = '.github/workflows/ci.yml', run: runMore = {}, answers = {} } = {}) {
  const dir = path.join(root, `s${++n}`), repo = path.join(dir, 'repo'), api = path.join(dir, 'api');
  fs.mkdirSync(repo, { recursive: true });
  fs.mkdirSync(api);
  git(repo, 'init', '-q', '-b', 'main');
  const commit = (text, msg, { file = 'a.txt', author: who = 'A Person' } = {}) => {
    fs.writeFileSync(path.join(repo, file), text);
    git(repo, 'add', '-A');
    git(repo, 'commit', '-q', '--allow-empty', `--author=${who} <a@example.com>`, '-m', msg);
    return git(repo, 'rev-parse', 'HEAD');
  };
  const built = history({ commit, repo, git: (...args) => git(repo, ...args) }), { good, bad } = built;
  const run = { id: 100, head_sha: bad, head_branch: 'main', workflow_id: 7, name: 'CI', path: wfPath,
    html_url: 'https://example.com/run/100', created_at: '2026-01-01T00:00:00Z', run_attempt: 1,
    status: 'completed', conclusion: 'failure', ...runMore };
  const all = {
    repo: ok({ default_branch: 'main' }),
    actions_runs_100: ok(run),
    actions_runs_100_jobs: ok({ jobs }),
    actions_workflows_7_runs: ok({ workflow_runs: [] }),
    actions_workflows_7_runs_before: ok({ workflow_runs: [{ id: 99, head_sha: good }] }),
    actions_variables_CI_FIXER_REPORT_ONLY_OS: MISSING,
    ...answers,
  };
  for (const [key, answer] of Object.entries(all)) fs.writeFileSync(path.join(api, `${key}.json`), JSON.stringify(answer));
  return { ...built, dir, repo, api, ctx: path.join(dir, 'ctx') };
}

function triage(options = {}, extra = {}) {
  const r = tryTriage(options, extra);
  assert.strictEqual(r.status, 0, r.stderr);
  return r;
}
// The same, but the script may stop with an error. Then there is no mode, and the workflow goes no further.
function tryTriage(options = {}, extra = {}) {
  const s = scene(options);
  const r = spawnSync('bash', [path.join(SCRIPTS, 'triage.sh')], {
    cwd: s.repo, encoding: 'utf8',
    env: env({ REPO: 'o/r', RUN_ID: '100', CTX: s.ctx, API: s.api, JOB_LOG: 'boom', ...extra }),
  });
  const read = f => (fs.existsSync(path.join(s.ctx, f)) ? fs.readFileSync(path.join(s.ctx, f), 'utf8') : '');
  const outputs = Object.fromEntries(r.stdout.trim().split('\n').map(l => [l.split('=')[0], l.slice(l.indexOf('=') + 1)]));
  if (r.status !== 0) delete outputs.mode;
  return { ...s, status: r.status, stderr: r.stderr, ...outputs, notes: read('triage.md'), suspects: read('suspects.txt').trim() };
}
const variable = value => ({ answers: { actions_variables_CI_FIXER_REPORT_ONLY_OS: ok({ value }) } });
const calls = s => fs.readFileSync(path.join(s.api, 'calls.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));

test('no variable: the failure is fixed, and nothing is said about the variable', () => {
  const r = triage();
  assert.strictEqual(r.mode, 'fix');
  assert.strictEqual(r.suspects, r.bad);
  assert.doesNotMatch(r.notes, /CI_FIXER_REPORT_ONLY_OS/);
});

test('a 403 on the variable counts as no list, and is noted', () => {
  const r = triage({ answers: { actions_variables_CI_FIXER_REPORT_ONLY_OS: REFUSED } });
  assert.strictEqual(r.mode, 'fix');
  assert.match(r.notes, /Couldn't read the CI_FIXER_REPORT_ONLY_OS variable \(gh: Resource not accessible by integration \(HTTP 403\)\)/);
});

test('in the workflow an unset variable arrives empty: quiet, and the API is not asked', () => {
  const r = triage({ answers: { actions_variables_CI_FIXER_REPORT_ONLY_OS: REFUSED } }, { CI_FIXER_REPORT_ONLY_OS: '' });
  assert.strictEqual(r.mode, 'fix');
  assert.doesNotMatch(r.notes, /CI_FIXER_REPORT_ONLY_OS/);
  assert.ok(!calls(r).some(a => a.some(x => x.includes('/variables/'))));
});

test('"windows,macos": failures only on those are diagnosed', () => {
  for (const jobs of [[WINDOWS], [MAC], [WINDOWS, MAC]]) {
    const r = triage({ jobs, ...variable('windows,macos') });
    assert.strictEqual(r.mode, 'diagnose');
    assert.match(r.notes, /only reports on \(windows,macos,/);
  }
});

test('the value from the workflow works the same way', () => {
  assert.strictEqual(triage({ jobs: [WINDOWS] }, { CI_FIXER_REPORT_ONLY_OS: 'windows' }).mode, 'diagnose');
  assert.strictEqual(triage({ jobs: [MAC] }, { CI_FIXER_REPORT_ONLY_OS: 'windows' }).mode, 'fix');
});

test('capitals and spaces are fine', () => {
  const r = triage({ jobs: [WINDOWS, MAC], ...variable('  Windows , MacOS ') });
  assert.strictEqual(r.mode, 'diagnose');
  assert.doesNotMatch(r.notes, /Ignored/);
});

test('a failure on a held system and one elsewhere: fixed', () => {
  assert.strictEqual(triage({ jobs: [WINDOWS, UBUNTU], ...variable('windows,macos') }).mode, 'fix');
});

test('words that are not systems are ignored, with a note', () => {
  const r = triage({ jobs: [UBUNTU], ...variable('latest,publish') });
  assert.strictEqual(r.mode, 'fix');
  assert.match(r.notes, /Ignored .*: latest, publish/);
  const both = triage({ jobs: [WINDOWS], ...variable('windows,solaris') });
  assert.strictEqual(both.mode, 'diagnose');
  assert.match(both.notes, /Ignored .*: solaris/);
});

test('no logs: says so, so apply reverts nothing', () => {
  const r = triage({}, { JOB_LOG: '' });
  assert.strictEqual(r.logs, 'none');
  assert.match(r.notes, /No failed job left a log/);
  assert.strictEqual(triage().logs, 'ok');
});

test("the fixer's own commits: a fix gets reverted, a revert is only diagnosed", () => {
  const fix = triage({ author: 'ci-fixer', message: 'Fix CI\n\nCI-fixer: fix\nCI-fixer-suspects: abc123' });
  assert.strictEqual(fix.mode, 'revert-fix');
  assert.strictEqual(fix.suspects, `${fix.bad}\nabc123`);
  assert.strictEqual(triage({ author: 'ci-fixer', message: 'Revert x\n\nCI-fixer: revert' }).mode, 'diagnose');
});

test('a job that never got a runner is infra', () => {
  assert.strictEqual(triage({ jobs: [job('mac', 'macos-14', { runner_id: 0, steps: [], conclusion: 'cancelled' })] }).mode, 'infra');
});

test("Pages: an error isn't taken for the source branch", () => {
  const wfPath = 'dynamic/pages/pages-build-deployment';
  const good = triage({ wfPath, answers: { pages: ok({ source: { branch: 'main' } }) } });
  assert.strictEqual(good.mode, 'fix');
  const r = triage({ wfPath, answers: { pages: REFUSED } });
  assert.strictEqual(r.mode, 'skip');
  assert.strictEqual(r.watched_branch, '');
  assert.match(r.notes, /Couldn't read the Pages source branch \(gh: Resource not accessible/);
});

// --- which mode, and no other ---

const pass = (sha, id = 99) => ok({ workflow_runs: sha ? [{ id, head_sha: sha }] : [] });
const before = sha => ({ actions_workflows_7_runs_before: pass(sha) });

test('a run on another branch is skipped', () => {
  const r = triage({ run: { head_branch: 'feature/x' } });
  assert.strictEqual(r.mode, 'skip');
  assert.match(r.notes, /on feature\/x, not the watched branch main/);
});

test('a later run that passed, or a re-run of the same one, is skipped; an earlier run is not', () => {
  const later = id => triage({ answers: { actions_workflows_7_runs: pass('x', id) } });
  assert.strictEqual(later(101).mode, 'skip');
  assert.strictEqual(later(98).mode, 'fix');
  const again = triage({ answers: { actions_runs_100_q: ok({ status: 'completed', conclusion: 'success' }) } });
  assert.strictEqual(again.mode, 'skip');
  assert.match(again.notes, /a later run \(100, re-run\) already passed/);
});

test('the same code as the last pass, or no pass at all: diagnosed', () => {
  const same = triage({ history: h => { const good = h.commit('x\n', 'Works'); return { good, bad: good }; } });
  assert.strictEqual(same.mode, 'diagnose');
  assert.match(same.notes, /this exact commit passed before/);
  // Also a workflow whose file was renamed: GitHub gives it a new id, with no runs before.
  const never = triage({ answers: before('') });
  assert.strictEqual(never.mode, 'diagnose');
  assert.match(never.notes, /never passed on main/);
});

test('a workflow whose name changed is still compared by its id', () => {
  const r = triage({ run: { name: 'A new name' } });
  assert.strictEqual(r.mode, 'fix');
  assert.ok(calls(r).some(a => a.includes('repos/o/r/actions/workflows/7/runs')));
});

test('only bots since the last pass: diagnosed. A person among them: only that commit is a suspect', () => {
  const bots = h => {
    const good = h.commit('1\n', 'Works');
    h.commit('2\n', 'Bump', { author: 'dependabot[bot]' });
    return { good, bad: h.commit('3\n', 'Fix', { author: 'ci-fixer' }) };
  };
  const r = triage({ history: bots });
  assert.strictEqual(r.mode, 'diagnose');
  assert.match(r.notes, /only bot commits/);
  const mixed = triage({ history: h => {
    const { good } = bots(h), person = h.commit('x\n', 'Mine', { file: 'b.txt', author: 'robot' });
    return { good, person, bad: h.commit('4\n', 'Bump', { author: 'renovate[bot]' }) };
  } });
  assert.strictEqual(mixed.mode, 'fix');
  assert.strictEqual(mixed.suspects, mixed.person);
});

test("a person's commit that quotes the fixer's trailer is not the fixer's own", () => {
  // A squash merge copies the messages of the commits it joins.
  const message = 'Merge my branch\n\n* Fix CI\n\nCI-fixer: fix\nCI-fixer-suspects: abc123';
  const r = triage({ message });
  assert.strictEqual(r.mode, 'fix');
  assert.strictEqual(r.suspects, r.bad);
});

test("two people's commits since the last pass are both suspects, oldest first", () => {
  const r = triage({ history: h => ({ good: h.commit('1\n', 'Works'),
    first: h.commit('2\n', 'One', { author: 'Ann' }), bad: h.commit('3\n', 'Two', { author: 'Bo' }) }) });
  assert.strictEqual(r.mode, 'fix');
  assert.strictEqual(r.suspects, `${r.first}\n${r.bad}`);
});

test('a force-push that removed the last good commit: diagnosed', () => {
  const rewritten = triage({ history: h => {
    h.commit('0\n', 'Start');
    const good = h.commit('1\n', 'Works');
    h.git('reset', '-q', '--hard', 'HEAD~1');
    return { good, bad: h.commit('2\n', 'Instead') };
  } });
  const gone = triage({ answers: before('0123456789012345678901234567890123456789') });
  for (const r of [rewritten, gone]) {
    assert.strictEqual(r.mode, 'diagnose');
    assert.match(r.notes, /history was rewritten/);
  }
});

test('a run that failed on one system of three is judged by that one', () => {
  const fine = { conclusion: 'success' };
  const r = triage({ jobs: [job('linux', 'ubuntu-latest', fine), job('mac', 'macos-14', fine), WINDOWS] });
  assert.strictEqual(r.mode, 'fix');
  assert.match(fs.readFileSync(path.join(r.ctx, 'log.txt'), 'utf8'), /^===== job: unit \(win\) [^=]*=====\nboom\n+$/);
  const lost = triage({ jobs: [UBUNTU, job('mac', 'macos-14', { runner_id: 0, steps: [], conclusion: 'cancelled' })] });
  assert.strictEqual(lost.mode, 'fix');
  assert.match(lost.notes, /Never ran \(no runner, ignored\): mac/);
});

test('a very long change is still judged', () => {
  const r = tryTriage({ history: h => ({ good: h.commit('1\n', 'Works'), bad: h.commit('long line\n'.repeat(200000), 'Data') }) });
  assert.strictEqual(r.mode, 'fix', r.stderr);
  assert.strictEqual(fs.statSync(path.join(r.ctx, 'suspects.patch')).size, 300000);
});

const BAD_ANSWERS = { 'an error': REFUSED, 'an empty answer': { status: 200, raw: '' }, 'an empty object': ok({}),
  'a cut-off answer': { status: 200, raw: '{"id": 100, "workflow_runs": [{"id": 9' }, 'a web page': { status: 200, raw: '<html>Unicorn!</html>' } };

test("GitHub answers that can't be used never lead to a fix or a revert", () => {
  // Not the report-only variable: without it there is no list, on purpose (see above).
  const asked = ['repo', 'actions_runs_100', 'actions_runs_100_q', 'actions_runs_100_jobs', 'actions_workflows_7_runs', 'actions_workflows_7_runs_before'];
  const wrong = [];
  for (const author of ['A Person', 'ci-fixer']) {
    const message = author === 'ci-fixer' ? 'Fix CI\n\nCI-fixer: fix\nCI-fixer-suspects: abc123' : 'Break it';
    for (const key of asked) {
      if (author === 'ci-fixer' && key.endsWith('_before')) continue; // not asked then
      for (const [what, answer] of Object.entries(BAD_ANSWERS)) {
        const r = tryTriage({ author, message, answers: { [key]: answer } });
        if (['fix', 'revert-fix'].includes(r.mode)) wrong.push(`${key}, ${what}: ${r.mode}`);
      }
    }
  }
  assert.deepStrictEqual(wrong, []);
});

test('a failed run with no jobs in it is only diagnosed', () => {
  const r = triage({ jobs: [] });
  assert.strictEqual(r.mode, 'diagnose');
  assert.match(r.notes, /GitHub lists no failed job/);
});

// --- apply.sh ---

// Runs it on Claude's result; by default "cannot_fix", which reverts unless the workflow passed since.
function tryApply({ answers, history, suspects = s => [s.bad], result = { verdict: 'cannot_fix', summary: 'Broken.' },
  claude = () => {}, elsewhere, extra = {} } = {}) {
  const s = scene({ answers, history }), remote = path.join(s.dir, 'remote.git');
  git(s.dir, 'init', '-q', '--bare', '-b', 'main', remote);
  git(s.repo, 'remote', 'add', 'origin', remote);
  git(s.repo, 'push', '-q', 'origin', 'main');
  const tip = git(s.repo, 'rev-parse', 'main');
  if (elsewhere) { // somebody pushes while Claude works
    const other = path.join(s.dir, 'other');
    git(s.dir, 'clone', '-q', remote, other);
    for (const [file, text] of Object.entries(elsewhere)) fs.writeFileSync(path.join(other, file), text);
    git(other, 'add', '-A');
    git(other, 'commit', '-q', '-m', 'Meanwhile');
    git(other, 'push', '-q', 'origin', 'main');
  }
  const start = git(remote, 'rev-parse', 'main');
  fs.mkdirSync(s.ctx);
  fs.writeFileSync(path.join(s.ctx, 'triage.md'), 'Failed run\n');
  fs.writeFileSync(path.join(s.ctx, 'suspects.txt'), suspects(s).join('\n') + '\n');
  fs.writeFileSync(path.join(s.ctx, 'result.json'), JSON.stringify(typeof result === 'function' ? result(s) : result));
  claude(s);
  const r = spawnSync('bash', [path.join(SCRIPTS, 'apply.sh')], {
    cwd: s.repo, encoding: 'utf8',
    env: env({ REPO: 'o/r', MODE: 'fix', CTX: s.ctx, BRANCH: 'main', KIND: 'workflow', WF_ID: '7', WF_NAME: 'CI', RUN_ID: '100',
      RUN_URL: 'https://example.com/run/100', SHA: s.bad, TIP: tip, LOGS: 'ok', PUSH_URL: remote, API: s.api, ...extra }),
  });
  const issue = calls(s).find(a => a[0] === 'issue' && a[1] === 'create') || [];
  const has = file => spawnSync('git', ['cat-file', '-e', `main:${file}`], { cwd: remote, env: env() }).status === 0;
  return { ...s, status: r.status, stderr: r.stderr, stdout: r.stdout, remote, has,
    changed: git(remote, 'rev-parse', 'main') !== start, branches: git(remote, 'branch', '--format=%(refname:short)'),
    file: name => git(remote, 'show', `main:${name}`), message: git(remote, 'log', '-1', '--format=%B', 'main'),
    title: issue[issue.indexOf('--title') + 1], issue: issue[issue.indexOf('--body') + 1] };
}
function apply(answers) {
  const r = tryApply({ answers });
  assert.strictEqual(r.status, 0, r.stderr);
  return { reverted: r.changed, text: r.file('a.txt'), issue: r.issue };
}

test('apply: still failing, so the commit is reverted', () => {
  const r = apply({});
  assert.strictEqual(r.reverted, true);
  assert.strictEqual(r.text, 'good');
});

test('apply: a later run passed, so nothing is reverted', () => {
  const r = apply({ actions_workflows_7_runs: ok({ workflow_runs: [{ id: 101 }] }) });
  assert.strictEqual(r.reverted, false);
  assert.match(r.issue, /Not reverted:\*\* a later run \(101\) passed before the fixer acted/);
});

test("apply: an error isn't taken for a later run that passed", () => {
  for (const answers of [{ actions_workflows_7_runs: REFUSED }, { actions_runs_100: REFUSED }]) {
    const r = apply(answers);
    assert.strictEqual(r.reverted, false);
    assert.match(r.issue, /Not reverted:\*\* GitHub wouldn't say whether the workflow has passed since/);
    assert.doesNotMatch(r.issue, /later run/);
  }
});

// A pass, then: a person, a bot, a person; each in a file of its own.
const three = h => ({ good: h.commit('good\n', 'Works'), one: h.commit('1\n', 'One', { file: 'one.txt' }),
  bot: h.commit('2\n', 'Bump', { file: 'bot.txt', author: 'dependabot[bot]' }), bad: h.commit('3\n', 'Two', { file: 'two.txt' }) });

test('apply: a revert undoes the suspects and nothing else', () => {
  const both = tryApply({ history: three, suspects: s => [s.one, s.bad] });
  assert.strictEqual(both.status, 0, both.stderr);
  assert.deepStrictEqual(['a.txt', 'one.txt', 'bot.txt', 'two.txt'].map(both.has), [true, false, true, false]);
  assert.match(both.message, /^Revert .*: broke CI\n[^]*\nCI-fixer: revert$/);
  assert.strictEqual(both.branches, 'main');
  // Claude names one of them, by its short id.
  const one = tryApply({ history: three, suspects: s => [s.one, s.bad],
    result: s => ({ verdict: 'cannot_fix', offending: [s.one.slice(0, 7)] }) });
  assert.deepStrictEqual(['one.txt', 'bot.txt', 'two.txt'].map(one.has), [false, true, true]);
});

test('apply: suspects made in the same second are reverted in the right order', () => {
  const r = tryApply({ history: h => {
    const shas = ['good', '1', '2', '3', '4'].map(text => h.commit(`${text}\n`, text));
    return { good: shas[0], shas: shas.slice(1), bad: shas[4] };
  }, suspects: s => s.shas });
  assert.strictEqual(r.status, 0, r.stderr);
  assert.strictEqual(r.file('a.txt'), 'good');
});

test("apply: a commit Claude names that isn't a suspect is never reverted", () => {
  const suspects = s => [s.one, s.bad];
  const some = tryApply({ history: three, suspects, result: s => ({ verdict: 'cannot_fix', offending: [s.good, s.bot, s.bad] }) });
  assert.deepStrictEqual(['a.txt', 'one.txt', 'bot.txt', 'two.txt'].map(some.has), [true, true, true, false]);
  const none = tryApply({ history: three, suspects, result: s => ({ verdict: 'cannot_fix', offending: [s.bot, 'nonsense', '--all'] }) });
  assert.strictEqual(none.changed, false);
  assert.match(none.issue, /Not reverted:\*\* Claude blamed .* which isn't a suspect/);
  // A fix that later fails is reverted along with the commits in its trailer.
  const fixed = tryApply({ history: three, suspects, result: s => ({ verdict: 'fixed', offending: [s.bot, s.bad] }),
    claude: s => fs.writeFileSync(path.join(s.repo, 'two.txt'), 'fixed\n') });
  assert.strictEqual(fixed.message.match(/^CI-fixer-suspects: (.*)$/m)[1], fixed.bad);
});

// A pull request with two commits, merged on GitHub after somebody else's work.
const pullRequest = h => {
  const good = h.commit('good\n', 'Works');
  h.git('switch', '-q', '-c', 'pr');
  const one = h.commit('1\n', 'One', { file: 'one.txt' }), two = h.commit('2\n', 'Two', { file: 'two.txt' });
  h.git('switch', '-q', 'main');
  const other = h.commit('3\n', 'Bump', { file: 'other.txt', author: 'dependabot[bot]' });
  h.git('merge', '-q', '--no-ff', '-m', 'Merge pull request #1', 'pr');
  return { good, one, two, other, bad: h.git('rev-parse', 'HEAD') };
};

test('a merged pull request can be reverted', () => {
  const suspects = triage({ history: pullRequest }).suspects.split('\n');
  assert.strictEqual(suspects.length, 3); // its commits and the merge
  const all = tryApply({ history: pullRequest, suspects: s => [s.one, s.two, s.bad] });
  assert.strictEqual(all.status, 0, all.issue);
  assert.deepStrictEqual(['a.txt', 'one.txt', 'two.txt', 'other.txt'].map(all.has), [true, false, false, true]);
  // Claude blames the merge itself: that means what it brought in.
  const merge = tryApply({ history: pullRequest, suspects: s => [s.one, s.two, s.bad],
    result: s => ({ verdict: 'cannot_fix', offending: [s.bad] }) });
  assert.deepStrictEqual(['one.txt', 'two.txt', 'other.txt'].map(merge.has), [false, false, true]);
});

test("a merge that brings older work along doesn't undo that work", () => {
  // The branch took in main, then main moved to it: the older work is on the merge's second side.
  const r = tryApply({ history: h => {
    h.commit('0\n', 'Start');
    h.git('switch', '-q', '-c', 'side');
    const mine = h.commit('m\n', 'Mine', { file: 'mine.txt' });
    h.git('switch', '-q', 'main');
    const good = h.commit('w\n', 'Works', { file: 'works.txt' });
    h.git('switch', '-q', 'side');
    h.git('merge', '-q', '--no-ff', '-m', 'Take in main', 'main');
    h.git('switch', '-q', 'main');
    h.git('merge', '-q', '--ff-only', 'side');
    return { good, mine, bad: h.git('rev-parse', 'HEAD') };
  }, suspects: s => [s.mine, s.bad] });
  assert.strictEqual(r.status, 0, r.issue);
  assert.deepStrictEqual(['works.txt', 'mine.txt'].map(r.has), [true, false]);
});

test('apply: a revert that conflicts leaves main as it was', () => {
  const r = tryApply({ history: h => ({ good: h.commit('good\n', 'Works'), one: h.commit('1\n', 'One'),
    bad: h.commit('2\n', 'Two', { author: 'dependabot[bot]' }) }), suspects: s => [s.one] });
  assert.strictEqual(r.status, 1);
  assert.strictEqual(r.changed, false);
  assert.match(r.issue, /didn't apply cleanly .* \*\*The branch is still broken/);
  assert.strictEqual(git(r.repo, 'status', '--porcelain'), '');
});

test('apply: somebody pushes meanwhile', () => {
  const beside = tryApply({ elsewhere: { 'new.txt': 'x\n' } });
  assert.strictEqual(beside.status, 0, beside.stderr);
  assert.deepStrictEqual([beside.has('new.txt'), beside.file('a.txt')], [true, 'good']);
  // Their commit touches the same line, so the revert no longer fits. It must not say "Reverted".
  const clash = tryApply({ elsewhere: { 'a.txt': 'theirs\n' } });
  assert.strictEqual(clash.changed, false);
  assert.strictEqual(clash.status, 1);
  assert.match(clash.title, /^CI broken, couldn't fix or revert/);
});

test("apply: a verified fix is pushed; one that touches .github isn't, and the suspect is reverted", () => {
  const write = (file, text) => s => {
    fs.mkdirSync(path.dirname(path.join(s.repo, file)), { recursive: true });
    fs.writeFileSync(path.join(s.repo, file), text);
  };
  const result = { verdict: 'fixed', summary: 'A typo.', fix: 'Spelled it right.' };
  const fixed = tryApply({ result, claude: write('a.txt', 'fixed\n') });
  assert.strictEqual(fixed.file('a.txt'), 'fixed');
  assert.match(fixed.message, new RegExp(`CI-fixer: fix\nCI-fixer-suspects: ${fixed.bad}$`));
  const ci = tryApply({ result, claude: write('.github/workflows/ci.yml', 'x\n') });
  assert.deepStrictEqual([ci.file('a.txt'), ci.has('.github/workflows/ci.yml')], ['good', false]);
});

test("apply: the fixer's failed fix is reverted with the commit it fixed", () => {
  const r = tryApply({ extra: { MODE: 'revert-fix' }, suspects: s => [s.bad, s.one],
    history: h => ({ good: h.commit('good\n', 'Works'), one: h.commit('1\n', 'One'), bad: h.commit('2\n', 'Fix', { author: 'ci-fixer' }) }) });
  assert.strictEqual(r.status, 0, r.stderr);
  assert.strictEqual(r.file('a.txt'), 'good');
});

test("apply: when GitHub's answer can't be used, nothing is reverted", () => {
  const wrong = [];
  for (const MODE of ['fix', 'revert-fix']) for (const key of ['actions_runs_100', 'actions_workflows_7_runs']) {
    for (const [what, answer] of Object.entries(BAD_ANSWERS)) {
      if (tryApply({ answers: { [key]: answer }, extra: { MODE } }).changed) wrong.push(`${MODE}, ${key}, ${what}`);
    }
  }
  assert.deepStrictEqual(wrong, []);
});

test('quotes, backticks and dollar signs are only ever text', () => {
  const evil = root => `"it's" \`touch ${root}/ran\` $(touch ${root}/ran) ; touch ${root}/ran #\\`;
  const ran = path.join(root, 'ran'), text = evil(root);
  const branch = '$(touch${IFS}ran)`x`"q\'';
  const r = triage({ message: text, author: 'O"`touch x`$(touch y)', jobs: [job(text, 'ubuntu-latest')], run: { name: text, head_branch: branch },
    answers: { repo: ok({ default_branch: branch }) } }, { JOB_LOG: text });
  assert.strictEqual(r.mode, 'fix');
  assert.strictEqual(r.workflow_name, text);
  assert.ok(r.notes.includes(text));
  assert.ok(fs.readFileSync(path.join(r.ctx, 'log.txt'), 'utf8').includes(text));

  const history = h => ({ good: h.commit('good\n', 'Works'), bad: h.commit('bad\n', text) });
  const words = { summary: text, fix: text, cause: text, evidence: text, action: text, verified_by: text };
  const issues = JSON.stringify([{ number: 5, title: `CI failure: ${text}` }, { number: 6, title: 'CI failure: CI' }]);
  for (const [verdict, MODE] of [['cannot_fix', 'fix'], ['fixed', 'fix'], ['not_regression', 'fix'], ['flaky', 'diagnose']]) {
    const a = tryApply({ history, result: { verdict, ...words }, extra: { MODE, WF_NAME: text, OPEN_ISSUES: issues },
      claude: s => verdict === 'fixed' && fs.writeFileSync(path.join(s.repo, 'a.txt'), 'fixed\n') });
    assert.strictEqual(a.status, 0, a.stderr);
    const said = calls(a).find(c => c[0] === 'issue' && ['create', 'comment'].includes(c[1]));
    assert.ok(said[said.indexOf('--body') + 1].includes(text), verdict);
    // An open issue with the very same title gets a comment instead.
    assert.deepStrictEqual(said.slice(1, 3), a.changed ? ['create', '-R'] : ['comment', '5']);
    if (a.changed) assert.ok(a.message.includes(text));
    assert.deepStrictEqual(fs.readdirSync(a.repo).sort(), ['.git', 'a.txt']);
  }
  assert.ok(!fs.existsSync(ran));
});

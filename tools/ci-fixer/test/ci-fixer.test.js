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
// a line on stderr and exit 1. $API holds one file per answer: { status, body }.
standIn('gh', `#!/usr/bin/env node
const fs = require('fs'), { spawnSync } = require('child_process');
const args = process.argv.slice(2);
fs.appendFileSync(process.env.API + '/calls.jsonl', JSON.stringify(args) + '\\n');
if (args[0] !== 'api') process.exit(0);
const url = args.find(a => a.startsWith('repos/')).split('?')[0];
let key = url.replace(/^repos\\/o\\/r\\/?/, '').replace(/\\//g, '_') || 'repo';
if (args.some(a => a.startsWith('created=<'))) key += '_before';
const { status, body } = JSON.parse(fs.readFileSync(process.env.API + '/' + key + '.json', 'utf8'));
const text = JSON.stringify(body);
if (status >= 400) {
  process.stdout.write(text);
  console.error('gh: ' + body.message + ' (HTTP ' + status + ')');
  process.exit(1);
}
const q = args.indexOf('-q');
if (q < 0) process.stdout.write(text);
else process.stdout.write(spawnSync('jq', ['-r', args[q + 1]], { input: text, encoding: 'utf8' }).stdout);
`);
standIn('curl', `#!/bin/sh
[ -n "$JOB_LOG" ] || { echo 'curl: (22) The requested URL returned error: 404' >&2; exit 22; }
printf '%s\\n' "$JOB_LOG"
`);
standIn('sleep', '#!/bin/sh\nexit 0\n');

const env = extra => ({
  PATH: bin + path.delimiter + process.env.PATH, HOME: root, GH_TOKEN: 'tok', GIT_CONFIG_NOSYSTEM: '1',
  GIT_AUTHOR_NAME: 'A Person', GIT_AUTHOR_EMAIL: 'a@example.com',
  GIT_COMMITTER_NAME: 'A Person', GIT_COMMITTER_EMAIL: 'a@example.com', ...extra,
});
function git(cwd, ...args) {
  const r = spawnSync('git', args, { cwd, env: env(), encoding: 'utf8' });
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
function scene({ jobs = [UBUNTU], message = 'Break it', wfPath = '.github/workflows/ci.yml', answers = {} } = {}) {
  const dir = path.join(root, `s${++n}`), repo = path.join(dir, 'repo'), api = path.join(dir, 'api');
  fs.mkdirSync(repo, { recursive: true });
  fs.mkdirSync(api);
  git(repo, 'init', '-q', '-b', 'main');
  const commit = (text, msg) => {
    fs.writeFileSync(path.join(repo, 'a.txt'), text);
    git(repo, 'add', '-A');
    git(repo, 'commit', '-q', '-m', msg);
    return git(repo, 'rev-parse', 'HEAD');
  };
  const good = commit('good\n', 'Works'), bad = commit('bad\n', message);
  const run = { id: 100, head_sha: bad, head_branch: 'main', workflow_id: 7, name: 'CI', path: wfPath,
    html_url: 'https://example.com/run/100', created_at: '2026-01-01T00:00:00Z', run_attempt: 1,
    status: 'completed', conclusion: 'failure' };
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
  return { dir, repo, api, good, bad, ctx: path.join(dir, 'ctx') };
}

function triage(options = {}, extra = {}) {
  const s = scene(options);
  const r = spawnSync('bash', [path.join(SCRIPTS, 'triage.sh')], {
    cwd: s.repo, encoding: 'utf8',
    env: env({ REPO: 'o/r', RUN_ID: '100', CTX: s.ctx, API: s.api, JOB_LOG: 'boom', ...extra }),
  });
  assert.strictEqual(r.status, 0, r.stderr);
  const read = f => (fs.existsSync(path.join(s.ctx, f)) ? fs.readFileSync(path.join(s.ctx, f), 'utf8') : '');
  const outputs = Object.fromEntries(r.stdout.trim().split('\n').map(l => [l.split('=')[0], l.slice(l.indexOf('=') + 1)]));
  return { ...s, ...outputs, notes: read('triage.md'), suspects: read('suspects.txt').trim() };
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
  const fix = triage({ message: 'Fix CI\n\nCI-fixer: fix\nCI-fixer-suspects: abc123' });
  assert.strictEqual(fix.mode, 'revert-fix');
  assert.strictEqual(fix.suspects, `${fix.bad}\nabc123`);
  assert.strictEqual(triage({ message: 'Revert x\n\nCI-fixer: revert' }).mode, 'diagnose');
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

// apply.sh with Claude's "cannot_fix", which reverts unless the workflow passed since.
function apply(answers) {
  const s = scene({ answers }), remote = path.join(s.dir, 'remote.git');
  git(s.dir, 'init', '-q', '--bare', '-b', 'main', remote);
  git(s.repo, 'remote', 'add', 'origin', remote);
  git(s.repo, 'push', '-q', 'origin', 'main');
  fs.mkdirSync(s.ctx);
  fs.writeFileSync(path.join(s.ctx, 'triage.md'), 'Failed run\n');
  fs.writeFileSync(path.join(s.ctx, 'suspects.txt'), `${s.bad}\n`);
  fs.writeFileSync(path.join(s.ctx, 'result.json'), JSON.stringify({ verdict: 'cannot_fix', summary: 'Broken.' }));
  const r = spawnSync('bash', [path.join(SCRIPTS, 'apply.sh')], {
    cwd: s.repo, encoding: 'utf8',
    env: env({ REPO: 'o/r', MODE: 'fix', CTX: s.ctx, BRANCH: 'main', KIND: 'workflow', WF_ID: '7', WF_NAME: 'CI', RUN_ID: '100',
      RUN_URL: 'https://example.com/run/100', SHA: s.bad, TIP: s.bad, LOGS: 'ok', PUSH_URL: remote, API: s.api }),
  });
  assert.strictEqual(r.status, 0, r.stderr);
  const issue = calls(s).find(a => a[0] === 'issue' && a[1] === 'create');
  return { reverted: git(remote, 'rev-parse', 'main') !== s.bad, text: git(remote, 'show', 'main:a.txt'),
    issue: issue[issue.indexOf('--body') + 1] };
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

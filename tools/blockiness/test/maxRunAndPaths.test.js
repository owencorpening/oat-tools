'use strict';
// --max-run pass/fail and exit code, and scoring every path given.
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { parseCliArgs, checkMaxRun, scoreFile, collectAllTargets } = require('../blockiness-report');

const SCRIPT = path.join(__dirname, '..', 'blockiness-report.js');
const words = (n) => Array(n).fill('word').join(' ');
const run = (...args) => spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8' });

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'blockiness-test-'));
const short = path.join(dir, 'short.md'); // longest run 250
const long = path.join(dir, 'long.md');   // longest run 450
fs.writeFileSync(short, ['# A', words(100), words(150), '# B', words(50)].join('\n\n'));
fs.writeFileSync(long, ['# A', words(200), words(250), '# B', words(50)].join('\n\n'));

try {
  // ---- argument parsing
  assert.strictEqual(parseCliArgs([short]).maxRun, null, 'no --max-run means no line');
  assert.strictEqual(parseCliArgs([short, '--max-run=300']).maxRun, 300);
  assert.deepStrictEqual(parseCliArgs([short, long, '--json']).targets, [short, long]);
  for (const bad of ['--max-run', '--max-run=', '--max-run=abc', '--max-run=0', '--max-run=3.5']) {
    assert.ok(parseCliArgs([short, bad]).error, `${bad} is refused`);
  }
  assert.ok(parseCliArgs([short, '--max-run=300', '--image-gaps']).error, '--max-run with --image-gaps is refused');
  assert.ok(parseCliArgs(['--json']).error, 'no path is a usage error');

  // ---- checkMaxRun: at the line passes, over it fails
  const r = [scoreFile(fs.readFileSync(short, 'utf8'), short), scoreFile(fs.readFileSync(long, 'utf8'), long)];
  assert.strictEqual(r[0].longestUnbrokenStretch.words, 250);
  assert.strictEqual(r[1].longestUnbrokenStretch.words, 450);
  assert.strictEqual(checkMaxRun(r, 250), false);
  assert.deepStrictEqual(r.map((x) => x.pass), [true, false], 'exactly at the line passes');
  assert.strictEqual(checkMaxRun(r, 450), true);

  // ---- every path is scored; missing paths are named
  assert.deepStrictEqual(collectAllTargets([short, long, short]).files, [short, long], 'deduped, in order');
  const gone = path.join(dir, 'nope.md');
  const missing = collectAllTargets([short, gone]);
  assert.ok(missing.error.includes(gone), 'error names the missing path');

  // ---- CLI: no flag keeps today's output and exit 0, even with a blocky file
  let p = run(short, long);
  assert.strictEqual(p.status, 0, p.stderr);
  assert.ok(p.stdout.includes(short) && p.stdout.includes(long), 'both paths scored');
  assert.ok(!/PASS|FAIL/.test(p.stdout), 'no pass/fail without --max-run');

  // ---- CLI: --max-run passes and fails
  p = run(short, long, '--max-run=300');
  assert.strictEqual(p.status, 1, 'a failing file exits non-zero');
  assert.match(p.stdout, /PASS\s+250 words\s+.*short\.md/);
  assert.match(p.stdout, /FAIL\s+450 words\s+.*long\.md/);
  assert.match(p.stdout, /1 of 2 file\(s\) fail\./);

  p = run(short, '--max-run=300');
  assert.strictEqual(p.status, 0, 'all pass exits 0');

  p = run(short, long, '--max-run=300', '--json');
  assert.strictEqual(p.status, 1);
  const json = JSON.parse(p.stdout);
  assert.deepStrictEqual(json.map((x) => [path.basename(x.file), x.pass, x.maxRun]).sort(),
    [['long.md', false, 300], ['short.md', true, 300]]);

  // ---- CLI: a missing path is an error that names it, and nothing is scored
  p = run(short, gone);
  assert.strictEqual(p.status, 1);
  assert.ok(p.stderr.includes(gone), p.stderr);
  assert.strictEqual(p.stdout, '');

  // ---- CLI: --image-gaps also takes several paths
  p = run(short, long, '--image-gaps', '--json');
  assert.strictEqual(p.status, 0, p.stderr);
  assert.strictEqual(JSON.parse(p.stdout).length, 2);
} finally {
  fs.rmSync(dir, { recursive: true, force: true });
}

console.log('blockiness max-run and paths tests passed');

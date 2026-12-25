#!/usr/bin/env node
'use strict';

// Finds and runs every test in the repo, JavaScript and Python. See README.md.
//   npm test                       everything
//   npm test -- tools/site x.test.js   only files in these folders, or these files
const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { findTests } = require('./find-tests');

const ROOT = path.resolve(__dirname, '../..');
const OFFLINE = path.join(__dirname, 'offline');
const LIMIT_MS = Number(process.env.TEST_TIMEOUT_MS) || 5 * 60 * 1000;

function python() {
  const local = path.join(ROOT, '.venv/bin/python');
  const found = [local, 'python3', 'python'].find(p => spawnSync(p, ['--version']).status === 0);
  if (!found) throw new Error('Python 3 is needed for the Python tests, and was not found.');
  return found;
}

// A Python test is a module, run from the folder above its package if it has one.
function command({ file, kind }, py) {
  if (kind === 'js') return { args: [process.execPath, path.join(ROOT, file)], cwd: ROOT };
  let dir = path.dirname(path.join(ROOT, file)), name = path.basename(file, '.py');
  while (fs.existsSync(path.join(dir, '__init__.py'))) {
    name = `${path.basename(dir)}.${name}`;
    dir = path.dirname(dir);
  }
  return { args: [py, '-m', 'unittest', '-v', name], cwd: dir };
}

// An empty HOME, so no test sees the settings, tokens or files of whoever runs
// it, and no way out to the network (offline/).
function sealed(home, tried) {
  const env = { ...process.env };
  for (const name of Object.keys(env)) {
    if (/^(XDG_|OAT_|GIT_|npm_)|TOKEN|SECRET|PASSWORD|API_?KEY/i.test(name)) delete env[name];
  }
  const nowhere = 'http://127.0.0.1:9';
  return {
    ...env, HOME: home, OFFLINE_LOG: tried, PYTHONDONTWRITEBYTECODE: '1',
    NODE_OPTIONS: `--require ${JSON.stringify(path.join(OFFLINE, 'offline.js'))}`,
    PYTHONPATH: OFFLINE,
    http_proxy: nowhere, https_proxy: nowhere, no_proxy: 'localhost,127.0.0.1,::1', // curl and git
  };
}

function runOne(test, py) {
  return new Promise(resolve => {
    const box = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-test-'));
    const home = path.join(box, 'home'), tried = path.join(box, 'network.txt');
    fs.mkdirSync(home);
    const { args, cwd } = command(test, py);
    const started = Date.now();
    let output = '', late = false;
    const child = spawn(args[0], args.slice(1), { cwd, env: sealed(home, tried), stdio: ['ignore', 'pipe', 'pipe'] });
    child.stdout.on('data', d => { output += d; });
    child.stderr.on('data', d => { output += d; });
    const timer = setTimeout(() => { late = true; child.kill('SIGKILL'); }, LIMIT_MS);
    child.on('error', error => { output += error; });
    child.on('close', (code, signal) => {
      clearTimeout(timer);
      const problems = [];
      if (late) problems.push(`took longer than ${LIMIT_MS / 1000} s`);
      else if (code !== 0) problems.push(signal ? `ended by ${signal}` : `exit code ${code}`);
      if (test.kind === 'py' && /^Ran 0 tests/m.test(output)) problems.push('has no tests in it');
      if (fs.existsSync(tried)) {
        const hosts = [...new Set(fs.readFileSync(tried, 'utf8').trim().split('\n'))];
        problems.push(`tried to reach ${hosts.join(', ')}; tests must not use the network`);
      }
      fs.rmSync(box, { recursive: true, force: true });
      resolve({ ...test, problems, output, skips: skipsIn(output, test.kind), seconds: (Date.now() - started) / 1000 });
    });
  });
}

function skipsIn(output, kind) {
  const line = kind === 'py' ? /^.*\.\.\. skipped .*$/gm : /^\s*(﹣ .*|ok \d+ .*# SKIP.*)$/gm;
  return (output.match(line) || []).map(s => s.trim());
}

function chosen(tests, wanted) {
  if (!wanted.length) return tests;
  const paths = wanted.map(w => path.relative(ROOT, path.resolve(process.env.INIT_CWD || process.cwd(), w)).split(path.sep).join('/'));
  const inside = (file, p) => p === '' || file === p || file.startsWith(`${p}/`);
  paths.forEach((p, i) => {
    if (!tests.some(t => inside(t.file, p))) throw new Error(`There are no tests at ${wanted[i]}`);
  });
  return tests.filter(t => paths.some(p => inside(t.file, p)));
}

async function main(wanted) {
  const { tests: all, problems } = findTests(ROOT);
  const tests = chosen(all, wanted);
  const py = tests.some(t => t.kind === 'py') ? python() : null;
  const queue = [...tests], results = [];
  const worker = async () => {
    while (queue.length) {
      const result = await runOne(queue.shift(), py);
      results.push(result);
      console.log(`${result.problems.length ? 'FAIL' : 'ok  '}  ${result.file} (${result.seconds.toFixed(1)} s)`);
      for (const skip of result.skips) console.log(`      skipped: ${skip}`);
    }
  };
  await Promise.all(Array.from({ length: Math.max(2, os.availableParallelism()) }, worker));

  const failed = results.filter(r => r.problems.length).sort((a, b) => a.file.localeCompare(b.file));
  for (const f of failed) {
    console.log(`\n${'='.repeat(70)}\nFAIL ${f.file}: ${f.problems.join('; ')}\n${'='.repeat(70)}\n${f.output.trimEnd()}`);
  }
  const count = kind => results.filter(r => r.kind === kind).length;
  console.log(`\n${results.length} test files (${count('js')} JavaScript, ${count('py')} Python): ${results.length - failed.length} passed, ${failed.length} failed.`);
  for (const f of failed) console.log(`  FAIL ${f.file}: ${f.problems.join('; ')}`);
  for (const p of problems) console.log(`  FAIL ${p}`);
  return failed.length || problems.length ? 1 : 0;
}

main(process.argv.slice(2)).then(code => { process.exitCode = code; }, error => {
  console.error(error.message);
  process.exitCode = 1;
});

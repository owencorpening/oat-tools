'use strict';

// Which files are tests, and which look like tests but would not run.
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const RUNS = [
  { kind: 'js', name: /\.test\.(js|mjs|cjs)$/ },
  { kind: 'py', name: /^test_.*\.py$/ },
];

// Look like tests, but aren't. Each needs a reason, and must still exist.
const NOT_TESTS = {
  'extensions/image-staging/test-data/db-status.sh': 'prints a manual test database',
  'extensions/image-staging/test-data/setup-test.sh': 'sets up a manual test',
  'extensions/image-staging/test-data/teardown-test.sh': 'clears up a manual test',
  'stats-scraper/tests/__init__.py': 'empty; makes the folder a package',
  'tools/d1/worker/testFakeD1.js': 'a stand-in database the worker tests load',
  'tools/secret-scan/test/scratch_home.py': 'a made-up home folder the check tests load',
};

const CODE = /\.(js|mjs|cjs|ts|tsx|jsx|py|sh|bash|bats)$/;
const OWN = 'tools/run-tests/'; // the runner names test tools without being one
const TEST_FOLDER = /(^|\/)(tests?|__tests__|specs?)\//;
// "test" or "spec" as a word: test-x.js, x_test.py, xTest.js, but not latest.js
const TEST_NAME = /(^|[._-])(tests?|spec)(?=[._-]|[A-Z]|$)|[a-z](Tests?|Spec)(?=[._-]|$)/;
const TEST_CODE = /require\(['"](node:)?test['"]\)|from ['"](node:test|vitest|@jest\/globals)['"]|^\s*(import|from) (unittest|pytest)\b/m;

function kindOf(file) {
  const found = RUNS.find(r => r.name.test(path.posix.basename(file)));
  return found && found.kind;
}

function looksLikeTest(file, read) {
  const name = path.posix.basename(file);
  if (path.posix.extname(name) && !CODE.test(name)) return false;
  const stem = name.replace(/\.[^.]+$/, '');
  return (CODE.test(name) && (TEST_FOLDER.test(file) || TEST_NAME.test(stem))) || TEST_CODE.test(read(file));
}

function sort(files, read, notTests = NOT_TESTS) {
  const tests = [], problems = [];
  for (const file of files) {
    const kind = kindOf(file);
    if (kind) tests.push({ file, kind });
    else if (!file.startsWith(OWN) && !Object.hasOwn(notTests, file) && looksLikeTest(file, read)) {
      problems.push(`${file} looks like a test but would not run. Name it x.test.js or test_x.py, `
        + 'or list it in NOT_TESTS in tools/run-tests/find-tests.js with the reason.');
    }
  }
  for (const file of Object.keys(notTests)) {
    if (!files.includes(file)) problems.push(`${file} is listed in NOT_TESTS but doesn't exist any more.`);
  }
  return { tests, problems };
}

// Files git knows, and new ones not added yet; ignored folders are left out.
function repoFiles(root) {
  return execFileSync('git', ['ls-files', '-z', '--cached', '--others', '--exclude-standard'], { cwd: root, encoding: 'utf8', maxBuffer: 1 << 26 })
    .split('\0').filter(f => f && fs.statSync(path.join(root, f), { throwIfNoEntry: false })?.isFile());
}

function findTests(root) {
  return sort([...new Set(repoFiles(root))].sort(), file => fs.readFileSync(path.join(root, file), 'utf8'));
}

module.exports = { findTests, sort };

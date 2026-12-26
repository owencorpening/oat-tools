'use strict';

// Runs the real screenshot-html.sh with a stand-in for puppeteer, so it needs
// no browser: what scale does it ask for, and what width does it report?

const assert = require('assert');
const { spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { parseRenderedWidth } = require('../lib/tableImageWidth');

const script = path.join(__dirname, '..', 'scripts', 'screenshot-html.sh');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-scale-'));
const log = path.join(tmp, 'viewports.json');

const fake = path.join(tmp, 'node_modules', 'puppeteer');
fs.mkdirSync(fake, { recursive: true });
fs.writeFileSync(path.join(fake, 'index.js'), `
const viewports = [];
const element = {
  evaluate: async () => null, // no text cut off
  boundingBox: async () => ({ x: 0, y: 0, width: 812.4, height: 240 }),
  screenshot: async () => require('fs').writeFileSync(${JSON.stringify(log)}, JSON.stringify(viewports))
};
exports.launch = async () => ({
  newPage: async () => ({ setViewport: async v => { viewports.push(v); }, goto: async () => {}, $: async () => element }),
  close: async () => {}
});
`);

function run(...args) {
  const result = spawnSync('bash', [script, 'in.html', path.join(tmp, 'out.png'), ...args], {
    encoding: 'utf8', env: { ...process.env, PUPPETEER_DIR: tmp }
  });
  const scales = result.status === 0 ? JSON.parse(fs.readFileSync(log, 'utf8')).map(v => v.deviceScaleFactor) : null;
  return { ...result, scales, embedWidth: parseRenderedWidth(result.stdout) };
}

try {
  // As the extension and add-pullquotes call it: 2x, for both viewports.
  const usual = run('900', '.table-frame');
  assert.strictEqual(usual.status, 0, usual.stderr);
  assert.deepStrictEqual(usual.scales, [2, 2]);

  // The caller can choose, and a table's embed width is the same either way.
  const single = run('900', '.table-frame', '1');
  assert.deepStrictEqual(single.scales, [1, 1]);
  assert.strictEqual(single.embedWidth, 813);
  assert.strictEqual(usual.embedWidth, 813, "a table's embed width doesn't double at 2x");

  for (const bad of ['0', 'big', '9']) {
    const refused = run('900', '.table-frame', bad);
    assert.strictEqual(refused.status, 1);
    assert.match(refused.stderr, /scale must be a number from 1 to 4/);
  }
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}

assert.strictEqual(parseRenderedWidth('no size here'), null);

console.log('screenshotScale tests passed');

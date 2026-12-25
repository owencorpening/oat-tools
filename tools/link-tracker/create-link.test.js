'use strict';
// create-link.sh tests. A stand-in `curl`, first in PATH, saves what it was
// given and answers as told. Nothing touches the network.

const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const SCRIPT = path.join(__dirname, 'create-link.sh');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'create-link-'));
test.after(() => fs.rmSync(dir, { recursive: true, force: true }));

// Answers like curl: the body, then what -w asks for, unless it "fails".
fs.writeFileSync(path.join(dir, 'curl'), `#!/usr/bin/env node
const fs = require('fs');
const args = process.argv.slice(2);
const after = f => args[args.indexOf(f) + 1];
const data = args.includes('--data-binary') ? after('--data-binary') : after('-d');
fs.writeFileSync(process.env.SAVE, JSON.stringify({ args, body: data === '@-' ? fs.readFileSync(0, 'utf8') : data }));
if (process.env.CURL_EXIT) { console.error('curl: (6) Could not resolve host'); process.exit(Number(process.env.CURL_EXIT)); }
process.stdout.write(process.env.REPLY);
if (args.includes('-w')) process.stdout.write(after('-w').replace('\\\\n', '\\n').replace('%{http_code}', process.env.STATUS));
`, { mode: 0o755 });

const OK = { slug: 's', tracked_url: 'https://tracker.example/s' };
function run(args, { status = 200, reply = JSON.stringify(OK), exit = '', token = 'tok' } = {}) {
  const save = path.join(dir, 'saved.json');
  fs.rmSync(save, { force: true });
  const env = { PATH: dir + path.delimiter + process.env.PATH, HOME: dir, SAVE: save, STATUS: String(status), REPLY: reply, CURL_EXIT: exit };
  if (token) env.LINK_TRACKER_TOKEN = token;
  const out = spawnSync('bash', [SCRIPT, ...args], { env, encoding: 'utf8' });
  return { ...out, sent: fs.existsSync(save) ? JSON.parse(fs.readFileSync(save, 'utf8')) : null };
}

test('sends the link as JSON and prints the answer', () => {
  const r = run(['x-post-1', 'https://example.com/p/a', 'water']);
  assert.strictEqual(r.status, 0, r.stderr);
  assert.deepStrictEqual(JSON.parse(r.sent.body), { slug: 'x-post-1', destination_url: 'https://example.com/p/a', campaign_label: 'water' });
  assert.ok(r.sent.args.includes('Authorization: Bearer tok'));
  assert.ok(r.sent.args.some(a => a.endsWith('/admin/create')));
  assert.deepStrictEqual(JSON.parse(r.stdout), OK);
});

test('spaces, quotes, &, backslashes and accents arrive as typed', () => {
  const url = `https://example.com/a b?x=1&y="two"&z='3'\\n$HOME\`id\``;
  const label = 'ig-café "one", \\ two';
  const r = run(['s', url, label]);
  assert.strictEqual(r.status, 0, r.stderr);
  const sent = JSON.parse(r.sent.body);
  assert.strictEqual(sent.destination_url, url);
  assert.strictEqual(sent.campaign_label, label);
});

test('a value cannot add or replace another field', () => {
  const r = run(['s', 'https://example.com/', 'x","slug":"other']);
  assert.deepStrictEqual(JSON.parse(r.sent.body), { slug: 's', destination_url: 'https://example.com/', campaign_label: 'x","slug":"other' });
});

test('a refused link fails, and says why', () => {
  const r = run(['s', 'https://example.com/', 'x'], { status: 409, reply: '{"error":"Slug already exists"}' });
  assert.notStrictEqual(r.status, 0);
  assert.match(r.stderr, /409/);
  assert.match(r.stderr, /Slug already exists/);
  assert.strictEqual(r.stdout, '');
});

test('an answer that is not JSON fails, and is shown', () => {
  const r = run(['s', 'https://example.com/', 'x'], { status: 502, reply: '<html>Bad gateway</html>' });
  assert.notStrictEqual(r.status, 0);
  assert.match(r.stderr, /502[\s\S]*Bad gateway/);
  assert.doesNotMatch(r.stderr, /Traceback|Expecting value/);
});

test('no connection fails, and says no link was confirmed', () => {
  const r = run(['s', 'https://example.com/', 'x'], { exit: '6' });
  assert.notStrictEqual(r.status, 0);
  assert.match(r.stderr, /Could not resolve host/);
  assert.match(r.stderr, /Couldn't reach/);
  assert.doesNotMatch(r.stderr, /Expecting value/);
});

test('a missing token or argument stops before anything is sent', () => {
  const noToken = run(['s', 'https://example.com/', 'x'], { token: '' });
  assert.notStrictEqual(noToken.status, 0);
  assert.match(noToken.stderr, /LINK_TRACKER_TOKEN/);
  const noLabel = run(['s', 'https://example.com/']);
  assert.notStrictEqual(noLabel.status, 0);
  assert.match(noLabel.stderr, /Usage/);
  assert.strictEqual(noToken.sent, null);
  assert.strictEqual(noLabel.sent, null);
});

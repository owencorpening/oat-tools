'use strict';

const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const zlib = require('node:zlib');

const SCRIPT = path.join(__dirname, '..', 'export-carousel.js');
const theme = (name) => `/* @theme ${name} */\n/* @size carousel 1080px 1350px */\nsection { width: 1080px; height: 1350px; }\n`;
const DECK = '---\nmarp: true\ntheme: oat\nsize: carousel\n---\n\n# One\n\n---\n\n# Two\n';

/** Stands in for Marp: writes down how it was called, then does as MARP_DOES says. */
const FAKE = `#!${process.execPath}
const fs = require('fs');
const args = process.argv.slice(2);
fs.writeFileSync(process.env.MARP_CALLED, JSON.stringify(args));
const out = args[args.indexOf('--output') + 1];
const does = process.env.MARP_DOES;
if (does !== 'nothing') fs.writeFileSync(out, does === 'fail' || does === 'die' ? '%PDF-half' : '%PDF-new');
if (does === 'fail') process.exit(3);
if (does === 'die') process.kill(process.pid, 'SIGKILL');
`;

/** A folder with a space in its name, holding a deck, the standards' themes and the stand-in. */
function setup(t, deck = DECK) {
  const top = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-carousel-'));
  t.after(() => fs.rmSync(top, { recursive: true, force: true }));
  const dir = path.join(top, 'my decks');
  const standards = path.join(top, 'standards repo');
  for (const [folder, name] of [['templates/oat-graphics', 'oat'], ['standards', 'applied-thinking']]) {
    fs.mkdirSync(path.join(standards, folder), { recursive: true });
    fs.writeFileSync(path.join(standards, folder, `${name}.css`), theme(name));
  }
  fs.mkdirSync(dir);
  const input = path.join(dir, 'a deck.md');
  const marp = path.join(top, 'fake marp');
  const called = path.join(top, 'called.json');
  fs.writeFileSync(input, deck);
  fs.writeFileSync(marp, FAKE, { mode: 0o755 });
  const env = { ...process.env, OAT_STANDARDS_PATH: standards, MARP_BIN: marp, MARP_CALLED: called };
  const run = (args = [input], more = {}) => spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8', env: { ...env, ...more } });
  const asked = () => (fs.existsSync(called) ? JSON.parse(fs.readFileSync(called, 'utf8')) : null);
  return { top, dir, standards, input, output: path.join(dir, 'a deck.pdf'), run, asked };
}
const files = (dir) => fs.readdirSync(dir).sort();

test('exports beside the deck, in a folder with spaces, with the OAT themes for the deck to pick from', (t) => {
  const s = setup(t);
  const done = s.run();
  assert.equal(done.status, 0, done.stderr);
  assert.equal(fs.readFileSync(s.output, 'utf8'), '%PDF-new');
  assert.deepEqual(files(s.dir), ['a deck.md', 'a deck.pdf']);
  const args = s.asked();
  assert.equal(args[0], s.input);
  // Marp waits for typed input without this, when an AI or a script runs it.
  assert.ok(args.includes('--no-stdin'));
  const at = args.indexOf('--theme-set');
  assert.deepEqual(args.slice(at + 1, at + 3), [path.join(s.standards, 'templates/oat-graphics'), path.join(s.standards, 'standards')]);
  assert.ok(!args.includes('--theme'), 'the deck’s own theme must win');
});

test('a deck that names no theme gets oat, and --theme beats what the deck says', (t) => {
  const s = setup(t, '# One\n');
  s.run();
  assert.deepEqual(s.asked().slice(s.asked().indexOf('--theme'), -2), ['--theme', 'oat']);
  const css = path.join(s.dir, 'mine.css');
  fs.writeFileSync(css, theme('mine'));
  s.run([s.input, '--theme', css]);
  assert.ok(!s.asked().includes('--theme-set'));
  assert.equal(s.asked()[s.asked().indexOf('--theme') + 1], css);
});

test('a missing deck, theme file, theme name or standards folder stops before Marp runs', (t) => {
  const s = setup(t);
  const other = path.join(s.dir, 'other.md');
  fs.writeFileSync(other, DECK.replace('theme: oat', 'theme: oats'));
  for (const [args, env, says] of [
    [[path.join(s.dir, 'none.md')], {}, /input not found: .*none\.md/],
    [[s.input, '--theme', path.join(s.dir, 'none.css')], {}, /theme not found: .*none\.css/],
    [[other], {}, /theme not found: the deck uses "oats"\. Known themes: oat, applied-thinking/],
    [[s.input], { OAT_STANDARDS_PATH: path.join(s.top, 'gone') }, /theme not found: no Marp theme in/],
  ]) {
    const done = s.run(args, env);
    assert.equal(done.status, 1);
    assert.match(done.stderr, says);
  }
  assert.equal(s.asked(), null);
  assert.deepEqual(files(s.dir), ['a deck.md', 'other.md']);
});

test('a missing picture is named, instead of a PDF with a gap in it', (t) => {
  const s = setup(t, `${DECK}\n![bg right](pics/my%20dam.png) <img src='gone too.png'> ![w:200](<c d.png>)\n`);
  const done = s.run([s.input, '--allow-local-files']);
  assert.equal(done.status, 1);
  for (const name of ['pics/my dam.png', 'gone too.png', 'c d.png']) assert.ok(done.stderr.includes(path.join(s.dir, name)), name);
  assert.equal(s.asked(), null);

  fs.mkdirSync(path.join(s.dir, 'pics'));
  for (const name of ['pics/my dam.png', 'gone too.png', 'c d.png']) fs.writeFileSync(path.join(s.dir, name), 'x');
  assert.equal(s.run([s.input, '--allow-local-files']).status, 0);
  assert.ok(s.asked().includes('--allow-local-files'));
  // Without the flag Marp leaves them out and says it went well.
  const without = s.run();
  assert.equal(without.status, 1);
  assert.match(without.stderr, /Add --allow-local-files/);
});

test('pictures on the web, in code and in comments aren’t looked for on this computer', (t) => {
  const s = setup(t, `${DECK}\n![a](https://example.com/a.png)\n![b](data:image/png;base64,AA)\n\`![c](c.png)\`\n<!-- ![d](d.png) -->\n\`\`\`\n![e](e.png)\n\`\`\`\n`);
  assert.equal(s.run().status, 0);
});

for (const [does, says] of [['fail', /failed with exit code 3/], ['die', /was stopped \(SIGKILL\)/], ['nothing', /wrote nothing/]]) {
  test(`when Marp ${does === 'fail' ? 'fails' : does === 'die' ? 'is killed' : 'writes nothing'}, no half PDF is left and last time’s isn’t passed off as new`, (t) => {
    const s = setup(t);
    const first = s.run(undefined, { MARP_DOES: does });
    assert.notEqual(first.status, 0);
    assert.match(first.stderr, says);
    assert.match(first.stderr, /No PDF was made/);
    assert.deepEqual(files(s.dir), ['a deck.md']);

    const lastWeek = new Date('2026-12-18T09:00:00');
    fs.writeFileSync(s.output, '%PDF-old');
    fs.utimesSync(s.output, lastWeek, lastWeek);
    const again = s.run(undefined, { MARP_DOES: does });
    assert.notEqual(again.status, 0);
    assert.match(again.stderr, /still the one from .*2026/);
    assert.equal(fs.readFileSync(s.output, 'utf8'), '%PDF-old');
    assert.equal(fs.statSync(s.output).mtime.getTime(), lastWeek.getTime());
    assert.deepEqual(files(s.dir), ['a deck.md', 'a deck.pdf']);
  });
}

test('says how to get Marp when it isn’t installed', (t) => {
  const s = setup(t);
  const done = s.run(undefined, { MARP_BIN: path.join(s.top, 'no-marp') });
  assert.equal(done.status, 1);
  assert.match(done.stderr, /npm install -g @marp-team\/marp-cli/);
});

test('an option without its value is an error, not the default', (t) => {
  const s = setup(t);
  for (const args of [[s.input, '--output'], [s.input, '--theme', '--dry-run']]) {
    const done = s.run(args);
    assert.equal(done.status, 2);
    assert.match(done.stderr, /needs a value/);
  }
  assert.equal(s.asked(), null);
});

test('--dry-run prints a command that can be pasted into a shell, and runs nothing', (t) => {
  const s = setup(t);
  const done = s.run([s.input, '--dry-run']);
  assert.equal(s.asked(), null);
  spawnSync('sh', ['-c', done.stdout], { env: { ...process.env, MARP_CALLED: path.join(s.top, 'called.json') } });
  assert.equal(s.asked()[0], s.input);
  assert.equal(s.asked().at(-1), s.output);
});

/** A PDF's text with its compressed parts, where the page list can be, opened up after it. */
function unpacked(pdf) {
  const parts = [...pdf.matchAll(/stream\r?\n([\s\S]*?)\r?\nendstream/g)].map((m) => {
    try {
      return zlib.inflateSync(Buffer.from(m[1], 'latin1')).toString('latin1');
    } catch {
      return ''; // a picture or a font
    }
  });
  return [pdf, ...parts].join('\n');
}

const real = spawnSync('marp', ['--version'], { encoding: 'utf8' });
test('the real Marp exports a two-slide deck', { skip: real.status !== 0 && 'Marp isn’t installed (npm install -g @marp-team/marp-cli)', timeout: 120_000 }, (t) => {
  const s = setup(t);
  const done = s.run(undefined, { MARP_BIN: 'marp' });
  assert.equal(done.status, 0, done.stderr);
  const pdf = unpacked(fs.readFileSync(s.output, 'latin1'));
  assert.ok(pdf.startsWith('%PDF-'));
  assert.equal(pdf.match(/\/Type\s*\/Page\b/g)?.length, 2);
  // 1080 by 1350 pixels, in points: the theme the deck names was used.
  assert.match(pdf, /\/MediaBox\s*\[\s*0 0 810(\.\d+)? 101[23](\.\d+)?\s*\]/);
});

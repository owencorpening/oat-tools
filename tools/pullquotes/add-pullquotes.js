#!/usr/bin/env node
'use strict';

// Adds pull quotes to markdown drafts. See README.md in this folder.

const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { promisify } = require('util');
const execFile = promisify(require('child_process').execFile);
const { parseDraft, hasPullquotes, insertEmbeds, EXISTING_PULLQUOTE_RE } = require('./lib/draftText');
const { buildPrompt, parseResponse, resolveCandidates, buildStandalonePrompt, parseFailures, dropFailures, chooseSpread } = require('./lib/pickQuotes');
const { collectDrafts, assetLocation } = require('./lib/draftFiles');
const { callClaudeCli } = require('../../extensions/image-staging/lib/claudeCliClient');
const { PULLQUOTE_VARIANTS, generateQuoteDescriptor, pullquoteEmbed } = require('../../extensions/table-tools/lib/pullquoteCard');
const { findSlot, parseBlocks, singleNewlineBreaks } = require('../../extensions/table-tools/lib/pullquotePlacement');

const TABLE_TOOLS = path.join(__dirname, '../../extensions/table-tools');
const STANDALONE_CHECK = path.join(__dirname, 'standalone-check.md');
const RAW_BASE = 'https://raw.githubusercontent.com/owencorpening/oat-assets/main';
const DEV = path.join(os.homedir(), 'dev');
const MIN_QUOTES = 2;
const MAX_QUOTES = 4;
const CLOSEST = 0.9; // "about 600 words": a short draft may go down to 90% of --gap

const USAGE = `Usage: npm run add-pullquotes -- <draft.md | folder>... [options]

  --dry-run         list the picks; render nothing, change nothing
  --force           also run drafts that already have pull quotes (keeps them,
                    adds new ones in the gaps, never more than ${MAX_QUOTES} in all)
  --not="WORDS"     never pick a line containing these words (repeatable)
  --fresh           pick again instead of reusing the last picks for this text
  --variant=NAME    light (default) or navy
  --gap=600         words between two cards; a short draft may go down to 90% of it
  --jobs=6          drafts worked on at the same time
  --model=NAME      default claude-sonnet-5-6
  --assets=PATH     oat-assets checkout (default ~/dev/oat-assets)
  --drafts-root=PATH  default ~/dev/oat-content/drafts
  --report=FILE     also write the results as JSON`;

function parseArgs(argv) {
  const options = {
    paths: [], not: [], dryRun: false, force: false, fresh: false, variant: 'light', gap: 600, jobs: 6,
    model: 'claude-sonnet-5-6', assets: path.join(DEV, 'oat-assets'),
    draftsRoot: path.join(DEV, 'oat-content', 'drafts'), report: null,
    sop: path.join(DEV, 'oat-standards', 'sops', 'guardrails', 'sop-pullquote-selection.md'),
    cache: path.join(os.homedir(), '.cache', 'oat-pullquotes')
  };
  const flags = { '--dry-run': 'dryRun', '--force': 'force', '--fresh': 'fresh' };
  const values = {
    '--variant': 'variant', '--gap': 'gap', '--jobs': 'jobs', '--model': 'model', '--assets': 'assets',
    '--drafts-root': 'draftsRoot', '--report': 'report'
  };
  for (const arg of argv) {
    const [name, ...rest] = arg.split('=');
    if (flags[arg]) options[flags[arg]] = true;
    else if (name === '--not' && rest.length) options.not.push(rest.join('='));
    else if (values[name] && rest.length) options[values[name]] = rest.join('=');
    else if (arg.startsWith('--')) throw new Error(`Unknown option ${arg}\n\n${USAGE}`);
    else options.paths.push(path.resolve(arg));
  }
  options.gap = Number(options.gap);
  options.jobs = Number(options.jobs);
  if (!options.paths.length) throw new Error(USAGE);
  if (!PULLQUOTE_VARIANTS[options.variant]) throw new Error(`Unknown variant "${options.variant}": use light or navy.`);
  if (!(options.gap > 0)) throw new Error('--gap must be a number above 0.');
  if (!Number.isInteger(options.jobs) || options.jobs < 1) throw new Error('--jobs must be a whole number above 0.');
  return options;
}

// Answers are kept per question, so the run after a dry run places exactly
// what the dry run listed and costs nothing.
async function askOnce(systemPromptFile, userText, options, ask, parse) {
  const system = fs.readFileSync(systemPromptFile, 'utf8');
  const key = crypto.createHash('sha256').update([options.model, system, userText].join('\0')).digest('hex');
  const file = path.join(options.cache, `${key}.json`);
  if (!options.fresh && fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, 'utf8'));
  const answer = parse(await ask({ model: options.model, systemPromptFile, userText }));
  fs.mkdirSync(options.cache, { recursive: true });
  fs.writeFileSync(file, JSON.stringify(answer));
  return answer;
}

async function candidatesFor(parsed, options, ask) {
  const candidates = resolveCandidates(parsed, await askOnce(options.sop, buildPrompt(parsed), options, ask, parseResponse));
  if (!candidates.length) return [];
  return dropFailures(candidates,
    await askOnce(STANDALONE_CHECK, buildStandalonePrompt(candidates), options, ask, parseFailures));
}

function existingCardPositions(parsed) {
  const positions = [];
  let before = 0;
  parsed.lines.forEach((line, index) => {
    for (const s of parsed.sentences) if (s.endLine < index) before = Math.max(before, s.words);
    if (EXISTING_PULLQUOTE_RE.test(line)) positions.push(before);
  });
  return positions;
}

async function renderCard(text, variant, outPng) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-pullquote-'));
  try {
    const html = path.join(tmp, 'card.html');
    fs.writeFileSync(html, PULLQUOTE_VARIANTS[variant](text));
    fs.mkdirSync(path.dirname(outPng), { recursive: true });
    await execFile('bash', [path.join(TABLE_TOOLS, 'scripts', 'screenshot-html.sh'), html, outPng, '900', '.pullquote-frame'], {
      env: { ...process.env, PUPPETEER_DIR: TABLE_TOOLS }
    });
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

async function processDraft(file, options, { ask = callClaudeCli, render = renderCard } = {}) {
  const markdown = fs.readFileSync(file, 'utf8');
  const already = hasPullquotes(markdown);
  if (already && !options.force) return { file, status: 'skipped', reason: 'already has pull quotes' };

  const parsed = parseDraft(markdown);
  const breaks = singleNewlineBreaks(parsed.lines);
  if (breaks.length) {
    return { file, status: 'skipped', reason: `paragraphs split by single newlines (from line ${breaks[0] + 1}): add blank lines between paragraphs first` };
  }
  const taken = already ? existingCardPositions(parsed) : [];
  const room = MAX_QUOTES - taken.length;
  const least = already ? 1 : MIN_QUOTES;
  if (room < 1) return { file, status: 'skipped', reason: `already has ${taken.length} pull quotes` };

  const usable = parsed.sentences.filter(s => !s.reject);
  const span = usable.length ? usable[usable.length - 1].words - usable[0].words : 0;
  if (!already && span < options.gap * CLOSEST) {
    return { file, status: 'skipped', reason: `too short for two quotes about ${options.gap} words apart` };
  }

  const candidates = (await candidatesFor(parsed, options, ask))
    .filter(c => !options.not.some(text => c.text.includes(text)));
  let picks = placeAll(parsed, chooseSpread(candidates, { gap: options.gap, max: room, taken }));
  if (picks.length < least) picks = placeAll(parsed, chooseSpread(candidates, { gap: options.gap * CLOSEST, max: room, taken }));
  if (picks.length < least) {
    return { file, status: 'skipped', reason: `found ${picks.length} good enough at this spacing with room for the card, need ${least}` };
  }

  const { dir, prefix } = assetLocation(file, options.draftsRoot);
  const names = new Set();
  const quotes = picks.map(pick => {
    const base = `${prefix}-pullquote-${generateQuoteDescriptor(pick.text)}`;
    let name = base;
    for (let n = 2; names.has(name); n++) name = `${base}-${n}`;
    names.add(name);
    return { ...pick, png: `${dir}/${name}.png`, heading: headingAbove(parsed.lines, pick.endLine) };
  });

  if (!options.dryRun) {
    for (const q of quotes) await render(q.text, options.variant, path.join(options.assets, q.png));
    fs.writeFileSync(file, insertEmbeds(parsed, quotes.map(q => ({
      endLine: q.slot.afterLine, embed: pullquoteEmbed(`${RAW_BASE}/${q.png}`, q.text)
    }))));
  }
  return { file, status: options.dryRun ? 'planned' : 'added', totalWords: parsed.totalWords, quotes };
}

// Where each card goes: at least three paragraphs from its sentence, in another section
// (oat-standards sops/formatting/sop-pullquote-placement.md). A pick with no
// such place is dropped rather than put beside its line.
function placeAll(parsed, picks) {
  const blocks = parseBlocks(parsed.lines);
  const reserved = [];
  const placed = [];
  for (const pick of picks) {
    const slot = findSlot(parsed.lines, pick.endLine, { blocks, reserved });
    if (!slot) continue;
    reserved.push(slot.afterLine);
    placed.push({ ...pick, slot });
  }
  return placed;
}

function headingAbove(lines, line) {
  for (let i = line; i >= 0; i--) {
    const match = /^#{1,6}\s+(.*)/.exec(lines[i]);
    if (match) return match[1].replace(/[*_]+/g, '').trim();
  }
  return '(opening)';
}

function print(result, draftsRoot) {
  const name = path.relative(draftsRoot, result.file);
  if (!result.quotes) return console.log(`- ${name}: ${result.status}, ${result.reason}`);
  console.log(`+ ${name}: ${result.quotes.length} ${result.status} (${result.totalWords} words)`);
  for (const q of result.quotes) {
    const where = q.slot ? `, card ${q.slot.between} paragraphs ${q.slot.before ? 'before' : 'after'} it` : '';
    console.log(`    at word ${q.words}, under "${q.heading}"${where}: ${q.text}`);
  }
}

async function main(argv) {
  const options = parseArgs(argv);
  const files = [];
  const results = [];
  for (const target of options.paths) {
    if (fs.statSync(target).isDirectory()) {
      const found = collectDrafts(target, options.draftsRoot);
      files.push(...found.drafts);
      results.push(...found.leftOut.map(x => ({ file: x.file, status: 'left out', reason: x.reason })));
    } else files.push(target);
  }
  for (const result of results) print(result, options.draftsRoot);

  // Each draft is its own file, so they can be worked on side by side.
  let failed = 0;
  let next = 0;
  const done = new Array(files.length);
  const worker = async () => {
    while (next < files.length) {
      const index = next++;
      try {
        done[index] = await processDraft(files[index], options);
      } catch (err) {
        failed++;
        done[index] = { file: files[index], status: 'failed', reason: err.message };
      }
    }
  };
  await Promise.all(Array.from({ length: options.jobs }, worker));
  for (const result of done) print(result, options.draftsRoot);
  results.push(...done);
  if (options.report) fs.writeFileSync(options.report, JSON.stringify(results, null, 2));
  if (results.some(r => r.status === 'added')) {
    console.log(`\nCards are in ${options.assets}. Commit and push them before the drafts, or the image links will 404.`);
  }
  if (failed) process.exitCode = 1;
}

if (require.main === module) {
  main(process.argv.slice(2)).catch(err => { console.error(err.message); process.exit(1); });
}

module.exports = { parseArgs, processDraft, existingCardPositions, placeAll };

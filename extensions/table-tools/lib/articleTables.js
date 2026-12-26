'use strict';

// Tables whose source is a CSV beside the article (oat-standards
// sops/strategy/proposal-drive-free-tables.md):
//   extractTables  markdown tables -> tables/<name>.csv; the article is not touched
//   renderTables   those CSVs -> PNG + CSV in oat-assets, and a <figure> in the
//                  article under a marker: <!-- oat-table: tables/<name>.csv -->
// No Google service, Worker or token is involved. An optional
// tables/<name>.meta.json holds { "caption", "alt", "totalRow" }.

const cp = require('child_process');
const fs = require('fs');
const path = require('path');
const { parseTables, hiddenLines } = require('./parseTables');
const { parseCsv, stringifyCsv, readTable } = require('./csv');
const { generateDescriptor, inferTableCaption } = require('./tableNames');
const { ensureTableImage } = require('./tableImage');
const { escapeHtml } = require('./pullquoteCard');
const { computeRepairs } = require('./figureRepair');

const ASSETS_REPO = 'owencorpening/oat-assets';
const RAW_BASE = `https://raw.githubusercontent.com/${ASSETS_REPO}/main`;
const PAGE_BASE = `https://github.com/${ASSETS_REPO}/blob/main`; // GitHub shows a CSV there as a table
const MARKER_RE = /^\s*<!--\s*oat-table:\s*(.+?\.csv)\s*-->\s*$/i;

// ── Extract ──────────────────────────────────────────────────────────────────

// part: "09" for a series part, or a slug ("already-doing-it") for an article
// that isn't one. Returns [{ line, csv, status }]: written, unchanged, or
// conflict (a CSV of that name holds something else; force overwrites it).
function extractTables(articlePath, { part, force = false } = {}) {
  const prefix = namePrefix(part);
  const text = fs.readFileSync(articlePath, 'utf8');
  const dir = path.join(path.dirname(articlePath), 'tables');
  const onDisk = readCsvs(dir);
  // A table that is already a figure is gone from the markdown, but its name is taken.
  const taken = new Set(findMarkers(text.split('\n')).map(m => path.basename(m.csv, '.csv')));
  const results = [];

  for (const table of parseTables(text)) {
    const rows = tableToRows(table);
    const line = table.startLine + 1;
    const same = [...onDisk].find(([name, found]) => !taken.has(name) && sameRows(found, rows));
    if (same) {
      taken.add(same[0]);
      results.push({ line, csv: `tables/${same[0]}.csv`, status: 'unchanged' });
      continue;
    }
    const name = freeName(`${prefix}-table-${generateDescriptor(rows[0])}`, taken);
    taken.add(name);
    if (onDisk.has(name) && !force) {
      results.push({ line, csv: `tables/${name}.csv`, status: 'conflict' });
      continue;
    }
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, `${name}.csv`), stringifyCsv(rows), 'utf8');
    results.push({ line, csv: `tables/${name}.csv`, status: 'written' });
  }
  return results;
}

function namePrefix(part) {
  const value = String(part ?? '').trim();
  if (!/^[A-Za-z0-9][A-Za-z0-9-]*$/.test(value)) {
    throw new Error('a part number (09) or an article slug (already-doing-it) is needed: letters, digits and hyphens');
  }
  return /^\d/.test(value) ? `part${value}` : value;
}

function freeName(base, taken) {
  for (let n = 1; ; n++) {
    const name = n === 1 ? base : `${base}${n}`;
    if (!taken.has(name)) return name;
  }
}

function readCsvs(dir) {
  const found = new Map();
  if (!fs.existsSync(dir)) return found;
  for (const file of fs.readdirSync(dir).filter(f => f.endsWith('.csv')).sort()) {
    let rows = null; // unreadable: the name is taken, the content matches nothing
    try { rows = parseCsv(fs.readFileSync(path.join(dir, file), 'utf8')); } catch { /* reported when it is rendered */ }
    found.set(path.basename(file, '.csv'), rows);
  }
  return found;
}

// What a cell says rather than how markdown spells it: <br> is a line break
// and \$ a dollar sign. Rows get the header's length, as a markdown viewer shows them.
function tableToRows({ headers, rows }) {
  const cell = value => String(value ?? '')
    .replace(/\s*<br\s*\/?>\s*/gi, '\n')
    .replace(/\\([!-/:-@[-`{-~])/g, '$1');
  return [headers, ...rows].map(row => headers.map((_, i) => cell(row[i])));
}

function sameRows(a, b) {
  return Boolean(a) && a.length === b.length && b.every((row, i) =>
    a[i].length <= row.length && row.every((value, j) => (a[i][j] ?? '') === value));
}

// ── Render ───────────────────────────────────────────────────────────────────

// Renders every marked figure and every markdown table that has its CSV.
// series is needed the first time; after that it is read from the figure.
// Returns { changed, files, tables: [{ line, csv, status, message }] } where
// status is rendered, unchanged or failed, and files are the paths in
// assetsDir to publish. What fails is left as it was; the rest goes on.
async function renderTables(articlePath, { series, assetsDir, screenshot, screenshotOptions } = {}) {
  if (!assetsDir) throw new Error('assetsDir is required');
  const before = fs.readFileSync(articlePath, 'utf8');
  const eol = before.includes('\r\n') ? '\r\n' : '\n';
  const lines = before.split(/\r?\n/);
  const root = path.dirname(articlePath);
  const files = new Set();
  const tables = [];
  const edits = [];

  for (const place of findPlaces(before, lines, root)) {
    const result = { line: place.start + 1, csv: place.csv, status: 'failed' };
    tables.push(result);
    try {
      if (place.problem) throw new Error(place.problem);
      const source = readSource(root, place.csv);
      const folder = assetFolder(source.name, series, place.figure);
      const outDir = path.join(assetsDir, folder);
      const outPng = path.join(outDir, `${source.name}.png`);

      const { width, rendered } = await ensureTableImage({
        headers: source.headers.map(shownText), rows: source.rows.map(row => row.map(shownText)),
        totalRow: source.meta.totalRow === true, outPng, screenshot, screenshotOptions
      });
      const copied = writeIfChanged(path.join(outDir, `${source.name}.csv`), source.bytes);
      for (const file of [`${source.name}.png`, `${source.name}.csv`, ...addProvenance(outDir)]) {
        files.add(path.posix.join(folder, file));
      }

      const figure = makeFigure({ ...source, folder, width, previous: place.figure });
      const now = [`<!-- oat-table: ${place.csv} -->`, ...figure];
      const was = lines.slice(place.start, place.end + 1);
      if (now.join('\n') !== was.join('\n')) edits.push({ ...place, now });
      result.status = rendered || copied || edits.at(-1)?.start === place.start ? 'rendered' : 'unchanged';
      if (place.figure && /<source\b/i.test(place.figure.join('\n'))) {
        result.message = 'the figure also has a phone version, which was not rendered again';
      }
    } catch (err) {
      result.message = err.message;
    }
  }

  const next = [...lines];
  for (const edit of [...edits].reverse()) next.splice(edit.start, edit.end - edit.start + 1, ...edit.now);
  // A new figure shifts the numbers of the ones after it.
  if (edits.some(edit => !edit.figure)) {
    for (const repair of computeRepairs(next)) next[repair.lineIdx] = repair.newLine;
  }
  const changed = edits.length > 0;
  if (changed) fs.writeFileSync(articlePath, next.join(eol), 'utf8');
  return { changed, files: [...files], tables };
}

function findMarkers(lines) {
  const hidden = hiddenLines(lines);
  return lines.flatMap((line, i) => {
    const match = hidden[i] ? null : MARKER_RE.exec(line);
    return match ? [{ line: i, csv: match[1] }] : [];
  });
}

// Where figures go, in reading order: { start, end, csv, figure?, problem? }.
function findPlaces(text, lines, root) {
  const tables = parseTables(text);
  const places = [];
  const used = new Set();

  for (const { line, csv } of findMarkers(lines)) {
    used.add(path.basename(csv, '.csv'));
    let next = line + 1;
    while (next < lines.length && !lines[next].trim()) next++;
    const table = tables.find(t => t.startLine === next);
    if (/^\s*<figure\b/i.test(lines[next] || '')) {
      let end = next;
      while (end < lines.length && !/<\/figure>/i.test(lines[end])) end++;
      if (end === lines.length) places.push({ start: line, end: line, csv, problem: 'its <figure> is never closed' });
      else places.push({ start: line, end, csv, figure: lines.slice(next, end + 1) });
    } else if (table) {
      table.marked = true;
      places.push({ start: line, end: table.endLine, csv, ...mustMatch(root, csv, table) });
    } else {
      places.push({ start: line, end: line, csv });
    }
  }

  const onDisk = readCsvs(path.join(root, 'tables'));
  const counts = {};
  for (const table of tables) {
    const rows = tableToRows(table);
    const descriptor = generateDescriptor(rows[0]);
    counts[descriptor] = (counts[descriptor] || 0) + 1;
    if (table.marked) continue;
    const place = { start: table.startLine, end: table.endLine };
    const same = [...onDisk].find(([name, found]) => !used.has(name) && sameRows(found, rows));
    if (same) {
      used.add(same[0]);
      places.push({ ...place, csv: `tables/${same[0]}.csv` });
      continue;
    }
    // Never pick one of two versions of the data for the author.
    const ending = `-table-${descriptor}${counts[descriptor] > 1 ? counts[descriptor] : ''}`;
    const near = [...onDisk.keys()].find(name => !used.has(name) && name.endsWith(ending));
    places.push({
      ...place,
      csv: near ? `tables/${near}.csv` : null,
      problem: near ? differs(`tables/${near}.csv`) : 'no CSV holds this table: extract it first'
    });
  }
  return places.sort((a, b) => a.start - b.start);
}

function mustMatch(root, csv, table) {
  try {
    return sameRows(parseCsv(fs.readFileSync(resolveCsv(root, csv), 'utf8')), tableToRows(table)) ? {} : { problem: differs(csv) };
  } catch {
    return {}; // readSource says what is wrong with the file
  }
}

function differs(csv) {
  return `the table here and ${csv} differ: to keep the table, extract again with force; ` +
    `to keep the CSV, replace the table with <!-- oat-table: ${csv} -->`;
}

function resolveCsv(root, csv) {
  const file = path.resolve(root, csv);
  if (path.relative(root, file).startsWith('..')) throw new Error(`${csv} is outside the article's folder`);
  return file;
}

function readSource(root, csv) {
  const file = resolveCsv(root, csv);
  if (!fs.existsSync(file)) throw new Error(`${csv} does not exist: if it was renamed, change the name in the marker too`);
  const bytes = fs.readFileSync(file);
  let table;
  try {
    table = readTable(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  } catch (err) {
    throw new Error(`${csv}: ${err instanceof TypeError ? 'it is not UTF-8 text' : err.message}`);
  }
  const metaFile = file.replace(/\.csv$/i, '.meta.json');
  let meta = {};
  if (fs.existsSync(metaFile)) {
    try { meta = JSON.parse(fs.readFileSync(metaFile, 'utf8')) || {}; } catch (err) {
      throw new Error(`${path.basename(metaFile)} can't be read: ${err.message}`);
    }
  }
  return { ...table, bytes, meta, name: path.basename(file).replace(/\.csv$/i, '') };
}

// A link in a cell stays whole in the CSV; a picture can only show its words.
function shownText(value) {
  // The address may hold brackets of its own, as Wikipedia's do, and a title may follow it.
  return value.replace(/\[([^\]]+)\]\((?:https?:|mailto:)(?:[^()\s]|\([^()\s]*\))*(?:\s+"[^"]*")?\)/g, '$1');
}

// generated/<series>/part-09 for part09-table-x, generated/<series>/<slug> for <slug>-table-x.
function assetFolder(name, series, figure) {
  if (!series) {
    const src = /\bsrc="https:\/\/raw\.githubusercontent\.com\/[^/]+\/[^/]+\/main\/([^"]+)\/[^"/]+"/.exec((figure || []).join('\n'));
    if (src) return src[1].split('/').map(decodeURIComponent).join('/');
    throw new Error('a series is needed the first time a table is rendered');
  }
  if (!/^[\w-]+$/.test(series)) throw new Error('the series is a folder name: letters, digits, hyphens and underscores');
  const prefix = /^(.+?)-table-/.exec(name);
  if (!prefix) throw new Error(`the name must look like part09-table-… or <article>-table-…, not ${name}`);
  return `generated/${series}/${prefix[1].replace(/^part(?=\d)/, 'part-')}`;
}

function writeIfChanged(file, bytes) {
  if (fs.existsSync(file) && fs.readFileSync(file).equals(bytes)) return false;
  fs.writeFileSync(file, bytes);
  return true;
}

// oat-assets keeps these per folder and some are written by hand, so only
// missing ones are added.
function addProvenance(outDir) {
  const wanted = {
    'url.txt': "Owen Corpening original — tables rendered from the article's own CSVs, kept beside them here.\n",
    'license.txt': 'Owen Corpening original — all rights reserved\n',
    'photographer.txt': 'Owen Corpening\n'
  };
  return Object.keys(wanted).filter(name => {
    const file = path.join(outDir, name);
    if (fs.existsSync(file)) return false;
    fs.writeFileSync(file, wanted[name], 'utf8');
    return true;
  });
}

// A new figure, or the previous one with its picture and link brought up to
// date. Captions and alt text written by hand in the article are kept unless
// meta.json gives others.
function makeFigure({ name, headers, meta, folder, width, previous }) {
  const urlPath = [...folder.split('/'), name].map(encodeURIComponent).join('/');
  const src = `${RAW_BASE}/${urlPath}.png`;
  const href = `${PAGE_BASE}/${urlPath}.csv`;
  const inline = text => escapeHtml(String(text).replace(/\s+/g, ' ').trim()).replace(/\$/g, '&#36;');
  const link = `<a href="${href}">View full data table</a>`;

  if (previous) {
    let html = previous.join('\n').replace(/<img\b[^>]*>/i, img => {
      let tag = setAttribute(setAttribute(img, 'width', width), 'src', src);
      if (meta.alt) tag = setAttribute(tag, 'alt', inline(meta.alt));
      return tag;
    });
    html = html.replace(/<a href="[^"]*">View full data table<\/a>/, () => link);
    if (meta.caption) {
      html = html.replace(/<figcaption>(Figure(?: \d+)? — )?[\s\S]*?<\/figcaption>/, (_, number = '') =>
        `<figcaption>${number}${inline(meta.caption)}<br>${link}</figcaption>`);
    }
    return html.split('\n');
  }

  const shown = headers.map(shownText);
  return [
    '<figure>',
    `  <img width="${width}" src="${src}" alt="${inline(meta.alt || `Data table with the columns ${shown.join(', ')}`)}">`,
    `  <figcaption>Figure — ${inline(meta.caption || inferTableCaption(shown))}<br>${link}</figcaption>`,
    '</figure>'
  ];
}

function setAttribute(tag, name, value) {
  const at = new RegExp(`(\\s${name}=)"[^"]*"`, 'i');
  return at.test(tag) ? tag.replace(at, (_, start) => `${start}"${value}"`) : tag.replace(/^<img/i, start => `${start} ${name}="${value}"`);
}

// ── Publish ──────────────────────────────────────────────────────────────────

// Commits these files, and nothing else that may be waiting there, and pushes.
async function publishAssets(assetsDir, files, message) {
  const git = (...args) => new Promise((resolve, reject) => {
    cp.execFile('git', ['-C', assetsDir, ...args], (err, stdout, stderr) =>
      err ? reject(new Error((stderr || stdout || err.message).trim())) : resolve(stdout));
  });
  if (!files.length) return false;
  await git('add', '--', ...files);
  const committed = Boolean((await git('status', '--porcelain', '--', ...files)).trim());
  if (committed) await git('commit', '-m', message, '--', ...files);
  await git('push');
  return committed;
}

module.exports = { extractTables, renderTables, publishAssets };

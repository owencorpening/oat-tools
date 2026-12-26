#!/usr/bin/env node
'use strict';
// Lists image folders in oat-assets that nothing seems to use (oat-tools #8).
// It only reports. It can't delete, and has no option to.
//
//   node tools/assets/replaced-assets-report.js [--ledger <export.json>]
//       [--assets <oat-assets>] [--content <oat-content>] [--also <folder>] ...
//       [--kept] [--json]
//
// A folder is listed only if all three are true:
//   1. nothing in oat-content, in this repo or elsewhere in oat-assets names it
//   2. no placement in the ledger uses it
//   3. it has no uncommitted changes
// Rule 2 needs a saved export of the ledger. This never asks the live one:
// without an export, nothing is called safe. Details: tools/assets/README.md.
// Exit code 0: it ran, whatever it found. 2: it couldn't run.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const TOOLS = path.resolve(__dirname, '../..');
const PICTURE = /\.(?:png|jpe?g|gif|webp|avif|svg|bmp|tiff?|heic)$/i;
// Never listed: the brand kits, and what isn't article art.
const NEVER = ['brand', 'template', 'docs', 'scripts'];
// Lists of every folder there is. Being on one doesn't mean being used.
const INVENTORIES = /^docs\/provenance-[^/]*$/;
// Files that every folder has, so their names say nothing.
const COMMON = /^(?:url|license|photographer|photographer_url|provider_id|retrieved_at|attribution_text|download_location_pinged|sources?|readme|provenance|api_response)\.\w+$/i;
const CODE = /\.(?:[cm]?[jt]sx?|py|sh|bash|gs|toml|ya?ml)$/i;
const SKIP_DIRS = new Set(['.git', 'node_modules', '.venv', '__pycache__']);
const LARGEST = 64 * 1024 * 1024;

function parseArgs(argv) {
  const opts = { also: [] };
  const names = { '--assets': 'assets', '--content': 'content', '--ledger': 'ledger', '--also': 'also' };
  for (let i = 0; i < argv.length; i++) {
    const key = argv[i];
    if (key === '--kept') opts.kept = true;
    else if (key === '--json') opts.json = true;
    else if (key in names) {
      const value = argv[++i];
      if (value === undefined || value.startsWith('--')) throw new Error(`missing value for ${key}`);
      if (key === '--also') opts.also.push(value); else opts[names[key]] = value;
    } else throw new Error(`unknown option ${key}`);
  }
  return opts;
}

// --- reading -------------------------------------------------------------

// Every file under a folder. A folder that can't be read is an error: what it
// says could be the one mention that matters.
function filesUnder(dir, base = '') {
  return fs.readdirSync(path.join(dir, base), { withFileTypes: true }).flatMap(entry => {
    const name = base ? `${base}/${entry.name}` : entry.name;
    if (entry.isDirectory()) return SKIP_DIRS.has(entry.name) ? [] : filesUnder(dir, name);
    return entry.isFile() ? [name] : [];
  });
}

// Text the way names are compared: every form an address can take becomes the
// plain one. %20 and %2520, &amp;, \/ in JSON, \_ in Markdown, capitals.
function plain(text) {
  let out = text;
  for (let i = 0; i < 3 && /%[0-9a-f]{2}/i.test(out); i++) {
    out = out.replace(/(?:%[0-9a-f]{2})+/gi, run => {
      try { return decodeURIComponent(run); } catch { return run; }
    });
  }
  return out
    .replace(/\\u([0-9a-f]{4})/gi, (_, hex) => String.fromCharCode(parseInt(hex, 16)))
    .replace(/&#x([0-9a-f]{1,5});/gi, (_, hex) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&#(\d{1,6});/g, (_, n) => String.fromCodePoint(Math.min(Number(n), 0x10ffff)))
    .replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&')
    .replace(/\\([^\w\s])/g, '$1')
    .normalize('NFC').toLowerCase();
}

// Text files of a folder, as { where, text, code }.
function readTexts(dir, label, leaveOut = () => false) {
  const texts = [];
  for (const name of filesUnder(dir)) {
    const full = path.join(dir, name);
    if (leaveOut(name) || /\.(?:png|jpe?g|gif|webp|avif|pdf|kra|mp4|webm|mp3|wav|zip|vsix|ico|woff2?|ttf|otf|sqlite)$/i.test(name)) continue;
    const size = fs.statSync(full).size;
    if (size > LARGEST) throw new Error(`${full} is too large to search`);
    const bytes = fs.readFileSync(full);
    if (bytes.subarray(0, 8000).includes(0)) continue;
    texts.push({ where: `${label}/${name}`, name, text: plain(bytes.toString('utf8')), code: CODE.test(name) });
  }
  return texts;
}

const WORD = /[\p{L}\p{N}_-]/u;
// Whether `text` names `what` itself: "part-1" isn't in "part-10", nor "map" in
// "old-map" or "map-2".
function names(text, what) {
  for (let at = text.indexOf(what); at >= 0; at = text.indexOf(what, at + 1)) {
    const after = text.slice(at + what.length, at + what.length + 2);
    if (at > 0 && WORD.test(text[at - 1])) continue;
    if (after && WORD.test(after[0])) continue;
    // "map.png" isn't "map.png.txt", but may end a sentence.
    if (after[0] === '.' && after[1] && WORD.test(after[1])) continue;
    return true;
  }
  return false;
}

// --- the ledger ------------------------------------------------------------

// Rows from a saved export: { asset: [...], asset_placement: [...] }, or what
// `wrangler d1 execute --json` prints for the query in the README.
function readLedger(file) {
  let data;
  try {
    data = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch (e) {
    throw new Error(`the ledger export can't be read: ${e.message}`);
  }
  if (Array.isArray(data)) {
    const [assets, placements] = data.map(part => part && part.success !== false && part.results);
    data = { asset: assets, asset_placement: placements };
  }
  const assets = data && data.asset;
  const placements = data && data.asset_placement;
  if (!Array.isArray(assets) || !Array.isArray(placements)) throw new Error('the ledger export needs both tables, asset and asset_placement');
  if (assets.some(a => !a || !a.id) || placements.some(p => !p || !p.id || !p.asset_id || !p.status)) {
    throw new Error('the ledger export has rows without an id, asset_id or status');
  }
  const byId = new Map(assets.map(a => [a.id, a]));
  const used = [];
  const unplaced = []; // placements that don't say which folder they use
  for (const p of placements) {
    if (p.status === 'removed') continue;
    const asset = byId.get(p.asset_id);
    const text = plain([asset && asset.asset_path, asset && asset.raw_asset_url, p.snippet, p.draft_location_json]
      .filter(Boolean).join('\n'));
    if (asset && (asset.asset_path || asset.raw_asset_url)) used.push({ id: p.id, status: p.status, text });
    else {
      unplaced.push(p.id);
      if (text) used.push({ id: p.id, status: p.status, text });
    }
  }
  return { used, unplaced, assets: assets.length, placements: placements.length };
}

// --- oat-assets --------------------------------------------------------------

// Git without its habit of refreshing the index, which would be a write.
function git(dir, ...args) {
  const run = spawnSync('git', ['-C', dir, ...args], {
    encoding: 'utf8', maxBuffer: 1 << 28, env: { ...process.env, GIT_OPTIONAL_LOCKS: '0', LC_ALL: 'C' }
  });
  if (run.status !== 0) throw new Error(`git ${args[0]} failed in ${dir}: ${(run.stderr || String(run.error)).trim()}`);
  return run.stdout;
}

// Changed, new and ignored files.
function dirtyFiles(dir) {
  const parts = git(dir, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignored').split('\0');
  const dirty = [];
  for (let i = 0; i < parts.length; i++) {
    if (!parts[i]) continue;
    dirty.push(parts[i].slice(3));
    if (/^(?:[RC].|.[RC])/.test(parts[i])) dirty.push(parts[++i]); // the old name
  }
  return dirty;
}

function imageFolders(files) {
  const folders = new Map();
  for (const name of files) {
    if (!PICTURE.test(name)) continue;
    const dir = path.posix.dirname(name);
    if (dir === '.' || NEVER.includes(dir.split('/')[0])) continue;
    folders.set(dir, []);
  }
  // Only a folder's own files: a folder inside it is a folder of its own.
  for (const name of files) folders.get(path.posix.dirname(name))?.push(path.posix.basename(name));
  return folders;
}

// --- the three rules ----------------------------------------------------------

function report({ assets, content, tools = TOOLS, also = [], ledger = null }) {
  const files = filesUnder(assets);
  const folders = imageFolders(files);
  const inAssets = readTexts(assets, 'oat-assets', name => INVENTORIES.test(name));
  const texts = [
    ...readTexts(content, 'oat-content'),
    ...readTexts(tools, 'oat-tools'),
    ...also.flatMap(dir => readTexts(dir, path.basename(path.resolve(dir))))
  ];
  const dirty = dirtyFiles(assets);
  const rows = [];

  for (const [folder, own] of [...folders].sort(([a], [b]) => a.localeCompare(b))) {
    const why = [];
    const place = plain(folder);
    const others = inAssets.filter(t => path.posix.dirname(t.name) !== folder);
    const parents = place.split('/').map((_, i, all) => all.slice(0, i).join('/')).filter(p => p.includes('/'));
    const inside = own.filter(name => !COMMON.test(name)).map(plain);

    // 1. Named anywhere: by its path, by a file in it, or, in code, by a folder
    // above it, since a script may read all that is in there.
    for (const t of [...texts, ...others]) {
      if (names(t.text, place)) why.push({ rule: 1, text: `named in ${t.where}` });
      else {
        const file = inside.find(name => names(t.text, name));
        if (file) why.push({ rule: 1, text: `${file} is named in ${t.where}` });
        else if (t.code) {
          const parent = parents.find(p => names(t.text.replace(new RegExp(`${escape(p)}/[\\p{L}\\p{N}]`, 'gu'), ' '), p));
          if (parent) why.push({ rule: 1, text: `${parent}/ is named in ${t.where}` });
        }
      }
    }
    // 2. Placed, says the ledger.
    if (ledger) {
      for (const p of ledger.used) {
        if (names(p.text, place) || inside.some(name => names(p.text, name))) why.push({ rule: 2, text: `placement ${p.id} (${p.status}) uses it` });
      }
    }
    // 3. Uncommitted, in it or in a folder inside it. "dir/" is a whole new folder.
    const changed = dirty.filter(name => name.startsWith(`${folder}/`) || (name.endsWith('/') && `${folder}/`.startsWith(name)));
    if (changed.length) why.push({ rule: 3, text: `uncommitted changes: ${changed.slice(0, 3).join(', ')}${changed.length > 3 ? ` and ${changed.length - 3} more` : ''}` });

    const bytes = own.reduce((sum, name) => sum + fs.statSync(path.join(assets, folder, name)).size, 0);
    rows.push({ folder, files: own.length, bytes, why });
  }
  for (const row of rows) {
    if (!row.why.length) row.lastCommit = git(assets, 'log', '-1', '--format=%cs', '--', row.folder).trim() || 'never';
  }
  const ledgerChecked = Boolean(ledger) && !ledger.unplaced.length;
  return {
    ledgerChecked,
    unplaced: ledger ? ledger.unplaced : [],
    folders: rows.length,
    listed: rows.filter(r => !r.why.length),
    kept: rows.filter(r => r.why.length)
  };
}

const escape = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const size = bytes => (bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(bytes / 1e3)} KB`);
const total = rows => size(rows.reduce((sum, r) => sum + r.bytes, 0));
const meet = n => (n === 1 ? 'meets' : 'meet');
const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;

function print(r, { ledgerFile, kept }) {
  const out = [];
  const { listed } = r;
  if (r.ledgerChecked) {
    out.push(`${count(listed.length, 'image folder')} of ${r.folders} ${meet(listed.length)} all three rules (${total(listed)}).`);
  } else {
    out.push(ledgerFile
      ? `Rule 2 can't be settled: ${count(r.unplaced.length, 'placement')} in the ledger export ${r.unplaced.length === 1 ? "doesn't" : "don't"} say which folder ${r.unplaced.length === 1 ? 'it uses' : 'they use'}.`
      : 'Rule 2 (no placement in the ledger uses it) was NOT checked: no --ledger export was given.');
    out.push('So nothing here is called safe to delete.', '',
      `${count(listed.length, 'image folder')} of ${r.folders} ${meet(listed.length)} the other rules (${total(listed)}).`);
  }
  const reason = r.ledgerChecked ? 'not named anywhere, no placement, no uncommitted changes' : 'not named anywhere, no uncommitted changes; ledger not settled';
  if (listed.length) out.push('');
  for (const row of [...listed].sort((a, b) => b.bytes - a.bytes)) {
    out.push(`${size(row.bytes).padStart(8)}  ${row.lastCommit}  ${row.folder}`, `${' '.repeat(22)}${reason}`);
  }
  const by = rule => r.kept.filter(row => row.why.some(w => w.rule === rule)).length;
  out.push('', `Kept: ${count(r.kept.length, 'folder')} (${total(r.kept)}). Named somewhere: ${by(1)}. Placed: ${r.ledgerChecked || ledgerFile ? by(2) : 'not checked'}. Uncommitted changes: ${by(3)}.`);
  if (kept) {
    for (const row of r.kept) {
      out.push(`  ${row.folder}`);
      for (const w of row.why.slice(0, 5)) out.push(`      ${w.text}`);
      if (row.why.length > 5) out.push(`      and ${row.why.length - 5} more`);
    }
  } else if (r.kept.length) out.push('Add --kept to see why each one is kept.');
  out.push('Nothing was changed. Published pages, other repos and other branches may still use a listed picture.');
  return out.join('\n');
}

function main(argv) {
  const opts = parseArgs(argv);
  const home = name => path.join(os.homedir(), 'dev', name);
  const assets = path.resolve(opts.assets || process.env.OAT_ASSET_REPO_PATH || home('oat-assets'));
  const content = path.resolve(opts.content || home('oat-content'));
  for (const dir of [assets, content, ...opts.also]) {
    if (!fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) throw new Error(`no folder ${dir}`);
  }
  // A folder inside another repo would give that repo's answer about changes.
  if (fs.realpathSync(git(assets, 'rev-parse', '--show-toplevel').trim()) !== fs.realpathSync(assets)) throw new Error(`${assets} is not the top of a git repo`);
  const ledger = opts.ledger ? readLedger(opts.ledger) : null;
  const result = report({ assets, content, also: opts.also, ledger });
  console.log(opts.json ? JSON.stringify(result, null, 2) : print(result, { ledgerFile: opts.ledger, kept: opts.kept }));
}

if (require.main === module) {
  try {
    main(process.argv.slice(2));
  } catch (e) {
    console.error(`replaced-assets-report: ${e.message}`);
    process.exitCode = 2;
  }
}

module.exports = { imageFolders, names, plain, readLedger, report };

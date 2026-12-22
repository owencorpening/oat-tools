'use strict';

const fs = require('fs');
const path = require('path');

const IGNORE_FILE = '.pullquoteignore';

// Files that sit beside drafts but are not articles.
const NOT_ARTICLE_RE = /^(?:readme|claude|agents|setup|pullquotes|blockquotes_mapping)\.md$|^header-|carousel/i;
const SKIP_DIRS = new Set(['_archive', '_source', 'node_modules']);

// Shared with images already published: these series folders exist in oat-assets.
const SERIES = { conquestGenetics: 'conquest-genetics' };

function kebab(text) {
  return text.normalize('NFKD').replace(/[’'"“”]/g, '').replace(/([a-z0-9])([A-Z])/g, '$1-$2')
    .replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase();
}

// Where a draft's cards go, following the folders already in oat-assets:
// generated/<series>/part-NN/partNN-pullquote-… for a numbered part of a main
// series, generated/<series>/<slug>/<slug>-pullquote-… for everything else.
function assetLocation(draftPath, draftsRoot) {
  const relative = path.relative(draftsRoot, draftPath);
  const inside = relative && !relative.startsWith('..');
  const top = inside && relative.includes(path.sep) ? relative.split(path.sep)[0] : 'standalone';
  const series = SERIES[top] || (/^(?:CNG)$/.test(top) ? top : kebab(top));
  const stem = path.basename(draftPath, '.md');
  const part = /^(?:water-doctrine-|cng-)?part-(\d+)\b/.exec(stem);
  if (part) return { dir: `generated/${series}/part-${part[1]}`, prefix: `part${part[1]}` };
  const slug = kebab(stem);
  return { dir: `generated/${series}/${slug}`, prefix: slug };
}

function readIgnoreList(draftsRoot) {
  const file = path.join(draftsRoot, IGNORE_FILE);
  if (!fs.existsSync(file)) return new Map();
  const entries = new Map();
  let reason = 'not an article';
  for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    const text = line.trim();
    if (!text) continue;
    if (text.startsWith('#')) reason = text.replace(/^#+\s*/, '');
    else entries.set(text, reason);
  }
  return entries;
}

function isStub(file, markdown) {
  if (/stub/i.test(path.basename(file))) return true;
  const head = markdown.split(/\r?\n/).slice(0, 15).filter(line => !line.includes('.md'));
  return head.some(line => /\bstub\b/i.test(line) || /^\W*status\W+concept\b/i.test(line));
}

// Sorts the markdown under a folder into drafts to run and files left out,
// each with its reason. A file named on the command line skips this sort.
function collectDrafts(folder, draftsRoot) {
  const ignore = readIgnoreList(draftsRoot);
  const drafts = [];
  const leftOut = [];
  const walk = dir => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (!SKIP_DIRS.has(entry.name) && !entry.name.startsWith('.')) walk(full);
        continue;
      }
      if (!entry.isFile() || !entry.name.endsWith('.md')) continue;
      const relative = path.relative(draftsRoot, full).split(path.sep).join('/');
      if (NOT_ARTICLE_RE.test(entry.name)) leftOut.push({ file: full, reason: 'carousel, header or repo notes' });
      else if (ignore.has(relative)) leftOut.push({ file: full, reason: ignore.get(relative) });
      else if (isStub(full, fs.readFileSync(full, 'utf8'))) leftOut.push({ file: full, reason: 'stub, not written yet' });
      else drafts.push(full);
    }
  };
  walk(folder);
  return { drafts, leftOut };
}

module.exports = { collectDrafts, assetLocation, isStub, kebab, readIgnoreList };

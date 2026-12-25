#!/usr/bin/env node
'use strict';
// Reports dead and moved links in oat-content's articles. It only reports:
// it never changes an article.
//
//   node tools/content-links/check-links.js [file or folder ...]
//       [--content <oat-content>] [--assets <oat-assets>] [--fresh]
//       [--pause 1] [--timeout 20] [--minutes 30] [--json <file>]
//
// With no file or folder it reads all of drafts/ and published/. Options and
// what each answer means: tools/README.md, "Finding dead links".
// Exit code 0: no dead links. 1: some. 2: it couldn't run.

const dns = require('dns/promises');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { findArticles, findLinks, partsOfMarkdown } = require('./find-links');
const { WebAsker, isScriptPart } = require('./ask-web');

const ASSETS_RE = /^https:\/\/(?:raw\.githubusercontent\.com\/owencorpening\/oat-assets\/|github\.com\/owencorpening\/oat-assets\/(?:blob|raw)\/)(?:refs\/heads\/)?main\/([^?#]+)/;
const DEAD = new Set(['gone', 'missing file', 'missing part', 'empty', 'bad address']);

function parseArgs(argv) {
  const opts = { targets: [], pause: 1, timeout: 20, minutes: 30 };
  const names = { '--content': 'content', '--assets': 'assets', '--json': 'json', '--cache': 'cache' };
  const numbers = { '--pause': 'pause', '--timeout': 'timeout', '--minutes': 'minutes' };
  for (let i = 0; i < argv.length; i++) {
    const key = argv[i];
    if (key === '--fresh') opts.fresh = true;
    else if (key in names || key in numbers) {
      const value = argv[++i];
      if (value === undefined) throw new Error(`missing value for ${key}`);
      if (key in numbers && !(Number(value) >= 0)) throw new Error(`${key} needs a number`);
      opts[names[key] || numbers[key]] = key in numbers ? Number(value) : value;
    } else if (key.startsWith('--')) throw new Error(`unknown option ${key}`);
    else opts.targets.push(key);
  }
  return opts;
}

// The nearest folder above that holds drafts/ and published/.
function findContent(from) {
  for (let dir = path.resolve(from); ; dir = path.dirname(dir)) {
    if (['drafts', 'published'].every(name => fs.existsSync(path.join(dir, name)))) return dir;
    if (dir === path.dirname(dir)) return null;
  }
}

// What oat-assets has on GitHub, as far as this checkout knows; else its files.
function readAssets(dir) {
  if (!dir || !fs.existsSync(dir)) return null;
  const git = spawnSync('git', ['-C', dir, 'ls-tree', '-r', '-z', '--name-only', 'origin/main'],
    { encoding: 'utf8', maxBuffer: 1 << 28 });
  if (git.status === 0) {
    const names = new Set(git.stdout.split('\0'));
    return name => names.has(name);
  }
  return name => fs.existsSync(path.join(dir, name));
}

const canFind = host => dns.lookup(host).then(() => true, () => false);
const decode = s => { try { return decodeURIComponent(s); } catch { return s; } };

// A link inside the checkout: a file, a folder or a #part of an article.
function checkLocal(url, article, root) {
  if (url === '' || url === '#') return { state: 'empty', detail: 'goes nowhere' };
  const [, name, part] = /^([^?#]*)(?:\?[^#]*)?(?:#(.*))?$/s.exec(url);
  const base = name.startsWith('/') ? root : path.dirname(article);
  const file = name ? path.join(base, decode(name)) : article;
  if (!fs.existsSync(file)) return { state: 'missing file', detail: '' };
  if (part && file.endsWith('.md') && !partsOfMarkdown(fs.readFileSync(file, 'utf8')).has(decode(part))) {
    return { state: 'missing part', detail: `no #${part}` };
  }
  return { state: 'fine', detail: '' };
}

async function checkLinks(opts, log = () => {}) {
  const root = opts.content ? path.resolve(opts.content) : findContent(opts.targets[0] || '.');
  if (!root || !fs.existsSync(root)) throw new Error('no oat-content checkout here. Give its path with --content');
  const targets = opts.targets.length ? opts.targets.map(t => path.resolve(t)) : ['drafts', 'published'].map(d => path.join(root, d));
  for (const t of targets) if (!fs.existsSync(t)) throw new Error(`${t} doesn't exist`);
  const articles = [...new Set(targets.flatMap(findArticles))];
  if (!articles.length) throw new Error('no articles there (_as-published and -as-live.md files are left out)');

  const assets = readAssets(opts.assets ? path.resolve(opts.assets) : path.join(root, '..', 'oat-assets'));
  const web = new WebAsker({ ...opts, cacheFile: opts.cache, deadline: Date.now() + opts.minutes * 60000 });
  const links = [];
  const parts = new Map(); // page -> the #parts wanted of it
  for (const article of articles) {
    for (const link of findLinks(fs.readFileSync(article, 'utf8'))) {
      const item = { article: path.relative(root, article), ...link };
      links.push(item);
      if (!/^(?:[a-z][a-z0-9+.-]+:|\/\/)/i.test(link.url)) {
        item.answer = checkLocal(link.url, article, root);
        continue;
      }
      if (!/^(?:https?:)?\/\//i.test(link.url)) { // mailto: and the like
        item.answer = { state: 'fine', detail: 'not a web page' };
        continue;
      }
      let url;
      try {
        url = new URL(link.url.startsWith('//') ? `https:${link.url}` : link.url);
      } catch {
        item.answer = { state: 'bad address', detail: "can't be opened" };
        continue;
      }
      item.outside = true;
      const asset = ASSETS_RE.exec(url.href);
      if (asset && assets && assets(decode(asset[1]))) {
        item.answer = { state: 'fine', detail: 'in oat-assets' };
        continue;
      }
      item.part = url.hash.slice(1);
      url.hash = '';
      item.page = url.href;
      if (!parts.has(item.page)) parts.set(item.page, new Set());
      if (!isScriptPart(item.part)) parts.get(item.page).add(item.part);
    }
  }

  log(`${articles.length} articles, ${links.length} links. Asking about ${parts.size} pages on ` +
    `${new Set([...parts.keys()].map(p => new URL(p).host)).size} sites...`);
  let done = 0;
  try {
    await Promise.all([...parts].map(async ([page, wanted]) => {
      await web.page(page, [...wanted]);
      if (++done % 50 === 0) {
        web.save(); // so a run that is stopped isn't lost
        log(`  ${done} of ${parts.size}`);
      }
    }));
    for (const item of links) {
      if (!item.page) continue;
      item.answer = await web.page(item.page);
      const { state, parts: found } = item.answer;
      if ((state === 'fine' || state === 'moved') && item.part && found[item.part] === false) {
        item.answer = { ...item.answer, state: 'missing part', detail: `the page is there, but not #${item.part}` };
      }
    }
    // Without a connection every site looks gone. Don't say so, or remember it.
    const answers = [...parts.keys()].map(page => web.cache[page] || {});
    if (web.asked && answers.length && answers.every(a => a.noSite) && !(await canFind('github.com'))) {
      for (const page of parts.keys()) delete web.cache[page];
      throw new Error('no site could be found, so this computer seems to be offline');
    }
  } finally {
    web.save();
  }
  return { articles, links, asked: web.asked };
}

const LABEL = {
  gone: 'GONE', 'missing file': 'NO SUCH FILE', 'missing part': 'NO SUCH PART', empty: 'EMPTY LINK',
  'bad address': 'BAD ADDRESS', moved: 'MOVED'
};

function report({ articles, links, asked }) {
  const out = [];
  const short = s => (s.length > 70 ? `${s.slice(0, 67)}...` : s);
  const listed = links.filter(l => l.answer.state in LABEL);
  for (const article of new Set(listed.map(l => l.article))) {
    out.push('', article);
    for (const l of listed.filter(x => x.article === article)) {
      const { state, detail, to } = l.answer;
      out.push(`  line ${l.line}  ${LABEL[state]}${detail ? ` (${detail})` : ''}  "${short(l.text)}"`, `      ${l.url}`);
      if (state === 'moved') out.push(`      -> ${to}${l.part ? `#${l.part}` : ''}`);
    }
  }

  const unknown = [
    ['blocked', 'Closed to scripts, so open these yourself'], ['slow', 'Too slow to answer'],
    ['unsure', "Something went wrong, so it can't tell"], ['unchecked', 'Not checked: the time ran out. Run it again to go on']
  ];
  for (const [state, title] of unknown) {
    const these = links.filter(l => l.answer.state === state);
    if (!these.length) continue;
    out.push('', `${title}:`);
    for (const url of new Set(these.map(l => l.url))) {
      const uses = these.filter(l => l.url === url);
      const more = uses.length > 1 ? ` and ${uses.length - 1} more` : '';
      out.push(`  ${url}  (${uses[0].answer.detail})`, `      ${uses[0].article}:${uses[0].line}${more}`);
    }
  }

  const count = test => links.filter(test).length;
  const dead = count(l => DEAD.has(l.answer.state));
  out.push('', `${articles.length} articles, ${links.length} links (${count(l => l.outside)} outside).`,
    `Dead: ${dead}. Moved for good: ${count(l => l.answer.state === 'moved')}. ` +
    unknown.map(([state], i) => `${['Blocked', 'Slow', 'Unsure', 'Not checked'][i]}: ${count(l => l.answer.state === state)}.`).join(' ') +
    ` Fine: ${count(l => l.answer.state === 'fine')}.`,
    `${asked} requests sent; the rest came from the cache or this computer.`);
  return { text: out.join('\n'), dead };
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  opts.cache ||= path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), '.cache'), 'oat-content-links', 'answers.json');
  const result = await checkLinks(opts, line => console.error(line));
  const { text, dead } = report(result);
  console.log(text);
  if (opts.json) {
    fs.writeFileSync(opts.json, JSON.stringify(result.links.map(({ article, line, text: words, url, answer }) =>
      ({ article, line, text: words, url, state: answer.state, detail: answer.detail, to: answer.to })), null, 2));
  }
  process.exitCode = dead ? 1 : 0;
}

if (require.main === module) {
  main().catch(error => {
    console.error(`Error: ${error.message}`);
    process.exitCode = 2;
  });
}

module.exports = { checkLinks, report, findContent, parseArgs };

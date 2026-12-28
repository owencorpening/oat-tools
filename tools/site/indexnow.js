#!/usr/bin/env node
'use strict';

// Tells search engines which pages a publish added or changed (IndexNow:
// Bing, Yandex, Seznam, Naver and others share one ping; Google doesn't use it).
//
//   node tools/site/indexnow.js --site-dir <oat-web checkout> --since <commit>
//       [--base https://owensappliedthinking.com/] [--wait 600] [--dry-run]
//
// --site-dir is oat-web as just pushed, and --since is the commit it was at
// before. A page is sent when it is in sitemap.xml and is new since then or its
// content differs (lib/pageContent.js), so a design change sends nothing. A
// publish that changes every page is not sent either: IndexNow isn't for
// submitting a whole site, and the sitemap covers it.
// It first waits, up to --wait seconds, until GitHub Pages serves those pages
// and the key file, because the engines read both straight away.
// --dry-run prints the request and sends nothing (and doesn't wait).
// Exit code 0 when sent or nothing to send, 1 on a problem, 2 on bad arguments.
// oat-content's "Publish site" workflow runs it with continue-on-error, so a
// failed ping is logged and never fails a publish.

const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { INDEXNOW_KEY } = require('./lib/indexNowKey');
const { pageContent } = require('./lib/pageContent');
const { sitemapUrls, localFile, waitForBuild } = require('./check-live');

const ENDPOINT = 'https://api.indexnow.org/indexnow';

function parseArgs(argv) {
  const opts = { wait: 600, dryRun: false };
  for (let i = 0; i < argv.length; i++) {
    const key = argv[i];
    if (key === '--dry-run') { opts.dryRun = true; continue; }
    const value = argv[++i];
    if (value === undefined) throw new Error(`missing value for ${key}`);
    if (key === '--site-dir') opts.siteDir = value;
    else if (key === '--since') opts.since = value;
    else if (key === '--base') opts.base = value;
    else if (key === '--wait') opts.wait = Number(value);
    else throw new Error(`unknown option ${key}`);
  }
  if (!opts.siteDir) throw new Error('--site-dir is required');
  if (!opts.since || opts.since.startsWith('-')) throw new Error('--since must be a commit');
  if (!Number.isFinite(opts.wait) || opts.wait < 0) throw new Error('--wait must be a number of seconds');
  if (!opts.base) opts.base = `https://${fs.readFileSync(path.join(opts.siteDir, 'CNAME'), 'utf8').trim()}/`;
  opts.base = opts.base.replace(/\/?$/, '/');
  return opts;
}

function changedUrls({ siteDir, since, base }) {
  const git = (...args) => execFileSync('git', ['-C', siteDir, ...args], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'] });
  git('rev-parse', '--verify', `${since}^{commit}`); // a bad commit is an error, not "every page is new"
  const before = new Set(git('ls-tree', '-r', '--name-only', '-z', since).split('\0'));
  const all = sitemapUrls(siteDir);
  const changed = all.filter((url) => {
    const file = localFile(siteDir, base, url);
    const rel = path.relative(siteDir, file).split(path.sep).join('/');
    return !before.has(rel) || pageContent(git('show', `${since}:${rel}`)) !== pageContent(fs.readFileSync(file, 'utf8'));
  });
  return { all, changed };
}

function buildRequest(base, urlList) {
  return {
    url: ENDPOINT,
    method: 'POST',
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
    body: JSON.stringify({ host: new URL(base).host, key: INDEXNOW_KEY, keyLocation: `${base}${INDEXNOW_KEY}.txt`, urlList }, null, 2)
  };
}

async function run(opts, { fetchImpl = fetch, sleep = (ms) => new Promise((r) => setTimeout(r, ms)), log = console.log } = {}) {
  const { siteDir, base, wait, dryRun } = opts;
  const { all, changed } = changedUrls(opts);
  if (changed.length === 0) { log('IndexNow: no page was added or changed, so nothing to send.'); return; }
  if (changed.length === all.length) { log(`IndexNow: all ${all.length} pages changed; not sent, because the whole site is never submitted.`); return; }
  const request = buildRequest(base, changed);
  if (dryRun) {
    log(`Dry run, nothing sent. The request would be:\n\n${request.method} ${request.url}\nContent-Type: ${request.headers['Content-Type']}\n\n${request.body}`);
    return;
  }
  const stale = await waitForBuild({ siteDir, base, urls: [...changed, `${base}${INDEXNOW_KEY}.txt`], wait, fetchImpl, sleep, log });
  if (stale.length) throw new Error(`not sent, because GitHub Pages isn't serving the new build yet: ${stale.join(', ')}`);
  const { url, ...init } = request;
  const res = await fetchImpl(url, { ...init, signal: AbortSignal.timeout(30000) });
  if (res.status !== 200 && res.status !== 202) throw new Error(`the server answered HTTP ${res.status}: ${(await res.text()).slice(0, 300)}`);
  log(`IndexNow: sent ${changed.length} page(s), HTTP ${res.status}${res.status === 202 ? ' (accepted; key check pending)' : ''}:\n  ${changed.join('\n  ')}`);
}

if (require.main === module) {
  let opts;
  try { opts = parseArgs(process.argv.slice(2)); } catch (e) { console.error(e.message); process.exit(2); }
  run(opts).catch((e) => {
    // ::warning:: puts it on the workflow run's page.
    console.log(`${process.env.GITHUB_ACTIONS ? '::warning title=IndexNow ping failed::' : ''}IndexNow ping failed: ${String(e.message).replace(/\s*\n\s*/g, ' ')}`);
    process.exitCode = 1;
  });
}

module.exports = { parseArgs, changedUrls, buildRequest, run, ENDPOINT };

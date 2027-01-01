#!/usr/bin/env node
// Checks the live site after a publish: waits until GitHub Pages serves the
// build that is on oat-web's main branch, then checks every page's link
// preview the way a share does (LinkedIn's Post Inspector, Messages, Slack):
//
//   - og:title, og:description, og:url (the page's canonical address),
//     og:image and twitter:card are present;
//   - every preview image loads, is an image, and matches og:image:width
//     and og:image:height when the page gives them;
//   - product pages (/tools/<name>/...) have a description of 100 to 160
//     characters (LinkedIn warns under 100; Google cuts snippets near 155).
//     Shorter descriptions elsewhere are listed but don't fail the check.
//
// Usage: node tools/site/check-live.js --site-dir <oat-web checkout>
//          [--base https://owensappliedthinking.com/] [--wait 900]
// --site-dir is a checkout of oat-web (the published files); its sitemap.xml
// lists the pages, and its files are what "the new build is live" means.
// --base defaults to https:// plus the checkout's CNAME. --wait is how many
// seconds to wait for Pages to serve the new build (default 900).
// Exit code 0 when everything passes, 1 on a problem, 2 on bad arguments.
// Uses only Node's built-in fetch (Node 18+); no dependencies.

const fs = require('fs');
const path = require('path');

const MIN_DESC = 100;
const MAX_DESC = 160;
const POLL_SECONDS = 30;

function parseArgs(argv) {
  const opts = { wait: 900 };
  for (let i = 0; i < argv.length; i += 2) {
    const [key, value] = [argv[i], argv[i + 1]];
    if (value === undefined) throw new Error(`missing value for ${key}`);
    if (key === '--site-dir') opts.siteDir = value;
    else if (key === '--base') opts.base = value;
    else if (key === '--wait') opts.wait = Number(value);
    else throw new Error(`unknown option ${key}`);
  }
  if (!opts.siteDir) throw new Error('--site-dir is required');
  if (!Number.isFinite(opts.wait) || opts.wait < 0) throw new Error('--wait must be a number of seconds');
  if (!opts.base) {
    const cname = path.join(opts.siteDir, 'CNAME');
    if (!fs.existsSync(cname)) throw new Error('no --base given and the site has no CNAME file');
    opts.base = `https://${fs.readFileSync(cname, 'utf8').trim()}/`;
  }
  opts.base = opts.base.replace(/\/?$/, '/');
  return opts;
}

const decode = (s) => s.replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&lt;/g, '<')
  .replace(/&gt;/g, '>').replace(/&amp;/g, '&');

// The page's link-preview tags and canonical link, as { 'og:title': ..., canonical: ... }.
function previewTags(html) {
  const head = html.slice(0, html.search(/<\/head>/i) + 1 || html.length);
  const tags = {};
  for (const m of head.matchAll(/<meta\s+(?:property|name)="([^"]+)"\s+content="([^"]*)"\s*\/?>/gi)) {
    if (!(m[1] in tags)) tags[m[1]] = decode(m[2]);
  }
  const canon = /<link\s+rel="canonical"\s+href="([^"]*)"/i.exec(head);
  if (canon) tags.canonical = decode(canon[1]);
  return tags;
}

// Problems with one page's tags: [{ level: 'error' | 'note', text }].
function checkTags(url, tags, base) {
  const out = [];
  const err = (text) => out.push({ level: 'error', text });
  for (const t of ['og:title', 'og:description', 'og:url', 'og:image', 'twitter:card', 'twitter:image']) {
    if (!tags[t]) err(`no ${t}`);
  }
  if (tags['og:url'] && tags['og:url'] !== url) err(`og:url is ${tags['og:url']}, not the page's address`);
  if (tags.canonical && tags.canonical !== url) err(`canonical link is ${tags.canonical}, not the page's address`);
  const desc = tags['og:description'];
  if (desc) {
    const product = /^tools\/[^/]+\//.test(url.slice(base.length));
    if (desc.length < MIN_DESC || desc.length > MAX_DESC) {
      out.push({ level: product ? 'error' : 'note',
        text: `description is ${desc.length} characters (${MIN_DESC}–${MAX_DESC} wanted)` });
    }
  }
  return out;
}

// Width and height from a PNG, JPEG, GIF or WebP file's header, or null.
function imageSize(buf) {
  if (buf.length > 24 && buf.readUInt32BE(0) === 0x89504e47) return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
  if (buf.length > 10 && buf.toString('ascii', 0, 3) === 'GIF') return { width: buf.readUInt16LE(6), height: buf.readUInt16LE(8) };
  if (buf.length > 30 && buf.toString('ascii', 0, 4) === 'RIFF' && buf.toString('ascii', 8, 12) === 'WEBP') {
    const kind = buf.toString('ascii', 12, 16);
    if (kind === 'VP8X') return { width: 1 + buf.readUIntLE(24, 3), height: 1 + buf.readUIntLE(27, 3) };
    if (kind === 'VP8 ') return { width: buf.readUInt16LE(26) & 0x3fff, height: buf.readUInt16LE(28) & 0x3fff };
    if (kind === 'VP8L') { const b = buf.readUInt32LE(21); return { width: (b & 0x3fff) + 1, height: ((b >> 14) & 0x3fff) + 1 }; }
  }
  if (buf.length > 4 && buf[0] === 0xff && buf[1] === 0xd8) {
    let i = 2;
    while (i + 9 < buf.length) {
      if (buf[i] !== 0xff) { i++; continue; }
      const marker = buf[i + 1];
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
        return { width: buf.readUInt16BE(i + 7), height: buf.readUInt16BE(i + 5) };
      }
      i += 2 + buf.readUInt16BE(i + 2);
    }
  }
  return null;
}

// Local file for a page address: <site-dir>/<path>/index.html.
function localFile(siteDir, base, url) {
  const rel = decodeURI(url.slice(base.length));
  return path.join(siteDir, rel.endsWith('/') || rel === '' ? rel + 'index.html' : rel);
}

function sitemapUrls(siteDir) {
  const xml = fs.readFileSync(path.join(siteDir, 'sitemap.xml'), 'utf8');
  return [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => decode(m[1]));
}

// A cache-busting query, so the check reads what Pages serves now rather than
// a copy GitHub's CDN kept from before the publish.
const fresh = (url, tag) => `${url}${url.includes('?') ? '&' : '?'}live-check=${tag}`;

async function fetchText(fetchImpl, url) {
  const res = await fetchImpl(url, { redirect: 'follow' });
  return { status: res.status, body: res.status === 200 ? await res.text() : '' };
}

// Waits until every page in the sitemap is served exactly as built. Returns
// the pages still different when time ran out (empty when the build is live).
async function waitForBuild({ siteDir, base, urls, wait, fetchImpl, sleep, log }) {
  const deadline = Date.now() + wait * 1000;
  for (let round = 1; ; round++) {
    const stale = [];
    for (const url of urls) {
      const want = fs.readFileSync(localFile(siteDir, base, url), 'utf8');
      const got = await fetchText(fetchImpl, fresh(url, `${Date.now()}-${round}`));
      if (got.status !== 200 || got.body !== want) stale.push(`${url} (${got.status === 200 ? 'old content' : `HTTP ${got.status}`})`);
    }
    if (stale.length === 0) { log(`The new build is live (${urls.length} pages match).`); return []; }
    if (Date.now() + POLL_SECONDS * 1000 > deadline) return stale;
    log(`Waiting for GitHub Pages: ${stale.length} of ${urls.length} pages not updated yet.`);
    await sleep(POLL_SECONDS * 1000);
  }
}

async function checkImage(fetchImpl, url, width, height) {
  let res;
  try { res = await fetchImpl(url, { redirect: 'follow' }); } catch (e) { return `can't be fetched: ${e.message}`; }
  if (res.status !== 200) return `answers HTTP ${res.status}`;
  const type = res.headers.get('content-type') || '';
  if (!type.startsWith('image/')) return `is served as ${type || 'no type'}, not an image`;
  const size = imageSize(Buffer.from(await res.arrayBuffer()));
  if (!size) return null;   // a format this check can't size; it loaded, which is what matters
  if ((width && size.width !== width) || (height && size.height !== height)) {
    return `is ${size.width}×${size.height}, but the page says ${width || '?'}×${height || '?'}`;
  }
  return null;
}

async function run(opts, { fetchImpl = fetch, sleep = (ms) => new Promise((r) => setTimeout(r, ms)), log = console.log } = {}) {
  const { siteDir, base, wait } = opts;
  const urls = sitemapUrls(siteDir);
  if (urls.length === 0) throw new Error('the sitemap lists no pages');
  const errors = [];
  const notes = [];

  const stale = await waitForBuild({ siteDir, base, urls, wait, fetchImpl, sleep, log });
  if (stale.length) {
    errors.push(`After ${Math.round(wait / 60)} min, GitHub Pages still isn't serving the new build for ${stale.length} page(s):\n  ${stale.join('\n  ')}`);
    return { errors, notes, pages: urls.length };
  }

  const images = new Map();   // image URL -> { width, height, pages: [] }
  for (const url of urls) {
    const tags = previewTags(fs.readFileSync(localFile(siteDir, base, url), 'utf8'));
    for (const p of checkTags(url, tags, base)) (p.level === 'error' ? errors : notes).push(`${url}: ${p.text}`);
    const img = tags['og:image'];
    if (img) {
      const w = Number(tags['og:image:width']) || 0;
      const h = Number(tags['og:image:height']) || 0;
      const key = `${img} ${w}x${h}`;
      if (!images.has(key)) images.set(key, { img, w, h, pages: [] });
      images.get(key).pages.push(url);
    }
  }
  for (const { img, w, h, pages } of images.values()) {
    const problem = await checkImage(fetchImpl, img, w, h);
    if (problem) errors.push(`Preview image ${img} ${problem} (used by ${pages.length === 1 ? pages[0] : `${pages.length} pages, e.g. ${pages[0]}`})`);
  }
  return { errors, notes, pages: urls.length, images: images.size };
}

function report({ errors, notes, pages, images }, log = console.log) {
  const lines = [];
  if (errors.length === 0) lines.push(`Live site OK: ${pages} pages and ${images} preview images checked.`);
  else lines.push(`Live site check found ${errors.length} problem(s):`, ...errors.map((e) => `- ${e}`));
  if (notes.length) lines.push('', `${notes.length} page(s) outside /tools/ with descriptions outside ${MIN_DESC}–${MAX_DESC} characters (not a failure; oat-tools#61):`, ...notes.map((n) => `- ${n}`));
  const text = lines.join('\n');
  log(text);
  if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, `## Live site check\n\n${text}\n`);
}

if (require.main === module) {
  let opts;
  try { opts = parseArgs(process.argv.slice(2)); } catch (e) { console.error(e.message); process.exit(2); }
  run(opts).then((result) => { report(result); process.exit(result.errors.length ? 1 : 0); },
    (e) => { console.error(`Live site check failed to run: ${e.message}`); process.exit(1); });
}

module.exports = { parseArgs, previewTags, checkTags, imageSize, sitemapUrls, localFile, waitForBuild, run, report };

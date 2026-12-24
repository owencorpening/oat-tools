'use strict';

// Copies every image a published article uses into the site output, and
// points the page at the copy. Only images found in published article HTML
// are fetched. A failed download stops the build.

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const { isBrandLine } = require('./render');
const { isCard } = require('../../../extensions/table-tools/lib/pullquotePlacement');

const EXT_BY_TYPE = {
  'image/png': '.png',
  'image/jpeg': '.jpg',
  'image/gif': '.gif',
  'image/webp': '.webp',
  'image/svg+xml': '.svg',
  'image/avif': '.avif'
};

// Pixel size read from the file's own header, for width/height on <img> so the
// page doesn't jump as images load. PNG, GIF, JPEG and WebP; null otherwise.
function imageSize(b) {
  if (b.length >= 24 && b.readUInt32BE(0) === 0x89504e47 && b.toString('ascii', 12, 16) === 'IHDR') {
    return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  }
  if (b.length >= 10 && b.toString('ascii', 0, 3) === 'GIF') {
    return { width: b.readUInt16LE(6), height: b.readUInt16LE(8) };
  }
  if (b.length >= 30 && b.toString('ascii', 0, 4) === 'RIFF' && b.toString('ascii', 8, 12) === 'WEBP') {
    const kind = b.toString('ascii', 12, 16);
    if (kind === 'VP8 ') return { width: b.readUInt16LE(26) & 0x3fff, height: b.readUInt16LE(28) & 0x3fff };
    if (kind === 'VP8L') {
      const bits = b.readUInt32LE(21);
      return { width: (bits & 0x3fff) + 1, height: ((bits >> 14) & 0x3fff) + 1 };
    }
    if (kind === 'VP8X') return { width: b.readUIntLE(24, 3) + 1, height: b.readUIntLE(27, 3) + 1 };
    return null;
  }
  if (b.length >= 4 && b[0] === 0xff && b[1] === 0xd8) {
    let i = 2;
    while (i + 9 < b.length) {
      if (b[i] !== 0xff) return null;
      const marker = b[i + 1];
      if (marker === 0xff) { i += 1; continue; }
      const len = b.readUInt16BE(i + 2);
      // Start-of-frame markers (C0-CF, except C4 DHT, C8 JPG, CC DAC).
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
        return { height: b.readUInt16BE(i + 5), width: b.readUInt16BE(i + 7) };
      }
      i += 2 + len;
    }
  }
  return null;
}

// The images a page uses: every <img src>, and every <source srcset> (the
// <picture> way to give phones their own image). A srcset must be one plain
// URL: a list of candidates ("a.png 1x, b.png 2x") stops the build, because
// the site's CSP would block the uncopied ones.
function imageSources(html) {
  const out = [];
  const re = /<img\b[^>]*\bsrc="([^"]+)"|<source\b[^>]*\bsrcset="([^"]+)"/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    if (m[2] && /\s/.test(m[2].trim())) {
      throw new Error(`image ${m[2]}: <source srcset> must be a single URL`);
    }
    out.push((m[1] || m[2].trim()).replace(/&amp;/g, '&'));
  }
  return out;
}

// GitHub's raw file host limits requests from shared CI machines. With a
// token (set OAT_GITHUB_TOKEN in CI) the limit is much higher. The token is
// sent to that host only.
function requestOptions(url) {
  const opts = { redirect: 'follow', headers: { 'user-agent': 'oat-site-build' } };
  const token = process.env.OAT_GITHUB_TOKEN;
  if (token && new URL(url).hostname === 'raw.githubusercontent.com') {
    opts.headers.authorization = `token ${token}`;
  }
  return opts;
}

const RETRY_STATUS = new Set([429, 500, 502, 503, 504]);
const DEFAULT_RETRY_DELAYS_MS = [2000, 8000, 20000];
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Retries busy or rate-limited answers (429, 5xx) and network errors a few
// times before failing. A 404 fails at once.
async function downloadImage(url, fetchImpl, retryDelaysMs = DEFAULT_RETRY_DELAYS_MS) {
  let res;
  for (let attempt = 0; ; attempt += 1) {
    let failure;
    try {
      res = await fetchImpl(url, requestOptions(url));
      if (!RETRY_STATUS.has(res.status)) break;
      const detail = (await res.text().catch(() => '')).replace(/\s+/g, ' ').trim().slice(0, 120);
      failure = `HTTP ${res.status}${detail ? ` (${detail})` : ''}`;
    } catch (err) {
      failure = err.cause ? err.cause.message : err.message;
    }
    if (attempt >= retryDelaysMs.length) {
      throw new Error(`image ${url}: ${failure} after ${attempt + 1} tries`);
    }
    await sleep(retryDelaysMs[attempt]);
  }
  if (!res.ok) throw new Error(`image ${url}: HTTP ${res.status}`);
  const type = (res.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
  const ext = EXT_BY_TYPE[type];
  if (!ext) throw new Error(`image ${url}: unexpected content type "${type || 'none'}"`);
  const bytes = Buffer.from(await res.arrayBuffer());
  const name = `${crypto.createHash('sha256').update(bytes).digest('hex').slice(0, 16)}${ext}`;
  return { name, bytes, size: imageSize(bytes) };
}

// pages: [{ html }]; returns a Map of original URL -> "assets/<file>". The
// map's .sizes holds "assets/<file>" -> { width, height } where known.
async function copyImages(pages, outDir, fetchImpl = fetch, retryDelaysMs) {
  const urls = new Set();
  for (const p of pages) for (const src of imageSources(p.html)) urls.add(src);

  const map = new Map();
  map.sizes = new Map();
  for (const url of urls) {
    if (!/^https?:\/\//i.test(url)) {
      throw new Error(`image ${url}: only full http(s) image URLs are supported`);
    }
    const { name, bytes, size } = await downloadImage(url, fetchImpl, retryDelaysMs);
    const dest = path.join(outDir, 'assets', name);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.writeFileSync(dest, bytes);
    map.set(url, `assets/${name}`);
    if (size && size.width > 0 && size.height > 0) map.sizes.set(`assets/${name}`, size);
  }
  return map;
}

// Rewrites <img src> and <source srcset> in one page; `rootPrefix` is "../../" etc. Adds the
// image's width and height when the tag has neither, or the height that
// keeps the shape when it has only a width (the stylesheet's height:auto
// still scales it to fit).
function pointAtCopies(html, map, rootPrefix) {
  return html.replace(/<(?:img|source)\b[^>]*>/gi, (tag) => {
    const m = (/^<img/i.test(tag) ? /(\bsrc=")([^"]+)(")/i : /(\bsrcset=")([^"]+)(")/i).exec(tag);
    const local = m && map.get(m[2].trim().replace(/&amp;/g, '&'));
    if (!local) return tag;
    let out = tag.replace(m[0], `${m[1]}${rootPrefix}${local}${m[3]}`);
    const size = map.sizes && map.sizes.get(local);
    if (!size) return out;
    const hasW = /\swidth\s*=/i.test(out);
    const hasH = /\sheight\s*=/i.test(out);
    const end = out.endsWith('/>') ? out.length - 2 : out.length - 1;
    let add = '';
    if (!hasW && !hasH) add = ` width="${size.width}" height="${size.height}"`;
    else if (hasW && !hasH) {
      const w = Number((/\swidth\s*=\s*"?(\d+)/i.exec(out) || [])[1]);
      if (w > 0) add = ` height="${Math.round((w * size.height) / size.width)}"`;
    }
    return add ? out.slice(0, end).replace(/\s+$/, '') + add + out.slice(end) : out;
  });
}

const attr = (tag, name) => (new RegExp(`\\s${name}="([^"]*)"`, 'i').exec(tag) || [])[1] || '';

// The OAT banner and logo images that open and close many articles: files in
// oat-assets' brand/ folder, or any image whose alt text is the tagline.
function isBanner(img) {
  return attr(img, 'src').includes('/brand/') || isBrandLine(attr(img, 'alt').replace(/&#39;/g, "'"));
}

// Wraps each article figure in a plain link to its full-size copy, so a tap
// opens an image whose text is too small to read on a phone. Runs before
// pointAtCopies, on the original addresses. Left alone: images already inside
// a link, pull quote cards, banners, and the article's cover (`cover`, its
// "assets/<file>") when it stands outside a <figure>. With <picture> the link
// goes to the <img>, the full-size image, not the phone one. The image's alt
// text plus the hidden words name the link for screen readers.
function linkFullSize(html, map, rootPrefix, cover = null) {
  const wrap = (part, inFigure) => part.replace(
    /<!--[\s\S]*?-->|<a\b[^>]*>[\s\S]*?<\/a>|<figure\b[^>]*>[\s\S]*?<\/figure>|<picture\b[^>]*>[\s\S]*?<\/picture>|<img\b[^>]*>/gi,
    (block) => {
      if (/^<(?:!--|a\b)/i.test(block)) return block;
      if (/^<figure/i.test(block)) {
        const open = block.indexOf('>') + 1;
        return block.slice(0, open) + wrap(block.slice(open), true);
      }
      const img = (/<img\b[^>]*>/i.exec(block) || [])[0];
      const local = img && map.get(attr(img, 'src').trim().replace(/&amp;/g, '&'));
      if (!local || isCard(img) || isBanner(img) || (!inFigure && local === cover)) return block;
      return `<a class="full-size" href="${rootPrefix}${local}">${block}<span class="visually-hidden"> Open full-size image</span></a>`;
    }
  );
  return wrap(html, false);
}

module.exports = { copyImages, pointAtCopies, linkFullSize, imageSources, imageSize };

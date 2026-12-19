// The home page's cornerstone hero: the HTML shows the day photo, which is
// what a visitor with JavaScript off sees. A small inline script (approved
// exception to the no-JavaScript rule, Owen 2026-12-18; see README.md) swaps
// in a random variant on each visit, never the same one twice in a row. It
// remembers only the last variant's name, in localStorage under LAST_KEY,
// uses no libraries and makes no request beyond the variant's own files on
// this site.
//
// The variants are whatever is in ../brand/cornerstone/ (read at build time):
//   <name>.jpg or <name>.png   a variant; day.jpg (or .png) is the one in the HTML
//   <name>.mp4                 makes <name> a video variant, its still the poster
//   seasons.json               optional: { "<name>": ["MM-DD", "MM-DD"] } limits a
//                              variant to those dates, inclusive; a range may
//                              wrap the new year (["12-01", "02-28"])
// Adding a variant is adding its files. The current ones are 1200x800 copies
// of owencorpening/oat-assets brand/oat-cornerstone; videos are H.264 CRF 28,
// no audio, faststart.
//
// ?cornerstone=<name> on the home page shows that variant (any season) and
// leaves the remembered one alone, for testing.

const fs = require('fs');
const path = require('path');
const { imageSize } = require('./images');

const ALT = 'OAT carved in a granite cornerstone';
const LAST_KEY = 'oat-cornerstone';
const DEFAULT = 'day';
const DIR = path.join(__dirname, '..', 'brand', 'cornerstone');
const SEASONS = 'seasons.json';

// Reads the folder. Throws on anything it can't place, so a typo fails the build
// rather than silently dropping a variant.
function loadCornerstone(dir = DIR) {
  const names = fs.readdirSync(dir).filter((f) => !f.startsWith('.')).sort();
  const stills = new Map(); const videos = new Set();
  for (const f of names) {
    if (f === SEASONS) continue;
    const m = /^([a-z0-9][a-z0-9-]*)\.(jpg|png|mp4)$/.exec(f);
    if (!m) throw new Error(`cornerstone: ${f} isn't <name>.jpg, .png or .mp4 (names: a-z, 0-9, -)`);
    if (m[2] === 'mp4') videos.add(m[1]);
    else if (stills.has(m[1])) throw new Error(`cornerstone: ${m[1]} has two stills`);
    else stills.set(m[1], f);
  }
  for (const v of videos) if (!stills.has(v)) throw new Error(`cornerstone: ${v}.mp4 has no still (${v}.jpg) for its poster`);
  if (!stills.has(DEFAULT)) throw new Error(`cornerstone: ${DEFAULT}.jpg is missing; it's the image in the HTML`);
  const seasons = names.includes(SEASONS) ? JSON.parse(fs.readFileSync(path.join(dir, SEASONS), 'utf8')) : {};
  for (const [id, range] of Object.entries(seasons)) {
    if (!stills.has(id)) throw new Error(`cornerstone: ${SEASONS} names ${id}, which has no files`);
    if (id === DEFAULT) throw new Error(`cornerstone: ${DEFAULT} is shown with JavaScript off, so it can't have a season`);
    if (!Array.isArray(range) || range.length !== 2 || !range.every((d) => /^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(d))) {
      throw new Error(`cornerstone: ${SEASONS} ${id} should be ["MM-DD", "MM-DD"]`);
    }
  }
  const order = [DEFAULT, ...[...stills.keys()].filter((id) => id !== DEFAULT)];
  const variants = order.map((id) => {
    const size = imageSize(fs.readFileSync(path.join(dir, stills.get(id))));
    if (!size) throw new Error(`cornerstone: can't read the size of ${stills.get(id)}`);
    const v = { id, still: stills.get(id), width: size.width, height: size.height };
    if (videos.has(id)) v.video = `${id}.mp4`;
    if (seasons[id]) v.season = seasons[id].map((d) => Number(d.replace('-', '')));
    return v;
  });
  const files = variants.flatMap((v) => (v.video ? [v.still, v.video] : [v.still]));
  return { dir, variants, files };
}

// Runs in the browser (serialised into the page) and in the tests.
// o: { month 1-12, day, last, override, rand in [0, 1) }. A season [from, to]
// is MMDD numbers, inclusive, and wraps the new year when from > to.
function chooseCornerstone(variants, o) {
  for (const v of variants) if (v.id === o.override) return v;
  const today = o.month * 100 + o.day;
  const inSeason = (s) => !s || (s[0] <= s[1] ? today >= s[0] && today <= s[1] : today >= s[0] || today <= s[1]);
  const pool = variants.filter((v) => inSeason(v.season) && v.id !== o.last);
  return pool[Math.floor(o.rand * pool.length)];
}

// The swap. Under prefers-reduced-motion a video variant shows its still only
// (and the CSS hides any video if the setting changes while the page is open).
function swapCornerstone(variants, key) {
  const fig = document.getElementById('cornerstone');
  if (!fig) return;
  const img = fig.querySelector('img');
  let override = null; let store = null; let last = null;
  try { override = new URLSearchParams(location.search).get('cornerstone'); } catch (e) { /* no override */ }
  try { store = window.localStorage; last = store.getItem(key); } catch (e) { store = null; }
  const now = new Date();
  const v = chooseCornerstone(variants, { month: now.getMonth() + 1, day: now.getDate(), last, override, rand: Math.random() });
  if (!v) return;
  if (store && !variants.some((x) => x.id === override)) { try { store.setItem(key, v.id); } catch (e) { /* private mode */ } }
  if (v.id === variants[0].id) return;
  const base = img.getAttribute('src').replace(/[^/]*$/, '');
  const still = document.createElement('img');
  for (const [k, val] of [['src', base + v.still], ['alt', img.alt], ['width', v.width], ['height', v.height]]) still.setAttribute(k, val);
  if (v.video && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const video = document.createElement('video');
    video.muted = true;
    for (const [k, val] of [['autoplay', ''], ['muted', ''], ['loop', ''], ['playsinline', ''], ['poster', base + v.still], ['width', v.width], ['height', v.height], ['role', 'img'], ['aria-label', img.alt]]) video.setAttribute(k, val);
    const source = document.createElement('source');
    source.setAttribute('src', base + v.video);
    source.setAttribute('type', 'video/mp4');
    video.appendChild(source);
    still.className = 'still';
    fig.classList.add('hero-motion');
    fig.replaceChildren(video, still);
  } else {
    fig.replaceChildren(still);
  }
  fig.dataset.variant = v.id;
}

function cornerstoneScript(variants) {
  return `(function(){\n${chooseCornerstone.toString()}\n(${swapCornerstone.toString()})(${JSON.stringify(variants).replace(/</g, '\\u003c')},${JSON.stringify(LAST_KEY)});\n})();`;
}

// The hero <figure> plus its script, right after it so the swap happens
// before the first paint in most browsers. Files are served from brand/cornerstone/.
function heroHtml(variants) {
  const d = variants[0];
  return `<figure class="hero" id="cornerstone"><img src="brand/cornerstone/${d.still}" alt="${ALT}" width="${d.width}" height="${d.height}"></figure>\n<script data-oat="cornerstone">${cornerstoneScript(variants)}</script>`;
}

module.exports = { ALT, LAST_KEY, DEFAULT, DIR, loadCornerstone, chooseCornerstone, cornerstoneScript, heroHtml };

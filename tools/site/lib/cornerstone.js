// The home page's cornerstone hero: the HTML shows the day photo, which is
// what a visitor with JavaScript off sees. A small inline script (approved
// exception to the no-JavaScript rule, Owen 2026-12-18; see README.md) swaps
// in a random variant on each visit, never the same one twice in a row. It
// remembers only the last variant's name, in localStorage under
// LAST_KEY, uses no libraries and makes no request beyond the variant's own
// files on this site.
//
// Files in ../brand are 1200x800 copies of owencorpening/oat-assets
// brand/oat-cornerstone: oatCornerstoneBuilding.png (day), neon/, night/
// (spotlight, storm) and winter/ (snow). The videos are those loops scaled to
// 1200x800, H.264 CRF 28, no audio, faststart.
//
// ?cornerstone=<id> on the home page shows that variant (any season) and
// leaves the remembered one alone, for testing.

const ALT = 'OAT carved in a granite cornerstone';
const LAST_KEY = 'oat-cornerstone';

const VARIANTS = [
  { id: 'day', still: 'cornerstone.jpg' },
  { id: 'neon', still: 'cornerstone-neon.jpg' },
  { id: 'spotlight', still: 'cornerstone-spotlight.jpg', video: 'cornerstone-spotlight.mp4' },
  { id: 'storm', still: 'cornerstone-storm.jpg', video: 'cornerstone-storm.mp4' },
  { id: 'snow', still: 'cornerstone-snow.jpg', video: 'cornerstone-snow.mp4', winterOnly: true }
];

const FILES = VARIANTS.flatMap((v) => (v.video ? [v.still, v.video] : [v.still]));

// Runs in the browser (serialised into the page) and in the tests.
// o: { month 1-12, day, last, override, rand in [0, 1) }. Snow only Dec 1 to Feb 28.
function chooseCornerstone(variants, o) {
  for (const v of variants) if (v.id === o.override) return v;
  const winter = o.month === 12 || o.month === 1 || (o.month === 2 && o.day <= 28);
  const pool = variants.filter((v) => (!v.winterOnly || winter) && v.id !== o.last);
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
  for (const [k, val] of [['src', base + v.still], ['alt', img.alt], ['width', '1200'], ['height', '800']]) still.setAttribute(k, val);
  if (v.video && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const video = document.createElement('video');
    video.muted = true;
    for (const [k, val] of [['autoplay', ''], ['muted', ''], ['loop', ''], ['playsinline', ''], ['poster', base + v.still], ['width', '1200'], ['height', '800'], ['role', 'img'], ['aria-label', img.alt]]) video.setAttribute(k, val);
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

const SCRIPT = `(function(){\n${chooseCornerstone.toString()}\n(${swapCornerstone.toString()})(${JSON.stringify(VARIANTS)},${JSON.stringify(LAST_KEY)});\n})();`;

// The hero <figure> plus its script, right after it so the swap happens
// before the first paint in most browsers.
function heroHtml() {
  return `<figure class="hero" id="cornerstone"><img src="brand/${VARIANTS[0].still}" alt="${ALT}" width="1200" height="800"></figure>\n<script data-oat="cornerstone">${SCRIPT}</script>`;
}

module.exports = { VARIANTS, FILES, ALT, LAST_KEY, SCRIPT, chooseCornerstone, heroHtml };

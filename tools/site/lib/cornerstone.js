// The home page's cornerstone hero rotates among its variants, picked from the
// build date so the same day always gives the same image. A scheduled daily
// rebuild (the publish-site workflow) moves it on.
//
// Files in ../brand are 1200x800 copies of owencorpening/oat-assets
// brand/oat-cornerstone: oatCornerstoneBuilding.png (day), neon/, night/
// (spotlight, storm) and winter/ (snow). The videos are those loops scaled to
// 1200x800, H.264 CRF 28, no audio, faststart.

const ALT = 'OAT carved in a granite cornerstone';
const TIME_ZONE = 'America/Chicago';

// Fixed order: the index is day-of-year mod the number of variants in season.
const VARIANTS = [
  { id: 'day', still: 'cornerstone.jpg' },
  { id: 'neon', still: 'cornerstone-neon.jpg' },
  { id: 'spotlight', still: 'cornerstone-spotlight.jpg', video: 'cornerstone-spotlight.mp4' },
  { id: 'storm', still: 'cornerstone-storm.jpg', video: 'cornerstone-storm.mp4' },
  { id: 'snow', still: 'cornerstone-snow.jpg', video: 'cornerstone-snow.mp4', winterOnly: true }
];

const FILES = VARIANTS.flatMap((v) => (v.video ? [v.still, v.video] : [v.still]));

// The calendar date (y, m, d) in Austin's time zone, or from a YYYY-MM-DD string.
function localDate(when) {
  if (typeof when === 'string') {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(when);
    if (!m) throw new Error(`bad date: ${when} (want YYYY-MM-DD)`);
    return { y: +m[1], m: +m[2], d: +m[3] };
  }
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: TIME_ZONE, year: 'numeric', month: 'numeric', day: 'numeric' })
    .formatToParts(when || new Date()).map((p) => [p.type, p.value]));
  return { y: +parts.year, m: +parts.month, d: +parts.day };
}

// Snow from Dec 1 through the end of February.
function isWinter({ m }) {
  return m === 12 || m === 1 || m === 2;
}

function dayOfYear({ y, m, d }) {
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(y, 0, 1)) / 86400000) + 1;
}

function pickCornerstone(when) {
  const date = localDate(when);
  const pool = VARIANTS.filter((v) => !v.winterOnly || isWinter(date));
  return pool[dayOfYear(date) % pool.length];
}

// The hero <figure>. A video variant plays as a muted loop with its still as
// poster; under prefers-reduced-motion the CSS hides the video and shows the
// still instead (no script).
function heroHtml(v) {
  const img = (cls) => `<img${cls}src="brand/${v.still}" alt="${ALT}" width="1200" height="800">`;
  if (!v.video) return `<figure class="hero">${img(' ')}</figure>`;
  return `<figure class="hero hero-motion"><video autoplay muted loop playsinline poster="brand/${v.still}" width="1200" height="800" role="img" aria-label="${ALT}"><source src="brand/${v.video}" type="video/mp4"></video>${img(' class="still" ')}</figure>`;
}

module.exports = { VARIANTS, FILES, ALT, pickCornerstone, heroHtml, localDate, dayOfYear, isWinter };

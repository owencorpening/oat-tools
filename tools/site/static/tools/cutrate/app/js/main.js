// Cutrate's page: open the camera, mark the screen, measure, report.
import { eachFrame, explain, holdSettings, openCamera, pickClock, sameFrame, smallSize, startVideo } from './camera.js';
import { createDetector } from './detector.js';
import { describe, labelWords, spoken, timelineWords, WARNING } from './report.js';

const SECONDS = 30;
const SETTLE = 3; // seconds to hold still, and for the exposure to settle, before measuring
const PREVIEW = 334; // ms between pictures: 3 a second make 1.5 flashes at most, whatever the TV does

const $ = (id) => document.getElementById(id);
const STEPS = ['start', 'aim', 'measuring', 'result', 'trouble'];
// Tells a screen reader something, once: it is wiped soon after, so that it isn't
// found again at the end of the page, and the same words can be said again.
let wipe = 0;
const say = (text) => {
  clearTimeout(wipe);
  $('said').textContent = text;
  if (text) wipe = setTimeout(say, 8000, '');
};

// The live picture is on the page as one clear pixel, so it is never seen. Two
// things Safari's engine needs, or no pictures come: the video must be laid out,
// so not in a hidden section; and every camera must go to the same element, as a
// second one sometimes gets nothing.
const player = Object.assign(document.createElement('video'), { muted: true, playsInline: true, tabIndex: -1 }); // Firefox would stop at it with Tab
player.setAttribute('aria-hidden', 'true');
document.body.append(player);

let stream = null, video = null, stopFrames = null, timer = 0, lock = null;
let box = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 };
let clocks = [];
let held = [];

function show(step) {
  STEPS.forEach((s) => { $(s).hidden = s !== step; });
  scrollTo(0, 0);
  $(step + 'Title').focus();
  say('');
}

function closeCamera() {
  if (stopFrames) stopFrames();
  clearInterval(timer);
  if (stream) stream.getTracks().forEach((t) => { t.onended = null; t.stop(); });
  if (video) video.srcObject = null;
  if (lock) lock.release().catch(() => {});
  $('view').width = $('view').width; // wipes the last picture
  stream = video = stopFrames = lock = null;
}

function trouble(error) {
  closeCamera();
  [$('troubleTitle').textContent, $('troubleText').textContent] = explain(error);
  show('trouble');
  say($('troubleText').textContent);
}

// --- open and aim ---
let opening = 0;
async function open() {
  const mine = ++opening;
  $('open').disabled = $('again').disabled = $('retry').disabled = true;
  try {
    const got = await openCamera();
    if (document.hidden || mine !== opening) { got.getTracks().forEach((t) => t.stop()); throw Object.assign(new Error('hidden'), { name: 'Hidden' }); }
    stream = got;
    stream.getVideoTracks()[0].onended = () => trouble({ name: 'Ended' });
    video = player;
    video.srcObject = stream;
    await startVideo(video);
    clocks = [];
    stopFrames = eachFrame(video, (f) => { if (clocks.push(f) > 12) clocks.shift(); });
    show('aim');
    drawPreview();
    // To those who ask for less movement: one still picture, and a button for the next.
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    $('fresh').hidden = !still;
    $('pace').textContent = still ? STILL : MOVING;
    if (!still) timer = setInterval(drawPreview, PREVIEW);
    drawBox();
    say('The camera is open.');
  } catch (e) {
    if (mine === opening) trouble(e);
  } finally {
    $('open').disabled = $('again').disabled = $('retry').disabled = false;
  }
}

const MOVING = $('pace').textContent;
const STILL = 'This is a still picture, as your device asks for less movement. After moving the phone, press New picture.';
function drawPreview() {
  if (!video || !video.videoWidth) return;
  const c = $('view'), k = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight));
  const w = Math.round(video.videoWidth * k), h = Math.round(video.videoHeight * k);
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  c.getContext('2d').drawImage(video, 0, 0, w, h);
}

const LEAST = 0.15; // the box's smallest side
const pin = (v, a, b) => Math.min(b, Math.max(a, v));
function moveCorner(corner, x, y) {
  let { x: l, y: t } = box, r = l + box.w, b = t + box.h;
  if (corner[1] === 'l') l = pin(x, 0, r - LEAST); else r = pin(x, l + LEAST, 1);
  if (corner[0] === 't') t = pin(y, 0, b - LEAST); else b = pin(y, t + LEAST, 1);
  box = { x: l, y: t, w: r - l, h: b - t };
  drawBox();
}
const spot = (corner) => ({ x: box.x + (corner[1] === 'r' ? box.w : 0), y: box.y + (corner[0] === 'b' ? box.h : 0) });
function drawBox() {
  const pc = (v) => v * 100 + '%';
  Object.assign($('box').style, { left: pc(box.x), top: pc(box.y), width: pc(box.w), height: pc(box.h) });
  document.querySelectorAll('.corner').forEach((c) => { const p = spot(c.dataset.corner); Object.assign(c.style, { left: pc(p.x), top: pc(p.y) }); });
}
function setUpBox() {
  const stage = $('stage');
  let dragging = null;
  const where = (e) => { const r = $('view').getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height, r }; };
  stage.addEventListener('pointerdown', (e) => {
    const p = where(e);
    // The nearest corner comes to the finger, so a tap and a drag are the same thing.
    dragging = ['tl', 'tr', 'bl', 'br'].map((c) => ({ c, d: Math.hypot((spot(c).x - p.x) * p.r.width, (spot(c).y - p.y) * p.r.height) })).sort((a, b) => a.d - b.d)[0].c;
    stage.setPointerCapture(e.pointerId);
    moveCorner(dragging, p.x, p.y);
  });
  stage.addEventListener('pointermove', (e) => { if (dragging) { const p = where(e); moveCorner(dragging, p.x, p.y); } });
  for (const end of ['pointerup', 'pointercancel']) stage.addEventListener(end, () => { dragging = null; });
  const STEP = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  document.querySelectorAll('.corner').forEach((c) => c.addEventListener('keydown', (e) => {
    const by = STEP[e.key];
    if (!by) return;
    e.preventDefault();
    const p = spot(c.dataset.corner), size = e.shiftKey ? 0.05 : 0.01;
    moveCorner(c.dataset.corner, p.x + by[0] * size, p.y + by[1] * size);
    const q = spot(c.dataset.corner);
    say(Math.round(q.x * 100) + ' percent across, ' + Math.round(q.y * 100) + ' percent down.');
  }));
  $('fresh').addEventListener('click', () => { drawPreview(); say('New picture.'); });
  $('whole').addEventListener('click', () => { box = { x: 0, y: 0, w: 1, h: 1 }; drawBox(); say('The box covers the whole view.'); });
}

// --- measure ---
function countdown(title, seconds, words) {
  $('measuringTitle').textContent = title;
  $('left').textContent = seconds;
  $('leftWords').textContent = words;
}

async function measure() {
  clearInterval(timer);
  stopFrames();
  const mine = stream, track = stream.getVideoTracks()[0];
  const clock = pickClock(clocks);
  const size = smallSize(video.videoWidth, video.videoHeight);
  const shape = video.videoWidth / video.videoHeight;
  const canvas = Object.assign(document.createElement('canvas'), size); // never on the page
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.imageSmoothingQuality = 'high';
  $('stop').onclick = () => { closeCamera(); show('start'); say('Stopped. The camera is off.'); }; // during the count-in
  countdown('Hold still', SETTLE, 'seconds until it starts');
  $('progress').value = 0;
  show('measuring');
  navigator.wakeLock?.request('screen').then((l) => { if (stream === mine) lock = l; else l.release(); }).catch(() => {});

  for (let s = SETTLE; s > 0; s--) {
    $('left').textContent = s;
    await new Promise((ok) => setTimeout(ok, 1000));
    if (stream !== mine) return; // closed meanwhile
  }
  held = await holdSettings(track);
  if (stream !== mine) return;
  say('Measuring for 30 seconds.');

  const detector = createDetector({ ...size, screen: box });
  let first = null, shown = -1, before = null, at = 0;
  const end = () => {
    const result = detector.finish();
    closeCamera();
    report(result);
  };
  $('stop').onclick = end;
  countdown('Measuring', SECONDS, 'seconds left');
  const began = performance.now();
  // Ends by the clock on the wall too, in case the camera stops giving frames.
  timer = setInterval(() => { if (performance.now() - began > (SECONDS + 2) * 1000) end(); }, 500);
  stopFrames = eachFrame(video, (f) => {
    if (Math.abs(video.videoWidth / video.videoHeight - shape) > 0.01) return trouble({ name: 'Turned' });
    const t = f[clock.key] * clock.scale;
    if (!Number.isFinite(t)) return undefined;
    if (first === null) first = t;
    ctx.drawImage(video, 0, 0, size.width, size.height);
    const { data } = ctx.getImageData(0, 0, size.width, size.height);
    if (f.guess && sameFrame(data, before, t - at)) return undefined;
    before = data; at = t;
    detector.push(data, t);
    const gone = t - first, whole = Math.floor(gone);
    if (whole !== shown) {
      shown = whole;
      $('left').textContent = Math.max(0, SECONDS - whole);
      $('progress').value = Math.min(SECONDS, whole);
      if (whole === 10 || whole === 20) say(SECONDS - whole + ' seconds left.');
    }
    return gone >= SECONDS ? end() : undefined;
  });
}

// --- the label: what was on, where from, and the situation ---
const LABEL = ['show', 'source', 'situation'];
const ADD = document.querySelector('#label summary').textContent;
function drawLabel() {
  const { title, where } = labelWords(Object.fromEntries(LABEL.map((k) => [k, $(k).textContent])));
  $('resultTitle').textContent = title;
  $('where').textContent = where;
  $('where').hidden = !where;
  const labelled = LABEL.some((k) => $(k).textContent.trim());
  document.querySelector('#label summary').textContent = labelled ? 'Change the label' : ADD;
  $('addLabel').hidden = labelled || !$('warning').hidden; // a warning needs the room, and the same is offered further down
}
// A new measurement may be of something else, so an old label never stays on it.
function clearLabel() {
  LABEL.forEach((k) => { $(k).textContent = ''; });
  $('label').open = false;
  drawLabel();
}

// --- report ---
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const svg = (tag, attrs) => {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v));
  return e;
};

function drawTimeline(t) {
  const W = 360, pad = 8, x = (s) => pad + (W - 2 * pad) * Math.min(1, s / (t.duration || 1));
  const s = svg('svg', { viewBox: `0 0 ${W} 50` });
  s.append(svg('rect', { class: 'track', x: pad, y: 8, width: W - 2 * pad, height: 34 }));
  t.over.forEach((o) => s.append(svg('rect', { class: 'fast', x: x(o.from), y: 8, width: Math.max(3, x(o.to) - x(o.from)), height: 34 })));
  t.cuts.forEach((c) => s.append(svg('line', { class: 'cut', x1: x(c), x2: x(c), y1: 2, y2: 48 })));
  // Its words are outside the drawing, or they wouldn't grow with the text size.
  const picture = el('div', {}, s,
    el('div', { className: 'scale' }, el('span', { textContent: '0 s' }), el('span', { textContent: Math.round(t.duration) + ' s' })),
    el('p', { className: 'small', textContent: 'Lines are cuts.' + (t.over.length ? ' Filled: over 3 flashes a second.' : '') }));
  picture.setAttribute('aria-hidden', 'true');
  return [picture, el('p', { textContent: timelineWords(t) })];
}

function report(result) {
  const d = describe(result, { held });
  $('numbers').replaceChildren(...d.cards.map((c) => {
    const card = el('div', { className: 'card' + (c.title.startsWith('Flashes') ? ' wide flashes' : c.title === 'Cuts' ? ' wide' : '') }, el('h3', { textContent: c.title }));
    if (c.number) card.append(el('p', { className: 'number', textContent: c.number }));
    if (c.words) card.append(el('p', { className: 'words', textContent: c.words }));
    if (c.unit) card.append(el('p', { textContent: c.unit }));
    c.lines.forEach((t) => card.append(el('p', { textContent: t })));
    if (c.rough) card.append(el('p', { className: 'rough', textContent: c.rough }));
    return card;
  }));
  const fast = d.timeline.over.length > 0;
  $('warning').hidden = !fast;
  $('warning').textContent = fast ? WARNING : '';
  $('timeline').replaceChildren(...drawTimeline(d.timeline));
  const list = (title, items) => [el('h3', { textContent: title }), el('ul', {}, ...items.map((t) => el('li', { textContent: t })))];
  $('timesList').replaceChildren(
    ...(d.timeline.cuts.length ? list('Cuts', d.timeline.cuts.map((c) => c.toFixed(1))) : [el('p', { textContent: d.timeline.cutsOk ? 'No cuts to list.' : 'Can\u2019t tell the cuts.' })]),
    ...(fast ? list('More than 3 flashes a second', d.timeline.over.map((o) => o.from.toFixed(1) + ' to ' + o.to.toFixed(1) + ', up to ' + o.most)) : []));
  $('notes').replaceChildren(...d.notes.map((n) => el('li', { textContent: n })));
  clearLabel();
  $('when').textContent = new Date().toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) + ' \u00b7 ' + Math.round(result.duration) + ' seconds measured';
  show('result');
  say('Done. The camera is off. ' + spoken(d));
}

// --- set up ---
$('open').addEventListener('click', open);
$('again').addEventListener('click', open);
$('retry').addEventListener('click', open);
$('measure').addEventListener('click', () => { measure().catch(trouble); });
$('cancel').addEventListener('click', () => { opening++; closeCamera(); show('start'); say('The camera is off.'); });
setUpBox();
LABEL.forEach((k) => {
  if (!$(k).isContentEditable) $(k).contentEditable = 'true'; // a browser without plain text only; it is read as text anyway
  $(k).addEventListener('input', () => { if (!$(k).textContent) $(k).replaceChildren(); drawLabel(); }); // a left-over line break would hide the hint
  $(k).addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); $('labelled').click(); } });
});
$('addLabel').addEventListener('click', () => { $('label').open = true; $('show').focus(); });
$('labelled').addEventListener('click', () => {
  $('label').open = false;
  scrollTo(0, 0);
  $('resultTitle').focus();
});

// Leaving the page turns the camera off at once.
const leave = () => { if (stream) trouble({ name: 'Hidden' }); };
document.addEventListener('visibilitychange', () => { if (document.hidden) leave(); });
addEventListener('pagehide', leave);

if (!isSecureContext) trouble({ name: 'NoCameraApi' });
else if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {}); // works offline once installed

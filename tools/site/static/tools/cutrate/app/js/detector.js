// Cutrate's detector. It takes small frames with their times and returns cuts
// and flashes. It knows nothing of the camera or the page: the page and the
// tests run this same file. How it works, in words: docs/how-it-works.md.
//
//   const d = createDetector({ width, height, screen });  // screen: {x, y, w, h}, 0 to 1
//   d.push(rgba, seconds);                                // once a frame
//   const result = d.finish();
//
// Only the last second of small frames is held, and never written anywhere.

export const SETTINGS = {
  // Cuts
  changed: 0.45, // how unlike two pictures are (0 same, 1 or more unrelated) to be another shot
  stands: 1.8, // and this many times what movement in the same shot gives
  back: 0.35, // a picture that is back within this many seconds was a flash, not a cut
  blank: 0.024, // contrast under this is a blank picture
  plain: 1, // black or one colour for this long is a shot of its own
  // Flashes (WCAG 2.2's 10% and 0.80; the area is ours, see the docs)
  step: 0.1,
  dark: 0.8,
  area: 0.1,
  opposed: 1 / 3, // bands move some rows up as others go down; a flash doesn't
  together: 0.07, // seconds within which cells count as changing at once
  stray: 0.2,
  strong: 0.22,
  near: 0.15, // and within which others that go the same way are a passing band
  // A rolling band, to take out before counting
  bandSlowest: 0.6, // bands a second; a slower one can't look like fast flashing
  bandSlow: 1, // and one that is slower than this for half the film is left in
  bandLeast: 0.06, // how much it must change the light (as a logarithm, so about 6%)
  bandLean: 0.6, // radians it must differ from the top of the screen to the bottom
  unrest: 0.15,
  bandApart: 0.4, // how far apart in time the rows must be, as a share of what its height says
  bandShare: 0.3, // share of the film it must be there for: it may start late or stop early
  bandTurn: 0.004, // what a change of 0.125 bands a second in its speed must gain in fit
  bandNear: 0.6, // seconds either side in which its strength is measured
  bandsMost: 3, // how many to take out, one after another
  // What is left of a band (see flashes)
  leftHalf: 0.75, // seconds either side to look at
  leftLeast: 0.03,
  leftShare: 0.9, // rolling light, against light that changes in all rows at once
  leftMost: 6, // more changes like that than this, and it can't tell
  // Trust
  shortest: 10,
  cutRate: 10,
  flashRate: 15,
  darkest: 0.02,
  smallest: 0.08,
  jump: 0.025, // share of the view's width moved between two frames that is a jolt
};

const COLS = 16, ROWS = 9;
const LINEAR = Float32Array.from({ length: 256 }, (_, i) => (i / 255 <= 0.04045 ? i / 255 / 12.92 : ((i / 255 + 0.055) / 1.055) ** 2.4));

const percentile = (list, p) => {
  if (!list.length) return 0;
  const s = Float64Array.from(list).sort();
  return s[Math.min(s.length - 1, Math.floor(p * s.length))];
};
const mean = (a) => { let s = 0; for (const v of a) s += v; return a.length ? s / a.length : 0; };
const round = (v, n) => Math.round(v * 10 ** n) / 10 ** n;

export function createDetector({ width, height, screen }) {
  const S = SETTINGS;
  // Half-size pictures are enough to compare shots, and smooth out moiré.
  const w = width >> 1, h = height >> 1;
  const box = { x: screen.x * w, y: screen.y * h, w: screen.w * w, h: screen.h * h };
  const times = [], shifts = [], jolts = [], seen = [], around = [];
  const cuts = [];
  let recent = []; // { i, t, map, shift, contrast }
  let reference = null, last = { x: 0, y: 0 };
  let scores = []; // how much the picture changed over frames i-1 to i+1

  // --- where the screen is now ---
  // Points outside the screen: the wall, the stand, the frame of the TV.
  const outside = [];
  for (let y = 1; y < h - 1; y += 2) for (let x = 1; x < w - 1; x += 2) {
    const m = 1.5;
    if (x < box.x - m || x > box.x + box.w + m || y < box.y - m || y > box.y + box.h + m) outside.push(x, y);
  }
  const REACH = Math.round(w * 0.14);

  function halve(rgba) {
    const map = new Float32Array(w * h * 3);
    for (let y = 0, o = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const a = (y * 2 * width + x * 2) * 4, b = a + width * 4;
      for (let c = 0; c < 3; c++) map[o++] = (rgba[a + c] + rgba[a + 4 + c] + rgba[b + c] + rgba[b + 4 + c]) / 1020;
    }
    return map;
  }
  const luma = (map, x, y) => { const o = (y * w + x) * 3; return 0.3 * map[o] + 0.59 * map[o + 1] + 0.11 * map[o + 2]; };

  // How well the surroundings match the first frame's when moved by (dx, dy): -1 to 1.
  function matchAround(map, dx, dy) {
    let n = 0, a = 0, b = 0, aa = 0, bb = 0, ab = 0;
    for (let i = 0; i < outside.length; i += 2) {
      const x = outside[i] + dx, y = outside[i + 1] + dy;
      if (x < 0 || y < 0 || x >= w || y >= h) continue;
      const p = luma(reference, outside[i], outside[i + 1]), q = luma(map, x, y);
      n++; a += p; b += q; aa += p * p; bb += q * q; ab += p * q;
    }
    if (n < 40) return -1;
    const va = aa - a * a / n, vb = bb - b * b / n;
    return va / n < 1e-4 || vb / n < 1e-4 ? -1 : (ab - a * b / n) / Math.sqrt(va * vb);
  }

  // In a dark room the surroundings show nothing, but the screen's edges do.
  function edges(map, dx, dy) {
    const x0 = Math.round(box.x + dx), x1 = Math.round(box.x + box.w + dx) - 1, y0 = Math.round(box.y + dy), y1 = Math.round(box.y + box.h + dy) - 1;
    const at = (x, y) => (x < 0 || y < 0 || x >= w || y >= h ? 0 : luma(map, x, y));
    let s = 0, n = 0;
    for (let x = x0 + 2; x < x1 - 1; x += 2, n++) s += at(x, y0 + 1) - at(x, y0 - 2) + at(x, y1 - 1) - at(x, y1 + 2);
    for (let y = y0 + 2; y < y1 - 1; y += 2, n++) s += at(x0 + 1, y) - at(x0 - 2, y) + at(x1 - 1, y) - at(x1 + 2, y);
    return n ? s / n : 0;
  }

  function climb(score, margin) {
    let best = last, top = score(last.x, last.y);
    for (let step = 0; step < 4; step++) {
      const from = best;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const x = from.x + dx, y = from.y + dy;
        if (Math.abs(x) > REACH || Math.abs(y) > REACH) continue;
        const v = score(x, y);
        if (v > top + margin) { top = v; best = { x, y }; }
      }
      if (best === from) break;
    }
    return { at: best, top };
  }

  function locate(map) {
    if (!reference) { reference = map; return last; }
    const found = climb((x, y) => matchAround(map, x, y), 0.001);
    if (found.top > 0.6) return found.at;
    const edge = climb((x, y) => edges(map, x, y), 0.02);
    return edge.top > 0.1 ? edge.at : last;
  }

  // --- how unlike two pictures are ---
  const inset = { x: box.x + box.w * 0.08, y: box.y + box.h * 0.08, w: box.w * 0.84, h: box.h * 0.84 };
  const stride = Math.max(1, Math.round(Math.sqrt(inset.w * inset.h / 700)));

  function unlikeAt(a, b, dx, dy) {
    const sum = new Float64Array(6);
    let aa = 0, bb = 0, ab = 0, n = 0;
    for (let y = Math.round(inset.y); y < inset.y + inset.h; y += stride) for (let x = Math.round(inset.x); x < inset.x + inset.w; x += stride) {
      const xa = x + a.shift.x, ya = y + a.shift.y, xb = x + b.shift.x + dx, yb = y + b.shift.y + dy;
      if (xa < 0 || ya < 0 || xb < 0 || yb < 0 || xa >= w || xb >= w || ya >= h || yb >= h) continue;
      const p = (ya * w + xa) * 3, q = (yb * w + xb) * 3;
      n++;
      for (let c = 0; c < 3; c++) {
        const u = a.map[p + c], v = b.map[q + c];
        sum[c] += u; sum[c + 3] += v; aa += u * u; bb += v * v; ab += u * v;
      }
    }
    if (n < 20) return 1;
    for (let c = 0; c < 3; c++) { aa -= sum[c] ** 2 / n; bb -= sum[c + 3] ** 2 / n; ab -= sum[c] * sum[c + 3] / n; }
    return aa <= 0 || bb <= 0 ? 1 : 1 - ab / Math.sqrt(aa * bb);
  }

  // The best match with a little movement allowed, so shake and pans aren't a new
  // shot. Brightness and contrast don't count, so exposure and lamps aren't either.
  function unlike(a, b) {
    let best = unlikeAt(a, b, 0, 0);
    let cx = 0, cy = 0;
    for (const step of [2, 1]) {
      const fx = cx, fy = cy;
      for (let dy = -step; dy <= step; dy += step) for (let dx = -step; dx <= step; dx += step) {
        if (best < 0.03) return best;
        if (!dx && !dy) continue;
        const v = unlikeAt(a, b, fx + dx, fy + dy);
        if (v < best) { best = v; cx = fx + dx; cy = fy + dy; }
      }
    }
    return best;
  }

  function contrastOf(f) {
    let s = 0, ss = 0, n = 0;
    for (let y = Math.round(inset.y); y < inset.y + inset.h; y += stride) for (let x = Math.round(inset.x); x < inset.x + inset.w; x += stride) {
      const xx = x + f.shift.x, yy = y + f.shift.y;
      if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
      const v = luma(f.map, xx, yy);
      n++; s += v; ss += v * v;
    }
    return n ? Math.sqrt(Math.max(0, ss / n - (s / n) ** 2)) : 0;
  }

  // --- cuts, half a second behind the camera ---
  let judged = 0; // frames before this one are settled
  let gone = null; // the picture before a blank one: { frame, contrast, t, sudden }
  let usual = 0; // contrast of the pictures so far

  const frame = (i) => (recent.length && i >= recent[0].i && i <= recent[recent.length - 1].i ? recent[i - recent[0].i] : null);
  const isBlank = (f) => f.contrast < Math.max(S.blank, usual * 0.2);

  function score(i) {
    if (scores[i] !== undefined) return scores[i];
    const a = frame(i - 1), b = frame(i + 1);
    return (scores[i] = a && b && !isBlank(a) && !isBlank(b) ? unlike(a, b) : 0);
  }

  function judge(i) {
    const f = frame(i);
    if (!f) return;
    if (isBlank(f)) {
      if (!gone) {
        const before = frame(i - 3) || frame(i - 2) || frame(i - 1);
        if (before && !isBlank(before)) {
          const just = frame(i - 2) || before;
          // Not a fade, and a real drop: a plain picture can hover at the limit.
          gone = { frame: before, t: f.t, from: (frame(i - 1) || before).t, sudden: just.contrast > (frame(i - 10) || recent[0]).contrast * 0.7 && (frame(i + 1) || f).contrast < just.contrast * 0.5 };
        }
      } else if (gone.sudden && !gone.shot && f.t - gone.t >= S.plain) { // it stays: a shot of its own
        gone.shot = true;
        cuts.push((gone.from + gone.t) / 2);
      }
      return;
    }
    if (gone) { // a picture again: is it another one?
      const after = frame(i + 2) || f;
      if (isBlank(after)) return;
      const later = frame(i + 8) || after;
      const now = after.contrast > later.contrast * 0.7 && (frame(i - 2) || f).contrast < after.contrast * 0.5;
      if (gone.shot ? now : (gone.sudden || now) && unlike(gone.frame, after) > S.changed) cuts.push((frame(i - 1) ? (frame(i - 1).t + f.t) / 2 : f.t));
      gone = null;
      judged = i + 3;
      return;
    }
    usual = usual ? usual * 0.98 + f.contrast * 0.02 : f.contrast;
    const s = score(i);
    if (s < S.changed || s < score(i - 1) || s < score(i + 1)) return;
    if (s < S.stands * Math.max(score(i - 2), score(i + 2), 0.02)) return;
    const a = frame(i - 1), b = frame(i + 1);
    // Was the new picture there just before, or is the old one back just after?
    for (const p of recent) {
      if (p.i > i - 1 || p.t < a.t - S.back || isBlank(p)) continue;
      for (const q of recent) {
        if (q.i < i + 1 || q.t > b.t + S.back || isBlank(q) || (p.i < i - 1 && q.i > i + 1)) continue;
        if (unlike(p, q) < s * 0.5) return;
      }
    }
    const first = unlike(a, f) >= unlike(f, b);
    const t = first ? (a.t + f.t) / 2 : (f.t + b.t) / 2;
    if (!cuts.length || t - cuts[cuts.length - 1] > 0.12) cuts.push(t);
  }

  function push(rgba, t) {
    if (times.length && t <= times[times.length - 1]) return; // the same frame again
    const i = times.length;
    const map = halve(rgba);
    const shift = locate(map);
    const move = Math.hypot(shift.x - last.x, shift.y - last.y) / w;
    last = shift;
    times.push(t); shifts.push(shift); jolts.push(move > S.jump || Math.max(Math.abs(shift.x), Math.abs(shift.y)) >= REACH);

    // Brightness of each part of the screen, and of what's around it, as light and not as pixel values.
    const sum = new Float64Array(COLS * ROWS), count = new Uint32Array(COLS * ROWS);
    const bx = (screen.x + screen.w * 0.05) * width + shift.x * 2, by = (screen.y + screen.h * 0.05) * height + shift.y * 2, bw = screen.w * 0.9 * width, bh = screen.h * 0.9 * height;
    const ox = screen.x * width + shift.x * 2, oy = screen.y * height + shift.y * 2, m = width * 0.03;
    let out = 0, outN = 0;
    for (let y = 0, o = 0; y < height; y++) for (let x = 0; x < width; x++, o += 4) {
      const cx = (x - bx) / bw, cy = (y - by) / bh;
      if (cx >= 0 && cx < 1 && cy >= 0 && cy < 1) {
        const c = Math.floor(cy * ROWS) * COLS + Math.floor(cx * COLS);
        sum[c] += 0.2126 * LINEAR[rgba[o]] + 0.7152 * LINEAR[rgba[o + 1]] + 0.0722 * LINEAR[rgba[o + 2]];
        count[c]++;
      } else if ((x + y) & 1 && (x < ox - m || x > ox + screen.w * width + m || y < oy - m || y > oy + screen.h * height + m)) {
        out += 0.2126 * LINEAR[rgba[o]] + 0.7152 * LINEAR[rgba[o + 1]] + 0.0722 * LINEAR[rgba[o + 2]];
        outN++;
      }
    }
    seen.push(Float32Array.from(sum, (v, c) => (count[c] ? v / count[c] : 0)));
    around.push(outN > width * height * 0.02 ? out / outN : null);

    const f = { i, t, map, shift };
    f.contrast = contrastOf(f);
    recent.push(f);
    while (judged < i - 8 && frame(judged) && t - frame(judged).t > S.back + 0.15) judge(judged++);
    while (recent.length > 12 && recent[0].i < judged - 12 && t - recent[0].t > 1.1) { delete scores[recent[0].i]; recent.shift(); }
  }

  // Light that comes and goes at one speed: each row's strength and timing, as a
  // complex number. In a flash, all the rows that change do so together, whether
  // that is all of them or a few. In a band each is a little later than the last.
  function apart(re, im) {
    let all = 0, a = 0, b = 0;
    for (let r = 0; r < ROWS; r++) { all += re[r] ** 2 + im[r] ** 2; a += re[r] ** 2 - im[r] ** 2; b += 2 * re[r] * im[r]; }
    const together = Math.hypot(a, b);
    return { rolling: Math.sqrt(Math.max(0, all - together) / ROWS), together: Math.sqrt(together / ROWS), share: all ? 1 - together / all : 0 };
  }

  // --- rolling bands ---
  // A band brightens and dims every row, each a little later than the one above,
  // and keeps rolling. A flash reaches all rows at once, and stops. So look for
  // the wave that fits all rows best, let its speed, strength and slant change a
  // little as the film goes on, and divide it out. Then look for a second one.
  function withoutBands() {
    const n = times.length, span = n > 1 ? times[n - 1] - times[0] : 0;
    const found = [];
    let cells = seen;
    if (span < 5) return { cells, found };
    for (let k = 0; k < S.bandsMost; k++) {
      const band = findBand(cells, span, (n - 1) / span);
      if (!band) break;
      found.push(band);
      cells = cells.map((c, i) => c.map((v, o) => v / band.gain(i, Math.floor(o / COLS), o % COLS)));
    }
    return { cells, found };
  }

  function findBand(cells, span, rate) {
    const n = times.length, TURN = 2 * Math.PI;
    // Where each part is in the camera's picture: the band stays with the camera.
    const rowAt = (r) => screen.y + screen.h * (0.05 + 0.9 * (r + 0.5) / ROWS), colAt = (x) => screen.w * 0.9 * ((x + 0.5) / COLS - 0.5);
    const place = (i, r) => rowAt(r) + shifts[i].y * 2 / height;
    const logs = cells.map((c) => c.map((v) => Math.log(v + 0.003)));
    const rows = logs.map((c) => Float64Array.from({ length: ROWS }, (_, r) => { let s = 0; for (let x = 0; x < COLS; x++) s += c[r * COLS + x]; return s / COLS; }));
    // The change from frame to frame, with cuts and flashes held down.
    const hold = (v) => Math.max(-0.25, Math.min(0.25, v));
    const steps = [];
    for (let i = 1; i < n; i++) {
      if (times[i] - times[i - 1] > 2.5 / rate) continue;
      steps.push({ i, t: (times[i] + times[i - 1]) / 2 - times[0], d: rows[i].map((v, r) => hold(v - rows[i - 1][r])) });
    }
    // A change per frame is small for a slow wave: compare the waves themselves.
    const slope = (speed) => Math.max(0.02, Math.sin(Math.PI * Math.min(speed, rate / 2) / rate));

    // Looked at about every 1.25 seconds, from the first frame to the last, in the 4 seconds around (2 at the ends).
    const EVERY = span / Math.round(span / 1.25), HALF = 2;
    const points = Array.from({ length: Math.round(span / EVERY) + 1 }, (_, k) => {
      return steps.filter((s) => Math.abs(s.t - k * EVERY) <= HALF);
    });
    if (points.some((list) => list.length < 20)) return null;
    const GRID = 0.125, speeds = [];
    for (let v = S.bandSlowest; v < rate / 2 - 0.2; v += GRID) speeds.push(v);
    const sums = points.map((list) => speeds.map((speed) => {
      const re = new Float64Array(ROWS), im = new Float64Array(ROWS);
      for (const s of list) { const q = TURN * speed * s.t, c = Math.cos(q), k = Math.sin(q); for (let r = 0; r < ROWS; r++) { re[r] += s.d[r] * c; im[r] += s.d[r] * k; } }
      const size = list.length * ROWS * slope(speed);
      let lr = 0, li = 0;
      for (let r = 0; r < ROWS; r++) { lr += re[r] /= size; li += im[r] /= size; }
      return { re, im, lr, li, rolls: apart(re, im).share };
    }));
    let best = { v: 0 };
    for (let count = -4; count <= 4.01; count += 0.1) {
      if (Math.abs(count) * screen.h * 0.9 * TURN < S.bandLean) continue;
      const c = Array.from({ length: ROWS }, (_, r) => Math.cos(TURN * count * rowAt(r))), k = c.map((_, r) => Math.sin(TURN * count * rowAt(r)));
      const ur = mean(c), ui = mean(k), rest = Math.sqrt(1 - ur * ur - ui * ui);
      // The wave at each point and speed, without what is in all rows at once:
      // that is a flash. The best way through the points is the band's speed.
      let was = null;
      const froms = [];
      for (const at of sums) {
        const from = new Int16Array(speeds.length);
        const now = at.map(({ re, im, lr, li, rolls }, s) => {
          let a = 0, b = 0;
          for (let r = 0; r < ROWS; r++) { a += re[r] * c[r] - im[r] * k[r]; b += im[r] * c[r] + re[r] * k[r]; }
          a -= lr * ur - li * ui; b -= lr * ui + li * ur;
          let top = 0;
          if (was) {
            top = -Infinity;
            for (let j = Math.max(0, s - 4); j <= Math.min(speeds.length - 1, s + 4); j++) { const v = was[j] - Math.abs(j - s) * S.bandTurn; if (v > top) { top = v; from[s] = j; } }
          }
          return top + Math.hypot(a, b) / rest * rolls;
        });
        was = now; froms.push(from);
      }
      for (let s = 0; s < speeds.length; s++) if (was[s] > best.v) best = { v: was[s], count, end: s, froms };
    }
    if (!best.v) return null;
    let count = best.count;
    const path = [];
    for (let k = points.length - 1, s = best.end; k >= 0; k--) { path[k] = speeds[s]; s = best.froms[k][s]; }
    // How far it has rolled at each moment: the speeds added up, then set right
    // by where the wave really is at each point.
    const turns = [0];
    for (let k = 1; k < points.length; k++) turns.push(turns[k - 1] + (path[k] + path[k - 1]) / 2 * EVERY);
    const along = (list, t) => { const k = Math.max(0, Math.min(list.length - 2, Math.floor(t / EVERY))); return list[k] + (list[k + 1] - list[k]) * (t / EVERY - k); };
    const smooth = (t) => { // a curve through the points, since the speed doesn't jump
      const k = Math.max(0, Math.min(turns.length - 2, Math.floor(t / EVERY))), u = t / EVERY - k;
      const p1 = turns[k], p2 = turns[k + 1], p0 = k ? turns[k - 1] : 2 * p1 - p2, p3 = k + 2 < turns.length ? turns[k + 2] : 2 * p2 - p1;
      return p1 + 0.5 * u * (p2 - p0 + u * (2 * p0 - 5 * p1 + 4 * p2 - p3 + u * (3 * (p1 - p2) + p3 - p0)));
    };
    // The wave around each point, as a complex number.
    const waves = () => points.map((list, k) => {
      let ar = 0, ai = 0, br = 0, bi = 0, ur = 0, ui = 0;
      for (const s of list) {
        const q = TURN * smooth(s.t), qr = Math.cos(q), qi = Math.sin(q);
        for (let r = 0; r < ROWS; r++) {
          const p = TURN * count * place(s.i, r), pr = Math.cos(p), pi = Math.sin(p);
          ar += s.d[r] * (qr * pr - qi * pi); ai += s.d[r] * (qr * pi + qi * pr);
          br += s.d[r] * qr; bi += s.d[r] * qi; ur += pr; ui += pi;
        }
      }
      const m = list.length * ROWS * slope(path[k]), l = list.length * ROWS;
      ar /= m; ai /= m; br /= m; bi /= m; ur /= l; ui /= l;
      const rest = Math.max(0.1, 1 - ur * ur - ui * ui);
      return { re: (ar - (br * ur - bi * ui)) / rest, im: (ai - (br * ui + bi * ur)) / rest, sure: Math.sqrt(rest) };
    });
    let z = waves();
    const sizes = () => z.map((w) => Math.hypot(w.re, w.im));
    for (let round = 0; round < 5; round++) {
      let p = 0;
      z.forEach((w, k) => {
        const now = Math.atan2(w.im, w.re) / TURN;
        p = k ? p + (now - p - Math.round(now - p)) : now;
        turns[k] -= p;
      });
      for (let k = 0; k < points.length; k++) path[k] = Math.max(0.1, (turns[Math.min(points.length - 1, k + 1)] - turns[Math.max(0, k - 1)]) / EVERY / (k && k < points.length - 1 ? 2 : 1));
      z = waves();
      const fits = () => mean(z.map((w) => Math.hypot(w.re, w.im) * w.sure));
      for (const by of [-0.05, 0.05, -0.025, 0.025]) {
        const keep = count, old = z, v = fits();
        count = keep + by; z = waves();
        if (fits() <= v) { count = keep; z = old; }
      }
    }
    const strong = sizes(), strength = percentile(strong, 0.75);
    if (strength < S.bandLeast || percentile(path, 0.5) < S.bandSlow) return null;
    // The rows must be as far apart in time as a band of this height makes them,
    // or it is a flash in only some of them.
    const turn = TURN * Math.abs(count) * screen.h * 0.9, due = 1 - Math.abs(Math.sin(turn) / turn);
    if (mean(points.map((_, k) => sums[k][Math.max(0, Math.min(speeds.length - 1, Math.round((path[k] - S.bandSlowest) / GRID)))].rolls)) < due * S.bandApart) return null;
    // It must be there in much of the film, and roll on where it left off.
    const there = strong.map((v) => v > strength * 0.4);
    let on = 0, off = 0;
    z.forEach((w, k) => { if (there[k] && there[k - 1]) { on++; const p = Math.abs(Math.atan2(w.im * z[k - 1].re - w.re * z[k - 1].im, w.re * z[k - 1].re + w.im * z[k - 1].im)); if (p > 1.2) off++; } });
    if (on < points.length * S.bandShare || off > on * 0.1) return null;

    // Its slant: the same wave, a little later in each column.
    let tilt = 0;
    {
      const parts = points.map(() => ({ re: new Float64Array(COLS), im: new Float64Array(COLS) }));
      points.forEach((list, k) => { for (const s of list) for (let r = 0; r < ROWS; r++) {
        const p = TURN * (smooth(s.t) + count * place(s.i, r)), c = Math.cos(p), q = Math.sin(p);
        for (let x = 0; x < COLS; x++) { const d = hold(logs[s.i][r * COLS + x] - logs[s.i - 1][r * COLS + x]); parts[k].re[x] += d * c; parts[k].im[x] += d * q; }
      } });
      const at = (lean) => parts.reduce((all, { re, im }) => { let a = 0, b = 0; for (let x = 0; x < COLS; x++) { const p = TURN * lean * colAt(x), c = Math.cos(p), q = Math.sin(p); a += re[x] * c - im[x] * q; b += im[x] * c + re[x] * q; } return all + Math.hypot(a, b); }, 0);
      let top = at(0) * 1.02;
      for (let lean = -1.2; lean <= 1.21; lean += 0.05) { const v = at(lean); if (v > top) { top = v; tilt = lean; } }
    }
    const where = (i, r, x) => smooth(times[i] - times[0]) + count * place(i, r) + tilt * colAt(x); // in bands, from any whole number
    const force = strong.map((v) => v / strength);
    // Its shape: how fast a part gets lighter or darker at each place in the band,
    // added up over one band. The middle value over the film, so that cuts and
    // flashes don't count: they change few of the frames.
    const BINS = 32, bins = Array.from({ length: BINS }, () => []);
    const binOf = (turns) => Math.floor((turns - Math.floor(turns)) * BINS) % BINS;
    for (const { i, t } of steps) {
      const by = along(force, t);
      if (by < 0.5) continue;
      for (let r = 0; r < ROWS; r++) for (let x0 = 0; x0 < COLS; x0 += 4) {
        const from = where(i - 1, r, x0 + 1.5), to = where(i, r, x0 + 1.5);
        let d = 0;
        for (let x = x0; x < x0 + 4; x++) d += logs[i][r * COLS + x] - logs[i - 1][r * COLS + x];
        if (Math.abs(to - from) > 0.01) bins[binOf((from + to) / 2)].push(d / 4 / (to - from) / by);
      }
    }
    if (bins.some((list) => list.length < 20)) return null;
    const slopes = bins.map((list) => percentile(list, 0.5) / BINS), drift = mean(slopes);
    const shape = [];
    slopes.reduce((sum, v) => { shape.push(sum + (v - drift) / 2); return sum + v - drift; }, 0);
    const middle = mean(shape);
    const lit = (i, r, x) => {
      const turns = where(i, r, x), at = (turns - Math.floor(turns)) * BINS - 0.5, k = Math.floor(at);
      return shape[(k + BINS) % BINS] * (1 - at + k) + shape[(k + 1) % BINS] * (at - k) - middle;
    };
    // How strong it is at each moment, now that its place and shape are known: a
    // band may start or stop at once. What all rows share doesn't count.
    const fits = steps.map(({ i, t, d }) => {
      const own = d.map((_, r) => { let s = 0; for (let x = 1; x < COLS; x += 4) s += lit(i, r, x) - lit(i - 1, r, x); return hold(s / 4); });
      const a = mean(d), b = mean(own);
      let ab = 0, bb = 0;
      for (let r = 0; r < ROWS; r++) { ab += (d[r] - a) * (own[r] - b); bb += (own[r] - b) ** 2; }
      return { t, ab, bb };
    });
    const near = new Float64Array(n);
    for (let i = 0, a = 0; i < n; i++) {
      const t = times[i] - times[0];
      while (a < fits.length && fits[a].t < t - S.bandNear) a++;
      let ab = 0, bb = 0;
      for (let k = a; k < fits.length && fits[k].t <= t + S.bandNear; k++) { ab += fits[k].ab; bb += fits[k].bb; }
      near[i] = bb ? Math.max(0, Math.min(1.8, ab / bb)) : along(force, t);
    }
    return { gain: (i, r, x) => Math.exp(lit(i, r, x) * near[i]) };
  }

  // How much of a rolling wave is left around a moment, and how much is in all
  // rows at once, as a flash is: the strongest of each, over a second or so.
  function leftAround(cells, t, rate) {
    const TURN = 2 * Math.PI, list = [];
    for (let i = 1; i < times.length; i++) if (Math.abs(times[i] - t) <= S.leftHalf) {
      list.push({ t: times[i], d: Array.from({ length: ROWS }, (_, r) => { let s = 0; for (let x = 0; x < COLS; x++) s += Math.log((cells[i][r * COLS + x] + 0.003) / (cells[i - 1][r * COLS + x] + 0.003)); return Math.max(-0.25, Math.min(0.25, s / COLS)); }) });
    }
    let rolling = 0, level = 0;
    for (let speed = 1; speed < rate / 2 - 0.2; speed += 0.25) {
      const re = new Float64Array(ROWS), im = new Float64Array(ROWS), size = (list.length || 1) * Math.sin(Math.PI * speed / rate);
      for (const s of list) { const c = Math.cos(TURN * speed * s.t), k = Math.sin(TURN * speed * s.t); for (let r = 0; r < ROWS; r++) { re[r] += s.d[r] * c / size; im[r] += s.d[r] * k / size; } }
      const { rolling: a, together: b } = apart(re, im);
      rolling = Math.max(rolling, a); level = Math.max(level, b);
    }
    return { rolling, level };
  }

  // --- flashes ---
  function flashes() {
    const n = times.length;
    const { cells, found } = withoutBands(), banded = found.length > 0;
    const white = Math.max(0.15, percentile(cells.map((c) => percentile(c, 0.9)), 0.98));
    const up = new Uint16Array(n), down = new Uint16Array(n);
    const crossed = new Int8Array(n * COLS * ROWS); // which way each part of the screen went, and when
    for (let c = 0; c < COLS * ROWS; c++) {
      let low = Math.min(1, cells[0][c] / white), high = low, going = 0;
      for (let i = 1; i < n; i++) {
        const v = Math.min(1, cells[i][c] / white);
        if (going >= 0) high = Math.max(high, v);
        if (going <= 0) low = Math.min(low, v);
        if (going <= 0 && v - low >= S.step && low < S.dark) { up[i]++; crossed[i * COLS * ROWS + c] = going = 1; high = v; } else if (going >= 0 && high - v >= S.step && v < S.dark) { down[i]++; crossed[i * COLS * ROWS + c] = going = -1; low = v; }
      }
    }
    const need = COLS * ROWS * S.area;
    const changes = []; // { t, up } where enough of the screen went the same way at once
    for (let i = 1; i < n; i++) {
      const isUp = up[i] > down[i];
      const way = isUp ? up : down;
      if (!way[i]) continue;
      // A change may be spread over a few frames. Stop as soon as there is
      // enough, or the next change of a fast flash gets mixed in.
      let sum = way[i], end = i + 1;
      while (sum < need && end < n && times[end] - times[i] <= S.together) sum += way[end++];
      if (sum < need) continue;
      const before = cells[Math.max(0, i - 1)], after = cells[end - 1];
      let same = 0, against = 0; // how much light, over all the parts that changed at all
      for (let c = 0; c < COLS * ROWS; c++) {
        const by = (after[c] - before[c]) * (isUp ? 1 : -1), least = 0.03 * Math.max(before[c], 0.02 * white);
        if (by > least) same += by; else if (by < -least) against -= by;
      }
      if (against > same * S.opposed) continue;
      // A flash is everywhere at once. A band crosses the screen row by row, so
      // other parts go the same way just before and just after these.
      let together = 0, apart = 0, jump = 0;
      for (let c = 0; c < COLS * ROWS; c++) {
        let near = false, now = 0; // the frame it changed in
        for (let j = i; j >= 0 && times[i] - times[j] <= S.near; j--) if (crossed[j * COLS * ROWS + c] === (isUp ? 1 : -1)) { near = true; if (j === i) now = i; }
        for (let j = i + 1; j < n && times[j] - times[i] <= S.near; j++) if (crossed[j * COLS * ROWS + c] === (isUp ? 1 : -1)) { near = true; if (!now && times[j] - times[i] <= S.together) now = j; }
        if (now) {
          together++;
          const at = (j) => cells[Math.min(n - 1, Math.max(0, j))][c];
          jump += Math.max(Math.abs(at(now) - at(now - 1)), Math.abs(at(now) - at(now - 2)), Math.abs(at(now + 1) - at(now - 1))) / white;
        } else if (near) apart++;
      }
      // A flash seen through bands has both, but changes more than a band does.
      if (apart > together * S.stray && jump < together * S.strong) continue;
      // Taking a band out leaves a little unrest where the picture moves: few
      // parts, weak, and with some of the light going the other way.
      if (banded && together < need * 2 && jump < together * S.strong && against > same * S.unrest) continue;
      const change = { i, t: times[i], up: isUp };
      if (!changes.length || changes[changes.length - 1].up !== isUp) changes.push(change);
      i = end - 1;
    }

    // One change that the surroundings share is a lamp or the camera's exposure.
    // Several close together are counted: better too many than too few.
    const shared = changes.map(({ i, up: isUp }) => {
      const a = Math.max(0, i - 3), b = Math.min(n - 1, i + 2);
      if (around[a] === null || around[b] === null) return false;
      const inA = mean(cells[a]), inB = mean(cells[b]), outA = around[a], outB = around[b];
      if (outB > outA !== isUp) return false;
      if (Math.abs(outB - outA) >= 0.5 * Math.abs(inB - inA)) return true;
      const ratio = Math.log(outB / outA) / Math.log(inB / inA);
      return Math.min(outA, outB) > 0.02 && ratio > 0.6 && ratio < 1.6;
    });
    const lightChanges = [];
    let kept = changes.filter((c, k) => {
      const close = changes.filter((d) => Math.abs(d.t - c.t) <= 1).length;
      if (!shared[k] || close > 2 || cuts.some((t) => Math.abs(t - c.t) < 0.1)) return true;
      lightChanges.push(c.t);
      return false;
    });
    // A change with as much light rolling around it as there is in all rows at
    // once is what is left of a band, unless it is at a cut. A few are dropped. Many mean that there is
    // a band here that wasn't understood, and then no number can be trusted.
    const rate = (n - 1) / (times[n - 1] - times[0]);
    const rolls = kept.filter((c) => {
      if (cuts.some((t) => Math.abs(t - c.t) < 0.1)) return false;
      const { rolling, level } = leftAround(cells, c.t, rate);
      return rolling > S.leftLeast && rolling > level * S.leftShare;
    });
    const unsure = rolls.length > S.leftMost;
    kept = kept.filter((c) => !rolls.includes(c)).filter((c, k, all) => !k || all[k - 1].up !== c.up);

    // A flash is a pair of opposite changes. Count them in every one-second window.
    let most = 0;
    const over = [];
    for (let a = 0, b = 0; a < kept.length; a++) {
      while (b < kept.length && kept[b].t - kept[a].t < 1) b++;
      const count = (b - a) >> 1;
      most = Math.max(most, count);
      if (count <= 3) continue;
      const from = kept[a].t, to = kept[b - 1].t, before = over[over.length - 1];
      if (before && from <= before.to) { before.to = to; before.most = Math.max(before.most, count); } else over.push({ from, to, most: count });
    }
    return { most, total: kept.length >> 1, over, lightChanges, white, unsure };
  }

  function finish() {
    while (judged < times.length) judge(judged++);
    recent = []; scores = []; reference = null;
    const n = times.length;
    const start = n ? times[0] : 0;
    const duration = n > 1 ? times[n - 1] - start : 0;
    const gaps = times.slice(1).map((t, i) => t - times[i]);
    const rate = duration ? (n - 1) / duration : 0;
    const f = n > 1 ? flashes() : { most: 0, total: 0, over: [], lightChanges: [], white: 0 };
    const at = (t) => round(t - start, 3);

    const both = [], forCuts = [], forFlashes = [];
    if (duration < S.shortest) both.push('short');
    if (n > 1 && f.white <= 0.15 && percentile(seen.map((c) => percentile(c, 0.9)), 0.98) < S.darkest) both.push('dark');
    if (jolts.filter(Boolean).length > n * 0.15) both.push('shaky');
    if (screen.w * screen.h < S.smallest) both.push('small');
    const lost = gaps.filter((g) => g > 0.25).reduce((a, b) => a + b, 0);
    if (n > 1 && (rate < S.cutRate || lost > duration * 0.1)) forCuts.push('slow');
    if (n > 1 && (rate < S.flashRate || lost > duration * 0.1)) forFlashes.push('slow');
    if (f.unsure) forFlashes.push('bands');

    return {
      duration: round(duration, 2),
      frames: n,
      framesPerSecond: round(rate, 1),
      // A flash needs a light frame and a dark one; a fifth is kept in hand for uneven frames.
      fastestFlashing: gaps.length ? Math.floor(1 / (2.5 * percentile(gaps, 0.9)) + 1e-6) : 0,
      cuts: cuts.map(at),
      cutsPerMinute: duration ? round(cuts.length / duration * 60, 1) : 0,
      averageShot: round(duration / (cuts.length + 1), 1),
      flashes: { most: f.most, average: duration ? round(f.total / duration, 2) : 0, over: f.over.map((o) => ({ from: at(o.from), to: at(o.to), most: o.most })) },
      lightChanges: f.lightChanges.map(at),
      problems: { cuts: [...both, ...forCuts], flashes: [...both, ...forFlashes] },
    };
  }

  return { push, finish };
}

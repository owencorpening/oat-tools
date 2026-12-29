// What the page says about a result, as plain data, so the words can be tested.
// Rules: a flash result always has ROUGH beside it, is never called safe or a
// pass, and a measurement that can't be trusted gets a reason and no number.

export const ROUGH = 'A rough check, not a medical or compliance test.';

export const EARLY = 'Early version: approximate.';

export const WARNING = 'This picture seems to flash more than 3 times a second. Flashing that fast can cause seizures in some people.';

export const REASONS = {
  short: 'the measurement was too short. It needs at least 10 seconds.',
  dark: 'the picture was too dark to read.',
  shaky: 'the phone moved too much. Lean it on something and try again.',
  small: 'the TV was too small in the view. Move closer.',
  slow: 'the camera gave too few frames. Close other apps, or try with more light in the room.',
  bands: 'dark bands roll over the TV in the camera\u2019s picture, and they can\u2019t be told from flashes. That doesn\u2019t mean there were none. Try another distance, or more light in the room.',
};
const why = (problems) => problems.map((p) => REASONS[p]);
const plural = (n, one, many = one + 's') => n + ' ' + (n === 1 ? one : many);

export function describe(r, { held = [] } = {}) {
  const cutsOk = !r.problems.cuts.length, flashesOk = !r.problems.flashes.length;
  const cards = [];
  if (cutsOk) {
    cards.push({ title: 'Cuts per minute', number: String(Math.round(r.cutsPerMinute)), lines: [plural(r.cuts.length, 'cut') + ' in ' + Math.round(r.duration) + ' seconds.', EARLY] });
    cards.push(r.cuts.length
      ? { title: 'Average shot', number: r.averageShot.toFixed(1), unit: 'seconds', lines: [] }
      : { title: 'Average shot', words: 'No cuts seen', lines: ['The shot lasted longer than this measurement.'] });
  } else cards.push({ title: 'Cuts', words: 'Can\u2019t tell', lines: why(r.problems.cuts).map((t) => 'Because ' + t) });

  if (flashesOk) {
    const { most, average, over } = r.flashes;
    cards.push({
      title: 'Flashes per second',
      number: String(most),
      unit: 'at most, in any one second',
      lines: ['Average: ' + average.toFixed(1) + ' a second.', 'Faster than 3 a second: ' + (over.length ? 'found, ' + plural(over.length, 'time') + '.' : 'none detected.')],
      rough: ROUGH,
    });
  } else cards.push({ title: 'Flashes', words: 'Can\u2019t tell', lines: why(r.problems.flashes).map((t) => 'Because ' + t), rough: ROUGH });

  const notes = [];
  if (flashesOk) notes.push('Your camera gave ' + Math.round(r.framesPerSecond) + ' frames a second, so flashing faster than about ' + r.fastestFlashing + ' a second wouldn\u2019t show.');
  if (flashesOk) notes.push('Red flashes, small flashing patches and striped patterns aren\u2019t looked for. They can cause seizures too.');
  if (cutsOk) notes.push('Slow dissolves and fades aren\u2019t counted as cuts.');
  if (r.lightChanges.length) notes.push('The whole view got lighter or darker ' + plural(r.lightChanges.length, 'time') + ', as when a lamp is switched or the camera adjusts. That isn\u2019t counted as a flash.');
  if (!held.includes('exposure')) notes.push('This browser couldn\u2019t hold the camera\u2019s exposure still, so slow changes of brightness are less certain.');
  return { cards, notes, timeline: { duration: r.duration, cuts: cutsOk ? r.cuts : [], over: flashesOk ? r.flashes.over : [], cutsOk, flashesOk } };
}

// The lines at the top of a result, from what the person typed (all optional).
// They are only ever put on the page as text.
export function labelWords({ show = '', source = '', situation = '' } = {}) {
  const tidy = (t) => t.replace(/\s+/g, ' ').trim().slice(0, 60);
  return { title: tidy(show) || 'Result', where: [source, situation].map(tidy).filter(Boolean).join(' \u00b7 ') };
}

// What a screen reader is told when a measurement ends: the main numbers, or
// why there are none. The rest is on the page.
export function spoken({ cards, timeline }) {
  const said = cards.filter((c) => c.title !== 'Average shot').map((c) => {
    if (c.words) return c.title + ': can\u2019t tell. ' + c.lines.join(' ');
    return c.title + ': ' + c.number + (c.unit ? ' ' + c.unit : '') + '.';
  });
  return [...(timeline.over.length ? [WARNING] : []), ...said, ROUGH].join(' ');
}

const s1 = (t) => t.toFixed(1);
export function timelineWords({ duration, cuts, over, cutsOk = true, flashesOk = true }) {
  return 'Timeline of ' + Math.round(duration) + ' seconds: ' + (cutsOk ? plural(cuts.length, 'cut') : 'can\u2019t tell the cuts') + ', and ' +
    (!flashesOk ? 'can\u2019t tell the flashes.' : over.length ? plural(over.length, 'moment') + ' of more than 3 flashes a second, ' + over.map((o) => 'from ' + s1(o.from) + ' to ' + s1(o.to)).join(', ') + ' seconds.' : 'no moment of more than 3 flashes a second detected.');
}

// The HN desk's notes, "I commented" and karma log. Served at /hn-desk/desk.js by dashboard-server.py,
// which saves everything in ~/oat-data/hn-desk/mine.json. Talks to that server only.
'use strict';
const $ = s => document.querySelector(s);
const cards = [...document.querySelectorAll('[data-id]')];
const timers = new Map(), queues = new Map();
let mine = {threads: {}, karma: []};

function say(text, bad) {
  $('#state').textContent = text;
  $('#state').classList.toggle('err', !!bad);
}

async function call(path, body) {
  const r = await fetch('/hn-desk/' + path, {
    method: body ? 'POST' : 'GET', keepalive: !!body, body: body && JSON.stringify(body),
    headers: {'X-OAT-Refresh': '1', ...(body && {'Content-Type': 'application/json'})}});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || 'the server answered ' + r.status);
  return d;
}

// Changes of one kind go out in order, so an older note can't land after a newer one.
function send(path, body, key) {
  const p = (queues.get(key) || Promise.resolve()).then(() => call(path, body)).then(d => {
    mine = d;
    say('');
    return true;
  }, e => {
    say('Not saved: ' + e.message, true);
    return false;
  });
  queues.set(key, p);
  return p;
}

const thread = card => ({id: card.dataset.id, title: card.querySelector('.t').textContent});
const day = d => new Date(d + 'T12:00').toLocaleDateString('en-US', {month: 'short', day: 'numeric'});

function count(card, saved) {
  const n = (card.querySelector('textarea').value.match(/\S+/g) || []).length;
  card.querySelector('.wc').textContent =
    n ? n + (n === 1 ? ' word' : ' words') + (n > 150 ? ', long for HN' : '') + ' · ' + saved : saved === 'saved' ? '' : saved;
}

async function saveNote(card) {
  clearTimeout(timers.get(card));
  timers.delete(card);
  const note = card.querySelector('textarea').value;
  const ok = await send('note', {...thread(card), note}, card.dataset.id);
  if (card.querySelector('textarea').value === note) count(card, ok ? 'saved' : 'not saved');
}

async function setCommented(id, title, commented) {
  if (await send('commented', {id, title, commented}, id)) show();
}

function row(...parts) {
  const li = document.createElement('li');
  li.append(...parts);
  return li;
}

function show() {
  for (const card of cards) {
    const on = (mine.threads[card.dataset.id] || {}).commented;
    card.classList.toggle('done', !!on);
    card.querySelector('.act').textContent = on ? 'Undo' : 'I commented';
    card.querySelector('.when').textContent = on ? 'Commented ' + day(on) + '. Later runs leave this thread out.' : '';
  }
  const done = Object.entries(mine.threads).filter(([, t]) => t.commented)
    .sort((a, b) => b[1].commented.localeCompare(a[1].commented) || b[0] - a[0]);
  $('#ncomm').textContent = done.length;
  $('#comments').replaceChildren(...done.slice(0, 12).map(([id, t]) => {
    const a = document.createElement('a'), undo = document.createElement('button');
    a.href = 'https://news.ycombinator.com/item?id=' + id;
    a.target = '_blank';
    a.rel = 'noopener';
    a.textContent = t.title || 'Thread ' + id;
    undo.textContent = 'Undo';
    undo.setAttribute('aria-label', 'Undo: ' + a.textContent);
    undo.onclick = () => setCommented(id, t.title, false);
    return row(day(t.commented) + ' ', a, ' ', undo);
  }));
  const k = mine.karma, last = k[k.length - 1], sign = n => (n > 0 ? '+' : '') + n;
  $('#karmanow').textContent = last ? last[1] : '–';
  $('#karmasince').textContent = k.length > 1 ? 'karma, ' + sign(last[1] - k[0][1]) + ' since ' + day(k[0][0]) : 'karma';
  $('#karmalog').replaceChildren(...k.map(([d, n], i) =>
    row(day(d) + ': ' + n + (i ? ' (' + sign(n - k[i - 1][1]) + ')' : ''))).reverse().slice(0, 14));
}

// The news drafts' Copy buttons need only the clipboard, not the server's saved notes.
document.querySelectorAll('.copy').forEach(b => {
  b.onclick = async () => {
    try {
      await navigator.clipboard.writeText(b.dataset.copy);
      b.textContent = 'Copied';
    } catch (e) {
      b.textContent = 'Not copied: select the text';
    }
    setTimeout(() => { b.textContent = 'Copy'; }, 2000);
  };
});

async function start() {
  try {
    mine = await call('mine');
  } catch (e) {
    return say("Can't load your notes: " + e.message, true);
  }
  for (const card of cards) {
    const box = card.querySelector('textarea');
    box.value = (mine.threads[card.dataset.id] || {}).note || '';
    if (box.value) card.querySelector('details').open = true;
    count(card, 'saved');
    box.oninput = () => {
      count(card, 'saving…');
      clearTimeout(timers.get(card));
      timers.set(card, setTimeout(saveNote, 600, card));
    };
    box.onblur = () => timers.has(card) && saveNote(card);
    card.querySelector('.act').onclick = () => {
      const {id, title} = thread(card);
      setCommented(id, title, !card.classList.contains('done'));
    };
  }
  $('#karmaform').onsubmit = async e => {
    e.preventDefault();
    const box = $('#karma');
    if (await send('karma', {karma: box.valueAsNumber}, 'karma')) {
      box.value = '';
      show();
    }
  };
  addEventListener('pagehide', () => [...timers.keys()].forEach(saveNote));
  document.querySelectorAll('[disabled]').forEach(x => { x.disabled = false; });
  say('');
  show();
}
start();

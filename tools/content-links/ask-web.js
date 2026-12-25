'use strict';
// Asks websites whether a page is still there: one request at a time for each
// site with a pause between them, and answers kept in a cache.

const fs = require('fs');
const path = require('path');

const CLIENT = 'Mozilla/5.0 (compatible; link-checker/1.0)'; // says nothing about who runs it
const MAX_HOPS = 10;
const MAX_BYTES = 3 * 1024 * 1024;
const LONGEST_WAIT = 60; // seconds a site may ask us to wait before we give up on it
const DAY = 24 * 60 * 60 * 1000;
const KEEP = { fine: 14 * DAY, moved: 14 * DAY, blocked: 7 * DAY, gone: DAY }; // others aren't kept
const CACHE_FORMAT = 1;

const BLOCKED = new Set([401, 403, 405, 406, 407, 429, 451, 999]); // 999 is LinkedIn's
const BOT_CHECK = /<title[^>]*>\s*(?:just a moment|attention required|access denied|client challenge|pardon our interruption|are you a robot|verify(?:ing)? you are human|robot check|security check|checking your browser|request rejected|human verification|making sure you)/i;
const NO_SITE = new Set(['ENOTFOUND']);
const TOO_SLOW = new Set(['UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_HEADERS_TIMEOUT', 'UND_ERR_BODY_TIMEOUT', 'ETIMEDOUT']);

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

// A part that a script on the page makes or reads, so the HTML can't show it.
const isScriptPart = part => !part || /^(?::~:|[/!?]|L\d|page=|gid=|.*=)/.test(part);

class WebAsker {
  constructor({ pause = 1, timeout = 20, atOnce = 8, cacheFile = null, fresh = false, deadline = Infinity } = {}) {
    Object.assign(this, { pause, timeout, cacheFile, deadline });
    this.queues = new Map(); // site -> the last request to it
    this.refusing = new Set(); // sites that kept saying "too many requests"
    this.free = atOnce;
    this.waiting = [];
    this.asked = 0;
    this.pages = new Map(); // address -> answer on its way, so none is asked twice
    this.cache = {};
    if (cacheFile && !fresh) {
      try {
        const saved = JSON.parse(fs.readFileSync(cacheFile, 'utf8'));
        if (saved.format === CACHE_FORMAT) this.cache = saved.pages;
      } catch { /* no cache yet, or not a readable one: start again */ }
    }
  }

  save() {
    if (!this.cacheFile) return;
    fs.mkdirSync(path.dirname(this.cacheFile), { recursive: true });
    fs.writeFileSync(`${this.cacheFile}.part`, JSON.stringify({ format: CACHE_FORMAT, pages: this.cache }));
    fs.renameSync(`${this.cacheFile}.part`, this.cacheFile);
  }

  // { state, detail, to?, parts } for a page. `parts` is every #part that any
  // link wants of it; the answer says which of them are missing.
  page(address, parts = []) {
    if (!this.pages.has(address)) this.pages.set(address, this.fromCacheOrWeb(address, parts));
    return this.pages.get(address);
  }

  async fromCacheOrWeb(address, parts) {
    const kept = this.cache[address];
    if (kept && Date.now() - kept.when < (KEEP[kept.state] || 0) && parts.every(p => p in kept.parts)) return kept;
    const answer = { ...(await this.follow(address, parts)), when: Date.now() };
    answer.parts ||= Object.fromEntries(parts.map(p => [p, null])); // null: can't tell
    if (KEEP[answer.state] && !answer.passing) this.cache[address] = answer;
    return answer;
  }

  async follow(address, parts) {
    let at = address;
    let lasting = address; // as far as the redirects are permanent
    let allLasting = true;
    for (let hop = 0; hop <= MAX_HOPS; hop++) {
      const reply = await this.request(at, parts);
      if (!reply.next) {
        if (reply.state !== 'fine' || lasting === address) return reply;
        return { ...reply, state: 'moved', to: lasting, detail: howMoved(address, lasting) };
      }
      allLasting &&= reply.lasting;
      at = reply.next;
      if (allLasting) lasting = at;
    }
    return { state: 'unsure', detail: 'keeps redirecting' };
  }

  // One polite request. `next` is where a redirect points.
  request(address, parts) {
    const site = new URL(address).host;
    const turn = (this.queues.get(site) || Promise.resolve()).then(async () => {
      if (this.refusing.has(site)) return { state: 'blocked', detail: '429, asked us to stop', passing: true };
      for (let attempt = 0; ; attempt++) {
        if (Date.now() > this.deadline) return { state: 'unchecked', detail: 'out of time' };
        await this.takeSlot();
        let reply;
        try {
          reply = await this.send(address, parts);
        } finally {
          this.giveSlot();
        }
        await sleep(this.pause * 1000);
        if (reply.wait === undefined) return reply;
        if (attempt || reply.wait > LONGEST_WAIT) {
          this.refusing.add(site);
          return { ...reply, passing: true };
        }
        await sleep(reply.wait * 1000);
      }
    });
    this.queues.set(site, turn.catch(() => {}));
    return turn;
  }

  async takeSlot() {
    if (this.free > 0) this.free--;
    else await new Promise(resolve => this.waiting.push(resolve));
  }

  giveSlot() {
    const next = this.waiting.shift();
    if (next) next();
    else this.free++;
  }

  async send(address, parts) {
    this.asked++;
    const stop = AbortSignal.timeout(this.timeout * 1000);
    try {
      const res = await fetch(address, {
        redirect: 'manual', signal: stop,
        headers: { 'User-Agent': CLIENT, Accept: 'text/html,application/xhtml+xml,*/*;q=0.8', 'Accept-Language': 'en' }
      });
      const done = answer => { res.body?.cancel().catch(() => {}); return answer; };
      const { status } = res;
      const location = res.headers.get('location');
      if (status >= 300 && status < 400 && location) {
        const next = new URL(location, address);
        if (!/^https?:$/.test(next.protocol)) return done({ state: 'unsure', detail: `redirects to ${next.protocol}` });
        next.hash = '';
        return done({ next: next.href, lasting: status === 301 || status === 308 });
      }
      if (status === 404 || status === 410) {
        const hidden = new URL(address).host === 'github.com' ? ', or a private repo' : '';
        return done({ state: 'gone', detail: status + hidden });
      }
      if (status === 429) {
        const wait = Number(res.headers.get('retry-after') || 10);
        return done({ state: 'blocked', detail: '429', wait: Number.isFinite(wait) ? wait : LONGEST_WAIT });
      }
      if (BLOCKED.has(status) || res.headers.has('cf-mitigated')) return done({ state: 'blocked', detail: String(status) });

      const isHtml = /html/i.test(res.headers.get('content-type') || '');
      const { text, whole } = isHtml ? await readSome(res, parts.length ? MAX_BYTES : 64 * 1024) : done({ text: '', whole: false });
      if (BOT_CHECK.test(text)) return { state: 'blocked', detail: 'bot check' };
      if (status >= 400) return { state: 'unsure', detail: `error ${status}` };
      // "This page has moved" pages, which forward at once.
      const forward = /<meta\b(?=[^>]*http-equiv\s*=\s*["']?refresh)[^>]*content\s*=\s*["']\s*0\s*[;,]\s*url\s*=\s*([^"'>]+)/i.exec(text);
      const next = forward && URL.parse(forward[1].trim().replace(/&amp;/g, '&'), address);
      if (next && /^https?:$/.test(next.protocol) && next.href !== address) {
        next.hash = '';
        return { next: next.href, lasting: true };
      }
      return { state: 'fine', detail: String(status), parts: findParts(text, whole, parts) };
    } catch (error) {
      const code = error.cause?.code || error.code || '';
      if (stop.aborted || TOO_SLOW.has(code)) return { state: 'slow', detail: `no answer in ${this.timeout} s` };
      if (NO_SITE.has(code)) return { state: 'gone', detail: 'no such site', noSite: true };
      return { state: 'unsure', detail: String(code || error.cause?.message || error.message) };
    }
  }
}

// What to make of a move, when the two addresses alone can tell.
function howMoved(from, to) {
  const [a, b] = [new URL(from), new URL(to)];
  if (b.pathname === '/' && !b.search && a.pathname !== '/') return 'to a front page, so the page itself may be gone';
  const same = url => (url.host.replace(/^www\./, '') + url.pathname.replace(/\/$/, '') + url.search).toLowerCase();
  return same(a) === same(b) || (a.pathname === '/' && a.host.replace(/^www\./, '') === b.host.replace(/^www\./, ''))
    ? 'same page, the address is only tidied' : '';
}

async function readSome(res, limit) {
  const chunks = [];
  let size = 0;
  for await (const chunk of res.body || []) { // leaving the loop closes the connection
    chunks.push(chunk);
    size += chunk.length;
    if (size >= limit) return { text: Buffer.concat(chunks).toString('utf8'), whole: false };
  }
  return { text: Buffer.concat(chunks).toString('utf8'), whole: true };
}

// { part: true, false or null } — null when the HTML can't settle it.
function findParts(html, whole, parts) {
  const names = new Set();
  if (parts.length) {
    for (const m of html.matchAll(/\s(?:id|name)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi)) names.add(m[1] ?? m[2] ?? m[3]);
  }
  const words = html.replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
  const plainPage = whole && words.length > 500; // less means a script fills the page in
  return Object.fromEntries(parts.map(part => {
    if (isScriptPart(part)) return [part, null];
    let read = part;
    try { read = decodeURIComponent(part); } catch { /* as it is */ }
    if ([part, read, `user-content-${read}`].some(name => names.has(name))) return [part, true];
    return [part, plainPage ? false : null];
  }));
}

module.exports = { WebAsker, isScriptPart, CLIENT };

'use strict';
// Finds the articles in an oat-content checkout, and the links in one article.

const fs = require('fs');
const path = require('path');

const isArticle = name => name.endsWith('.md') && !name.endsWith('-as-live.md');
const isLeftOut = name => name === '_as-published' || name === 'node_modules' || name.startsWith('.');

// Every article under `target` (a file or folder), sorted.
function findArticles(target) {
  if (!fs.statSync(target).isDirectory()) return isArticle(path.basename(target)) ? [target] : [];
  if (isLeftOut(path.basename(target))) return [];
  return fs.readdirSync(target, { withFileTypes: true })
    .sort((a, b) => a.name.localeCompare(b.name))
    .flatMap(entry => {
      const full = path.join(target, entry.name);
      if (entry.isDirectory()) return isLeftOut(entry.name) ? [] : findArticles(full);
      return entry.isFile() && isArticle(entry.name) ? [full] : [];
    });
}

const blank = text => text.replace(/[^\n]/g, ' ');

// Hides what a reader doesn't see as a link: comments, code blocks, `code`.
// Positions stay the same, so line numbers do too.
function hideCode(text) {
  return text
    .replace(/<!--[\s\S]*?(?:-->|$)/g, blank)
    .replace(/^ {0,3}(`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^ {0,3}\1[`~]*[ \t]*$|(?![\s\S]))/gm, blank)
    .replace(/(?<!`)(`+)(?!`)[^\n]*?[^`\n]\1(?!`)/g, blank);
}

const unescapeHtml = s => s.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#39;/g, "'")
  .replace(/&lt;/g, '<').replace(/&gt;/g, '>');

const plain = s => s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/<[^>]*>/g, '')
  .replace(/[*_`]/g, '').replace(/\s+/g, ' ').trim();

// The address after "](": <...> or up to the matching bracket, without a title.
function addressAt(text, from) {
  let at = from;
  while (/\s/.test(text[at] || '')) at++;
  if (text[at] === '<') {
    const end = text.indexOf('>', at);
    const close = end < 0 ? -1 : text.indexOf(')', end);
    return close < 0 ? null : { url: text.slice(at + 1, end), end: close + 1 };
  }
  const start = at;
  let depth = 0;
  for (; at < text.length; at++) {
    const c = text[at];
    if (c === '\\') at++;
    else if (c === '(') depth++;
    else if (c === ')' && depth-- === 0) return { url: text.slice(start, at), end: at + 1 };
    else if (/\s/.test(c)) {
      const title = /^\s+(?:"[^"]*"|'[^']*')\s*\)/.exec(text.slice(at, at + 500));
      if (title) return { url: text.slice(start, at), end: at + title[0].length };
      // Not Markdown: an address with a space in it. Take it as it was meant.
      if (c === '\n') return null;
    }
  }
  return null;
}

// [{ url, text, line }] for every link and image in an article, in order.
function findLinks(source) {
  let text = hideCode(source);
  const found = [];
  const lineStarts = [0];
  for (let i = text.indexOf('\n'); i >= 0; i = text.indexOf('\n', i + 1)) lineStarts.push(i + 1);
  const lineOf = at => {
    let low = 0;
    let high = lineStarts.length - 1;
    while (low < high) {
      const mid = (low + high + 1) >> 1;
      if (lineStarts[mid] <= at) low = mid;
      else high = mid - 1;
    }
    return low + 1;
  };
  const add = (at, url, words) => {
    url = unescapeHtml(url.trim());
    found.push({ at, url, text: plain(unescapeHtml(words)) || url, line: lineOf(at) });
  };
  const hide = (from, to) => { text = text.slice(0, from) + blank(text.slice(from, to)) + text.slice(to); };

  // HTML: <a href>, and anything with a src or srcset.
  for (const m of [...text.matchAll(/<([a-z][a-z0-9]*)(?=[\s/>])(?:"[^"]*"|'[^']*'|[^>"'])*>/gi)]) {
    const attribute = name => {
      const a = new RegExp(`\\s${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s>]+))`, 'i').exec(m[0]);
      return a && (a[1] ?? a[2] ?? a[3]);
    };
    const isA = m[1].toLowerCase() === 'a';
    const url = attribute(isA ? 'href' : 'src');
    if (url != null) {
      const inside = isA ? /^([\s\S]*?)<\/a>/i.exec(text.slice(m.index + m[0].length)) : null;
      const alt = inside && /\salt\s*=\s*"([^"]*)"/i.exec(inside[1]);
      add(m.index, url, isA ? (inside && plain(inside[1])) || (alt && alt[1]) || '' : attribute('alt') || '');
    }
    // A <picture>'s other sizes, such as the one phones get: "address 2x, address".
    for (const one of (attribute('srcset') || '').split(/,\s+/).filter(s => s.trim())) {
      add(m.index, one.trim().split(/\s+/)[0], attribute('alt') || 'other size of an image');
    }
    hide(m.index, m.index + m[0].length);
  }

  // Markdown: [words](address), ![alt](address), and an image inside a link.
  const opens = [];
  const spans = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '\\') i++;
    else if (text[i] === '[') opens.push(i);
    else if (text[i] === ']' && opens.length) {
      const open = opens.pop();
      if (text[i + 1] !== '(') continue;
      const address = addressAt(text, i + 2);
      if (!address) continue;
      add(open, address.url, text.slice(open + 1, i));
      spans.push([i + 1, address.end]);
      i = address.end - 1;
    }
  }
  for (const [from, to] of spans) hide(from, to);

  // [name]: address, at the foot of an article. [^1]: is a footnote's text.
  for (const m of [...text.matchAll(/^ {0,3}\[([^\]^][^\]]*)\]:[ \t]*(?:<([^>\n]+)>|(\S+))/gm)]) {
    add(m.index, m[2] ?? m[3], m[1]);
    hide(m.index, m.index + m[0].length);
  }

  // Bare addresses, without the full stop or bracket that follows them.
  for (const m of text.matchAll(/\bhttps?:\/\/[^\s<>"'`|\\\]]+/gi)) {
    let url = m[0].replace(/[.,;:!?*_]+$/, '');
    while (url.endsWith(')') && url.split(')').length > url.split('(').length) {
      url = url.slice(0, -1).replace(/[.,;:!?*_]+$/, '');
    }
    add(m.index, url, '');
  }
  return found.sort((a, b) => a.at - b.at).map(({ url, text: words, line }) => ({ url, text: words, line }));
}

// The #parts an article has: its headings, the way GitHub names them, and ids.
function partsOfMarkdown(source) {
  const text = hideCode(source);
  const parts = new Set([...text.matchAll(/\s(?:id|name)\s*=\s*["']([^"']+)["']/gi)].map(m => m[1]));
  const seen = new Map();
  for (const m of text.matchAll(/^ {0,3}#{1,6}[ \t]+(.+?)[ \t]*#*$/gm)) {
    const slug = plain(m[1]).toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');
    const n = seen.get(slug) || 0;
    seen.set(slug, n + 1);
    parts.add(n ? `${slug}-${n}` : slug);
  }
  return parts;
}

module.exports = { findArticles, findLinks, partsOfMarkdown };

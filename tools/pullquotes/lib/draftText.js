'use strict';

// Reads a markdown draft into the sentences a pull quote may be taken from.
// Everything here works from the draft's own text, so a pick is a sentence
// number and the words on the card can only be the draft's words.

const MAX_WORDS = 30; // sop-pullquote-selection.md, "Length and form"
const MIN_WORDS = 5;

const EXISTING_PULLQUOTE_RE =
  /class="oat-pullquote"|<img\b[^>]*\bsrc="[^"]*(?:pullquote-|\/blockquotes\/blockquote-)[^"]*"|!\[[^\]]*\]\([^)]*(?:pullquote-|\/blockquotes\/blockquote-)[^)]*\)/;

const END_MATTER_RE =
  /^(?:#{1,6}\s*|\*\*)[^\p{L}\p{N}]*(?:sources?|references?|bibliography|citations?|further reading|works cited|endnotes|footnotes|about the author|professional standard of practice)\b/iu;

const NUMBER_WORDS = [
  'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve',
  'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen',
  'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety',
  'hundreds?', 'thousands?', 'millions?', 'billions?', 'trillions?', 'dozens?',
  'percent', 'per cent', 'half', 'thirds?', 'quarters?', 'twice', 'tenfold',
  'doubled?', 'doubles', 'tripled?', 'triples', 'quadrupled?'
].join('|');
const FIGURE_RE = new RegExp(`\\d|%|\\b(?:${NUMBER_WORDS})\\b`, 'i');

// A citation is a marker on the sentence itself: a footnote, a bracketed
// reference number, or a link. Links to Owen's own pages cite nothing.
const OWN_PAGES_RE = /owencorpening|owensappliedthinking/i;

// The series header lines that open (and sometimes close) every article.
const HEADER_LINE_RE = /exploring the hidden logic|new to this series|it['’]s not activism/i;

const BOILERPLATE_RE = /it['’]s not activism|it['’]s not theory|it['’]s engineering|subscribe|owensappliedthinking|owencorpening|conceptual analys[ei]s|nothing (?:here|published here) constitutes|licensed engineer in your/i;

// Openers that point back at a sentence the card does not show.
const LEANING_OPENER_RE = /^[^\p{L}]*(?:they|he|she|it|this|that|these|those|but|so|and|or|such|here|all of (?:that|this|it))(?:['’]\w+)?\b/iu;

const ABBREVIATION_RE = /(?:^|[\s("“])(?:Mr|Mrs|Ms|Dr|St|Rd|Jr|Sr|Prof|Gen|Gov|Lt|Col|No|vs|e\.g|i\.e|etc|approx|Inc|Corp|Co|Ltd|Fig|al|a\.m|p\.m|[A-Z](?:\.[A-Z])*)\.$/;

function countWords(text) {
  return (text.match(/[\p{L}\p{N}][\p{L}\p{N}'’.,-]*/gu) || []).length;
}

function hasPullquotes(markdown) {
  return EXISTING_PULLQUOTE_RE.test(markdown);
}

function splitSentences(paragraph) {
  const parts = [];
  let start = 0;
  const boundary = /[.!?…][”"’'»)\]*_]*(?:\s*\[(?:\^[^\]]+|\d+)\](?!\())*\s+(?=[“"‘'(*_[]*[\p{Lu}\p{N}])/gu;
  let match;
  while ((match = boundary.exec(paragraph))) {
    const end = match.index + match[0].length;
    const candidate = paragraph.slice(start, end).trim();
    if (ABBREVIATION_RE.test(candidate)) continue;
    parts.push(candidate);
    start = end;
  }
  const rest = paragraph.slice(start).trim();
  if (rest) parts.push(rest);
  // "(Source, 2024)." or "[1]" standing after a sentence belongs to it.
  return parts.reduce((out, part) => {
    if (out.length && /^(?:\(\s*\[|\[\^?\d+\]|\[[^\]]+\]\([^)]*\)[.)]?$)/.test(part)) out[out.length - 1] += ` ${part}`;
    else out.push(part);
    return out;
  }, []);
}

const ENTITIES = {
  '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&nbsp;': ' ',
  '&mdash;': '—', '&ndash;': '–', '&rsquo;': '’', '&lsquo;': '‘', '&ldquo;': '“', '&rdquo;': '”'
};

// The sentence as a reader sees it: markup and citation markers gone, words untouched.
function toPlainText(raw) {
  return raw
    .replace(/\s*\[\^[^\]]+\]/g, '')
    .replace(/\s*\(\s*\[[^\]]+\]\([^)]*\)\s*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/\s*\[\d+(?:\s*[,–-]\s*\d+)*\]/g, '')
    .replace(/\\([^\w\s])/g, '$1')
    .replace(/&#(\d+);/g, (_, code) => String.fromCodePoint(Number(code)))
    .replace(/&[a-z]+;/g, entity => ENTITIES[entity] || entity)
    .replace(/[*`]+/g, '')
    .replace(/(^|[\s("“])_+|_+(?=$|[\s.,;:!?)"”])/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

function hasCitation(raw) {
  if (/\[\^[^\]]+\]|\[\d+(?:\s*[,–-]\s*\d+)*\](?!\()/.test(raw)) return true;
  const links = [...raw.matchAll(/\]\((https?:[^)\s]+)/g)].map(m => m[1]);
  return links.some(url => !OWN_PAGES_RE.test(url));
}

function rejectReason(raw, plain) {
  const words = countWords(plain);
  if (words < MIN_WORDS) return 'too short';
  if (words > MAX_WORDS) return 'too long';
  if (!/[.!?…][”"’')]*$/.test(plain)) return 'not a full sentence';
  if (/^\*\*[^*]+:\s*\*\*|^\*\*[^*]+\*\*\s*:/.test(raw)) return 'labelled line';
  if (/^[^\p{L}]*\p{Ll}/u.test(plain)) return 'fragment';
  if (/["“”]/.test(plain)) return 'contains quoted speech';
  if (/[[\]{}<>|]|https?:|→|\b\w+\.(?:com|org|net|gov|io)\b/.test(plain)) return 'contains markup';
  if ((plain.match(/\(/g) || []).length !== (plain.match(/\)/g) || []).length) return 'open bracket';
  if (BOILERPLATE_RE.test(plain)) return 'boilerplate';
  if (FIGURE_RE.test(plain) && !hasCitation(raw)) return 'figure without a citation';
  return null;
}

function leansOnContext(plain) {
  return LEANING_OPENER_RE.test(plain);
}

// What a run of lines is, for placing cards: headings and hidden blocks are
// not paragraphs, media is a paragraph a card must not touch.
function blockKind(run) {
  const text = run.map(l => l.trim());
  if (text.length === 1 && /^#{1,6}\s/.test(text[0])) return 'heading';
  if (text.every(l => /^(?:(?:[-*_]\s*){3,}|={3,})$/.test(l))) return 'rule';
  if (text.every(l => /^(?:!\[|<\/?(?:img|figure|figcaption|p|a)\b|\||&lt;)/i.test(l) || EXISTING_PULLQUOTE_RE.test(l))) return 'media';
  return 'text';
}

// Returns { lines, eol, totalWords, sentences, blocks }. Each sentence
// carries the line its paragraph ends on, the word count up to there and
// the index of its block. Blocks are the draft's blank-line separated runs.
function parseDraft(markdown) {
  const eol = markdown.includes('\r\n') ? '\r\n' : '\n';
  const lines = markdown.split(/\r?\n/);
  const sentences = [];
  const blocks = [];
  let words = 0;
  let i = 0;
  let ended = false;

  if (lines[0] === '---') {
    const close = lines.indexOf('---', 1);
    if (close > 0) i = close + 1;
  }

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (END_MATTER_RE.test(line.trim())) ended = true;

    const skip = (to, kind) => { blocks.push({ start: i, end: Math.min(to, lines.length) - 1, words, kind, ended }); i = to; };
    const fence = /^\s*(```|~~~)/.exec(line);
    if (fence) { skip(skipPast(lines, i + 1, l => l.trim().startsWith(fence[1])), 'media'); continue; }
    if (/^\s*<!--/.test(line)) { skip(skipPast(lines, i, l => l.includes('-->')), 'hidden'); continue; }
    const block = /^\s*<(details|figure|table|style|script|div)\b/i.exec(line);
    if (block) {
      const kind = /^(?:style|script)$/i.test(block[1]) ? 'hidden' : 'media';
      skip(skipPast(lines, i, l => l.toLowerCase().includes(`</${block[1].toLowerCase()}>`)), kind);
      continue;
    }

    let end = i;
    while (end + 1 < lines.length && lines[end + 1].trim()) end++;
    const run = lines.slice(i, end + 1);

    const paragraphs = [];
    let open = null;
    for (const raw of run) {
      const text = raw.trim();
      if (/^(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>|&gt;|\||<|!\[|={3,}|(?:[-*_]\s*){3,}$)/.test(text)) {
        if (!/^(?:\||<|!\[|={3,}|(?:[-*_]\s*){3,}$)/.test(text)) words += countWords(toPlainText(text));
        open = null;
        continue;
      }
      words += countWords(toPlainText(text));
      if (open === null) { paragraphs.push(text); open = paragraphs.length - 1; }
      else paragraphs[open] += ` ${text}`;
      if (/ {2}$/.test(raw)) open = null;
    }

    const joined = run.map(l => l.trim()).join(' ');
    const kind = blockKind(run);
    blocks.push({
      start: i, end, words, kind, ended,
      leadIn: /:[*_]*\s*$/.test(lines[end]),
      header: HEADER_LINE_RE.test(joined) || BOILERPLATE_RE.test(toPlainText(joined)) && countWords(toPlainText(joined)) <= 20,
      shape: kind !== 'text' ? null : /^(?:[-*+]\s|\d+[.)]\s)/.test(joined) ? 'list' : /^\*\*/.test(joined) ? 'bold'
        : countWords(toPlainText(joined)) <= 4 ? 'short' : null
    });
    if (!ended) {
      for (const paragraph of paragraphs) {
        if (/^(\*|_)(?!\1)[^*_]+\1$/.test(paragraph)) continue; // bylines, taglines, asides set in italics
        if (/^[\w /-]{2,24}:\s/.test(paragraph)) continue; // "text_status: stub", "By: ..."
        const paragraphId = `${i}:${paragraph.length}:${sentences.length}`;
        splitSentences(paragraph).forEach((raw, order) => {
          const text = toPlainText(raw);
          sentences.push({
            id: sentences.length + 1, text, order, paragraph: paragraphId,
            endLine: end, words, block: blocks.length - 1, reject: rejectReason(raw, text)
          });
        });
      }
    }
    i = end + 1;
  }
  return { lines, eol, totalWords: words, sentences, blocks };
}

function skipPast(lines, from, isEnd) {
  let i = from;
  while (i < lines.length && !isEnd(lines[i])) i++;
  return i + 1;
}

// Puts each embed in its own block after the paragraph that ends on endLine,
// one blank line either side, as the published articles have it.
function insertEmbeds({ lines, eol }, placements) {
  const out = lines.slice();
  for (const { endLine, embed } of [...placements].sort((a, b) => b.endLine - a.endLine)) {
    out.splice(endLine + 1, 0, '', ...embed.split('\n'));
    const after = endLine + 2 + embed.split('\n').length;
    if (after < out.length && out[after].trim()) out.splice(after, 0, '');
  }
  return out.join(eol);
}

module.exports = {
  parseDraft, splitSentences, toPlainText, hasCitation, rejectReason, leansOnContext,
  hasPullquotes, insertEmbeds, countWords, EXISTING_PULLQUOTE_RE, MAX_WORDS
};

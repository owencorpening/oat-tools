'use strict';

const { countWords, leansOnContext, MAX_WORDS } = require('./draftText');

const PROMPT_HEADER = `Below is a whole draft article. Pick pull quote candidates from it, judged by the SOP above. This run differs from the SOP in three ways: you see the whole article, you return many candidates instead of one, and you answer with sentence numbers instead of text.

Only sentences marked [S<number>] may be picked. Unmarked sentences are there for context.

Rules:
- Each candidate is one marked sentence, or two marked sentences that directly follow each other in the same paragraph when the second is a short payoff to the first ("ids": [12, 13], at most ${MAX_WORDS} words together).
- It must make full sense to someone who has read nothing else. Reject anything whose "this", "that", "it", "they", "he", "she" or "the plan" points back to an earlier sentence, and anything that opens by leaning on the line before ("But", "So", "And that").
- Reject notes to self, outline text, editorial instructions, scene labels and status lines.
- In fiction and memoir, a line that carries the scene or the point of the story counts as a thesis.
- Score 1 to 10. 10 stops a stranger mid-scroll. 6 is the lowest score worth printing on a card; leave out anything below 6.
- Spread the candidates over the whole article: consider every stretch of about 300 words, and return the best one or two from each stretch that has any. Up to 24 in all.

Respond with ONLY a JSON array, no prose and no code fence:
[{"ids": [12], "score": 8, "type": "thesis|mechanism|number|reversal"}]
If nothing qualifies, respond with [].

--- ARTICLE START ---
`;

function buildPrompt(parsed) {
  const blocks = [];
  let last = null;
  for (const s of parsed.sentences) {
    const text = s.reject ? s.text : `[S${s.id}] ${s.text}`;
    if (s.paragraph === last) blocks[blocks.length - 1] += ` ${text}`;
    else blocks.push(text);
    last = s.paragraph;
  }
  return `${PROMPT_HEADER}${blocks.join('\n\n')}\n--- ARTICLE END ---`;
}

function parseArray(responseText) {
  const text = String(responseText || '');
  const start = text.indexOf('[');
  const end = text.lastIndexOf(']');
  if (start === -1 || end < start) throw new Error(`No JSON array in the model's answer: ${text.slice(0, 200)}`);
  return JSON.parse(text.slice(start, end + 1));
}

function parseResponse(responseText) {
  return parseArray(responseText).filter(c => c && Array.isArray(c.ids) && Number.isFinite(Number(c.score)));
}

// Turns the model's sentence numbers back into the draft's text, dropping
// anything that breaks a rule. Nothing the model writes reaches a card.
function resolveCandidates(parsed, picks) {
  const byId = new Map(parsed.sentences.map(s => [s.id, s]));
  const seen = new Set();
  const out = [];
  for (const pick of picks) {
    const ids = pick.ids.map(Number);
    const parts = ids.map(id => byId.get(id));
    if (!parts.length || parts.length > 2 || parts.some(s => !s || s.reject)) continue;
    if (parts.length === 2 && (parts[0].paragraph !== parts[1].paragraph || parts[1].order !== parts[0].order + 1)) continue;
    if (leansOnContext(parts[0].text)) continue;
    const text = parts.map(s => s.text).join(' ');
    if (countWords(text) > MAX_WORDS || seen.has(text)) continue;
    seen.add(text);
    out.push({ text, type: pick.type || '', score: Number(pick.score), endLine: parts[0].endLine, words: parts[0].words, block: parts[0].block });
  }
  return out;
}

// The second check: the same lines with the article taken away, which is how
// someone scrolling past meets a card.
function buildStandalonePrompt(candidates) {
  const list = candidates.map((c, i) => `${i + 1}. ${c.text}`).join('\n');
  return `Check these lines.

${list}

Respond with ONLY a JSON array of the lines that fail, no prose and no code fence. "word" is the word or phrase, copied from the line, that leaves the reader lost:
[{"line": 3, "word": "them"}]
If every line passes, respond with [].`;
}

function parseFailures(responseText) {
  return parseArray(responseText).filter(f => f && Number.isInteger(f.line) && typeof f.word === 'string');
}

// A failure counts only if the word it blames is really in the line.
function dropFailures(candidates, failures) {
  return candidates.filter((c, i) => !failures.some(f =>
    f.line === i + 1 && f.word.trim() && c.text.toLowerCase().includes(f.word.trim().toLowerCase())));
}

// The best-scoring set of up to `max` quotes whose cards sit at least `gap`
// words apart, and at least `gap` words from any card already in the draft.
function chooseSpread(candidates, { gap, max, taken = [] }) {
  const open = candidates
    .filter(c => c.score >= 6 && taken.every(words => Math.abs(words - c.words) >= gap))
    .sort((a, b) => a.words - b.words);
  let best = { score: 0, picks: [] };
  const walk = (from, picks, score) => {
    if (score > best.score) best = { score, picks };
    if (picks.length === max) return;
    for (let i = from; i < open.length; i++) {
      if (picks.length && open[i].words - picks[picks.length - 1].words < gap) continue;
      walk(i + 1, [...picks, open[i]], score + open[i].score);
    }
  };
  walk(0, [], 0);
  return best.picks;
}

module.exports = { buildPrompt, parseResponse, resolveCandidates, buildStandalonePrompt, parseFailures, dropFailures, chooseSpread };

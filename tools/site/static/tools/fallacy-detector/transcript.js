// Reads a .txt, .srt or .vtt file for the Fallacy Detector page, in the browser.
// The caption rules are the ones in oat-fallacy-detector's
// fallacy_detector/core/transcript.py (copied 2026-12-24, commit bbab158); keep
// them the same. tools/site/test/fallacyTranscript.test.js runs that repo's cases.
(function (root, make) {
  if (typeof module === 'object' && module.exports) module.exports = make();
  else root.FDTranscript = make();
})(this, function () {
  'use strict';
  const MAX_BYTES = 5 * 1024 * 1024; // word-timed captions of a long recording fit well inside
  const TIME = String.raw`(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})`;
  const TIMING = new RegExp(String.raw`^\s*${TIME}\s*-->\s*${TIME}`);
  const SENTENCE_END = /[.?!]["'”’)\]]*$/;
  // Rolling captions repeat a line only while the cues touch. The same words
  // after a pause are the speaker repeating them, and are kept.
  const TOUCHING_SECONDS = 0.1;
  // Unpunctuated captions still need places where a long transcript can be split.
  const MAX_UNBROKEN_CHARS = 1000;

  // The message is for the visitor.
  class TranscriptError extends Error {}

  function decode(bytes) {
    const [a, b] = bytes;
    const encoding = a === 0xff && b === 0xfe ? 'utf-16le' : a === 0xfe && b === 0xff ? 'utf-16be' : 'utf-8';
    let text;
    try {
      text = new TextDecoder(encoding, { fatal: true }).decode(bytes); // drops the byte order mark
    } catch (e) {
      text = '\0';
    }
    if (text.includes('\0')) throw new TranscriptError("isn't plain text this page can read. Save it as UTF-8 text, .srt or .vtt and try again.");
    return text.replace(/\r\n?/g, '\n');
  }

  // Returns the text to check. captions: the file was named .srt or .vtt;
  // captions are also recognised by what's in them.
  function parseTranscript(bytes, captions = false) {
    if (!bytes.length) throw new TranscriptError('is empty.');
    let text = decode(bytes);
    const isVtt = text.startsWith('WEBVTT');
    let words;
    if (captions || isVtt || startsLikeSrt(text)) {
      const cues = dropRollingRepeats(readCues(text, isVtt));
      if (!cues.length) throw new TranscriptError('has no captions with text in it.');
      text = join(cues);
      words = text.replace(/\[[^\]]*\]/g, ''); // [Music], [Applause]
    } else {
      text = words = text.trim();
    }
    if (!/[\p{L}\p{N}_]/u.test(words)) throw new TranscriptError('has no words to check.');
    return text;
  }

  function startsLikeSrt(text) {
    return text.split('\n').filter((line) => line.trim()).slice(0, 2).some((line) => TIMING.test(line));
  }

  const seconds = (h, m, s, fraction) => Number(h || 0) * 3600 + Number(m) * 60 + Number(s) + Number('0.' + fraction);

  function readCues(text, isVtt) {
    const lines = text.split('\n');
    const timings = [];
    lines.forEach((line, i) => { const m = TIMING.exec(line); if (m) timings.push([i, m]); });
    return timings.map(([i, m], n) => {
      const last = n + 1 === timings.length;
      let block = lines.slice(i + 1, last ? lines.length : timings[n + 1][0]);
      if (isVtt) {
        // An empty line ends a WebVTT cue. What follows is the next cue's
        // name, a NOTE or a STYLE block.
        if (block.includes('')) block = block.slice(0, block.indexOf(''));
      } else {
        // SubRip files in the wild have stray empty lines inside a cue, so
        // keep everything except the number that belongs to the next cue.
        while (block.length && !block[block.length - 1].trim()) block.pop();
        if (!last && block.length && /^\p{Nd}+$/u.test(block[block.length - 1].trim())) block.pop();
      }
      return { start: seconds(...m.slice(1, 5)), end: seconds(...m.slice(5, 9)), lines: block.map(clean).filter(Boolean) };
    });
  }

  const NAMED = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0', lrm: '\u200e', rlm: '\u200f' };
  function unescape(text) {
    return text.replace(/&(?:#x([\da-f]{1,6})|#(\d{1,7})|([a-z][a-z\d]*));/gi, (all, hex, dec, name) => {
      if (name) {
        if (Object.hasOwn(NAMED, name)) return NAMED[name];
        if (typeof document === 'undefined') return all;
        const box = document.createElement('textarea'); // any other name: the browser knows them all
        box.innerHTML = all;
        return box.value;
      }
      const code = hex ? parseInt(hex, 16) : Number(dec);
      return code > 0 && code <= 0x10ffff && !(code >= 0xd800 && code <= 0xdfff) ? String.fromCodePoint(code) : '\ufffd';
    });
  }

  function clean(line) {
    const plain = line.replace(/<v(?:\.[^\s>]*)?\s+([^>]+)>/g, '$1: ') // WebVTT speaker name
      .replace(/<\/?[a-zA-Z][^>]*>|<[\d:.]+>|\{\\[^}]*\}/g, ''); // styling and word times
    return unescape(plain).split(/\s+/).filter(Boolean).join(' ');
  }

  function dropRollingRepeats(raw) {
    const cues = [];
    let shown = []; // the lines of the cue before
    let shownUntil = null;
    for (const { start, end, lines } of raw) {
      let repeated = 0;
      if (shownUntil !== null && start - shownUntil <= TOUCHING_SECONDS) {
        for (let k = Math.min(shown.length, lines.length); k > 0 && !repeated; k--) {
          const tail = shown.slice(-k);
          if (tail.every((line, i) => line === lines[i])) repeated = k;
        }
      }
      if (lines.length > repeated) cues.push(lines.slice(repeated).join(' '));
      shown = lines;
      shownUntil = end;
    }
    return cues;
  }

  // One text, with line breaks where a long transcript may be split.
  function join(cues) {
    let out = '';
    let unbroken = 0;
    for (const cue of cues) {
      unbroken = SENTENCE_END.test(cue) ? 0 : unbroken + cue.length;
      const split = unbroken === 0 || unbroken > MAX_UNBROKEN_CHARS;
      out += cue + (split ? '\n' : ' ');
      if (split) unbroken = 0;
    }
    return out.trim();
  }

  // Reads a File from the file picker or a drop. The message of a
  // TranscriptError starts after the file's name: "talk.txt" + " is empty."
  async function readFile(file) {
    const ending = (/\.([^.]+)$/.exec(file.name) || [])[1];
    if (ending && !/^(txt|srt|vtt)$/i.test(ending)) throw new TranscriptError("isn't a .txt, .srt or .vtt file.");
    if (file.size > MAX_BYTES) throw new TranscriptError(`is too big (${(file.size / 1048576).toFixed(1)} MB). The most this page opens is ${MAX_BYTES / 1048576} MB.`);
    let bytes;
    try {
      bytes = new Uint8Array(await file.arrayBuffer());
    } catch (e) {
      throw new TranscriptError("couldn't be opened. Is it still there, and is it a file rather than a folder?");
    }
    return parseTranscript(bytes, /^(srt|vtt)$/i.test(ending || ''));
  }

  // The first part of a long text: at most max characters, ending at the last
  // line, sentence or word that fits, whichever is in its last tenth.
  function firstPart(text, max) {
    if (text.length <= max) return text;
    const head = text.slice(0, max + 1);
    const from = Math.floor(max * 0.9);
    const line = head.lastIndexOf('\n');
    const sentence = Math.max(...['. ', '? ', '! '].map((s) => head.lastIndexOf(s))) + 1;
    const word = head.lastIndexOf(' ');
    let cut = [line, sentence, word].find((at) => at >= from) || max;
    if (cut === max && /[\ud800-\udbff]/.test(text[max - 1])) cut--; // not half an emoji
    return text.slice(0, cut).trimEnd();
  }

  return { parseTranscript, readFile, firstPart, TranscriptError, MAX_BYTES };
});

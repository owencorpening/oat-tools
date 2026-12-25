'use strict';

function parseTables(text) {
  const lines = text.split('\n');
  const hidden = hiddenLines(lines);
  const tables = [];
  let i = 0;

  while (i < lines.length) {
    if (hidden[i] || !isTableLine(lines[i])) { i++; continue; }

    const startLine = i;
    const block = [];
    while (i < lines.length && !hidden[i] && isTableLine(lines[i])) {
      block.push(lines[i]);
      i++;
    }
    const endLine = i - 1;

    if (block.length < 2 || !isSeparatorLine(block[1])) continue;

    const headers = parseCells(block[0]);
    if (headers.length === 0) continue;

    const rows = block.slice(2).map(parseCells);

    tables.push({ startLine, endLine, headers, rows });
  }

  return tables;
}

// True for the lines inside a code fence or a comment that spans lines: a
// table there is an example or a note, not part of the article.
function hiddenLines(lines) {
  const hidden = [];
  let fence = null;
  let comment = false;
  for (const line of lines) {
    const mark = /^ {0,3}(`{3,}|~{3,})/.exec(line);
    if (fence) {
      hidden.push(true);
      if (mark && mark[1].startsWith(fence) && !line.trim().slice(mark[1].length)) fence = null;
    } else if (comment) {
      hidden.push(true);
      comment = !line.includes('-->');
    } else {
      if (mark) fence = mark[1];
      else comment = /^\s*<!--/.test(line) && line.lastIndexOf('<!--') > line.lastIndexOf('-->');
      hidden.push(Boolean(mark) || comment);
    }
  }
  return hidden;
}

function isTableLine(line) {
  return line.trimStart().startsWith('|');
}

// Separator row: | --- | :---: | ---: | etc.
function isSeparatorLine(line) {
  const stripped = line.trim();
  if (!stripped.startsWith('|')) return false;
  // Remove the pipes and check that all content is dashes/colons/spaces
  const inner = stripped.replace(/^\||\|$/g, '');
  return inner.split('|').every(cell => /^[\s\-:]+$/.test(cell));
}

function parseCells(line) {
  // \| is a pipe in the text, and the row's last pipe is optional.
  return (line.trim().replace(/^\|/, '').match(/(?:\\.|[^|\\]|\\$)*\|?/g) || [])
    .filter((cell, i, all) => cell || i < all.length - 1)
    .map(c => c.replace(/(^|[^\\])\|$/, '$1').trim().replace(/\\\|/g, '|').replace(/\*\*/g, ''));
}

module.exports = { parseTables, hiddenLines };

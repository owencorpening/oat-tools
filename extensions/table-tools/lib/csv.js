'use strict';

// CSV as RFC 4180 describes it: commas, CRLF line ends, and quotes around any
// field that holds a comma, a quote or a line break. Text is UTF-8.

function stringifyCsv(rows) {
  return rows.map(row => {
    // A lone empty field would look like a blank line, so it is quoted.
    if (row.length === 1 && String(row[0] ?? '') === '') return '""\r\n';
    return row.map(field).join(',') + '\r\n';
  }).join('');
}

function field(value) {
  const text = String(value ?? '');
  // Spaces at the ends are quoted too: some programs drop them otherwise.
  return /[",\r\n]|^\s|\s$/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

// Reads any line end, with or without a byte order mark. Blank lines are
// skipped. Throws, with the line number, on a quote that is never closed or
// has text after it.
function parseCsv(text) {
  const src = String(text).replace(/^\uFEFF/, '');
  const rows = [];
  let row = [];
  let i = 0;
  let line = 1;

  while (i < src.length) {
    let value = '';
    let quoted = false;

    if (src[i] === '"') {
      quoted = true;
      const openedAt = line;
      i++;
      for (;;) {
        if (i >= src.length) throw new Error(`the quote opened on line ${openedAt} is never closed`);
        if (src[i] === '"') {
          if (src[i + 1] !== '"') { i++; break; }
          value += '"';
          i += 2;
          continue;
        }
        if (src[i] === '\n') line++;
        value += src[i++];
      }
      if (i < src.length && !/[,\r\n]/.test(src[i])) throw new Error(`text after a closing quote on line ${line}`);
    } else {
      while (i < src.length && !/[,\r\n]/.test(src[i])) value += src[i++];
    }

    row.push(value);
    if (src[i] === ',') {
      i++;
      if (i < src.length) continue;
      row.push(''); // the file ends right after a comma
    }
    if (src[i] === '\r' && src[i + 1] === '\n') i++;
    i++;
    line++;
    if (row.length > 1 || quoted || row[0] !== '') rows.push(row);
    row = [];
  }
  return rows;
}

// { headers, rows } with every row as long as the header. A longer row is
// nearly always a comma that needed quotes, so it is an error, not a cut.
function readTable(text) {
  const [headers, ...rows] = parseCsv(text);
  if (!headers) throw new Error('the file is empty');
  return {
    headers,
    rows: rows.map((row, i) => {
      if (row.length > headers.length) {
        throw new Error(`data row ${i + 1} has ${row.length} fields and the header has ${headers.length}: does a comma need quotes around its field?`);
      }
      return [...row, ...Array(headers.length - row.length).fill('')];
    })
  };
}

module.exports = { parseCsv, stringifyCsv, readTable };

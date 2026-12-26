'use strict';

// The style put on a Google Sheet: it changes how cells look, never what they
// say, and covers the table and nothing beside it. Nothing is sent.

const { test } = require('node:test');
const assert = require('node:assert');
const request = require('../lib/request');

const sent = [];
request.apiRequest = async (...args) => { sent.push(args); };
const { applyOatFormat } = require('../lib/oatFormat');

async function requestsFor(cols, rows) {
  sent.length = 0;
  await applyOatFormat('sheet', 7, cols, rows, 'token');
  assert.strictEqual(sent.length, 1);
  const [url, method, token, body] = sent[0];
  assert.deepStrictEqual([url, method, token], ['https://sheets.googleapis.com/v4/spreadsheets/sheet:batchUpdate', 'POST', 'token']);
  return body.requests;
}

test('only the look is changed, for one column and for twelve', async () => {
  for (const [cols, rows] of [[1, 1], [1, 5], [3, 2], [12, 40]]) {
    const requests = await requestsFor(cols, rows);
    for (const r of requests) {
      const [kind] = Object.keys(r);
      assert.ok(['repeatCell', 'updateBorders', 'updateDimensionProperties', 'updateSheetProperties'].includes(kind), kind);
      if (kind === 'repeatCell') {
        // Without "fields" Google would clear the values too.
        assert.match(r.repeatCell.fields, /^userEnteredFormat[.(]/);
        assert.deepStrictEqual(Object.keys(r.repeatCell.cell), ['userEnteredFormat']);
      }
      const range = r[kind].range || {};
      assert.ok((range.endRowIndex ?? 0) <= rows && (range.endColumnIndex ?? 0) <= cols, `${cols} x ${rows}: ${JSON.stringify(range)}`);
      if ('startRowIndex' in range) assert.ok(range.startRowIndex < range.endRowIndex, 'an empty range is an error at Google');
    }
    const dividers = requests.filter(r => r.updateBorders?.right).map(r => r.updateBorders.range.startColumnIndex);
    assert.deepStrictEqual(dividers, Array.from({ length: cols - 1 }, (_, i) => i), 'between columns only');
    const tinted = requests.filter(r => r.repeatCell?.fields === 'userEnteredFormat.backgroundColor').map(r => r.repeatCell.range.startRowIndex);
    assert.deepStrictEqual(tinted, Array.from({ length: rows - 1 }, (_, i) => i + 1), 'every data row once');
  }
});

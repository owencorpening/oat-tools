'use strict';

// The one place a table's look is defined (oat-standards
// standards/table-style-standard.md), and the PNG rendered from it.

const cp = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { escapeHtml } = require('./pullquoteCard');
const { estimateTableImageWidth } = require('./tableImageWidth');

const SCALE = 2; // image pixels per page pixel
const DEFAULT_SCRIPT = path.join(__dirname, '..', 'scripts', 'screenshot-html.sh');

// The standard: data row 1 is white, row 2 tinted, and the last row is a
// total only when asked. Promote All Tables passes firstRowTinted and
// totalRow, which is how its pictures have always looked.
function renderTableHtml(headers, rows, { totalRow = false, firstRowTinted = false } = {}) {
  const ths = headers.map(h => `<th>${cellHtml(h)}</th>`).join('');
  const trs = rows.map((row, i) => {
    const tinted = (i % 2 === 0) === firstRowTinted;
    const cls = totalRow && i === rows.length - 1 ? 'total' : (tinted ? 'even' : 'odd');
    const tds = headers.map((_, j) => `<td>${cellHtml(row[j] ?? '')}</td>`).join('');
    return `<tr class="${cls}">${tds}</tr>`;
  }).join('');
  return `<!DOCTYPE html>
<html><head><meta charset="UTF-8">
<style>
  body{margin:0;background:transparent;font-family:Arial,sans-serif;}
  .table-frame{display:inline-block;padding:16px;background:#fff;}
  table{border-collapse:collapse;width:max-content;}
  th{background:#005f73;color:#fff;font-size:16px;font-weight:bold;padding:10px 14px;vertical-align:middle;text-align:left;border-right:1px solid #94d2bd;white-space:nowrap;}
  th:last-child{border-right:none;}
  thead tr{border-bottom:2px solid #94d2bd;}
  td{font-size:15px;padding:9px 14px;vertical-align:top;border-right:1px solid #94d2bd;color:#000;word-wrap:break-word;}
  td:last-child{border-right:none;}
  tr.even td{background:#f0f7f8;}
  tr.odd td{background:#fff;}
  tr.total td{font-weight:bold;background:#e8f4f5;border-top:2px solid #94d2bd;}
</style></head>
<body><div class="table-frame"><table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div></body></html>`;
}

function cellHtml(value) {
  return escapeHtml(value).replace(/\r\n|\r|\n/g, '<br>');
}

// Local headless Chrome only: nothing is sent anywhere.
function screenshotTable(html, outPng, { width, scale = SCALE, script = DEFAULT_SCRIPT, puppeteerDir } = {}) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-table-'));
  const input = path.join(tmp, 'table.html');
  fs.writeFileSync(input, html, 'utf8');
  const env = puppeteerDir ? { ...process.env, PUPPETEER_DIR: puppeteerDir } : process.env;
  return new Promise((resolve, reject) => {
    cp.execFile('bash', [script, input, outPng, String(width || 700), '.table-frame', String(scale)], { env }, (err, stdout, stderr) => {
      fs.rmSync(tmp, { recursive: true, force: true });
      if (err) reject(new Error(`could not render the table: ${(stderr || err.message).trim()}`));
      else resolve(stdout);
    });
  });
}

// ── The stamp ────────────────────────────────────────────────────────────────
// Each PNG carries a hash of the page it was rendered from, as a PNG text
// chunk. The same data and look give the same hash, so a picture is only
// rendered again when it would really differ, not because Chrome was updated.

const STAMP_KEY = 'oat-table';

function stampFor(html) {
  return crypto.createHash('sha256').update(`${SCALE}\n${html}`).digest('hex');
}

function crc32(buffer) {
  let crc = ~0;
  for (const byte of buffer) {
    crc ^= byte;
    for (let k = 0; k < 8; k++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
  }
  return ~crc >>> 0;
}

function addStamp(png, stamp) {
  const body = Buffer.from(`tEXt${STAMP_KEY}\0${stamp}`, 'latin1');
  const chunk = Buffer.alloc(body.length + 8);
  chunk.writeUInt32BE(body.length - 4, 0);
  body.copy(chunk, 4);
  chunk.writeUInt32BE(crc32(body), body.length + 4);
  const end = png.length - 12; // IEND is always the last 12 bytes
  if (png.toString('latin1', end + 4, end + 8) !== 'IEND') throw new Error('the rendered file is not a complete PNG');
  return Buffer.concat([png.subarray(0, end), chunk, png.subarray(end)]);
}

function readStamp(png) {
  let at = 8;
  while (at + 12 <= png.length) {
    const length = png.readUInt32BE(at);
    const data = png.toString('latin1', at + 8, at + 8 + length);
    if (png.toString('latin1', at + 4, at + 8) === 'tEXt' && data.startsWith(`${STAMP_KEY}\0`)) {
      return data.slice(STAMP_KEY.length + 1);
    }
    at += length + 12;
  }
  return null;
}

// The <img width> that shows a 2x PNG at its real size.
function displayWidth(png) {
  return Math.ceil(png.readUInt32BE(16) / SCALE);
}

// Makes outPng show this table. { width, rendered }: rendered is false when
// the file there already did.
async function ensureTableImage({ headers, rows, totalRow = false, outPng, screenshot = screenshotTable, screenshotOptions = {} }) {
  const html = renderTableHtml(headers, rows, { totalRow });
  const stamp = stampFor(html);
  if (fs.existsSync(outPng)) {
    const png = fs.readFileSync(outPng);
    if (readStamp(png) === stamp) return { width: displayWidth(png), rendered: false };
  }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-table-png-'));
  try {
    const raw = path.join(tmp, 'table.png');
    await screenshot(html, raw, { ...screenshotOptions, width: estimateTableImageWidth(headers, rows) });
    const png = addStamp(fs.readFileSync(raw), stamp);
    fs.mkdirSync(path.dirname(outPng), { recursive: true });
    fs.writeFileSync(outPng, png);
    return { width: displayWidth(png), rendered: true };
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

module.exports = { renderTableHtml, screenshotTable, ensureTableImage, readStamp, addStamp, displayWidth, SCALE };

#!/usr/bin/env node
'use strict';

// Renders the CSVs in oat-content's tables-manifest.md to a temporary folder
// and compares them with the PNGs in oat-assets, which it only reads.
//
//   npm run tables:compare -- [--content ~/dev/oat-content] [--assets ~/dev/oat-assets]
//
// Every new picture differs from an old one: 2x, row 1 white, no total row. So
// each CSV is also rendered with the old look at the old scale. If that
// matches the old PNG pixel for pixel, only the look has changed.
// Needs ImageMagick (compare, montage). Side-by-side pictures are for a person to check.

const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { parseArgs } = require('util');
const { parseTables } = require('../lib/parseTables');
const { readTable } = require('../lib/csv');
const { renderTableHtml, screenshotTable, displayWidth } = require('../lib/tableImage');
const { estimateTableImageWidth } = require('../lib/tableImageWidth');

function manifestCsvs(markdown) {
  const found = [];
  for (const { headers, rows } of parseTables(markdown)) {
    const column = headers.findIndex(h => h.startsWith('CSV path'));
    if (column < 0) continue;
    for (const row of rows) found.push(...[...row[column].matchAll(/`([^`]+\.csv)`/g)].map(m => m[1]));
  }
  return found;
}

// name.png and name-preview.png, and dated remakes such as name-25yr.png; not phone versions.
function pngsFor(name, files) {
  return files.filter(file => {
    const base = path.basename(file, '.png');
    return base === name || (base.startsWith(`${name}-`) && !base.endsWith('-phone'));
  });
}

function pngSize(file) {
  const png = fs.readFileSync(file);
  return { width: png.readUInt32BE(16), height: png.readUInt32BE(20), displayWidth: displayWidth(png) };
}

// Pixels that differ, or null if the sizes do. A 2% tolerance hides rounding, not text.
function differentPixels(a, b) {
  const [x, y] = [pngSize(a), pngSize(b)];
  if (x.width !== y.width || x.height !== y.height) return null;
  const run = cp.spawnSync('compare', ['-metric', 'AE', '-fuzz', '2%', a, b, 'null:'], { encoding: 'utf8' });
  if (run.error || run.status > 1) throw new Error(`ImageMagick compare failed: ${run.error ? run.error.message : run.stderr}`);
  return Number.parseFloat(run.stderr);
}

async function main() {
  const { values } = parseArgs({ options: { content: { type: 'string' }, assets: { type: 'string' } } });
  const content = path.resolve(values.content || path.join(os.homedir(), 'dev', 'oat-content'));
  const assets = path.resolve(values.assets || path.join(os.homedir(), 'dev', 'oat-assets'));
  const pngs = fs.readdirSync(assets, { recursive: true }).filter(f => f.endsWith('.png') && !f.startsWith('.git'));
  const out = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-tables-compare-'));
  let failed = 0;

  for (const csv of manifestCsvs(fs.readFileSync(path.join(content, 'tables-manifest.md'), 'utf8'))) {
    const name = path.basename(csv, '.csv');
    const label = csv.startsWith('tables-unreferenced/') ? `${name}-unreferenced` : name;
    try {
      const { headers, rows } = readTable(fs.readFileSync(path.join(content, csv), 'utf8'));
      const width = estimateTableImageWidth(headers, rows);
      const fresh = path.join(out, `${label}.png`);
      await screenshotTable(renderTableHtml(headers, rows), fresh, { width });
      const oldLook = renderTableHtml(headers, rows, { totalRow: true, firstRowTinted: true });
      const olds = {};
      for (const scale of [1, 2]) {
        olds[scale] = path.join(out, `${label}-old-look-${scale}x.png`);
        await screenshotTable(oldLook, olds[scale], { width, scale });
      }

      const matches = pngsFor(name, pngs);
      if (!matches.length) console.log(`${csv}\n  no PNG found`);
      else console.log(csv);
      matches.forEach((png, i) => {
        const old = path.join(assets, png);
        const size = pngSize(old);
        const same = [1, 2].map(scale => [scale, differentPixels(old, olds[scale])]).find(([, count]) => count !== null);
        const side = path.join(out, `${label}-side-by-side${i ? i + 1 : ''}.png`);
        cp.execFileSync('montage', ['-label', 'old: %f', old, '-label', 'new: %f', fresh, '-tile', '1x', '-geometry', '1600x>+8+8', '-background', '#999', side]);
        console.log(`  ${png}  ${size.width}x${size.height}`);
        console.log(`    old look from this CSV: ${same ? `${same[1]} pixels differ at ${same[0]}x` : 'another size'}; new picture ${pngSize(fresh).width}x${pngSize(fresh).height}`);
      });
    } catch (err) {
      failed++;
      console.log(`${csv}\n  failed: ${err.message}`);
    }
  }
  console.log(`\nPictures: ${out}`);
  if (failed) process.exitCode = 1;
}

if (require.main === module) main().catch(err => { console.error(err.message); process.exitCode = 1; });

module.exports = { manifestCsvs, pngsFor };

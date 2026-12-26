#!/bin/bash
# Usage: screenshot-html.sh <input.html> <output.png> [width] [selector] [scale]
#
# scale is image pixels per page pixel. The default, 2, keeps cards and tables
# sharp on phones and high-density screens. The width and height printed at the
# end are in page pixels whatever the scale, so an <img width> taken from them
# shows the image at the same size.
INPUT=$1
OUTPUT=$2
WIDTH=${3:-700}
SELECTOR=${4:-.table-frame}
SCALE=${5:-2}

# Refuses, with a message and no picture, when text runs past the edge of the
# card or table, or when the picture would be too big for other programs to open.
PUPPETEER_DIR=${PUPPETEER_DIR:-"$HOME/dev/oat-tools/extensions/table-tools"}

node - "$INPUT" "$OUTPUT" "$WIDTH" "$PUPPETEER_DIR" "$SELECTOR" "$SCALE" <<'NODE'
const input = process.argv[2];
const output = process.argv[3];
const initialWidth = Number(process.argv[4]) || 700;
const puppeteerDir = process.argv[5];
const selector = process.argv[6] || '.table-frame';
const scale = Number(process.argv[7]);
if (!(scale >= 1 && scale <= 4)) {
  console.error(`scale must be a number from 1 to 4, not "${process.argv[7]}"`);
  process.exit(1);
}
const puppeteer = require(`${puppeteerDir}/node_modules/puppeteer`);
const path = require('path');

(async () => {
  const browser = await puppeteer.launch({ args: ['--no-sandbox'] });
  const page = await browser.newPage();
  await page.setViewport({ width: Math.max(initialWidth, 320), height: 800, deviceScaleFactor: scale });
  await page.goto('file://' + path.resolve(input), { waitUntil: 'networkidle2', timeout: 30000 });

  const handle = await page.$(selector);
  if (!handle) throw new Error(`Selector "${selector}" not found in rendered HTML`);

  const box = await handle.boundingBox();
  if (!box) throw new Error(`Unable to measure rendered element for "${selector}"`);

  const width = Math.ceil(box.width);
  const height = Math.ceil(box.height);
  await page.setViewport({ width: Math.max(width, 320), height: Math.max(height, 200), deviceScaleFactor: scale });
  const resizedHandle = await page.$(selector);

  // libpng, which most programs read PNGs with, stops a little above this.
  const MAX_PIXELS = 30000;
  if (Math.max(width, height) * scale > MAX_PIXELS) {
    throw new Error(`the picture would be ${width * scale} x ${height * scale} pixels, and ${MAX_PIXELS} is the most: shorten the longest cell, put line breaks in it, or split the table`);
  }
  const cutOff = await resizedHandle.evaluate(element => {
    const box = element.getBoundingClientRect();
    const texts = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    while (texts.nextNode()) {
      const range = document.createRange();
      range.selectNodeContents(texts.currentNode);
      for (const r of range.getClientRects()) {
        if (r.width && (r.left < box.left - 2 || r.right > box.right + 2 || r.top < box.top - 2 || r.bottom > box.bottom + 2)) {
          return texts.currentNode.textContent.trim().slice(0, 80);
        }
      }
    }
    return null;
  });
  if (cutOff) throw new Error(`text would be cut off: "${cutOff}"`);
  await resizedHandle.screenshot({ path: output });
  await browser.close();

  console.log(JSON.stringify({ width, height }));
})().catch(e => { console.error(e.message); process.exit(1); });
NODE

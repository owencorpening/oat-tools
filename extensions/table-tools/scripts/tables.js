#!/usr/bin/env node
'use strict';

// The same two commands as in VS Code, for a terminal.

const os = require('os');
const path = require('path');
const { parseArgs } = require('util');
const { extractTables, renderTables, publishAssets } = require('../lib/articleTables');

const USAGE = `Usage:
  npm run tables:extract -- <article.md> --part <09 | article-slug> [--force]
      Writes each markdown table to tables/<name>.csv beside the article. The
      article is not changed. A CSV that holds something else is left alone
      unless --force.

  npm run tables:render -- <article.md> [--series <water-series>] [--assets <dir>] [--push]
      Renders the CSVs to PNG in the assets repo (default ~/dev/oat-assets), under
      generated/<series>/, and puts each figure in the article. --series is needed
      the first time. --push also commits those files there and pushes them.`;

async function main() {
  const [command, ...rest] = process.argv.slice(2);
  const { values, positionals } = parseArgs({
    args: rest, allowPositionals: true,
    options: {
      part: { type: 'string' }, force: { type: 'boolean' }, series: { type: 'string' },
      assets: { type: 'string' }, push: { type: 'boolean' }
    }
  });
  if (!['extract', 'render'].includes(command) || positionals.length !== 1) throw new Error(USAGE);
  const article = path.resolve(positionals[0]);

  if (command === 'extract') {
    const results = extractTables(article, values);
    for (const r of results) console.log(`${r.status.padEnd(9)} line ${r.line}  ${r.csv}`);
    if (!results.length) console.log('No markdown tables found.');
    if (results.some(r => r.status === 'conflict')) {
      console.error('A conflict means the CSV holds something else. --force replaces it with the table in the article.');
      process.exitCode = 1;
    }
    return;
  }

  const assetsDir = path.resolve(values.assets || path.join(os.homedir(), 'dev', 'oat-assets'));
  const { files, tables } = await renderTables(article, { series: values.series, assetsDir });
  for (const t of tables) console.log(`${t.status.padEnd(9)} line ${t.line}  ${t.csv || ''}${t.message ? `  ${t.message}` : ''}`);
  if (!tables.length) console.log('No tables found.');
  if (tables.some(t => t.status === 'failed')) process.exitCode = 1;
  if (values.push) {
    const committed = await publishAssets(assetsDir, files, `Tables for ${path.basename(article, '.md')}`);
    console.log(committed ? 'Committed and pushed.' : 'Nothing new to commit.');
  } else if (tables.some(t => t.status === 'rendered')) {
    console.log(`The pictures are in ${assetsDir}. Their addresses work once they are committed and pushed there (--push does both).`);
  }
}

main().catch(err => { console.error(err.message); process.exitCode = 1; });

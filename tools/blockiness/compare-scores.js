#!/usr/bin/env node
'use strict';
/**
 * Scores the same articles with an older blockiness-report.js and the present
 * one, and prints a Markdown table: what the script changes did, apart from
 * edits to the articles.
 *
 *   node tools/blockiness/compare-scores.js <old-commit> <list.txt> <content-repo>
 *
 * <list.txt> has one article path per line, relative to <content-repo>.
 * The old script is read from this repo's git history. Nothing is written
 * except a temporary folder, removed at the end.
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const report = require('./blockiness-report');

const BLOCKINESS_LINE = 300;
const IMAGE_GAP_LINE = 800;

// Equal scores share a rank: 1, 2, 2, 4.
function ranks(scores) {
  return scores.map((s) => 1 + scores.filter((o) => o > s).length);
}

function compare(files, read, oldScore) {
  const rows = files.map((file) => {
    const md = read(file);
    const now = report.scoreFile(md, file, '>>');
    return {
      file,
      old: oldScore(md, file).blockinessScore,
      new: now.blockinessScore,
      run: now.longestUnbrokenStretch.words,
      gap: report.imageGapsForFile(md, file).longestImageFreeRun,
    };
  });
  const oldRanks = ranks(rows.map((r) => r.old));
  const newRanks = ranks(rows.map((r) => r.new));
  rows.forEach((r, i) => { r.oldRank = oldRanks[i]; r.newRank = newRanks[i]; });
  return rows.sort((a, b) => a.newRank - b.newRank || a.oldRank - b.oldRank);
}

function table(rows) {
  const mark = (n, line) => `${n} ${n > line ? '**FAIL**' : 'pass'}`;
  return [
    '| New rank | Old rank | New score | Old score | Longest prose run (300) | Longest image gap (800) | Article |',
    '|---:|---:|---:|---:|---:|---:|---|',
    ...rows.map((r) => `| ${r.newRank} | ${r.oldRank} | ${r.new} | ${r.old} | ${mark(r.run, BLOCKINESS_LINE)} | ${mark(r.gap, IMAGE_GAP_LINE)} | \`${r.file}\` |`),
  ].join('\n');
}

function loadOldScript(commit, dir) {
  for (const f of ['blockiness-report.js', 'classifyLists.js']) {
    let text = 'module.exports = {};'; // classifyLists.js is newer than the first version
    try {
      text = execFileSync('git', ['show', `${commit}:tools/blockiness/${f}`], { cwd: __dirname, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
    } catch (err) {
      if (f === 'blockiness-report.js') throw err;
    }
    fs.writeFileSync(path.join(dir, f), text);
  }
  return require(path.join(dir, 'blockiness-report.js'));
}

function main([commit, list, repo]) {
  if (!repo) {
    console.error('Usage: node tools/blockiness/compare-scores.js <old-commit> <list.txt> <content-repo>');
    process.exit(1);
  }
  const files = fs.readFileSync(list, 'utf8').split('\n').filter(Boolean);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'blockiness-'));
  try {
    const old = loadOldScript(commit, dir);
    console.log(table(compare(files, (f) => fs.readFileSync(path.join(repo, f), 'utf8'), (md, f) => old.scoreFile(md, f, '>>'))));
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

if (require.main === module) main(process.argv.slice(2));

module.exports = { ranks, compare, table };

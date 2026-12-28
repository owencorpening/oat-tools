'use strict';

// The lastmod date of each page in sitemap.xml: the day its content
// (pageContent.js) last changed on the live site. It comes from the history of
// oat-web, the published files, so there is no date to keep up by hand.

const { execFileSync } = require('child_process');
const { pageContent } = require('./pageContent');

function git(repoDir, args) {
  return execFileSync('git', ['-C', repoDir, ...args], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'] });
}

const utcDay = (ms) => new Date(ms).toISOString().slice(0, 10);

// previousDir: a checkout of oat-web with its full history, before this build
// is pushed to it. Returns (file, html) => 'YYYY-MM-DD' for a page file such as
// 'about/index.html' and the HTML this build gives it.
function lastmodFrom(previousDir, now = Date.now()) {
  if (git(previousDir, ['rev-parse', '--is-shallow-repository']).trim() !== 'false') {
    throw new Error(`${previousDir} has only part of oat-web's history, so page dates would be wrong; check it out with fetch-depth: 0`);
  }
  return (file, html) => {
    const want = pageContent(html);
    const versions = git(previousDir, ['log', '--format=%H %ct', '--', file]).trim().split('\n').filter(Boolean);
    let changed = now; // not on the site yet, or different from what is there
    for (const line of versions) {
      const [commit, seconds] = line.split(' ');
      let old;
      try { old = git(previousDir, ['show', `${commit}:${file}`]); } catch (e) { break; } // the commit that removed the page
      if (pageContent(old) !== want) break;
      changed = Number(seconds) * 1000;
    }
    return utcDay(changed);
  };
}

module.exports = { lastmodFrom };

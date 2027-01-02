#!/usr/bin/env node
'use strict';

// Says what the publish gate would do with a tag, before the tag is made.
//
//   node tools/site/check-tag.js <article.md> <tag> [<article.md> <tag> ...]
//       [--commit HEAD] [--main origin/main]
//
// The article's own repo is used, and the commit that would be tagged, not the
// file on disk. Articles that link to each other are checked together, in one
// call. It runs the gate the site build runs (lib/gate.js) on the tags there
// are plus these. It makes no tag, fetches nothing and pushes nothing: run
// `git fetch --tags` in the article's repo first, so main and the tags are
// today's.
//
// Exit status: 0 the article would be published, 1 it wouldn't, 2 wrong use.

const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const { selectPublished, GateError } = require('./lib/gate');
const { sourcesProblem } = require('./lib/sopChecks');

const USAGE = 'usage: check-tag.js <article.md> <tag> [<article.md> <tag> ...] [--commit HEAD] [--main origin/main]';

class UsageError extends Error {}

function parseArgs(argv) {
  const options = { commit: 'HEAD', main: 'origin/main' };
  const words = [];
  for (let i = 0; i < argv.length; i += 1) {
    if (!argv[i].startsWith('--')) {
      words.push(argv[i]);
      continue;
    }
    const key = argv[i].slice(2);
    if (!Object.hasOwn(options, key) || argv[i + 1] === undefined) throw new UsageError(USAGE);
    options[key] = argv[i += 1];
  }
  if (!words.length || words.length % 2) throw new UsageError(USAGE);
  const pairs = [];
  for (let i = 0; i < words.length; i += 2) pairs.push({ file: words[i], tag: words[i + 1] });
  return { ...options, pairs };
}

function git(dir, args) {
  return execFileSync('git', ['-C', dir, ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
}

function tryGit(dir, args) {
  try {
    return git(dir, args);
  } catch (err) {
    return null;
  }
}

// Returns { commit, articles, problems, notes }. No problems: the gate takes
// every one of the tags.
function checkTags({ pairs, commit: ref, main }) {
  const wanted = pairs.map(({ file, tag }) => {
    if (!fs.existsSync(file)) throw new UsageError(`no such file: ${file}`);
    const real = fs.realpathSync(file);
    const repo = tryGit(path.dirname(real), ['rev-parse', '--show-toplevel']);
    if (!repo) throw new UsageError(`not in a git repo: ${file}`);
    return { tag, repo, path: path.relative(repo, real).split(path.sep).join('/') };
  });
  const repo = wanted[0].repo;
  if (wanted.some((w) => w.repo !== repo)) throw new UsageError('the articles are in different repos');
  const commit = tryGit(repo, ['rev-parse', '--verify', '--quiet', `${ref}^{commit}`]);
  if (!commit) throw new UsageError(`no such commit: ${ref}`);

  const problems = [];
  const notes = [];
  for (const w of wanted) {
    if (tryGit(repo, ['rev-parse', '--verify', '--quiet', `refs/tags/${w.tag}`])) {
      problems.push(`tag ${w.tag}: already exists; for a second one that day, end it in .1, .2 and so on`);
    }
    if (tryGit(repo, ['diff', '--quiet', commit, '--', w.path]) === null) {
      notes.push(`${w.path} on disk differs from the commit; the tag takes the commit's text`);
    }
  }
  if (problems.length) return { commit, articles: [], problems, notes };

  let articles = [];
  try {
    const proposedTags = new Map(wanted.map((w) => [w.tag, commit]));
    articles = selectPublished(repo, { mainRef: main, proposedTags });
  } catch (err) {
    if (!(err instanceof GateError)) throw err;
    return { commit, articles, problems: err.problems, notes };
  }
  // The gate can also pass while it leaves a tag out, or takes another file.
  const built = [];
  for (const w of wanted) {
    const article = articles.find((a) => a.tag === w.tag);
    if (!article) {
      problems.push(`tag ${w.tag}: the gate would ignore it: there is a newer tag for this article, or on ${main} the article is in another series or isn't "text_status: published"`);
    } else if (article.sourcePath !== w.path) {
      problems.push(`tag ${w.tag}: is for ${article.sourcePath}, not ${w.path}`);
    } else {
      built.push(article);
      const warning = sourcesProblem(article);
      if (warning) notes.push(warning);
    }
  }
  return { commit, articles: built, problems, notes };
}

function main() {
  let result;
  try {
    result = checkTags(parseArgs(process.argv.slice(2)));
  } catch (err) {
    console.error(err.message);
    process.exit(err instanceof UsageError ? 2 : 1);
  }
  for (const n of result.notes) console.log(`Note: ${n}`);
  if (result.problems.length) {
    console.error(`Don't tag ${result.commit.slice(0, 7)} yet. The site build would stop, or leave the article out:\n- ${result.problems.join('\n- ')}`);
    process.exit(1);
  }
  for (const a of result.articles) {
    console.log(`The gate takes ${a.tag} on ${a.commit.slice(0, 7)}: "${a.title}", published ${a.published}, ${a.series}/${a.slug}`);
  }
}

if (require.main === module) main();

module.exports = { checkTags };

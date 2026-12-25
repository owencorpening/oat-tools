#!/usr/bin/env node
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { fileURLToPath } = require('url');

function usage() {
  console.log(`Usage:
  node tools/carousels/export-carousel.js <carousel.md> [options]

Options:
  --output <pdf>           Output PDF path. Defaults to <carousel>.pdf.
  --theme <css>            Marp theme CSS, used whatever theme the deck names.
                           Without it the deck's own "theme:" picks one of the
                           OAT themes (oat, applied-thinking), or oat if it
                           names none.
  --marp <command>         Marp executable. Defaults to MARP_BIN or marp.
  --allow-local-files      Let Marp read pictures on this computer. Needed for a
                           deck that uses any.
  --dry-run                Print the Marp command without running it.
  -h, --help               Show this help.

Environment:
  OAT_STANDARDS_PATH       Standards repo path. Defaults to ~/dev/oat-standards.
  MARP_BIN                 Marp executable override.`);
}

function expandHome(value) {
  if (!value) return value;
  if (value === '~') return os.homedir();
  if (value.startsWith('~/')) return path.join(os.homedir(), value.slice(2));
  return value;
}

function parseArgs(argv) {
  const args = {
    input: null,
    output: null,
    theme: null,
    marp: process.env.MARP_BIN || 'marp',
    allowLocalFiles: false,
    dryRun: false
  };

  // An option with its value left off would quietly use the default instead.
  const valueOf = (i) => {
    if (argv[i + 1] === undefined || argv[i + 1].startsWith('--')) throw new Error(`${argv[i]} needs a value`);
    return argv[i + 1];
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    switch (arg) {
      case '-h':
      case '--help':
        args.help = true;
        break;
      case '--output':
        args.output = valueOf(i++);
        break;
      case '--theme':
        args.theme = valueOf(i++);
        break;
      case '--marp':
        args.marp = valueOf(i++);
        break;
      case '--allow-local-files':
        args.allowLocalFiles = true;
        break;
      case '--dry-run':
        args.dryRun = true;
        break;
      default:
        if (arg.startsWith('--')) {
          throw new Error(`Unknown option: ${arg}`);
        }
        if (args.input) {
          throw new Error(`Unexpected extra argument: ${arg}`);
        }
        args.input = arg;
    }
  }

  return args;
}

// The folders in oat-standards that hold Marp themes, those that are there.
function themeFolders() {
  const standards = path.resolve(expandHome(process.env.OAT_STANDARDS_PATH || '~/dev/oat-standards'));
  const folders = [path.join(standards, 'templates', 'oat-graphics'), path.join(standards, 'standards'), standards];
  const found = folders.filter(folder => themesIn(folder).length > 0);
  if (!found.length) throw new Error(`theme not found: no Marp theme in ${folders.join(', ')}`);
  return found;
}

/** The names of the themes in a folder's CSS files. */
function themesIn(folder) {
  if (!fs.existsSync(folder)) return [];
  return fs.readdirSync(folder)
    .filter(name => name.endsWith('.css'))
    .flatMap(name => /@theme\s+([\w-]+)/.exec(fs.readFileSync(path.join(folder, name), 'utf8'))?.[1] ?? []);
}

const MARP_THEMES = ['default', 'gaia', 'uncover'];

/** Marp's theme options: the CSS given, or the OAT themes for the deck to pick from by name. */
function themeArgs(deck, theme) {
  if (theme) {
    const file = path.resolve(expandHome(theme));
    if (!fs.existsSync(file)) throw new Error(`theme not found: ${file}`);
    return ['--theme', file];
  }
  const folders = themeFolders();
  const known = [...folders.flatMap(themesIn), ...MARP_THEMES];
  const front = /^---\r?\n([\s\S]*?)\r?\n---/.exec(deck)?.[1] ?? '';
  const named = /^theme:\s*["']?([\w-]+)/m.exec(front)?.[1];
  // Marp would export with its plain default theme and say nothing.
  if (!known.includes(named ?? 'oat')) throw new Error(`theme not found: the deck uses "${named ?? 'oat'}". Known themes: ${known.join(', ')}`);
  return ['--theme-set', ...folders, ...(named ? [] : ['--theme', 'oat'])];
}

/** The pictures a deck takes from this computer: { src, file }. */
function localPictures(deck, folder) {
  const text = deck.replace(/^(`{3,}|~{3,})[\s\S]*?^\1.*$/gm, '').replace(/<!--[\s\S]*?-->/g, '').replace(/`[^`\n]*`/g, '');
  const sources = [
    ...[...text.matchAll(/!\[[^\]]*\]\(\s*(?:<([^>\n]+)>|((?:[^()\s]|\([^()\s]*\))+))/g)].map(m => m[1] ?? m[2]),
    ...[...text.matchAll(/<img\b[^>]*?\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)')/gi)].map(m => m[1] ?? m[2])
  ];
  return [...new Set(sources)]
    .filter(src => src && !/^(?!file:)[a-z][a-z0-9+.-]+:|^\/\//i.test(src))
    .map(src => {
      if (/^file:/i.test(src)) return { src, file: fileURLToPath(src) };
      const plain = src.replace(/[?#].*$/, '');
      let decoded = plain;
      try { decoded = decodeURIComponent(plain); } catch { /* a "%" that is part of the name */ }
      return { src, file: [decoded, plain].map(p => path.resolve(folder, p)).find(p => fs.existsSync(p)) ?? path.resolve(folder, decoded) };
    });
}

function defaultOutputPath(input) {
  const parsed = path.parse(input);
  return path.join(parsed.dir, `${parsed.name}.pdf`);
}

function quoteForDisplay(value) {
  if (/^[A-Za-z0-9_./:=+-]+$/.test(value)) return value;
  return `'${value.replace(/'/g, `'\\''`)}'`;
}

function main() {
  let args;
  try {
    args = parseArgs(process.argv.slice(2));
  } catch (err) {
    console.error(`OAT carousel export: ${err.message}`);
    usage();
    process.exit(2);
  }

  if (args.help) {
    usage();
    return;
  }

  if (!args.input) {
    usage();
    process.exit(2);
  }

  const input = path.resolve(expandHome(args.input));
  const output = path.resolve(expandHome(args.output || defaultOutputPath(input)));
  const fail = (message, code = 1) => {
    console.error(`OAT carousel export: ${message}`);
    process.exit(code);
  };

  if (!fs.existsSync(input)) fail(`input not found: ${input}`);
  const deck = fs.readFileSync(input, 'utf8');

  let theme;
  try {
    theme = themeArgs(deck, args.theme);
  } catch (err) {
    fail(err.message);
  }

  // Marp exports without a picture it can't read, and calls that a success.
  const pictures = localPictures(deck, path.dirname(input));
  const missing = pictures.filter(p => !fs.existsSync(p.file));
  if (missing.length) fail(`picture not found: ${missing.map(p => p.file).join(', ')}`);
  if (pictures.length && !args.allowLocalFiles) {
    fail(`the deck uses pictures on this computer (${pictures.map(p => p.src).join(', ')}), which Marp leaves out. Add --allow-local-files.`);
  }

  // --no-stdin: Marp waits for typed input when it isn't run from a terminal.
  const marpArgs = (to) => [
    input,
    '--no-stdin',
    ...theme,
    ...(args.allowLocalFiles ? ['--allow-local-files'] : []),
    '--output',
    to
  ];

  if (args.dryRun) {
    console.log([args.marp, ...marpArgs(output)].map(quoteForDisplay).join(' '));
    return;
  }

  // Written beside the PDF and moved into place when it's whole, so a failed
  // export never leaves half a PDF, and never touches the one from last time.
  const { dir, name, ext } = path.parse(output);
  const partial = path.join(dir, `.${name}.partial-${process.pid}${ext}`);
  const stopped = (why) => {
    fs.rmSync(partial, { force: true });
    const old = fs.existsSync(output) ? ` ${output} is still the one from ${fs.statSync(output).mtime.toLocaleString()}.` : '';
    return `${why}. No PDF was made.${old}`;
  };
  process.on('SIGINT', () => {}); // Ctrl+C stops Marp; stay to clear up after it

  fs.mkdirSync(dir, { recursive: true });
  const result = spawnSync(args.marp, marpArgs(partial), { stdio: 'inherit' });
  if (result.error) {
    const hint = result.error.code === 'ENOENT' ? '. Install it with: npm install -g @marp-team/marp-cli' : '';
    fail(stopped(`failed to run ${args.marp}: ${result.error.message}${hint}`));
  }
  if (result.signal) fail(stopped(`${args.marp} was stopped (${result.signal})`));
  if (result.status !== 0) fail(stopped(`${args.marp} failed with exit code ${result.status}`), result.status);
  if (!fs.existsSync(partial) || fs.statSync(partial).size === 0) fail(stopped(`${args.marp} finished but wrote nothing`));
  fs.renameSync(partial, output);
  console.log(`Exported ${output}`);
}

main();

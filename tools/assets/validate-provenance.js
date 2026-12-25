#!/usr/bin/env node
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');

const IMAGE_EXTS = new Set([
  '.apng', '.avif', '.gif', '.jpeg', '.jpg', '.png', '.svg', '.webp'
]);

const REQUIRED_PROVENANCE = ['url.txt', 'license.txt', 'photographer.txt'];

function usage() {
  console.log(`Usage:
  node tools/assets/validate-provenance.js [asset-root] [options]

Options:
  --section <path>         Limit scan to a section under the asset root.
  --json                   Print JSON report.
  --quiet                  Only print summary.
  -h, --help               Show this help.

Environment:
  OAT_ASSET_REPO_PATH      Asset repo root. Defaults to ~/dev/oat-assets.`);
}

function expandHome(value) {
  if (!value) return value;
  if (value === '~') return os.homedir();
  if (value.startsWith('~/')) return path.join(os.homedir(), value.slice(2));
  return value;
}

function parseArgs(argv) {
  const args = {
    root: process.env.OAT_ASSET_REPO_PATH || path.join(os.homedir(), 'dev', 'oat-assets'),
    section: null,
    json: false,
    quiet: false
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    switch (arg) {
      case '-h':
      case '--help':
        args.help = true;
        break;
      case '--section':
        args.section = argv[++i];
        // Without this, a forgotten folder name would check everything instead.
        if (!args.section || args.section.startsWith('--')) throw new Error('--section needs a folder');
        break;
      case '--json':
        args.json = true;
        break;
      case '--quiet':
        args.quiet = true;
        break;
      default:
        if (arg.startsWith('--')) {
          throw new Error(`Unknown option: ${arg}`);
        }
        if (args.rootFromArg) {
          throw new Error(`Unexpected extra argument: ${arg}`);
        }
        args.root = arg;
        args.rootFromArg = true;
    }
  }

  return args;
}

function isImageFile(fileName) {
  return IMAGE_EXTS.has(path.extname(fileName).toLowerCase());
}

function isIgnoredDir(name) {
  return name === '.git' || name === 'node_modules' || name === '__pycache__';
}

// A file with nothing in it says no more about a picture than a missing one.
function isEmpty(file) {
  return fs.readFileSync(file, 'utf8').trim() === '';
}

function scan(root) {
  const assetDirs = [];

  function visit(dir) {
    const entries = fs.readdirSync(dir, { withFileTypes: true });
    if (entries.length === 0) return;

    const imageFiles = entries
      .filter(entry => entry.isFile() && isImageFile(entry.name))
      .map(entry => entry.name);

    if (imageFiles.length > 0) {
      const present = new Set(
        entries
          .filter(entry => entry.isFile())
          .map(entry => entry.name)
      );
      const missing = REQUIRED_PROVENANCE.filter(file => !present.has(file));
      assetDirs.push({
        path: dir,
        relPath: path.relative(root, dir) || '.',
        imageFiles,
        missing,
        empty: REQUIRED_PROVENANCE.filter(file => present.has(file) && isEmpty(path.join(dir, file)))
      });
    }

    for (const entry of entries) {
      if (!entry.isDirectory() || isIgnoredDir(entry.name)) continue;
      visit(path.join(dir, entry.name));
    }
  }

  visit(root);
  return assetDirs;
}

function isFailing(record) {
  return record.missing.length > 0 || record.empty.length > 0;
}

function printTextReport(root, records, quiet) {
  const checked = records.length;
  const failing = records.filter(isFailing);

  if (!quiet) {
    for (const record of records) {
      if (!isFailing(record)) continue;
      console.log(`${record.relPath}`);
      console.log(`  images: ${record.imageFiles.join(', ')}`);
      if (record.missing.length) console.log(`  missing: ${record.missing.join(', ')}`);
      if (record.empty.length) console.log(`  empty: ${record.empty.join(', ')}`);
    }
  }

  console.log(
    `Checked ${checked} asset folder${checked === 1 ? '' : 's'} under ${root}. ` +
    `${failing.length} missing provenance.`
  );
}

function main() {
  let args;
  try {
    args = parseArgs(process.argv.slice(2));
  } catch (err) {
    console.error(`OAT asset provenance: ${err.message}`);
    usage();
    process.exit(2);
  }

  if (args.help) {
    usage();
    return;
  }

  const assetRoot = path.resolve(expandHome(args.root));
  const scanRoot = path.resolve(assetRoot, expandHome(args.section || ''));

  if (!fs.existsSync(scanRoot)) {
    console.error(`OAT asset provenance: path not found: ${scanRoot}`);
    process.exit(1);
  }

  if (!fs.statSync(scanRoot).isDirectory()) {
    console.error(`OAT asset provenance: not a folder: ${scanRoot}`);
    process.exit(1);
  }

  let records;
  try {
    records = scan(scanRoot);
  } catch (err) {
    // A folder that can't be read must not count as a clean one.
    console.error(`OAT asset provenance: ${err.message}`);
    process.exit(1);
  }
  const failing = records.filter(isFailing);
  const report = {
    assetRoot,
    scanRoot,
    checkedAssetFolders: records.length,
    failingAssetFolders: failing.length,
    failures: failing
  };

  if (args.json) {
    console.log(JSON.stringify(report, null, 2));
  } else {
    printTextReport(scanRoot, records, args.quiet);
  }

  process.exit(failing.length > 0 ? 1 : 0);
}

main();

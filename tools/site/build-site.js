#!/usr/bin/env node
'use strict';

// Builds the OAT public site from oat-content.
//
//   node tools/site/build-site.js --content <path to oat-content> --out <empty dir>
//       [--base-url https://owensappliedthinking.com/] [--main main]
//       [--goatcounter <code>] [--previous <oat-web checkout, full history>]
//
// Runs inside the private oat-content repo's CI. Only the --out directory is
// ever pushed to the public site repo. On any failure the output directory
// is removed, so a failed build can't be pushed by mistake.

const fs = require('fs');
const path = require('path');
const { selectPublished, GateError } = require('./lib/gate');
const { readSeries } = require('./lib/series');
const { writeSite } = require('./lib/writeSite');
const { lastmodFrom } = require('./lib/lastmod');
const { INDEXNOW_KEY } = require('./lib/indexNowKey');
const { sourcesProblem } = require('./lib/sopChecks');

const DEFAULT_BASE_URL = 'https://owensappliedthinking.com/';
// GoatCounter site code (CODE.goatcounter.com), Owen's account. null = no visitor counter.
const GOATCOUNTER_CODE = 'owensappliedthinking';
// Comments on article pages (comments-worker/ in this repo). Both must be set
// for the comments section to appear: the Worker's address, and the site key
// of the Turnstile widget for owensappliedthinking.com (site keys are public).
// --comments-api and --comments-sitekey override them, for a local preview.
const COMMENTS_API = 'https://oat-comments.owencorpening.workers.dev';
const TURNSTILE_SITEKEY = '0x4AAAAAAGrt7d2Yak8QVS57';
// Short links pasted into LinkedIn and elsewhere: /<name>/ forwards to the
// target page with ?utm_campaign=<campaign>, so GoatCounter counts the visit
// as a campaign. Each is a plain meta refresh (no script) that carries the
// target's og:title, og:description and og:image but its own og:url and no
// canonical, so a link preview keeps the short address. Add a line per link.
const SHORT_LINKS = [
  { name: 'offprint-li', target: 'tools/offprint/', campaign: 'linkedin-featured-offprint' }
];

// Whether Draftsman 1.0 is out (release day: January 12, 2027). With true the
// Draftsman page says how to get it, and that page, its card on Free tools and the
// pack's page drop "First release planned for", "Coming January 12" and "isn't out
// yet". The side panel in Word and the pack stay "not offered" until the pack's
// payment links below are filled in.
const DRAFTSMAN_RELEASED = true;

// Payment links of Draftsman's Accessibility and Brand Pack
// (/tools/draftsman/accessibility-pack/). Empty: the page says it isn't on sale
// yet. Fill in both, and the page shows the two buy buttons instead.
const PACK_LINK_ONE_SEAT = '';
const PACK_LINK_TEN_SEATS = '';

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i += 2) {
    const key = argv[i];
    const value = argv[i + 1];
    if (!key.startsWith('--') || value === undefined) {
      throw new Error(`bad argument: ${key}`);
    }
    args[key.slice(2)] = value;
  }
  if (!args.content || !args.out) {
    throw new Error('usage: build-site.js --content <oat-content> --out <dir> [--base-url <url>] [--main main] [--goatcounter <code>] [--comments-api <url>] [--comments-sitekey <key>] [--previous <oat-web checkout>]');
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const content = path.resolve(args.content);
  const out = path.resolve(args.out);
  const mainRef = args.main || 'main';
  const existedBefore = fs.existsSync(out);
  try {
    const lastmodOf = args.previous ? lastmodFrom(path.resolve(args.previous)) : null;
    if (!lastmodOf) console.log('No --previous checkout of oat-web, so sitemap.xml has no lastmod dates.');
    const articles = selectPublished(content, { mainRef });
    const series = readSeries(content, mainRef);
    await writeSite(articles, out, { series, baseUrl: args['base-url'] || DEFAULT_BASE_URL, goatcounter: args.goatcounter || GOATCOUNTER_CODE,
      comments: { api: args['comments-api'] || COMMENTS_API, sitekey: args['comments-sitekey'] || TURNSTILE_SITEKEY }, shortLinks: SHORT_LINKS,
      draftsmanReleased: DRAFTSMAN_RELEASED,
      packLinks: { oneSeat: PACK_LINK_ONE_SEAT, tenSeats: PACK_LINK_TEN_SEATS },
      lastmodOf, indexNowKey: INDEXNOW_KEY });
    console.log(`Built ${articles.length} published article(s) into ${args.out}`);
    for (const a of articles) console.log(`  ${a.series}/${a.slug}  (${a.tag})`);
    // Warning only for now; whether it should fail the build is Owen's call.
    const warnings = articles.map(sourcesProblem).filter(Boolean);
    for (const w of warnings) console.log(`Warning: ${w}`);
  } catch (err) {
    if (!existedBefore) fs.rmSync(out, { recursive: true, force: true });
    console.error(err instanceof GateError ? err.message : `Build failed: ${err.message}`);
    process.exit(1);
  }
}

main();

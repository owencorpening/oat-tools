'use strict';

// Writes the site from the articles the gate returned, and nothing else.
// Page types (design step 3): Home, Series, Article, Not found.
// Site sections (2026-11-22): OAT home at /, Writing at /writing/ (series and
// articles below it), Free tools at /tools/, Products at /products/.
// Every page is complete HTML. The site runs one pinned, integrity-checked
// analytics script (GoatCounter's count.js, when a GoatCounter code is set)
// and no other JavaScript; that counter is also the only outside request.
// Three approved exceptions, static pages only (see SCRIPT_EXCEPTIONS and the
// rule in README.md): the offprint index at /tools/offprint/ (Owen,
// 2026-11-29), the Fallacy Detector at /tools/fallacy-detector/ (Owen,
// 2026-12-03) and Cutrate's tool at /tools/cutrate/app/ (Owen, 2026-12-27).
// The first two run their own inline script and load their fonts from Google
// Fonts; the Fallacy Detector also sends the text a visitor submits to its
// Cloudflare Worker. Cutrate's loads only its own files and sends nothing.
// Article bodies may not carry scripts (render.js).
// Another exception, for article pages (Owen, 2026-12-12): when comments are
// configured, each article page loads the site's own comments.js, which reads
// and posts comments through the comments Worker and loads Cloudflare
// Turnstile only once a visitor starts filling in the comment form.
// Another, on the home page (Owen, 2026-12-18): a small inline script swaps
// the cornerstone hero for a random variant on each visit (lib/cornerstone.js).

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { renderBody, firstParagraph } = require('./render');
const { copyImages, pointAtCopies, linkFullSize } = require('./images');
const { GateError } = require('./gate');
const { DEFAULT_SERIES, LEGACY_SERIES } = require('./series');
const cornerstone = require('./cornerstone');

const SITE_NAME = "Owen's Applied Thinking";
const TAGLINE = "Where reasoning meets the real world.";
// Search-result descriptions (about 120-155 characters) for pages whose
// visible text is too short to serve as one. Wording from the LinkedIn
// headline (2026-12-10).
const HOME_DESCRIPTION = "Essays by Owen Corpening, a civil engineer (former Texas PE) and software builder, on water, energy and infrastructure at scale, plus free tools.";
const ABOUT_DESCRIPTION = "About Owen Corpening: civil engineer (former Texas PE) and software builder in Austin, Texas, writing about water, energy and infrastructure at scale.";
const PRODUCTS_DESCRIPTION = "Products from Owen's Applied Thinking, by Owen Corpening, a civil engineer (former Texas PE) and software builder. Coming soon.";
const NOT_FOUND_DESCRIPTION = "This page isn't on Owen's Applied Thinking. The home page links to every essay and free tool by Owen Corpening, a civil engineer.";
const AUTHOR = 'Owen Corpening';
// Sign-off from oat-standards templates/brand_block.md.
const SIGN_OFF = 'Owen Corpening · Austin, Texas';
// Brand files (oat-standards sop-branding.md, owencorpening/oat-assets brand/),
// resized and committed here so the build makes no outside request for them.
const BRAND_SRC = path.join(__dirname, '..', 'brand');
// Tool icons, 128 px: riffkit-icon.png from riffkit's brand/master/riffkit-icon.svg,
// creditline-icon.png from oat-assets' brand/creditline/icon/creditline-icon-128.png,
// fallacy-detector-icon.png from the icon embedded in the Fallacy Detector page,
// draftsman-icon.png from oat-assets' brand/draftsman/icon/draftsman-icon-128.png,
// cutrate-icon.png from oat-cutrate's brand/icon/cutrate-icon-128.png,
// skillsinator-icon.png from oat-assets' brand/skillsinator/icon/skillsinator-icon-128.png.
const BRAND_FILES = ['oat-mark.png', 'favicon-32.png', 'apple-touch-icon.png', 'search-grid-icon.png', 'cheatsheets-icon.png', 'riffkit-icon.png', 'creditline-icon.png', 'fallacy-detector-icon.png', 'draftsman-icon.png', 'cutrate-icon.png', 'skillsinator-icon.png', 'og-default.png', 'offprint-og.png', 'search-grid-og.png', 'cheatsheets-og.png', 'fallacy-detector-og.png', 'citation-capture-og.png', 'riffkit-og.png', 'cutrate-og.png', 'skillsinator-og.png', 'creditline-og.png', 'product-row-light.png', 'product-row-dark.png'];
// Link-preview images (og:image). Every page gets the default unless it has
// its own: an article its cover, a product page (and its privacy page) the
// product's card listed here, by the page's path. The default and offprint's
// are 1200x627 as LinkedIn wants; the product cards are oat-assets'
// brand/<product>/exports/og-image-1200x630.png (Fallacy Detector's web-demo
// card is og-image-site-1200x630.png), copied as they are.
// Product row at the top of /tools/: brand/product-row-{light,dark}.png, 2490 x 470.
// To add a product, see tools/brand-kit/add_to_row.py.
const PRODUCT_ROW = '<figure class="banner"><picture>'
  + '<source media="(prefers-color-scheme: dark)" srcset="../brand/product-row-dark.png" width="2490" height="470">'
  + '<img src="../brand/product-row-light.png" alt="OAT products. Available now: Search Grid, Fallacy Detector, Sectionmark, Cheatsheets, Offprint, Cutrate, Skillsinator, Draftsman. Coming soon: CreditLine, Riffkit." width="2490" height="470" loading="eager">'
  + '</picture></figure>';
const OG_DEFAULT = { file: 'brand/og-default.png', width: 1200, height: 627 };
const OG_PRODUCT = (name) => ({ file: `brand/${name}-og.png`, width: 1200, height: 630 });
const OG_PAGES = {
  'tools/offprint/': { file: 'brand/offprint-og.png?v=2', width: 1200, height: 627 },
  'tools/search-grid/': OG_PRODUCT('search-grid'),
  'tools/search-grid/privacy/': OG_PRODUCT('search-grid'),
  'tools/cheatsheets/': OG_PRODUCT('cheatsheets'),
  'tools/fallacy-detector/': OG_PRODUCT('fallacy-detector'),
  'tools/sectionmark/': OG_PRODUCT('citation-capture'),
  'tools/riffkit/': OG_PRODUCT('riffkit'),
  'tools/cutrate/': OG_PRODUCT('cutrate'),
  'tools/skillsinator/': OG_PRODUCT('skillsinator'),
  'tools/creditline/': OG_PRODUCT('creditline'),
};
// Hand-made pages and their files, copied to the same paths in the output
// byte for byte (static/tools/offprint/ -> tools/offprint/). The build only
// adds to each .html page what every page gets: a canonical link and the
// visitor counter. A static file may never replace a generated one.
const STATIC_SRC = path.join(__dirname, '..', 'static');
// The only pages allowed their own JavaScript (see the rule in README.md).
const SCRIPT_EXCEPTIONS = new Set(['tools/offprint/index.html', 'tools/fallacy-detector/index.html', 'tools/cutrate/app/index.html']);
// A tool's own page, copied byte for byte: no canonical link, preview tags or
// visitor counter, and not in the sitemap, as the product page above it stands
// for it. Cutrate says that nothing is sent, and its offline copy is made for
// exactly these files. Such a page must bring its own Content-Security-Policy.
const UNTOUCHED_PAGES = new Set(['tools/cutrate/app/index.html']);
// The only page allowed a javascript: link: the Citation Capture bookmarklet
// button, which a visitor drags to their bookmarks bar (see README.md).
const BOOKMARKLET_PAGES = new Set(['tools/sectionmark/index.html']);
// Comments on article pages (see the rule in README.md): the site's own
// script, written to /comments.js, and Cloudflare Turnstile, which it loads.
const COMMENTS_JS = fs.readFileSync(path.join(__dirname, '..', 'client', 'comments.js'), 'utf8');
const COMMENTS_JS_VERSION = crypto.createHash('sha256').update(COMMENTS_JS).digest('hex').slice(0, 10);
const TURNSTILE_ORIGIN = 'https://challenges.cloudflare.com';
function commentsSection(comments, slugPath) {
  return `<section class="comments" id="comments" aria-labelledby="comments-h" data-api="${escapeHtml(comments.api)}" data-slug="${escapeHtml(slugPath)}" data-sitekey="${escapeHtml(comments.sitekey)}">
<h2 id="comments-h">Comments</h2>
<div class="comments-list" aria-live="polite"><p class="comments-empty">Loading comments…</p></div>
<noscript><p class="comments-empty">Comments need JavaScript.</p></noscript>
<form class="comments-form" hidden novalidate>
<label for="comments-name">Name</label>
<input id="comments-name" name="name" maxlength="60" autocomplete="name" required>
<label for="comments-email">Email <span class="opt">(optional, never shown)</span></label>
<input id="comments-email" name="email" type="email" maxlength="254" autocomplete="email">
<label for="comments-body">Comment</label>
<textarea id="comments-body" name="body" maxlength="2000" rows="5" required></textarea>
<div class="comments-check"></div>
<button type="submit">Post</button>
<p class="comments-msg" role="status"></p>
</form>
</section>`;
}
// The life stories page's "Write to me" box (Owen, 2026-12-22): the comments
// form in note mode. A note goes to the comments Worker as a pending comment
// on this page's slug, for Owen's eyes only on the Worker's /admin page. The
// page never lists comments, so nothing a visitor sends is ever shown, even
// if a note is approved by mistake. Email is required here so Owen can write
// back; it is never shown either. No phone number or email of Owen's on the
// page (Owen, 2026-12-17).
function noteSection(comments, slugPath) {
  return `<section class="comments note" id="comments" aria-labelledby="comments-h" data-mode="note" data-api="${escapeHtml(comments.api)}" data-slug="${escapeHtml(slugPath)}" data-sitekey="${escapeHtml(comments.sitekey)}">
<h2 id="comments-h">Write to me</h2>
<p>Tell me a little about who you'd like me to sit with, and leave your email so I can write back about a first talk. What you send here comes only to me. Nothing you write appears on this page.</p>
<noscript><p class="comments-empty">This note box needs JavaScript turned on.</p></noscript>
<form class="comments-form" hidden novalidate>
<label for="comments-name">Your name</label>
<input id="comments-name" name="name" maxlength="60" autocomplete="name" required>
<label for="comments-email">Your email <span class="opt">(so I can write back; only I see it)</span></label>
<input id="comments-email" name="email" type="email" maxlength="254" autocomplete="email" required>
<label for="comments-body">Your note</label>
<textarea id="comments-body" name="body" maxlength="2000" rows="6" required></textarea>
<div class="comments-check"></div>
<button type="submit">Send</button>
<p class="comments-msg" role="status"></p>
</form>
</section>`;
}
// Life stories and family history (Owen, 2026-12-22): the service page that
// sits beside the Family series, at /writing/family/life-stories/, linked from
// the Family series page. Wording from Owen's offer Doc "Life stories and
// family history" (2026-12-15, his edits to rev 22), written to the family.
// His rules (2026-12-17): no phone number or email of his on the page, it ends
// "Owen Corpening, Buda, Texas", no gift certificates, and it speaks to the
// family, not the elder. The offer Doc's "sample biography on request" is
// replaced by links to his published Family stories; no client's biography is
// shown or linked. Written only when site/series.json has the family series.
const LIFE_STORIES_SERIES = 'family';
const LIFE_STORIES_SLUG = 'life-stories';
const LIFE_STORIES_TITLE = 'Life stories and family history';
const LIFE_STORIES_DESCRIPTION = 'I sit with your parent or grandparent, listen to the stories they want kept, and write their life story for your family. The first talk is free.';
function lifeStoriesBody(stories) {
  const samples = stories.length
    ? `<p>If you'd like to see how I write about a family, the stories in my <a href="../">Family series</a> are the place to start: ${stories.map((a) => `<a href="../${a.slug}/">${escapeHtml(a.title)}</a>`).join(', ')}.</p>`
    : '';
  return `<div class="about">
<h1>Your family's story, in their own words</h1>
<p class="lede">I sit with your parent or grandparent, listen to the stories they want kept, and turn them into a written life story your family will keep for good. I can also get your family tree started on Ancestry and show you how to keep it growing, and find where your family lived and farmed on historic Texas maps.</p>
<p><strong>Your loved one doesn't have to do any of the work, and doesn't travel anywhere.</strong> I come to them, and they just talk.</p>
<h2>Three ways to start</h2>
<p>Each package is priced per project, not by the hour.</p>
<ul>
<li><strong>Family tree start, $250.</strong> I set up the tree in your own Ancestry account, build the first generations with you, and show you how to keep going on your own. The Ancestry subscription and its extras, like newspaper archives, are paid by you directly.</li>
<li><strong>Life story, $700 to $1,200, by number of visits.</strong> Three to six visits of two to four hours each, with good company and lunch along the way, while I record their stories, and a written biography of 15 to 25 pages, reviewed with your family before it's final.</li>
<li><strong>Legacy, $1,100 to $1,600, by number of visits.</strong> The life story and the family tree together, with five bound printed copies.</li>
</ul>
<h2>Near or far</h2>
<ul>
<li><strong>Around Buda, Austin and San Marcos:</strong> I come to your loved one's home. Longer drives add a small travel fee, agreed up front.</li>
<li><strong>Anywhere else:</strong> we talk by phone or video call, so your loved one still doesn't go anywhere. Prices are the same.</li>
</ul>
<h2>How it works</h2>
<ol>
<li>We talk first, at no charge and with no time limit, about who the story is for and what matters most.</li>
<li>I visit at home and keep your loved one company for a few hours at a time, often over lunch. At their pace, and with their permission, I record our conversations.</li>
<li>I write the draft, and your family reads it and asks for any changes.</li>
<li>You get the final story as a digital copy and in print.</li>
</ol>
<h2>Who I am</h2>
<p>I'm Owen Corpening, a fifth-generation Texan, a writer and a caregiver in the Buda and Austin area. I trained as a civil engineer and spent ten years at TxDOT, working with Texas maps old and new, and 33 years in software. These days I spend most of my time listening to the people I care for.</p>
${samples}
<h2>A family decision</h2>
<p>A life story takes a few visits and the whole family's blessing, so the free first talk is open to everyone who wants a say. Nothing is decided until it feels right, and the visits can start whenever you like, even this week.</p>
<p>It all stays private to your family: the visits, the recordings and the book or article. I share nothing with anyone you haven't chosen.</p>
</div>`;
}
// Static pages that moved: old address -> new one. The old address gets a
// plain HTML redirect page (no JavaScript), so links shared before keep working.
const MOVED_STATIC = [['tools/citation-capture/', 'tools/sectionmark/']]; // renamed product, 2026-12-11
// Carousel short links: /wN/ forwards to Part N of this series, tagged with this campaign.
const CAROUSEL_SERIES = 'water';
const CAROUSEL_CAMPAIGN = 'linkedin-carousel';
// Writing lives under this folder. Old /<series>/... addresses redirect here.
const WRITING = 'writing';
// Top-level folders a series id must not take, since old /<series>/ addresses
// become redirect pages at the site root.
const RESERVED_IDS = new Set([WRITING, 'tools', 'products', 'about', 'brand', 'assets']);
// Header menu: [section id, label, path from the site root].
const NAV = [['writing', 'Writing', 'writing/'], ['tools', 'Free tools', 'tools/'], ['products', 'Products', 'products/'], ['about', 'About', 'about/']];
// About page wording: oat-standards templates/brand_block.md (intro, mission,
// disclaimer) and sops/actions/sop-pre-publish-review.md (bio footer).
// "35+ years" replaces brand_block's "five decades" (Owen, 2026-11-22).
// "Things I've built" lines are the GitHub repo descriptions (Search Grid:
// the one-line description proposed for Search Grid, 2026-11-22).
// Never add new wording here; change oat-standards first.
const SUBSTACK_URL = 'https://owencorpening.substack.com/';
const LINKEDIN_URL = 'https://www.linkedin.com/in/owencorpening/';
// Support line under each tool (Owen, 2026-12-08). Same wording and link as
// the line at the end of his articles ("If my work is useful to you, you can
// buy me a coffee."). The static tool pages carry it in their own footers.
const COFFEE_URL = 'https://buymeacoffee.com/owencorpening';
function supportLine(what) {
  return `<p class="support">If ${what} is useful to you, you can <a href="${COFFEE_URL}">buy me a coffee</a>.</p>`;
}
// Newsletter signup (Owen, 2026-12-09): a plain HTML form that posts to his
// Kit form. Kit's own embed also loads ck.5.js and a block of inline styles;
// this leaves both out, so the page keeps its no-JavaScript rule. Kit answers
// the post with its own hosted "check your email" page. Heading and line as
// Owen set them in Kit. It sits in the footer of every generated page except
// articles, which carry it once at the end of the article instead. The static
// tool pages keep their own footers and don't carry it.
const KIT_FORM_ACTION = 'https://app.kit.com/forms/10310461/subscriptions';
function signupForm(where) {
  const id = `signup-${where}`;
  const heading = where === 'article'
    ? `<h2 id="${id}-h">Join the Newsletter</h2>`
    : `<p class="signup-h" id="${id}-h">Join the Newsletter</p>`;
  return `<section class="signup" aria-labelledby="${id}-h">
${heading}
<p>New pieces on water, engineering history and the tools I build, when they're published.</p>
<form action="${KIT_FORM_ACTION}" method="post"><label class="visually-hidden" for="${id}-email">Email address</label><input id="${id}-email" type="email" name="email_address" placeholder="Email address" autocomplete="email" required><button type="submit">Subscribe</button></form>
</section>`;
}
// Free tools: listed on /tools/, on About and counted on the home page.
// Wording as on the About page before 2026-11-22 (see above).
const draftsmanNote = (released) => `${released ? 'Free' : 'Coming January 12 · free'} · A publishing assistant your AI drives: it finds, licenses and credits images, turns tables into figures, styles pull quotes and builds a carousel, in markdown, Word or Google Docs.`;
const FREE_TOOLS = [
  { name: 'Search Grid &amp; Recency Filter for YouTube™', short: 'Search Grid', href: 'tools/search-grid/', local: true, icon: 'brand/search-grid-icon.png',
    note: 'Free Chrome extension · Shows YouTube search results as a grid and hides videos older than a number of days you choose.' },
  // A static page (static/tools/riffkit/, added 2026-12-22).
  { name: 'Riffkit', short: 'Riffkit', href: 'tools/riffkit/', local: true, icon: 'brand/riffkit-icon.png',
    note: 'Coming soon · free beta on GitHub now · Turn any song into a practice project: stems you can mute, lyrics on your TV, your phone as the remote. Also splits live concerts into songs.' },
  // Renamed from Image Attribution Logger (2026-12-11); repo renamed to oat-creditline (2026-12-15); icon file unchanged.
  // A static page (static/tools/creditline/, added 2027-01-01), which says what each version does.
  { name: 'CreditLine', short: 'CreditLine', href: 'tools/creditline/', local: true, icon: 'brand/creditline-icon.png',
    note: 'Free Chrome extension · version 2 coming soon · CreditLine is a seamless, zero-friction tool that automates image compliance for content creation.',
    formerly: 'Image Attribution Logger' },
  // Endorsed OAT tool since 2026-12-20. Its note opens with "Coming January 12" or
  // "Free", by DRAFTSMAN_RELEASED in build-site.js (see draftsmanNote).
  // Its page is the home page of its Google sign-in (see DRAFTSMAN_REPO below).
  { name: 'Draftsman', short: 'Draftsman', href: 'tools/draftsman/', local: true, icon: 'brand/draftsman-icon.png',
    note: draftsmanNote },
  // Wording: oat-standards product-inventory.md (added 2026-11-22 at Owen's request).
  { name: 'Cheatsheets', short: 'Cheatsheets', href: 'tools/cheatsheets/', local: true, icon: 'brand/cheatsheets-icon.png',
    note: 'Free VS Code extension, on the VS Code Marketplace and Open VSX · Shows your own Markdown and HTML cheatsheets in the secondary sidebar.' },
  // Wording: oat-standards product-inventory.md (added 2026-11-29). A static page (static/tools/offprint/).
  { name: 'Offprint', short: 'Offprint', href: 'tools/offprint/', local: true, icon: 'tools/offprint/icon/offprint-icon-light.svg',
    note: 'Free, in your browser · An index of the Bell System Technical Journal, 1970–1989: 2,075 articles searchable by author, subject and issue.' },
  // Wording: the page's own description (added 2026-12-03). A static page
  // (static/tools/fallacy-detector/); its checks run on a Cloudflare Worker
  // (fallacy-detector repo, worker/).
  { name: 'Fallacy Detector', short: 'Fallacy Detector', href: 'tools/fallacy-detector/', local: true, icon: 'brand/fallacy-detector-icon.png',
    note: 'Free, in your browser · Paste a transcript or open a caption file, and Claude flags the logical fallacies in it. No account needed.' },
  // Wording: the page's own (added 2026-12-27). A static page (static/tools/cutrate/);
  // the tool itself is in app/ below it, from the oat-cutrate repo.
  { name: 'Cutrate', short: 'Cutrate', href: 'tools/cutrate/', local: true, icon: 'brand/cutrate-icon.png',
    note: 'Free, in your phone&#39;s browser · Point your phone at a TV and see how fast the picture changes: cuts per minute and flashes per second. A rough check, not a medical test. Nothing is saved or sent.' },
  // Wording: from the article (TOOL_OF_ARTICLE below). A static page (static/tools/skillsinator/, added 2026-12-31).
  { name: 'Skillsinator', short: 'Skillsinator', href: 'tools/skillsinator/', local: true, icon: 'brand/skillsinator-icon.png',
    note: 'Free, for claude.ai, Claude Code and VS Code · Find, review and install agent skills without typing commands. It reads a skill&#39;s files and tells you what they do before you install.' }
];
// An article about one of the tools, by <series>/<slug>: its page links to the
// tool's page, below the text. The article itself stays as it was tagged.
const TOOL_OF_ARTICLE = {
  'vectors/skillsinator-in-a-day': { name: 'Skillsinator', href: 'tools/skillsinator/' }
};
function toolsList(rootPrefix, thumbs, released) {
  const items = FREE_TOOLS.map((t) => {
    const href = t.local ? rootPrefix + t.href : t.href;
    const link = `<a href="${href}">${t.name}</a><p>${typeof t.note === 'function' ? t.note(released) : t.note}</p>${t.formerly ? `<p class="meta">Formerly ${t.formerly}.</p>` : ''}`;
    if (!thumbs) return `<li>${link}</li>`;
    const img = t.icon
      ? `<img class="thumb" src="${rootPrefix}${t.icon}" alt="" width="72" height="72" loading="lazy">`
      : '<span class="thumb none" aria-hidden="true">OAT</span>';
    return `<li class="has-thumb">${img}<div>${link}</div></li>`;
  });
  return `<ul class="list">\n${items.join('\n')}\n</ul>`;
}
// "A, B and C"
function andList(names) {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}
const aboutBody = (released) => `<div class="about">
<h1>About</h1>
<p class="meta">Where reasoning meets the real world.</p>
<p class="lede">Exploring the hidden logic and overlooked systems of everyday life — from the perspective of a civil engineer (former Texas PE) with 35+ years of field experience across civil infrastructure and software.</p>
<p class="creed">No charity. No mandates. No green ideology.</p>
<h2>Mission</h2>
<p>Most policy discussions about water, energy, and infrastructure begin with the assumption that scarcity is a natural condition to be managed. This publication starts somewhere else: with the premise that most large-scale resource problems are system design failures, and that system design failures can be solved.</p>
<p>The analyses here are preliminary and intended to invite scrutiny. The calculations are stated. The assumptions are open. Engineers, hydrologists, and infrastructure planners are encouraged to challenge the estimates and improve them.</p>
<p><strong>Engineering, not evangelism.</strong></p>
<h2>The author</h2>
<p>Owen Corpening is a 5th-generation Texan and a civil engineer (BSCE, UT Austin; former Texas PE). Political and cultural opinions are mine alone.</p>
<h2>Disclaimer</h2>
<p>I held a Texas PE license and chose not to renew it after I left engineering practice, so this isn't professional engineering services. These are conceptual analyses and preliminary estimates intended for discussion — not stamped drawings you can build from.</p>
<p>If you are actually building something, hire a licensed engineer in your jurisdiction.</p>
<h2>Things I've built</h2>
${toolsList('../', false, released)}
<h2>Elsewhere</h2>
<ul class="elsewhere"><li><a href="${SUBSTACK_URL}">Substack</a></li><li><a href="${LINKEDIN_URL}">LinkedIn</a></li></ul>
</div>`;
// Home page and privacy policy for "OAT stats", the Google OAuth app that
// oat-tools/stats-scraper/cws_stats.py signs in as (read-only Chrome Web Store
// metrics for Owen's own extension). Google's consent-screen Branding links to
// both, so their URLs must not change. Not listed in FREE_TOOLS: it's a
// personal tool, not offered to anyone else.
const OAT_STATS_SRC = 'https://github.com/owencorpening/oat-tools/tree/main/stats-scraper';
const OAT_STATS_ISSUES = 'https://github.com/owencorpening/oat-tools/issues';
const OAT_STATS_SCOPE = 'https://www.googleapis.com/auth/chromewebstore.readonly';
const OAT_STATS_BODY = `<div class="about">
<h1>OAT stats</h1>
<p class="meta">A personal reporting tool by Owen Corpening</p>
<p class="lede">OAT stats reads the Chrome Web Store statistics for <a href="../search-grid/">Search Grid</a>, my free Chrome extension, and charts them on a private dashboard next to my other publishing numbers.</p>
<h2>What it does</h2>
<ul>
<li>Once a week it signs in to Google with read-only access to the Chrome Web Store and downloads the extension's daily totals: installs, uninstalls, active users, store-listing page views and impressions, broken down by country and by link source.</li>
<li>It saves those totals as spreadsheet files and rebuilds the dashboard from them.</li>
</ul>
<p>It can't change anything in the Chrome Web Store, and it reads nothing else from the Google account.</p>
<h2>Who it's for</h2>
<p>Only me. It runs on my own computer, signed in to my own Chrome Web Store developer account. It isn't offered to anyone else, and nobody else signs in to it.</p>
<p><a href="privacy/">Privacy policy</a> · <a href="${OAT_STATS_SRC}">Source code</a> · <a href="${OAT_STATS_ISSUES}">Contact</a></p>
</div>`;
const OAT_STATS_PRIVACY_BODY = `<div class="about">
<h1>Privacy policy</h1>
<p class="meta">OAT stats · Effective November 26, 2026</p>
<p class="lede">OAT stats reads aggregate statistics about my own Chrome extension. It keeps them to itself and shares them with no one.</p>
<h2>What it accesses</h2>
<p>One permission, which Google shows as "See your Chrome Web Store items and their statistics" (<code>${OAT_STATS_SCOPE}</code>). It is read-only. OAT stats uses it to download daily totals for one extension: installs, uninstalls, active users, store-listing page views and impressions, by country and by link source (UTM source and medium).</p>
<p>These are totals that Google has already aggregated. They contain no names, email addresses or other information about any individual who installed or viewed the extension. OAT stats doesn't ask for or read the account's name, email address, contacts, files or anything else.</p>
<h2>How it's used</h2>
<p>Only to chart the extension's adoption on my private dashboard. It isn't used for advertising, isn't sold, and isn't used to train AI models.</p>
<h2>Where it's stored</h2>
<ul>
<li>The sign-in token is kept in the operating system's encrypted keyring on my computer. It is never written to a file or sent anywhere except to Google.</li>
<li>The downloaded totals are saved as CSV files on my computer and backed up to a private GitHub repository.</li>
</ul>
<h2>Sharing</h2>
<p>None. Nothing from Google's APIs is shared with or transferred to anyone.</p>
<p>OAT stats' use and transfer of information received from Google APIs adheres to the <a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>
<h2>Revoking access and deleting data</h2>
<p>Access can be removed at any time at <a href="https://myaccount.google.com/connections">myaccount.google.com/connections</a>. After that, OAT stats can read nothing more. To ask that saved data be deleted, use the contact link below.</p>
<h2>Changes</h2>
<p>If this ever changes, this page will be updated first, with a new effective date.</p>
<h2>Contact</h2>
<p><a href="${OAT_STATS_ISSUES}">Open an issue on GitHub</a>.</p>
</div>`;
// Product pages for the Search Grid Chrome extension
// (owencorpening/oat-searchgrid). The Chrome Web Store links to these as
// the extension's support page and privacy policy, so their URLs must not
// change. Wording matches that repo's store/listing.md. The product page
// describes the released version; the privacy page may run ahead of it, and says
// which version each thing starts with. It has to fit every browser's store, so
// it names no browser as the only one.
const SEARCH_GRID_NAME = 'Search Grid &amp; Recency Filter for YouTube™';
const SEARCH_GRID_REPO = 'https://github.com/owencorpening/oat-searchgrid';
const SEARCH_GRID_STORE = 'https://chromewebstore.google.com/detail/search-grid-recency-filte/ljghjhddjnnnjmaakpimcbidjckddgdf';
const SEARCH_GRID_BODY = `<div class="about">
<h1>${SEARCH_GRID_NAME}</h1>
<p class="meta">Free Chrome extension</p>
<p class="lede">Search results on YouTube come as one long list. This extension lays them out as a grid instead. It can also hide old videos, sort the results, and filter them by length and views.</p>
<p><a class="cta" href="${SEARCH_GRID_STORE}">Add to Chrome</a></p>
<h2>What it does</h2>
<ul>
<li><strong>Grid view for search results.</strong> Pick a card width; the number of columns follows your window size.</li>
<li><strong>Recency filter.</strong> A row above the search results has Any, Hour, Day, Week, Month and Year. One click hides anything older. The row says how many videos are hidden and can show them again. The popup takes any other number of days.</li>
<li><strong>Newer than, or a range.</strong> Hide videos newer than an age too, or set both for a range such as 1 week to 1 year old.</li>
<li><strong>Length and views.</strong> Keep only videos longer or shorter than a number of minutes, or with at least so many views.</li>
<li><strong>Hide past live streams.</strong> Streams that are live now or upcoming stay, and so do premieres.</li>
<li><strong>Newest first, or most viewed.</strong> Sort the search results loaded so far. More are sorted in as they load.</li>
<li><strong>Hide Shorts and suggestion rows.</strong> Take Shorts, and rows such as "People also watched", out of search results.</li>
<li><strong>Hide a video or a channel.</strong> Click Hide on a video to stop seeing it, or Hide channel to stop seeing everything from its channel. The popup brings them back.</li>
</ul>
<p>The age, length, views and past stream filters work on search results, the home page and channel pages. All the filters and sorting are off until you turn them on.</p>
<p>The row above the results applies at once. For the other settings, click the toolbar icon, make your change and press Save. You don't need to reload the page.</p>
<h2>Install</h2>
<p>Get it free from the <a href="${SEARCH_GRID_STORE}">Chrome Web Store</a>. Developers can also <a href="${SEARCH_GRID_REPO}">build from source on GitHub</a> by following the README there.</p>
<h2>Limits</h2>
<ul>
<li><strong>Languages.</strong> The age, views and past stream filters and the sorting read YouTube's own text, so they work when YouTube is in English (US, British or Indian), Spanish, Portuguese, French, German, Hindi, Japanese or Indonesian. In any other language they leave every video alone. The length filter works in any language. The extension's own buttons and popup are in English.</li>
<li><strong>Loaded results only.</strong> It filters and sorts what YouTube has loaded and doesn't fetch more, so a short limit such as Hour can leave few videos until you scroll.</li>
<li><strong>Rounded numbers.</strong> YouTube rounds ages and view counts, so the filters are approximate: "1 year ago" can be almost two years.</li>
<li><strong>Videos that show nothing to read.</strong> A video with no date, length or view count isn't hidden by that filter. Streams that are live now, upcoming videos and Shorts rows show no date.</li>
<li><strong>Keyboard and screen readers.</strong> Sorting changes only what you see. The Tab key and screen readers keep YouTube's order.</li>
</ul>
<h2>Support</h2>
<p>Found a bug or have a question? <a href="${SEARCH_GRID_REPO}/issues">Open an issue on GitHub</a>. It's a free side project, so replies may take a few days.</p>
${supportLine('Search Grid')}
<p><a href="privacy/">Privacy policy</a> · <a href="${SEARCH_GRID_REPO}">Source code (MIT)</a></p>
<p class="meta">YouTube is a trademark of Google LLC. This extension is not made, endorsed, or sponsored by Google or YouTube.</p>
</div>`;
const SEARCH_GRID_PRIVACY_BODY = `<div class="about">
<h1>Privacy policy</h1>
<p class="meta">${SEARCH_GRID_NAME} · Effective December 31, 2026</p>
<p class="lede">This extension collects no personal information and sends nothing anywhere.</p>
<h2>What it stores</h2>
<p>This page covers version 1.4.0 and the version after it. Hide watched videos starts with the first version after 1.4.0; everything else here is in 1.4.0. Version 1.3.1 and earlier store and read less: only the card width, the maximum video age and the videos you hid.</p>
<p>The settings you choose in its popup or in the row above the search results: the card width, the maximum and minimum video age, the length and view limits, the order of results, and whether to hide past live streams, Shorts and suggestion rows. After 1.4.0 there are two more: whether to hide watched videos, and the percentage that counts as watched. They are saved with your browser's own settings storage (<code>storage.sync</code>). If you have turned on sync in your browser, it may copy them to your other computers through the account you use there: a Microsoft account in Microsoft Edge, a Google account in Chrome, a Mozilla account in Firefox. The extension's author never receives them.</p>
<p>The list of videos you hid with the Hide button: only each video's YouTube ID, such as <code>dQw4w9WgXcQ</code>. It is saved on this computer only (<code>storage.local</code>), is not synced, and the author never receives it. "Unhide all videos" in the popup ("Unhide all" before 1.4.0) clears it, and removing the extension deletes it.</p>
<p>The list of channels you hid with the Hide channel button: each channel's YouTube handle or ID, such as <code>@example</code>, and its name, so the popup can show you the list. It is also saved on this computer only, is not synced, and the author never receives it. "Unhide" beside a channel in the popup takes it off the list, and removing the extension deletes the list.</p>
<h2>What it reads</h2>
<p>It runs only on www.youtube.com. To filter and sort videos it reads what each video card shows, in your browser: the date text, such as "3 days ago", the length, the view count, and the links to the video and its channel, with the channel's name. These are used only to decide whether to hide the card and where to place it, and to list the channels you hid.</p>
<p>After 1.4.0, if you turn on Hide watched videos, it also reads the red bar YouTube draws on the thumbnail of a video you have watched, to see how much of it you watched. It reads the bar only while that setting is on, uses it only to decide whether to hide the card, and doesn't save it.</p>
<p> Nothing it reads is sent anywhere, and nothing is saved except the videos and channels you choose to hide.</p>
<h2>What it doesn't do</h2>
<ul>
<li>No analytics, tracking, ads, or cookies.</li>
<li>No network requests of its own and no remote code.</li>
<li>No reading of your browser's history, your account details, or anything outside www.youtube.com. The red bar above is the only sign of what you have watched that it reads.</li>
<li>Nothing is sold or shared with anyone.</li>
</ul>
<h2>When you remove it</h2>
<p>From the first version after 1.4.0, your browser opens <a href="../goodbye/">a page on this website</a> when you remove the extension. It asks why. Answering is optional: each reason is a link, and there is no form. The page's address is the same for everyone and carries nothing from the extension. The visit is counted like any other on this website (below), and if you pick a reason, the reason is part of the page address. "Send feedback" in the popup opens a page on this website too, only when you click it.</p>
<h2>This website</h2>
<p>The extension itself has no analytics. This website, owensappliedthinking.com, runs one pinned, integrity-checked analytics script (GoatCounter) and no other JavaScript, except on two tool pages that load their fonts from Google Fonts and run their own script: the Offprint journal index (/tools/offprint/), for its search, and the Fallacy Detector (/tools/fallacy-detector/), which sends the text you submit to Claude, through the site's own checker, to look for fallacies and doesn't save it. Cutrate (/tools/cutrate/app/) also runs its own script, which works on your device and sends nothing; that page has no counter.COMMENTS_PRIVACY The counter counts page views with the page address, the referring site, screen size, browser and country, and sets no cookies.</p>
<h2>Permissions</h2>
<p><strong>Storage</strong>, to save your settings and the lists of videos and channels you hid. <strong>Access to www.youtube.com</strong>, to change how YouTube lists videos.</p>
<h2>Changes</h2>
<p>If this ever changes, this page will be updated before the extension does, with a new effective date.</p>
<h2>Contact</h2>
<p><a href="${SEARCH_GRID_REPO}/issues">Open an issue on GitHub</a>.</p>
<p><a href="../">Back to the extension page</a></p>
</div>`;
// Feedback and goodbye pages of the Chrome extensions (2026-12-31). Each
// extension's "Send feedback" link opens feedback/, and the browser opens
// goodbye/ when the extension is removed (chrome.runtime.setUninstallURL), so
// these URLs must not change. A reason on the goodbye page is a plain link to
// the same page with ?reason=<word>: no form and no script. The counter
// records that whole address (see counter()), so GoatCounter lists each reason
// as its own line. #thanks shows the thank-you line, by CSS alone.
const FEEDBACK_TOOLS = [
  { id: 'search-grid', name: 'Search Grid', issues: `${SEARCH_GRID_REPO}/issues`, again: SEARCH_GRID_STORE, againText: 'Chrome Web Store' },
  { id: 'creditline', name: 'CreditLine', issues: 'https://github.com/owencorpening/oat-creditline/issues', again: 'https://github.com/owencorpening/oat-creditline', againText: 'GitHub page' }
];
const GOODBYE_REASONS = [
  ['broken', "It didn't work"],
  ['expected', "It wasn't what I expected"],
  ['slow', 'It was too slow'],
  ['done', 'I no longer need it'],
  ['other', 'Something else']
];
function feedbackBody(t) {
  return `<div class="about">
<h1>${t.name} feedback</h1>
<p class="lede">Tell me what works, what doesn't, and what you wish ${t.name} did.</p>
<p><a class="cta" href="${t.issues}/new">Write to me on GitHub</a></p>
<p>That opens an issue, which is a public note on the project's page. It's free but needs a GitHub account. You can also <a href="${t.issues}">see what others have said</a>.</p>
<p>No GitHub account? Send me a message on <a href="${LINKEDIN_URL}">LinkedIn</a>.</p>
<p>For a bug, it helps to say what you did, what happened, and which browser you use. It's a free side project, so replies may take a few days.</p>
</div>`;
}
function goodbyeBody(t) {
  return `<div class="about">
<h1>Sorry to see you go</h1>
<p class="lede">${t.name} is off your browser. If you have a second, what was the reason? One tap is enough.</p>
<p class="thanks" id="thanks"><strong>Thank you.</strong> That's noted.</p>
<ul class="reasons">
${GOODBYE_REASONS.map(([word, text]) => `<li><a href="?reason=${word}#thanks" rel="nofollow">${escapeHtml(text)}</a></li>`).join('\n')}
</ul>
<p>There's no form. A tap is counted as a visit to this page, with no cookies and nothing that says who you are.</p>
<p>Want to say more? <a href="../feedback/">Send feedback</a>. Removed it by mistake? Get it again from its <a href="${t.again}">${t.againText}</a>.</p>
</div>`;
}
// Product page for the Cheatsheets VS Code extension
// (owencorpening/cheatsheets-vscode). Its package.json names this page as the
// extension's homepage, so the URL must not change. Wording matches that
// repo's README.
const CHEATSHEETS_REPO = 'https://github.com/owencorpening/cheatsheets-vscode';
const CHEATSHEETS_MARKETPLACE = 'https://marketplace.visualstudio.com/items?itemName=owencorpening.oat-cheatsheets';
const CHEATSHEETS_BODY = `<div class="about">
<h1>Cheatsheets</h1>
<p class="meta">Free VS Code extension</p>
<p class="lede">Keep your own reference notes open while you code. Cheatsheets shows the Markdown and HTML files from a folder you choose in VS Code's secondary sidebar: the list on the left, the sheet on the right. One shortcut shows it and hides it.</p>
<h2>What it does</h2>
<ul>
<li><strong>Markdown and HTML.</strong> Write quick sheets in Markdown, with tables, code blocks, and task lists, or build fully styled reference pages in HTML.</li>
<li><strong>Your own folder.</strong> Every <code>.md</code> and <code>.html</code> file in the folder appears in the list, sorted by name.</li>
<li><strong>Stays current.</strong> Add, rename, or edit a file and the panel updates on its own.</li>
<li><strong>Checklists that remember.</strong> Tick a box and it stays ticked the next time you open the sheet.</li>
</ul>
<h2>Install</h2>
<p><a href="${CHEATSHEETS_MARKETPLACE}">Install OAT Cheatsheets from the VS Code Marketplace</a>, or search <strong>OAT Cheatsheets</strong> in VS Code's Extensions view.</p>
<p>Then open Settings, search for <strong>cheatsheets</strong>, and set <strong>Cheatsheets: Folder</strong> to your cheatsheets folder. Press <kbd>Ctrl+Alt+C</kbd> (Mac: <kbd>Ctrl+Cmd+C</kbd>) to open the panel.</p>
<h2>Privacy</h2>
<p>Cheatsheets reads files only from the folder you choose. It collects nothing, sends nothing, and has no analytics or network requests of its own. Which boxes you've ticked is kept by VS Code on your own computer.</p>
<h2>Support</h2>
<p>Found a bug or have a question? <a href="${CHEATSHEETS_REPO}/issues">Open an issue on GitHub</a>. It's a free side project, so replies may take a few days.</p>
${supportLine('Cheatsheets')}
<p><a href="${CHEATSHEETS_REPO}">Source code (MIT)</a></p>
</div>`;
// Home page and privacy policy for Draftsman (owencorpening/Draftsman), whose
// Google OAuth client asks for drive.file. Google's brand verification needs
// both pages on a domain Owen owns, and the consent screen links to them, so
// their URLs must not change. Listed in FREE_TOOLS since 2026-12-20.
const DRAFTSMAN_REPO = 'https://github.com/owencorpening/Draftsman';
const DRAFTSMAN_ISSUES = `${DRAFTSMAN_REPO}/issues`;
const DRAFTSMAN_SCOPE = 'https://www.googleapis.com/auth/drive.file';
// released (options.draftsmanReleased, set in build-site.js) is whether 1.0 is out.
// onSale is whether the pack can be bought; until then the Word panel isn't offered.
// Facts: Draftsman's README.md, docs/tools.md and src/, checked 2027-01-02.
const draftsmanBody = (released, onSale) => `<div class="about">
<h1>Draftsman</h1>
<p class="meta">A free tool by Owen Corpening${released ? '' : ' · First release planned for January 12, 2027'}</p>
<p class="lede">Draftsman takes a draft to a publish-ready post: a markdown file, a Word file or a Google Doc. You talk to the AI app you already use, and Draftsman does the layout work: images found, licensed and credited, tables turned into figures, pull quotes picked and styled, figures numbered, weak lists fixed and a carousel built from the summary.</p>
<h2>What it does</h2>
<ul>
<li><strong>Images.</strong> It searches Wikimedia Commons, Pixabay (with your own free key) and any other source you turn on: Openverse, Pexels, The Cleveland Museum of Art, The Metropolitan Museum of Art or a folder of your own. A picture passes its license check only when the license clearly allows commercial use and changes. It puts the picture in your article with its credit, and keeps a record of where it came from. A picture of yours whose license is unknown goes in only if you say yes to that one.</li>
<li><strong>Tables.</strong> It turns a table into a styled image with a numbered caption. If you sign in to Google, the table's data also goes into a new Google Sheet in your own Drive. Anyone with the link can view that sheet, and the image links to it. It can also save a table as a CSV or Excel file, with no Google account.</li>
<li><strong>Pull quotes, figures and lists.</strong> It styles pull quotes taken word for word from your article, keeps figure numbers in order, and finds lists that would read better as a table or a paragraph.</li>
<li><strong>Covers and carousels.</strong> It makes a header or link-preview image from the article's title, and builds a LinkedIn-sized slide deck and PDF from its summary.</li>
<li><strong>A last check, and a copy to publish from.</strong> It lists what's still missing, such as alt text, credits and dead links. For a markdown or Word article it makes a copy to paste from, with the images numbered in order. It never publishes.</li>
</ul>
<p>Your AI app suggests changes and you accept them or not, unless you turn on automatic changes for a batch. Changes to your text, pictures, tables and figures can be undone, one at a time. Undoing a table doesn't delete its Google Sheet.</p>
<h2>How it runs</h2>
<p>Draftsman is a local MCP server: it runs on your own computer, inside the AI app you use. ${released ? 'It works' : 'It is built to work'} in the Claude desktop app and in coding tools like Claude Code, Codex, Copilot and Grok Build (formerly Cursor). ChatGPT's app can't run it yet. So far only Claude Code has a recorded run by hand; the others are covered by automated tests. It needs Chrome or Edge on your computer to draw images. It calls no AI model of its own and has no server of its own. It sends nothing to me.</p>
${released ? `<h2>Get it</h2>
<p>You need <a href="https://nodejs.org">Node</a> 22.12 or later, and Chrome or Edge.</p>
<ul>
<li><strong>Claude Code:</strong> type <code>/plugin marketplace add owencorpening/Draftsman</code>, then <code>/plugin install draftsman@draftsman</code>.</li>
<li><strong>Another AI app:</strong> add a local MCP server that runs <code>npx -y draftsman</code>. <a href="${DRAFTSMAN_REPO}/blob/main/docs/works-with.md">The steps for each app</a> say where.</li>
</ul>
` : ''}<h2>In Word</h2>
<p>${onSale ? '' : 'Draftsman works on Word files through your AI app. A side panel inside Word is planned and isn\'t offered yet. '}The <a href="accessibility-pack/">Accessibility and Brand Pack</a> is a paid add-on for ${onSale ? 'Draftsman\'s side panel in Word' : 'that panel, and isn\'t on sale yet'}. The page says what the panel does free and what the pack adds.</p>
<h2>Google sign-in</h2>
<p>Signing in to Google is optional. You need it to work on a Google Doc, and to link table images to sheets; markdown and Word files need no sign-in. Signing in works on macOS and Linux. On Windows it passes Draftsman's own tests, but nobody has signed in to Google there yet. To open a Doc, you pick it in Google's own file picker, and Draftsman can open only the Docs you pick there. It asks for one permission, which covers only the Docs you pick and the files it creates, and nothing else in your Drive.</p>
<p><a href="privacy/">Privacy policy</a> · <a href="${DRAFTSMAN_REPO}">Source code (all rights reserved)</a> · <a href="${DRAFTSMAN_ISSUES}">Contact</a></p>
</div>`;
// The Accessibility and Brand Pack for Draftsman's side panel in Word (Owen,
// 2027-01-01). Facts: Draftsman's docs/pack-license.md, docs/document-checks.md
// and panels/word/README.md. links (options.packLinks) is the two payment links
// set in build-site.js; until both are there the pack isn't on sale.
function packLinks(links) {
  const { oneSeat = '', tenSeats = '' } = links || {};
  if (!oneSeat && !tenSeats) return null;
  for (const [name, url] of [['oneSeat', oneSeat], ['tenSeats', tenSeats]]) {
    if (!/^https:\/\/[^\s"<>]+$/.test(url)) throw new Error(`accessibility pack: the ${name} payment link must be an https address, not ${JSON.stringify(url)} (fill in both links, or neither)`);
  }
  return { oneSeat, tenSeats };
}
function draftsmanPackBody(links, released) {
  const buy = links
    ? `<p><a class="cta" href="${escapeHtml(links.oneSeat)}">Buy one seat, $149</a></p>
<p><a class="cta" href="${escapeHtml(links.tenSeats)}">Buy ten seats, $990</a></p>`
    : `<p><strong>Not on sale yet.</strong> ${released ? 'The side panel isn\'t offered yet either. Draftsman itself is out, and works without it.' : 'The side panel and the pack are planned for Draftsman 1.0, which isn\'t out yet.'}</p>`;
  return `<div class="about">
<h1>Accessibility and Brand Pack</h1>
<p class="meta">A paid add-on for Draftsman's side panel in Word, by Owen Corpening</p>
<p class="lede">Draftsman's side panel checks the document you have open in Word and shows what it found. The check is free. The pack adds the buttons that fix things: one-click corrections, alt text you approve, and changes to your brand that you say yes to.</p>
${buy}
<h2>Free in the panel</h2>
<ul>
<li><strong>The strip.</strong> Six readings of the open document: blockiness (long runs of unbroken text), color, fonts, spacing, contrast and alt text. Color, fonts and spacing are compared with your brand, once you've set one up.</li>
<li><strong>The findings.</strong> A list of the places to look at, left in the document by the AI app you use with <a href="../">Draftsman</a>.</li>
<li><strong>Jump and Skip.</strong> Jump selects the place in the document. Skip marks a finding as skipped.</li>
</ul>
<h2>What the pack adds</h2>
<ul>
<li><strong>Apply.</strong> Makes the correction for you when there is one certain fix: spacing that's off your brand, or a color or font when your brand has just one. If the place has changed since the check, it changes nothing.</li>
<li><strong>Alt text approval.</strong> Your AI app drafts the alt text. You edit it, approve it or reject it, and what you approve goes into the picture. The panel can't reach a picture that floats beside the text, and says so.</li>
<li><strong>Brand corrections.</strong> When your AI app suggests a change to your brand, the panel asks you before it's saved.</li>
</ul>
<h2>Price</h2>
<ul>
<li><strong>One seat:</strong> $149</li>
<li><strong>Ten seats:</strong> $990</li>
</ul>
<p>It's a one-time payment, not a subscription.</p>
<h2>The key</h2>
<p>The pack is unlocked with a key you type into the panel. The key is checked there, on your computer, with no server. It holds an order number, the number of seats and a date, never your name or address.</p>
<h2>What it doesn't do</h2>
<p>The panel and the pack find and fix some problems, not all of them. They don't certify a document, and using them doesn't mean it complies with any law or standard. Low contrast and long unbroken text are pointed out, and fixing them is up to you.</p>
<p>The panel works in Word.</p>
<p><a href="../">About Draftsman</a></p>
</div>`;
}
const DRAFTSMAN_PRIVACY_BODY = `<div class="about">
<h1>Privacy policy</h1>
<p class="meta">Draftsman · Effective January 12, 2027</p>
<p class="lede">Draftsman runs on your computer and sends nothing to me. I don't collect, receive or store any of your information.</p>
<h2>What Draftsman accesses</h2>
<ul>
<li><strong>Your articles on your computer.</strong> It reads and edits the markdown and Word files you point it at.</li>
<li><strong>Google Drive and Google Docs, only if you sign in.</strong> One permission, which Google shows as "See, edit, create, and delete only the specific Google Drive files you use with this app" (<code>${DRAFTSMAN_SCOPE}</code>). Draftsman uses it to:
<ul>
<li>read and edit a Google Doc you picked in Google's file picker, to make the changes you accept;</li>
<li>put a picture into that Doc: it uploads the picture to a "Draftsman images" folder in your Drive, shares it by link just long enough for Google to copy it into the Doc, then takes the share off again, and tells you if that fails;</li>
<li>create a new Google Sheet for each table you turn into a figure, write that table's rows into it, with a chart and a tab that says where the table comes from (the article's file name or, for a Google Doc, the Doc's link, and the table's caption and source), and share it so anyone with the link can view it, which lets readers of your post open it from the table image.</li>
</ul>
It can't see or open any other file in your Drive, and it doesn't ask for or read your name, email address or contacts.</li>
<li><strong>Image sources.</strong> When you search for an image, your search words go from your computer straight to the sources that are on, under each source's own terms. Wikimedia Commons and Pixabay are on unless you turn them off, and Pixabay is searched only if you add a key. Openverse, Pexels, The Cleveland Museum of Art and The Metropolitan Museum of Art are off unless you turn them on. Previews and the pictures you choose are downloaded from the addresses the source gives. Your own API key for a source goes only to that source.</li>
<li><strong>Web pages your article or pictures point to.</strong> The check before publishing asks each site your article links to whether the page is still there; you can have it skip that. If you ask where a picture in your own folder came from, Draftsman opens the page it was saved from and searches the image sources that are on.</li>
</ul>
<h2>How it's used</h2>
<p>Only to do what you ask: lay out your article, edit the Docs you picked, and, if you choose, make its table sheets. Nothing is used for advertising, sold, or used to train AI models. Draftsman has no analytics and no telemetry.</p>
<h2>Where it's stored</h2>
<ul>
<li>Your Google sign-in and any API keys are kept in your operating system's keychain, or in environment variables, which you set yourself or through your AI app's settings. On Windows, Draftsman keeps each one in a file in <code>%LOCALAPPDATA%\\draftsman-keys</code>, encrypted by Windows so that only your account on that computer can open it. Draftsman never writes them to a file unencrypted, and sends them only to Google or the image source they belong to.</li>
<li>Images, credits and provenance records are saved beside your article. For a Google Doc, they're saved in a <code>.draftsman</code> folder in the folder you run Draftsman from, which also holds your settings and your brand profile. Carousels, exported copies and tables saved as files go beside your article. If you have a Word file checked for the side panel, the list of findings is kept inside that file. A search cache, undo history (the text before and after each change, and copies of pictures taken out) and batch plans are kept in Draftsman's cache folder on your computer (<code>~/.cache/draftsman</code> on Linux and macOS, <code>%LOCALAPPDATA%\\draftsman</code> on Windows).</li>
<li>Table sheets and the "Draftsman images" folder live in your own Google Drive, and you own them.</li>
</ul>
<h2>Sharing</h2>
<p>I receive nothing, so I share nothing. Each table sheet Draftsman makes is viewable by anyone who has its link, because that's what lets your readers open it. For a table from a Google Doc, the sheet shows the Doc's link; the Doc's own sharing isn't changed. A picture going into a Doc is shared by link for the moment Google takes to copy it, then unshared. Your AI app asks before each table is turned into a sheet, unless you've turned on automatic changes for tables yourself. Nothing else from Google's APIs is shared with or transferred to anyone.</p>
<p>Draftsman's use and transfer of information received from Google APIs adheres to the <a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>
<h2>Your AI app</h2>
<p>Draftsman's results go to the AI app you run it in, which handles them under its own privacy policy.</p>
<h2>Revoking access and deleting data</h2>
<ul>
<li>Remove Draftsman's Google access at any time at <a href="https://myaccount.google.com/connections">myaccount.google.com/connections</a>. After that it can't reach your Drive.</li>
<li>Delete any table sheet, or the "Draftsman images" folder, in Google Drive, like any other file. Pictures already in a Doc stay in the Doc.</li>
<li>Uninstalling Draftsman doesn't delete what it kept on your computer. To remove that, delete the cache folder, the <code>.draftsman</code> folder, the files it saved beside your articles, and the entries named "draftsman" in your keychain (on Windows, the <code>draftsman-keys</code> folder).</li>
</ul>
<h2>Changes</h2>
<p>If this ever changes, this page will be updated first, with a new effective date.</p>
<h2>Contact</h2>
<p><a href="${DRAFTSMAN_ISSUES}">Open an issue on GitHub</a>.</p>
<p><a href="../">Back to the Draftsman page</a></p>
</div>`;
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
  'August', 'September', 'October', 'November', 'December'];

const CSS = `:root{--ink:#1f2328;--quiet:#5c636a;--line:#d8dadc;--bg:#ffffff;--granite:#4a4f54;--brass:#b8860b;--band:#f5f4f1;--press:#e6e3dc;--edge:#c9ccd0;--stone:#e9e8e5;--brass-hi:#e9c46a;--glow:rgba(184,134,11,.22)}
@media (prefers-color-scheme:dark){:root{--ink:#e6e7e8;--quiet:#a3a8ad;--line:#3a3f44;--bg:#16181a;--granite:#c9ccd0;--brass:#d4a017;--band:#1d2023;--press:#2c3035;--edge:#34383d;--stone:#212427;--brass-hi:#f3d27a;--glow:rgba(212,160,23,.25)}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:18px/1.6 Georgia,"Times New Roman",serif}
header,main,footer{max-width:42rem;margin:0 auto;padding:0 1rem}
header{border-bottom:3px solid var(--brass);padding-top:1rem;padding-bottom:.75rem}
header{padding-top:1.1rem;padding-bottom:.9rem;background:linear-gradient(180deg,var(--stone),var(--bg) 85%);border-image:linear-gradient(90deg,var(--brass),var(--brass-hi) 45%,var(--brass) 70%,var(--brass)) 1}
header{display:flex;align-items:center;justify-content:space-between;gap:.75rem}
header a.home{display:flex;align-items:center;gap:.75rem;min-width:0;color:var(--granite);text-decoration:none}
header nav a{display:inline-flex;align-items:center;min-height:44px;color:var(--granite);text-decoration:none;font:600 .8rem/1 system-ui,sans-serif;letter-spacing:.12em;text-transform:uppercase;border-bottom:2px solid transparent}
header nav a:hover,header nav a[aria-current]{color:var(--brass);border-bottom-color:var(--brass)}
header nav a:focus-visible,footer a:focus-visible{outline:3px solid var(--brass);outline-offset:3px}
header img{display:block;height:40px;width:auto}
.mark{position:relative;display:block;border-radius:3px;overflow:hidden;line-height:0}
.mark::after{content:"";position:absolute;inset:0;background:linear-gradient(105deg,transparent 30%,rgba(255,255,255,.55) 48%,transparent 66%);transform:translateX(-120%);pointer-events:none;animation:sheen 1.4s .35s ease-out both}
header a.home:hover .mark::after{animation:sheen2 1s ease-out}
@keyframes sheen{to{transform:translateX(120%)}}
@keyframes sheen2{from{transform:translateX(-120%)}to{transform:translateX(120%)}}
header span.name{font:400 .95rem/1.2 Georgia,"Times New Roman",serif;letter-spacing:.18em;text-transform:uppercase}
footer{border-top:1px solid var(--line);margin-top:3rem;padding-top:1rem;padding-bottom:2rem;color:var(--quiet);font:.9rem/1.5 system-ui,sans-serif}
h1,h2,h3{font-family:system-ui,sans-serif;color:var(--granite);line-height:1.25}
h1{font-size:2rem;margin:1.5rem 0 .5rem}
a{color:var(--brass)}
img{max-width:100%;height:auto}
@media (max-width:30rem){article img[style*="float"]{float:none!important;display:block;margin:0 auto 1rem!important}}
@media (max-width:40rem){article figure{margin-left:0;margin-right:0}}
a,code{overflow-wrap:break-word}
pre{overflow-x:auto}
.full-size:focus-visible{outline:none}
.full-size:focus-visible img{outline:3px solid var(--brass);outline-offset:3px}
table{border-collapse:collapse;display:block;overflow-x:auto}
th,td{border:1px solid var(--line);padding:.3rem .5rem}
blockquote{border-left:3px solid var(--brass);margin-left:0;padding-left:1rem;color:var(--quiet)}
.meta{color:var(--quiet);font:.95rem/1.4 system-ui,sans-serif}
.list{list-style:none;padding:0}
.list li{position:relative;border:1px solid var(--line);border-radius:8px;padding:.9rem 1rem;margin:0 0 .85rem;background:var(--bg);box-shadow:0 4px 0 var(--edge);transition:transform .12s,box-shadow .12s,background .12s,border-color .12s}
.list li:nth-child(even){background:var(--band)}
.list li:hover{border-color:var(--brass)}
.list li:hover{transform:translateY(-2px);box-shadow:0 6px 0 var(--edge),0 10px 24px var(--glow)}
.list li:active{transform:translateY(4px);box-shadow:0 0 0 var(--edge);background:var(--press)}
.list a{font:600 1.1rem/1.3 system-ui,sans-serif;text-decoration:none}
.list a::after{content:"";position:absolute;inset:0;border-radius:8px}
.list p{margin:.3rem 0 0;color:var(--quiet);font-size:.95rem}
.pager{display:flex;justify-content:space-between;align-items:stretch;gap:1rem;border-top:1px solid var(--line);margin-top:2rem;padding-top:1rem;font:.95rem/1.4 system-ui,sans-serif}
.pager a{flex:1 1 0;max-width:48%;padding:.55rem .85rem;border:1px solid var(--line);border-radius:6px;background:var(--band);color:var(--granite);text-decoration:none;font-weight:600;box-shadow:0 3px 0 var(--edge);transition:transform .06s,box-shadow .06s}
.pager a:hover{border-color:var(--brass);box-shadow:0 3px 0 var(--edge),0 6px 16px var(--glow)}
.pager a:active{transform:translateY(3px);box-shadow:0 0 0 var(--edge);background:var(--press)}
.pager .next{margin-left:auto;text-align:right}
.pager-top{display:flex;justify-content:space-between;gap:.75rem;margin:.25rem 0 1.25rem;font:600 .85rem/1 system-ui,sans-serif}
.pager-top a{padding:.45rem .75rem;border:1px solid var(--line);border-radius:6px;background:var(--band);color:var(--granite);text-decoration:none;box-shadow:0 3px 0 var(--edge);transition:transform .06s,box-shadow .06s}
.pager-top a:hover{border-color:var(--brass);box-shadow:0 3px 0 var(--edge),0 6px 16px var(--glow)}
.pager-top a:active{transform:translateY(3px);box-shadow:0 0 0 var(--edge);background:var(--press)}
.pager-top .next{margin-left:auto}
.pager-top a:focus-visible{outline:3px solid var(--brass);outline-offset:3px}
.pager small{display:block;margin-bottom:.2rem;color:var(--quiet);font-weight:400;font-size:.8rem;letter-spacing:.04em;text-transform:uppercase}
.list a:focus-visible,.pager a:focus-visible{outline:3px solid var(--brass);outline-offset:3px}
main>*,.list li{animation:rise .5s ease-out both}
main>*:nth-child(2){animation-delay:.08s}
main>*:nth-child(3){animation-delay:.16s}
.list li:nth-child(2){animation-delay:.24s}
.list li:nth-child(3){animation-delay:.32s}
.list li:nth-child(n+4){animation-delay:.4s}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
.list li.has-thumb{display:flex;gap:.9rem;align-items:flex-start}
.list li.has-thumb>div{min-width:0}
.thumb{flex:none;display:block;width:72px;height:72px;border-radius:6px;object-fit:cover;border:1px solid var(--edge);box-shadow:0 1px 0 var(--edge)}
.thumb.none{display:flex;align-items:center;justify-content:center;background:linear-gradient(135deg,var(--stone),var(--bg));color:var(--brass);font:600 .8rem/1 Georgia,"Times New Roman",serif;letter-spacing:.12em}
.cover{margin:1.25rem 0 0}
.cover img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:6px;box-shadow:0 2px 0 var(--edge),0 8px 20px var(--glow)}
.pager-top a{min-height:44px;display:inline-flex;align-items:center}
@media (max-width:40rem){.list li p{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}}
@media (max-width:24rem){.thumb{width:56px;height:56px}.list li.has-thumb{gap:.7rem}}
@media (orientation:landscape) and (max-height:500px){.cover img,.hero img,.hero video{max-height:55vh}}
.also{font:.95rem/1.4 system-ui,sans-serif}
.banner{margin:1rem 0 0}.banner img{display:block;width:100%;height:auto}
.hero{margin:1.25rem 0 0;border-radius:4px;overflow:hidden}
.hero img,.hero video{display:block;width:100%;height:auto;aspect-ratio:2.15/1;object-fit:cover;object-position:center 45%}
.hero .still{display:none}
@media (prefers-reduced-motion:reduce){.hero video{display:none}.hero .still{display:block}}
/* Home tagline under the cornerstone: rises in, a brass rule draws under it, then a slow sheen crosses the rule.
   transform and opacity only, so nothing shifts; the reduced-motion rule above shows the finished state. */
.tagline{margin:1rem 0 1.75rem;text-align:center;color:var(--granite);font:italic clamp(1.1rem,1rem + .9vw,1.5rem)/1.35 Georgia,"Times New Roman",serif}
.tagline span{position:relative;display:inline-block;padding:0 .15em .45rem;animation:rise 1s ease-out .2s both}
.tagline span::before,.tagline span::after{content:"";position:absolute;left:0;right:0;bottom:0;height:2px;border-radius:1px}
.tagline span::before{background:linear-gradient(90deg,var(--brass),var(--brass-hi) 50%,var(--brass));transform-origin:left center;animation:rule 1.6s cubic-bezier(.2,.7,.2,1) .8s both}
.tagline span::after{background:linear-gradient(90deg,transparent,rgba(255,255,255,.85),transparent);background-size:30% 100%;background-repeat:no-repeat;opacity:0;animation:glint 9s ease-in-out 3s infinite}
@keyframes rule{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@keyframes glint{0%{opacity:0;background-position:-40% 0}8%{opacity:1}30%{opacity:1;background-position:140% 0}38%,100%{opacity:0;background-position:140% 0}}
.sig{display:block;color:var(--ink);font-style:italic;font-family:Georgia,"Times New Roman",serif}
.about h2{font-size:1.15rem;margin:2rem 0 .5rem;padding-top:1rem;border-top:1px solid var(--line)}
.about .list li p{display:block;overflow:visible}
.about .lede{font-size:1.1rem}
.about .creed{font-style:italic;color:var(--granite)}
.about .elsewhere{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:.75rem;font:600 .95rem/1 system-ui,sans-serif}
.about .elsewhere a{display:inline-flex;align-items:center;min-height:44px;padding:0 1rem;border:1px solid var(--line);border-radius:6px;background:var(--band);color:var(--granite);text-decoration:none;box-shadow:0 3px 0 var(--edge)}
.about .cta{display:inline-flex;align-items:center;min-height:44px;padding:0 1.25rem;border:2px solid var(--brass);border-radius:6px;background:var(--band);color:var(--granite);text-decoration:none;font:600 1rem/1 system-ui,sans-serif;box-shadow:0 3px 0 var(--edge)}
.about .cta:hover{background:var(--press)}
.about .thanks{display:none;padding:.75rem 1rem;border-left:4px solid var(--brass);background:var(--band)}
.about .thanks:target{display:block}
.about .reasons{list-style:none;padding:0;display:grid;gap:.75rem;max-width:22rem}
.about .reasons a{display:flex;align-items:center;min-height:48px;padding:0 1.25rem;border:1px solid var(--line);border-radius:6px;background:var(--band);color:var(--granite);text-decoration:none;font:600 1rem/1.2 system-ui,sans-serif;box-shadow:0 3px 0 var(--edge)}
.about .reasons a:hover{background:var(--press);border-color:var(--brass)}
.about .reasons a:focus-visible{outline:3px solid var(--brass);outline-offset:3px}
.about .cta:focus-visible{outline:3px solid var(--brass);outline-offset:3px}
.about .elsewhere a:hover{border-color:var(--brass);box-shadow:0 3px 0 var(--edge),0 6px 16px var(--glow)}
.about .elsewhere a:active{transform:translateY(3px);box-shadow:0 0 0 var(--edge);background:var(--press)}
.signup{margin:2.5rem 0 0;padding:1rem 1.1rem;border:1px solid var(--line);border-left:3px solid var(--brass);border-radius:4px;background:var(--band);color:var(--ink);font:.95rem/1.5 system-ui,sans-serif}
.signup h2,.signup .signup-h{margin:0 0 .25rem;font:600 1.05rem/1.3 system-ui,sans-serif;color:var(--granite)}
.signup p{margin:0 0 .75rem}
.signup form{display:flex;flex-wrap:wrap;gap:.5rem}
.signup input{flex:1 1 14rem;min-width:0;min-height:44px;padding:0 .75rem;border:1px solid var(--edge);border-radius:6px;background:var(--bg);color:var(--ink);font:1rem system-ui,sans-serif}
.signup button{min-height:44px;padding:0 1.25rem;border:2px solid var(--brass);border-radius:6px;background:var(--band);color:var(--granite);font:600 1rem/1 system-ui,sans-serif;box-shadow:0 3px 0 var(--edge);cursor:pointer}
.signup button:hover{background:var(--press)}
.signup button:active{transform:translateY(3px);box-shadow:0 0 0 var(--edge)}
.signup input:focus-visible,.signup button:focus-visible{outline:3px solid var(--brass);outline-offset:2px}
footer .signup{margin:0 0 1rem}
.comments{margin:2.5rem 0 0;font:.95rem/1.55 system-ui,sans-serif;color:var(--ink)}
.offer{margin:2rem 0 0;padding:1rem 1.1rem;border:1px solid var(--line);border-left:3px solid var(--brass);border-radius:4px;background:var(--band);font:1rem/1.5 system-ui,sans-serif}
.offer a{font-weight:600}
.sig-line{margin:2rem 0 0;font-style:italic;color:var(--granite)}
.comments h2{margin:0 0 .75rem;font:600 1.15rem/1.3 system-ui,sans-serif;color:var(--granite)}
.comments-empty{color:var(--quiet);margin:0 0 1rem}
.comments-items{list-style:none;margin:0 0 1.5rem;padding:0}
.comments-items li{padding:.75rem 0;border-top:1px solid var(--line)}
.comments-by{margin:0 0 .25rem;color:var(--quiet);font-size:.85rem}
.comments-by b{color:var(--ink)}
.comments-body{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}
.comments-form{display:grid;gap:.35rem;padding:1rem 1.1rem;border:1px solid var(--line);border-radius:4px;background:var(--band)}
.comments-form label{font-weight:600;color:var(--granite);margin-top:.35rem}
.comments-form .opt{font-weight:400;color:var(--quiet)}
.comments-form input,.comments-form textarea{min-height:44px;padding:.5rem .75rem;border:1px solid var(--edge);border-radius:6px;background:var(--bg);color:var(--ink);font:1rem/1.45 system-ui,sans-serif}
.comments-form textarea{resize:vertical}
.comments-check{min-height:0;margin-top:.5rem}
.comments-form button{justify-self:start;margin-top:.5rem;min-height:44px;padding:0 1.25rem;border:2px solid var(--brass);border-radius:6px;background:var(--band);color:var(--granite);font:600 1rem/1 system-ui,sans-serif;box-shadow:0 3px 0 var(--edge);cursor:pointer}
.comments-form button:hover{background:var(--press)}
.comments-form button:disabled{opacity:.6;cursor:default}
.comments-form input:focus-visible,.comments-form textarea:focus-visible,.comments-form button:focus-visible{outline:3px solid var(--brass);outline-offset:2px}
.comments-msg{margin:.25rem 0 0;min-height:1.2em;color:var(--granite)}
.comments-msg.bad{color:#b42318}
footer .links{display:block;margin-top:.5rem}
footer .links a{color:var(--quiet)}
.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.count{position:absolute;width:1px;height:1px;opacity:0}
header nav{display:flex;gap:1.1rem;white-space:nowrap}
@media (max-width:40rem){header{flex-wrap:wrap;row-gap:.35rem}header nav{width:100%;justify-content:space-between;gap:.25rem;border-top:1px solid var(--line);padding-top:.15rem}header nav a{font-size:.74rem;letter-spacing:.1em}}
@media (max-width:22rem){header nav a{font-size:.68rem;letter-spacing:.05em}}
.crumbs{max-width:42rem;margin:0 auto;padding:.2rem 1rem;background:var(--band);border-bottom:1px solid var(--line);font:600 .74rem/1.3 system-ui,sans-serif;letter-spacing:.1em;text-transform:uppercase;color:var(--quiet)}
.crumbs a{display:inline-block;padding:.45rem 0;color:var(--granite);text-decoration:none}
.crumbs a:hover{color:var(--brass)}
.crumbs a:focus-visible{outline:3px solid var(--brass);outline-offset:2px}
.crumbs .sep{color:var(--brass);margin:0 .45rem}
.doors .list a{font-size:1.25rem}
.doors .thumb{width:88px;height:88px}
`;
// Changes whenever the stylesheet does, so browsers and the Pages cache
// fetch the new one instead of reusing a stale copy.
const CSS_VERSION = crypto.createHash('sha256').update(CSS).digest('hex').slice(0, 10);

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatDate(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return `${MONTHS[m - 1]} ${d}, ${y}`;
}

function partLabel(part) {
  if (!part) return null;
  if (/^\d+$/.test(part)) return `Part ${Number(part)}`;
  return part.charAt(0).toUpperCase() + part.slice(1);
}

// Numbered parts first in order, then the rest newest first, or oldest
// first for a series whose site/series.json record says "sort": "oldest"
// (Owen, 2026-12-22: the science pieces build on each other). The same order
// drives the Previous / Next links on article pages.
function seriesOrder(sort) {
  return (a, b) => {
    const na = /^\d+$/.test(a.part || '') ? Number(a.part) : null;
    const nb = /^\d+$/.test(b.part || '') ? Number(b.part) : null;
    if (na !== null && nb !== null) return na - nb;
    if (na !== null) return -1;
    if (nb !== null) return 1;
    return sort === 'oldest' ? a.published.localeCompare(b.published) : b.published.localeCompare(a.published);
  };
}

// footerTagline: false on the home page, which shows the tagline under the hero.
// Adds the page title (without the site name) so the GoatCounter dashboard
// lists pages by name, not just path.
function pixelWithTitle(pixel, title) {
  const short = title.replace(new RegExp(`\\s*·\\s*${SITE_NAME.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`), '') || SITE_NAME;
  return `${pixel}&t=${encodeURIComponent(short)}`;
}

// GoatCounter's counter script, pinned to a version whose content GoatCounter
// keeps fixed, and checked with Subresource Integrity so a changed file is
// refused rather than run. Re-hash if the version changes:
//   curl -s https://gc.zgo.at/count.v4.js | openssl dgst -sha384 -binary | base64
const COUNT_JS = 'https://gc.zgo.at/count.v4.js';
const COUNT_JS_SRI = 'sha384-nRw6qfbWyJha9LhsOtSb2YJDyZdKvvCFh0fJYlkquSFjUxp9FVNugbfy8q1jdxI+';

// The counter for one page. count.js runs in the browser so GoatCounter gets
// the visitor's referrer and screen size, which an image can't send. It is
// given the same path and short title the image uses, so GoatCounter's page
// list doesn't split or rename pages. Browsers without JavaScript load the
// <noscript> image instead (never both).
// countQuery: for a page whose ?query should be counted too (goodbye/). With no
// path given, count.js sends the address the visitor is on, query included,
// but only if the page has no canonical link: it would send that instead.
function counter(pixel, title, countQuery = false) {
  const img = pixelWithTitle(pixel, title);
  const u = new URL(img);
  const settings = JSON.stringify(countQuery ? { title: u.searchParams.get('t') } : { path: u.searchParams.get('p'), title: u.searchParams.get('t') });
  return `<script data-goatcounter="${escapeHtml(u.origin + u.pathname)}" data-goatcounter-settings="${escapeHtml(settings)}" async src="${COUNT_JS}" integrity="${COUNT_JS_SRI}" crossorigin="anonymous"></script>
<noscript><img class="count" src="${escapeHtml(img)}" alt="" width="1" height="1"></noscript>
`;
}

// pixel: GoatCounter count URL for this page, or null for no counter.
// current: the menu section this page belongs to; currentIsPage when the page
// is that section's own index. crumbs: [[label, href or null], ...] for the
// breadcrumb band under the header, starting at OAT.
// The link-preview tags (Open Graph and Twitter/X) for a page. image is an
// absolute URL; width and height only when known.
function socialTags({ title, description, canonical, image, imageWidth = null, imageHeight = null, imageAlt = null }) {
  const tags = [
    ['property', 'og:type', 'website'],
    ['property', 'og:site_name', SITE_NAME],
    ['property', 'og:title', title],
    ['property', 'og:description', description],
    ['property', 'og:url', canonical],
    ['property', 'og:image', image],
    ['property', 'og:image:width', image && imageWidth ? String(imageWidth) : null],
    ['property', 'og:image:height', image && imageHeight ? String(imageHeight) : null],
    ['property', 'og:image:alt', image && imageAlt],
    ['name', 'twitter:card', image ? 'summary_large_image' : 'summary'],
    ['name', 'twitter:image', image],
    ['name', 'twitter:image:alt', image && imageAlt],
  ];
  return tags.filter(([, , v]) => v).map(([attr, key, v]) => ({ key, html: `<meta ${attr}="${key}" content="${escapeHtml(v)}">` }));
}

function page({ title, description, canonical, rootPrefix, body, footerTagline = true, image = null, imageWidth = null, imageHeight = null, imageAlt = null, ogTitle = null, current = null, currentIsPage = false, crumbs = null, pixel = null, footerSignup = true, jsonLd = null, scripts = '', noindex = false, countQuery = false }) {
  if (countQuery && canonical) throw new Error(`${title}: a page that counts its query can't have a canonical link`);
  const nav = NAV.map(([id, label, href]) => `<a href="${rootPrefix}${href}"${current === id ? ` aria-current="${currentIsPage ? 'page' : 'true'}"` : ''}>${escapeHtml(label)}</a>`).join('');
  const band = crumbs
    ? `<nav class="crumbs" aria-label="Breadcrumb">${crumbs.map(([label, href]) => (href ? `<a href="${href}">${escapeHtml(label)}</a>` : `<span aria-current="page">${escapeHtml(label)}</span>`)).join('<span class="sep" aria-hidden="true">›</span>')}</nav>\n`
    : '';
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escapeHtml(title)}</title>
${noindex ? '<meta name="robots" content="noindex">\n' : ''}${description ? `<meta name="description" content="${escapeHtml(description)}">\n` : ''}${canonical ? `<link rel="canonical" href="${escapeHtml(canonical)}">\n` : ''}${socialTags({ title: ogTitle || title, description, canonical, image, imageWidth, imageHeight, imageAlt }).map((t) => t.html + '\n').join('')}<link rel="stylesheet" href="${rootPrefix}style.css?v=${CSS_VERSION}">
<link rel="icon" type="image/png" sizes="32x32" href="${rootPrefix}brand/favicon-32.png">
<link rel="apple-touch-icon" href="${rootPrefix}brand/apple-touch-icon.png">
${jsonLd ? `<script type="application/ld+json">${JSON.stringify(jsonLd).replace(/</g, '\\u003c')}</script>\n` : ''}</head>
<body>
<header><a class="home" href="${rootPrefix || './'}"><span class="mark"><img src="${rootPrefix}brand/oat-mark.png" alt="OAT" width="100" height="40"></span><span class="name">${escapeHtml(SITE_NAME)}</span></a><nav aria-label="Site">${nav}</nav></header>
${band}<main>
${body}
</main>
<footer>${footerSignup ? signupForm('footer') + '\n' : ''}${footerTagline ? escapeHtml(TAGLINE) : ''}<span class="sig">${escapeHtml(SIGN_OFF)}</span><span class="links"><a href="${rootPrefix}about/">About</a> · <a href="${rootPrefix || './'}">owensappliedthinking.com</a> · <a href="${LINKEDIN_URL}">LinkedIn</a></span></footer>
${scripts}${pixel ? counter(pixel, title, countQuery) : ''}</body>
</html>
`;
}

// Content-Security-Policy, as a <meta> tag because GitHub Pages can't send
// headers (so frame-ancestors, which only works as a header, is left out).
// Worked out from each finished page: scripts only from this site, the
// pinned GoatCounter script and the page's own inline scripts (by hash);
// requests only to this site, GoatCounter and the https addresses a page's
// own inline script names (Fallacy Detector's Worker). Inline styles are
// allowed only on pages that have them. form-action is left out on purpose:
// the newsletter form posts to Kit, which redirects on to its own pages.
function contentSecurityPolicy(html, counterOrigin) {
  const origin = (u) => (/^https?:\/\//i.test(u || '') ? new URL(u).origin : null);
  const scriptSrc = new Set(["'self'"]);
  const connectSrc = new Set(["'self'"]);
  const styleSrc = new Set(["'self'"]);
  const fontSrc = new Set(["'self'"]);
  const imgSrc = new Set(["'self'", 'data:']);
  if (counterOrigin) { connectSrc.add(counterOrigin); imgSrc.add(counterOrigin); }
  const scriptRe = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
  let m;
  let scriptStyles = false; // a page's own inline script may set styles; the site's data-oat scripts don't
  while ((m = scriptRe.exec(html)) !== null) {
    const attrs = m[1];
    const src = (/\bsrc="([^"]+)"/i.exec(attrs) || [])[1];
    const type = ((/\btype="([^"]+)"/i.exec(attrs) || [])[1] || '').toLowerCase();
    if (src) { const o = origin(src); if (o) scriptSrc.add(o); continue; }
    if (type && !/javascript|module/.test(type)) continue; // data blocks (JSON-LD) never run
    scriptSrc.add(`'sha256-${crypto.createHash('sha256').update(m[2], 'utf8').digest('base64')}'`);
    if (!/\bdata-oat="/i.test(attrs)) scriptStyles = true;
    for (const u of m[2].match(/https:\/\/[a-z0-9.-]+/gi) || []) connectSrc.add(u.toLowerCase());
  }
  // The comments section names its Worker (data-api); comments.js loads Turnstile, which runs in a frame.
  let frameSrc = null;
  const commentsTag = (/<section\b[^>]*\bid="comments"[^>]*>/i.exec(html) || [])[0];
  if (commentsTag) {
    const api = origin((/\bdata-api="([^"]+)"/i.exec(commentsTag) || [])[1]);
    if (api) connectSrc.add(api);
    scriptSrc.add(TURNSTILE_ORIGIN);
    frameSrc = TURNSTILE_ORIGIN;
  }
  for (const t of html.match(/<link\b[^>]*rel="stylesheet"[^>]*>/gi) || []) {
    const o = origin((/\bhref="([^"]+)"/i.exec(t) || [])[1]);
    if (o) styleSrc.add(o);
  }
  if (styleSrc.has('https://fonts.googleapis.com')) fontSrc.add('https://fonts.gstatic.com');
  if (/<style\b/i.test(html) || /\sstyle="/i.test(html) || scriptStyles) styleSrc.add("'unsafe-inline'");
  for (const t of html.match(/<img\b[^>]*>/gi) || []) {
    const o = origin((/\bsrc="([^"]+)"/i.exec(t) || [])[1]);
    if (o) imgSrc.add(o);
  }
  return [
    "default-src 'self'",
    `script-src ${[...scriptSrc].join(' ')}`,
    `style-src ${[...styleSrc].join(' ')}`,
    `font-src ${[...fontSrc].join(' ')}`,
    `img-src ${[...imgSrc].join(' ')}`,
    `connect-src ${[...connectSrc].join(' ')}`,
    ...(frameSrc ? [`frame-src ${frameSrc}`] : []),
    "media-src 'self'",
    "object-src 'none'",
    "base-uri 'self'"
  ].join('; ');
}

// Adds the policy to every page in outDir, right after <meta charset> so it
// covers everything the page loads.
function addSecurityPolicy(outDir, counterOrigin) {
  (function walk(dir) {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, e.name);
      if (e.isDirectory()) { walk(full); continue; }
      if (!e.name.endsWith('.html')) continue;
      const html = fs.readFileSync(full, 'utf8');
      if (/http-equiv="Content-Security-Policy"/i.test(html)) continue;
      const tag = `<meta http-equiv="Content-Security-Policy" content="${escapeHtml(contentSecurityPolicy(html, counterOrigin))}">`;
      const out = html.replace(/(<meta charset="[^"]*">)/i, `$1\n${tag}`);
      if (out === html) throw new Error(`${path.relative(outDir, full)}: no <meta charset> to put the security policy after`);
      fs.writeFileSync(full, out);
    }
  })(outDir);
}

function sizeAttrs(size) {
  return size ? ` width="${size.width}" height="${size.height}"` : '';
}

// LinkedIn warns under 100 characters and search engines cut long ones, so
// descriptions built from names and counts take the first wording that fits.
function firstThatFits(...wordings) {
  return wordings.find((w) => w.length >= 100 && w.length <= 160) || wordings[wordings.length - 1];
}

// A series page's description: the series line plus what's in it, so it
// reads as a full sentence in search results.
function seriesDescription(s, n) {
  const line = s.description.replace(/\.?\s*$/, '.');
  const base = `${s.name}: ${line} ${n} article${n === 1 ? '' : 's'} by ${AUTHOR}`;
  const who = `${base}, a civil engineer and software builder`;
  return firstThatFits(`${who}.`, `${who}, on water, energy and infrastructure.`, `${base}, a civil engineer.`, `${base}.`);
}

// schema.org data for an article page, for search engines.
function articleJsonLd(a, url, image, authorUrl) {
  const data = {
    '@context': 'https://schema.org',
    '@type': 'Article',
    headline: a.title,
    datePublished: a.published,
    author: { '@type': 'Person', name: AUTHOR, ...(authorUrl ? { url: authorUrl } : {}) },
    publisher: { '@type': 'Person', name: AUTHOR }
  };
  if (url) data.mainEntityOfPage = url;
  if (image) data.image = image;
  if (a.description) data.description = a.description;
  return data;
}

function redirectPage(target, canonicalUrl) {
  const t = escapeHtml(target);
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Moved · ${escapeHtml(SITE_NAME)}</title>
<meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0; url=${t}">
${canonicalUrl ? `<link rel="canonical" href="${escapeHtml(canonicalUrl)}">\n` : ''}</head>
<body>
<p>This page has moved to <a href="${t}">${t}</a>.</p>
</body>
</html>
`;
}

// The link-preview tags a short link copies from its target page.
const COPIED_PREVIEW_TAGS = ['og:title', 'og:description', 'og:image', 'og:image:width', 'og:image:height', 'og:image:alt', 'twitter:card', 'twitter:image', 'twitter:image:alt'];
function previewTags(html) {
  const tags = {};
  for (const key of COPIED_PREVIEW_TAGS) {
    const re = new RegExp(`<meta (?:property|name)="${key.replace(/[.:]/g, '\\$&')}" content="([^"]*)">`);
    const m = re.exec(html);
    if (m) tags[key] = m[1]; // still HTML-escaped, as in the target page
  }
  return tags;
}

// A short link's page: a plain meta refresh (no JavaScript) and a Continue
// link, the target's preview tags with this page's own og:url, no canonical
// (so a preview fetcher keeps the short address), noindex and no counter.
function shortLinkPage(target, tags, ownUrl) {
  const t = escapeHtml(target);
  const title = tags['og:title'];
  const meta = COPIED_PREVIEW_TAGS.filter((k) => tags[k] !== undefined)
    .map((k) => `<meta ${k.startsWith('twitter:') ? 'name' : 'property'}="${k}" content="${tags[k]}">`);
  if (ownUrl) meta.push(`<meta property="og:url" content="${escapeHtml(ownUrl)}">`);
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>${title} · ${escapeHtml(SITE_NAME)}</title>
<meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0; url=${t}">
${meta.join('\n')}
</head>
<body>
<p><a href="${t}">Continue to ${title}</a></p>
</body>
</html>
`;
}

// Copies every file under src to the same path in outDir. Each .html file goes
// through addToPage(relPath, html) first; everything else is copied as is.
// Fails if a file is already there, so a static file can't replace a page.
function copyStatic(src, outDir, addToPage) {
  if (!fs.existsSync(src)) return;
  (function walk(dir) {
    for (const e of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      const from = path.join(dir, e.name);
      if (e.isDirectory()) { walk(from); continue; }
      const rel = path.relative(src, from).split(path.sep).join('/');
      const to = path.join(outDir, rel);
      if (fs.existsSync(to)) throw new Error(`static file ${rel} would replace a page the build wrote`);
      if (rel.endsWith('.html')) {
        const html = fs.readFileSync(from, 'utf8');
        if (/<script/i.test(html) && !SCRIPT_EXCEPTIONS.has(rel)) throw new Error(`static page ${rel} has a script; only ${[...SCRIPT_EXCEPTIONS].join(', ')} may (see the rule in README.md)`);
        if (/=\s*["']?\s*javascript:/i.test(html) && !BOOKMARKLET_PAGES.has(rel)) throw new Error(`static page ${rel} has a javascript: link; only ${[...BOOKMARKLET_PAGES].join(', ')} may (see the rule in README.md)`);
        writeFile(outDir, rel, addToPage(rel, html));
      } else {
        fs.mkdirSync(path.dirname(to), { recursive: true });
        fs.copyFileSync(from, to);
      }
    }
  })(src);
}

function writeFile(outDir, relPath, content) {
  const full = path.join(outDir, relPath);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, content);
}

// options: { series: Map from readSeries, baseUrl: 'https://owensappliedthinking.com/', goatcounter: 'code', fetchImpl }
// Refuses a non-empty output directory, so stale pages from an earlier
// build can never survive an unpublish.
async function writeSite(articles, outDir, options = {}) {
  if (fs.existsSync(outDir) && fs.readdirSync(outDir).length > 0) {
    throw new Error(`output directory ${outDir} is not empty`);
  }
  const series = options.series || new Map([[DEFAULT_SERIES, { id: DEFAULT_SERIES, name: 'Vectors', description: '', order: 1000 }]]);
  // Whether Draftsman 1.0 is out: one setting for every page that says so.
  const released = options.draftsmanReleased === true;
  const baseUrl = options.baseUrl ? options.baseUrl.replace(/\/?$/, '/') : null;
  const basePath = baseUrl ? new URL(baseUrl).pathname : '/';
  const canonical = (rel) => (baseUrl ? baseUrl + rel : null);
  // Every page written with a canonical address is listed in sitemap.xml.
  // Moved pages (redirectPage) and 404.html have none, so they stay out.
  const listed = [];
  const sitePage = (opts) => {
    if (opts.canonical && !listed.includes(opts.canonical)) listed.push(opts.canonical);
    if (!opts.image && baseUrl) {
      const og = (opts.canonical && OG_PAGES[opts.canonical.slice(baseUrl.length)]) || OG_DEFAULT;
      opts = { ...opts, image: baseUrl + og.file, imageWidth: og.width, imageHeight: og.height };
    }
    return page(opts);
  };
  // Visitor counter: GoatCounter's count.js plus a no-JavaScript image fallback; no cookies.
  const code = options.goatcounter || null;
  if (code && !/^[a-z0-9-]+$/.test(code)) throw new Error(`bad GoatCounter code: ${code}`);
  const pixel = (rel) => (code ? `https://${code}.goatcounter.com/count?p=${encodeURI('/' + rel)}` : null);
  // Comments on article pages: on only when both the Worker address and the Turnstile site key are set.
  const comments = options.comments && options.comments.api && options.comments.sitekey ? options.comments : null;
  if (comments) {
    if (!/^https:\/\/[a-z0-9.-]+$/i.test(comments.api)) throw new Error(`bad comments Worker address: ${comments.api}`);
    if (!/^[0-9A-Za-z_-]{10,100}$/.test(comments.sitekey)) throw new Error(`bad Turnstile site key: ${comments.sitekey}`);
  }

  const problems = [];
  for (const a of articles) {
    if (!series.has(a.series)) problems.push(`${a.tag}: series "${a.series}" is not in site/series.json`);
    else if (RESERVED_IDS.has(a.series)) problems.push(`${a.tag}: series id "${a.series}" is taken by a site section; pick another`);
    else if (a.series === LIFE_STORIES_SERIES && a.slug === LIFE_STORIES_SLUG) problems.push(`${a.tag}: slug "${LIFE_STORIES_SLUG}" is the life stories page's address; pick another`);
    else if (/^w\d+$/.test(a.series)) problems.push(`${a.tag}: series id "${a.series}" looks like a carousel short link (/wN/); pick another`);
  }
  if (problems.length) throw new GateError(problems);

  // Group and order.
  const bySeries = new Map();
  for (const a of articles) {
    if (!bySeries.has(a.series)) bySeries.set(a.series, []);
    bySeries.get(a.series).push(a);
  }
  for (const [id, list] of bySeries) list.sort(seriesOrder((series.get(id) || {}).sort));
  const shownSeries = [...bySeries.keys()]
    .map((id) => series.get(id))
    .sort((x, y) => x.order - y.order || x.name.localeCompare(y.name));

  // Render article bodies; links between published articles become site links.
  const bySubstackSlug = new Map();
  for (const a of articles) {
    const m = a.substackUrl && /\/p\/([A-Za-z0-9-]+)/.exec(a.substackUrl);
    if (m) bySubstackSlug.set(m[1].toLowerCase(), a);
  }
  const rendered = new Map();
  for (const a of articles) {
    const { html, problems: p } = renderBody(a, {
      bySubstackSlug,
      linkTo: (t) => `../../${t.series}/${t.slug}/`
    });
    problems.push(...p);
    rendered.set(a, html);
  }
  if (problems.length) throw new GateError(problems);

  fs.mkdirSync(outDir, { recursive: true });
  // Covers (header `cover:`) are copied like any other image.
  const coverPages = articles.filter((a) => a.cover).map((a) => ({ html: `<img src="${escapeHtml(a.cover)}">` }));
  const imageMap = await copyImages([...[...rendered.values()].map((html) => ({ html })), ...coverPages], outDir, options.fetchImpl, options.retryDelaysMs);
  const coverOf = (a) => (a && a.cover ? imageMap.get(a.cover) : null);
  // A small square on a list card: the cover, or a plain OAT tile.
  const thumb = (local, rootPrefix) => (local
    ? `<img class="thumb" src="${rootPrefix}${local}" alt="" width="72" height="72" loading="lazy">`
    : '<span class="thumb none" aria-hidden="true">OAT</span>');

  writeFile(outDir, 'style.css', CSS);
  if (comments) writeFile(outDir, 'comments.js', COMMENTS_JS);
  fs.mkdirSync(path.join(outDir, 'brand'), { recursive: true });
  for (const f of BRAND_FILES) fs.copyFileSync(path.join(BRAND_SRC, f), path.join(outDir, 'brand', f));
  // The home page cornerstone's variants: every file in brand/cornerstone/ (lib/cornerstone.js).
  const corner = cornerstone.loadCornerstone(options.cornerstoneDir);
  fs.mkdirSync(path.join(outDir, 'brand', 'cornerstone'), { recursive: true });
  for (const f of corner.files) fs.copyFileSync(path.join(corner.dir, f), path.join(outDir, 'brand', 'cornerstone', f));

  // Home: the OAT front door, one card for each part of the site.
  const total = articles.length;
  const firstCover = shownSeries.map((x) => coverOf(bySeries.get(x.id).find((a) => a.cover))).find(Boolean);
  const doors = [
    `<li class="has-thumb">${thumb(firstCover, '')}<div><a href="${WRITING}/">Writing</a><p>${escapeHtml(andList(shownSeries.map((x) => x.name)))} · ${total} article${total === 1 ? '' : 's'}</p></div></li>`,
    `<li class="has-thumb"><img class="thumb" src="brand/search-grid-icon.png" alt="" width="72" height="72" loading="lazy"><div><a href="tools/">Free tools</a><p>${andList(FREE_TOOLS.map((t) => t.short))} · ${FREE_TOOLS.length} tools</p></div></li>`,
    '<li class="has-thumb"><span class="thumb none" aria-hidden="true">OAT</span><div><a href="products/">Products</a><p>Coming soon</p></div></li>'
  ].join('\n');
  writeFile(outDir, 'index.html', sitePage({
    title: SITE_NAME,
    description: HOME_DESCRIPTION,
    footerTagline: false,
    canonical: canonical(''),
    pixel: pixel(''),
    rootPrefix: '',
    body: `<h1 class="visually-hidden">${escapeHtml(SITE_NAME)}</h1>\n${cornerstone.heroHtml(corner.variants)}\n<p class="tagline"><span>${escapeHtml(TAGLINE)}</span></p>\n<div class="doors"><ul class="list">\n${doors}\n</ul></div>`
  }));

  // Writing index: one card per series.
  const seriesCards = shownSeries.map((x) => {
    const n = bySeries.get(x.id).length;
    const first = bySeries.get(x.id).find((a) => a.cover);
    return `<li class="has-thumb">${thumb(coverOf(first), '../')}<div><a href="${x.id}/">${escapeHtml(x.name)}</a><p>${escapeHtml(x.description)} · ${n} article${n === 1 ? '' : 's'}</p></div></li>`;
  }).join('\n');
  writeFile(outDir, `${WRITING}/index.html`, sitePage({
    title: `Writing · ${SITE_NAME}`,
    description: firstThatFits(
      `Every article on ${SITE_NAME}, by series: ${andList(shownSeries.map((x) => x.name))}. Essays by a civil engineer on how things actually work.`,
      `Every article on ${SITE_NAME}, by series. Essays by a civil engineer on how things actually work.`),
    canonical: canonical(`${WRITING}/`),
    pixel: pixel(`${WRITING}/`),
    rootPrefix: '../',
    current: 'writing',
    currentIsPage: true,
    crumbs: [['OAT', '../'], ['Writing', null]],
    body: `<h1>Writing</h1>\n<ul class="list">\n${seriesCards}\n</ul>`
  }));

  // Series pages.
  for (const s of shownSeries) {
    const items = bySeries.get(s.id).map((a) => {
      const label = partLabel(a.part);
      const desc = a.description || firstParagraph(a.body);
      return `<li class="has-thumb">${thumb(coverOf(a), '../../')}<div><a href="${a.slug}/">${escapeHtml(a.title)}</a><p>${label ? `${escapeHtml(label)} · ` : ''}${formatDate(a.published)}${desc ? ` · ${escapeHtml(desc)}` : ''}</p></div></li>`;
    }).join('\n');
    writeFile(outDir, `${WRITING}/${s.id}/index.html`, sitePage({
      title: `${s.name} · ${SITE_NAME}`,
      description: seriesDescription(s, bySeries.get(s.id).length),
      canonical: canonical(`${WRITING}/${s.id}/`),
      pixel: pixel(`${WRITING}/${s.id}/`),
      rootPrefix: '../../',
      current: 'writing',
      crumbs: [['OAT', '../../'], ['Writing', '../'], [s.name, null]],
      body: `<h1>${escapeHtml(s.name)}</h1>\n<p class="meta">${escapeHtml(s.description)}</p>\n<ul class="list">\n${items}\n</ul>${s.id === LIFE_STORIES_SERIES ? `\n<p class="offer">Would you like your own family's stories kept? I sit with a parent or grandparent and write their life story. <a href="${LIFE_STORIES_SLUG}/">Here's how it works</a>.</p>` : ''}`
    }));
  }

  // Life stories and family history (see LIFE_STORIES_SERIES above).
  if (series.has(LIFE_STORIES_SERIES)) {
    const fam = series.get(LIFE_STORIES_SERIES);
    const stories = bySeries.get(LIFE_STORIES_SERIES) || [];
    const rel = `${WRITING}/${LIFE_STORIES_SERIES}/${LIFE_STORIES_SLUG}/`;
    writeFile(outDir, `${rel}index.html`, sitePage({
      title: `${LIFE_STORIES_TITLE} · ${SITE_NAME}`,
      ogTitle: LIFE_STORIES_TITLE,
      description: LIFE_STORIES_DESCRIPTION,
      canonical: canonical(rel),
      pixel: pixel(rel),
      rootPrefix: '../../../',
      current: 'writing',
      crumbs: [['OAT', '../../../'], ['Writing', '../../'], ...(stories.length ? [[fam.name, '../']] : []), ['Life stories', null]],
      body: `${lifeStoriesBody(stories)}\n${comments ? noteSection(comments, rel.replace(/\/$/, '')) : '<p class="comments-empty">The note box isn\'t switched on yet.</p>'}\n<p class="sig-line">Owen Corpening, Buda, Texas</p>`,
      scripts: comments ? `<script src="../../../comments.js?v=${COMMENTS_JS_VERSION}" defer></script>\n` : ''
    }));
  }

  // Article pages.
  for (const s of shownSeries) {
    const list = bySeries.get(s.id);
    list.forEach((a, i) => {
      const prev = list[i - 1];
      const next = list[i + 1];
      const label = partLabel(a.part);
      const meta = [formatDate(a.published), `<a href="../">${escapeHtml(s.name)}</a>`, label ? escapeHtml(label) : null]
        .filter(Boolean).join(' · ');
      const also = [
        a.substackUrl ? `<a href="${escapeHtml(a.substackUrl)}">Substack</a>` : null,
        a.linkedinUrl ? `<a href="${escapeHtml(a.linkedinUrl)}">LinkedIn</a>` : null
      ].filter(Boolean);
      const tool = TOOL_OF_ARTICLE[`${s.id}/${a.slug}`];
      const pager = (prev || next)
        ? `<nav class="pager">${prev ? `<a class="prev" href="../${prev.slug}/"><small>← Previous</small>${escapeHtml(prev.title)}</a>` : ''}${next ? `<a class="next" href="../${next.slug}/"><small>Next →</small>${escapeHtml(next.title)}</a>` : ''}</nav>`
        : '';
      const cover = coverOf(a);
      const coverSize = cover ? imageMap.sizes.get(cover) : null;
      const html = pointAtCopies(linkFullSize(rendered.get(a), imageMap, '../../../', cover), imageMap, '../../../');
      // Every article with a neighbour gets the compact pair under the date line,
      // so the buttons never seem to vanish while paging through a series.
      const topPager = (prev || next)
        ? `<nav class="pager-top" aria-label="Previous and next">${prev ? `<a class="prev" href="../${prev.slug}/" title="${escapeHtml(prev.title)}">← Previous</a>` : ''}${next ? `<a class="next" href="../${next.slug}/" title="${escapeHtml(next.title)}">Next →</a>` : ''}</nav>\n`
        : '';
      // A cover that the article already shows (same image file) is not
      // repeated above the title; it still appears on the cards.
      const coverOnTop = cover && !html.includes(`src="../../../${cover}"`);
      writeFile(outDir, `${WRITING}/${s.id}/${a.slug}/index.html`, sitePage({
        title: `${a.title} · ${SITE_NAME}`,
        ogTitle: a.title,
        description: a.description || firstParagraph(a.body),
        canonical: canonical(`${WRITING}/${s.id}/${a.slug}/`),
        pixel: pixel(`${WRITING}/${s.id}/${a.slug}/`),
        image: cover && baseUrl ? baseUrl + cover : null,
        imageWidth: coverSize && coverSize.width,
        imageHeight: coverSize && coverSize.height,
        imageAlt: cover && a.coverAlt,
        jsonLd: articleJsonLd(a, canonical(`${WRITING}/${s.id}/${a.slug}/`), cover && baseUrl ? baseUrl + cover : null, canonical('about/')),
        rootPrefix: '../../../',
        current: 'writing',
        crumbs: [['OAT', '../../../'], ['Writing', '../../'], [s.name, '../']],
        body: `<article>\n${coverOnTop ? `<figure class="cover"><img src="../../../${cover}" alt="${escapeHtml(a.coverAlt || '')}"${sizeAttrs(coverSize)}></figure>\n` : ''}<h1>${escapeHtml(a.title)}</h1>\n<p class="meta">${meta}</p>\n${topPager}${html}\n</article>\n${tool ? `<p class="also">The tool: <a href="../../../${tool.href}">${tool.name}</a>, free.</p>\n` : ''}${also.length ? `<p class="also">Also on ${also.join(' and ')}.</p>\n` : ''}${signupForm('article')}\n${comments ? commentsSection(comments, `${WRITING}/${s.id}/${a.slug}`) + '\n' : ''}${pager}`,
        scripts: comments ? `<script src="../../../comments.js?v=${COMMENTS_JS_VERSION}" defer></script>\n` : '',
        footerSignup: false
      }));
    });
  }

  // Old addresses: writing sat at the site root (/<series>/<slug>/) until
  // 2026-11-22, and some series had older ids (LEGACY_SERIES, an article's
  // formerSeries). Each old address gets a plain HTML redirect page, so links
  // shared before a move keep working. No JavaScript.
  const toWriting = (rel) => [`${WRITING}/${rel}`, canonical(`${WRITING}/${rel}`)];
  const redirect = (from, rel, depth) => {
    const [target, canon] = toWriting(rel);
    writeFile(outDir, `${from}index.html`, redirectPage('../'.repeat(depth) + target, canon));
  };
  for (const s of shownSeries) {
    redirect(`${s.id}/`, `${s.id}/`, 1);
    for (const a of bySeries.get(s.id)) redirect(`${s.id}/${a.slug}/`, `${s.id}/${a.slug}/`, 2);
  }
  for (const [oldId, newId] of LEGACY_SERIES) {
    if (!bySeries.has(newId) || series.has(oldId)) continue;
    redirect(`${oldId}/`, `${newId}/`, 1);
    for (const a of bySeries.get(newId)) redirect(`${oldId}/${a.slug}/`, `${newId}/${a.slug}/`, 2);
  }
  // Articles moved to another series (e.g. /family/x/ -> /writing/science/x/).
  // A former series left with no articles redirects to the Writing index.
  const shown = new Set(shownSeries.map((s) => s.id));
  for (const a of articles) {
    const from = new Set(a.formerSeries || []);
    for (const [oldId, newId] of LEGACY_SERIES) if (from.has(newId)) from.add(oldId);
    for (const oldId of from) {
      if (shown.has(oldId) && bySeries.get(oldId).some((b) => b.slug === a.slug)) continue;
      if (!fs.existsSync(path.join(outDir, oldId, 'index.html'))) redirect(`${oldId}/`, '', 1);
      redirect(`${oldId}/${a.slug}/`, `${a.series}/${a.slug}/`, 2);
    }
  }

  // Carousel short links (Owen, 2026-12-17): /wN/ forwards to water series
  // Part N with ?utm_campaign=linkedin-carousel, so a reader typing the
  // address from a LinkedIn carousel lands on the part and GoatCounter counts
  // the visit as a campaign. Only published parts get one. The page has no
  // counter (only the article visit counts), is noindex, and stays out of
  // sitemap.xml. It carries the part's link-preview tags with its own og:url
  // and no canonical, like the SHORT_LINKS pages.
  const shortLinks = new Map();
  for (const a of bySeries.get(CAROUSEL_SERIES) || []) {
    const m = /^part-0*(\d+)(?:-|$)/.exec(a.slug);
    if (!m) continue;
    const from = `w${m[1]}/`;
    if (shortLinks.has(from)) throw new GateError([`${a.tag}: ${from} is already ${shortLinks.get(from).slug}`]);
    shortLinks.set(from, a);
    // Same page as a SHORT_LINKS entry: the part's preview tags with this
    // page's own og:url, so a pasted /wN/ keeps its address (and tag) in a
    // LinkedIn preview instead of following through to the part's canonical.
    const rel = `${WRITING}/${CAROUSEL_SERIES}/${a.slug}/`;
    const tags = previewTags(fs.readFileSync(path.join(outDir, rel, 'index.html'), 'utf8'));
    if (!tags['og:title']) tags['og:title'] = escapeHtml(a.title);
    writeFile(outDir, `${from}index.html`, shortLinkPage(`../${rel}?utm_campaign=${CAROUSEL_CAMPAIGN}`, tags, canonical(from)));
  }

  // About: fixed wording from oat-standards, no article content.
  writeFile(outDir, 'about/index.html', sitePage({
    title: `About · ${SITE_NAME}`,
    description: ABOUT_DESCRIPTION,
    canonical: canonical('about/'),
    pixel: pixel('about/'),
    rootPrefix: '../',
    current: 'about',
    currentIsPage: true,
    body: aboutBody(released)
  }));

  // Free tools index.
  writeFile(outDir, 'tools/index.html', sitePage({
    title: `Free tools · ${SITE_NAME}`,
    description: `Free software by Owen Corpening: ${andList(FREE_TOOLS.map((t) => t.short))}.`,
    canonical: canonical('tools/'),
    pixel: pixel('tools/'),
    rootPrefix: '../',
    current: 'tools',
    currentIsPage: true,
    crumbs: [['OAT', '../'], ['Free tools', null]],
    body: `${PRODUCT_ROW}\n<h1>Free tools</h1>\n${toolsList('../', true, released)}\n${supportLine('one of these tools')}`
  }));

  // Products: nothing for sale yet.
  writeFile(outDir, 'products/index.html', sitePage({
    title: `Products · ${SITE_NAME}`,
    description: PRODUCTS_DESCRIPTION,
    canonical: canonical('products/'),
    pixel: pixel('products/'),
    rootPrefix: '../',
    current: 'products',
    currentIsPage: true,
    crumbs: [['OAT', '../'], ['Products', null]],
    body: '<h1>Products</h1>\n<p class="meta">Coming soon.</p>'
  }));

  // Search Grid extension: support page and privacy policy (fixed URLs).
  writeFile(outDir, 'tools/search-grid/index.html', sitePage({
    title: `Search Grid & Recency Filter for YouTube · ${SITE_NAME}`,
    description: 'Free Chrome extension: YouTube™ search results as a grid you size. Hide old videos, filter by length and views, and sort by newest or most viewed.',
    canonical: canonical('tools/search-grid/'),
    pixel: pixel('tools/search-grid/'),
    rootPrefix: '../../',
    current: 'tools',
    crumbs: [['OAT', '../../'], ['Free tools', '../'], ['Search Grid', null]],
    body: SEARCH_GRID_BODY
  }));
  writeFile(outDir, 'tools/search-grid/privacy/index.html', sitePage({
    title: `Privacy policy · Search Grid & Recency Filter for YouTube · ${SITE_NAME}`,
    description: 'Privacy policy for the Search Grid & Recency Filter browser extension: it collects no personal information and sends nothing anywhere.',
    canonical: canonical('tools/search-grid/privacy/'),
    pixel: pixel('tools/search-grid/privacy/'),
    rootPrefix: '../../../',
    current: 'tools',
    crumbs: [['OAT', '../../../'], ['Free tools', '../../'], ['Search Grid', '../'], ['Privacy', null]],
    body: SEARCH_GRID_PRIVACY_BODY.replace('COMMENTS_PRIVACY', comments
      ? ' Article pages also run the site\'s own comments script, which shows approved comments and sends a comment you post (your name, the email address if you give one, and the text) to the site\'s comments service, where it waits for approval. The email address is never shown. It loads Cloudflare Turnstile, a check that you\'re not a bot, only once you start filling in the comment form.'
      : '')
  }));

  // Feedback and goodbye pages of the Chrome extensions (fixed URLs, see
  // FEEDBACK_TOOLS). goodbye/ has no canonical link, so that its ?reason= is
  // counted; that also keeps it out of the sitemap.
  for (const t of FEEDBACK_TOOLS) {
    const crumbs = [['OAT', '../../../'], ['Free tools', '../../']];
    // The tool's page is written above, or is a static one, copied further down.
    if ([outDir, STATIC_SRC].some((dir) => fs.existsSync(path.join(dir, `tools/${t.id}/index.html`)))) crumbs.push([t.name, '../']);
    const common = { rootPrefix: '../../../', current: 'tools' };
    writeFile(outDir, `tools/${t.id}/feedback/index.html`, sitePage({
      ...common,
      title: `${t.name} feedback · ${SITE_NAME}`,
      description: `Tell Owen Corpening what works, what doesn't and what you wish the free ${t.name} browser extension did, on GitHub or LinkedIn.`,
      canonical: canonical(`tools/${t.id}/feedback/`),
      pixel: pixel(`tools/${t.id}/feedback/`),
      crumbs: [...crumbs, ['Feedback', null]],
      body: feedbackBody(t)
    }));
    writeFile(outDir, `tools/${t.id}/goodbye/index.html`, sitePage({
      ...common,
      title: `${t.name} removed · ${SITE_NAME}`,
      description: `${t.name} has been removed from your browser. If you have a second, one tap says why. No form, no cookies and no personal data.`,
      noindex: true,
      countQuery: true,
      footerSignup: false, // the page says it has no form
      pixel: pixel(`tools/${t.id}/goodbye/`),
      crumbs: [...crumbs, ['Goodbye', null]],
      body: goodbyeBody(t)
    }));
  }

  // OAT stats OAuth app: home page and privacy policy (fixed URLs, linked from
  // Google's consent-screen Branding). Not in the Free tools list.
  writeFile(outDir, 'tools/oat-stats/index.html', sitePage({
    title: `OAT stats · ${SITE_NAME}`,
    description: 'OAT stats: a personal, read-only tool that downloads the Chrome Web Store statistics for the Search Grid extension and charts them on a private dashboard.',
    canonical: canonical('tools/oat-stats/'),
    pixel: pixel('tools/oat-stats/'),
    rootPrefix: '../../',
    current: 'tools',
    crumbs: [['OAT', '../../'], ['Free tools', '../'], ['OAT stats', null]],
    body: OAT_STATS_BODY
  }));
  writeFile(outDir, 'tools/oat-stats/privacy/index.html', sitePage({
    title: `Privacy policy · OAT stats · ${SITE_NAME}`,
    description: 'Privacy policy for OAT stats: read-only access to aggregate Chrome Web Store totals for one extension, kept private and shared with no one.',
    canonical: canonical('tools/oat-stats/privacy/'),
    pixel: pixel('tools/oat-stats/privacy/'),
    rootPrefix: '../../../',
    current: 'tools',
    crumbs: [['OAT', '../../../'], ['Free tools', '../../'], ['OAT stats', '../'], ['Privacy', null]],
    body: OAT_STATS_PRIVACY_BODY
  }));

  // Draftsman: home page and privacy policy of its Google OAuth client (fixed
  // URLs, linked from Google's consent-screen Branding). In Free tools since 2026-12-20.
  writeFile(outDir, 'tools/draftsman/index.html', sitePage({
    title: `Draftsman · ${SITE_NAME}`,
    description: 'Draftsman: a free tool that takes a markdown, Word or Google Docs draft to a publish-ready post, with licensed images, figures and pull quotes.',
    canonical: canonical('tools/draftsman/'),
    pixel: pixel('tools/draftsman/'),
    rootPrefix: '../../',
    current: 'tools',
    crumbs: [['OAT', '../../'], ['Free tools', '../'], ['Draftsman', null]],
    body: draftsmanBody(released, Boolean(packLinks(options.packLinks)))
  }));
  writeFile(outDir, 'tools/draftsman/privacy/index.html', sitePage({
    title: `Privacy policy · Draftsman · ${SITE_NAME}`,
    description: 'Privacy policy for Draftsman: it runs on your computer, opens only the Google Docs you pick and the Drive files it creates, and sends nothing to its author.',
    canonical: canonical('tools/draftsman/privacy/'),
    pixel: pixel('tools/draftsman/privacy/'),
    rootPrefix: '../../../',
    current: 'tools',
    crumbs: [['OAT', '../../../'], ['Free tools', '../../'], ['Draftsman', '../'], ['Privacy', null]],
    body: DRAFTSMAN_PRIVACY_BODY
  }));

  // The Accessibility and Brand Pack for Draftsman's Word panel (see draftsmanPackBody).
  writeFile(outDir, 'tools/draftsman/accessibility-pack/index.html', sitePage({
    title: `Accessibility and Brand Pack · Draftsman · ${SITE_NAME}`,
    description: packLinks(options.packLinks)
      ? "A paid add-on for Draftsman's side panel in Word: one-click corrections, alt text you approve and brand corrections. The check itself is free."
      : "Not on sale yet: an add-on for Draftsman's side panel in Word, with one-click corrections, alt text you approve and brand corrections.",
    canonical: canonical('tools/draftsman/accessibility-pack/'),
    pixel: pixel('tools/draftsman/accessibility-pack/'),
    rootPrefix: '../../../',
    current: 'tools',
    crumbs: [['OAT', '../../../'], ['Free tools', '../../'], ['Draftsman', '../'], ['Accessibility and Brand Pack', null]],
    body: draftsmanPackBody(packLinks(options.packLinks), released)
  }));

  // Cheatsheets extension page (fixed URL: the extension's homepage).
  writeFile(outDir, 'tools/cheatsheets/index.html', sitePage({
    title: `Cheatsheets for VS Code · ${SITE_NAME}`,
    description: 'Free VS Code extension: your own Markdown and HTML cheatsheets in the secondary sidebar, from a folder you choose, updated as you edit them.',
    canonical: canonical('tools/cheatsheets/'),
    pixel: pixel('tools/cheatsheets/'),
    rootPrefix: '../../',
    current: 'tools',
    crumbs: [['OAT', '../../'], ['Free tools', '../'], ['Cheatsheets', null]],
    body: CHEATSHEETS_BODY
  }));

  // Not found: served at any depth, so it uses absolute paths and lists nothing.
  writeFile(outDir, '404.html', sitePage({
    title: `Not found · ${SITE_NAME}`,
    description: NOT_FOUND_DESCRIPTION,
    canonical: null,
    rootPrefix: basePath,
    body: `<h1>Page not found</h1>\n<p><a href="${escapeHtml(basePath)}">Go to the home page</a></p>`
  }));

  // Static pages and files, copied through (see STATIC_SRC).
  copyStatic(STATIC_SRC, outDir, (rel, html) => {
    if (UNTOUCHED_PAGES.has(rel)) {
      if (!/<meta http-equiv="Content-Security-Policy" content="default-src 'none';/.test(html)) throw new Error(`static page ${rel} is copied as it is, so it needs its own Content-Security-Policy`);
      return html;
    }
    const url = rel.replace(/(^|\/)index\.html$/, '$1');
    const title = (/<title>([^<]*)<\/title>/.exec(html) || [])[1] || SITE_NAME;
    const canon = canonical(url);
    if (canon) {
      if (!listed.includes(canon)) listed.push(canon);
      html = html.replace('</head>', `<link rel="canonical" href="${escapeHtml(canon)}">\n</head>`);
    }
    // Link-preview tags the page doesn't already have (its own og:title and
    // og:description win), with this page's preview image or the default.
    if (baseUrl) {
      const og = OG_PAGES[url] || OG_DEFAULT;
      const description = (/<meta name="description" content="([^"]*)"/.exec(html) || [])[1];
      const missing = socialTags({ title, description, canonical: canon, image: baseUrl + og.file, imageWidth: og.width, imageHeight: og.height })
        .filter((t) => !new RegExp(`(property|name)="${t.key.replace(/[.:]/g, '\\$&')}"`).test(html));
      if (missing.length) html = html.replace('</head>', missing.map((t) => t.html).join('\n') + '\n</head>');
    }
    // The site's favicon, for a static page that doesn't set its own.
    if (!/<link\b[^>]*rel="(shortcut )?icon"/i.test(html)) {
      const up = '../'.repeat(url.split('/').filter(Boolean).length);
      html = html.replace('</head>', `<link rel="icon" type="image/png" sizes="32x32" href="${up}brand/favicon-32.png">\n<link rel="apple-touch-icon" href="${up}brand/apple-touch-icon.png">\n</head>`);
    }
    const px = pixel(url);
    if (px) {
      const at = html.lastIndexOf('</body>');
      html = html.slice(0, at) + counter(px, title) + html.slice(at);
    }
    return html;
  });
  for (const [from, to] of MOVED_STATIC) {
    const depth = from.split('/').filter(Boolean).length;
    writeFile(outDir, `${from}index.html`, redirectPage('../'.repeat(depth) + to, canonical(to)));
  }

  // Short links (options.shortLinks, set in build-site.js): /<name>/ forwards
  // to a page this build wrote, tagged with a campaign. Written after every
  // other page, so the target's link-preview tags can be copied from it.
  for (const link of options.shortLinks || []) {
    const { name, target, campaign } = link;
    if (!/^[a-z0-9][a-z0-9-]*$/.test(name || '')) throw new Error(`short link: bad name ${JSON.stringify(name)}`);
    if (!/^[a-z0-9_-]+$/i.test(campaign || '')) throw new Error(`short link /${name}/: bad campaign ${JSON.stringify(campaign)}`);
    if (!/^([a-z0-9-]+\/)+$/.test(target || '')) throw new Error(`short link /${name}/: target must be a site path like tools/offprint/, not ${JSON.stringify(target)}`);
    if (fs.existsSync(path.join(outDir, name))) throw new Error(`short link /${name}/: that address is already a page or folder`);
    const targetFile = path.join(outDir, target, 'index.html');
    if (!fs.existsSync(targetFile)) throw new Error(`short link /${name}/: target /${target} is not a page in this build`);
    const tags = previewTags(fs.readFileSync(targetFile, 'utf8'));
    if (!tags['og:title']) throw new Error(`short link /${name}/: target /${target} has no og:title to copy`);
    writeFile(outDir, `${name}/index.html`, shortLinkPage(`../${target}?utm_campaign=${campaign}`, tags, canonical(`${name}/`)));
  }

  // Sitemap: the site's own pages at their canonical addresses (https, no
  // www, trailing slash), so search engines don't have to find them through
  // redirects. robots.txt only works at a host's root, so it's written (and
  // points at the sitemap) only when the site is served from the root. The
  // same goes for the IndexNow key file (options.indexNowKey, see indexnow.js).
  // options.lastmodOf (lib/lastmod.js) gives each page's date; without it the
  // pages are listed with no date rather than a made-up one.
  if (baseUrl) {
    const urls = listed.map((u) => {
      const file = `${u.slice(baseUrl.length)}index.html`;
      const day = options.lastmodOf ? options.lastmodOf(file, fs.readFileSync(path.join(outDir, file), 'utf8')) : null;
      return `  <url><loc>${escapeHtml(u)}</loc>${day ? `<lastmod>${day}</lastmod>` : ''}</url>`;
    }).join('\n');
    writeFile(outDir, 'sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`);
    if (basePath === '/') writeFile(outDir, 'robots.txt', `User-agent: *\nAllow: /\n\nSitemap: ${baseUrl}sitemap.xml\n`);
    if (basePath === '/' && options.indexNowKey) writeFile(outDir, `${options.indexNowKey}.txt`, options.indexNowKey);
  }

  // Custom domain: GitHub Pages reads it from a CNAME file at the site root.
  // Writing it on every build means a publish run can never drop the domain.
  if (baseUrl) {
    const host = new URL(baseUrl).hostname;
    if (!host.endsWith('.github.io')) writeFile(outDir, 'CNAME', `${host}\n`);
  }

  addSecurityPolicy(outDir, code ? `https://${code}.goatcounter.com` : null);
}

module.exports = { writeSite, escapeHtml, copyStatic, contentSecurityPolicy, SCRIPT_EXCEPTIONS, BOOKMARKLET_PAGES, MOVED_STATIC };

# OAT site build

Builds the public Owen's Applied Thinking site (repo `oat-web`) from the
private `oat-content` repo. It runs in oat-content's CI; only the output
directory is pushed to oat-web.

```bash
node tools/site/build-site.js --content <path to oat-content> --out <empty dir>
npm run test:site
```

## The publish gate (`lib/gate.js`)

An article is published only when all of these hold:

1. A tag `pub/<series>/<slug>/<YYYY-MM-DD>[.N]` exists. The newest tag for an
   article wins. Articles outside a series use `pub/vectors/<slug>/...`.
2. The tagged commit is on `main`.
3. At that commit exactly one Markdown file has front matter with that
   `slug` and `series` (no `series` means the default series, `vectors`).
4. That file has `text_status: published`, `title`, `published`
   (YYYY-MM-DD), `slug` and `type` (`substack-article`, `linkedin-article`
   or `linkedin-post`), and is not a carousel (`marp: true`).
5. On `main` today the article still says `text_status: published`.
   Changing it on main unpublishes the article on the next build.

The text comes from the tagged commit only, so edits after the tag stay off
the site until the article is tagged again. The build never walks folders,
so drafts, notes and corrections can't be picked up. A published article that
links to an OAT Substack post that isn't published, or to a repo `.md` file,
fails the build. Any failure stops the build before anything is written.

### Before you tag: `check-tag.js`

A tag the gate refuses stops the site build for every article until it is
replaced. So ask first, after the article is merged to `main` and before
`git tag`:

```bash
cd ~/dev/oat-content && git switch main && git pull --tags
node ~/dev/oat-tools/tools/site/check-tag.js <article.md> pub/<series>/<slug>/<YYYY-MM-DD>
```

It runs the gate itself on the tags there are plus this one, for the commit
that would be tagged (`HEAD`, or `--commit <commit>`), not the file on disk.
`main` is `origin/main`, or `--main <branch>`. It also refuses a tag the gate
would quietly ignore: an older date than the newest tag, or the wrong series.
It makes no tag and pushes nothing. Exit status 0: tag it. 1: don't, and why.
2: wrong use. For articles that link to each other, give each article and its
tag in the same call. Images and links out to other sites aren't checked.

## The gate test (`test/publishGate.test.js`)

Builds throwaway git repos with made-up articles and plants `CANARY_` text in
drafts, untagged articles, notes, superseded versions, post-tag edits and
unpublished articles, then checks that none of it appears in any output file.
It also checks each failure rule. This repo is public, so fixtures must never
contain real drafts.

## Pages (`lib/writeSite.js`)

The site is OAT with three parts under it (2026-11-22):

- OAT home (`/`): cornerstone photo, tagline and three cards: Writing, Free
  tools, Products. The OAT plaque in every header links here.
- Writing (`/writing/`): one card per series with a published article, one
  page per series (`/writing/<series>/`) and one per article
  (`/writing/<series>/<slug>/`). Until 2026-11-22 these lived at the site
  root; every old `/<series>/` and `/<series>/<slug>/` address (and older
  series ids) gets a redirect page. A series id can't be `writing`, `tools`,
  `products`, `about`, `brand` or `assets`.
- Free tools (`/tools/`): the list in `FREE_TOOLS`, also shown on About.
  `/tools/search-grid/` and its `privacy/` page keep their URLs (the Chrome Web
  Store links to them). `/tools/oat-stats/` and its `privacy/` page are the
  home page and privacy policy of the "OAT stats" Google OAuth app (used by
  `stats-scraper/cws_stats.py`); Google's consent-screen Branding links to
  them, so they keep their URLs too. They aren't in the Free tools list.
  `/tools/draftsman/` and its `privacy/` page are the home page and privacy
  policy of Draftsman's Google OAuth client (`drive.file`), needed for Google's
  brand verification; fixed URLs. On release day, set `DRAFTSMAN_RELEASED` in
  `build-site.js` to `true`: that changes the wording on these pages, the Free
  tools card and the pack's page. The product row picture on Free tools says
  "Jan 12" in the picture itself, so make it again then
  (`tools/brand-kit/add_to_row.py`) and change its alt text in `writeSite.js`.
- Draftsman's Accessibility and Brand Pack
  (`/tools/draftsman/accessibility-pack/`, 2027-01-01): what the Word panel does
  free, what the paid pack adds and the two prices. To put it on sale, fill in
  both payment links, `PACK_LINK_ONE_SEAT` and `PACK_LINK_TEN_SEATS` in
  `build-site.js`: the page then shows the buy buttons and drops "Not on sale
  yet". One link without the other, or one that isn't https, fails the build.
- Offprint (`/tools/offprint/`): a hand-made static page, the Bell System
  Technical Journal index 1970–1989, kept in `static/tools/offprint/` and
  copied through unchanged (its `index.html`, `data.json`, icons and
  favicons). The build only adds what every page gets: a canonical link, the
  visitor counter, and a sitemap entry. Anything under `static/` is copied to
  the same path; a static file may never replace a generated page. To update
  it, replace the folder with a new export from the Offprint build.
- Fallacy Detector (`/tools/fallacy-detector/`): a hand-made static page,
  kept in `static/tools/fallacy-detector/index.html` and copied through the
  same way. Visitors paste a transcript or open a .txt, .srt or .vtt file, and
  Claude flags the fallacies in it. `transcript.js` beside the page reads the
  file in the browser, with the caption rules of the fallacy-detector repo's
  `core/transcript.py`; raise the `?v=` in the page when it changes;
  the checks run on a Cloudflare Worker whose code, caps and guide live in
  the fallacy-detector repo (`worker/`, `docs/demo-worker.md`). The page's
  one setting is `WORKER_URL` near the top of its script. Its Free tools icon
  is `brand/fallacy-detector-icon.png`, the icon embedded in the page.
- Sectionmark (formerly Citation Capture) bookmarklet (`/tools/sectionmark/`, formerly `/tools/citation-capture/`, which now redirects): a hand-made
  static page, kept in `static/tools/sectionmark/index.html` and copied
  through the same way. It is citation-capture's `docs/bookmarklet.html` plus
  three head lines (the share description, the OAT favicon and touch icon)
  and a link from the footer to the OAT home page, the footer's support line
  (see below), plus two "try it" case
  links on CourtListener in step 2 (with an `ol a` colour rule). The demo video's end card
  points here (citation-capture issue #9). Not in the Free tools list until
  Owen says so. Its preview card is oat-assets'
  `brand/citation-capture/exports/og-image-1200x630.png`, copied as
  `brand/citation-capture-og.png`. To update it after rebuilding the
  bookmarklet (`node tools/build-bookmarklet.js` in citation-capture), copy
  `docs/bookmarklet.html` over the page again and put those changes back.
- Riffkit (`/tools/riffkit/`): a hand-made static page with no script, kept in
  `static/tools/riffkit/index.html` and copied through the same way. Its
  wording comes from the riffkit repo's `README.md` and `docs/USE_CASES.md`;
  update the page when the beta version, platforms or timings there change.
  The hero, favicons and touch icon beside it, and its preview card
  (`brand/riffkit-og.png`), are copies from that repo's `brand/`.
- Cutrate (`/tools/cutrate/`, Owen, 2026-12-27): a hand-made static page with
  no script, kept in `static/tools/cutrate/index.html`. Its text is from the
  private oat-cutrate repo's `docs/site-page.md`; change the
  "Tested on a real phone" line only to what was really tried (Owen ran it on his
  phone against his TV on 2026-12-28). The tool itself is in
  `static/tools/cutrate/app/`, served at `/tools/cutrate/app/`: oat-cutrate's
  `app/` folder byte for byte (from its `main`, pull request #14). To update
  it, replace that whole folder with the newer `app/`; its `sw.js` carries a
  version made from the files, which is how phones get the new one. Its icon,
  hero, favicons and preview card are copies from that repo's `brand/`.
- Skillsinator (`/tools/skillsinator/`, Owen, 2026-12-31): a hand-made static
  page with no script, kept in `static/tools/skillsinator/index.html`. Its
  text and install links come from the article
  `/writing/vectors/skillsinator-in-a-day/`, which links back through
  `TOOL_OF_ARTICLE` in `lib/writeSite.js`. Its icon, heroes and preview card are
  copies from oat-assets' `brand/skillsinator/`; the favicons are made from its
  `icon/`. Its neon icon in the product row
  on `/tools/` is from that kit's `neon/icon/`.
- CreditLine (`/tools/creditline/`, 2027-01-01): a hand-made static page with no
  script, kept in `static/tools/creditline/index.html`. It says which version is
  in the Chrome Web Store, which is on GitHub and what 2.0 will change, from the
  store's page and the oat-creditline repo's `README.md` and `CHANGELOG.md`.
  **Update it when 2.0 is released or the store's version changes**: the
  versions, the install steps and the privacy paragraph, and the note in
  `FREE_TOOLS`. Its feedback and goodbye pages are generated (see below). Its
  heroes, favicons and preview card come from oat-assets' `brand/creditline/`.
- Life stories (`/writing/family/life-stories/`, Owen, 2026-12-22): the page
  for his life stories and family tree service, beside the Family series and
  linked from the Family series page (a short box under the list). Wording
  from his offer Doc "Life stories and family history" (2026-12-15), written
  to the family. His rules: no phone number or email of his on the page, it
  ends "Owen Corpening, Buda, Texas", no gift certificates. Its samples are
  links to the published Family articles, listed automatically; no client's
  biography. Written whenever `site/series.json` has the `family` series, even
  with no family article published; an article can't take the slug
  `life-stories` in that series. Its "Write to me" box is the comments form
  in note mode (see the comments rule below). `LIFE_STORIES_*` and
  `lifeStoriesBody()` in `lib/writeSite.js`.
- Products (`/products/`): "Coming soon" until a product is ready.
- About (`/about/`) and `404.html`.

Descriptions: every page the build makes itself has one of 100 to 160
characters (`test/pages.test.js` checks them all). An article's comes from
`description:` in its front matter, or else its first paragraph; proposals for
the ones outside those limits are in `docs/article-descriptions.md`.

Support line (Owen, 2026-12-08): each tool page, and the Free tools list,
ends with "If <tool> is useful to you, you can buy me a coffee", linking to
buymeacoffee.com/owencorpening, the same wording as the line at the end of
his articles. The generated pages get it from `supportLine()` in
`lib/writeSite.js`; the seven static pages (Offprint, Fallacy Detector,
Sectionmark, Riffkit, Cutrate, Skillsinator, CreditLine) carry it in their own footers, so put it back when one of
them is replaced with a new export or copy. Privacy pages, Draftsman and
OAT stats don't carry it.

Newsletter signup (Owen, 2026-12-09): a "Join the Newsletter" box with one
email field and a Subscribe button, a plain HTML form that posts to Owen's
Kit form (`KIT_FORM_ACTION` in `lib/writeSite.js`, field `email_address`).
No script: Kit's own embed code also loads `ck.5.js` and inline styles, and
both are left out. Kit answers the post with its own hosted page. Every
generated page carries it once: articles at the end of the article (after the
"Also on" line, before Previous / Next), every other page in the footer. The
static tool pages keep their own footers and don't carry it, and neither do the
goodbye pages, which have no form at all.

Every page has the menu Writing · Free tools · Products · About. Pages inside
a section have a breadcrumb band under the header (OAT › Writing › Water).
Plain HTML and one stylesheet. The site runs one pinned, integrity-checked
analytics script (GoatCounter, the visitor counter below) and no other
JavaScript; the counter's requests are the only outside ones a page makes
on its own (the newsletter box sends to Kit only when a visitor presses
Subscribe). The exceptions are the Offprint page, the home page's
cornerstone swap, the Fallacy Detector page, Cutrate's tool, Draftsman's Word panel and article
comments (see the rule below). Every image a published article uses is downloaded into
`assets/` and the page points at the copy. Links between published
articles become site links; Substack `?r=` referral codes are removed.
Each copied image gets its own `width` and `height` (read from the file),
so the page doesn't jump while images load; a tag with only a width gets
the matching height.

A phone version of an image: wrap the `<img>` in `<picture>` with
`<source media="(max-width:40rem)" srcset="..." width="...">` before it. The
source is copied and sized like any other image; its `srcset` must be one URL.

Figures on phones (oat-tools#153): below 40rem a figure has no side margin, so
it is as wide as the text. Each article image is a plain link to its full-size
copy in `assets/` (`linkFullSize` in `lib/images.js`), never to the phone
version. Not linked: an image that already links somewhere, pull quote cards
(the `isCard` rule in `extensions/table-tools/lib/pullquotePlacement.js`),
banners (oat-assets' `brand/` files and images whose alt text is the tagline),
the cover above the title, and the cover image used in the text outside a
`<figure>`. Long web addresses wrap and code blocks scroll inside
themselves, so no page scrolls sideways.

Content-Security-Policy: every page carries one, as a `<meta>` tag right
after `<meta charset>` (GitHub Pages can't send headers, so
`frame-ancestors`, which only works as a header, is left out). The build
works it out from each finished page (`contentSecurityPolicy` in
`lib/writeSite.js`): scripts only from the site, the pinned GoatCounter
script and the page's own inline scripts by SHA-256 hash; requests only to
the site, GoatCounter and the https addresses a page's inline script names
(Fallacy Detector's Worker); Google Fonts where a page links them; inline
styles only on pages that have some; no plugins (`object-src 'none'`).
`form-action` is left out on purpose: the newsletter form posts to Kit,
which redirects on to its own pages. A new outside source in a static page
is picked up automatically if it's an inline script's https address, a
stylesheet or an image; anything else needs adding to the function.

Search data: article pages carry schema.org `Article` data (headline,
date, author, cover, description) as JSON-LD, which never runs. The home,
Writing, About, Free tools and series pages have their own 100-160
character search descriptions (oat-tools#61); article descriptions come
from front matter.

Branding (oat-standards `visual-identity.md`, `sop-branding.md`): every page
has the OAT plaque logo and site name in the header, an OAT favicon, and the
tagline plus sign-off in the footer; the home page opens with the cornerstone
photo. The files are resized copies from `owencorpening/oat-assets` `brand/`,
committed in `brand/` and copied to the output's `brand/` folder, so the build
downloads nothing for them.

The home page's cornerstone variants are every file in `brand/cornerstone/`;
the browser picks one per visit (see the cornerstone exception in the rule
below). To add a variant, add its files there; nothing else changes:

- `<name>.jpg` (or `.png`): a still variant. Make it 1200x800 like the
  others; every variant is cropped to the same 2.15:1 box. `day.jpg` is the
  one in the HTML, shown with JavaScript off.
- `<name>.mp4` beside it: makes it a video variant (muted loop, the still as
  poster). The current ones are H.264, CRF 28, no audio, `-movflags
  +faststart`, 1200x800.
- `seasons.json`: limits a variant to dates, inclusive, wrapping the new
  year if needed: `{ "snow": ["12-01", "02-28"] }`.

A file the build can't place (another extension, a video with no still, a
season for a missing name) fails the build. The current variants are copies
of `oat-assets` `brand/oat-cornerstone`.

Link previews: every page has Open Graph and Twitter tags. The image is the
default OAT card (`brand/og-default.png`) except on articles with a cover
(header `cover:`, described by the optional `cover_alt:`) and
on product pages, which show the product's own card: Search Grid (and its
privacy page), Cheatsheets and Fallacy Detector use oat-assets'
`brand/<product>/exports/og-image-1200x630.png`, copied in as
`brand/<product>-og.png` (Fallacy Detector's is its web-demo card,
`og-image-site-1200x630.png`); Riffkit's and Cutrate's come from their own repos; Offprint has `brand/offprint-og.png`. The list is
`OG_PAGES` in `lib/writeSite.js`. When a card changes in oat-assets, copy it
in again.

Live check: after every successful publish, oat-content's "Check live site"
workflow runs `check-live.js` against a checkout of oat-web. It waits (up to
15 minutes) until GitHub Pages serves every page in `sitemap.xml` exactly as
built, then checks what a share would see: each page has `og:title`,
`og:description`, `og:url` (its own address), `og:image`, `twitter:card` and `twitter:image`;
each preview image loads, is an image, and has the size the page states; and
product pages (`/tools/<name>/...`) have a description of 100–160 characters.
Shorter or longer descriptions elsewhere are listed in the run summary but
don't fail it (#61). A failure sends GitHub's usual failure email; the CI fixer
deliberately doesn't watch this workflow. Run it by hand with
`node tools/site/check-live.js --site-dir <oat-web checkout>` (`--wait 0` to
skip waiting).

Sitemap: `sitemap.xml` lists every page with a canonical address: articles,
series, tools, privacy pages and the rest. Left out on purpose: redirects,
short links, `404.html` and Cutrate's tool page, whose product page stands for
it. Each page's `lastmod` is the day its content last changed on the live site
(`lib/lastmod.js`), worked out from oat-web's history: the workflow passes a
full checkout as `--previous`. Content means the title, description, and the
words, pictures and links in `<main>` (`lib/pageContent.js`), so a change to the
header, styles, signup box, comments box or Previous / Next links doesn't move
the date. A build without `--previous` has no dates.

IndexNow: after a publish is pushed, the "Publish site" workflow in oat-content
runs `indexnow.js`. It finds the pages whose content is new or changed, waits
until GitHub Pages serves them, and sends only those to
`api.indexnow.org`, which passes them to Bing and the other engines that take
part (not Google). If every page changed it sends nothing. A failed ping shows
as a warning on the run and doesn't fail the publish. The key is in
`lib/indexNowKey.js` and served at `/<key>.txt`; it is public by design. To see
a request without sending it:
`node tools/site/indexnow.js --site-dir <oat-web checkout> --since <commit> --dry-run`.

Custom domain: the base URL (`DEFAULT_BASE_URL` in `build-site.js`, or
`--base-url`) sets canonical links and social preview images. When it isn't a
`*.github.io` address the build writes a `CNAME` file, so GitHub Pages keeps
the custom domain after every publish.

Visitor counter: when `GOATCOUNTER_CODE` (or `--goatcounter`) is set, each
page except 404 and redirects ends with GoatCounter's `count.js`
(`https://gc.zgo.at/count.v4.js`, pinned with Subresource Integrity) plus a
`<noscript>` 1×1 image (`https://CODE.goatcounter.com/count?p=/path/&t=Title`)
for browsers without JavaScript. The script is what lets GoatCounter see the
visitor's referrer and screen size; the image can't (before 2026-11-25 the site
used only the image, so earlier visits show both as "unknown"). The script is
told the same path and short title as the image, so pages aren't split or
renamed in GoatCounter. No cookies either way. Unset means no counter and no
JavaScript at all.

Feedback and goodbye pages (`/tools/search-grid/` and `/tools/creditline/`, then
`feedback/` or `goodbye/`; `FEEDBACK_TOOLS` in `lib/writeSite.js`): the Chrome
extensions open these, so the addresses must not change. The goodbye page opens
when an extension is removed, and each reason on it is a link to the same page
with `?reason=<word>`. GoatCounter shows each as its own page, such as
`/tools/search-grid/goodbye/?reason=slow`. For that, the page has no canonical
link and gives the counter script no path (`countQuery`). It is `noindex` and
not in the sitemap. Without JavaScript only the visit is counted, not the reason.

The rule: **one pinned, integrity-checked analytics script (GoatCounter) and no
other JavaScript.** An article that contains a script, iframe, embed or inline
event handler fails the build (`lib/render.js`), and the tests check that the
counter is the only script on a page. Adding any other script means changing
this rule here first.

Six approved exceptions: the Offprint and Fallacy Detector pages, Cutrate's
tool, Draftsman's Word panel, the home page's cornerstone swap, and article pages' comments.
`SCRIPT_EXCEPTIONS` in `lib/writeSite.js` names the first three static pages and
`WORD_PANEL_PAGES` the panel's two; any other static page with a script fails the build.

- **Offprint** (`/tools/offprint/`, Owen, 2026-11-29), the Bell System
  Technical Journal index. It runs its own inline script (search, filters,
  chart), loads `data.json` from beside itself, and loads its fonts (Source
  Serif 4, Inter) from Google Fonts.
- **The home page cornerstone** (`/`, Owen, 2026-12-18). The HTML shows the
  day photo, so with JavaScript off nothing changes. A small inline script
  (`lib/cornerstone.js`, no libraries, allowed by its hash) swaps in a random
  variant from `brand/cornerstone/` on each visit, never the same one twice
  in a row (now day, drone pull-back, neon, night spotlight, night storm, and from Dec 1 to
  Feb 28 winter snow). It keeps only
  the last variant's name in `localStorage` (`oat-cornerstone`), which never
  leaves the browser, and requests nothing but the variant's own files from
  this site. The drone, spotlight, storm and snow variants are muted looping videos
  (`autoplay muted loop playsinline`, the still as poster); under
  `prefers-reduced-motion` the script shows the still only, and the CSS hides
  any video if the setting changes while the page is open. Every variant
  fills the same 2.15:1 box. `?cornerstone=<name>` shows that variant in any
  season and isn't remembered, for testing.
- **Fallacy Detector** (`/tools/fallacy-detector/`, Owen, 2026-12-03). It runs
  its own inline script and `transcript.js` (which reads a file the visitor
  opens, and sends nothing), loads the same fonts from Google Fonts, and sends the
  text a visitor submits to its Cloudflare Worker
  (`fallacy-detector.owencorpening.workers.dev`), which asks Claude and keeps
  nothing but spending totals and hashed visitor counts. The Worker answers
  only pages from `https://owensappliedthinking.com`.
- **Cutrate's tool** (`/tools/cutrate/app/`, Owen, 2026-12-27; the product
  page above it has no script). It runs its own modules from `js/`, which use
  the phone's camera and measure on the phone, and `sw.js`, which keeps a copy
  of the tool's own files so it opens offline. Its own Content-Security-Policy
  allows nothing outside its folder and no requests by script. The build copies
  this page as it is (`UNTOUCHED_PAGES` in `lib/writeSite.js`): no visitor
  counter, so "nothing is sent" is true, and not in the sitemap.
- **Draftsman's Word panel** (`/draftsman/word-panel/taskpane.html` and
  `commands.html`, oat-tools #233). These two pages open in a side panel inside Word, not
  in a browser tab. They load Microsoft's Office.js, which Word requires, from
  `appsforoffice.microsoft.com`, and the first also loads the panel's own `taskpane.js`. They are
  excepted by exact path (`WORD_PANEL_PAGES` in `lib/writeSite.js`) and copied
  byte for byte:
  - no visitor counter, because it would run beside people's documents;
  - no canonical link, preview tags or favicon, because nobody shares or finds these pages;
  - not in the sitemap, for the same reason;
  - no Content-Security-Policy added: in a browser test the one this build makes
    blocked a style and a Microsoft frame that Office.js loads, and what Office.js
    needs inside Word can only be found out in Word.

  Any other page in that folder is held to the rule. The files are Draftsman's
  build output and go in `static/draftsman/word-panel/`; the build works with
  or without them. How to make and update them: `docs/word-panel-hosting.md` in
  the Draftsman repo.
- **Comments on article pages** (Owen, 2026-12-12). When `COMMENTS_API` and
  `TURNSTILE_SITEKEY` in `build-site.js` are both set, every article page gets
  a Comments section after the newsletter box and loads the site's own
  `/comments.js` (source: `client/comments.js`). It reads approved comments
  from the comments Worker (`comments-worker/` in this repo), posts new ones
  there for Owen's approval, and puts all comment text on the page with
  `textContent`, never as HTML. It loads Cloudflare Turnstile
  (`challenges.cloudflare.com`, a bot check that runs in a frame) only once a
  visitor starts filling in the form. The page's policy adds the Worker to
  `connect-src` and Turnstile to `script-src` and `frame-src`. With either
  setting empty, article pages have no comments and no extra script.
  The life stories page carries the same script and form in note mode
  (`data-mode="note"`, 2026-12-22): it never lists comments, an email is
  required, and a note is saved as a pending comment on the slug
  `writing/family/life-stories`, for Owen to read on the Worker's `/admin`
  page and reply to by email. Approving one shows it nowhere, since the page
  never fetches the list; reject it once answered. With comments off, the page
  says the note box isn't switched on and has no script.

One more exception, of a different kind: **the Sectionmark bookmarklet
page** (`/tools/sectionmark/`, first at `/tools/citation-capture/` 2026-12-07, for citation-capture issue #9)
has no script, but its install button is a `javascript:` link, which is the
bookmarklet itself. Nothing runs when the page loads; the code runs only on a
page where a visitor clicks the bookmark (or on this page, if they click the
button instead of dragging it). It reads that page and sends nothing anywhere.
`BOOKMARKLET_PAGES` in `lib/writeSite.js` names it; a `javascript:` link on any
other static page fails the build.

Google Fonts, that Worker, and (on article pages, when comments are on) the
comments Worker and Turnstile are the site's only outside requests besides the
counter, apart from the Office.js that the Word panel's two pages load inside
Word. The Search Grid privacy page says the same, without the panel.

Series names, descriptions and order come from `site/series.json` in
oat-content (read from `main`):

```json
[{ "id": "water", "name": "Water Resilience", "description": "…", "order": 1, "sort": "oldest" }]
```

`sort` is optional. A series page lists numbered parts first, in part order,
then the articles with no part number newest first. `"sort": "oldest"` lists
those oldest first instead, for a series whose pieces build on each other
(science, water and CNG, since 2026-12-22). The same order sets each article's
Previous and Next links. The home page and the Writing index don't list
articles, so they're unaffected.

## The Vectors series (formerly "standalone")

Articles with no `series` field are in the `vectors` series, named
"Vectors" on the site. It was called `standalone` until 2026-11-21. The old
id still works, so nothing has to be re-tagged: `pub/standalone/...` tags and
`series: standalone` headers both count as `vectors`, and if an article has
tags under both prefixes the newest date wins. The build also writes small
redirect pages at `/standalone/` and `/standalone/<slug>/` (meta refresh, no
JavaScript) so links shared before the rename still land on the right page.
`site/series.json` may give Vectors its own name, description and order with
`"id": "vectors"`; using `"id": "standalone"` there is an error.

## Moving an article to another series

1. On main, change the article's `series` header (and add the new series to
   `site/series.json` if it is new).
2. Tag it under the new series: `pub/<new-series>/<slug>/<YYYY-MM-DD>`.

Once main and a tag agree on the new series, tags under the old series are
ignored, even if they are newer or the same date. The build writes redirect
pages from `/<old-series>/<slug>/` (and `/standalone/<slug>/` if it was in
Vectors) to the new address. A series left with no articles drops off the
home page, and its `/<old-series>/` page redirects to the home page until it
has an article again. If main names a series the article has no tag in yet,
the build fails, so the live site stays as it was until you tag.

## Status

Still to come: the remaining pre-publish checks (placeholder links, sources
section) and the oat-content workflow that builds and pushes to oat-web.

"""Give each product the OAT cornerstone's folder shape.

    python3 assets.py BRANDDIR [OUTDIR] [product ...]

Reads the kit already in BRANDDIR/<product>/ (icon/, wordmark/, icon-hero/,
made by gen.py and heroes.py) and writes, into OUTDIR/<product>/ (OUTDIR
defaults to BRANDDIR):

    master/    3D hero (svg, 512, 1024; light and dark), flat icon svg, wordmark svg
    exports/   PNG/ICO for the platforms the product ships on, plus exports/svg/
               (the vector source of every PNG, so <product>-export.sh can
               re-rasterise without this kit)
    notes.txt, resolution-matrix.md, <product>-export.sh, license.txt

Motion (motion/) is made by motion.py. Nothing in the older folders
(icon/, wordmark/, banner/, icon-hero/, chrome-web-store/) is moved or renamed.
"""
import io, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from brandlib import (INK, MIST, LIMESTONE, text_path, svg_doc, write, png,
                      BRASS_DEEP, BRASS_LIGHT, DATE, private)
from products import PRODUCTS
import gen
import heroes
import layers

TODAY = DATE
SERIF = 'serif-600'

# --- which platforms each product ships on --------------------------------
# Every product gets a GitHub social preview and a link-preview (Open Graph)
# card; the rest only where the product actually lives.
COMMON = ['github', 'og']
PLATFORMS = {
    'search-grid': COMMON + ['chrome'],
    'riffkit': COMMON + ['linux', 'windows', 'web-favicons', 'web-app'],
    'creditline': COMMON + ['chrome'],
    'cheatsheets': COMMON + ['vscode', 'vscode-view'],
    'citation-capture': COMMON,
    'sectionmark': COMMON + ['chrome'],
    'fallacy-detector': COMMON,
    'reaper-react-bridge': COMMON + ['web-favicons'],
    'reaper-insert-lyrics': COMMON,
    'skillsinator': COMMON + ['vscode', 'vscode-view'],
    'draftsman': COMMON + ['web-favicons', 'vscode', 'google-oauth', 'avatar'],
    'cutrate': COMMON + ['web-favicons', 'web-app'],
}

WHY = {
    'search-grid': 'Chrome extension on the Chrome Web Store: the four extension icons, the store '
                   'icon (96 px art in 128), the small promo tile and the marquee.',
    'riffkit': 'Linux desktop tool (Windows build in progress) whose phone remote is a web page: '
               'freedesktop hicolor icons, a Windows .ico, and favicons and app icons for the remote.',
    'creditline': 'Chrome extension on the Chrome Web Store: the four extension '
                  'icons, the store icon (96 px art in 128), the small promo tile and the marquee.',
    'cheatsheets': 'VS Code extension (Marketplace publishing is next): the 128 px Marketplace / Open '
                   'VSX icon and a monochrome view icon for its sidebar.',
    'citation-capture': 'Docs only so far (Apps Script planned): GitHub and link-preview cards. '
                        'Workspace Marketplace icons wait until it ships as an add-on.',
    'sectionmark': 'Chrome extension for the Chrome Web Store: the four extension icons, the store '
                   'icon (96 px art in 128), the small promo tile and the marquee.',
    'fallacy-detector': 'Command-line tool: GitHub and link-preview cards only.',
    'reaper-react-bridge': 'Its React UIs open in a browser: favicons, plus the GitHub and link-preview cards.',
    'reaper-insert-lyrics': 'A single REAPER Lua script: GitHub and link-preview cards only.',
    'skillsinator': 'VS Code extension (Marketplace and Open VSX publishing is next): the 128 px '
                    'Marketplace / Open VSX icon and a monochrome view icon for its Activity Bar view.',
    'draftsman': 'Local MCP tool server for VS Code and Claude Code, with a home page and a Google '
                 'sign-in (brand verification is a release blocker): Marketplace / Open VSX icon, '
                 'site favicons, the OAuth consent-screen logo, and a square for directory listings.',
    'cutrate': 'A phone web page that can be added to the home screen: favicons and app icons, plus '
               'the GitHub and link-preview cards. Not an extension, so no store tiles.',
}

if private():   # standalone products, kept outside this repo
    PLATFORMS = {**private().PLATFORMS, **PLATFORMS}
    WHY = {**private().WHY, **WHY}

LATER = {
    'citation-capture': [('Google Workspace Marketplace icons', '32, 48, 96, 128', 'PNG',
                          'When it ships as a Workspace add-on')],
    'cheatsheets': [('VS Code gallery banner colour', 'n/a', 'package.json',
                     'Set galleryBanner.color to the icon lip colour when publishing')],
    'skillsinator': [('VS Code gallery banner colour', 'n/a', 'package.json',
                      'Set galleryBanner.color to the icon lip colour when publishing')],
}


# --- layouts ---------------------------------------------------------------

def _inner(svg):
    svg = re.sub(r'<metadata>.*?</metadata>|<title>.*?</title>', '', svg, flags=re.S)
    svg = re.sub(r'\s*xmlns:c2pa="[^"]*"', '', svg)
    return re.sub(r'^.*?<svg[^>]*>', '', svg, flags=re.S).rsplit('</svg>', 1)[0]


def fit(text, font, size, maxw):
    return gen.fit(text, font, size, maxw)


def card(key, root, W, H, line=None, url=None):
    """Ink card: 3D hero on the left, name, accent rule, line, endorsement.
    One layout for every banner size. line and url replace the product's
    own (for a card that previews a different page)."""
    p = dict(PRODUCTS[key])
    if line:
        p['line'] = line
    if url:
        p['url'] = url
    hero = heroes._hero_inner(key, root, True)
    wide = W / H >= 2.6
    bx0, by0, bx1, by1 = layers.bbox(key, root)       # the object, without its shadow
    bw, bh = bx1 - bx0, by1 - by0
    k = min(H * (0.70 if wide else 0.56) / bh, W * (0.17 if wide else 0.30) / bw)
    xo = max(W * 0.06, H * 0.10)
    hx = xo - bx0 * k
    hy = H * 0.47 - (by0 + bh / 2) * k
    b = [f'<rect width="{W}" height="{H}" fill="{INK}"/>',
         f'<g transform="translate({hx:.1f} {hy:.1f}) scale({k:.5f})">{hero}</g>']
    x0 = xo + bw * k + max(H * 0.09, 28)
    tw = W - x0 - max(W * 0.05, 24)
    ns = fit(p['name'], SERIF, H * (0.19 if wide else 0.15), tw)
    ls = max(13, H * (0.07 if wide else 0.052))
    lines = gen.wrap(p['line'], 'inter-400', ls, tw)
    max_lines = 2 if wide else 3
    if len(lines) > max_lines:
        lines = gen.wrap(p['line'], 'inter-400', ls * 0.86, tw)[:max_lines]
        ls *= 0.86
    es = max(11, H * (0.045 if wide else 0.032))
    block = ns + ls * 0.7 + ls * 1.35 * len(lines) + (es * 2.6 if p['endorsed'] else 0)
    y = (H - block) / 2 + ns * 0.78
    b.append(text_path(p['name'], SERIF, ns, x0, y, LIMESTONE)[0])
    y += ns * 0.28
    b.append(f'<rect x="{x0 + 2:.1f}" y="{y:.1f}" width="{ns * 1.1:.1f}" height="{max(2, ns * 0.055):.1f}" '
             f'fill="{p["accent_on_dark"]}"/>')
    y += ls * 0.6
    for ln in lines:
        y += ls * 1.35
        b.append(text_path(ln, 'inter-400', ls, x0, y, MIST)[0])
    if p['endorsed']:
        y += es * 2.6
        e, ew = gen.endorsement(x0 + 2, y, es, 'dark')
        b.append(e)
        if p.get('url') and not wide:
            b.append(text_path(p['url'], 'inter-400', es, x0 + 2 + ew + es * 1.3, y, MIST)[0])
    return svg_doc(W, H, ''.join(b), p['name'])


def icon_svg(key, mode='light', inset=0.0):
    p = PRODUCTS[key]
    return svg_doc(128, 128, gen.icon_body(p, mode, inset), p['name'])


def maskable(key):
    """Android/PWA maskable icon: full-bleed lip colour, tile inside the 80% safe zone.
    A circular crop at the edge of that zone still trims the tile's corners at the
    default 0.7; a product's maskable_scale of 0.61 or less keeps the whole tile in."""
    p = PRODUCTS[key]
    k = p.get('maskable_scale', 0.7)
    o = 64 * (1 - k)
    body = (f'<rect width="128" height="128" fill="{p["lip"]}"/>'
            f'<g transform="translate({o:.4g} {o:.4g}) scale({k:g})">{gen.icon_body(p, "light")}</g>')
    return svg_doc(128, 128, body, p['name'])


def favicon_svg(key):
    """favicon.svg that follows the browser's colour scheme."""
    p = PRODUCTS[key]
    light, dark = gen.icon_body(p, 'light'), gen.icon_body(p, 'dark')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
            '<style>.d{display:none}@media (prefers-color-scheme:dark){.l{display:none}.d{display:inline}}</style>'
            f'<g class="l">{light}</g><g class="d">{dark}</g></svg>\n')


def vscode_view_icon(key):
    """Monochrome 24 px view-container icon (VS Code tints currentColor).
    The drawing is the product's view_icon entry in products.py."""
    body = PRODUCTS[key]['view_icon']
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">'
            f'{body}</svg>\n')


# --- export plan ------------------------------------------------------------
# (platform, use, file, source svg name, width, height)

def plan(key):
    rows = []
    P = PLATFORMS[key]
    def add(group, use, fname, src, w, h):
        rows.append((group, use, fname, src, w, h))
    add('Banner (hero card)', 'GitHub social preview', 'github-social-1280x640.png', 'card-1280x640.svg', 1280, 640)
    add('Banner (hero card)', 'Link preview (Open Graph); LinkedIn and X shares', 'og-image-1200x630.png', 'card-1200x630.svg', 1200, 630)
    site = PRODUCTS[key].get('site_card')
    if site:
        add('Banner (hero card)', site['use'], 'og-image-site-1200x630.png', 'card-site-1200x630.svg', 1200, 630)
    if 'email' in P:
        add('Banner (hero card)', 'Email header', 'email-header-600x200.png', 'card-600x200.svg', 600, 200)
    if 'web-favicons' in P:
        add('Icon (flat tile)', 'Favicon', 'favicon.ico', 'icon.svg', 48, 48)
        add('Icon (flat tile)', 'Favicon (follows light/dark)', 'favicon.svg', 'favicon.svg', 128, 128)
        add('Icon (flat tile)', 'Favicon', 'favicon-32.png', 'icon.svg', 32, 32)
        add('Icon (flat tile)', 'Apple touch icon', 'apple-touch-icon-180.png', 'icon.svg', 180, 180)
    if 'web-app' in P:
        add('Icon (flat tile)', 'Web app manifest', 'icon-192.png', 'icon.svg', 192, 192)
        add('Icon (flat tile)', 'Web app manifest', 'icon-512.png', 'icon.svg', 512, 512)
        add('Icon (flat tile)', 'Web app manifest (maskable)', 'icon-maskable-512.png', 'icon-maskable.svg', 512, 512)
    if 'stripe' in P:
        add('Icon (flat tile)', 'Stripe Checkout branding icon', 'stripe-icon-512.png', 'icon.svg', 512, 512)
        add('Wordmark', 'Stripe Checkout branding logo', 'stripe-logo.png', 'wordmark.svg', 0, 256)
    if 'avatar' in P:
        add('Icon (flat tile)', 'Avatar for its own accounts and directory listings', 'avatar-400.png', 'icon.svg', 400, 400)
    if 'vscode' in P:
        add('Icon (flat tile)', 'VS Code Marketplace / Open VSX icon', 'vscode-marketplace-icon-128.png', 'icon.svg', 128, 128)
    if 'vscode-view' in P:
        add('Icon (monochrome)', 'VS Code view-container icon', 'vscode-view-icon.svg', 'vscode-view-icon.svg', 24, 24)
    if 'google-oauth' in P:
        add('Icon (flat tile)', 'Google OAuth consent-screen logo', 'google-oauth-logo-120.png', 'icon.svg', 120, 120)
    if 'chrome' in P:
        for n in (16, 32, 48):
            add('Icon (flat tile)', f'Chrome extension icon (manifest "{n}")', f'chrome-extension-icon{n}.png', 'icon.svg', n, n)
        add('Icon (flat tile)', 'Chrome extension icon (manifest "128") and store icon; 96 px art', 'chrome-extension-icon128.png', 'icon-cws128.svg', 128, 128)
        add('Store tile', 'Chrome Web Store small promo tile', 'cws-promo-small-440x280.png', 'cws-promo-small-440x280.svg', 440, 280)
        add('Store tile', 'Chrome Web Store marquee', 'cws-marquee-1400x560.png', 'cws-marquee-1400x560.svg', 1400, 560)
    if 'linux' in P:
        for n in (16, 24, 32, 48, 64, 128, 256, 512):
            add('Icon (flat tile)', 'Linux desktop icon (freedesktop hicolor)', f'linux-hicolor/{n}x{n}/apps/{key}.png', 'icon.svg', n, n)
        add('Icon (flat tile)', 'Linux desktop icon (freedesktop hicolor)', f'linux-hicolor/scalable/apps/{key}.svg', 'icon.svg', 128, 128)
    if 'windows' in P:
        add('Icon (flat tile)', 'Windows app icon (16-256)', f'windows-{key}.ico', 'icon.svg', 256, 256)
    return rows


def sources(key, root):
    p = PRODUCTS[key]
    s = {
        'card-1280x640.svg': card(key, root, 1280, 640),
        'card-1200x630.svg': card(key, root, 1200, 630, url=p.get('og_url')),
        'card-600x200.svg': card(key, root, 600, 200),
        'icon.svg': icon_svg(key),
        'icon-maskable.svg': maskable(key),
        'favicon.svg': favicon_svg(key),
        'wordmark.svg': gen.wordmark(p, 'light'),
    }
    if p.get('site_card'):
        sc = p['site_card']
        s['card-site-1200x630.svg'] = card(key, root, 1200, 630, line=sc['line'], url=sc['url'])
    if 'view_icon' in p:
        s['vscode-view-icon.svg'] = vscode_view_icon(key)
    if p.get('store') == 'cws':
        s['icon-cws128.svg'] = icon_svg(key, 'light', inset=16)
        s['cws-promo-small-440x280.svg'] = gen.cws_small(p)
        s['cws-marquee-1400x560.svg'] = gen.cws_marquee(p)
    used = {r[3] for r in plan(key)}
    return {k: v for k, v in s.items() if k in used}


def _ico(src_svg, path, sizes):
    from PIL import Image
    tmp = path + '.tmp.png'
    big = max(sizes)
    png(src_svg, tmp, big, big)
    im = Image.open(tmp).convert('RGBA')
    # small sizes rendered directly, so 16 and 32 stay crisp
    frames = []
    for n in sizes:
        png(src_svg, tmp, n, n)
        frames.append(Image.open(tmp).convert('RGBA'))
    frames[-1].save(path, format='ICO', sizes=[(n, n) for n in sizes], append_images=frames[:-1])
    os.remove(tmp)


def build_exports(key, root, out):
    d = os.path.join(out, key, 'exports')
    srcs = sources(key, root)
    for name, svg in srcs.items():
        write(os.path.join(d, 'svg', name), svg)
    for group, use, fname, src, w, h in plan(key):
        path = os.path.join(d, fname)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        svg = srcs[src]
        if fname.endswith('.svg'):
            shutil.copyfile(os.path.join(d, 'svg', src), path)
        elif fname == 'favicon.ico':
            _ico(svg, path, [16, 32, 48])
        elif fname.endswith('.ico'):
            _ico(svg, path, [16, 24, 32, 48, 64, 128, 256])
        elif w == 0:
            ww = float(svg.split('width="')[1].split('"')[0])
            hh = float(svg.split('height="')[1].split('"')[0])
            png(svg, path, round(ww * h / hh), h)
        else:
            png(svg, path, w, h)


def build_master(key, root, out):
    from svgcairo import render
    p = PRODUCTS[key]
    d = os.path.join(out, key, 'master')
    os.makedirs(d, exist_ok=True)
    for mode in ('light', 'dark'):
        suf = '' if mode == 'light' else '-dark'
        if key in heroes.BUILDERS:
            hs = heroes.hero_svg(key, mode)
        else:   # a hero that predates heroes.py: use its own file
            hs = open(os.path.join(root, key, 'icon-hero', f'{key}-icon-large{suf}.svg')).read()
            hs = re.sub(r'<metadata>.*?</metadata>', '', hs, flags=re.S)
            hs = re.sub(r'\s*xmlns:c2pa="[^"]*"', '', hs)
        write(os.path.join(d, f'{key}-hero{suf}.svg'), hs)
        for n in (512, 1024):
            render(hs, os.path.join(d, f'{key}-hero{suf}-{n}.png'), n, n)
        write(os.path.join(d, f'{key}-icon{suf}.svg'), icon_svg(key, mode))
        write(os.path.join(d, f'{key}-wordmark{suf}.svg'), gen.wordmark(p, mode))


# --- notes, matrix, script, licence ----------------------------------------

MOTION = [
    ('calm', 'On ink: a slow sheen passes over the hero and its brass detail breathes; 6 s loop.'),
    ('night-spotlight', 'Night on a stone backdrop: two warm uplights sweep slowly; 4 s loop.'),
    ('night-storm', 'Stormy night: rain at three depths, a double lightning strike and a softer one, '
                    'neon tracing the brass detail in the product’s light accent, one flicker; 6 s loop.'),
    ('snow', 'Winter dusk: snow falling at three depths with a slight drift, snow lying on the hero’s '
             'top faces and on the ground, the brass detail glowing warm; 6 s loop.'),
]


def has_motion(key):
    """A product with motion=False ships without the loops, so its notes, matrix
    and licence don't mention them. Don't run motion.py for it."""
    return PRODUCTS[key].get('motion', True)


def matrix(key):
    p = PRODUCTS[key]
    rows = plan(key)
    L = [f'# {p["name"]} Resolution Matrix', '',
         f'Platforms: {WHY[key]}', '',
         '## Source Files (master/)',
         '| File | Dimensions | Notes | Status |', '|---|---|---|---|',
         f'| {key}-hero.svg / -dark.svg | 512×512 vector; PNG 512, 1024 | 3D hero: banners, cards' + (', motion' if has_motion(key) else '') + ' | DONE |',
         f'| {key}-icon.svg / -dark.svg | 128×128 vector | Flat tile: every icon export | DONE |',
         f'| {key}-wordmark.svg / -dark.svg | 128 high, vector | Icon + name' +
         (' + AN OAT TOOL' if p['endorsed'] else '') + ' | DONE |', '']
    groups = []
    for r in rows:
        if r[0] not in groups:
            groups.append(r[0])
    for g in groups:
        L += [f'## Exports — {g}', '| Use | Size | Format | File | Status |', '|---|---|---|---|---|']
        for group, use, fname, src, w, h in rows:
            if group != g:
                continue
            ext = fname.rsplit('.', 1)[1].upper()
            if fname == 'favicon.ico':
                size = '16, 32, 48'
            elif fname.endswith('.ico'):
                size = '16–256'
            elif fname.endswith('.svg'):
                size = 'vector'
            elif w == 0:
                size = f'{h} high'
            else:
                size = f'{w}×{h}'
            L.append(f'| {use} | {size} | {ext} | exports/{fname} | DONE |')
        L.append('')
    if has_motion(key):
        L += ['## Motion (motion/)', '| Variant | Still | Loop | Status |', '|---|---|---|---|']
        for v, desc in MOTION:
            L.append(f'| {v} | motion/{key}-{v}.png (1536×1024) | motion/{key}-{v}.mp4 (1536×1024, H.264, 24 fps, no audio) | DONE |')
        L.append('')
    if key in LATER:
        L += ['## Not made yet (platform not shipped)', '| Use | Size | Format | When | Status |', '|---|---|---|---|---|']
        for use, size, fmt, when in LATER[key]:
            L.append(f'| {use} | {size} | {fmt} | {when} | LATER |')
        L.append('')
    L += [f'## Total exports required: {len(rows)}', f'## Total exports complete: {len(rows)}',
          '## Source files captured: 3 of 3',
          f'## Motion: {len(MOTION)} of {len(MOTION)}' if has_motion(key) else '## Motion: none, by choice',
          f'## Export script: {key}-export.sh', f'## Completed: {TODAY}', '']
    return '\n'.join(L)


def notes(key):
    p = PRODUCTS[key]
    sw = '\n'.join(f'  {n:<14} {h}  {r}' for n, h, r in p['swatches'])
    rules = '\n'.join(f'- {r}' for r in p.get('rules', []))
    tier = ('Endorsed OAT tool: wordmark and cards carry "AN OAT TOOL".' if p['endorsed'] else
            'Standalone product: no OAT badge, tagline or OAT repo names anywhere. '
            'This kit stays out of public repos.')
    mot = '\n'.join(f'motion/{key}-{v}.png / .mp4  — {d}' for v, d in MOTION)
    motion = f"""MOTION
------
{mot}
All 1536×1024 (the cornerstone's night size), H.264, yuv420p, 24 fps, no audio, faststart.
Every loop is seamless: rain and snow move a whole number of screen heights per loop, lights
and glows run on whole cycles.
On a web page: <video autoplay muted loop playsinline poster="{key}-calm.png" src="{key}-calm.mp4"></video>

""" if has_motion(key) else ''
    motion_dir = ('motion/     short loops of the hero, each a still (.png) and a seamless loop (.mp4)\n'
                  if has_motion(key) else '')
    motion_cmd = (f'    python3 motion.py BRANDDIR BRANDDIR {key}   motion/ (needs numpy, scipy, Pillow, ffmpeg)\n'
                  if has_motion(key) else '')
    # What has to be set first, for a product that lists it (a new kit's date, a private entry).
    setup = ''.join(f'    {line}\n' for line in p.get('build_setup', []))
    return f"""{p['name']} — Brand Asset Notes
{'=' * (len(p['name']) + 22)}

{p['line']}
{tier}

FOLDERS
-------
master/     the three sources everything else is made from
              {key}-hero(.svg, -512.png, -1024.png)       3D hero, transparent; -dark on an ink rounded square
              {key}-icon(.svg, -dark.svg)                 flat plinth tile, 128 grid
              {key}-wordmark(.svg, -dark.svg)             icon + name{' + AN OAT TOOL' if p['endorsed'] else ''}
exports/    one file per platform use (see resolution-matrix.md); exports/svg/ holds the vector
            source of each, so {key}-export.sh can rebuild the PNG/ICO files on its own
{motion_dir}icon/ wordmark/ banner/ icon-hero/{' chrome-web-store/' if p.get('store') == 'cws' else ''}
            the earlier kit, unchanged; paths already in use keep working

PLATFORMS
---------
{WHY[key]}

{motion}COLOUR
------
{sw}

RULES
-----
{rules}
- Clear space around the icon: one lip height (one eighth of the icon).
- Small sizes (favicons, toolbar, 16–48 px) use the flat tile; the 3D hero is for 256 px and up.

HOW IT WAS MADE
---------------
Drawn in code by the {'OAT brand-kit generator' if p['endorsed'] else 'brand-kit generator'}:
{setup}    python3 gen.py    BRANDDIR {key}       icon/, wordmark/, banner/, brand sheet
    python3 heroes.py BRANDDIR {key}       icon-hero/ (3D hero)
    python3 assets.py BRANDDIR BRANDDIR {key}   master/, exports/, notes, matrix, script, licence
{motion_cmd}Lettering is Source Serif 4 SemiBold and Inter, converted to outlines.
Made {TODAY}.
""" + (f"\n{p['notes_extra']}\n" if p.get('notes_extra') else '')


def script(key):
    rows = plan(key)
    lines = []
    for group, use, fname, src, w, h in rows:
        if fname.endswith('.svg'):
            lines.append(f'mkdir -p "$(dirname "$OUT/{fname}")"; cp "$SRC/{src}" "$OUT/{fname}"; echo "  ✓ {fname}"')
        elif fname == 'favicon.ico':
            lines.append(f'ico "{src}" "{fname}" 16 32 48')
        elif fname.endswith('.ico'):
            lines.append(f'ico "{src}" "{fname}" 16 24 32 48 64 128 256')
        elif w == 0:
            lines.append(f'ras "{src}" "{fname}" "" {h}')
        else:
            lines.append(f'ras "{src}" "{fname}" {w} {h}')
    body = '\n'.join(lines)
    return f"""#!/usr/bin/env bash
# {PRODUCTS[key]['name']} export pipeline
# Rebuilds exports/*.png and *.ico from the vector sources in exports/svg/.
# Run from anywhere:  bash {key}-export.sh
# Needs rsvg-convert (librsvg) or cairosvg, and ImageMagick for the .ico files.
# To change the artwork itself, use the brand kit (see notes.txt).

set -e
HERE="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
SRC="$HERE/exports/svg"
OUT="$HERE/exports"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

ras() {{   # ras SOURCE.svg OUT.png WIDTH HEIGHT   (empty WIDTH keeps the aspect)
  local src="$SRC/$1" out="$OUT/$2" w=$3 h=$4
  mkdir -p "$(dirname "$out")"
  if command -v rsvg-convert >/dev/null; then
    if [ -n "$w" ]; then rsvg-convert -w "$w" -h "$h" "$src" -o "$out"
    else rsvg-convert -h "$h" "$src" -o "$out"; fi
  else
    if [ -n "$w" ]; then cairosvg "$src" --output-width "$w" --output-height "$h" -o "$out"
    else cairosvg "$src" --output-height "$h" -o "$out"; fi
  fi
  echo "  ✓ $2"
}}

ico() {{   # ico SOURCE.svg OUT.ico SIZE...
  local src=$1 out=$2; shift 2
  local parts=()
  for n in "$@"; do
    SRC_SAVE="$OUT"; OUT="$TMP"; ras "$src" "ico-$n.png" "$n" "$n" >/dev/null; OUT="$SRC_SAVE"
    parts+=("$TMP/ico-$n.png")
  done
  if command -v magick >/dev/null; then magick "${{parts[@]}}" "$OUT/$out"; else convert "${{parts[@]}}" "$OUT/$out"; fi
  echo "  ✓ $out"
}}

echo "{PRODUCTS[key]['name']} exports -> $OUT"
{body}
echo "── Complete: {len(rows)} exports ──"
"""


def licence(key):
    head = (f"Original artwork by Owen Corpening / OAT, made {TODAY} with the OAT\n"
            "brand-kit generator. All rights reserved.\n\n"
            if PRODUCTS[key]['endorsed'] else
            f"Original artwork by Owen Corpening, made {TODAY} with the brand-kit generator.\n"
            "All rights reserved.\n\n")
    return (head +
            "Lettering is Source Serif 4 and Inter (SIL Open Font License 1.1),\n"
            "converted to outlines; no font files are included or needed.\n" +
            ("Motion loops are rendered from the same vector art; no stock footage,\n"
             "photos or generated images are used in them.\n" if has_motion(key) else
             "Everything is drawn in code; no stock photos or generated images are used.\n") +
            ("Rules for use: Owen's Applied Thinking brand guidelines.\n"
             if PRODUCTS[key]['endorsed'] else
             "Standalone product: keep this kit out of public repositories.\n"))


def build(key, root, out):
    build_master(key, root, out)
    build_exports(key, root, out)
    d = os.path.join(out, key)
    open(os.path.join(d, 'resolution-matrix.md'), 'w').write(matrix(key))
    open(os.path.join(d, 'notes.txt'), 'w').write(notes(key))
    sp = os.path.join(d, f'{key}-export.sh')
    open(sp, 'w').write(script(key))
    os.chmod(sp, 0o755)
    open(os.path.join(d, 'license.txt'), 'w').write(licence(key))


if __name__ == '__main__':
    root = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else root
    keys = sys.argv[3:] or list(PLATFORMS)
    for k in keys:
        if k not in PLATFORMS:
            of = PRODUCTS.get(k, {}).get('variant_of')
            sys.exit(f'{k} is a colour variant of {of}: only gen.py builds it.' if of
                     else f'{k} has no platforms: add it to PLATFORMS and WHY in assets.py.')
    for k in keys:
        build(k, root, out)
        print('assets', k)

"""Build the brand kit for one or more products.

Usage: python3 gen.py OUTDIR product [product ...]
"""
import sys
import datetime
from brandlib import (INK, GRANITE, MIST, STONE, LIMESTONE, BRASS_LIGHT,
                      BRASS_DEEP, DATE, text_path, text_width, svg_doc, write, png,
                      tile)
from products import PRODUCTS

SERIF = 'serif-600'


def fit(text, font, size, maxw):
    """Largest size up to `size` at which text fits in maxw."""
    w = text_width(text, font, size)
    return size if w <= maxw else size * maxw / w


def wrap(text, font, size, width):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if cur and text_width(t, font, size) > width:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    return lines


def icon_body(p, mode, inset=0.0):
    ol = p['outline_light'] if mode == 'light' else p['outline_dark']
    return tile(p['face'], p['lip'], ol, p['glyph'](p['face']), inset)


def placed_icon(p, mode, x, y, size):
    return f'<g transform="translate({x} {y}) scale({size / 128:.5f})">{icon_body(p, mode)}</g>'


def endorsement(x, y, size, mode, anchor='start'):
    col = BRASS_DEEP if mode == 'light' else BRASS_LIGHT
    return text_path('AN OAT TOOL', 'inter-600', size, x, y, col, track=0.14, anchor=anchor)


def wordmark(p, mode):
    """Icon + name (+ 'AN OAT TOOL' for endorsed tools). Transparent."""
    name_col = INK if mode == 'light' else LIMESTONE
    if p['endorsed']:
        name, nw = text_path(p['name'], SERIF, 64, 160, 68, name_col)
        e, ew = endorsement(162, 102, 19, mode)
        body = placed_icon(p, mode, 0, 0, 128) + name + e
        w = 160 + max(nw, ew) + 8
    else:
        name, nw = text_path(p['name'], SERIF, 64, 160, 80, name_col)
        body = placed_icon(p, mode, 0, 0, 128) + name
        w = 160 + nw + 8
    return svg_doc(round(w), 128, body, p['name'])


def social(p):
    """GitHub social preview / link card, 1280 x 640, dark."""
    W, H = 1280, 640
    b = [f'<rect width="{W}" height="{H}" fill="{INK}"/>',
         placed_icon(p, 'dark', 120, 190, 240)]
    name, _ = text_path(p['name'], SERIF, fit(p['name'], SERIF, 104, 740), 430, 300, LIMESTONE)
    b.append(name)
    b.append(f'<rect x="432" y="332" width="120" height="6" fill="{p["accent_on_dark"]}"/>')
    for i, ln in enumerate(wrap(p['line'], 'inter-400', 36, 740)):
        b.append(text_path(ln, 'inter-400', 36, 432, 400 + i * 50, MIST)[0])
    if p['endorsed']:
        e, ew = endorsement(120, 568, 22, 'dark')
        b.append(e)
        if p.get('url'):
            b.append(text_path(p['url'], 'inter-400', 22, 120 + ew + 28, 568, MIST)[0])
    return svg_doc(W, H, ''.join(b), p['name'])


def readme(p, mode):
    """README banner, 1280 x 320."""
    W, H = 1280, 320
    bg, name_col, line_col = ((LIMESTONE, INK, GRANITE) if mode == 'light'
                              else (INK, LIMESTONE, MIST))
    acc = p['accent_on_light'] if mode == 'light' else p['accent_on_dark']
    b = [f'<rect width="{W}" height="{H}" fill="{bg}"/>',
         placed_icon(p, mode, 72, 72, 176)]
    b.append(text_path(p['name'], SERIF, fit(p['name'], SERIF, 80, 900), 290, 140, name_col)[0])
    b.append(f'<rect x="292" y="164" width="96" height="5" fill="{acc}"/>')
    for i, ln in enumerate(wrap(p['line'], 'inter-400', 28, 880)):
        b.append(text_path(ln, 'inter-400', 28, 292, 212 + i * 36, line_col)[0])
    if p['endorsed']:
        b.append(endorsement(1208, 290, 16, mode, anchor='end')[0])
    return svg_doc(W, H, ''.join(b), p['name'])


def cws_small(p):
    """Small promo tile: icon over name; or, for a product with small_art,
    icon and name in a row above its picture."""
    W, H = 440, 280
    if 'small_art' in p:
        b = [f'<rect width="{W}" height="{H}" fill="{INK}"/>',
             placed_icon(p, 'dark', 36, 24, 72),
             text_path(p['name'], SERIF, fit(p['name'], SERIF, 46, 280), 120, 76, LIMESTONE)[0],
             p['small_art']()]
        return svg_doc(W, H, ''.join(b), p['name'])
    b = [f'<rect width="{W}" height="{H}" fill="{INK}"/>',
         placed_icon(p, 'dark', 160, 40, 120)]
    b.append(text_path(p['name'], SERIF, fit(p['name'], SERIF, 42, 380), 220, 222, LIMESTONE, anchor='middle')[0])
    b.append(f'<rect x="196" y="240" width="48" height="3" fill="{p["accent_on_dark"]}"/>')
    return svg_doc(W, H, ''.join(b), p['name'])


def results_art(x0, y0):
    """Abstract results grid: newest in brass, old ones hidden (ghosted)."""
    out = [f'<rect x="{x0}" y="{y0}" width="452" height="380" rx="20" fill="#2A2F34"/>']
    cw, ch, gap = 124, 70, 18
    for r in range(4):
        for c in range(3):
            x = x0 + 24 + c * (cw + gap)
            y = y0 + 24 + r * (ch + gap)
            k = r * 3 + c
            if k == 0:
                out.append(f'<rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="8" fill="{BRASS_LIGHT}"/>')
            elif k >= 9:
                out.append(f'<rect x="{x + 1.5}" y="{y + 1.5}" width="{cw - 3}" height="{ch - 3}" rx="8" '
                           f'fill="none" stroke="{GRANITE}" stroke-width="3" stroke-dasharray="8 7"/>')
            else:
                shade = STONE if k < 3 else ('#BFC3C6' if k < 6 else MIST)
                out.append(f'<rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="8" fill="{shade}"/>')
    return ''.join(out)


def cws_marquee(p):
    W, H = 1400, 560
    b = [f'<rect width="{W}" height="{H}" fill="{INK}"/>',
         placed_icon(p, 'dark', 110, 120, 170)]
    b.append(text_path(p['name'], SERIF, fit(p['name'], SERIF, 96, 680), 112, 392, LIMESTONE)[0])
    b.append(f'<rect x="114" y="420" width="110" height="6" fill="{p["accent_on_dark"]}"/>')
    b.append(p['marquee_art']() if 'marquee_art' in p else results_art(848, 90))
    return svg_doc(W, H, ''.join(b), p['name'])


def brand_sheet(p):
    W, H = 1600, 1120
    b = [f'<rect width="{W}" height="{H}" fill="{LIMESTONE}"/>']
    # header
    wm_scale = 0.75
    inner = wordmark(p, 'light').split('</title>', 1)[1].rsplit('</svg>', 1)[0]
    b.append(f'<g transform="translate(64 56) scale({wm_scale})">{inner}</g>')
    month = datetime.date.fromisoformat(DATE).strftime('%B %Y')
    b.append(text_path(f'Brand sheet  ·  v1 draft  ·  {month}', 'inter-500', 20,
                       1536, 92, GRANITE, anchor='end')[0])
    b.append(f'<rect x="64" y="176" width="1472" height="2" fill="{STONE}"/>')

    def label(t, x, y):
        return text_path(t.upper(), 'inter-600', 16, x, y, GRANITE, track=0.12)[0]

    # icon sizes on light
    b.append(label('Icon on light', 64, 220))
    x = 64
    for s in (128, 64, 32, 16):
        b.append(placed_icon(p, 'light', x, 240 + (128 - s), s))
        b.append(text_path(f'{s}', 'inter-400', 16, x + s / 2, 396, GRANITE, anchor='middle')[0])
        x += s + 40
    # icon sizes on dark
    b.append(label('Icon on dark', 480, 220))
    b.append(f'<rect x="480" y="232" width="380" height="176" rx="12" fill="{INK}"/>')
    x = 504
    for s in (128, 64, 32, 16):
        b.append(placed_icon(p, 'dark', x, 248 + (128 - s), s))
        x += s + 30
    # wordmark on dark
    b.append(label('Wordmark on dark', 900, 220))
    b.append(f'<rect x="900" y="232" width="636" height="176" rx="12" fill="{INK}"/>')
    inner_d = wordmark(p, 'dark').split('</title>', 1)[1].rsplit('</svg>', 1)[0]
    wd = float(wordmark(p, 'dark').split('width="')[1].split('"')[0])
    b.append(f'<g transform="translate(932 276) scale({min(0.7, 572 / wd):.4f})">{inner_d}</g>')

    # swatches
    b.append(label('Colour', 64, 462))
    for i, (nm, hx, role) in enumerate(p['swatches']):
        x = 64 + i * 248
        edge = f' stroke="{STONE}" stroke-width="2"' if hx in (LIMESTONE,) else ''
        b.append(f'<rect x="{x}" y="480" width="232" height="104" rx="10" fill="{hx}"{edge}/>')
        b.append(text_path(nm, 'inter-600', 18, x, 612, INK)[0])
        b.append(text_path(hx, 'inter-400', 18, x, 636, GRANITE)[0])
        for j, ln in enumerate(wrap(role, 'inter-400', 15, 228)):
            b.append(text_path(ln, 'inter-400', 15, x, 660 + j * 20, GRANITE)[0])

    # type
    b.append(label('Type', 64, 742))
    b.append(text_path(p['name'], SERIF, 56, 64, 808, INK)[0])
    b.append(text_path('Source Serif 4 SemiBold: the product name, headings', 'inter-400', 18,
                       64, 840, GRANITE)[0])
    for i, ln in enumerate(wrap(p['line'], 'inter-400', 26, 700)):
        b.append(text_path(ln, 'inter-400', 26, 64, 896 + i * 34, INK)[0])
    b.append(text_path('Inter: everything else', 'inter-400', 18, 64, 970, GRANITE)[0])

    # rules
    b.append(label('Rules', 900, 742))
    rules = list(p.get('rules', [])) + [
        'Clear space around the icon: one lip height (one eighth of the icon).',
        'Don’t recolour, stretch, rotate or shadow the icon.',
        'On dark backgrounds use the dark icon (pale outline).',
    ]
    if p.get('brass_once', True):
        rules.insert(len(rules) - 3, 'Brass appears once in the icon. Nothing else in it is brass.')
    y = 780
    for r in rules:
        lines = wrap(r, 'inter-400', 19, 600)
        b.append(f'<rect x="900" y="{y - 12}" width="8" height="8" fill="{BRASS_LIGHT}"/>')
        for j, ln in enumerate(lines):
            b.append(text_path(ln, 'inter-400', 19, 922, y + j * 26, INK)[0])
        y += 26 * len(lines) + 14

    foot = ('Part of the OAT product family: shared type, palette and icon construction.'
            if p['endorsed'] else
            'Shares the family type and icon construction; carries no OAT branding.')
    b.append(text_path(foot, 'inter-400', 16, 64, 1080, GRANITE)[0])
    return svg_doc(W, H, ''.join(b), p['name'] + ' brand sheet')


def build(key, out):
    p = PRODUCTS[key]
    d = f'{out}/{key}'
    for mode in ('light', 'dark'):
        suf = '' if mode == 'light' else '-dark'
        s = svg_doc(128, 128, icon_body(p, mode), p['name'])
        write(f'{d}/icon/{key}-icon{suf}.svg', s)
        for n in (16, 32, 48, 128, 512):
            png(s, f'{d}/icon/{key}-icon{suf}-{n}.png', n, n)
        wm = wordmark(p, mode)
        write(f'{d}/wordmark/{key}-wordmark{suf}.svg', wm)
        png(wm, f'{d}/wordmark/{key}-wordmark{suf}@2x.png',
            int(float(wm.split('width="')[1].split('"')[0]) * 2))
        rb = readme(p, mode)
        write(f'{d}/banner/{key}-readme-1280x320{suf}.svg', rb)
        png(rb, f'{d}/banner/{key}-readme-1280x320{suf}.png')
    so = social(p)
    write(f'{d}/banner/{key}-social-1280x640.svg', so)
    png(so, f'{d}/banner/{key}-social-1280x640.png')
    bs = brand_sheet(p)
    write(f'{d}/{key}-brand-sheet.svg', bs)
    png(bs, f'{d}/{key}-brand-sheet.png')
    if p.get('store') == 'cws':
        # Chrome extension icons: 16/32/48 full bleed; 128 has 96 px art
        # with 16 px clear on each side, per the Chrome Web Store guide.
        s = svg_doc(128, 128, icon_body(p, 'light'), p['name'])
        for n in (16, 32, 48):
            png(s, f'{d}/chrome-web-store/extension-icons/icon{n}.png', n, n)
        s128 = svg_doc(128, 128, icon_body(p, 'light', inset=16), p['name'])
        write(f'{d}/chrome-web-store/extension-icons/icon128.svg', s128)
        png(s128, f'{d}/chrome-web-store/extension-icons/icon128.png', 128, 128)
        sm = cws_small(p)
        png(sm, f'{d}/chrome-web-store/{key}-promo-small-440x280.png')
        mq = cws_marquee(p)
        png(mq, f'{d}/chrome-web-store/{key}-marquee-1400x560.png')


if __name__ == '__main__':
    out = sys.argv[1]
    for k in sys.argv[2:]:
        build(k, out)
        print('built', k)

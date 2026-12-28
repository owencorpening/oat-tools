"""3D hero art for the product family, in the style of the original type
block and the OAT granite cornerstone: one solid object per product, in
the product's own colour, with its one brass detail, casting a shadow.

Usage: python3 heroes.py BRANDDIR [product ...]
Writes BRANDDIR/<product>/icon-hero/<product>-icon-large{,-dark}.svg and
-256/-512 PNGs (light = transparent background; dark = on its own ink
rounded square).
"""
import os, random, re, sys, tempfile
from html import escape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def _stub_missing():
    """products.py imports brandlib, which needs cairosvg/HarfBuzz/fontTools
    for text. Hero art needs none of them, so stand in for any missing."""
    import importlib, types
    for name in ('cairosvg', 'uharfbuzz', 'fontTools', 'fontTools.ttLib',
                 'fontTools.pens', 'fontTools.pens.svgPathPen', 'fontTools.pens.transformPen'):
        try:
            importlib.import_module(name)
        except ImportError:
            mod = types.ModuleType(name)
            for attr in ('TTFont', 'SVGPathPen', 'TransformPen'):
                setattr(mod, attr, None)
            sys.modules[name] = mod


_stub_missing()
from hero3d import (Scene, Plane, Mat, mix, norm, add, mul, xf, affine2, rot2,
                    bbox2)
from svgcairo import render
from products import PRODUCTS
from brandlib import LIMESTONE, BRASS_LIGHT, BRASS_PALE, BRASS_DEEP, BRASS
from brandlib import private as _private

HERE = os.path.dirname(os.path.abspath(__file__))
BRASS_M = Mat(BRASS_LIGHT, BRASS_PALE, BRASS_DEEP)
LIME_M = Mat(LIMESTONE, '#FFFFFF', '#BDB7A9')


def pmat(p, top_t=0.42):
    return Mat(p['face'], mix(p['face'], p['outline_dark'], top_t), p['outline_light'])


def front(x0, ytop, z=0):
    """Plane on a front-facing surface: u right, v down, from (x0, ytop, z)."""
    return Plane((x0, ytop, z), (1, 0, 0), (0, -1, 0))


BACK, FWD = (0, 0, 1), (0, 0, -1)


# --- the objects -------------------------------------------------------

def search_grid(p):
    sc = Scene()
    m = pmat(p)
    W = 216
    sc.extrude('M24,0 H192 Q216,0 216,24 V192 Q216,216 192,216 H24 Q0,216 0,192 V24 Q0,0 24,0 Z',
               front(0, W, 0), BACK, 70, m)
    for i, (x, y) in enumerate([(16, 16), (116, 16), (16, 116), (116, 116)]):
        cell = f'M{x + 12},{y} H{x + 72} Q{x + 84},{y} {x + 84},{y + 12} V{y + 72} Q{x + 84},{y + 84} {x + 72},{y + 84} H{x + 12} Q{x},{y + 84} {x},{y + 72} V{y + 12} Q{x},{y} {x + 12},{y} Z'
        sc.extrude(cell, front(0, W, 0), FWD, 18 if i else 30, BRASS_M if i == 0 else LIME_M)
    return sc


def riffkit(p):
    sc = Scene()
    m = pmat(p)
    W, D, h0, h1 = 228, 170, 58, 118
    # console body: the side profile (u = Z, v = -Y) run along X
    prof = f'M0,0 L0,{-h0} L{D},{-h1} L{D},0 Z'
    sc.extrude(prof, Plane((0, 0, 0), (0, 0, 1), (0, -1, 0)), (1, 0, 0), W, m)
    # the sloped top: origin at the front top edge, u along X, v up the slope
    up = norm((0, h1 - h0, D))
    L = ((h1 - h0) ** 2 + D ** 2) ** 0.5
    nrm = norm((0, D, -(h1 - h0)))
    slope = Plane((0, h0, 0), (1, 0, 0), up)
    slot_col = mix(p['lip'], '#000000', 0.35)
    xs = (52, 114, 176)
    for x in xs:
        sc.decal(f'M{x - 5},16 H{x + 5} V{L - 16} H{x - 5} Z', slope, slot_col)
    caps = [(52, 82, LIME_M), (114, 118, BRASS_M), (176, 44, LIME_M)]
    from hero3d import dot, VIEW
    order = sorted(caps, key=lambda c: c[1])[::-1]
    for x, t, mat in order:
        o = add(add((x - 22, h0, 0), mul(up, t - 15)), mul(nrm, 0))
        sc.box(o, (44, 22, 30), mat, ex=(1, 0, 0), ey=nrm, ez=up)
    return sc



def cheatsheets(p):
    sc = Scene()
    m = Mat(p['face'], '#6C7279', '#2A2E33')
    W, H, f = 204, 228, 56
    card = f'M0,0 H{W - f} L{W},{f} V{H - 6} Q{W},{H} {W - 6},{H} H6 Q0,{H} 0,{H - 6} V6 Q0,0 6,0 Z'
    pl = front(0, H, 0)
    sc.extrude(card, pl, BACK, 46, m)
    # granite grain on the face, like the OAT cornerstone
    rnd = random.Random(7)
    grain = []
    for _ in range(520):
        u, v = rnd.uniform(5, W - 5), rnd.uniform(5, H - 5)
        if u > W - f - 4 and v < f + 4 - (W - u):
            continue
        r = rnd.choice((1.0, 1.3, 1.7, 2.2))
        grain.append((u, v, r, rnd.random()))
    for lo, hi, col in ((0, 0.55, '#3B4045'), (0.55, 0.85, '#5E646A'), (0.85, 1.01, '#80868C')):
        d = ''.join(f'M{u - r:.1f},{v:.1f}a{r},{r} 0 1 0 {2 * r},0a{r},{r} 0 1 0 {-2 * r},0Z'
                    for u, v, r, c in grain if lo <= c < hi)
        sc.decal(d, pl, col)
    # three carved lines: a dark cut with a lit lower lip
    for y, w in ((88, 136), (130, 112), (172, 124)):
        sc.decal(f'M30,{y} H{30 + w} V{y + 12} H30 Z', pl, '#24282C')
        sc.decal(f'M30,{y + 10} H{30 + w} V{y + 13} H30 Z', pl, '#7C8288')
    # the brass dog-ear, folded down over the face
    sc.extrude(f'M{W - f},0 V{f - 10} Q{W - f},{f} {W - f + 10},{f} H{W} Z', pl, FWD, 7, BRASS_M)
    return sc


def _section_path():
    """The section mark's outline, the same one the flat icon has: Source Serif 4
    SemiBold, kept as a file so the hero needs no font tools."""
    with open(os.path.join(HERE, 'section-outline.txt')) as f:
        return f.read().strip()


def citation_capture(p):
    sc = Scene()
    m = pmat(p)
    W, H = 184, 232
    page = Mat(LIMESTONE, '#FBF9F4', '#D3CDBF')
    # back board, page block, front board
    sc.box((0, 0, 58), (W, H, 10), m)
    sc.box((4, 6, 10), (W - 10, H - 12, 48), page)
    pr = Plane((W - 6, H - 6, 10), (0, 0, 1), (0, -1, 0))
    for v in range(10, H - 14, 9):
        sc.decal(f'M3,{v} H45 V{v + 1.4} H3 Z', pr, '#CFC9BB')
    sc.box((0, 0, 0), (W, H, 10), m)
    # embossed section mark
    sec = _section_path()
    x0, y0, x1, y1 = bbox2(sec)
    s = 150 / (y1 - y0)
    cx = 74
    tf = lambda u, v: ((u - (x0 + x1) / 2) * s + cx, -(v - (y0 + y1) / 2) * s + H / 2 + 4)
    sc.extrude(xf(sec, tf), front(0, H, 0), FWD, 7, Mat(mix(LIMESTONE, p['face'], 0.08), '#FFFFFF', '#B7A3A3'))
    # brass bookmark ribbon: over the top edge and down the front
    rx0, rw = 136, 30
    sc.box((rx0, H, -3), (rw, 3, 40), BRASS_M, cast=False)
    sc.extrude(f'M0,0 H{rw} V104 L{rw / 2},88 L0,104 Z', front(rx0, H + 3, 0), FWD, 3, BRASS_M)
    return sc


def fallacy_detector(p):
    sc = Scene()
    m = pmat(p)
    k, lift = 2.7, 20
    left = ('M58,26 H28 Q20,26 20,34 V70 Q20,78 28,78 H40 L38,92 L54,78 '
            'L64,52 L52,44 Z')
    right = 'M58,26 H92 Q100,26 100,34 V70 Q100,78 92,78 H54 L64,52 L52,44 Z'
    top = lift + (92 - 26) * k
    lf = lambda u, v: ((u - 20) * k - 7, (v - 26) * k)
    rr = rot2(-5, 64, 52)
    rf = lambda u, v: ((rr(u, v)[0] - 20) * k + 7, (rr(u, v)[1] - 26) * k - 4)
    pl = front(0, top, 0)
    sc.extrude(xf(left, lf), pl, BACK, 56, m)
    sc.extrude(xf(right, rf), pl, BACK, 56, m)
    # the flag on the right half: limestone pole, brass pennant
    px = (92 - 20) * k + 7
    yb = top + 4 - (rr(92, 26)[1] - 26) * k   # right half's top edge at the pole
    sc.box((px - 5, yb - 2, 24), (10, 118, 10), LIME_M)
    sc.extrude('M0,0 L74,30 L0,60 Z', front(px + 5, yb + 114, 29), BACK, 4, BRASS_M)
    return sc


def reaper_react_bridge(p):
    sc = Scene()
    m = pmat(p)
    W, H, D, sp = 264, 104, 46, 72
    arch = (f'M0,0 H{W} V{H} H236 V{sp} A46,46 0 0 0 144,{sp} V{H} H120 V{sp} '
            f'A46,46 0 0 0 28,{sp} V{H} H0 Z')
    pl = front(0, H, 0)
    sc.extrude(arch, pl, BACK, D, m)
    joint = mix(p['face'], '#000000', 0.34)
    import math
    # voussoir ring round each arch, and coursing on the piers
    for cx in (74, 190):
        sc.decal(f'M{cx - 57},{sp} A57,57 0 0 1 {cx + 57},{sp}', pl, 'none',
                 extra=f' stroke="{joint}" stroke-width="3"')
        for ang in (-60, -30, 0, 30, 60):
            a = math.radians(ang - 90)
            sc.decal(f'M{cx + 46 * math.cos(a):.1f},{sp + 46 * math.sin(a):.1f} '
                     f'L{cx + 57 * math.cos(a):.1f},{sp + 57 * math.sin(a):.1f}', pl, 'none',
                     extra=f' stroke="{joint}" stroke-width="3"')
    for x0, x1 in ((0, 28), (120, 144), (236, W)):
        for y in (84, 96):
            sc.decal(f'M{x0 + 1},{y} H{x1 - 1}', pl, 'none', extra=f' stroke="{joint}" stroke-width="3"')
    # brass deck
    sc.box((-6, H, -4), (W + 12, 10, D + 8), BRASS_M)
    return sc


def reaper_insert_lyrics(p):
    sc = Scene()
    m = pmat(p)
    W, H = 236, 176
    sc.extrude(f'M14,0 H{W - 14} Q{W},0 {W},14 V{H - 14} Q{W},{H} {W - 14},{H} H14 Q0,{H} 0,{H - 14} V14 Q0,0 14,0 Z',
               front(0, H, 0), BACK, 40, m)
    maple = Mat('#D8B994', '#EAD3B2', '#8C6A45')
    hs = [18, 34, 50, 28, 0, 40, 24, 46, 16]
    for i, h in enumerate(hs):
        if not h:
            continue
        x = 22 + i * 24
        hh = h * 2.7
        sc.extrude(f'M{x},{H / 2 - hh / 2} H{x + 14} V{H / 2 + hh / 2} H{x} Z',
                   front(0, H, 0), FWD, 12, maple)
    cx = 22 + 4 * 24 + 7
    ibeam = (f'M{cx - 20},-14 H{cx + 20} V-2 H{cx + 6} V{H + 2} H{cx + 20} V{H + 14} '
             f'H{cx - 20} V{H + 2} H{cx - 6} V-2 H{cx - 20} Z')
    sc.extrude(ibeam, front(0, H, 0), FWD, 20, BRASS_M)
    return sc


def skillsinator(p):
    sc = Scene()
    m = pmat(p)
    k, lift = 2.6, 2
    top = lift + (110 - 14) * k
    tf = lambda u, v: ((u - 18) * k, (v - 14) * k)
    pl = front(0, top, 0)
    # the cover, behind the pages and a little larger
    cover = ('M64,56 C52,48 32,45 12,47 V104 C32,102 52,104 64,110 '
             'C76,104 96,102 116,104 V47 C96,45 76,48 64,56 Z')
    sc.extrude(xf(cover, tf), front(0, top, 22), BACK, 16, m)
    # the two pages, a block of limestone each
    page = Mat(LIMESTONE, '#FBF9F4', '#D3CDBF')
    for d in ('M61,50 C50,44 38,42 24,44 V92 C38,90 50,92 61,98 Z',
              'M67,50 C78,44 90,42 104,44 V92 C90,90 78,92 67,98 Z'):
        sc.extrude(xf(d, tf), pl, BACK, 22, page)
    # page edges: a few lines on each page's face
    line_col = '#CFC9BB'
    for y in (58, 66, 74, 82):
        sc.decal(xf(f'M30,{y - 0.6} C40,{y - 2} 50,{y - 1} 56,{y + 2} V{y + 3.4} '
                    f'C50,{y + 0.4} 40,{y - 0.6} 30,{y + 0.8} Z', tf), pl, line_col)
        sc.decal(xf(f'M98,{y - 0.6} C88,{y - 2} 78,{y - 1} 72,{y + 2} V{y + 3.4} '
                    f'C78,{y + 0.4} 88,{y - 0.6} 98,{y + 0.8} Z', tf), pl, line_col)
    # the brass sparkle, standing on the spine
    star = 'M64,14 L67.5,25.5 L79,29 L67.5,32.5 L64,48 L60.5,32.5 L49,29 L60.5,25.5 Z'
    sc.extrude(xf(star, tf), front(0, top, 12), BACK, 10, BRASS_M)
    return sc


def creditline(p):
    sc = Scene()
    m = pmat(p)
    k = 2.6
    top = (98 - 14) * k
    tf = lambda u, v: ((u - 22) * k, (v - 14) * k)
    pl = front(0, top, 0)
    # the C: a thick open ring with round ends, like the icon's stroke
    cx, cy, R, r = 64.5, 50, 32, 18
    import math
    a = math.atan2(-20, 15)
    def pt(rad, ang):
        return cx + rad * math.cos(ang), cy + rad * math.sin(ang)
    (ox1, oy1), (ox2, oy2) = pt(R, a), pt(R, -a)
    (ix1, iy1), (ix2, iy2) = pt(r, a), pt(r, -a)
    cap = (R - r) / 2
    c = (f'M{ox1:.2f},{oy1:.2f} A{R},{R} 0 1 0 {ox2:.2f},{oy2:.2f} '
         f'A{cap},{cap} 0 0 0 {ix2:.2f},{iy2:.2f} '
         f'A{r},{r} 0 1 1 {ix1:.2f},{iy1:.2f} '
         f'A{cap},{cap} 0 0 0 {ox1:.2f},{oy1:.2f} Z')
    sc.extrude(xf(c, tf), pl, BACK, 40, m)
    # the brass credit line underneath, standing a little proud
    bar = 'M30,86 H98 Q102,86 102,90 Q102,94 98,94 H30 Q26,94 26,90 Q26,86 30,86 Z'
    sc.extrude(xf(bar, tf), front(0, top, -6), BACK, 20, BRASS_M)
    return sc


def cutrate(p):
    # A TV-shaped slab, sliced clean through into three shots that get
    # shorter; the last slice is brass.
    sc = Scene()
    m = pmat(p)
    H, D, gap = 168, 62, 20
    x = 0
    for w, mat in ((124, m), (76, m), (30, BRASS_M)):
        pl = front(x, H, 0)
        sc.extrude(f'M8,0 H{w - 8} Q{w},0 {w},8 V{H - 8} Q{w},{H} {w - 8},{H} H8 Q0,{H} 0,{H - 8} V8 Q0,0 8,0 Z',
                   pl, BACK, D, mat)
        if mat is m:       # the picture on the front
            sc.extrude(f'M18,14 H{w - 18} Q{w - 14},14 {w - 14},18 V{H - 18} Q{w - 14},{H - 14} {w - 18},{H - 14} '
                       f'H18 Q14,{H - 14} 14,{H - 18} V18 Q14,14 18,14 Z', pl, FWD, 8, LIME_M)
        x += w + gap
    return sc


BUILDERS = {
    'search-grid': search_grid,
    'riffkit': riffkit,
    'creditline': creditline,
    'cheatsheets': cheatsheets,
    'citation-capture': citation_capture,
    'sectionmark': citation_capture,     # Citation Capture's new name; same art
    'fallacy-detector': fallacy_detector,
    'reaper-react-bridge': reaper_react_bridge,
    'reaper-insert-lyrics': reaper_insert_lyrics,
    'skillsinator': skillsinator,
    'cutrate': cutrate,
}

if _private():   # standalone products, kept outside this repo
    BUILDERS = {**_private().builders(sys.modules[__name__]), **BUILDERS}


def hero_svg(key, mode):
    p = PRODUCTS[key]
    sc = BUILDERS[key](p)
    body = sc.svg(mode=mode)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">'
            f'<title>{escape(p["name"], quote=False)}</title>{body}</svg>\n')


def build(key, root):
    d = os.path.join(root, key, 'icon-hero')
    os.makedirs(d, exist_ok=True)
    for mode in ('light', 'dark'):
        suf = '' if mode == 'light' else '-dark'
        svg = hero_svg(key, mode)
        base = os.path.join(d, f'{key}-icon-large{suf}')
        open(base + '.svg', 'w').write(svg)
        for px in (256, 512):
            render(svg, f'{base}-{px}.png', px, px)
    return d


def _hero_inner(key, root, on_ink):
    """The hero's drawing (no <svg> wrapper), for placing on other art."""
    if key in BUILDERS:
        return BUILDERS[key](PRODUCTS[key]).svg(mode='onink' if on_ink else 'light')
    # A hero that predates this kit (no builder): reuse its own SVG.
    s = open(os.path.join(root, key, 'icon-hero', f'{key}-icon-large.svg')).read()
    s = re.sub(r'<metadata>.*?</metadata>|<title>.*?</title>', '', s, flags=re.S)
    s = re.sub(r'^.*?<svg[^>]*>', '', s, flags=re.S).rsplit('</svg>', 1)[0]
    if on_ink:
        s = s.replace('fill="#1E2226" fill-opacity="0.26"', 'fill="#0B0D0F" fill-opacity="0.8"', 1)
    return s


def _cut_group(svg, start_pat):
    """Remove the <g> element that starts with start_pat (nested g's ok)."""
    i = svg.index(start_pat)
    depth, j = 0, i
    for m in re.finditer(r'<g[\s>]|</g>', svg[i:]):
        depth += 1 if m.group().startswith('<g') else -1
        if depth == 0:
            j = i + m.end()
            break
    return svg[:i], svg[j:]


def social_hero(key, root):
    """The 1280 x 640 social card with the 3D hero in place of the flat
    icon. Writes <key>-social-hero-1280x640.svg/.png beside the flat one."""
    d = os.path.join(root, key, 'banner')
    flat = open(os.path.join(d, f'{key}-social-1280x640.svg')).read()
    flat = re.sub(r'<metadata>.*?</metadata>', '', flat, flags=re.S)
    flat = re.sub(r'\s*xmlns:c2pa="[^"]*"', '', flat)
    head, tail = _cut_group(flat, '<g transform="translate(120 190)')
    hero = f'<g transform="translate(46 168) scale(0.7)">{_hero_inner(key, root, True)}</g>'
    svg = head + hero + tail
    base = os.path.join(d, f'{key}-social-hero-1280x640')
    open(base + '.svg', 'w').write(svg)
    render(svg, base + '.png', 1280, 640)
    return base + '.png'


LINEUP = [('OAT', 'Masterbrand', None)] + (_private().LINEUP if _private() else []) + [
          ('Search Grid', 'An OAT tool', 'search-grid'), ('riffkit', 'An OAT tool', 'riffkit'),
          ('CreditLine', 'An OAT tool', 'creditline'),
          ('Cheatsheets', 'An OAT tool', 'cheatsheets'),
          ('Citation Capture', 'An OAT tool', 'citation-capture'),
          ('Fallacy Detector', 'An OAT tool', 'fallacy-detector'),
          ('REAPER React Bridge', 'An OAT tool', 'reaper-react-bridge'),
          ('REAPER Insert Lyrics', 'An OAT tool', 'reaper-insert-lyrics'),
          ('Skillsinator', 'An OAT tool', 'skillsinator'),
          ('Draftsman', 'An OAT tool', 'draftsman'),
          ('Cutrate', 'An OAT tool', 'cutrate')]


def lineup(root, cornerstone, out, entries=None, slot=240):
    """Two bands, light and dark, of every hero in LINEUP with its name.
    entries: another list in LINEUP's form. slot: the width each one gets."""
    from PIL import Image, ImageDraw, ImageFont
    entries = entries or LINEUP
    art, band = 216, 330
    W, H = slot * len(entries) + 40, band * 2
    img = Image.new('RGBA', (W, H), LIMESTONE)
    ImageDraw.Draw(img).rectangle([0, band, W, H], fill='#1E2226')
    serif = os.path.join(HERE, '.fonts', 'serif-600.ttf')
    inter = os.path.join(HERE, '.fonts', 'inter-600.ttf')
    cs = Image.open(cornerstone).convert('RGBA')
    cs = cs.crop((430, 130, 1210, 910))   # the carved OAT on the cornerstone photo
    stone = cs.resize((art - 56, art - 56), Image.LANCZOS)
    mask = Image.new('L', stone.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, *stone.size], radius=18, fill=255)
    fd, tmp = tempfile.mkstemp(suffix='.png')
    os.close(fd)
    for row, mode in ((0, 'light'), (1, 'dark')):
        y0 = row * band + 18
        dr = ImageDraw.Draw(img)
        for i, (name, role, key) in enumerate(entries):
            cx = 20 + i * slot + slot // 2
            if key is None:
                img.paste(stone, (cx - stone.size[0] // 2, y0 + 28), mask)
            else:
                suf = '' if mode == 'light' else '-dark'
                p = os.path.join(root, key, 'icon-hero', f'{key}-icon-large{suf}.svg')
                svg = open(p).read()
                if mode == 'dark':   # on the ink band the rounded square is not needed
                    svg = re.sub(r'<rect width="512" height="512"[^>]*/>', '', svg, count=1)
                render(svg, tmp, art, art)
                a = Image.open(tmp)
                img.paste(a, (cx - art // 2, y0), a)
            col = '#1E2226' if mode == 'light' else LIMESTONE
            sub = '#4A5056' if mode == 'light' else '#9AA0A6'
            size = 26
            f = ImageFont.truetype(serif, size)
            while dr.textlength(name, font=f) > slot - 16:
                size -= 1
                f = ImageFont.truetype(serif, size)
            dr.text((cx, y0 + art + 22), name, font=f, fill=col, anchor='ms')
            dr.text((cx, y0 + art + 48), role.upper(), font=ImageFont.truetype(inter, 13),
                    fill=sub, anchor='ms')
    os.remove(tmp)
    img.convert('RGB').save(out)
    return out


if __name__ == '__main__':
    root = sys.argv[1]
    keys = sys.argv[2:] or list(BUILDERS)
    for k in keys:
        print(build(k, root))

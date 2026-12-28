"""Shared helpers for the product brand family.

Text is shaped with HarfBuzz and written as SVG outlines (fontTools), so the
SVG masters need no fonts installed. Fonts: Source Serif 4 and Inter, both
SIL Open Font License 1.1 (the fonts and their licences are in fonts/).
"""
import os
import sys
from html import escape

import cairosvg
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

HERE = os.path.dirname(os.path.abspath(__file__))

# --- shared family palette (from the OAT design system) ---
INK = '#1E2226'
GRANITE = '#4A5056'
MIST = '#9AA0A6'
STONE = '#D9D6CF'
LIMESTONE = '#F4F1EA'
PAPER = '#FFFFFF'
BRASS = '#B8860B'
BRASS_LIGHT = '#D9A93A'
BRASS_DEEP = '#7A5A07'
BRASS_PALE = '#F0CF7A'
WATER = '#005F73'

_fonts = {}

# The date a kit is stamped with (licence, notes, brand sheet). The default is
# the day the first kits were made, so rebuilding them reproduces them exactly;
# set BRAND_KIT_DATE=YYYY-MM-DD when making a new kit.
DATE = os.environ.get('BRAND_KIT_DATE', '2026-11-27')

_private = []
PRIVATE_NAMES = ('PRODUCTS', 'PLATFORMS', 'WHY', 'ORDER', 'LINEUP', 'builders')


def _load_private(path):
    import importlib.util
    if not os.path.isfile(path):
        sys.exit(f'BRAND_KIT_PRIVATE: there is no file {path}\n'
                 'Set it to the folder that holds products_private.py, or unset it.')
    spec = importlib.util.spec_from_file_location('products_private', path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        at = getattr(e, 'lineno', None) if isinstance(e, SyntaxError) else None
        tb = e.__traceback__
        while tb:
            if tb.tb_frame.f_code.co_filename == path:
                at = tb.tb_lineno
            tb = tb.tb_next
        where = f'{path}, line {at}' if at else path
        sys.exit(f'BRAND_KIT_PRIVATE: could not load {where}\n{type(e).__name__}: {e}')
    missing = [n for n in PRIVATE_NAMES if not hasattr(mod, n)]
    if missing:
        sys.exit(f'BRAND_KIT_PRIVATE: {path} does not define {", ".join(missing)}')
    return mod


def private():
    """Products kept out of this public repo (standalone products that carry
    no OAT branding) live in a module outside it: products_private.py in the
    folder named by BRAND_KIT_PRIVATE. Returns that module, or None. Stops
    with a message if the file is missing, broken or incomplete."""
    if not _private:
        mod = None
        d = os.environ.get('BRAND_KIT_PRIVATE')
        if d:
            mod = _load_private(os.path.join(d, 'products_private.py'))
        _private.append(mod)
    return _private[0]


WOFF2 = os.environ.get('BRAND_FONTS', os.path.join(HERE, 'fonts'))
CACHE = os.path.join(HERE, '.fonts')


def _instance(key):
    """Make a static TTF (e.g. serif-600) from the variable WOFF2 in the
    fonts/ folder, once, into .fonts/."""
    from fontTools.varLib import instancer
    fam, w = key.rsplit('-', 1)
    src = {'serif': 'SourceSerif4.woff2', 'inter': 'Inter.woff2'}[fam]
    t = TTFont(os.path.join(WOFF2, src))
    t.flavor = None
    loc = {'wght': int(w)}
    if fam == 'serif':
        loc['opsz'] = 60          # display optical size
    inst = instancer.instantiateVariableFont(t, loc)
    os.makedirs(CACHE, exist_ok=True)
    out = os.path.join(CACHE, key + '.ttf')
    tmp = f'{out}.{os.getpid()}'     # another build may be reading or making it too
    inst.save(tmp)
    os.replace(tmp, out)
    return out


def _font(key):
    if key not in _fonts:
        path = os.path.join(CACHE, key + '.ttf')
        if not os.path.exists(path):
            path = _instance(key)
        with open(path, 'rb') as f:
            data = f.read()
        face = hb.Face(data)
        tt = TTFont(path)
        _fonts[key] = (hb.Font(face), tt, tt['head'].unitsPerEm, tt.getGlyphSet())
    return _fonts[key]


def text_path(text, font, size, x, y, fill, track=0.0, anchor='start'):
    """Return (svg, width_px). y is the baseline. track is extra spacing in em."""
    hbfont, tt, upem, gs = _font(font)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hbfont, buf, {'kern': True, 'liga': True})
    s = size / upem
    names = tt.getGlyphOrder()
    pen = SVGPathPen(gs)
    pen_x = 0.0
    n = len(buf.glyph_infos)
    for k, (info, pos) in enumerate(zip(buf.glyph_infos, buf.glyph_positions)):
        g = names[info.codepoint]
        tp = TransformPen(pen, (1, 0, 0, 1, pen_x + pos.x_offset, pos.y_offset))
        gs[g].draw(tp)
        pen_x += pos.x_advance
        if k < n - 1:
            pen_x += track * upem
    width = pen_x * s
    if anchor == 'middle':
        x = x - width / 2
    elif anchor == 'end':
        x = x - width
    d = pen.getCommands()
    svg = (f'<path d="{d}" transform="translate({x:.2f} {y:.2f}) '
           f'scale({s:.5f} {-s:.5f})" fill="{fill}"/>')
    return svg, width


def text_width(text, font, size, track=0.0):
    return text_path(text, font, size, 0, 0, '#000', track)[1]


def svg_doc(w, h, body, title=''):
    t = f'<title>{escape(title, quote=False)}</title>' if title else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'width="{w}" height="{h}">{t}{body}</svg>\n')


def write(path, svg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w').write(svg)


def png(svg, path, w=None, h=None):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    cairosvg.svg2png(bytestring=svg.encode(), write_to=path,
                     output_width=w, output_height=h)


# --- the family icon: the plinth tile -------------------------------------
# A rounded square in the product's accent, with a darker lip along the
# bottom (the plinth). One glyph sits on the face. Same construction as the
# first product icon. 128-unit grid.

def tile(face, lip, outline, glyph, inset=0.0, outline_w=6):
    """Return the tile's inner SVG on a 128 grid. inset shrinks the tile
    (used for the Chrome Web Store icon, which wants 96 px art in 128)."""
    k = (128 - 2 * inset) / 128
    return (f'<g transform="translate({inset} {inset}) scale({k:.5f})">'
            f'<rect x="9" y="9" width="110" height="110" rx="16" fill="{lip}" '
            f'stroke="{outline}" stroke-width="{outline_w}"/>'
            f'<rect x="12" y="12" width="104" height="90" rx="13" fill="{face}"/>'
            f'{glyph}</g>')

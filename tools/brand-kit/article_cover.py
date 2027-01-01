"""Draw an article's cover, 1200 x 630: the title beside a small scene, with
the OAT mark. It is the picture a shared link shows, so the lettering is sized
to stay readable at phone width, and everything that matters keeps 48 px from
the sides because the site trims a cover to 16:9 above the title.

Usage: python3 article_cover.py NAME ASSETS OUT.png
ASSETS is the oat-assets checkout (the OAT mark is cut from the granite logo).
"""
import base64
import io
import os
import sys
from brandlib import (INK, GRANITE, MIST, STONE, LIMESTONE, PAPER, BRASS_LIGHT,
                      text_path, text_width, svg_doc, png)
from gen import SERIF, placed_icon
from products import PRODUCTS

W, H = 1200, 630
LEFT, RIGHT = 60, 1140
MARK_BOX = (95, 95, 1435, 575)  # the O A T letters in oatLogoGraniteGold.png


def oat_mark(assets, x, y, w):
    from PIL import Image
    logo = os.path.join(assets, 'brand', 'oat-cornerstone', 'oatLogoGraniteGold.png')
    im = Image.open(logo).convert('RGB').crop(MARK_BOX)
    h = round(w * im.height / im.width)
    buf = io.BytesIO()
    im.resize((w * 2, h * 2), Image.LANCZOS).save(buf, 'PNG')
    data = base64.b64encode(buf.getvalue()).decode()
    return (f'<image x="{x}" y="{y}" width="{w}" height="{h}" '
            f'xlink:href="data:image/png;base64,{data}"/>')


def skillsinator_chat():
    """A chat: /skillsinator typed, a skill found and reviewed, and installed."""
    p = PRODUCTS['skillsinator']
    x, y, w, h = 690, 88, RIGHT - 690, 454
    out = [f'<rect x="{x + 10}" y="{y + 12}" width="{w}" height="{h}" rx="22" fill="#111417"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="22" fill="{LIMESTONE}"/>']
    # what you type
    ask, size = '/skillsinator', 32
    bw = text_width(ask, 'inter-600', size) + 48
    bx = x + w - 28 - bw
    out += [f'<rect x="{bx:.1f}" y="{y + 28}" width="{bw:.1f}" height="64" rx="20" fill="{p["face"]}"/>',
            text_path(ask, 'inter-600', size, bx + 24, y + 71, LIMESTONE)[0]]
    # the skill that comes back
    cx, cy, cw, ch = x + 28, y + 120, w - 56, 306
    out += [f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="18" fill="{PAPER}" '
            f'stroke="{STONE}" stroke-width="2"/>',
            placed_icon(p, 'light', cx + 20, cy + 20, 92),
            text_path('Your new skill', 'inter-600', 32, cx + 128, cy + 62, INK)[0]]
    out.append(f'<rect x="{cx + 128}" y="{cy + 82}" width="170" height="10" rx="5" fill="{STONE}"/>')
    for k, line in enumerate(('Found', 'Reviewed')):
        ly = cy + 156 + k * 42
        out += [f'<path d="M{cx + 28} {ly - 10} l9 9 l17 -19" fill="none" stroke="{p["face"]}" '
                f'stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>',
                text_path(line, 'inter-500', 28, cx + 72, ly, GRANITE)[0]]
    out += [f'<rect x="{cx + 20}" y="{cy + ch - 84}" width="{cw - 40}" height="64" rx="14" fill="{BRASS_LIGHT}"/>',
            text_path('Installed', 'inter-600', 32, cx + cw / 2, cy + ch - 41, INK, anchor='middle')[0]]
    return ''.join(out)


COVERS = {
    'skillsinator-in-a-day': dict(
        title='From cumbersome to shipped: building Skillsinator in a day',
        lines=('From cumbersome', 'to shipped:', 'building Skillsinator', 'in a day'),
        size=63, scene=skillsinator_chat),
}


def cover_svg(name, assets):
    c = COVERS[name]
    if ' '.join(c['lines']) != c['title']:
        raise ValueError(f'{name}: the lines on the cover do not add up to the title')
    size, lead = c['size'], round(c['size'] * 1.2)
    top = 88 + round(size * 0.72)
    body = [f'<rect width="{W}" height="{H}" fill="{INK}"/>',
            f'<rect width="{W}" height="12" fill="{BRASS_LIGHT}"/>']
    for k, line in enumerate(c['lines']):
        body.append(text_path(line, SERIF, size, LEFT, top + k * lead, LIMESTONE)[0])
    body += [oat_mark(assets, LEFT, 470, 200),
             text_path('owensappliedthinking.com', 'inter-500', 25, LEFT + 222, 515, MIST)[0],
             c['scene']()]
    svg = svg_doc(W, H, ''.join(body), c['title'])
    return svg.replace('<svg ', '<svg xmlns:xlink="http://www.w3.org/1999/xlink" ', 1)


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in COVERS:
        sys.exit(f'{__doc__}\nCovers: {", ".join(COVERS)}')
    png(cover_svg(sys.argv[1], sys.argv[2]), sys.argv[3], W, H)
    print(sys.argv[3])

"""The flat family lineup: every product's icon on light and on dark, with
the OAT badge first.

    python3 lineup.py OUT.png OAT_BADGE.png

OAT_BADGE.png is the cornerstone kit's exports/oat-badge-square-400.png.
"""
import base64, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brandlib import INK, GRANITE, MIST, LIMESTONE, text_path, text_width, svg_doc, png, private
from products import PRODUCTS
from gen import placed_icon

PUBLIC = [('Search Grid', 'search-grid'), ('riffkit', 'riffkit'),
          ('Image Attribution Logger', 'image-attribution-logger'), ('Cheatsheets', 'cheatsheets'),
          ('Citation Capture', 'citation-capture'), ('Fallacy Detector', 'fallacy-detector'),
          ('REAPER React Bridge', 'reaper-react-bridge'), ('REAPER Insert Lyrics', 'reaper-insert-lyrics'),
          ('Skillsinator', 'skillsinator')]


def items():
    out = [('OAT', 'Masterbrand', None)]
    if private():
        out += private().LINEUP
    return out + [(nm, 'An OAT tool', k) for nm, k in PUBLIC]


def lineup(out, badge_png):
    badge = base64.b64encode(open(badge_png, 'rb').read()).decode()
    its = items()
    W, H = 240 + (len(its) - 1) * 216, 560
    b = [f'<rect width="{W}" height="{H / 2}" fill="{LIMESTONE}"/>'
         f'<rect y="{H / 2}" width="{W}" height="{H / 2}" fill="{INK}"/>']
    for i, (nm, role, k) in enumerate(its):
        cx = 120 + i * 216
        for row, mode in ((0, 'light'), (1, 'dark')):
            y0 = row * 280 + 40
            if k is None:
                b.append(f'<image x="{cx - 64}" y="{y0}" width="128" height="128" '
                         f'href="data:image/png;base64,{badge}"/>')
            else:
                b.append(placed_icon(PRODUCTS[k], mode, cx - 64, y0, 128))
            col = INK if mode == 'light' else LIMESTONE
            sub = GRANITE if mode == 'light' else MIST
            size = min(28, 28 * 196 / text_width(nm, 'serif-600', 28))
            b.append(text_path(nm, 'serif-600', size, cx, y0 + 180, col, anchor='middle')[0])
            b.append(text_path(role.upper(), 'inter-600', 14, cx, y0 + 206, sub,
                               track=0.12, anchor='middle')[0])
    png(svg_doc(W, H, ''.join(b)), out)


if __name__ == '__main__':
    lineup(sys.argv[1], sys.argv[2])

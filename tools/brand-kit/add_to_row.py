"""Add one product to a finished picture of the neon product row.

    python3 add_to_row.py LAYOUT IN.png OUT.png ICON.png NAME

The neon rows (the site's /tools/ banner, the LinkedIn cards and banners, an
article cover) were made outside this repo and have no source, so the new icon
is added to the picture itself. NAME goes last under "Available now". ICON.png
is the product's 512 px neon icon: the plain one on light, the -dark one on
dark (oat-assets/brand/<product>/neon/icon/, or icon/ where there is no neon one).

The picture and the icons keep their size. Where the row was already full, the
icons move closer together: LAYOUTS has, for each picture, where every piece is
and how far it moves. Pieces are moved as they are, pixel for pixel, on the
row's flat background; anything else in the picture stays as it was, and the
script stops if that isn't so. It never writes over a file.
"""
import base64, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image



def row(old, new, half, top, bottom):
    """Move boxes for a row of icons: (left, top, right, bottom, shift right)."""
    return [(int(a - half), top, int(a + half), bottom, int(b - a)) for a, b in zip(old, new)]


def layout(moves, cx, size, top, label=None, clear=()):
    """cx, top and size: the new icon's centre, top edge and width, glow
    included. label: (font size, baseline), or None for a row without names.
    clear: boxes to empty first, for a product that leaves "Coming soon"."""
    return dict(moves=moves, cx=cx, size=size, top=top, label=label, clear=clear)


_FEATURED = [152, 331, 510, 690, 869]
LAYOUTS = {
    # The site's /tools/ banner, 2490 x 470: Draftsman and its date leave
    # "Coming soon" for the end of "Available now", so seven and three become
    # eight and two. Its icon there was the plain one, not a neon one.
    'site': layout(
        row([1860], [2090], 114, 95, 400)
        + [(750, 40, 970, 66, 115), (1989, 40, 2189, 66, 115), (1700, 38, 1710, 412, 230)],
        1780, 220, 100, (28, 385), clear=[(1976, 95, 2204, 435)]),
    # LinkedIn "featured" card, 1200 x 627, five on top; and its first version, with four.
    'featured': layout(row([152, 376, 600, 824, 1048], _FEATURED, 85, 66, 256), 1048, 140, 70, (24, 244)),
    'featured-4': layout(row([225, 475, 725, 975], [152, 376, 600, 824], 85, 66, 256), 1048, 140, 70, (24, 244)),
    # LinkedIn banner, 1584 x 396, four and three.
    'banner': layout(
        row([552.5, 697.5, 842.5, 987.5], [552.5, 676.5, 800.5, 924.5], 60.5, 146, 298)
        + row([1177.5, 1322.5, 1467.5], [1219.5, 1343.5, 1467.5], 60.5, 146, 316)
        + [(710, 118, 830, 132, 31), (1270, 118, 1375, 132, 21), (1080, 116, 1085, 306, 52)],
        1048.5, 110, 148.5, (14, 291)),
    # LinkedIn banner with the bridge, 1584 x 396: icons only. Its first
    # version has no OAT TOOLS heading, so its row sits higher.
    'bridge': layout(row([1130, 1226, 1322, 1418, 1514], [1117, 1199, 1281, 1363, 1445], 41, 92, 174), 1527, 78, 94),
    'bridge-1': layout(row([1130, 1226, 1322, 1418, 1514], [1117, 1199, 1281, 1363, 1445], 41, 64, 146), 1527, 78, 66),
    # Article cover, 1920 x 1080: there was room, so nothing moves.
    'cover': layout([], 944, 80, 772),
}


def art(L, w, h, icon, name, text):
    """The new icon and its name on a clear picture, as RGBA."""
    import cairosvg
    from brandlib import svg_doc, text_path
    data = base64.b64encode(open(icon, 'rb').read()).decode()
    body = (f'<image x="{L["cx"] - L["size"] / 2}" y="{L["top"]}" width="{L["size"]}" height="{L["size"]}" '
            f'href="data:image/png;base64,{data}"/>')
    if L['label']:
        size, base = L['label']
        body += text_path(name, 'serif-600', size, L['cx'], base, text, anchor='middle')[0]
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg_doc(w, h, body).encode()))).convert('RGBA')


def move(px, moves, clear=()):
    """A copy of px with each box moved, and the boxes in clear emptied. Boxes
    must sit on flat background and land on it, clear of each other."""
    out = px.copy()
    bg = px[moves[0][1], moves[0][0]] if moves else None
    for x0, y0, x1, y1, *_ in [*moves, *clear]:
        b = px[y0:y1, x0:x1]
        for edge in (b[0], b[-1], b[:, 0], b[:, -1]):
            if (edge != bg).any():
                raise SystemExit(f'the box {x0, y0, x1, y1} cuts through something: is this the right layout?')
        out[y0:y1, x0:x1] = bg
    for x0, y0, x1, y1, dx in moves:
        if (out[y0:y1, x0 + dx:x1 + dx] != bg).any():
            raise SystemExit(f'the box {x0, y0, x1, y1} would land on something')
        out[y0:y1, x0 + dx:x1 + dx] = px[y0:y1, x0:x1]
    return out


def add(L, img, icon, name):
    """Returns the new picture and the box, in it, that the new product takes."""
    from brandlib import INK, LIMESTONE
    px = np.asarray(img.convert('RGB'))
    h, w = px.shape[:2]
    out = move(px, L['moves'], L['clear'])
    light = px[int(L['top']), L['moves'][0][0] if L['moves'] else 0].mean() > 128
    new = art(L, w, h, icon, name, INK if light else LIMESTONE)
    box = new.getchannel('A').getbbox()
    under = out[box[1]:box[3], box[0]:box[2]].astype(int)
    if np.ptp(under.reshape(-1, 3), axis=0).max() > 6:      # flat, or the soft edge of the cover's photo
        raise SystemExit('the new icon would cover something')
    done = Image.fromarray(out)
    done.paste(new, (0, 0), new)
    return done, box


def main(args):
    if len(args) != 5 or args[0] not in LAYOUTS:
        raise SystemExit(f'{__doc__}\nLayouts: {", ".join(LAYOUTS)}')
    kind, src, out, icon, name = args
    if os.path.exists(out):
        raise SystemExit(f'{out} is already there; nothing is overwritten')
    img = Image.open(src)
    done, box = add(LAYOUTS[kind], img, icon, name)
    done.save(out, optimize=True)
    print(f'{out}: {name} in {box}, {len([m for m in LAYOUTS[kind]["moves"] if m[4]])} pieces moved')


if __name__ == '__main__':
    main(sys.argv[1:])

"""Split a product's 3D hero into layers (shadow, body, brass, top faces),
for placing it on cards (assets.py) and relighting it (motion.py).

All layers share the hero's 512 x 512 drawing space.
"""
import os, re, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import heroes
import hero3d
from products import PRODUCTS

MAGENTA = '#FF00FF'


def _strip(svg):
    svg = re.sub(r'<metadata>.*?</metadata>|<title>.*?</title>', '', svg, flags=re.S)
    svg = re.sub(r'\s*xmlns:c2pa="[^"]*"', '', svg)
    return re.sub(r'^.*?<svg[^>]*>', '', svg, flags=re.S).rsplit('</svg>', 1)[0]


def _scene_markup(key, mode):
    return heroes.BUILDERS[key](PRODUCTS[key]).svg(mode=mode)


def parts(key, root, mode='light'):
    """(shadow, body, decal) markup, each to be placed in the 512 space.
    mode 'light' (shadow for light ground) or 'onink'. For scene heroes the
    shadow/body sit inside the scene's transform group, which is kept on
    each part. decal is a builder-less hero's printed ground mark, else ''."""
    if key in heroes.BUILDERS:
        s = _scene_markup(key, mode)
        m = re.match(r'(<g transform="[^"]*">)(<g opacity="[^"]*" fill="[^"]*"[^>]*>.*?</g>)(.*)</g>$', s, re.S)
        open_g, shadow, body = m.group(1), m.group(2), m.group(3)
        return open_g + shadow + '</g>', open_g + body + '</g>', ''
    s = _strip(open(os.path.join(root, key, 'icon-hero', f'{key}-icon-large.svg')).read())
    poly = re.search(r'<polygon [^>]*fill-opacity="0.26"/>', s).group(0)
    rest = s.replace(poly, '', 1)
    if mode == 'onink':
        poly = poly.replace('fill="#1E2226" fill-opacity="0.26"', 'fill="#0B0D0F" fill-opacity="0.8"')
    dm = re.search(r'<g transform="[^"]*skewX[^"]*">.*?</g>', rest, re.S)
    decal = dm.group(0) if dm else ''
    body = rest.replace(decal, '', 1) if decal else rest
    return poly, body, decal


def _patched(key, mat_fn):
    """Build the scene with heroes' brass replaced, or Mat.shade overridden."""
    saved = {}
    try:
        return mat_fn(saved)
    finally:
        for (obj, name), val in saved.items():
            setattr(obj, name, val)


def brass_body(key, root):
    """Body markup with every brass surface magenta and everything else as drawn."""
    if key not in heroes.BUILDERS:
        # A builder-less hero is a whole brass block; its letter stays ink.
        _, body, _ = parts(key, root)
        for c in ('#7A5A07', '#F0CF7A', '#D9A93A', '#B8860B'):
            body = body.replace(f'fill="{c}"', f'fill="{MAGENTA}"').replace(f'stroke="{c}"', f'stroke="{MAGENTA}"')
        return body
    def go(saved):
        for name in ('BRASS_M',):
            saved[(heroes, name)] = getattr(heroes, name)
        heroes.BRASS_M = hero3d.Mat(MAGENTA, MAGENTA, MAGENTA, MAGENTA)
        s = _scene_markup(key, 'light')
        m = re.match(r'(<g transform="[^"]*">)(<g opacity="[^"]*" fill="[^"]*"[^>]*>.*?</g>)(.*)</g>$', s, re.S)
        return m.group(1) + m.group(3) + '</g>'
    return _patched(key, go)


def top_body(key, root):
    """Body markup with faces that look up magenta and the rest black
    (decals keep their own colour), for laying snow."""
    if key not in heroes.BUILDERS:
        _, body, _ = parts(key, root)
        body = body.replace('fill="#F0CF7A"', f'fill="{MAGENTA}"')   # the block's top
        body = re.sub(r'fill="#(?!FF00FF)[0-9A-Fa-f]{6}"', 'fill="#000000"', body)
        return body
    def go(saved):
        saved[(hero3d.Mat, 'shade')] = hero3d.Mat.shade
        hero3d.Mat.shade = lambda self, n: MAGENTA if n[1] > 0.55 else '#000000'
        s = _scene_markup(key, 'light')
        m = re.match(r'(<g transform="[^"]*">)(<g opacity="[^"]*" fill="[^"]*"[^>]*>.*?</g>)(.*)</g>$', s, re.S)
        return m.group(1) + m.group(3) + '</g>'
    return _patched(key, go)


def bbox(key, root, px=512):
    """Bounding box of the hero's body (no shadow, no ground decal), in 512 units."""
    import numpy as np
    from PIL import Image
    from svgcairo import render
    _, body, _ = parts(key, root)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="{px}" height="{px}">{body}</svg>'
    with tempfile.TemporaryDirectory() as d:     # its own, so two builds can run at once
        tmp = os.path.join(d, 'bbox.png')
        render(svg, tmp, px, px)
        a = np.asarray(Image.open(tmp))[..., 3] > 100
    ys, xs = np.nonzero(a)
    k = 512 / px
    return xs.min() * k, ys.min() * k, (xs.max() + 1) * k, (ys.max() + 1) * k

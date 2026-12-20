"""README hero banners: the 1280 x 320 README banner with the 3D hero in
place of the flat icon, light and dark. Writes
<key>/banner/<key>-readme-hero-1280x320{,-dark}.svg/.png.

    python3 readme_hero.py BRANDDIR [product ...]
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import heroes
from heroes import _cut_group, _hero_inner, render
from brandlib import private

KEYS = (private().ORDER if private() else []) + [
        'search-grid', 'riffkit', 'image-attribution-logger',
        'cheatsheets', 'citation-capture', 'fallacy-detector', 'reaper-react-bridge',
        'reaper-insert-lyrics', 'skillsinator', 'draftsman']


def readme_hero(key, root, x=14, y=52, scale=0.52):
    d = os.path.join(root, key, 'banner')
    out = []
    for suf, on_ink in (('', False), ('-dark', True)):
        flat = open(os.path.join(d, f'{key}-readme-1280x320{suf}.svg')).read()
        flat = re.sub(r'<metadata>.*?</metadata>', '', flat, flags=re.S)
        flat = re.sub(r'\s*xmlns:c2pa="[^"]*"', '', flat)
        head, tail = _cut_group(flat, '<g transform="translate(72 72)')
        hero = f'<g transform="translate({x} {y}) scale({scale})">{_hero_inner(key, root, on_ink)}</g>'
        base = os.path.join(d, f'{key}-readme-hero-1280x320{suf}')
        svg = head + hero + tail
        open(base + '.svg', 'w').write(svg)
        render(svg, base + '.png', 1280, 320)
        out.append(base + '.png')
    return out


if __name__ == '__main__':
    root = sys.argv[1]
    for k in (sys.argv[2:] or KEYS):
        print(*readme_hero(k, root))

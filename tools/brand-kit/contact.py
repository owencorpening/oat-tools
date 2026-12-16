"""Contact sheets for the per-product asset folders.

    python3 contact.py BRANDDIR OUT_MASTERS.png OUT_MOTION.png
"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assets import PLATFORMS, plan
from products import PRODUCTS

HERE = os.path.dirname(os.path.abspath(__file__))
SERIF = os.path.join(HERE, '.fonts', 'serif-600.ttf')
INTER = os.path.join(HERE, '.fonts', 'inter-400.ttf')
INTER6 = os.path.join(HERE, '.fonts', 'inter-600.ttf')
INK, LIME, GRAN = '#1E2226', '#F4F1EA', '#4A5056'


def thumb(path, w, h, bg=None):
    im = Image.open(path).convert('RGBA')
    im.thumbnail((w, h), Image.LANCZOS)
    if bg:
        b = Image.new('RGBA', im.size, bg)
        b.alpha_composite(im)
        im = b
    return im


def masters(root, out):
    keys = list(PLATFORMS)
    rowh, W = 230, 2200
    img = Image.new('RGB', (W, 90 + rowh * len(keys)), LIME)
    d = ImageDraw.Draw(img)
    d.text((40, 30), 'Masters and exports, every product', font=ImageFont.truetype(SERIF, 34), fill=INK)
    small = ImageFont.truetype(INTER, 13)
    for i, k in enumerate(keys):
        y = 90 + i * rowh
        if i % 2:
            d.rectangle([0, y, W, y + rowh], fill='#ECE8DF')
        p = PRODUCTS[k]
        d.text((40, y + 14), p['name'], font=ImageFont.truetype(SERIF, 24), fill=INK)
        d.text((40, y + 46), 'An OAT tool' if p['endorsed'] else 'Standalone', font=ImageFont.truetype(INTER6, 13), fill=GRAN)
        m = os.path.join(root, k, 'master')
        x = 40
        hero = thumb(os.path.join(m, f'{k}-hero-1024.png'), 150, 150)
        img.paste(hero, (x, y + 70), hero); x += 170
        hd = thumb(os.path.join(m, f'{k}-hero-dark-1024.png'), 150, 150)
        img.paste(hd, (x, y + 70), hd); x += 170
        ic = thumb(os.path.join(root, k, 'icon', f'{k}-icon-512.png'), 96, 96)
        img.paste(ic, (x, y + 96), ic); x += 116
        wm = thumb(os.path.join(root, k, 'wordmark', f'{k}-wordmark@2x.png'), 330, 70)
        img.paste(wm, (x, y + 112), wm); x += 350
        og = thumb(os.path.join(root, k, 'exports', 'og-image-1200x630.png'), 330, 175)
        img.paste(og, (x, y + 30)); x += 350
        # every other PNG export, small, with its name
        xs = x
        cells = [r for r in plan(k) if r[2].endswith('.png') and not r[2].startswith(('og-', 'github-'))]
        seen = set()
        cx, cy = xs, y + 20
        for _, use, fname, src, w, h in cells:
            if fname in seen:
                continue
            seen.add(fname)
            t = thumb(os.path.join(root, k, 'exports', fname), 120 if w > 200 or w == 0 else 64, 64)
            cw = max(t.size[0], 150) + 14
            if cx + cw > W - 20:
                cx, cy = xs, cy + 104
            img.paste(t, (cx, cy + 64 - t.size[1]), t)
            label = os.path.basename(fname).replace('.png', '')
            if 'linux-hicolor' in fname:
                label = 'hicolor ' + fname.split('/')[1]
            while d.textlength(label, font=small) > cw - 10:
                label = label[:-2] + '…' if not label.endswith('…') else label[:-2] + '…'
            d.text((cx, cy + 70), label, font=small, fill=GRAN)
            cx += cw
        if not cells:
            d.text((xs, y + 100), 'GitHub social preview and link-preview card only', font=small, fill=GRAN)
    img.save(out, optimize=True)


def motion(root, out):
    keys = list(PLATFORMS)
    vs = ['calm', 'night-spotlight', 'night-storm', 'snow']
    tw, th = 330, 220
    W = 260 + len(vs) * (tw + 16)
    img = Image.new('RGB', (W, 140 + len(keys) * (th + 16)), INK)
    d = ImageDraw.Draw(img)
    d.text((40, 30), 'Motion stills (each is also a seamless .mp4 loop)', font=ImageFont.truetype(SERIF, 34), fill=LIME)
    f = ImageFont.truetype(INTER6, 15)
    for j, v in enumerate(vs):
        d.text((260 + j * (tw + 16), 100), v.upper(), font=f, fill='#9AA0A6')
    for i, k in enumerate(keys):
        y = 130 + i * (th + 16)
        nf = ImageFont.truetype(SERIF, 22)
        words, lines = PRODUCTS[k]['name'].split(), ['']
        for w_ in words:
            t = (lines[-1] + ' ' + w_).strip()
            if d.textlength(t, font=nf) > 205 and lines[-1]:
                lines.append(w_)
            else:
                lines[-1] = t
        for i, ln in enumerate(lines):
            d.text((40, y + th / 2 - 14 * len(lines) + i * 28), ln, font=nf, fill=LIME)
        for j, v in enumerate(vs):
            t = thumb(os.path.join(root, k, 'motion', f'{k}-{v}.png'), tw, th)
            img.paste(t, (260 + j * (tw + 16), y))
    img.save(out, optimize=True)


if __name__ == '__main__':
    masters(sys.argv[1], sys.argv[2])
    if len(sys.argv) > 3:
        motion(sys.argv[1], sys.argv[3])

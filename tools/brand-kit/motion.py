"""Short looping videos of each product's 3D hero, in four moods.

    python3 motion.py BRANDDIR [OUTDIR] [product ...] [--only calm,snow] [--frames N]

Writes OUTDIR/<product>/motion/<product>-<variant>.png (the still) and .mp4
(a seamless loop, 1536x1024, H.264, 24 fps, no audio) for:

    calm             on ink: a slow sheen passes over the hero, its brass breathes (6 s)
    night-spotlight  night on a stone backdrop: two warm uplights sweep slowly (4 s)
    night-storm      rain at three depths, a double lightning strike and a softer one,
                     neon tracing the brass detail in the product's light accent (6 s)
    snow             winter dusk: snow falling at three depths, snow on the hero's top
                     faces and on the ground, the brass glowing warm (6 s)

The night variants follow oat-assets scripts/cornerstone-night.py (same
light, rain and lightning recipes) so the products match the OAT cornerstone.
The hero is drawn in code (layers.py), then relit as pixels with numpy/scipy.
Needs numpy, scipy, Pillow and ffmpeg.
"""
import math, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from products import PRODUCTS
import layers
from svgcairo import render

W, H, FPS = 1536, 1024, 24
FRAMES = {'calm': 144, 'night-spotlight': 96, 'night-storm': 144, 'snow': 144}


def hex_rgb(h):
    h = h.lstrip('#')
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


INK = hex_rgb('#1E2226')
INK_DEEP = hex_rgb('#0B0D0F')
NAVY = hex_rgb('#0B1424')
WARM = hex_rgb('#FFE2B0')
BRASS_LIGHT = hex_rgb('#D9A93A')
SNOW = np.array([0.94, 0.96, 0.99], np.float32)


# ---------------------------------------------------------------- the stage

def _raster(markup, tx, ty, k, tag):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
           f'<g transform="translate({tx:.2f} {ty:.2f}) scale({k:.5f})">{markup}</g></svg>')
    tmp = f'/tmp/_motion_{os.getpid()}_{tag}.png'
    render(svg, tmp, W, H)
    a = np.asarray(Image.open(tmp).convert('RGBA')).astype(np.float32) / 255
    os.remove(tmp)
    return a


def _magenta(a):
    return ((a[..., 0] > 0.8) & (a[..., 1] < 0.25) & (a[..., 2] > 0.8) & (a[..., 3] > 0.5)).astype(np.float32)


def stage(key, root):
    """Render the hero's layers at 1536 x 1024 and build the daylight stage."""
    p = PRODUCTS[key]
    bx0, by0, bx1, by1 = layers.bbox(key, root)
    bw, bh = bx1 - bx0, by1 - by0
    k = min(H * 0.50 / bh, W * 0.40 / bw)
    tx = W * 0.45 - (bx0 + bw / 2) * k
    ty = H * 0.46 - (by0 + bh / 2) * k
    shadow, body, decal = layers.parts(key, root, 'light')
    import re
    sh = re.sub(r'opacity="[^"]*"', 'opacity="1"', shadow)
    sh = sh.replace('fill-opacity="0.26"', 'fill-opacity="1"')
    sa = _raster(sh, tx, ty, k, 'sh')[..., 3]
    bd = _raster(body, tx, ty, k, 'body')
    dc = _raster(decal, tx, ty, k, 'decal') if decal else None
    brass = _magenta(_raster(layers.brass_body(key, root), tx, ty, k, 'brass'))
    top = _magenta(_raster(layers.top_body(key, root), tx, ty, k, 'top'))
    obj = (bx0 * k + tx, by0 * k + ty, bx1 * k + tx, by1 * k + ty)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    horizon = obj[3] - (obj[3] - obj[1]) * 0.30
    S = dict(key=key, p=p, sa=sa, body=bd, decal=dc, brass=brass, top=top, obj=obj,
             xx=xx, yy=yy, horizon=horizon)
    S['floor'] = np.clip((yy - horizon) / 6 + 0.5, 0, 1)[..., None]
    S['day'] = day_scene(S)
    S['brass_soft'] = ndimage.gaussian_filter(brass, 1.2)
    S['ground_y'] = int(obj[3])
    S['brass_once'] = p.get('brass_once', True)
    return S


def _over(base, rgba):
    a = rgba[..., 3:4]
    return base * (1 - a) + rgba[..., :3] * a


def day_scene(S, wall=None, floor=None, shadow_k=0.55):
    """The hero standing on a stone floor in front of a stone wall, daylight."""
    yy = S['yy']
    t = (yy / H)[..., None]
    wall = wall if wall is not None else (np.array([0.93, 0.91, 0.87], np.float32) * (1 - t) +
                                          np.array([0.84, 0.82, 0.78], np.float32) * t)
    if floor is None:
        ft = np.clip((yy - S['horizon']) / (H - S['horizon']), 0, 1)[..., None]
        floor = (np.array([0.80, 0.78, 0.74], np.float32) * (1 - ft) +
                 np.array([0.70, 0.68, 0.65], np.float32) * ft)
    f = S['floor']
    im = wall * (1 - f) + floor * f
    im = im * (1 - shadow_k * S['sa'][..., None])
    if S['decal'] is not None:
        im = _over(im, S['decal'])
    return _over(im, S['body'])


def vignette(strength):
    y = np.linspace(-1, 1, H)[:, None]
    x = np.linspace(-1, 1, W)[None, :]
    return (1 - strength * np.clip(x ** 2 * 0.6 + y ** 2 * 0.8, 0, 1))[..., None].astype(np.float32)


def night_base(im, ambient, tint):
    lum = (im * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
    return (im * 0.45 + lum * 0.55) * ambient * tint


def cone(xx, yy, cx, base_y, spread, half_width, reach):
    d = np.clip(base_y - yy, 0, None)
    width = half_width + spread * d
    across = np.exp(-((xx - cx) / width) ** 2)
    along = np.exp(-d / reach) * (d > 0)
    hotspot = np.exp(-((xx - cx) ** 2 + (yy - base_y) ** 2) / (2 * 140 ** 2))
    return across * along + 0.6 * hotspot


# --------------------------------------------------------------------- calm

def calm_setup(S):
    p = S['p']
    x0, y0, x1, y1 = S['obj']
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    face = hex_rgb(p['face'])
    X = dict(cx=cx, cy=cy, face=face)
    X['glow'] = ndimage.gaussian_filter(S['brass'], 22)
    X['glow'] /= max(X['glow'].max(), 1e-6)
    X['alpha'] = S['body'][..., 3]
    X['span'] = (x0 * 0.8 + y0 * 0.6 - 160, x1 * 0.8 + y1 * 0.6 + 160)
    return X


def calm_frame(S, X, phase):
    xx, yy = S['xx'], S['yy']
    # Ink, with a soft pool of the product's colour behind the hero, drifting a little.
    gx = X['cx'] + 50 * math.sin(2 * math.pi * phase)
    gy = X['cy'] - 20 + 18 * math.cos(2 * math.pi * phase)
    pool = np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * 420 ** 2))[..., None]
    out = INK * (1 - 0.35 * pool) + (INK * 0.65 + X['face'] * 0.35) * 0.35 * pool + INK * 0
    out = out + X['face'] * 0.10 * pool
    out = out * (1 - 0.8 * S['sa'][..., None]) + INK_DEEP * 0.8 * S['sa'][..., None]
    if S['decal'] is not None:
        out = _over(out, S['decal'])
    out = _over(out, S['body'])
    # The brass detail breathes.
    once = 1.0 if S['brass_once'] else 0.35
    breath = 0.5 - 0.5 * math.cos(2 * math.pi * phase)
    out = out + S['brass_soft'][..., None] * out * 0.14 * breath * once
    out = out + X['glow'][..., None] * BRASS_LIGHT * (0.06 + 0.16 * breath) * once
    # A slow sheen crosses the hero once per loop, in the first half.
    t = phase / 0.55
    if 0 <= t <= 1:
        s0, s1 = X['span']
        c = s0 + (s1 - s0) * (0.5 - 0.5 * math.cos(math.pi * t))
        d = xx * 0.8 + yy * 0.6
        band = np.exp(-((d - c) / 70) ** 2) * X['alpha']
        out = out + band[..., None] * np.array([1.0, 0.97, 0.9], np.float32) * 0.22
    return out * vignette(0.35)


# ---------------------------------------------------------------- spotlight

def spot_setup(S):
    x0, y0, x1, y1 = S['obj']
    cx = (x0 + x1) / 2
    return dict(c1=cx - 0.13 * W, c2=cx + 0.12 * W,
                bloom=ndimage.gaussian_filter(S['brass_soft'], 9))


def spotlight_frame(S, X, phase):
    im, xx, yy = S['day'], S['xx'], S['yy']
    base = night_base(im, 0.075, np.array([0.55, 0.66, 1.0], np.float32))
    s1 = 140 * math.sin(2 * math.pi * phase)
    s2 = 140 * math.sin(2 * math.pi * phase + math.pi * 0.85)
    light = (cone(xx, yy, X['c1'] + s1, H - 14, 0.26, 55, 620) * 1.15 +
             cone(xx, yy, X['c2'] + s2, H - 14, 0.26, 55, 620) * 1.05)[..., None]
    lit = im * light * WARM * 1.35
    once = 1.0 if S['brass_once'] else 0.45
    glint = S['brass_soft'][..., None] * light * 0.9 * BRASS_LIGHT * once
    bloom = X['bloom'][..., None] * light * BRASS_LIGHT * 0.55 * once
    out = base + lit + glint + bloom
    haze = (cone(xx, yy, X['c1'] + s1, H - 14, 0.55, 90, 900) +
            cone(xx, yy, X['c2'] + s2, H - 14, 0.55, 90, 900))
    out = out + (haze * (yy < S['obj'][1]) * 0.05)[..., None] * WARM
    return out * vignette(0.55)


# -------------------------------------------------------------------- storm

def rain_layer(n, length, angle_deg, alpha, seed, width=1):
    rng = np.random.default_rng(seed)
    layer = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(layer)
    dx, dy = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    for _ in range(n):
        x, y = rng.uniform(-100, W + 100), rng.uniform(0, H)
        L = rng.uniform(*length)
        a = int(255 * rng.uniform(*alpha))
        for off in (0, -H):
            d.line([(x, y + off), (x + dx * L, y + dy * L + off)], fill=a, width=width)
    return ndimage.gaussian_filter(np.asarray(layer).astype(np.float32) / 255, 0.6)


def bolt(seed, x0, x1, y_end):
    rng = np.random.default_rng(seed)
    layer = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(layer)
    pts = [(x0, -10)]
    x, y = x0, -10
    while y < y_end:
        y += rng.uniform(18, 40)
        x += rng.uniform(-28, 22) + (x1 - x0) / 12
        pts.append((x, y))
        if rng.random() < 0.18:
            bx, by = x, y
            for _ in range(int(rng.integers(2, 5))):
                nbx, nby = bx + rng.uniform(-40, 10), by + rng.uniform(15, 30)
                d.line([(bx, by), (nbx, nby)], fill=150, width=2)
                bx, by = nbx, nby
    d.line(pts, fill=255, width=4)
    core = np.asarray(layer).astype(np.float32) / 255
    return core, ndimage.gaussian_filter(core, 10)


def storm_setup(S):
    p = S['p']
    brass = S['brass'] > 0.5
    edge = ndimage.binary_dilation(brass, iterations=3) & ~ndimage.binary_erosion(brass, iterations=1)
    e = edge.astype(np.float32)
    tube = ndimage.gaussian_filter(e, 1.0)
    glow = ndimage.gaussian_filter(e, 14) * 6
    wide = ndimage.gaussian_filter(e, 45) * 18
    if not S['brass_once']:      # a whole brass block: keep the neon from flooding the frame
        glow *= 0.45
        wide *= 0.35
    gy = S['ground_y']
    refl = np.zeros_like(glow)
    rows = np.arange(H)
    ground = rows > gy
    src = np.clip(2 * gy - rows, 0, H - 1)
    refl[ground] = glow[src[ground]]
    refl = ndimage.gaussian_filter(refl, (6, 22)) * 0.55
    neon = hex_rgb(p['outline_dark'])
    core = neon * 0.35 + np.array([1, 1, 1], np.float32) * 0.65
    return dict(tube=tube, glow=glow, wide=wide, refl=refl, neon=neon, core=core,
                rain=[rain_layer(900, (28, 46), 78, (0.10, 0.22), 1),
                      rain_layer(450, (50, 80), 76, (0.18, 0.32), 2, width=2),
                      rain_layer(160, (90, 130), 74, (0.20, 0.35), 3, width=2)],
                bolt=bolt(7, W * 0.92, W * 0.89, H * 0.27))


NEON_FLICKER = {80: 0.15, 81: 1.0, 82: 0.0, 83: 0.0, 84: 0.6, 85: 1.0, 86: 0.3}


def flash_level(f):
    t = f / FPS
    lvl = 0.0
    for t0, peak in ((1.2, 1.0), (1.42, 0.75), (4.4, 0.45)):
        dt = t - t0
        if 0 <= dt < 0.35:
            lvl = max(lvl, peak * math.exp(-dt * 11) * (1 if int(dt * FPS) != 2 else 0.35))
    return lvl


def storm_frame(S, X, f, n, still=False):
    im, xx, yy = S['day'], S['xx'], S['yy']
    flash = 0.5 if still else flash_level(f)
    on = 1.0 if still else NEON_FLICKER.get(f % n, 1.0)
    base = night_base(im, 0.15, np.array([0.52, 0.62, 0.80], np.float32))
    base = np.clip((base - 0.01) * 1.15, 0, 1)
    nsum = on * (X['tube'][..., None] * X['core'] * 0.95 + X['glow'][..., None] * X['neon'] * 0.30 +
                 X['wide'][..., None] * X['neon'] * 0.07)
    spill = on * np.clip(X['wide'] * 0.9 + X['glow'] * 0.12, 0, 1)[..., None] * im * X['neon'] * 0.8
    refl = on * X['refl'][..., None] * X['neon']
    brasslit = on * S['brass_soft'][..., None] * im * 0.55
    out = base + spill + brasslit + nsum + refl
    if flash > 0:
        dirl = np.clip(1.15 - (np.abs(xx - W) / W) * 0.6 - (yy / H) * 0.5, 0, 1)[..., None]
        out = out + im * flash * 1.1 * dirl * np.array([0.85, 0.92, 1.0], np.float32)
        core, halo = X['bolt']
        out = out + (core[..., None] * 1.2 + halo[..., None] * 0.9) * min(1.0, flash * 2) * \
            np.array([0.9, 0.95, 1.0], np.float32)
    for kk, (layer, speed) in enumerate(zip(X['rain'], (1, 2, 3))):
        shift = 0 if still else int(round(H * speed * (f / n))) % H
        r = np.roll(layer, shift, axis=0)
        out = out + r[..., None] * (0.16 + 0.12 * kk + flash * 0.7) * np.array([0.78, 0.86, 0.95], np.float32)
    return out * vignette(0.6)


# --------------------------------------------------------------------- snow

def flakes(n, r, alpha, seed, speeds, sway):
    rng = np.random.default_rng(seed)
    return dict(x=rng.uniform(-40, W + 40, n), y=rng.uniform(0, H, n), r=rng.uniform(*r, n),
                a=rng.uniform(*alpha, n), v=rng.choice(speeds, n), ph=rng.uniform(0, 1, n),
                k=rng.choice((1, 2), n), amp=rng.uniform(*sway, n))


def draw_flakes(F, phase, blur):
    layer = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(layer)
    ys = (F['y'] + F['v'] * H * phase) % (H + 40) - 20
    xs = F['x'] + F['amp'] * np.sin(2 * math.pi * (F['k'] * phase + F['ph']))
    for x, y, r, a in zip(xs, ys, F['r'], F['a']):
        d.ellipse([x - r, y - r, x + r, y + r], fill=int(255 * a))
    arr = np.asarray(layer).astype(np.float32) / 255
    return ndimage.gaussian_filter(arr, blur) if blur else arr


def snow_setup(S):
    xx, yy = S['xx'], S['yy']
    rng = np.random.default_rng(11)
    # Snow on the hero's upward faces: the top-face mask, thickened upward a few
    # pixels and given a soft, lumpy edge.
    top = S['top']
    noise = ndimage.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), 3)
    noise /= noise.std()
    lumps = ndimage.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), 9)
    lumps /= lumps.std()
    thick = np.maximum(top, ndimage.shift(top, (-4, 0), order=0))
    thick = ndimage.binary_closing(thick > 0.5, iterations=2).astype(np.float32)
    cap = np.clip(ndimage.gaussian_filter(thick, 1.2) * 1.4 + 0.12 * noise * thick, 0, 1)
    cap = cap * (S['body'][..., 3] > 0.2) + ndimage.gaussian_filter(thick, 1.5) * 0.4 * (S['body'][..., 3] <= 0.2)
    # Ground: snow, a little uneven, bluish in the shadow.
    gnoise = ndimage.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), (2, 14))
    gnoise /= gnoise.std()
    ft = np.clip((yy - S['horizon']) / (H - S['horizon']), 0, 1)[..., None]
    floor = SNOW * (0.97 - 0.08 * ft) + 0.015 * gnoise[..., None]
    t = (yy / H)[..., None]
    wall = np.array([0.82, 0.84, 0.88], np.float32) * (1 - t) + np.array([0.74, 0.76, 0.80], np.float32) * t
    im = day_scene(S, wall=wall, floor=floor, shadow_k=0.35)
    # tint the cast shadow on the snow blue
    im = im + (S['sa'] * S['floor'][..., 0] * (S['body'][..., 3] < 0.5))[..., None] * \
        np.array([-0.06, -0.02, 0.05], np.float32)
    # Shade the snow with the face it lies on (its normal's light), so a curved
    # top keeps its curve; flat tops are one shade and come out as before.
    body_lum = (S['body'][..., :3] * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1)
    on = cap > 0.05
    ref = float(np.median(body_lum[on])) if on.any() else 0.5
    form = np.clip(1 + 0.6 * (body_lum - ref), 0.82, 1.08) * on + (1 - on)
    snow_tex = 0.93 + 0.025 * noise.clip(-1, 1) + 0.03 * lumps.clip(-1.5, 1.5)
    im = im * (1 - cap[..., None]) + SNOW * (snow_tex * form)[..., None] * cap[..., None]
    # keep the brass detail showing through a thin dusting
    im = im * (1 - S['brass'][..., None] * cap[..., None] * 0.35) + \
        S['body'][..., :3] * (S['brass'][..., None] * cap[..., None] * 0.35)
    return dict(im=im, cap=cap,
                bloom=ndimage.gaussian_filter(S['brass_soft'], 16),
                far=flakes(700, (0.9, 1.6), (0.35, 0.65), 21, (1,), (6, 18)),
                mid=flakes(260, (1.8, 2.8), (0.55, 0.85), 22, (1,), (12, 30)),
                near=flakes(70, (3.5, 6.0), (0.55, 0.9), 23, (2,), (20, 45)))


def snow_frame(S, X, phase):
    im, yy = X['im'], S['yy']
    lum = (im * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
    base = (im * 0.6 + lum * 0.4) * 0.80 * np.array([0.80, 0.87, 1.0], np.float32)
    # dusk sky light from above, a touch brighter at the top of the wall
    t = (yy / H)[..., None]
    base = base * (1.10 - 0.16 * t)
    cap = X['cap'][..., None]
    base = base * (1 - 0.45 * cap) + im * np.array([0.86, 0.91, 1.0], np.float32) * 0.92 * (0.45 * cap)
    once = 1.0 if S['brass_once'] else 0.45
    warm = 0.92 + 0.08 * math.sin(2 * math.pi * phase)
    out = base + S['brass_soft'][..., None] * S['body'][..., :3] * 0.55 * warm * once
    out = out + X['bloom'][..., None] * BRASS_LIGHT * 0.45 * warm * once
    for name, blur, lvl in (('far', 0, 0.55), ('mid', 0.6, 0.8), ('near', 1.8, 0.85)):
        L = draw_flakes(X[name], phase, blur)
        out = out * (1 - L[..., None] * lvl) + SNOW * L[..., None] * lvl
    return out * vignette(0.5)


# ------------------------------------------------------------------ output

def to_u8(a):
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def encode(frames_iter, out_mp4):
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
           '-s', f'{W}x{H}', '-framerate', str(FPS), '-i', '-',
           '-vf', 'format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-crf', '21',
           '-tune', 'film', '-movflags', '+faststart', '-an', out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fr in frames_iter:
        proc.stdin.write(to_u8(fr).tobytes())
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError('ffmpeg failed for ' + out_mp4)


def build(key, root, out, only=None, frames=None):
    S = stage(key, root)
    d = os.path.join(out, key, 'motion')
    os.makedirs(d, exist_ok=True)
    todo = only or list(FRAMES)
    for v in todo:
        n = frames if frames is not None else FRAMES[v]
        base = os.path.join(d, f'{key}-{v}')
        if v == 'calm':
            X = calm_setup(S)
            still = calm_frame(S, X, 0.30)
            gen = (calm_frame(S, X, f / n) for f in range(n))
        elif v == 'night-spotlight':
            X = spot_setup(S)
            still = spotlight_frame(S, X, 0.0)
            gen = (spotlight_frame(S, X, f / n) for f in range(n))
        elif v == 'night-storm':
            X = storm_setup(S)
            still = storm_frame(S, X, 0, n, still=True)
            gen = (storm_frame(S, X, f, n) for f in range(n))
        else:
            X = snow_setup(S)
            still = snow_frame(S, X, 0.0)
            gen = (snow_frame(S, X, f / n) for f in range(n))
        Image.fromarray(to_u8(still)).save(base + '.png', optimize=True)
        if n > 0:
            encode(gen, base + '.mp4')
        print(f'{key}: {v}', flush=True)


if __name__ == '__main__':
    args = sys.argv[1:]
    only, frames = None, None
    if '--only' in args:
        i = args.index('--only'); only = args[i + 1].split(','); del args[i:i + 2]
    if '--frames' in args:
        i = args.index('--frames'); frames = int(args[i + 1]); del args[i:i + 2]
    root = args[0]
    out = args[1] if len(args) > 1 else root
    keys = args[2:] or [k for k in PRODUCTS]
    for k in keys:
        build(k, root, out, only, frames)

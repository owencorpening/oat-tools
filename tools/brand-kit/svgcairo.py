"""Render the small SVG subset the brand kit writes, straight through the
system's libcairo (ctypes), so no Python packages are needed.

Supports: svg viewBox, g (transform, opacity, fill), rect (rx), polygon,
polyline, circle, ellipse, path (all commands), fill, fill-opacity,
fill-rule, opacity, stroke, stroke-width, stroke-opacity, stroke-linejoin,
stroke-linecap, and transforms translate/scale/rotate/skewX/skewY/matrix.
Usage: python3 svgcairo.py in.svg out.png [width]
"""
import ctypes, ctypes.util, math, re, sys
import xml.etree.ElementTree as ET

_c = ctypes.CDLL(ctypes.util.find_library('cairo') or 'libcairo.so.2')
D = ctypes.c_double
P = ctypes.c_void_p


class Matrix(ctypes.Structure):
    _fields_ = [(n, D) for n in ('xx', 'yx', 'xy', 'yy', 'x0', 'y0')]


for name, args, res in [
    ('cairo_image_surface_create', [ctypes.c_int, ctypes.c_int, ctypes.c_int], P),
    ('cairo_create', [P], P),
    ('cairo_destroy', [P], None),
    ('cairo_surface_destroy', [P], None),
    ('cairo_surface_write_to_png', [P, ctypes.c_char_p], ctypes.c_int),
    ('cairo_save', [P], None), ('cairo_restore', [P], None),
    ('cairo_transform', [P, ctypes.POINTER(Matrix)], None),
    ('cairo_scale', [P, D, D], None),
    ('cairo_new_path', [P], None),
    ('cairo_move_to', [P, D, D], None), ('cairo_line_to', [P, D, D], None),
    ('cairo_curve_to', [P, D, D, D, D, D, D], None),
    ('cairo_close_path', [P], None),
    ('cairo_set_source_rgba', [P, D, D, D, D], None),
    ('cairo_fill_preserve', [P], None), ('cairo_stroke', [P], None),
    ('cairo_fill', [P], None),
    ('cairo_set_line_width', [P, D], None),
    ('cairo_set_line_join', [P, ctypes.c_int], None),
    ('cairo_set_line_cap', [P, ctypes.c_int], None),
    ('cairo_set_fill_rule', [P, ctypes.c_int], None),
    ('cairo_push_group', [P], None), ('cairo_pop_group_to_source', [P], None),
    ('cairo_paint_with_alpha', [P, D], None),
    ('cairo_set_antialias', [P, ctypes.c_int], None),
]:
    f = getattr(_c, name)
    f.argtypes, f.restype = args, res

NAMED = {'black': '#000000', 'white': '#FFFFFF', 'none': None}


def rgb(c):
    c = NAMED.get(c, c)
    if c is None:
        return None
    c = c.lstrip('#')
    if len(c) == 3:
        c = ''.join(ch * 2 for ch in c)
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


_num = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


def nums(s):
    return [float(x) for x in _num.findall(s)]


def parse_transform(s):
    m = [1, 0, 0, 1, 0, 0]

    def mul(a, b):  # a then b applied?  result = a * b (b applied first)
        return [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1],
                a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
                a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]]
    for name, args in re.findall(r'(\w+)\s*\(([^)]*)\)', s or ''):
        a = nums(args)
        if name == 'translate':
            t = [1, 0, 0, 1, a[0], a[1] if len(a) > 1 else 0]
        elif name == 'scale':
            t = [a[0], 0, 0, a[1] if len(a) > 1 else a[0], 0, 0]
        elif name == 'rotate':
            r = math.radians(a[0])
            t = [math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0]
            if len(a) == 3:
                t = mul(mul([1, 0, 0, 1, a[1], a[2]], t), [1, 0, 0, 1, -a[1], -a[2]])
        elif name == 'skewX':
            t = [1, 0, math.tan(math.radians(a[0])), 1, 0, 0]
        elif name == 'skewY':
            t = [1, math.tan(math.radians(a[0])), 0, 1, 0, 0]
        elif name == 'matrix':
            t = a[:6]
        else:
            continue
        m = mul(m, t)
    return m


# --- path data -> list of subpaths of ('M',x,y) ('L',x,y) ('C',...) ('Z',) ---

def _arc(x1, y1, rx, ry, phi, fa, fs, x2, y2):
    """SVG arc to cubic segments (endpoint parameterisation)."""
    if rx == 0 or ry == 0:
        return [('L', x2, y2)]
    phi = math.radians(phi)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0, num / den)) * (-1 if fa == fs else 1)
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    n = max(1, int(math.ceil(abs(dt) / (math.pi / 2))))
    d = dt / n
    k = 4 / 3 * math.tan(d / 4)
    out = []
    for i in range(n):
        a1, a2 = t1 + i * d, t1 + (i + 1) * d

        def pt(a, dd=0):
            ex, ey = math.cos(a), math.sin(a)
            return ex, ey
        e1x, e1y = math.cos(a1), math.sin(a1)
        e2x, e2y = math.cos(a2), math.sin(a2)
        q = [(e1x - k * e1y, e1y + k * e1x), (e2x + k * e2y, e2y - k * e2x), (e2x, e2y)]
        seg = []
        for ux, uy in q:
            X, Y = rx * ux, ry * uy
            seg += [cp * X - sp * Y + cx, sp * X + cp * Y + cy]
        out.append(('C', *seg))
    return out


def parse_d(d):
    toks = re.findall(r'[MmLlHhVvCcSsQqTtAaZz]|' + _num.pattern, d)
    i, cmd = 0, None
    x = y = sx = sy = 0.0
    lc = lq = None
    subs, cur = [], None

    def take(n):
        nonlocal i
        v = [float(t) for t in toks[i:i + n]]
        i += n
        return v
    while i < len(toks):
        t = toks[i]
        if re.match(r'[A-Za-z]', t):
            cmd = t
            i += 1
            if cmd in 'Zz':
                if cur is not None:
                    cur.append(('Z',))
                x, y = sx, sy
                lc = lq = None
                continue
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = (x, y) if rel else (0, 0)
        if C == 'M':
            a = take(2)
            x, y = a[0] + ox, a[1] + oy
            sx, sy = x, y
            cur = [('M', x, y)]
            subs.append(cur)
            cmd = 'l' if rel else 'L'
            lc = lq = None
            continue
        if cur is None or (cur and cur[-1][0] == 'Z'):
            cur = [('M', x, y)]
            subs.append(cur)
        if C == 'L':
            a = take(2)
            x, y = a[0] + ox, a[1] + oy
            cur.append(('L', x, y)); lc = lq = None
        elif C == 'H':
            a = take(1)
            x = a[0] + (x if rel else 0)
            cur.append(('L', x, y)); lc = lq = None
        elif C == 'V':
            a = take(1)
            y = a[0] + (y if rel else 0)
            cur.append(('L', x, y)); lc = lq = None
        elif C == 'C':
            a = take(6)
            c1 = (a[0] + ox, a[1] + oy); c2 = (a[2] + ox, a[3] + oy)
            x, y = a[4] + ox, a[5] + oy
            cur.append(('C', *c1, *c2, x, y)); lc = c2; lq = None
        elif C == 'S':
            a = take(4)
            c1 = (2 * x - lc[0], 2 * y - lc[1]) if lc else (x, y)
            c2 = (a[0] + ox, a[1] + oy)
            x, y = a[2] + ox, a[3] + oy
            cur.append(('C', *c1, *c2, x, y)); lc = c2; lq = None
        elif C in 'QT':
            if C == 'Q':
                a = take(4)
                q = (a[0] + ox, a[1] + oy)
                nx, ny = a[2] + ox, a[3] + oy
            else:
                a = take(2)
                q = (2 * x - lq[0], 2 * y - lq[1]) if lq else (x, y)
                nx, ny = a[0] + ox, a[1] + oy
            c1 = (x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y))
            c2 = (nx + 2 / 3 * (q[0] - nx), ny + 2 / 3 * (q[1] - ny))
            cur.append(('C', *c1, *c2, nx, ny))
            x, y = nx, ny; lq = q; lc = None
        elif C == 'A':
            a = take(7)
            nx, ny = a[5] + ox, a[6] + oy
            cur += _arc(x, y, a[0], a[1], a[2], int(a[3]), int(a[4]), nx, ny)
            x, y = nx, ny; lc = lq = None
    return subs


def _trace(cr, subs):
    _c.cairo_new_path(cr)
    for sp in subs:
        for s in sp:
            if s[0] == 'M':
                _c.cairo_move_to(cr, s[1], s[2])
            elif s[0] == 'L':
                _c.cairo_line_to(cr, s[1], s[2])
            elif s[0] == 'C':
                _c.cairo_curve_to(cr, *s[1:])
            else:
                _c.cairo_close_path(cr)


def _shape(el):
    tag = el.tag.split('}')[-1]
    g = lambda k, d=0.0: float(el.get(k, d))
    if tag == 'path':
        return parse_d(el.get('d', ''))
    if tag == 'rect':
        x, y, w, h = g('x'), g('y'), g('width'), g('height')
        rx = float(el.get('rx', el.get('ry', 0)))
        ry = float(el.get('ry', rx))
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if rx <= 0:
            return parse_d(f'M{x},{y}H{x + w}V{y + h}H{x}Z')
        return parse_d(f'M{x + rx},{y}H{x + w - rx}A{rx},{ry} 0 0 1 {x + w},{y + ry}'
                       f'V{y + h - ry}A{rx},{ry} 0 0 1 {x + w - rx},{y + h}H{x + rx}'
                       f'A{rx},{ry} 0 0 1 {x},{y + h - ry}V{y + ry}A{rx},{ry} 0 0 1 {x + rx},{y}Z')
    if tag in ('polygon', 'polyline'):
        n = nums(el.get('points', ''))
        d = 'M' + ' '.join(f'{n[i]},{n[i + 1]}' for i in range(0, len(n), 2))
        return parse_d(d + ('Z' if tag == 'polygon' else ''))
    if tag in ('circle', 'ellipse'):
        cx, cy = g('cx'), g('cy')
        rx = g('r') if tag == 'circle' else g('rx')
        ry = g('r') if tag == 'circle' else g('ry')
        return parse_d(f'M{cx - rx},{cy}A{rx},{ry} 0 1 0 {cx + rx},{cy}A{rx},{ry} 0 1 0 {cx - rx},{cy}Z')
    return None


INHERIT = ('fill', 'fill-opacity', 'fill-rule', 'stroke', 'stroke-width',
           'stroke-opacity', 'stroke-linejoin', 'stroke-linecap')


def _style(el, st):
    st = dict(st)
    for k in INHERIT:
        if el.get(k) is not None:
            st[k] = el.get(k)
    for decl in (el.get('style') or '').split(';'):
        if ':' in decl:
            k, v = [s.strip() for s in decl.split(':', 1)]
            if k in INHERIT or k == 'opacity':
                st[k] = v
    return st


def _draw(cr, el, st):
    tag = el.tag.split('}')[-1]
    if tag in ('title', 'desc', 'metadata', 'defs'):
        return
    st = _style(el, st)
    op = float(el.get('opacity', 1))
    _c.cairo_save(cr)
    if el.get('transform'):
        m = parse_transform(el.get('transform'))
        _c.cairo_transform(cr, ctypes.byref(Matrix(*m)))
    if op < 1:
        _c.cairo_push_group(cr)
    if tag in ('g', 'svg'):
        for ch in el:
            _draw(cr, ch, st)
    else:
        subs = _shape(el)
        if subs:
            _trace(cr, subs)
            fill = rgb(st.get('fill', '#000'))
            stroke = rgb(st.get('stroke', 'none'))
            if fill:
                _c.cairo_set_fill_rule(cr, 1 if st.get('fill-rule') == 'evenodd' else 0)
                _c.cairo_set_source_rgba(cr, *fill, float(st.get('fill-opacity', 1)))
                _c.cairo_fill_preserve(cr)
            if stroke:
                _c.cairo_set_line_width(cr, float(st.get('stroke-width', 1)))
                _c.cairo_set_line_join(cr, {'round': 1, 'bevel': 2}.get(st.get('stroke-linejoin'), 0))
                _c.cairo_set_line_cap(cr, {'round': 1, 'square': 2}.get(st.get('stroke-linecap'), 0))
                _c.cairo_set_source_rgba(cr, *stroke, float(st.get('stroke-opacity', 1)))
                _c.cairo_stroke(cr)
            _c.cairo_new_path(cr)
    if op < 1:
        _c.cairo_pop_group_to_source(cr)
        _c.cairo_paint_with_alpha(cr, op)
    _c.cairo_restore(cr)


def render(svg_text, out_png, width=None, height=None):
    root = ET.fromstring(svg_text)
    vb = nums(root.get('viewBox', '')) or [0, 0, float(root.get('width')), float(root.get('height'))]
    W = width or int(round(float(re.sub('[^0-9.]', '', root.get('width', str(vb[2]))))))
    H = height or int(round(W * vb[3] / vb[2]))
    surf = _c.cairo_image_surface_create(0, W, H)
    cr = _c.cairo_create(surf)
    _c.cairo_scale(cr, W / vb[2], H / vb[3])
    _c.cairo_transform(cr, ctypes.byref(Matrix(1, 0, 0, 1, -vb[0], -vb[1])))
    for ch in root:
        _draw(cr, ch, {})
    _c.cairo_surface_write_to_png(surf, out_png.encode())
    _c.cairo_destroy(cr)
    _c.cairo_surface_destroy(surf)


if __name__ == '__main__':
    render(open(sys.argv[1]).read(), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else None)

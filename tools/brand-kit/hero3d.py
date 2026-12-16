"""A tiny oblique-3D kit for the product hero art.

Same projection and light as the original type-block hero: depth runs up and to
the right at 45 degrees, drawn at half length; light comes from behind,
upper left, so the shadow falls forward and to the right on the ground.
Faces facing the viewer are the product colour, tops are lighter, right
sides darker. Output is plain SVG (paths and polygons only).

World axes: X right, Y up, Z away from the viewer. Ground is Y = 0.
"""
import math
from svgcairo import parse_d

K = 0.5                       # depth drawn at half length (cabinet)
VIEW = (0.5, 0.5, -1.0)       # towards the viewer
SUN = (1.130, -0.963)         # shadow offset per unit height: dX, dZ


def proj(p):
    X, Y, Z = p
    return (X + K * Z, -Y - K * Z)


def shadow_proj(p):
    X, Y, Z = p
    return proj((X + SUN[0] * Y, 0.0, Z + SUN[1] * Y))


def add(a, b): return tuple(x + y for x, y in zip(a, b))
def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def mul(a, k): return tuple(x * k for x in a)
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a):
    n = math.sqrt(dot(a, a)) or 1.0
    return mul(a, 1 / n)


def rot_x(v, deg):
    """Rotate a vector about the X axis (tilts things back for positive deg)."""
    r = math.radians(deg)
    x, y, z = v
    return (x, y * math.cos(r) - z * math.sin(r), y * math.sin(r) + z * math.cos(r))


def rot_z(v, deg):
    r = math.radians(deg)
    x, y, z = v
    return (x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r), z)


# --- colour ---------------------------------------------------------------

def _rgb(h):
    h = h.lstrip('#')
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _hex(c):
    return '#%02X%02X%02X' % tuple(max(0, min(255, round(v))) for v in c)


def mix(a, b, t):
    A, B = _rgb(a), _rgb(b)
    return _hex([x + (y - x) * t for x, y in zip(A, B)])


class Mat:
    """front: faces looking at the viewer; top: faces looking up; side:
    faces looking right. Faces in between blend."""

    def __init__(self, front, top, side, under=None):
        self.front, self.top, self.side = front, top, side
        self.under = under or mix(side, '#000000', 0.25)

    def shade(self, n):
        w = [max(0.0, -n[2]), max(0.0, n[1]) * 1.0, max(0.0, n[0]), max(0.0, -n[1]) * 0.7]
        cols = [self.front, self.top, self.side, self.under]
        s = sum(w) or 1.0
        acc = [0.0, 0.0, 0.0]
        for wi, c in zip(w, cols):
            for i, v in enumerate(_rgb(c)):
                acc[i] += wi / s * v
        return _hex(acc)


# --- shapes -----------------------------------------------------------------

def _flatten(sp, tol=1.5):
    pts = []
    for s in sp:
        if s[0] == 'M':
            pts.append((s[1], s[2]))
        elif s[0] == 'L':
            pts.append((s[1], s[2]))
        elif s[0] == 'C':
            x0, y0 = pts[-1]
            c = s[1:]
            L = math.dist((x0, y0), c[0:2]) + math.dist(c[0:2], c[2:4]) + math.dist(c[2:4], c[4:6])
            n = max(2, min(24, int(L / tol / 3) + 2))
            for i in range(1, n + 1):
                t = i / n
                mt = 1 - t
                pts.append((mt ** 3 * x0 + 3 * mt * mt * t * c[0] + 3 * mt * t * t * c[2] + t ** 3 * c[4],
                            mt ** 3 * y0 + 3 * mt * mt * t * c[1] + 3 * mt * t * t * c[3] + t ** 3 * c[5]))
    # drop duplicate closing point
    if len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-6:
        pts.pop()
    return pts


def _area(pts):
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
               for i in range(len(pts))) / 2


def _f(v):
    s = f'{v:.2f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def _d(subs):
    out = []
    for sp in subs:
        for s in sp:
            if s[0] == 'M':
                out.append(f'M{_f(s[1])} {_f(s[2])}')
            elif s[0] == 'L':
                out.append(f'L{_f(s[1])} {_f(s[2])}')
            elif s[0] == 'C':
                out.append('C' + ' '.join(_f(v) for v in s[1:]))
            else:
                out.append('Z')
    return ''.join(out)


class Plane:
    """Maps shape coordinates (u right, v down, like SVG) into the world."""

    def __init__(self, origin, eu, ev):
        self.o, self.eu, self.ev = origin, eu, ev

    def at(self, u, v, off=(0, 0, 0)):
        return add(add(add(self.o, mul(self.eu, u)), mul(self.ev, v)), off)


def _map_subs(subs, f):
    out = []
    for sp in subs:
        n = []
        for s in sp:
            if s[0] in 'ML':
                n.append((s[0], *f(s[1], s[2])))
            elif s[0] == 'C':
                a, b, c = f(s[1], s[2]), f(s[3], s[4]), f(s[5], s[6])
                n.append(('C', *a, *b, *c))
            else:
                n.append(('Z',))
        out.append(n)
    return out


def xf(shape, fn):
    """Apply a 2D point function to a shape (d string or parsed subpaths)."""
    subs = parse_d(shape) if isinstance(shape, str) else shape
    return _map_subs(subs, fn)


def affine2(a, b, c, d, e, f):
    return lambda u, v: (a * u + c * v + e, b * u + d * v + f)


def rot2(deg, cx=0, cy=0):
    r = math.radians(deg)
    co, si = math.cos(r), math.sin(r)
    return lambda u, v: (cx + co * (u - cx) - si * (v - cy), cy + si * (u - cx) + co * (v - cy))


def bbox2(shape):
    subs = parse_d(shape) if isinstance(shape, str) else shape
    pts = [p for sp in subs for p in _flatten(sp)]
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))


def _poly_d(pts):
    return 'M' + 'L'.join(f'{_f(x)} {_f(y)}' for x, y in pts) + 'Z'


class Scene:
    def __init__(self):
        self.items = []      # (svg string, list of screen points)
        self.shadows = []    # screen polygons (point lists) / path d

    # internal
    def _emit(self, d, fill, pts, extra=''):
        self.items.append((f'<path d="{d}" fill="{fill}"{extra}/>', pts))

    def extrude(self, shape, plane, ew, depth, mat, cast=True, cap_fill=None):
        """Extrude a 2D shape (SVG path d, or parsed subpaths) laid on
        `plane` by `depth` along unit vector ew. Draws visible walls, then
        the visible cap."""
        subs = parse_d(shape) if isinstance(shape, str) else shape
        eu, ev = norm(plane.eu), norm(plane.ev)
        su, sv = math.sqrt(dot(plane.eu, plane.eu)), math.sqrt(dot(plane.ev, plane.ev))
        back = mul(ew, depth)
        polys = [_flatten(sp) for sp in subs]
        main = max(polys, key=lambda p: abs(_area(p)))
        sgn = 1 if _area(main) > 0 else -1
        walls = []
        for poly in polys:
            for i in range(len(poly)):
                p, q = poly[i], poly[(i + 1) % len(poly)]
                du, dv = (q[0] - p[0]) * su, (q[1] - p[1]) * sv
                if abs(du) + abs(dv) < 1e-9:
                    continue
                nu, nv = (dv, -du) if sgn > 0 else (-dv, du)
                n = norm(add(mul(eu, nu), mul(ev, nv)))
                P0, Q0 = plane.at(*p), plane.at(*q)
                quad = [P0, Q0, add(Q0, back), add(P0, back)]
                walls.append((n, quad))
                if cast:
                    self.shadows.append([shadow_proj(x) for x in quad])
        front_n = mul(norm(ew), -1)
        front_vis = dot(front_n, VIEW) > 0
        cap_off = (0, 0, 0) if front_vis else back
        cap_n = front_n if front_vis else norm(ew)
        vis = [(n, q) for n, q in walls if dot(n, VIEW) > 1e-6]
        vis.sort(key=lambda w: dot(mul(add(add(w[1][0], w[1][1]), add(w[1][2], w[1][3])), 0.25), VIEW))
        for n, quad in vis:
            col = mat.shade(n)
            pts = [proj(x) for x in quad]
            self._emit(_poly_d(pts), col, pts, f' stroke="{col}" stroke-width="0.6" stroke-linejoin="round"')
        cap = _map_subs(subs, lambda u, v: proj(plane.at(u, v, cap_off)))
        fill = cap_fill or mat.shade(cap_n)
        self._emit(_d(cap), fill, [proj(plane.at(u, v, cap_off)) for poly in polys for (u, v) in poly])
        if cast:
            for off in ((0, 0, 0), back):
                self.shadows.append(_map_subs(subs, lambda u, v, o=off: shadow_proj(plane.at(u, v, o))))
        return cap_off

    def decal(self, shape, plane, fill, off=(0, 0, 0), extra=''):
        """Paint a flat shape onto a plane (no thickness). fill may be
        'none' with a stroke in extra."""
        subs = parse_d(shape) if isinstance(shape, str) else shape
        mapped = _map_subs(subs, lambda u, v: proj(plane.at(u, v, off)))
        pts = [tuple(s[-2:]) for sp in mapped for s in sp if s[0] != 'Z']
        self._emit(_d(mapped), fill, pts, extra)

    def box(self, o, size, mat, cast=True, ex=(1, 0, 0), ey=(0, 1, 0), ez=(0, 0, 1)):
        """Axis box from corner o (min X, min Y, min Z) of size (w, h, d);
        the axes may be rotated by passing ex, ey, ez."""
        w, h, d = size
        pl = Plane(add(o, mul(ey, h)), ex, mul(ey, -1))
        return self.extrude(f'M0,0H{w}V{h}H0Z', pl, ez, d, mat, cast)

    def svg(self, size=512, box=(72, 68, 472, 432), mode='light', pad_scale=1.0):
        pts = [p for _, ps in self.items for p in ps]
        for sh in self.shadows:
            if sh and isinstance(sh[0], tuple) and len(sh[0]) == 2 and not isinstance(sh[0][0], str):
                pts += sh
            else:
                pts += [s[-2:] for sp in sh for s in sp if s[0] != 'Z']
        x0 = min(p[0] for p in pts); x1 = max(p[0] for p in pts)
        y0 = min(p[1] for p in pts); y1 = max(p[1] for p in pts)
        bw, bh = box[2] - box[0], box[3] - box[1]
        s = min(bw / (x1 - x0), bh / (y1 - y0)) * pad_scale
        tx = (box[0] + box[2]) / 2 - s * (x0 + x1) / 2
        ty = (box[1] + box[3]) / 2 - s * (y0 + y1) / 2
        sh_d = []
        for sh in self.shadows:
            if sh and isinstance(sh[0], tuple) and len(sh[0]) == 2 and not isinstance(sh[0][0], str):
                sh_d.append(_poly_d(sh))
            else:
                sh_d.append(_d(sh))
        if mode == 'dark':
            bg = f'<rect width="{size}" height="{size}" rx="{72 * size / 512:g}" fill="#1E2226"/>'
            sh_col, sh_op = '#0B0D0F', 0.8
        elif mode == 'onink':          # for placing on an ink background
            bg, sh_col, sh_op = '', '#0B0D0F', 0.8
        else:
            bg, sh_col, sh_op = '', '#1E2226', 0.26
        shadow = (f'<g opacity="{sh_op}" fill="{sh_col}" stroke="{sh_col}" stroke-width="0.6" '
                  f'stroke-linejoin="round">' + ''.join(f'<path d="{d}"/>' for d in sh_d) + '</g>')
        body = ''.join(svg for svg, _ in self.items)
        k = size / 512
        return (f'{bg}<g transform="translate({_f(tx * k)} {_f(ty * k)}) scale({s * k:.5f})">'
                f'{shadow}{body}</g>')

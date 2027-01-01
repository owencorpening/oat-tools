"""The brand kit generator: one made-up product is built for real into a
temporary folder, and every product in products.py is checked without drawing.

    npm test -- tools/brand-kit

Uses the packages in tools/brand-kit/.venv if it is there (README.md, Setup).
What needs a package or tool this computer lacks is skipped, with the reason.
"""
import glob
import hashlib
import importlib.util
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
VENV = glob.glob(os.path.join(
    KIT, '.venv', 'lib', f'python{sys.version_info[0]}.{sys.version_info[1]}', 'site-packages'))
os.environ.pop('BRAND_KIT_PRIVATE', None)
os.environ['BRAND_KIT_DATE'] = '2026-01-02'
sys.path[:0] = [KIT] + VENV

MISSING = [m for m in ('cairosvg', 'uharfbuzz', 'fontTools', 'brotli', 'numpy', 'PIL')
           if importlib.util.find_spec(m) is None]
try:
    import heroes       # stands in for missing text packages, so products.py still loads
    import assets
    import brandlib
    import gen
    import layers
    import products
    NO_KIT = None
except OSError as e:    # the system's libcairo
    NO_KIT = f'needs libcairo: {e}'
NO_DRAWING = NO_KIT or (f'needs {", ".join(MISSING)} (see Setup in tools/brand-kit/README.md)' if MISSING else None)

KEY = 'nutmeg-sample'
# Everything a kit can have, and the newest options: no web address, no motion
# loops, a maskable icon that fits the circle. The & must survive into the SVGs.
PRIVATE = '''
from brandlib import LIMESTONE, BRASS_LIGHT

def glyph(face):
    return (f'<rect x="28" y="24" width="72" height="60" rx="8" fill="{LIMESTONE}"/>'
            f'<circle cx="64" cy="54" r="14" fill="{BRASS_LIGHT}"/>')

PRODUCTS = {'nutmeg-sample': dict(
    name='Nutmeg & Sample', line='A made-up product, for the tests <only>.', endorsed=False,
    url=None, motion=False, maskable_scale=0.61, store='cws', view_icon='<path d="M4 4h16v16H4z" fill="currentColor"/>',
    site_card=dict(line='Its page.', url='example.com/sample', use='Its page'),
    build_setup=['export BRAND_KIT_DATE=2026-01-02'],
    face='#335577', lip='#223A52', outline_light='#112233', outline_dark='#AACCEE',
    accent_on_light='#335577', accent_on_dark='#AACCEE', glyph=glyph,
    swatches=[('Face', '#335577', 'Icon face'), ('Lip', '#223A52', 'Icon lip')])}
PLATFORMS = {'nutmeg-sample': ['github', 'og', 'email', 'web-favicons', 'web-app', 'stripe', 'avatar', 'vscode',
                               'vscode-view', 'google-oauth', 'chrome', 'linux', 'windows']}
WHY = {'nutmeg-sample': 'Every platform there is.'}
ORDER = ['nutmeg-sample']
LINEUP = [('Nutmeg & Sample', 'Standalone', 'nutmeg-sample')]

def builders(h):
    def hero(p):
        sc = h.Scene()
        sc.box((0, 0, 0), (180, 200, 50), h.pmat(p))
        sc.box((60, 200, 10), (60, 20, 30), h.BRASS_M)
        return sc
    return {'nutmeg-sample': hero}
'''


def read(*path):
    with open(os.path.join(*path), encoding='utf-8') as f:
        return f.read()


def files(root):
    return {os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs}


def hashes(root):
    out = {}
    for f in files(root):
        with open(os.path.join(root, f), 'rb') as h:
            out[f] = hashlib.sha256(h.read()).hexdigest()
    return out


def python(*args, private=None):
    env = {**os.environ, 'PYTHONPATH': os.pathsep.join([KIT] + VENV + [os.environ.get('PYTHONPATH', '')]),
           'PYTHONDONTWRITEBYTECODE': '1'}
    if private:
        env['BRAND_KIT_PRIVATE'] = private
    return subprocess.run([sys.executable, *args], env=env, capture_output=True, text=True)


def run(private, script, *args):
    return python(os.path.join(KIT, script), *args, private=private)


def build(private, out):
    for script, args in (('gen.py', [out]), ('heroes.py', [out]), ('assets.py', [out, out])):
        r = run(private, script, *args, KEY)
        if r.returncode:
            raise AssertionError(f'{script} failed:\n{r.stderr}')


def setUpModule():
    """Make the static fonts, once and side by side: the slowest part of a first run."""
    if not NO_DRAWING:
        with ThreadPoolExecutor() as pool:
            made = list(pool.map(lambda font: python('-c', 'import sys, brandlib; brandlib._font(sys.argv[1])', font),
                                 ('serif-600', 'inter-400', 'inter-500', 'inter-600')))
        for r in made:
            if r.returncode:
                raise AssertionError(r.stderr)


def size(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def ico_sizes(path):
    from PIL import Image
    with Image.open(path) as im:
        return {n for n, _ in im.ico.sizes()}


ICO = {'16, 32, 48': {16, 32, 48}, '16–256': {16, 24, 32, 48, 64, 128, 256}}


@unittest.skipIf(NO_DRAWING, NO_DRAWING)
class BuiltKit(unittest.TestCase):
    """The made-up product, built twice at the same time."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='brand-kit-')
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        cls.private = os.path.join(cls.tmp, 'private')
        os.mkdir(cls.private)
        with open(os.path.join(cls.private, 'products_private.py'), 'w', encoding='utf-8') as f:
            f.write(PRIVATE)
        cls.before = files(KIT)
        outs = [os.path.join(cls.tmp, n) for n in ('one', 'two')]
        with ThreadPoolExecutor() as pool:
            list(pool.map(lambda o: build(cls.private, o), outs))
        cls.one, cls.two = (os.path.join(o, KEY) for o in outs)

    def rows(self):
        """(size, format, file) of every export in the resolution matrix."""
        rows = re.findall(r'^\| [^|]+ \| ([^|]+) \| ([^|]+) \| exports/(\S+) \| DONE \|$',
                          read(self.one, 'resolution-matrix.md'), re.M)
        self.assertGreater(len(rows), 30)
        return rows

    def test_every_file_in_the_matrix_exists_at_its_size(self):
        matrix = read(self.one, 'resolution-matrix.md')
        self.assertIn(f'## Total exports required: {len(self.rows())}\n', matrix)
        for want, fmt, name in self.rows():
            path = os.path.join(self.one, 'exports', name)
            with self.subTest(name):
                self.assertTrue(os.path.isfile(path), 'missing')
                self.assertEqual(name.rsplit('.', 1)[1].upper(), fmt)
                if fmt == 'ICO':
                    self.assertEqual(ico_sizes(path), ICO[want])
                elif fmt == 'PNG' and want.endswith(' high'):
                    self.assertEqual(size(path)[1], int(want.split()[0]))
                elif fmt == 'PNG':
                    self.assertEqual(size(path), tuple(map(int, want.split('×'))))
                    named = re.search(r'(\d+)x(\d+)(?=[./])', name)
                    if named:
                        self.assertEqual(size(path), tuple(map(int, named.groups())))
        exports = {f for f in files(os.path.join(self.one, 'exports')) if not f.startswith('svg' + os.sep)}
        self.assertEqual(exports, {r[2] for r in self.rows()}, 'files the matrix leaves out')
        for suf in ('', '-dark'):
            for n in (512, 1024):
                self.assertEqual(size(os.path.join(self.one, 'master', f'{KEY}-hero{suf}-{n}.png')), (n, n))

    def test_gen_and_heroes_files(self):
        want = {f'{KEY}-brand-sheet.png': (1600, 1120), f'banner/{KEY}-social-1280x640.png': (1280, 640),
                f'chrome-web-store/{KEY}-promo-small-440x280.png': (440, 280),
                f'chrome-web-store/{KEY}-marquee-1400x560.png': (1400, 560)}
        for n in (16, 32, 48, 128):
            want[f'chrome-web-store/extension-icons/icon{n}.png'] = (n, n)
        for suf in ('', '-dark'):
            want[f'banner/{KEY}-readme-1280x320{suf}.png'] = (1280, 320)
            for n in (16, 32, 48, 128, 512):
                want[f'icon/{KEY}-icon{suf}-{n}.png'] = (n, n)
            for n in (256, 512):
                want[f'icon-hero/{KEY}-icon-large{suf}-{n}.png'] = (n, n)
            w = int(ET.fromstring(read(self.one, 'wordmark', f'{KEY}-wordmark{suf}.svg')).get('width'))
            want[f'wordmark/{KEY}-wordmark{suf}@2x.png'] = (2 * w, 256)
        for name, px in want.items():
            with self.subTest(name):
                self.assertEqual(size(os.path.join(self.one, name)), px)

    def test_svgs_are_well_formed(self):
        svgs = [f for f in files(self.one) if f.endswith('.svg')]
        self.assertGreater(len(svgs), 20)
        for f in svgs:
            with self.subTest(f):
                root = ET.fromstring(read(self.one, f))
                self.assertEqual(root.tag, '{http://www.w3.org/2000/svg}svg')
                title = root.find('{http://www.w3.org/2000/svg}title')
                if title is not None:
                    self.assertIn('Nutmeg & Sample', title.text)

    def test_same_date_same_bytes(self):
        one, two = hashes(self.one), hashes(self.two)
        self.assertEqual([f for f in sorted({*one, *two}) if one.get(f) != two.get(f)], [])

    def test_notes_and_licence_name_what_is_there(self):
        notes, licence = read(self.one, 'notes.txt'), read(self.one, 'license.txt')
        folders = notes.split('FOLDERS\n', 1)[1].split('PLATFORMS\n', 1)[0]
        named = set(re.findall(r'(?<![\w/])([a-z-]+)/', folders))
        self.assertEqual(named, {d for d in os.listdir(self.one) if os.path.isdir(os.path.join(self.one, d))})
        for stem, ends in re.findall(rf'({KEY}-[a-z-]+)\(([^)]*)\)', folders):
            for end in ends.split(', '):
                self.assertTrue(os.path.isfile(os.path.join(self.one, 'master', stem + end)), stem + end)
        for name in re.findall(rf'{KEY}-export\.sh|resolution-matrix\.md', folders):
            self.assertTrue(os.path.isfile(os.path.join(self.one, name)), name)
        self.assertIn('export BRAND_KIT_DATE=2026-01-02\n', notes)
        for text in (notes, licence):
            self.assertIn('2026-01-02', text)
            self.assertNotIn('OAT brand', text)     # a standalone product

    def test_options_no_address_and_no_motion(self):
        for name in ('notes.txt', 'license.txt', 'resolution-matrix.md'):
            text = read(self.one, name)
            self.assertNotIn('None', text, name)
            self.assertNotRegex(text, r'motion/|motion\.py|\.mp4|Motion loops', name)
        self.assertIn('## Motion: none, by choice', read(self.one, 'resolution-matrix.md'))

    def test_maskable_icon_stays_in_the_safe_circle(self):
        """Android may crop to a circle 80% as wide as the icon."""
        from PIL import Image
        def outside(path):
            with Image.open(path) as im:
                im = im.convert('RGB')
                lip, r = im.getpixel((0, 0)), 0.4 * im.width
                c = (im.width - 1) / 2
                return sum(im.getpixel((x, y)) != lip for x in range(im.width) for y in range(im.height)
                           if math.hypot(x - c, y - c) > r)
        path = os.path.join(self.one, 'exports', 'icon-maskable-512.png')
        self.assertEqual(outside(path), 0)
        # the default size does lose its corners, so this check can fail
        svg = read(self.one, 'exports', 'svg', 'icon-maskable.svg')
        big = svg.replace('translate(24.96 24.96) scale(0.61)', 'translate(19.2 19.2) scale(0.7)')
        self.assertNotEqual(svg, big)
        path = os.path.join(self.tmp, 'default.png')
        brandlib.png(big, path, 512, 512)
        self.assertGreater(outside(path), 0)

    def test_export_script_names_every_export(self):
        script = read(self.one, f'{KEY}-export.sh')
        self.assertTrue(os.access(os.path.join(self.one, f'{KEY}-export.sh'), os.X_OK))
        body = script.split('exports -> $OUT"\n', 1)[1]
        made = re.findall(r'^(?:ras|ico) "([^"]+)" "([^"]+)"', body, re.M) + \
            re.findall(r'cp "\$SRC/([^"]+)" "\$OUT/([^"]+)"', body)
        self.assertEqual(sorted(out for _, out in made), sorted(r[2] for r in self.rows()))
        for src, _ in made:
            self.assertTrue(os.path.isfile(os.path.join(self.one, 'exports', 'svg', src)), src)

    @unittest.skipUnless(shutil.which('rsvg-convert') or shutil.which('cairosvg'), 'needs rsvg-convert or cairosvg')
    @unittest.skipUnless(shutil.which('magick') or shutil.which('convert'), 'needs ImageMagick')
    def test_export_script_rebuilds_the_exports(self):
        copy = os.path.join(self.tmp, 'copy')
        os.makedirs(os.path.join(copy, 'exports'))
        shutil.copytree(os.path.join(self.one, 'exports', 'svg'), os.path.join(copy, 'exports', 'svg'))
        shutil.copy(os.path.join(self.one, f'{KEY}-export.sh'), copy)
        r = subprocess.run(['bash', os.path.join(copy, f'{KEY}-export.sh')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(files(os.path.join(copy, 'exports')), files(os.path.join(self.one, 'exports')))
        for _, fmt, name in self.rows():
            old, new = (os.path.join(d, 'exports', name) for d in (self.one, copy))
            if fmt == 'PNG':
                self.assertEqual(size(new), size(old), name)
            elif fmt == 'ICO':
                self.assertEqual(ico_sizes(new), ico_sizes(old), name)

    def test_private_product_is_not_copied_into_the_repo(self):
        self.assertEqual(files(KIT) - self.before, set())
        me = os.path.relpath(os.path.abspath(__file__), KIT)
        for f in files(KIT) - {me}:
            if f.startswith('.venv' + os.sep) or '__pycache__' in f:
                continue
            with open(os.path.join(KIT, f), 'rb') as h:
                self.assertNotIn(b'nutmeg', h.read().lower(), f)

    def test_two_builds_do_not_share_a_working_file(self):
        import svgcairo
        used, render = [], svgcairo.render
        self.addCleanup(setattr, svgcairo, 'render', render)
        svgcairo.render = lambda svg, path, *px: (used.append(path), render(svg, path, *px))
        self.assertEqual(layers.bbox('riffkit', ''), layers.bbox('riffkit', ''))
        self.assertEqual(len(set(used)), 2)
        self.assertEqual([p for p in used if os.path.exists(p)], [])

    @unittest.skipIf(NO_KIT or not shutil.which('ffmpeg') or importlib.util.find_spec('scipy') is None,
                     'needs ffmpeg and scipy')
    def test_motion_writes_a_still_and_a_loop(self):
        out = os.path.join(self.tmp, 'motion')
        r = run(self.private, 'motion.py', os.path.dirname(self.one), out, KEY, '--only', 'calm', '--frames', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(files(out), {f'{KEY}/motion/{KEY}-calm.png', f'{KEY}/motion/{KEY}-calm.mp4'})
        self.assertEqual(size(os.path.join(out, KEY, 'motion', f'{KEY}-calm.png')), (1536, 1024))


@unittest.skipIf(NO_KIT, NO_KIT)
class PrivateFile(unittest.TestCase):
    """heroes.py needs the fewest packages, so it is the one that is run."""

    def message(self, source):
        with tempfile.TemporaryDirectory() as d:
            if source is not None:
                with open(os.path.join(d, 'products_private.py'), 'w', encoding='utf-8') as f:
                    f.write(source)
            r = run(d, 'heroes.py', os.path.join(d, 'out'), KEY)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn('Traceback', r.stderr)
            self.assertIn('BRAND_KIT_PRIVATE', r.stderr)
            self.assertIn(os.path.join(d, 'products_private.py'), r.stderr)
            self.assertFalse(os.path.exists(os.path.join(d, 'out')))
            return r.stderr

    def test_missing(self):
        self.assertIn('there is no file', self.message(None))

    def test_not_python(self):
        self.assertIn('line 2', self.message('PRODUCTS = {}\nPLATFORMS = {{\n'))

    def test_fails_when_read(self):
        text = self.message('PRODUCTS = {}\n\nWHY = nothing_here\n')
        self.assertIn('line 3', text)
        self.assertIn('nothing_here', text)

    def test_incomplete(self):
        self.assertIn('does not define PLATFORMS, WHY, ORDER, LINEUP, builders', self.message('PRODUCTS = {}\n'))

    def test_unset_means_public_products_only(self):
        self.assertIsNone(brandlib.private())


def contrast(a, b):
    def light(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# Products that share an accent on purpose. Anything else needs its own.
SHARED = [{'reaper-react-bridge', 'reaper-insert-lyrics'},      # walnut marks the REAPER tools
          {'citation-capture', 'sectionmark'}]                  # one product, renamed
REQUIRED = {'name': str, 'line': str, 'endorsed': bool, 'swatches': list, 'face': str, 'lip': str,
            'outline_light': str, 'outline_dark': str, 'accent_on_light': str, 'accent_on_dark': str}
COLOURS = [k for k in REQUIRED if k.startswith(('face', 'lip', 'outline', 'accent'))]


def each_product(variants=True):
    """Run the test once per product, and report each on its own."""
    def wrap(test):
        def every(self):
            for key, p in products.PRODUCTS.items():
                if variants or 'variant_of' not in p:
                    with self.subTest(key):
                        test(self, key, p)
        every.__name__, every.__doc__ = test.__name__, test.__doc__
        return every
    return wrap


@unittest.skipIf(NO_KIT, NO_KIT)
class EveryProduct(unittest.TestCase):
    """products.py, assets.py and heroes.py agree, without drawing anything."""

    @each_product()
    def test_required_fields(self, key, p):
        self.assertRegex(key, r'^[a-z0-9]+(-[a-z0-9]+)*$')
        for field, kind in REQUIRED.items():
            self.assertIsInstance(p.get(field), kind, field)
            self.assertTrue(kind is bool or p[field], f'{field} is empty')
        for field in COLOURS:
            self.assertRegex(p[field], r'^#[0-9A-Fa-f]{6}$', field)
        self.assertTrue(callable(p.get('glyph')), 'glyph')
        self.assertIn(p.get('store'), (None, 'cws'))
        if p.get('url'):
            self.assertNotIn('://', p['url'])
        self.assertTrue(0 < p.get('maskable_scale', 0.7) <= 1)
        for field in ('marquee_art', 'small_art'):
            self.assertTrue(field not in p or callable(p[field]), field)

    @each_product()
    def test_swatches_are_the_colours_it_uses(self, key, p):
        for name, colour, role in p['swatches']:
            self.assertTrue(name and role)
            self.assertRegex(colour, r'^#[0-9A-Fa-f]{6}$')
        shown = {s[1] for s in p['swatches']}
        for field in ('face', 'lip', 'accent_on_light', 'accent_on_dark'):
            self.assertIn(p[field], shown, field)

    @each_product(variants=False)
    def test_contrast(self, key, p):
        """standards/brand-architecture.md: the glyph is 4.4:1 or better on the
        face (limestone, or ink on a light face), the light accent 5:1 on ink."""
        self.assertGreaterEqual(max(contrast(p['face'], brandlib.LIMESTONE),
                                    contrast(p['face'], brandlib.INK)), 4.4)
        self.assertGreaterEqual(contrast(p['accent_on_light'], brandlib.LIMESTONE), 4.4)
        self.assertGreaterEqual(contrast(p['accent_on_dark'], brandlib.INK), 5)

    @each_product()
    def test_accent_is_not_another_products(self, key, p):
        for other, q in products.PRODUCTS.items():
            if other != key and {key, other} not in SHARED:
                for field in ('face', 'accent_on_light', 'accent_on_dark'):
                    self.assertNotEqual(p[field].upper(), q[field].upper(), f'{field} is also {other}’s')

    @each_product()
    def test_variants_belong_to_a_product(self, key, p):
        if 'variant_of' in p:
            parent = products.PRODUCTS[p['variant_of']]
            self.assertNotIn('variant_of', parent)
            self.assertEqual((p['name'], p['line']), (parent['name'], parent['line']))
            self.assertNotIn(key, assets.PLATFORMS)
            if NO_DRAWING:
                self.skipTest(NO_DRAWING)
            r = run(None, 'assets.py', 'nowhere', 'nowhere', key)
            self.assertEqual((r.returncode, r.stdout), (1, ''))
            self.assertIn(f'colour variant of {p["variant_of"]}', r.stderr)

    @each_product(variants=False)
    def test_platforms(self, key, p):
        with open(os.path.join(KIT, 'assets.py'), encoding='utf-8') as f:
            known = set(re.findall(r"'([a-z-]+)' in P\b", f.read())) | set(assets.COMMON)
        listed = assets.PLATFORMS.get(key)
        self.assertTrue(listed, 'no entry in PLATFORMS')
        self.assertEqual(set(listed) - known, set(), 'platforms the export plan does not know')
        self.assertEqual(len(listed), len(set(listed)))
        self.assertTrue(assets.WHY.get(key), 'no entry in WHY')
        self.assertEqual('chrome' in listed, p.get('store') == 'cws', 'chrome goes with store=cws')
        self.assertEqual('vscode-view' in listed, 'view_icon' in p, 'vscode-view goes with view_icon')
        names = [r[2] for r in assets.plan(key)]
        self.assertEqual(len(names), len(set(names)))

    def test_no_leftover_entries(self):
        for table in (assets.PLATFORMS, assets.WHY, assets.LATER, heroes.BUILDERS):
            self.assertEqual(set(table) - set(products.PRODUCTS), set())

    @each_product(variants=False)
    def test_heroes(self, key, p):
        """Every hero can be drawn from this folder alone."""
        if key == 'draftsman':      # its hero is older than heroes.py (README)
            return
        for mode in ('light', 'dark'):
            ET.fromstring(heroes.hero_svg(key, mode))

    @each_product(variants=False)
    def test_notes_match_motion(self, key, p):
        for text in (assets.notes(key), assets.matrix(key)):
            self.assertEqual('motion/' in text, p.get('motion', True))


def text_problems(draw, w, h, words):
    """Run draw() and report text outside w x h, on top of other text, or left out."""
    seen, quiet, real, wordmark = [], [False], brandlib.text_path, gen.wordmark

    def text_path(text, font, size, x, y, fill, track=0.0, anchor='start'):
        svg, tw = real(text, font, size, x, y, fill, track, anchor)
        left = x - {'start': 0, 'middle': tw / 2, 'end': tw}[anchor]
        if not quiet[0]:
            seen.append((text, left, y - 0.75 * size, left + tw, y + 0.22 * size))
        return svg, tw

    def scaled_wordmark(p, mode):       # placed at another scale, so not measured here
        quiet[0] = True
        try:
            return wordmark(p, mode)
        finally:
            quiet[0] = False
    modules = (gen, assets, products)
    try:
        for m in modules:
            m.text_path = text_path
        gen.wordmark = scaled_wordmark
        draw()
    finally:
        for m in modules:
            m.text_path = real
        gen.wordmark = wordmark
    out = [f'"{t}" runs off the edge' for t, x0, y0, x1, y1 in seen if x0 < 0 or y0 < 0 or x1 > w or y1 > h]
    for i, a in enumerate(seen):
        out += [f'"{a[0]}" is on top of "{b[0]}"' for b in seen[i + 1:]
                if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]]
    drawn = ' '.join(s[0] for s in seen).split()
    return out + [f'"{word}" is left out' for word in words.split() if word not in drawn]


@unittest.skipIf(NO_DRAWING, NO_DRAWING)
class AddToRow(unittest.TestCase):
    """add_to_row.py on a made-up row: plain blocks where the icons and names are."""

    def setUp(self):
        import add_to_row
        self.mod = add_to_row
        self.tmp = tempfile.mkdtemp(prefix='add-to-row-')
        self.addCleanup(shutil.rmtree, self.tmp)

    def picture(self, name, layout, bg):
        from PIL import Image
        im = Image.new('RGB', (2490, 1080), bg)
        for i, (x0, y0, x1, y1, _) in enumerate(self.mod.LAYOUTS[layout]['moves']):
            im.paste((200, 20 * i, 90), (x0 + 1, y0 + 1, x1 - 1, y1 - 1))
        path = os.path.join(self.tmp, name)
        im.save(path)
        return path

    def test_every_layout_moves_its_pieces_whole_and_touches_nothing_else(self):
        import numpy as np
        from PIL import Image
        icon = os.path.join(self.tmp, 'icon.png')
        Image.new('RGBA', (512, 512), (0, 250, 0, 255)).save(icon)
        for layout, L in self.mod.LAYOUTS.items():
            for bg in ((30, 34, 38), (244, 241, 234)):
                with self.subTest(layout=layout, bg=bg):
                    src = Image.open(self.picture(f'{layout}-{bg[0]}.png', layout, bg))
                    done, box = self.mod.add(L, src, icon, 'Nutmeg')
                    self.assertEqual(done.size, src.size)
                    a, b = np.asarray(src), np.asarray(done).copy()
                    self.assertAlmostEqual((box[0] + box[2]) / 2, L['cx'], delta=1)
                    self.assertGreaterEqual(box[2] - box[0], L['size'])
                    b[box[1]:box[3], box[0]:box[2]] = bg
                    for x0, y0, x1, y1, dx in L['moves']:
                        self.assertTrue((b[y0:y1, x0 + dx:x1 + dx] == a[y0:y1, x0:x1]).all(), (x0, dx))
                    for x0, y0, x1, y1, dx in L['moves']:
                        b[y0:y1, x0 + dx:x1 + dx] = bg
                    self.assertTrue((b == bg).all(), 'something else changed')

    def test_a_picture_that_does_not_fit_the_layout_is_refused(self):
        from PIL import Image
        im = Image.open(self.picture('bridge.png', 'bridge', (30, 34, 38)))
        im.paste((255, 255, 255), (1100, 80, 1110, 120))
        with self.assertRaisesRegex(SystemExit, 'right layout'):
            self.mod.add(self.mod.LAYOUTS['bridge'], im, None, 'x')

    def test_nothing_is_overwritten(self):
        path = self.picture('there.png', 'cover', (30, 34, 38))
        before = open(path, 'rb').read()
        with self.assertRaisesRegex(SystemExit, 'nothing is overwritten'):
            self.mod.main(['cover', path, path, 'icon.png', 'x'])
        self.assertEqual(open(path, 'rb').read(), before)


@unittest.skipIf(NO_DRAWING, NO_DRAWING)
class TextFits(unittest.TestCase):
    def setUp(self):
        # The widest hero a card allows, which leaves the least room for text.
        saved = layers.bbox, heroes._hero_inner
        self.addCleanup(lambda: (setattr(layers, 'bbox', saved[0]), setattr(heroes, '_hero_inner', saved[1])))
        layers.bbox = lambda key, root: (0, 0, 512, 1)
        heroes._hero_inner = lambda key, root, on_ink: ''

    def problems(self, key, p):
        name, both = p['name'], f'{p["name"]} {p["line"]}'
        yield 'social', text_problems(lambda: gen.social(p), 1280, 640, both + ' ' + (p.get('url') or ''))
        for mode in ('light', 'dark'):
            yield f'readme {mode}', text_problems(lambda: gen.readme(p, mode), 1280, 320, both)
        yield 'brand sheet', text_problems(lambda: gen.brand_sheet(p), 1600, 1120,
                                           ' '.join([both, *p.get('rules', []), *(s[0] for s in p['swatches'])]))
        if p.get('store') == 'cws':
            yield 'small tile', text_problems(lambda: gen.cws_small(p), 440, 280, name)
            yield 'marquee', text_problems(lambda: gen.cws_marquee(p), 1400, 560, name)
        for w, h in ((1280, 640), (1200, 630), (600, 200)):
            yield f'card {w}', text_problems(lambda: assets.card(key, '', w, h), w, h, both)
        if p.get('site_card'):
            s = p['site_card']
            yield 'site card', text_problems(lambda: assets.card(key, '', 1200, 630, s['line'], s['url']),
                                             1200, 630, f'{name} {s["line"]} {s["url"]}')

    def test_every_product(self):
        for key, p in products.PRODUCTS.items():
            for piece, found in self.problems(key, p):
                with self.subTest(f'{key}: {piece}'):
                    self.assertEqual(found, [])

    def test_text_that_does_not_fit_is_noticed(self):
        p = {**products.PRODUCTS['riffkit'], 'line': 'far too long a line ' * 20}
        products.PRODUCTS['too-long'] = p
        self.addCleanup(products.PRODUCTS.pop, 'too-long')
        found = dict(self.problems('too-long', p))
        for piece in ('social', 'readme light', 'brand sheet'):
            self.assertTrue(found[piece], piece)
        p['line'] = ' '.join(f'word{i}' for i in range(60))
        self.assertIn('"word59" is left out', dict(self.problems('too-long', p))['card 1280'])


@unittest.skipIf(NO_DRAWING, NO_DRAWING)
class ArticleCovers(unittest.TestCase):
    def test_every_cover_draws_with_its_title_clear_of_the_scene(self):
        import article_cover
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            logo = os.path.join(tmp, 'brand', 'oat-cornerstone')
            os.makedirs(logo)
            Image.new('RGB', (1536, 1024), '#888888').save(os.path.join(logo, 'oatLogoGraniteGold.png'))
            for name, c in article_cover.COVERS.items():
                with self.subTest(name):
                    out = os.path.join(tmp, name + '.png')
                    brandlib.png(article_cover.cover_svg(name, tmp), out, 1200, 630)
                    self.assertEqual(Image.open(out).size, (1200, 630))
                    widest = max(brandlib.text_width(l, gen.SERIF, c['size']) for l in c['lines'])
                    self.assertLess(article_cover.LEFT + widest, 680)


if __name__ == '__main__':
    unittest.main()

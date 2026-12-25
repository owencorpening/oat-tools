# brand-kit

Builds a product's brand kit from its entry in `products.py`: the plinth-tile
icon, wordmark, README and social banners, Chrome Web Store tiles, brand sheet,
3D hero art, per-platform exports and motion loops. Everything is drawn in code,
so a kit can be rebuilt at any time and a fix is made here, never in the files.

## Setup

    python3 -m venv .venv
    .venv/bin/pip install fonttools brotli uharfbuzz cairosvg numpy scipy pillow

Motion loops also need `ffmpeg` on PATH. Fonts are Source Serif 4 and Inter
(SIL OFL 1.1, licences in `fonts/`); static instances are cached in `.fonts/`.

## Making a kit

Run the steps in order; each reads what the one before wrote. BRANDDIR is the
folder that holds one folder per product (for public kits, `oat-assets/brand`).

    export BRAND_KIT_DATE=2026-12-15                 # the date stamped on a new kit
    python3 gen.py    BRANDDIR skillsinator          # icon/, wordmark/, banner/, brand sheet, store tiles
    python3 heroes.py BRANDDIR skillsinator          # icon-hero/ (3D hero)
    python3 assets.py BRANDDIR BRANDDIR skillsinator # master/, exports/, notes, matrix, export script, licence
    python3 motion.py BRANDDIR BRANDDIR skillsinator # motion/ (about 6 min for all four loops)

`BRAND_KIT_DATE` defaults to 2026-11-27, the day the first kits were made, so
rebuilding one of those reproduces it exactly. Set it when making a new kit.

Optional extras:

    python3 readme_hero.py BRANDDIR [product ...]   # README banners with the 3D hero
    python3 -c "import heroes; heroes.social_hero('riffkit', 'BRANDDIR')"
    python3 lineup.py OUT.png OAT_BADGE.png          # flat family lineup
    python3 contact.py BRANDDIR masters.png motion.png
    python3 cornerstone_snow.py oatCornerstoneBuilding.png OUTDIR   # the OAT cornerstone in snow

## Adding a product

1. Add an entry to `products.py`: name, one-line description, endorsed or not,
   the face / lip / outline colours, a glyph function on the 128 grid, the
   swatches, and any product rules. A VS Code extension also gets `view_icon`,
   the 24 px monochrome drawing for its Activity Bar icon.
   For a Chrome extension, `marquee_art` and `small_art` are functions that
   draw the store tiles' picture. Without them the marquee gets Search Grid's
   results grid, which only suits Search Grid.
   Optional keys:
   - `url=None`: no web address on the cards, until there is one.
   - `motion=False`: no motion loops. The notes, matrix and licence leave them
     out; skip `motion.py`.
   - `maskable_scale` (default 0.7): 0.61 or less keeps the whole tile inside
     the circle Android may crop a maskable icon to.
   - `build_setup`: lines printed before the build commands in the kit's notes,
     such as the `BRAND_KIT_DATE` it was made with.
2. Add a 3D hero builder to `heroes.py` and list it in `BUILDERS`.
3. Add its platforms to `PLATFORMS` and the reason to `WHY` in `assets.py`.
4. Build the kit as above and look at every file before copying any of it.

Draftsman has no hero builder: its 3D type block predates `heroes.py`, so the
generator reads it from the kit's own `icon-hero/draftsman-icon-large.svg`.
Skip `heroes.py` for it, and start from a BRANDDIR that already holds
`draftsman/icon-hero/` (it's in `oat-assets/brand/draftsman/`).

## Standalone products

Products that stand alone carry no OAT branding, so their entries are kept
outside this repo. Point `BRAND_KIT_PRIVATE` at the folder that holds their
`products_private.py`; the generator then knows them too. Without it, it builds
only the products listed here. A product that isn't announced yet can wait
there as well.

## Files

| File | What it does |
| --- | --- |
| `brandlib.py` | Palette, text-to-outline lettering, SVG and PNG helpers, the plinth tile |
| `products.py` | One entry per product |
| `gen.py` | Icon, wordmark, banners, store tiles, brand sheet |
| `hero3d.py` | A small oblique-3D kit: extrusions, decals, shadows |
| `heroes.py` | One 3D hero per product |
| `layers.py` | Splits a hero into shadow, body, brass and top-face layers |
| `assets.py` | Per-platform exports, notes, resolution matrix, export script, licence |
| `motion.py` | Four looping videos per product (calm, night spotlight, night storm, snow) |
| `svgcairo.py` | Renders the kit's SVG through the system libcairo |
| `readme_hero.py`, `lineup.py`, `contact.py`, `cornerstone_snow.py` | Extras above |

Each product's `<product>-export.sh` (written by `assets.py`) rebuilds its PNG
and ICO exports from `exports/svg/` without this generator.

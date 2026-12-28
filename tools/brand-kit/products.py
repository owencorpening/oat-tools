"""Product definitions for the brand family. One entry per product."""
from brandlib import INK, LIMESTONE, BRASS_LIGHT, WATER, MIST, text_path


def search_grid_glyph(face):
    # A 2 x 2 grid of results; the newest one is brass.
    cells = []
    for i, (x, y) in enumerate([(28, 21), (68, 21), (28, 61), (68, 61)]):
        fill = BRASS_LIGHT if i == 0 else LIMESTONE
        cells.append(f'<rect x="{x}" y="{y}" width="32" height="32" rx="6" fill="{fill}"/>')
    return ''.join(cells)


PRODUCTS = {
    'search-grid': dict(
        name='Search Grid',
        full_name='Search Grid & Recency Filter for YouTube™',
        line='YouTube™ search results in a grid you can size, with old videos hidden.',
        endorsed=True,
        store='cws',
        url='owensappliedthinking.com/tools/search-grid',
        rules=['Write YouTube\u2122 with the \u2122. Never use YouTube\u2019s logo, play button or red.'],
        face=WATER,
        lip='#00404D',
        outline_light='#003945',
        outline_dark='#94D2BD',
        accent_on_dark='#94D2BD',
        accent_on_light=WATER,
        glyph=search_grid_glyph,
        swatches=[('Water', WATER, 'Icon face; accent on light'),
                  ('Water deep', '#00404D', 'Icon lip'),
                  ('Water light', '#94D2BD', 'Accent on dark; dark-mode outline'),
                  ('Brass light', BRASS_LIGHT, 'The newest result; one spot only'),
                  ('Ink', INK, 'Text on light; dark backgrounds'),
                  ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')],
    ),
}


# --- second batch (Nov 27) -------------------------------------------------
from brandlib import GRANITE as _GRANITE, STONE as _STONE


def riffkit_glyph(face):
    # A three-channel mixer: each stem has its own fader; yours is brass.
    out = []
    for x, ky, fill in ((38, 56, LIMESTONE), (64, 32, BRASS_LIGHT), (90, 68, LIMESTONE)):
        out.append(f'<rect x="{x - 3}" y="22" width="6" height="74" rx="3" fill="{LIMESTONE}" fill-opacity="0.55"/>')
        out.append(f'<rect x="{x - 12}" y="{ky}" width="24" height="16" rx="4" fill="{fill}" stroke="{face}" stroke-width="3"/>')
    return ''.join(out)





def creditline_glyph(face):
    # A big C (credit) over a brass underline (the line).
    return (f'<path d="M79.5,30 A25,25 0 1 0 79.5,70" fill="none" stroke="{LIMESTONE}" '
            f'stroke-width="14" stroke-linecap="round"/>'
            f'<rect x="28" y="86" width="72" height="8" rx="4" fill="{BRASS_LIGHT}"/>')

# CreditLine's store art: a folder holding a saved image and, beside it, the
# small record of its creator, license and source.

def _folder(x, y, w, h, tab_w, tab_h, r):
    return (f'<path d="M{x},{y + r} Q{x},{y} {x + r},{y} H{x + tab_w - r} '
            f'Q{x + tab_w},{y} {x + tab_w + r * 0.6:.1f},{y + tab_h * 0.6:.1f} '
            f'Q{x + tab_w + r:.1f},{y + tab_h} {x + tab_w + r * 2},{y + tab_h} H{x + w - r} '
            f'Q{x + w},{y + tab_h} {x + w},{y + tab_h + r} V{y + h - r} Q{x + w},{y + h} {x + w - r},{y + h} '
            f'H{x + r} Q{x},{y + h} {x},{y + h - r} Z" fill="#2A2F34"/>')


def _photo(x, y, w, h, r):
    """A landscape: pale sky, sun, two ridges. Drawn on a 240 x 180 grid."""
    ident = f'photo{w}x{h}'
    k = max(w / 240, h / 180)
    return (f'<clipPath id="{ident}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/></clipPath>'
            f'<g clip-path="url(#{ident})"><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#A9CDB2"/>'
            f'<g transform="translate({x} {y + h - 180 * k:.2f}) scale({k:.5f})">'
            f'<circle cx="164" cy="52" r="20" fill="{LIMESTONE}"/>'
            f'<path d="M-10,190 V140 L70,62 L132,124 L166,94 L250,168 V190 Z" fill="#3F6B4A"/>'
            f'<path d="M-10,190 V164 Q60,132 130,154 T250,146 V190 Z" fill="#2D4E36"/></g></g>')


def creditline_marquee_art():
    x0, y0, w, pad, cw, ch = 724, 80, 576, 32, 244, 220
    top = y0 + 88
    x2 = x0 + pad + cw + 24
    out = [_folder(x0, y0, w, 400, 268, 48, 20),
           text_path('Downloads/CreditLine', 'inter-500', 21, x0 + 26, y0 + 36, LIMESTONE)[0],
           _photo(x0 + pad, top, cw, ch, 10),
           f'<rect x="{x2}" y="{top}" width="{cw}" height="{ch}" rx="10" fill="{LIMESTONE}"/>']
    for i, (label, bar) in enumerate((('Creator', 148), ('License', 96), ('Source', 196))):
        y = top + 42 + i * 64
        out.append(text_path(label, 'inter-600', 21, x2 + 22, y, INK)[0])
        out.append(f'<rect x="{x2 + 22}" y="{y + 12}" width="{bar}" height="9" rx="4.5" '
                   f'fill="{BRASS_LIGHT if i == 0 else MIST}"/>')
    for x, what, ext in ((x0 + pad, 'The image', '.jpg'), (x2, 'Its record', '.json')):
        t, tw = text_path(what, 'inter-500', 22, x + 2, top + ch + 42, LIMESTONE)
        out += [t, text_path(ext, 'inter-400', 22, x + tw + 12, top + ch + 42, MIST)[0]]
    return ''.join(out)


def creditline_small_art():
    x0, y0, w, top, ch = 40, 112, 360, 142, 92
    x2 = x0 + 18 + 134 + 14
    out = [_folder(x0, y0, w, 140, 104, 16, 10),
           _photo(x0 + 18, top, 134, ch, 6),
           f'<rect x="{x2}" y="{top}" width="176" height="{ch}" rx="6" fill="{LIMESTONE}"/>']
    for i, bar in enumerate((112, 76, 144)):
        out.append(f'<rect x="{x2 + 16}" y="{top + 18 + i * 23}" width="{bar}" height="10" rx="5" '
                   f'fill="{BRASS_LIGHT if i == 0 else MIST}"/>')
    return ''.join(out)


def cheatsheets_glyph(face):
    # A card with a folded corner (brass) and three lines.
    return (f'<path d="M30,20 H80 L98,38 V90 Q98,94 94,94 H34 Q30,94 30,90 Z" fill="{LIMESTONE}"/>'
            f'<path d="M80,20 V34 Q80,38 84,38 H98 Z" fill="{BRASS_LIGHT}"/>'
            f'<rect x="40" y="50" width="48" height="7" rx="3.5" fill="{face}"/>'
            f'<rect x="40" y="64" width="40" height="7" rx="3.5" fill="{face}"/>'
            f'<rect x="40" y="78" width="44" height="7" rx="3.5" fill="{face}"/>')


PRODUCTS.update({
    'riffkit': dict(
        name='riffkit',
        line='Turn any song into a practice project: stems you can mute, lyrics timed to the music.',
        endorsed=True, url='github.com/owencorpening/riffkit',
        face='#8B2E2A', lip='#64201D', outline_light='#4E1916', outline_dark='#E8A39A',
        accent_on_dark='#E8A39A', accent_on_light='#8B2E2A',
        glyph=riffkit_glyph,
        rules=['The name is always lower case: riffkit.'],
        swatches=[('Amp red', '#8B2E2A', 'Icon face; accent on light'),
                  ('Amp deep', '#64201D', 'Icon lip'),
                  ('Amp light', '#E8A39A', 'Accent on dark; dark-mode outline'),
                  ('Brass light', BRASS_LIGHT, 'Your fader; one spot only'),
                  ('Ink', INK, 'Text on light; dark backgrounds'),
                  ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')],
    ),
    'creditline': dict(
        name='CreditLine', store='cws',
        line="Save any image with its source, photographer and license.",
        endorsed=True, url='github.com/owencorpening/oat-creditline',
        face='#3F6B4A', lip='#2D4E36', outline_light='#233D2A', outline_dark='#A9CDB2',
        accent_on_dark='#A9CDB2', accent_on_light='#3F6B4A',
        glyph=creditline_glyph,
        marquee_art=creditline_marquee_art, small_art=creditline_small_art,
        rules=['Repo name is oat-creditline; the product name is CreditLine (formerly Image Attribution Logger). One word, capital C and L.'],
        swatches=[('Sage', '#3F6B4A', 'Icon face; accent on light'),
                  ('Sage deep', '#2D4E36', 'Icon lip'),
                  ('Sage light', '#A9CDB2', 'Accent on dark; dark-mode outline'),
                  ('Brass light', BRASS_LIGHT, 'The line; one spot only'),
                  ('Ink', INK, 'Text on light; dark backgrounds'),
                  ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')],
    ),
    'creditline-neon': dict(
        variant_of='creditline',     # draft colours for gen.py only; not a product of its own
        name='CreditLine', store='cws',
        line="Save any image with its source, photographer and license.",
        endorsed=True, url='github.com/owencorpening/oat-creditline',
        face='#2BDB82', lip='#16A353', outline_light='#6EF3A6', outline_dark='#6EF3A6',
        accent_on_dark='#6EF3A6', accent_on_light='#16A353',
        glyph=creditline_glyph,
        marquee_art=creditline_marquee_art, small_art=creditline_small_art,
        rules=['Repo name is oat-creditline; the product name is CreditLine (formerly Image Attribution Logger). One word, capital C and L.'],
        swatches=[('Neon sage', '#2BDB82', 'Icon face'),
                  ('Neon sage deep', '#16A353', 'Icon lip; accent on light'),
                  ('Neon sage light', '#6EF3A6', 'Accent on dark; dark-mode outline'),
                  ('Brass light', BRASS_LIGHT, 'The line; one spot only'),
                  ('Ink', INK, 'Text on light; dark backgrounds'),
                  ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')],
    ),
    'cheatsheets': dict(
        name='Cheatsheets',
        line="Your own Markdown and HTML cheatsheets, in VS Code's sidebar.",
        endorsed=True, url='github.com/owencorpening/cheatsheets-vscode',
        face=_GRANITE, lip='#33383D', outline_light='#26292D', outline_dark=_STONE,
        accent_on_dark=_STONE, accent_on_light=_GRANITE,
        glyph=cheatsheets_glyph,
        # The link-preview card is shown for the site's Cheatsheets page.
        og_url='owensappliedthinking.com/tools/cheatsheets',
        notes_extra=('CHANGED 2026-12-03\n'
                     '------------------\n'
                     'exports/svg/card-1200x630.svg (and og-image-1200x630.png): the address line now reads\n'
                     'owensappliedthinking.com/tools/cheatsheets, the page this card previews on the site, '
                     'instead of the GitHub address.\n'
                     'Redrawn in the same lettering (Inter Regular, kerned, outlined) at the same position. '
                     'The GitHub social card is unchanged.\n'),
        view_icon=('<path d="M5 2.5h9.5l4.5 4.5v13a1.5 1.5 0 0 1-1.5 1.5h-12A1.5 1.5 0 0 1 4 20V4a1.5 1.5 0 0 1 1-1.5z" '
                   'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'
                   '<path d="M14.5 2.5V7H19" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'
                   '<path d="M7.5 11h8M7.5 14.5h6.5M7.5 18h7.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
        rules=['Granite is shared with the OAT neutrals; the brass fold is what marks it.'],
        swatches=[('Granite', _GRANITE, 'Icon face; accent on light'),
                  ('Granite deep', '#33383D', 'Icon lip'),
                  ('Stone', _STONE, 'Accent on dark; dark-mode outline'),
                  ('Brass light', BRASS_LIGHT, 'The fold; one spot only'),
                  ('Ink', INK, 'Text on light; dark backgrounds'),
                  ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')],
    ),
})


# --- third batch (Nov 27): smaller tools -----------------------------------
from brandlib import text_path as _text_path


def citation_glyph(face):
    # A section mark, with a brass bookmark ribbon: the citation captured.
    sec, _ = _text_path('§', 'serif-600', 104, 60, 94, LIMESTONE, anchor='middle')
    return (sec + f'<path d="M86,12 H104 V46 L95,38 L86,46 Z" fill="{BRASS_LIGHT}" '
            f'stroke="{face}" stroke-width="3" stroke-linejoin="round"/>')


def fallacy_glyph(face):
    # A speech bubble cracked through, with a brass flag on it: a fallacy flagged.
    bubble = ('M28,26 H92 Q100,26 100,34 V70 Q100,78 92,78 H54 L38,92 L40,78 '
              'H28 Q20,78 20,70 V34 Q20,26 28,26 Z')
    return (f'<path d="{bubble}" fill="{LIMESTONE}"/>'
            f'<polyline points="58,26 52,44 64,52 54,78" fill="none" stroke="{face}" '
            f'stroke-width="5" stroke-linejoin="round"/>'
            f'<rect x="88" y="8" width="8" height="36" rx="2" fill="{LIMESTONE}" stroke="{face}" stroke-width="3"/>'
            f'<path d="M96,9 L118,19 L96,29 Z" fill="{BRASS_LIGHT}" stroke="{face}" '
            f'stroke-width="3" stroke-linejoin="round"/>')


def reaper_bridge_glyph(face):
    # A bridge arch; the keystone is brass.
    # A two-span stone bridge (one span each side); the deck that joins them is brass.
    arch = ('M12,44 H116 V94 H104 V80 Q104,60 86,60 Q68,60 68,80 V94 H60 V80 '
            'Q60,60 42,60 Q24,60 24,80 V94 H12 Z')
    return (f'<path d="{arch}" fill="{LIMESTONE}"/>'
            f'<rect x="10" y="32" width="108" height="14" rx="3" fill="{BRASS_LIGHT}" '
            f'stroke="{face}" stroke-width="3"/>')


def reaper_lyrics_glyph(face):
    # Waveform bars with a brass insert cursor.
    hs = [18, 34, 50, 28, 0, 40, 24, 46, 16]
    out = []
    for i, h in enumerate(hs):
        x = 22 + i * 10
        if h:
            out.append(f'<rect x="{x}" y="{57 - h / 2}" width="6" height="{h}" rx="3" fill="{LIMESTONE}"/>')
    cx = 22 + 4 * 10 + 3
    out.append(f'<rect x="{cx - 3}" y="20" width="6" height="74" rx="2" fill="{BRASS_LIGHT}"/>'
               f'<rect x="{cx - 11}" y="18" width="22" height="6" rx="2" fill="{BRASS_LIGHT}"/>'
               f'<rect x="{cx - 11}" y="90" width="22" height="6" rx="2" fill="{BRASS_LIGHT}"/>')
    return ''.join(out)


def _sw(nm, face, lip, light, brass_role):
    return [(nm, face, 'Icon face; accent on light'), (nm + ' deep', lip, 'Icon lip'),
            (nm + ' light', light, 'Accent on dark; dark-mode outline'),
            ('Brass light', BRASS_LIGHT, brass_role + '; one spot only'),
            ('Ink', INK, 'Text on light; dark backgrounds'),
            ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')]


_REAPER_RULE = 'REAPER is a Cockos trademark: write it in capitals and never use its logo.'
_WAL = ('#6B4A2E', '#4D3520', '#3B2918', '#D8B994')

PRODUCTS.update({
    'citation-capture': dict(
        name='Citation Capture',
        line='One-click citation logging for legal research.',
        endorsed=True, url='github.com/owencorpening/citation-capture',
        face='#6E2A35', lip='#511E27', outline_light='#3E161D', outline_dark='#E0A9B2',
        accent_on_dark='#E0A9B2', accent_on_light='#6E2A35', glyph=citation_glyph,
        rules=['Oxblood is darker and cooler than riffkit’s amp red; keep them apart.'],
        swatches=_sw('Oxblood', '#6E2A35', '#511E27', '#E0A9B2', 'The bookmark'),
    ),
    'sectionmark': dict(
        name='Sectionmark', store='cws',
        line='One-click citation logging for legal research.',
        endorsed=True, url='github.com/owencorpening/citation-capture',
        face='#6E2A35', lip='#511E27', outline_light='#3E161D', outline_dark='#E0A9B2',
        accent_on_dark='#E0A9B2', accent_on_light='#6E2A35', glyph=citation_glyph,
        rules=['Formerly Citation Capture; repo name stays citation-capture. One word, capital S. ','Oxblood is darker and cooler than riffkit’s amp red; keep them apart.'],
        swatches=_sw('Oxblood', '#6E2A35', '#511E27', '#E0A9B2', 'The bookmark'),
    ),
    'fallacy-detector': dict(
        name='Fallacy Detector',
        line='Listens to live audio and flags logical fallacies as they happen.',
        endorsed=True, url='github.com/owencorpening/fallacy-detector',
        face='#3B5B8C', lip='#2B4367', outline_light='#203352', outline_dark='#A9BEE0',
        accent_on_dark='#A9BEE0', accent_on_light='#3B5B8C', glyph=fallacy_glyph,
        # An extra link-preview card for the site's web demo page.
        site_card=dict(
            line='Paste a transcript and Claude flags the logical fallacies in it.',
            url='owensappliedthinking.com/tools/fallacy-detector',
            use="Link preview for the site's web demo page (owensappliedthinking.com/tools/fallacy-detector/)"),
        notes_extra=('SITE CARD (2026-12-03)\n'
                     '----------------------\n'
                     'exports/svg/card-site-1200x630.svg -> exports/og-image-site-1200x630.png is the link '
                     'preview for the web demo page,\n'
                     'owensappliedthinking.com/tools/fallacy-detector/ (copied into oat-tools tools/site as '
                     'brand/fallacy-detector-og.png).\n'
                     'It is card-1200x630.svg with the description and address redrawn for the page: "Paste a '
                     'transcript and Claude flags\n'
                     'the logical fallacies in it." and the site address. Same lettering (Inter Regular, kerned, '
                     'outlined), same positions.\n'
                     'The other cards still describe the command-line tool, which is what the GitHub repo is.\n'),
        swatches=_sw('Steel', '#3B5B8C', '#2B4367', '#A9BEE0', 'The flag'),
    ),
    'reaper-react-bridge': dict(
        name='REAPER React Bridge',
        line='React UIs for REAPER JSFX effects, through a Python bridge.',
        endorsed=True, url='github.com/owencorpening/reaper-react-bridge',
        face=_WAL[0], lip=_WAL[1], outline_light=_WAL[2], outline_dark=_WAL[3],
        accent_on_dark=_WAL[3], accent_on_light=_WAL[0], glyph=reaper_bridge_glyph,
        rules=[_REAPER_RULE, 'Walnut marks the REAPER tools; they share it.'],
        swatches=_sw('Walnut', _WAL[0], _WAL[1], _WAL[3], 'The deck'),
    ),
    'reaper-insert-lyrics': dict(
        name='REAPER Insert Lyrics',
        line='Inserts Whisper-timed lyrics as items on a REAPER track.',
        endorsed=True, url='github.com/owencorpening/Reaper_InsertLyrics',
        face=_WAL[0], lip=_WAL[1], outline_light=_WAL[2], outline_dark=_WAL[3],
        accent_on_dark=_WAL[3], accent_on_light=_WAL[0], glyph=reaper_lyrics_glyph,
        rules=[_REAPER_RULE, 'Walnut marks the REAPER tools; they share it.'],
        swatches=_sw('Walnut', _WAL[0], _WAL[1], _WAL[3], 'The insert cursor'),
    ),
})


# --- Dec 15: Skillsinator ---------------------------------------------------

def skillsinator_glyph(face):
    # An open book (the skills) with a brass sparkle rising from its spine.
    return (f'<path d="M60,48 C50,42 38,40 24,42 V90 C38,88 50,90 60,96 Z" fill="{LIMESTONE}"/>'
            f'<path d="M68,48 C78,42 90,40 104,42 V90 C90,88 78,90 68,96 Z" fill="{LIMESTONE}"/>'
            f'<path d="M64,14 L67.5,25.5 L79,29 L67.5,32.5 L64,44 L60.5,32.5 L49,29 L60.5,25.5 Z" '
            f'fill="{BRASS_LIGHT}"/>')


_MUL = ('#7A2F5B', '#57213F', '#41182F', '#E3A6C8')

PRODUCTS.update({
    'skillsinator': dict(
        name='Skillsinator',
        line='Browse, review and install agent skills, without typing commands.',
        endorsed=True, url='github.com/owencorpening/oat-skillsinator',
        face=_MUL[0], lip=_MUL[1], outline_light=_MUL[2], outline_dark=_MUL[3],
        accent_on_dark=_MUL[3], accent_on_light=_MUL[0], glyph=skillsinator_glyph,
        # The same open book and sparkle as the flat icon, as a 24 px line icon.
        view_icon=('<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
                   'stroke-linejoin="round">'
                   '<path d="M3 5.5C5.5 4.5 8.5 4.5 12 6.5c3.5-2 6.5-2 9-1V19c-2.5-1-5.5-1-9 1-3.5-2-6.5-2-9-1V5.5z"/>'
                   '<path d="M12 6.5V20"/>'
                   '<path d="M17 1.5l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6z" fill="currentColor" '
                   'stroke-width="1"/></g>'),
        rules=['Claude and Claude Code are Anthropic trademarks: name them in plain text and never use '
               'Anthropic\u2019s logo or the Claude mark.',
               'Mulberry is pinker and cooler than Citation Capture\u2019s oxblood; keep them apart.'],
        swatches=_sw('Mulberry', _MUL[0], _MUL[1], _MUL[3], 'The sparkle'),
    ),
})


# --- Dec 20: Draftsman, endorsed (it was a standalone product until then) ---
import os as _os
from brandlib import BRASS as _BRASS, BRASS_DEEP as _BRASS_DEEP, BRASS_PALE as _BRASS_PALE

_D = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'draftsman-D-outline.txt')).read()


def draftsman_glyph(face):
    # The raised D of the type block, Source Serif 4 Bold outline (same as
    # the Nov 27 Draftsman icon: 74 units tall, baseline 92).
    gx0, gx1, gh = 31, 644, 657
    s = 74 / gh
    tx = 64 - (gx0 + gx1) / 2 * s
    return (f'<path d="{_D}" transform="translate({tx:.2f} 92) '
            f'scale({s:.5f} {-s:.5f})" fill="{INK}"/>')


PRODUCTS.update({
    'draftsman': dict(
        name='Draftsman',
        line='Publishing assistant your AI drives.',
        endorsed=True, url='github.com/owencorpening/Draftsman',
        face=BRASS_LIGHT, lip=_BRASS, outline_light=_BRASS_DEEP, outline_dark=_BRASS_PALE,
        accent_on_dark=BRASS_LIGHT, accent_on_light=_BRASS_DEEP,
        glyph=draftsman_glyph,
        brass_once=False,
        rules=['The three-quarter type block with its shadow is hero art, for 256 px and up.',
               'Draftsman is the one all-brass icon; the D is always ink.'],
        swatches=[('Brass light', BRASS_LIGHT, 'Icon face; accent on dark'),
                  ('Brass', _BRASS, 'Icon lip'),
                  ('Brass deep', _BRASS_DEEP, 'Accent text on light; light-mode outline'),
                  ('Brass pale', _BRASS_PALE, 'Dark-mode outline; block top'),
                  ('Ink', INK, 'The D; text on light'),
                  ('Limestone', LIMESTONE, 'Light backgrounds; text on dark')],
    ),
})


# --- Dec 27: Cutrate, public (its entry was private from Dec 25) ------------

CUTRATE_SHOTS = [(24, 32, LIMESTONE), (64, 24, LIMESTONE), (96, 8, BRASS_LIGHT)]


def cutrate_glyph(face):
    # A TV picture cut into three shots, each shorter than the last; the newest
    # is brass. Edges sit on the 16 px grid, so the small icon stays sharp.
    return ''.join(f'<rect x="{x}" y="24" width="{w}" height="64" rx="3" fill="{c}"/>'
                   for x, w, c in CUTRATE_SHOTS)


_OLI = ('#5B6120', '#3F4416', '#2C300F', '#CDD48E')

PRODUCTS.update({
    'cutrate': dict(
        name='Cutrate',
        line='Point your phone at a TV and see how fast the picture changes.',
        endorsed=True,
        url=None,              # as in the kit of Dec 25; its page is owensappliedthinking.com/tools/cutrate/
        motion=False,          # nothing made for Cutrate may flash
        maskable_scale=0.61,
        build_setup=['export BRAND_KIT_DATE=2026-12-25'],
        face=_OLI[0], lip=_OLI[1], outline_light=_OLI[2], outline_dark=_OLI[3],
        accent_on_dark=_OLI[3], accent_on_light=_OLI[0], glyph=cutrate_glyph,
        rules=['Say what it measures: cuts, shot length, flashes. Never call it a medical, safety or compliance test.',
               'Nothing in it flashes or strobes. No TV maker\u2019s, network\u2019s or app\u2019s logo or look.'],
        swatches=_sw('Olive', _OLI[0], _OLI[1], _OLI[3], 'The newest shot'),
    ),
})


# --- standalone products, kept outside this repo (see brandlib.private) ------
from brandlib import private as _private

if _private():
    PRODUCTS = {**_private().PRODUCTS, **PRODUCTS}

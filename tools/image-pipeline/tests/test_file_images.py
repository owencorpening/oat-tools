"""Tests for file-images. Run from tools/image-pipeline: python3 -m unittest discover -s tests -p 'test_*.py'"""

import contextlib
import importlib.machinery
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / 'file-images'
loader = importlib.machinery.SourceFileLoader('file_images', str(SCRIPT))
spec = importlib.util.spec_from_loader('file_images', loader)
fi = importlib.util.module_from_spec(spec)
loader.exec_module(fi)

URL = 'https://raw.githubusercontent.com/owencorpening/oat-assets/main'


class FileImagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.assets = root / 'oat-assets'
        self.content = root / 'oat-content'
        (self.assets / '_inbox').mkdir(parents=True)
        (self.content / 'drafts').mkdir(parents=True)
        (self.content / 'published').mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def capture(self, stem, ext='jpg'):
        d = self.assets / '_inbox' / stem
        d.mkdir()
        (d / f'{stem}.{ext}').write_bytes(b'img')
        (d / 'url.txt').write_text('https://example.com/photo')
        return d

    def write(self, rel, text):
        p = self.content / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fi.main(['--assets', str(self.assets), '--content', str(self.content), *args])
        return out.getvalue()

    def test_one_match_dry_run_then_apply(self):
        self.capture('desertRiver')
        draft = self.write('drafts/water-series/part-11-institutional-architecture/part-11.md',
                           f'![River]({URL}/_inbox/desertRiver/desertRiver.jpg)\n')
        out = self.run_tool()
        self.assertIn('Would move: _inbox/desertRiver/ -> water-series/part-11/desertRiver/', out)
        self.assertIn('+![River](' + URL + '/water-series/part-11/desertRiver/desertRiver.jpg)', out)
        self.assertTrue((self.assets / '_inbox' / 'desertRiver').is_dir(), 'dry run must not move')
        self.assertIn('_inbox', draft.read_text(), 'dry run must not rewrite')

        out = self.run_tool('--apply')
        dest = self.assets / 'water-series' / 'part-11' / 'desertRiver'
        self.assertTrue((dest / 'desertRiver.jpg').is_file())
        self.assertTrue((dest / 'url.txt').is_file(), 'credit files move with the image')
        self.assertFalse((self.assets / '_inbox' / 'desertRiver').exists())
        self.assertEqual(draft.read_text(), f'![River]({URL}/water-series/part-11/desertRiver/desertRiver.jpg)\n')
        self.assertIn('filed 1, still in inbox 0, warnings 0', out)

    def test_name_only_reference_is_filed_without_rewrite(self):
        self.capture('oldPump', 'png')
        draft = self.write('drafts/standalone/pump-story/pump-story.md', 'Figure: oldPump.png\n')
        self.run_tool('--apply')
        self.assertTrue((self.assets / 'standalone' / 'pump-story' / 'oldPump' / 'oldPump.png').is_file())
        self.assertEqual(draft.read_text(), 'Figure: oldPump.png\n')

    def test_no_match_stays_in_inbox(self):
        self.capture('unusedPhoto')
        self.capture('otherPhoto')
        self.write('drafts/CNG/cng-part-06-california/post.md', 'mentions unusedPhotos.jpg and xotherPhoto.jpg only\n')
        out = self.run_tool('--apply')
        self.assertTrue((self.assets / '_inbox' / 'unusedPhoto').is_dir())
        self.assertTrue((self.assets / '_inbox' / 'otherPhoto').is_dir())
        self.assertIn('filed 0, still in inbox 2, warnings 0', out)

    def test_two_drafts_files_with_first_and_warns(self):
        self.capture('sharedMap', 'png')
        a = self.write('drafts/water-series/part-10-gwetc-execution/a.md', f'![m]({URL}/_inbox/sharedMap/sharedMap.png)\n')
        b = self.write('drafts/water-series/part-12-geophysical-baseline/b.md', f'![m]({URL}/_inbox/sharedMap/sharedMap.png)\n')
        out = self.run_tool('--apply')
        self.assertTrue((self.assets / 'water-series' / 'part-10' / 'sharedMap' / 'sharedMap.png').is_file())
        self.assertIn('Warning: sharedMap: also used by drafts/water-series/part-12-geophysical-baseline/b.md', out)
        # Both drafts linked to the inbox address, so both now point at the filed copy.
        self.assertIn('/water-series/part-10/sharedMap/', a.read_text())
        self.assertIn('/water-series/part-10/sharedMap/', b.read_text())

    def test_already_filed_is_left_alone(self):
        self.capture('canalGate')
        (self.assets / 'water-series' / 'part-09' / 'canalGate').mkdir(parents=True)
        self.write('drafts/water-series/part-09-corridors/post.md', 'canalGate.jpg\n')
        out = self.run_tool('--apply')
        self.assertTrue((self.assets / '_inbox' / 'canalGate' / 'canalGate.jpg').is_file())
        self.assertIn('water-series/part-09/canalGate already exists', out)
        self.assertIn('filed 0, still in inbox 1, warnings 1', out)

    def test_image_used_by_published_article_is_not_moved(self):
        self.capture('liveFigure', 'png')
        self.write('drafts/water-series/part-13-capstone/post.md', 'liveFigure.png\n')
        self.write('published/water-series/part-01-foundation/post.md', 'liveFigure.png\n')
        out = self.run_tool('--apply')
        self.assertTrue((self.assets / '_inbox' / 'liveFigure').is_dir())
        self.assertIn('a published article uses it', out)

    def test_draft_without_series_folder_is_not_filed(self):
        self.capture('looseImage')
        self.write('drafts/loose.md', 'looseImage.jpg\n')
        out = self.run_tool('--apply')
        self.assertTrue((self.assets / '_inbox' / 'looseImage').is_dir())
        self.assertIn('not in a series folder', out)

    def test_target_folder_rule(self):
        d = self.content / 'drafts'
        self.assertEqual(fi.target_folder(d, d / 'water-series/part-10-gwetc-execution/x.md'), Path('water-series/part-10'))
        self.assertEqual(fi.target_folder(d, d / 'CNG/cng-part-06-california/x.md'), Path('CNG/cng-part-06-california'))
        self.assertEqual(fi.target_folder(d, d / 'water-series/appendix-b.md'), Path('water-series/appendix-b'))
        self.assertIsNone(fi.target_folder(d, d / 'loose.md'))


if __name__ == '__main__':
    unittest.main()

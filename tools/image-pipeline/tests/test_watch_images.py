"""watch-images.py: reading CreditLine's sidecars into url.txt, license.txt and photographer.txt."""

import importlib.machinery
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path

# The watcher imports watchdog at the top; the provenance writer doesn't need it.
for name in ('watchdog', 'watchdog.observers', 'watchdog.events'):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules['watchdog.observers'].Observer = object
sys.modules['watchdog.events'].FileSystemEventHandler = object

SCRIPT = Path(__file__).resolve().parent.parent / 'watch-images.py'
loader = importlib.machinery.SourceFileLoader('watch_images', str(SCRIPT))
spec = importlib.util.spec_from_loader('watch_images', loader)
wi = importlib.util.module_from_spec(spec)
loader.exec_module(wi)


class WriteProvenance(unittest.TestCase):
    def write(self, sidecar):
        d = Path(tempfile.mkdtemp())
        wi.write_provenance(d, sidecar)
        return {p.name: p.read_text() for p in d.iterdir()}

    def test_a_stock_photo(self):
        files = self.write({'license': 'unsplash', 'title': 'Harbor light at dusk', 'creator': 'Ann Lee',
                            'creatorUrl': 'https://unsplash.com/@annlee',
                            'sourceUrl': 'https://unsplash.com/photos/harbor-light-abc123',
                            'imageUrl': 'https://images.unsplash.com/photo-123',
                            'capturedAt': '2027-01-20T15:04:05.000Z', 'capturedWith': 'CreditLine 2.0.0'})
        self.assertEqual(files, {'url.txt': 'https://unsplash.com/photos/harbor-light-abc123',
                                 'license.txt': 'Unsplash License', 'photographer.txt': 'Ann Lee'})

    def test_unknown_license_is_written_as_license_txt_always_said_it(self):
        files = self.write({'license': 'unknown', 'sourceUrl': 'https://news.example/h'})
        self.assertEqual(files, {'url.txt': 'https://news.example/h', 'license.txt': 'MANUAL CHECK REQUIRED'})

    def test_a_creative_commons_license_gets_its_name_and_version(self):
        files = self.write({'license': 'cc-by-sa', 'licenseVersion': '4.0', 'sourceUrl': 'https://commons.wikimedia.org/x'})
        self.assertEqual(files['license.txt'], 'CC BY-SA 4.0')

    def test_an_older_meta_file_still_works(self):
        files = self.write({'url': 'https://unsplash.com/photos/a', 'photographer': 'Ann', 'license': 'Unsplash License'})
        self.assertEqual(files, {'url.txt': 'https://unsplash.com/photos/a', 'license.txt': 'Unsplash License',
                                 'photographer.txt': 'Ann'})


class LicenseWords(unittest.TestCase):
    def test_ids(self):
        cases = {
            ('pexels', ''): 'Pexels License',
            ('pixabay', ''): 'Pixabay Content License',
            ('cc0', '1.0'): 'CC0 1.0',
            ('pdm', '1.0'): 'Public Domain Mark 1.0',
            ('cc-by', '2.0'): 'CC BY 2.0',
            ('cc-by-nc-nd', '3.0'): 'CC BY-NC-ND 3.0',
            ('Own work', ''): 'Own work',
            ('', ''): '',
        }
        for (lic, ver), words in cases.items():
            self.assertEqual(wi.license_words({'license': lic, 'licenseVersion': ver}), words)


class Names(unittest.TestCase):
    def test_creditline_names(self):
        for name in ['harborLightAtDusk-3f9a1c.jpg', 'harbor-3f9a1c.webp', '2024Flood-a1b2c3.png', 'oldName.jpg']:
            self.assertTrue(wi.CAMEL_RE.match(name), name)
        for name in ['harbor-3f9a1c.json', 'Screenshot 2026.png', 'x.crdownload']:
            self.assertFalse(wi.CAMEL_RE.match(name), name)
        self.assertTrue(wi.SIDECAR_RE.match('harbor-3f9a1c.json'))
        self.assertFalse(wi.SIDECAR_RE.match('harbor-3f9a1c.jpg'))


class Watching(unittest.TestCase):
    def test_an_image_then_its_sidecar_end_up_in_the_inbox(self):
        root = Path(tempfile.mkdtemp())
        watch, inbox = root / 'CreditLine', root / '_inbox'
        watch.mkdir()
        old = (wi.INBOX_DIR, wi.wait_for_file_stable)
        wi.INBOX_DIR, wi.wait_for_file_stable = inbox, lambda p, timeout=10: p.exists()
        try:
            (watch / 'harbor-3f9a1c.jpg').write_bytes(b'img')
            wi.handle_new_file(watch / 'harbor-3f9a1c.jpg')
            (watch / 'harbor-3f9a1c.json').write_text('{"license": "pexels", "creator": "Mauricio", "sourceUrl": "https://pexels.com/photo/1"}')
            wi.handle_new_file(watch / 'harbor-3f9a1c.json')
        finally:
            wi.INBOX_DIR, wi.wait_for_file_stable = old
        folder = inbox / 'harbor-3f9a1c'
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ['harbor-3f9a1c.jpg', 'license.txt', 'photographer.txt', 'url.txt'])
        self.assertEqual((folder / 'license.txt').read_text(), 'Pexels License')
        self.assertEqual(list(watch.iterdir()), [])


if __name__ == '__main__':
    unittest.main()

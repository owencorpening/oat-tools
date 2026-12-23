#!/usr/bin/env python3
"""
Image watch script — monitors ~/Downloads/CreditLine/, where the CreditLine
extension saves each capture, and moves each image to one inbox,
~/dev/oat-assets/_inbox/[imageName]/. file-images later files each image
into the folder of the draft that uses it.

CreditLine saves [name]-[6 hex].[ext] and then its sidecar, [name]-[6 hex].json
(license, title, creator, creatorUrl, sourceUrl, imageUrl, capturedAt,
capturedWith). For each image the watcher writes url.txt, license.txt and
photographer.txt from the sidecar into the inbox folder, then deletes the
sidecar. Set CREDITLINE_DIR to watch another folder.
"""

import json
import os
import re
import shutil
import time
import logging
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

WATCH_DIR     = Path(os.environ.get('CREDITLINE_DIR') or Path.home() / "Downloads" / "CreditLine")
IMAGES_BASE   = Path.home() / "dev" / "oat-assets"
INBOX_DIR     = IMAGES_BASE / "_inbox"
LOG_FILE      = Path.home() / ".image-watch.log"

# CreditLine's names: a camelCase base (it can start with a digit), its
# -<6 hex>, an optional -crop-/-anim- suffix, an image extension. Everything in
# the folder is a capture, so no other check is needed.
CAMEL_RE = re.compile(
    r'^[a-zA-Z0-9]+'
    r'(?:-[0-9a-f]{6})?'
    r'(?:-(?:crop|anim)-[a-zA-Z0-9x.\-]+)?'
    r'\.(jpg|jpeg|png|webp|gif|svg|html)$'
)

SIDECAR_RE = re.compile(r'^[a-zA-Z0-9]+(?:-[0-9a-f]{6})?\.json$')

# CreditLine's license ids, as license.txt has always worded them.
SITE_LICENSES = {
    'unsplash': 'Unsplash License',
    'pexels': 'Pexels License',
    'pixabay': 'Pixabay Content License',
    'unknown': 'MANUAL CHECK REQUIRED',
}

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s  %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(),
    ]
)
log = logging.getLogger(__name__)


def license_words(sidecar: dict) -> str:
    """The sidecar's license as words: Unsplash License, CC BY-SA 4.0, MANUAL CHECK REQUIRED."""
    lic = str(sidecar.get('license') or '').strip()
    if not lic:
        return ''
    if lic.lower() in SITE_LICENSES:
        return SITE_LICENSES[lic.lower()]
    version = str(sidecar.get('licenseVersion') or '').strip()
    low = lic.lower()
    if low == 'cc0':
        name = 'CC0'
    elif low == 'pdm':
        name = 'Public Domain Mark'
    elif low.startswith('cc-by'):
        name = 'CC ' + lic[3:].upper()
    else:
        return lic
    return f"{name} {version}".strip()


def destination_dir(image_stem: str) -> Path:
    return INBOX_DIR / image_stem


def wait_for_file_stable(path: Path, timeout=10) -> bool:
    """Return True once file size stops changing (write complete)."""
    deadline = time.time() + timeout
    prev_size = -1
    while time.time() < deadline:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return False
        if size == prev_size and size > 0:
            return True
        prev_size = size
        time.sleep(0.5)
    return False


def write_provenance(dest_dir: Path, sidecar: dict):
    url = sidecar.get('sourceUrl') or sidecar.get('url')
    if url:
        (dest_dir / 'url.txt').write_text(url)
    license = license_words(sidecar)
    if license:
        (dest_dir / 'license.txt').write_text(license)
    creator = sidecar.get('creator') or sidecar.get('photographer') or ''
    if creator and creator != 'UNKNOWN':
        (dest_dir / 'photographer.txt').write_text(creator)
    log.info("PROVENANCE written in %s", dest_dir)


def handle_sidecar_file(path: Path):
    """The sidecar arrived — if the image is already in its destination, write provenance there."""
    if not wait_for_file_stable(path):
        return

    stem = path.name[: -len('.json')]
    dest_dir = destination_dir(stem)
    if dest_dir.exists():
        try:
            meta = json.loads(path.read_text())
            write_provenance(dest_dir, meta)
            path.unlink()
        except Exception as e:
            log.warning("Failed to write late provenance for %s: %s", stem, e)
    # If dest doesn't exist yet, leave the json — the image handler will pick it up.


def handle_image_file(path: Path):
    filename = path.name
    if not CAMEL_RE.match(filename):
        return

    if not wait_for_file_stable(path):
        return

    stem    = filename.rsplit('.', 1)[0]
    dest_dir = destination_dir(stem)
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest = dest_dir / filename
    if dest.exists():
        base, ext = filename.rsplit('.', 1)
        dest = dest_dir / f"{base}-1.{ext}"

    shutil.move(str(path), dest)
    log.info("MOVED  %s  →  %s", path, dest)

    sidecar_path = path.parent / (stem + '.json')
    if sidecar_path.exists():
        try:
            write_provenance(dest_dir, json.loads(sidecar_path.read_text()))
            sidecar_path.unlink()
        except Exception as e:
            log.warning("Failed to read the sidecar for %s: %s", stem, e)


def handle_new_file(path: Path):
    filename = path.name
    if SIDECAR_RE.match(filename):
        handle_sidecar_file(path)
    else:
        handle_image_file(path)


class DownloadsHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.is_directory:
            return
        handle_new_file(Path(event.src_path))

    def on_moved(self, event):
        # Browsers often write to a .crdownload/.part then rename on completion.
        if event.is_directory:
            return
        handle_new_file(Path(event.dest_path))


def main():
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    log.info("Watching %s; captures go to %s", WATCH_DIR, INBOX_DIR)

    observer = Observer()
    observer.schedule(DownloadsHandler(), str(WATCH_DIR), recursive=False)
    observer.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


if __name__ == "__main__":
    main()

'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { test } = require('node:test');

const QUERY = fs.readFileSync(path.join(__dirname, 'licenses-to-check.sql'), 'utf8');
const MIGRATIONS = path.join(__dirname, '../migrations');
const FREE = 'CC0 Equivalent (No Attribution)';
const CHECK = 'MANUAL CHECK REQUIRED';

function listed(rows) {
  const db = new DatabaseSync(':memory:');
  for (const name of fs.readdirSync(MIGRATIONS).sort()) db.exec(fs.readFileSync(path.join(MIGRATIONS, name), 'utf8'));
  const add = db.prepare(`INSERT INTO asset (id, asset_type, slug, display_name, source_url, license, provider, status)
    VALUES (?, 'image', 'x', 'X', ?, ?, ?, ?)`);
  rows.forEach(([url, license, provider = null, status = 'staged'], i) => add.run(String(i), url, license, provider, status));
  db.exec('PRAGMA query_only = ON'); // a query that writes fails here
  const found = db.prepare(QUERY).all().map(row => rows[Number(row.id)][0]);
  db.close();
  return found.sort();
}

test('lists free licenses of pages that are not on a stock site', () => {
  const wrong = [
    'https://www.google.com/search?q=site:unsplash.com',
    'https://example.org?u=https://unsplash.com/photos/a',
    'https://example.org/unsplash.com/a.jpg',
    'https://example.org#pexels.com',
    'https://unsplash.com.example.org/photos/a',
    'https://notpixabay.com/a',
    'https://unsplash.com@example.org/a',
    null,
  ];
  const right = [
    'https://unsplash.com/photos/a',
    'https://www.pexels.com/photo/a-1/?q=1',
    'https://images.unsplash.com:443/a',
    'HTTPS://PIXABAY.COM',
  ];
  assert.deepEqual(listed([...wrong, ...right].map(url => [url, FREE])), [...wrong].sort());
});

test('lists placeholders where the source may state a license', () => {
  assert.deepEqual(listed([
    ['https://commons.wikimedia.org/wiki/File:A.jpg', CHECK],
    ['https://flickr.com/photos/a/1', 'Unknown', 'openverse'],
    ['https://example.org/a', CHECK],
    ['https://commons.wikimedia.org/wiki/File:B.jpg', 'CC BY 4.0'],
    ['https://commons.wikimedia.org/wiki/File:C.jpg', CHECK, null, 'discarded'],
  ]), ['https://commons.wikimedia.org/wiki/File:A.jpg', 'https://flickr.com/photos/a/1']);
});

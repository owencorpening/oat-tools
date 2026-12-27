'use strict';

const crypto = require('crypto');

function normalizeImageRecord(input = {}) {
  const sourceName = first(input.sourceName, input.name, input.displayName);
  const displayName = first(input.displayName, input.name, sourceName);
  const sourceUrl = first(input.sourceUrl, input.url);
  const imageSrc = first(input.imageSrc, input.image_src);
  const slug = first(input.slug, slugFromName(displayName));

  return {
    ...input,
    slug,
    displayName,
    sourceName,
    sourcePath: first(input.sourcePath, input.path),
    sourceUrl,
    imageSrc,
    photographer: first(input.photographer),
    license: first(input.license),
    attribution: first(input.attribution),
    status: first(input.status, hasProvenance(input) ? 'candidate' : 'needs-provenance'),
    section: first(input.section),
    target: first(input.target),
    figureNumber: first(input.figureNumber, input.figNum),
    draftContext: first(input.draftContext),

    // Compatibility fields used by the current webview and placement helpers.
    name: first(input.name, displayName),
    url: first(input.url, sourceUrl)
  };
}

function normalizeImageRecords(records = []) {
  return records.map(normalizeImageRecord);
}

// Never empty: the ledger refuses an image without a slug. A name with nothing
// a slug can have, such as 写真, gets a code made from it: the slug is also the
// folder, and two such images in one would overwrite each other's credit.
function slugFromName(name = '') {
  const text = String(name).trim();
  const slug = text
    .normalize('NFKD')
    .replace(/\p{M}/gu, '') // Zoë becomes zoe, not zo-
    .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
    .replace(/[^a-zA-Z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .toLowerCase();
  if (slug || !text) return slug || 'captured-image';
  return `captured-image-${crypto.createHash('sha256').update(text).digest('hex').slice(0, 8)}`;
}

// What the bookmarklet, the Worker and the providers write when they don't know.
const NOT_KNOWN = ['UNKNOWN', 'MANUAL CHECK REQUIRED'];

// Whether it says where the image is from, who made it and under what license.
function hasProvenance(input = {}) {
  const known = value => value !== '' && !NOT_KNOWN.includes(String(value).trim().toUpperCase());
  return known(first(input.sourceUrl, input.url, input.sourcePath, input.path))
    && known(first(input.photographer))
    && known(first(input.license));
}

function first(...values) {
  for (const value of values) {
    if (value !== undefined && value !== null && String(value).trim() !== '') return value;
  }
  return '';
}

module.exports = {
  normalizeImageRecord,
  normalizeImageRecords,
  hasProvenance,
  slugFromName
};

'use strict';

const assert = require('node:assert/strict');
const test = require('node:test');
const { normalizeImageRecord, normalizeImageRecords, hasProvenance, slugFromName } = require('../lib/imageRecord');
const imageIntake = require('../lib/imageIntake');

// Each field, and the names it can arrive under: the first one that has a value wins.
const NAMES = {
  sourceName: ['sourceName', 'name', 'displayName'],
  displayName: ['displayName', 'name', 'sourceName'],
  sourceUrl: ['sourceUrl', 'url'],
  sourcePath: ['sourcePath', 'path'],
  imageSrc: ['imageSrc', 'image_src'],
  figureNumber: ['figureNumber', 'figNum'],
  name: ['name', 'displayName', 'sourceName'],
  url: ['url', 'sourceUrl'],
  photographer: ['photographer'],
  license: ['license'],
  attribution: ['attribution'],
  section: ['section'],
  target: ['target'],
  draftContext: ['draftContext']
};

for (const [field, names] of Object.entries(NAMES)) {
  test(`${field}: read from ${names.join(', then ')}`, () => {
    names.forEach((winner, i) => {
      const values = Object.fromEntries(names.slice(i).map(name => [name, `from ${name}`]));
      assert.equal(normalizeImageRecord(values)[field], `from ${winner}`);
      // One that is there but empty doesn't win.
      for (const empty of ['', '  ', null, undefined]) {
        const above = Object.fromEntries(names.slice(0, i).map(name => [name, empty]));
        assert.equal(normalizeImageRecord({ ...values, ...above })[field], `from ${winner}`);
      }
    });
    assert.equal(normalizeImageRecord({})[field], '');
  });
}

test('other fields stay, zero counts as a value, and the input is not changed', () => {
  const input = Object.freeze({ id: 'asset-1', contentHash: 'sha256:0', figNum: 0, name: 'Dam' });
  const record = normalizeImageRecord(input);
  assert.deepEqual([record.id, record.contentHash, record.figureNumber], ['asset-1', 'sha256:0', 0]);
  assert.equal(normalizeImageRecord().slug, 'captured-image');
  assert.deepEqual(normalizeImageRecords([input, { name: 'River' }]).map(r => r.slug), ['dam', 'river']);
  assert.deepEqual(normalizeImageRecords(), []);
});

test('slug: a given one is kept, otherwise it comes from the display name', () => {
  assert.equal(normalizeImageRecord({ slug: 'mine', displayName: 'Other' }).slug, 'mine');
  assert.equal(normalizeImageRecord({ displayName: 'Hoover Dam', name: 'x' }).slug, 'hoover-dam');
  const slugs = {
    riverCrossingPhoto: 'river-crossing-photo',
    '  A/B: "50%" off!  ': 'a-b-50-off',
    '../../etc/passwd': 'etc-passwd',
    'Zoë Müller': 'zoe-muller',
    'Photo — 写真 2': 'photo-2',
    '': 'captured-image'
  };
  for (const [name, slug] of Object.entries(slugs)) assert.equal(slugFromName(name), slug);
  // The ledger refuses an empty one, and two images can't share a folder.
  assert.match(slugFromName('写真'), /^captured-image-[0-9a-f]{8}$/);
  assert.equal(slugFromName('写真'), slugFromName(' 写真 '));
  assert.notEqual(slugFromName('写真'), slugFromName('水'));
});

const KNOWN = { photographer: 'Libby Smith', license: 'CC BY 4.0', sourceUrl: 'https://example.com/a' };

test('status: needs-provenance until source, photographer and license are known', () => {
  assert.equal(normalizeImageRecord(KNOWN).status, 'candidate');
  for (const field of Object.keys(KNOWN)) {
    for (const value of [undefined, null, '', ' ', 'UNKNOWN', 'unknown ', 'MANUAL CHECK REQUIRED']) {
      const record = normalizeImageRecord({ ...KNOWN, [field]: value });
      assert.equal(record.status, 'needs-provenance', `${field}: ${value}`);
    }
  }
  assert.equal(normalizeImageRecord({}).status, 'needs-provenance');
  assert.equal(normalizeImageRecord({ status: 'staged' }).status, 'staged'); // a given one is kept
});

test('status: the source can come under each of its names, or be a file on this computer', () => {
  const { sourceUrl, ...credit } = KNOWN;
  for (const name of ['sourceUrl', 'url', 'sourcePath', 'path']) assert.equal(hasProvenance({ ...credit, [name]: 'x' }), true);
  assert.equal(hasProvenance(credit), false);
});

test('intake and the record agree on the status', async () => {
  const file = { id: 'a', filePath: __filename };
  for (const credit of [{}, { photographer: 'A' }, { photographer: 'UNKNOWN', license: 'CC0' }, { photographer: 'A', license: 'CC0' }]) {
    const fromUrl = imageIntake.fromUrl({ id: 'a', url: KNOWN.sourceUrl, ...credit });
    const fromFile = await imageIntake.fromUserFile({ ...file, ...credit });
    for (const asset of [fromUrl, fromFile]) {
      const { status, ...rest } = asset;
      assert.equal(status, normalizeImageRecord(rest).status);
      assert.equal(status, credit.photographer === 'A' && credit.license ? 'candidate' : 'needs-provenance');
    }
  }
});

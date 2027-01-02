'use strict';

const assert = require('assert');
const { handleRequest: realHandleRequest } = require('./index');

// Most tests exercise routes, not auth, and pass no token; give them the
// explicit local opt-out. Auth behaviour is tested against realHandleRequest.
const handleRequest = (request, env = {}) =>
  realHandleRequest(request, { LEDGER_ALLOW_UNAUTHENTICATED: 'true', ...env });
const loc = require('./imageProviders/loc');
const { FakeD1 } = require('./testFakeD1');

async function testCreateAsset() {
  const env = { DB: new FakeD1(), LEDGER_API_TOKEN: 'secret' };
  const response = await handleRequest(jsonRequest('/assets', {
    asset: {
      id: 'asset-1',
      assetType: 'image',
      slug: 'river-map',
      displayName: 'River Map',
      sourceUrl: 'https://example.com/river-map.jpg',
      photographer: 'Owen',
      license: 'OAT'
    }
  }, 'secret'), env);
  const body = await response.json();

  assert.strictEqual(response.status, 201);
  assert.strictEqual(body.asset.display_name, 'River Map');
  assert.strictEqual(env.DB.one('asset', 'asset-1').source_url, 'https://example.com/river-map.jpg');
}

async function testCaptureImage() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    LEDGER_API_TOKEN: 'secret',
    UNSPLASH_ACCESS_KEY: 'unsplash-key',
    fetch: async url => {
      fetched.push(url);
      return {
        ok: true,
        json: async () => ({
          user: { name: 'API Photographer' },
          urls: { regular: 'https://images.unsplash.com/api-photo' }
        })
      };
    }
  };
  const response = await handleRequest(jsonRequest('/captures/image', {
    id: 'asset-capture',
    pageTitle: 'River Crossing Photo',
    sourceUrl: 'https://unsplash.com/photos/river-crossing-abc123',
    photographer: 'Scraped Photographer',
    intakeSection: 'standalone/river-story'
  }, 'secret'), env);
  const body = await response.json();
  const row = env.DB.one('asset', 'asset-capture');

  assert.strictEqual(response.status, 201);
  assert.strictEqual(body.asset.id, 'asset-capture');
  assert.strictEqual(row.slug, 'river-crossing-photo');
  assert.strictEqual(row.source_url, 'https://unsplash.com/photos/river-crossing-abc123');
  assert.strictEqual(row.image_src, 'https://images.unsplash.com/api-photo');
  assert.strictEqual(row.photographer, 'API Photographer');
  assert.strictEqual(row.license, 'Unsplash License');
  assert.strictEqual(row.attribution, 'Image: River Crossing Photo, by API Photographer, Source: unsplash.com. License: Unsplash License.');
  assert.strictEqual(row.status, 'staged');
  assert.strictEqual(row.intake_section, 'standalone/river-story');
  assert.deepStrictEqual(fetched, [
    'https://api.unsplash.com/photos/abc123?client_id=unsplash-key'
  ]);
}

async function testCaptureImageResolvesBareUnsplashId() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    LEDGER_API_TOKEN: 'secret',
    UNSPLASH_ACCESS_KEY: 'unsplash-key',
    fetch: async url => {
      fetched.push(url);
      return {
        ok: true,
        json: async () => ({
          user: { name: 'API Photographer' },
          urls: { regular: 'https://images.unsplash.com/api-photo' }
        })
      };
    }
  };
  await handleRequest(jsonRequest('/captures/image', {
    id: 'asset-capture-bare',
    pageTitle: 'Bare Id Photo',
    sourceUrl: 'https://unsplash.com/photos/eOvv6TjnSjc'
  }, 'secret'), env);

  assert.deepStrictEqual(fetched, [
    'https://api.unsplash.com/photos/eOvv6TjnSjc?client_id=unsplash-key'
  ]);
}

async function testPexelsProviderRoutes() {
  let response = await handleRequest(new Request('https://ledger.test/image-providers'), { DB: new FakeD1() });
  let body = await response.json();
  assert.strictEqual(response.status, 200);
  // Key-gated providers must not show up with no env vars set. (Providers
  // that need no key at all — Openverse, Wikimedia, LOC — are always
  // enabled and expected here; we only assert the negative for pexels.)
  assert(!body.providers.some(p => p.id === 'pexels'), 'pexels should not be enabled without PEXELS_ACCESS_KEY');

  const fetched = [];
  const env = {
    DB: new FakeD1(),
    PEXELS_ACCESS_KEY: 'pexels-key',
    fetch: async (url, init) => {
      fetched.push([url, init]);
      if (String(url).includes('/v1/search')) {
        return {
          ok: true,
          json: async () => ({
            page: 1,
            per_page: 12,
            total_results: 1,
            photos: [pexelsPhoto(1234)]
          })
        };
      }
      if (String(url).includes('/v1/photos/1234')) {
        return {
          ok: true,
          json: async () => pexelsPhoto(1234)
        };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  response = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  body = await response.json();
  assert.strictEqual(response.status, 200);
  assert(body.providers.some(p => p.id === 'pexels'), 'pexels should be enabled with PEXELS_ACCESS_KEY set');

  response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wetland&providers=pexels'), env);
  body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.results.length, 1);
  assert.strictEqual(body.results[0].provider, 'pexels');
  assert.strictEqual(body.results[0].providerId, '1234');
  assert.strictEqual(body.results[0].sourceUrl, 'https://www.pexels.com/photo/misty-wetland-1234/');
  assert.strictEqual(body.results[0].imageSrc, 'https://images.pexels.com/photos/1234/large2x.jpeg');
  assert.strictEqual(fetched[0][0], 'https://api.pexels.com/v1/search?query=wetland&page=1&per_page=12');
  assert.deepStrictEqual(fetched[0][1].headers, { Authorization: 'pexels-key' });

  response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'pexels',
    providerId: '1234'
  }), env);
  body = await response.json();
  const row = env.DB.one('asset', body.asset.id);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(row.status, 'staged');
  assert.strictEqual(row.display_name, 'Misty wetland at dawn');
  assert.strictEqual(row.source_name, 'pexels:1234');
  assert.strictEqual(row.source_url, 'https://www.pexels.com/photo/misty-wetland-1234/');
  assert.strictEqual(row.image_src, 'https://images.pexels.com/photos/1234/large2x.jpeg');
  assert.strictEqual(row.photographer, 'Pexels Photographer');
  assert.strictEqual(row.license, 'Pexels License');
  assert.strictEqual(row.requires_attribution, 0);
  assert.strictEqual(row.allows_commercial_use, 1);
  assert.strictEqual(row.allows_modification, 1);
}

async function testPexelsProviderSearchFailureIsControlled() {
  const env = {
    DB: new FakeD1(),
    PEXELS_ACCESS_KEY: 'pexels-key',
    fetch: async () => ({ ok: false, json: async () => ({}) })
  };

  const response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wetland&providers=pexels'), env);
  const body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.deepStrictEqual(body.results, []);
}

async function testUnsplashProviderRoutes() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    UNSPLASH_ACCESS_KEY: 'unsplash-key',
    fetch: async (url, init) => {
      fetched.push([url, init]);
      if (String(url).includes('/search/photos')) {
        return {
          ok: true,
          json: async () => ({
            total: 1,
            total_pages: 1,
            results: [unsplashPhoto('eOvv6TjnSjc')]
          })
        };
      }
      if (String(url).includes('/photos/eOvv6TjnSjc')) {
        return {
          ok: true,
          json: async () => unsplashPhoto('eOvv6TjnSjc')
        };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  let response = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  let body = await response.json();
  assert.strictEqual(response.status, 200);
  assert(body.providers.some(p => p.id === 'unsplash'), 'unsplash should be enabled with UNSPLASH_ACCESS_KEY set');

  response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wetland&providers=unsplash'), env);
  body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.results.length, 1);
  assert.strictEqual(body.results[0].provider, 'unsplash');
  assert.strictEqual(body.results[0].providerId, 'eOvv6TjnSjc');
  assert.strictEqual(body.results[0].sourceUrl, 'https://unsplash.com/photos/eOvv6TjnSjc');
  assert.strictEqual(body.results[0].imageSrc, 'https://images.unsplash.com/photos/eOvv6TjnSjc/regular.jpeg');
  assert(String(fetched[0][0]).startsWith('https://api.unsplash.com/search/photos?query=wetland&page=1&per_page=12'));

  response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'unsplash',
    providerId: 'eOvv6TjnSjc'
  }), env);
  body = await response.json();
  const row = env.DB.one('asset', body.asset.id);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(row.status, 'staged');
  assert.strictEqual(row.display_name, 'Misty wetland at dawn');
  assert.strictEqual(row.source_name, 'unsplash:eOvv6TjnSjc');
  assert.strictEqual(row.source_url, 'https://unsplash.com/photos/eOvv6TjnSjc');
  assert.strictEqual(row.image_src, 'https://images.unsplash.com/photos/eOvv6TjnSjc/regular.jpeg');
  assert.strictEqual(row.photographer, 'Unsplash Photographer');
  assert.strictEqual(row.license, 'Unsplash License');
  assert.strictEqual(row.requires_attribution, 0);
  assert.strictEqual(row.allows_commercial_use, 1);
  assert.strictEqual(row.allows_modification, 1);
  assert.strictEqual(row.provider, 'unsplash');
  assert.strictEqual(row.provider_id, 'eOvv6TjnSjc');
  assert.strictEqual(row.photographer_url, 'https://unsplash.com/@unsplash-photographer');
  assert.strictEqual(row.download_location, 'https://api.unsplash.com/photos/eOvv6TjnSjc/download');
  assert(row.retrieved_at, 'retrieved_at should be set at capture time');
  assert.strictEqual(JSON.parse(row.raw_provider_record).id, 'eOvv6TjnSjc');
}

async function testRecordAssetUseSucceedsForUnsplash() {
  const pingedUrls = [];
  const env = {
    DB: new FakeD1(),
    UNSPLASH_ACCESS_KEY: 'unsplash-key',
    fetch: async (url, init) => {
      if (String(url).includes('/photos/eOvv6TjnSjc/download')) {
        pingedUrls.push([url, init]);
        return { ok: true, json: async () => ({ url: 'https://signed.example/photo.jpg' }) };
      }
      if (String(url).includes('/photos/eOvv6TjnSjc')) {
        return { ok: true, json: async () => unsplashPhoto('eOvv6TjnSjc') };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  const capture = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'unsplash',
    providerId: 'eOvv6TjnSjc'
  }), env);
  const { asset } = await capture.json();

  const response = await handleRequest(
    jsonRequest(`/assets/${asset.id}/record-use`, {}),
    env
  );
  const body = await response.json();

  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.hasProvenance, true);
  assert.strictEqual(body.pingPerformed, true);
  assert.strictEqual(body.provider, 'unsplash');
  assert.strictEqual(body.providerId, 'eOvv6TjnSjc');
  assert.strictEqual(body.photographerUrl, 'https://unsplash.com/@unsplash-photographer');
  assert.strictEqual(body.rawProviderRecord.id, 'eOvv6TjnSjc');
  assert(body.pingedAt, 'response should include pingedAt');
  assert.strictEqual(pingedUrls.length, 1);
  assert.deepStrictEqual(pingedUrls[0][1].headers, { Authorization: 'Client-ID unsplash-key' });
  // Templated, not the provider's raw attribution string — same shape
  // regardless of provider (see imageProviders/index.js buildAttributionText).
  assert.strictEqual(body.attributionText, 'Photo by Unsplash Photographer on Unsplash');
  assert.notStrictEqual(body.attributionText, body.attribution, 'attributionText should not be the raw per-provider attribution field');

  const row = env.DB.one('asset', asset.id);
  assert.strictEqual(row.download_location_pinged_at, body.pingedAt);
}

async function testRecordAssetUseHasNoProvenanceForPlainAsset() {
  const env = { DB: new FakeD1() };
  const created = await handleRequest(jsonRequest('/assets', {
    asset: {
      id: 'asset-plain',
      assetType: 'image',
      slug: 'plain-image',
      displayName: 'Plain Image',
      sourceUrl: 'https://example.com/plain.jpg'
    }
  }), env);
  assert.strictEqual(created.status, 201);

  const response = await handleRequest(jsonRequest('/assets/asset-plain/record-use', {}), env);
  const body = await response.json();

  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.hasProvenance, false);
  assert.strictEqual(body.pingPerformed, false);
  assert.strictEqual(env.DB.one('asset', 'asset-plain').download_location_pinged_at, undefined);
}

async function testRecordAssetUseFailsLoudlyOnProviderError() {
  const env = {
    DB: new FakeD1(),
    UNSPLASH_ACCESS_KEY: 'unsplash-key',
    fetch: async url => {
      if (String(url).includes('/download')) return { ok: false, json: async () => ({}) };
      if (String(url).includes('/photos/eOvv6TjnSjc')) {
        return { ok: true, json: async () => unsplashPhoto('eOvv6TjnSjc') };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  const capture = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'unsplash',
    providerId: 'eOvv6TjnSjc'
  }), env);
  const { asset } = await capture.json();

  const response = await handleRequest(
    jsonRequest(`/assets/${asset.id}/record-use`, {}),
    env
  );

  assert.strictEqual(response.status, 502);
  assert.strictEqual(env.DB.one('asset', asset.id).download_location_pinged_at, undefined);
}

async function testRecordAssetUseRejectsUnknownAsset() {
  const env = { DB: new FakeD1() };
  const response = await handleRequest(jsonRequest('/assets/does-not-exist/record-use', {}), env);
  assert.strictEqual(response.status, 404);
}

async function testUnsplashProviderSearchFailureIsControlled() {
  const env = {
    DB: new FakeD1(),
    UNSPLASH_ACCESS_KEY: 'unsplash-key',
    fetch: async () => ({ ok: false, json: async () => ({}) })
  };

  const response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wetland&providers=unsplash'), env);
  const body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.deepStrictEqual(body.results, []);
}

async function testCaptureProviderImageRejectsDisabledProvider() {
  const env = { DB: new FakeD1() };

  const response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'unsplash',
    providerId: 'eOvv6TjnSjc'
  }), env);

  assert.strictEqual(response.status, 400);
}

async function testPixabayProviderRoutes() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    PIXABAY_API_KEY: 'pixabay-key',
    fetch: async (url, init) => {
      fetched.push([url, init]);
      if (String(url).includes('per_page=12') && String(url).includes('q=wheat')) {
        return { ok: true, json: async () => ({ total: 1, totalHits: 1, hits: [pixabayPhoto(9001)] }) };
      }
      if (String(url).includes('id=9001')) {
        return { ok: true, json: async () => ({ hits: [pixabayPhoto(9001)] }) };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  let response = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  let body = await response.json();
  assert.strictEqual(response.status, 200);
  assert(body.providers.some(p => p.id === 'pixabay'), 'pixabay should be enabled with PIXABAY_API_KEY set');

  response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wheat&providers=pixabay'), env);
  body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.results.length, 1);
  assert.strictEqual(body.results[0].provider, 'pixabay');
  assert.strictEqual(body.results[0].providerId, '9001');
  assert.strictEqual(body.results[0].sourceUrl, 'https://pixabay.com/photos/wheat-field-9001/');
  assert.strictEqual(body.results[0].photographerUrl, 'https://pixabay.com/users/PixabayContributor-5555/');
  assert(String(fetched[0][0]).includes('key=pixabay-key'));

  response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'pixabay',
    providerId: '9001'
  }), env);
  body = await response.json();
  const row = env.DB.one('asset', body.asset.id);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(row.status, 'staged');
  assert.strictEqual(row.source_name, 'pixabay:9001');
  assert.strictEqual(row.license, 'Pixabay Content License');
  assert.strictEqual(row.license_url, 'https://pixabay.com/service/license/');
  assert.strictEqual(row.requires_attribution, 0);
  assert.strictEqual(row.allows_commercial_use, 1);
  assert.strictEqual(row.allows_modification, 1);
  assert.strictEqual(row.photographer_url, 'https://pixabay.com/users/PixabayContributor-5555/');
}

async function testOpenverseSearchFiltersOutNcAndNdLicenses() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    fetch: async (url, init) => {
      fetched.push([url, init]);
      return {
        ok: true,
        json: async () => ({
          result_count: 3,
          page_count: 1,
          results: [
            openversePhoto('by-photo-1', 'by'),
            openversePhoto('nc-photo-1', 'by-nc'),
            openversePhoto('nd-photo-1', 'by-nd')
          ]
        })
      };
    }
  };

  const response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wetland&providers=openverse'), env);
  const body = await response.json();

  assert.strictEqual(response.status, 200);
  // by-nc and by-nd must never surface, even though the mock server
  // returned them — this is the client-side backstop, independent of
  // whatever the license_type request param actually did server-side.
  assert.deepStrictEqual(body.results.map(r => r.providerId), ['by-photo-1']);
  assert(String(fetched[0][0]).includes('license_type=commercial%2Cmodification'));
}

async function testOpenverseProviderRoutesAndUpstreamProvenance() {
  const env = {
    DB: new FakeD1(),
    fetch: async url => {
      if (String(url).includes('/images/?')) {
        return { ok: true, json: async () => ({ result_count: 1, page_count: 1, results: [openversePhoto('abc-123', 'by-sa')] }) };
      }
      if (String(url).includes('/images/abc-123/')) {
        return { ok: true, json: async () => openversePhoto('abc-123', 'by-sa') };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  let response = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  let body = await response.json();
  assert.strictEqual(response.status, 200);
  assert(body.providers.some(p => p.id === 'openverse'), 'openverse should always be enabled (no key required)');

  response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=wetland&providers=openverse'), env);
  body = await response.json();
  assert.strictEqual(body.results[0].photographer, 'Jane Photographer');
  assert.strictEqual(body.results[0].photographerUrl, 'https://flickr.com/people/janephotographer');
  assert.strictEqual(body.results[0].license, 'CC BY-SA');
  assert.strictEqual(body.results[0].requiresAttribution, true);
  assert.strictEqual(body.results[0].allowsCommercialUse, true);

  response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'openverse',
    providerId: 'abc-123'
  }), env);
  body = await response.json();
  const row = env.DB.one('asset', body.asset.id);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(row.provider, 'openverse', 'provider column stays "openverse" — the API we queried');
  assert.strictEqual(row.original_source, 'flickr', 'upstream source recorded distinctly from the provider');
  assert.strictEqual(row.original_source_url, 'https://flickr.com/photos/janephotographer/123456');
  assert.strictEqual(row.source_url, 'https://flickr.com/photos/janephotographer/123456');
  assert.strictEqual(row.requires_attribution, 1);
  assert.strictEqual(row.allows_commercial_use, 1);
  assert.strictEqual(row.allows_modification, 1);
  assert.strictEqual(row.attribution, 'Photo by Jane Photographer, via Openverse (CC BY-SA).');
}

async function testWikimediaSearchAndCaptureExtractsExtmetadata() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    fetch: async (url, init) => {
      fetched.push([url, init]);
      if (String(url).includes('generator=search')) {
        return {
          ok: true,
          json: async () => ({
            query: { pages: { 555: wikimediaPage(555, 'CC BY-SA 4.0') } }
          })
        };
      }
      if (String(url).includes('pageids=555')) {
        return { ok: true, json: async () => ({ query: { pages: { 555: wikimediaPage(555, 'CC BY-SA 4.0') } } }) };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  let response = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  let body = await response.json();
  assert(body.providers.some(p => p.id === 'wikimedia'), 'wikimedia should always be enabled (no key required)');

  response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=lighthouse&providers=wikimedia'), env);
  body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.results.length, 1);
  assert.strictEqual(body.results[0].providerId, '555');
  // Artist field arrives as HTML ("<a href=...>Jane Doe</a>") — must be
  // stripped to plain text before it's used as a photographer name.
  assert.strictEqual(body.results[0].photographer, 'Jane Doe');
  assert.strictEqual(body.results[0].license, 'CC BY-SA 4.0');
  assert.strictEqual(body.results[0].requiresAttribution, true);
  assert.strictEqual(body.results[0].allowsCommercialUse, true);
  assert.strictEqual(body.results[0].allowsModification, true);
  // Mandatory per Wikimedia Foundation API Usage Guidelines — not optional.
  assert.deepStrictEqual(fetched[0][1].headers, { 'User-Agent': 'OAT-Image-Staging/1.0 (https://github.com/owencorpening/oat-tools)' });

  response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'wikimedia',
    providerId: '555'
  }), env);
  body = await response.json();
  const row = env.DB.one('asset', body.asset.id);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(row.photographer, 'Jane Doe');
  assert.strictEqual(row.license, 'CC BY-SA 4.0');
  assert.strictEqual(row.requires_attribution, 1);
}

async function testWikimediaUnknownLicenseNeedsProvenanceReview() {
  const env = {
    DB: new FakeD1(),
    fetch: async url => {
      if (String(url).includes('pageids=777')) {
        return { ok: true, json: async () => ({ query: { pages: { 777: wikimediaPage(777, '') } } }) };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  const response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'wikimedia',
    providerId: '777'
  }), env);
  const body = await response.json();
  const row = env.DB.one('asset', body.asset.id);

  assert.strictEqual(response.status, 201);
  // No confidently-classifiable license → route to needs-provenance rather
  // than guess a capability flag that might be wrong.
  assert.strictEqual(row.status, 'needs-provenance');
  assert.strictEqual(row.requires_attribution, undefined);
}

async function testSmithsonianProviderRoutesAreAlwaysCc0() {
  const fetched = [];
  const env = {
    DB: new FakeD1(),
    SMITHSONIAN_API_KEY: 'smithsonian-key',
    fetch: async (url, init) => {
      fetched.push([url, init]);
      if (String(url).includes('/search?')) {
        return { ok: true, json: async () => ({ response: { rowCount: 1, rows: [smithsonianRow('nmnh_12345')] } }) };
      }
      if (String(url).includes('/content/nmnh_12345')) {
        return { ok: true, json: async () => ({ response: smithsonianRow('nmnh_12345') }) };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  let response = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  let body = await response.json();
  assert(body.providers.some(p => p.id === 'smithsonian'), 'smithsonian should be enabled with SMITHSONIAN_API_KEY set');

  response = await handleRequest(new Request('https://ledger.test/image-providers/search?q=meteorite&providers=smithsonian'), env);
  body = await response.json();
  assert.strictEqual(response.status, 200);
  assert.strictEqual(body.results.length, 1);
  assert.strictEqual(body.results[0].providerId, 'nmnh_12345');
  assert.strictEqual(body.results[0].sourceUrl, 'http://n2t.net/ark:/65665/nmnh_12345');
  assert(String(fetched[0][0]).includes('api_key=smithsonian-key'));

  response = await handleRequest(jsonRequest('/captures/provider-image', {
    provider: 'smithsonian',
    providerId: 'nmnh_12345'
  }), env);
  body = await response.json();
  const row = env.DB.one('asset', body.asset.id);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(row.license, 'CC0');
  assert.strictEqual(row.requires_attribution, 0);
  assert.strictEqual(row.allows_commercial_use, 1);
  assert.strictEqual(row.allows_modification, 1);
  assert.strictEqual(row.photographer, 'Jane Curator');
}

// LOC is hardcoded disabled (see imageProviders/loc.js) because loc.gov's
// WAF blocks Cloudflare Workers traffic in production — confirmed via
// wrangler tail, not assumed. The parsing/routing logic is still correct
// and worth protecting, so these call the module's search/resolve
// directly rather than going through the registry, which now refuses it
// (covered separately by testLocIsDisabledPendingWorkersUnblock below).
async function testLocConfidentPublicDomainGetsFlagsAssigned() {
  const env = {
    fetch: async url => {
      if (String(url).includes('/search/')) {
        return { ok: true, json: async () => ({ pagination: { of: 1 }, results: [locRow('2018666890', 'No known restrictions on publication.')] }) };
      }
      if (String(url).includes('/item/2018666890/')) {
        return { ok: true, json: async () => ({ item: locRow('2018666890', 'No known restrictions on publication.') }) };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  const searchResult = await loc.search({ query: 'lighthouse', page: 1, perPage: 12 }, env);
  assert.strictEqual(searchResult.results.length, 1);
  assert.strictEqual(searchResult.results[0].providerId, '2018666890');
  assert.strictEqual(searchResult.results[0].allowsCommercialUse, true);
  assert.strictEqual(searchResult.results[0].sourceUrl, 'https://www.loc.gov/item/2018666890/');
  // Highest-resolution entry (last in the array) should be used as imageSrc.
  assert.strictEqual(searchResult.results[0].imageSrc, 'https://tile.loc.gov/2018666890/full.jpg');

  const resolved = await loc.resolve({ providerId: '2018666890' }, env);
  assert.strictEqual(resolved.allowsCommercialUse, true);
  assert.strictEqual(resolved.needsReview, false);
}

async function testLocAmbiguousRightsRoutesToNeedsProvenance() {
  const env = {
    fetch: async url => {
      if (String(url).includes('/item/2018666891/')) {
        return { ok: true, json: async () => ({ item: locRow('2018666891', 'Rights status not evaluated.') }) };
      }
      return { ok: false, json: async () => ({}) };
    }
  };

  const resolved = await loc.resolve({ providerId: '2018666891' }, env);
  assert.strictEqual(resolved.needsReview, true, 'unclear rights text should never be treated as clear');
  assert.strictEqual(resolved.allowsCommercialUse, undefined);
}

async function testLocIsDisabledPendingWorkersUnblock() {
  assert.strictEqual(loc.isEnabled(), false, 'flip this on once loc.gov stops blocking Workers traffic — see imageProviders/loc.js');

  const env = { DB: new FakeD1() };
  const providers = await handleRequest(new Request('https://ledger.test/image-providers'), env);
  const providersBody = await providers.json();
  assert(!providersBody.providers.some(p => p.id === 'loc'), 'loc should not be advertised as available while disabled');

  const search = await handleRequest(new Request('https://ledger.test/image-providers/search?q=lighthouse&providers=loc'), env);
  const searchBody = await search.json();
  assert.deepStrictEqual(searchBody.results, [], 'search should silently skip loc, not attempt it');

  const capture = await handleRequest(jsonRequest('/captures/provider-image', { provider: 'loc', providerId: '2018666890' }), env);
  assert.strictEqual(capture.status, 400, 'capture should reject loc as unsupported while disabled');
}

async function testCreateReviewImageNeedUpsertsDraft() {
  const env = { DB: new FakeD1() };
  const payload = {
    contentDraft: {
      id: 'draft-1',
      draftPath: 'part-09.md',
      title: 'Old Title',
      headingAnchor: 'old'
    },
    imageNeed: {
      id: 'need-1',
      contentDraftId: 'draft-1',
      reason: 'needs map',
      neededAssetKind: 'map'
    }
  };

  let response = await handleRequest(jsonRequest('/review-image-needs', payload), env);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(env.DB.one('content_draft', 'draft-1').title, 'Old Title');

  response = await handleRequest(jsonRequest('/review-image-needs', {
    contentDraft: { ...payload.contentDraft, title: 'New Title' },
    imageNeed: { ...payload.imageNeed, id: 'need-2' }
  }), env);
  assert.strictEqual(response.status, 201);
  assert.strictEqual(env.DB.one('content_draft', 'draft-1').title, 'New Title');
  assert.strictEqual(env.DB.one('image_need', 'need-2').reason, 'needs map');
}

async function testCreatePlacementWithSaga() {
  const env = { DB: new FakeD1() };
  env.DB.insert('asset', { id: 'asset-1', status: 'staged' });

  const response = await handleRequest(jsonRequest('/placements', {
    contentDraft: {
      id: 'draft-1',
      draftPath: 'part-09.md',
      title: 'Water Part IX'
    },
    placement: {
      id: 'placement-1',
      assetId: 'asset-1',
      contentDraftId: 'draft-1',
      target: 'substack',
      figureNumber: '3',
      snippetFormat: 'html-figure'
    },
    saga: {
      id: 'saga-1',
      imageNeedId: 'need-1'
    }
  }), env);
  const body = await response.json();

  assert.strictEqual(response.status, 201);
  assert.strictEqual(body.placement.asset_id, 'asset-1');
  assert.strictEqual(body.placement.content_draft_id, 'draft-1');
  assert.strictEqual(body.saga.asset_id, 'asset-1');
  assert.strictEqual(body.saga.asset_placement_id, 'placement-1');
  assert.strictEqual(env.DB.one('content_draft', 'draft-1').title, 'Water Part IX');
  assert.strictEqual(env.DB.one('asset_placement', 'placement-1').target, 'substack');
  assert.strictEqual(env.DB.one('asset_saga', 'saga-1').image_need_id, 'need-1');
}

async function testListRoutes() {
  const env = { DB: new FakeD1() };
  env.DB.insert('asset', { id: 'asset-1', status: 'staged', created_at: '2026-01-01T00:00:00.000Z' });
  env.DB.insert('asset', { id: 'asset-2', status: 'candidate', created_at: '2026-01-02T00:00:00.000Z' });
  env.DB.insert('asset_placement', { id: 'placement-1', asset_id: 'asset-1', content_draft_id: 'draft-1', target: 'substack', status: 'planned', created_at: '2026-01-01T00:00:00.000Z' });
  env.DB.insert('asset_saga', { id: 'saga-1', asset_id: 'asset-1', asset_placement_id: 'placement-1', status: 'running', current_step: 1, resolution: 'auto-retry' });
  env.DB.insert('image_need', { id: 'need-1', content_draft_id: 'draft-1', status: 'open', created_at: '2026-01-01T00:00:00.000Z' });
  env.DB.insert('image_need', { id: 'need-2', content_draft_id: 'draft-2', status: 'open', created_at: '2026-01-02T00:00:00.000Z' });

  env.DB.insert('content_draft', { id: 'draft-1', draft_path: 'water-series/part-09/post.md', title: 'Water Part IX' });

  const assets = await (await handleRequest(new Request('https://ledger.test/assets/staged'), env)).json();
  const allAssets = await (await handleRequest(new Request('https://ledger.test/assets'), env)).json();
  const needs = await (await handleRequest(new Request('https://ledger.test/image-needs/open?contentDraftId=draft-1'), env)).json();
  const placements = await (await handleRequest(new Request('https://ledger.test/placements/planned?contentDraftId=draft-1'), env)).json();

  assert.deepStrictEqual(assets.assets.map(row => row.id), ['asset-1']);
  assert.deepStrictEqual(allAssets.assets.map(row => row.id), ['asset-1', 'asset-2']);
  assert.strictEqual(allAssets.assets[0].placement_target, 'substack');
  assert.strictEqual(allAssets.assets[0].draft_title, 'Water Part IX');
  assert.strictEqual(allAssets.assets[1].placement_target, undefined);
  assert.deepStrictEqual(needs.imageNeeds.map(row => row.id), ['need-1']);
  assert.deepStrictEqual(placements.placements.map(row => row.placement_id), ['placement-1']);
  assert.strictEqual(placements.placements[0].saga_id, 'saga-1');
}

async function testPlacementLifecycleRoutes() {
  const env = { DB: new FakeD1() };
  env.DB.insert('asset', { id: 'asset-1', status: 'staged' });
  env.DB.insert('asset_placement', { id: 'placement-1', asset_id: 'asset-1', status: 'planned' });
  env.DB.insert('asset_saga', {
    id: 'saga-1',
    asset_id: 'asset-1',
    asset_placement_id: 'placement-1',
    status: 'running',
    current_step: 1,
    resolution: 'auto-retry',
    retry_count: 0
  });

  let response = await handleRequest(jsonRequest('/sagas/saga-1/step', {
    currentStep: 2,
    status: 'running',
    resolution: 'auto-retry',
    compensation: 'retry download'
  }), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset_saga', 'saga-1').current_step, 2);
  assert.strictEqual(env.DB.one('asset_saga', 'saga-1').compensation, 'retry download');

  response = await handleRequest(jsonRequest('/assets/asset-1/publishing', {}), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset', 'asset-1').status, 'publishing');

  response = await handleRequest(jsonRequest('/placements/placement-1/publishing', {}), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset_placement', 'placement-1').status, 'publishing');

  response = await handleRequest(jsonRequest('/assets/asset-1/publication', {
    assetPath: 'water-series/part-09/river-map',
    rawAssetUrl: 'https://raw.example.com/river-map.jpg'
  }), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset', 'asset-1').asset_path, 'water-series/part-09/river-map');

  response = await handleRequest(jsonRequest('/assets/asset-1/discarded', {}), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset', 'asset-1').status, 'discarded');

  response = await handleRequest(jsonRequest('/placements/placement-1/snippet', {
    snippet: '<figure></figure>',
    snippetFormat: 'html-figure'
  }), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset_placement', 'placement-1').snippet_format, 'html-figure');

  response = await handleRequest(jsonRequest('/placements/placement-1/placed', {
    assetId: 'asset-1',
    publishedUrl: 'https://raw.example.com/river-map.jpg'
  }), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset_placement', 'placement-1').status, 'placed');
  assert.strictEqual(env.DB.one('asset', 'asset-1').status, 'published');

  response = await handleRequest(jsonRequest('/sagas/saga-1/failed', {
    error: 'download failed',
    resolution: 'manual-review'
  }), env);
  assert.strictEqual(response.status, 200);
  assert.strictEqual(env.DB.one('asset_saga', 'saga-1').status, 'failed');
  assert.strictEqual(env.DB.one('asset_saga', 'saga-1').last_error, 'download failed');
  assert.strictEqual(env.DB.one('asset_saga', 'saga-1').retry_count, 1);
}

async function testAuthAndErrors() {
  let response = await handleRequest(jsonRequest('/assets', { asset: { id: 'asset-1' } }, 'wrong'), {
    DB: new FakeD1(),
    LEDGER_API_TOKEN: 'secret'
  });
  assert.strictEqual(response.status, 401);

  response = await handleRequest(new Request('https://ledger.test/assets', {
    method: 'POST',
    body: '{not json',
    headers: { 'Content-Type': 'application/json' }
  }), { DB: new FakeD1() });
  assert.strictEqual(response.status, 400);

  response = await handleRequest(new Request('https://ledger.test/nope'), { DB: new FakeD1() });
  assert.strictEqual(response.status, 404);
}

// #12: no token configured must not mean "open".
async function testAuthFailsClosedWithoutToken() {
  const asset = { asset: { id: 'asset-closed' } };
  let response = await realHandleRequest(jsonRequest('/assets', asset), { DB: new FakeD1() });
  assert.strictEqual(response.status, 401, 'unset token, no opt-out: rejected');

  response = await realHandleRequest(new Request('https://ledger.test/assets'), { DB: new FakeD1(), LEDGER_API_TOKEN: '' });
  assert.strictEqual(response.status, 401, 'empty token: rejected (GET too)');

  response = await realHandleRequest(jsonRequest('/assets', asset), { DB: new FakeD1(), LEDGER_ALLOW_UNAUTHENTICATED: 'yes' });
  assert.strictEqual(response.status, 401, 'opt-out must be exactly "true"');

  response = await realHandleRequest(jsonRequest('/assets', asset, 'secret'), { DB: new FakeD1(), LEDGER_API_TOKEN: 'secret' });
  assert.notStrictEqual(response.status, 401, 'correct token still accepted');

  response = await realHandleRequest(jsonRequest('/assets', asset, 'wrong'), {
    DB: new FakeD1(), LEDGER_API_TOKEN: 'secret', LEDGER_ALLOW_UNAUTHENTICATED: 'true'
  });
  assert.strictEqual(response.status, 401, 'opt-out never overrides a configured token');
}

function unsplashPhoto(id) {
  return {
    id,
    width: 3456,
    height: 5184,
    alt_description: 'Misty wetland at dawn',
    links: {
      html: `https://unsplash.com/photos/${id}`,
      download_location: `https://api.unsplash.com/photos/${id}/download`
    },
    user: {
      name: 'Unsplash Photographer',
      links: {
        html: 'https://unsplash.com/@unsplash-photographer'
      }
    },
    urls: {
      thumb: `https://images.unsplash.com/photos/${id}/thumb.jpeg`,
      small: `https://images.unsplash.com/photos/${id}/small.jpeg`,
      regular: `https://images.unsplash.com/photos/${id}/regular.jpeg`,
      full: `https://images.unsplash.com/photos/${id}/full.jpeg`,
      raw: `https://images.unsplash.com/photos/${id}/raw.jpeg`
    }
  };
}

function pixabayPhoto(id) {
  return {
    id,
    pageURL: `https://pixabay.com/photos/wheat-field-${id}/`,
    tags: 'wheat, field, agriculture',
    previewURL: `https://pixabay.com/get/preview-${id}.jpg`,
    webformatURL: `https://pixabay.com/get/webformat-${id}.jpg`,
    largeImageURL: `https://pixabay.com/get/large-${id}.jpg`,
    imageWidth: 4000,
    imageHeight: 3000,
    user: 'PixabayContributor',
    user_id: 5555
  };
}

function locRow(id, rightsText) {
  return {
    id: `https://www.loc.gov/item/${id}/`,
    title: 'Lighthouse, coastal view',
    contributor: ['Doe, Jane, photographer'],
    image_url: [
      `https://tile.loc.gov/${id}/thumb.jpg`,
      `https://tile.loc.gov/${id}/medium.jpg`,
      `https://tile.loc.gov/${id}/full.jpg`
    ],
    rights: rightsText,
    access_restricted: false
  };
}

function smithsonianRow(id) {
  return {
    id,
    title: 'Meteorite fragment',
    unitCode: 'NMNH',
    content: {
      descriptiveNonRepeating: {
        record_link: `http://n2t.net/ark:/65665/${id}`,
        guid: `http://n2t.net/ark:/65665/${id}`,
        unit_code: 'Smithsonian National Museum of Natural History',
        online_media: {
          mediaCount: 1,
          media: [{
            type: 'Images',
            content: `https://ids.si.edu/ids/deliveryService?id=${id}`,
            thumbnail: `https://ids.si.edu/ids/deliveryService?id=${id}&max=150`,
            usage: { access: 'CC0' }
          }]
        }
      },
      freetext: {
        name: [{ label: 'Photographer', content: 'Jane Curator' }]
      }
    }
  };
}

async function captured(path, body, env = {}) {
  const db = new FakeD1();
  const response = await handleRequest(jsonRequest(path, body), { LEDGER_ALLOW_UNAUTHENTICATED: 'true', ...env, DB: db });
  const { asset } = await response.json();
  assert.strictEqual(response.status, 201);
  return db.one('asset', asset.id);
}

async function testLicenseComesFromTheSiteNotAMention() {
  const free = 'CC0 Equivalent (No Attribution)';
  const check = 'MANUAL CHECK REQUIRED';
  const cases = [
    ['https://unsplash.com/photos/river-abc123', free],
    ['https://www.pexels.com/photo/river-1/', free],
    ['https://images.unsplash.com/photo-1', free],
    ['https://PIXABAY.com/photos/river-1/', free],
    ['https://www.google.com/search?q=site:unsplash.com', check],
    ['https://example.org/?from=https://unsplash.com/photos/abc', check],
    ['https://example.org/unsplash.com/river.jpg', check],
    ['https://example.org/#pexels.com', check],
    ['https://unsplash.com.example.org/photos/abc', check],
    ['https://notunsplash.com/photos/abc', check],
    ['https://unsplash.com@example.org/photos/abc', check],
    ['not an address, unsplash.com', check]
  ];
  for (const [sourceUrl, license] of cases) {
    const row = await captured('/captures/image', { sourceUrl });
    assert.strictEqual(row.license, license, sourceUrl);
    assert(row.attribution.endsWith(`License: ${license}.`), row.attribution);
  }
}

async function testLicenseOfCallerAndProvider() {
  const real = 'CC BY-SA 4.0';
  const check = 'MANUAL CHECK REQUIRED';
  // [the caller sends, the provider says, saved]; the provider writes '' as Unknown.
  const cases = [
    [undefined, real, real],
    [check, real, real],
    ['UNKNOWN', real, real],
    [' manual check required ', real, real],
    ['Bought from the photographer', real, 'Bought from the photographer'],
    ['Bought from the photographer', '', 'Bought from the photographer'],
    [check, '', check],
    [undefined, '', 'Unknown']
  ];
  for (const [license, says, saved] of cases) {
    const env = {
      fetch: async () => ({ ok: true, json: async () => ({ query: { pages: { 555: wikimediaPage(555, says) } } }) })
    };
    const note = JSON.stringify([license, says]);
    const page = { sourceUrl: 'https://commons.wikimedia.org/wiki/File:Lighthouse_at_dusk.jpg', license };
    assert.strictEqual((await captured('/captures/image', page, env)).license, saved, `page ${note}`);
    const result = { provider: 'wikimedia', providerId: '555', license };
    assert.strictEqual((await captured('/captures/provider-image', result, env)).license, saved, `provider ${note}`);
  }

  // No provider answers: what the caller sends stays, also on a stock site.
  const unsplash = 'https://unsplash.com/photos/river-abc123';
  assert.strictEqual((await captured('/captures/image', { sourceUrl: unsplash, license: check })).license, check);
  assert.strictEqual((await captured('/captures/image', { sourceUrl: unsplash, license: 'OAT' })).license, 'OAT');
}

function wikimediaPage(pageid, licenseShortName) {
  return {
    pageid,
    ns: 6,
    title: 'File:Lighthouse at dusk.jpg',
    imageinfo: [{
      url: `https://upload.wikimedia.org/commons/lighthouse-${pageid}.jpg`,
      thumburl: `https://upload.wikimedia.org/commons/thumb/lighthouse-${pageid}-800px.jpg`,
      descriptionurl: `https://commons.wikimedia.org/wiki/File:Lighthouse_at_dusk_${pageid}.jpg`,
      width: 4000,
      height: 3000,
      extmetadata: {
        LicenseShortName: { value: licenseShortName, source: 'commons-desc-page' },
        LicenseUrl: { value: 'https://creativecommons.org/licenses/by-sa/4.0', source: 'commons-desc-page' },
        Artist: { value: '<a href="//commons.wikimedia.org/wiki/User:JaneDoe">Jane Doe</a>', source: 'commons-desc-page' },
        Credit: { value: 'Own work', source: 'commons-desc-page' },
        AttributionRequired: { value: 'true', source: 'commons-desc-page' }
      }
    }]
  };
}

function openversePhoto(id, licenseCode) {
  const licenseNames = {
    by: 'CC BY',
    'by-sa': 'CC BY-SA',
    'by-nc': 'CC BY-NC',
    'by-nd': 'CC BY-ND'
  };
  return {
    id,
    title: 'Wetland at dusk',
    creator: 'Jane Photographer',
    creator_url: 'https://flickr.com/people/janephotographer',
    source: 'flickr',
    provider: 'flickr',
    foreign_landing_url: 'https://flickr.com/photos/janephotographer/123456',
    url: `https://live.staticflickr.com/${id}/full.jpg`,
    thumbnail: `https://live.staticflickr.com/${id}/thumb.jpg`,
    license: licenseCode,
    license_version: '2.0',
    license_url: `https://creativecommons.org/licenses/${licenseCode}/2.0/`,
    attribution: `Photo by Jane Photographer, via Openverse (${licenseNames[licenseCode] || licenseCode}).`,
    width: 4000,
    height: 3000
  };
}

function jsonRequest(path, body, token) {
  return new Request(`https://ledger.test${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: JSON.stringify(body)
  });
}

function pexelsPhoto(id) {
  return {
    id,
    width: 1200,
    height: 800,
    url: `https://www.pexels.com/photo/misty-wetland-${id}/`,
    photographer: 'Pexels Photographer',
    alt: 'Misty wetland at dawn',
    src: {
      small: `https://images.pexels.com/photos/${id}/small.jpeg`,
      medium: `https://images.pexels.com/photos/${id}/medium.jpeg`,
      large: `https://images.pexels.com/photos/${id}/large.jpeg`,
      large2x: `https://images.pexels.com/photos/${id}/large2x.jpeg`,
      original: `https://images.pexels.com/photos/${id}/original.jpeg`
    }
  };
}

(async () => {
  await testCreateAsset();
  await testCaptureImage();
  await testCaptureImageResolvesBareUnsplashId();
  await testLicenseComesFromTheSiteNotAMention();
  await testLicenseOfCallerAndProvider();
  await testPexelsProviderRoutes();
  await testPexelsProviderSearchFailureIsControlled();
  await testUnsplashProviderRoutes();
  await testUnsplashProviderSearchFailureIsControlled();
  await testCaptureProviderImageRejectsDisabledProvider();
  await testPixabayProviderRoutes();
  await testOpenverseSearchFiltersOutNcAndNdLicenses();
  await testOpenverseProviderRoutesAndUpstreamProvenance();
  await testWikimediaSearchAndCaptureExtractsExtmetadata();
  await testWikimediaUnknownLicenseNeedsProvenanceReview();
  await testSmithsonianProviderRoutesAreAlwaysCc0();
  await testLocConfidentPublicDomainGetsFlagsAssigned();
  await testLocAmbiguousRightsRoutesToNeedsProvenance();
  await testLocIsDisabledPendingWorkersUnblock();
  await testRecordAssetUseSucceedsForUnsplash();
  await testRecordAssetUseHasNoProvenanceForPlainAsset();
  await testRecordAssetUseFailsLoudlyOnProviderError();
  await testRecordAssetUseRejectsUnknownAsset();
  await testCreateReviewImageNeedUpsertsDraft();
  await testCreatePlacementWithSaga();
  await testListRoutes();
  await testPlacementLifecycleRoutes();
  await testAuthAndErrors();
  await testAuthFailsClosedWithoutToken();
  console.log('ledgerApiWorker tests passed');
})().catch(error => {
  console.error(error);
  process.exit(1);
});

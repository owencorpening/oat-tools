'use strict';

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // Some apps add a slash to the end of a link. No slug ends with one.
    const path = url.pathname.replace(/\/+$/, '');

    if (path === '/ig') return renderLandingPage(env);

    if (path === '/admin/create' && request.method === 'POST') {
      return handleCreate(request, env);
    }

    if (path === '/admin/export' && request.method === 'GET') {
      return handleExport(request, env);
    }

    // Anything else is treated as a slug redirect: /xyz123
    const slug = path.replace(/^\//, '');
    if (!slug) return json({ error: 'No slug given' }, 400);

    return handleRedirect(slug, request, env);
  },
};

// ── Redirect + click logging ──────────────────────────────────────────────

async function handleRedirect(slug, request, env) {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return json({ error: 'Method not allowed' }, 405);
  }

  let link;
  try {
    link = await env.DB.prepare(
      'SELECT destination_url FROM links WHERE slug = ?'
    ).bind(slug).first();
  } catch (e) {
    console.error(`Link lookup failed for "${slug}": ${e.message}`);
    return message('This link can\'t be opened right now. Please try again in a minute.', 503);
  }

  if (!link) return json({ error: 'Unknown slug' }, 404);

  const destination = webAddress(link.destination_url);
  if (!destination) {
    console.error(`Link "${slug}" doesn't point to a web address`);
    return message('This link is broken: it doesn\'t point to a web page.', 500);
  }

  // A HEAD only asks where the link goes, so it isn't a click.
  if (request.method === 'GET') {
    try {
      await logClick(slug, request, env);
    } catch (e) {
      // Losing a count is better than losing the reader.
      console.error(`Click not stored for "${slug}": ${e.message}`);
    }
  }

  return Response.redirect(destination, 302);
}

async function logClick(slug, request, env) {
  const url = new URL(request.url);
  await env.DB.prepare(
    `INSERT INTO clicks (slug, timestamp, referrer, utm_source, utm_medium, utm_campaign)
     VALUES (?, ?, ?, ?, ?, ?)`
  ).bind(
    slug,
    new Date().toISOString(),
    request.headers.get('referer') || null,
    url.searchParams.get('utm_source') || null,
    url.searchParams.get('utm_medium') || null,
    url.searchParams.get('utm_campaign') || null
  ).run();
}

// ── Admin: create a link ────────────────────────────────────────────────────

async function handleCreate(request, env) {
  if (!isAuthorized(request, env)) return json({ error: 'Unauthorized' }, 401);

  let body;
  try {
    body = await request.json();
  } catch (e) {
    return json({ error: 'Invalid JSON body' }, 400);
  }

  const { slug, destination_url, campaign_label } = body || {};
  if (!slug || !destination_url || !campaign_label) {
    return json({ error: 'slug, destination_url, and campaign_label are all required' }, 400);
  }
  if ([slug, destination_url, campaign_label].some(v => typeof v !== 'string')) {
    return json({ error: 'slug, destination_url, and campaign_label must be text' }, 400);
  }
  if (!webAddress(destination_url)) {
    return json({ error: 'destination_url must be a full http or https address' }, 400);
  }
  if (slug.toLowerCase() === 'ig') {
    return json({ error: 'slug "ig" is taken by the Instagram landing page' }, 400);
  }
  if (!/^[a-z0-9-]+$/i.test(slug)) {
    return json({ error: 'slug must be alphanumeric + hyphens only' }, 400);
  }

  try {
    const existing = await env.DB.prepare('SELECT slug FROM links WHERE slug = ?').bind(slug).first();
    if (existing) return json({ error: `Slug "${slug}" already exists` }, 409);

    await env.DB.prepare(
      'INSERT INTO links (slug, destination_url, campaign_label, created_at) VALUES (?, ?, ?, ?)'
    ).bind(slug, destination_url, campaign_label, new Date().toISOString()).run();
  } catch (e) {
    return databaseFailed(e);
  }

  return json({
    slug,
    tracked_url: `${new URL(request.url).origin}/${slug}`,
    destination_url,
    campaign_label,
  });
}

// ── Admin: export click log (for future stats-scraper integration) ─────────

async function handleExport(request, env) {
  if (!isAuthorized(request, env)) return json({ error: 'Unauthorized' }, 401);

  try {
    const { results } = await env.DB.prepare(
      `SELECT c.slug, l.campaign_label, l.destination_url, c.timestamp, c.referrer,
              c.utm_source, c.utm_medium, c.utm_campaign
       FROM clicks c JOIN links l ON c.slug = l.slug
       ORDER BY c.timestamp DESC`
    ).all();
    return json({ clicks: results });
  } catch (e) {
    return databaseFailed(e);
  }
}

// ── Instagram bio landing page ──────────────────────────────────────────────

async function renderLandingPage(env) {
  let results;
  try {
    ({ results } = await env.DB.prepare(
      `SELECT slug, campaign_label FROM links WHERE campaign_label LIKE 'ig-%' ORDER BY created_at DESC LIMIT 3`
    ).all());
  } catch (e) {
    console.error(`Landing page failed: ${e.message}`);
    return message('This page can\'t be shown right now. Please try again in a minute.', 503);
  }

  if (results.length === 0) {
    return new Response('<!DOCTYPE html><html><body><p>No active campaigns.</p></body></html>', {
      headers: { 'Content-Type': 'text/html' },
    });
  }

  const items = results.map(
    r => `<a class="link" href="/${r.slug}">${escapeHtml(r.campaign_label)}</a>`
  ).join('\n');

  const html = `<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  body{font-family:Arial,sans-serif;background:#0a1e26;color:#fff;display:flex;flex-direction:column;
    align-items:center;padding:40px 20px;gap:16px;}
  .link{display:block;width:100%;max-width:400px;padding:16px;background:#005f73;color:#fff;
    text-decoration:none;text-align:center;border-radius:8px;font-weight:bold;}
  .link:hover{background:#0a7d94;}
</style></head>
<body>
${items}
</body></html>`;

  return new Response(html, { headers: { 'Content-Type': 'text/html' } });
}

// ── Helpers ──────────────────────────────────────────────────────────────

// With no secret set, the comparison would be with "Bearer undefined".
function isAuthorized(request, env) {
  if (!env.ADMIN_TOKEN) return false;
  const auth = request.headers.get('Authorization') || '';
  return auth === `Bearer ${env.ADMIN_TOKEN}`;
}

// The address in full, or null if it isn't an http or https one.
function webAddress(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null;
  } catch {
    return null;
  }
}

// A short page for a reader who can't be sent on. `text` is never a visitor's.
function message(text, status) {
  return new Response(
    `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Link problem</title></head><body><p>${escapeHtml(text)}</p></body></html>`,
    { status, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' } }
  );
}

function databaseFailed(e) {
  console.error(`Database failed: ${e.message}`);
  return json({ error: 'The database failed. Try again in a minute.' }, 503);
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

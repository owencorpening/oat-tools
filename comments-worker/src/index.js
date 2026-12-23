// OAT comments Worker: comments on the site's article pages, held for Owen's approval.
//
// A visitor posts a name, an optional email and a comment from an article page. The post must carry a Turnstile
// answer, which is checked here with Cloudflare. Each visitor (one IP address) can post POSTS_PER_HOUR comments an
// hour and POSTS_PER_DAY a day. Every comment is saved as pending; only approved comments are ever returned publicly,
// and only their name, text and time. The email is for Owen alone. The IP address is never stored: only a salted
// SHA-256 of it (IP_SALT), for the limits. All comment text is plain text: the page and the admin page show it with
// textContent, never as HTML, so tags and links stay as typed. There are no console calls, so nothing is logged.
//
// Routes:
//   GET  /comments?slug=...           approved comments for one article, oldest first (CORS: ALLOWED_ORIGINS)
//   POST /comments                    {slug, name, email?, body, token} -> saved as pending (CORS: ALLOWED_ORIGINS)
//   GET  /admin                       the moderation page (no data in it; it asks for the token)
//   GET  /admin/pending               Authorization: Bearer <ADMIN_TOKEN>  pending comments, with emails
//   POST /admin/{id}/approve|reject   Authorization: Bearer <ADMIN_TOKEN>
//   GET  /health                      {"ok": true}
//
// Secrets: TURNSTILE_SECRET, ADMIN_TOKEN, IP_SALT, NTFY_TOPIC (optional). Binding: DB (D1, migrations/).
//
// Each comment saved as pending sends Owen a phone push through ntfy.sh (topic NTFY_TOPIC): a fixed text, never the
// name, email, comment or article. With no topic set there is no push; a failed push never fails the post.

export const LIMITS = { name: 60, email: 254, body: 2000, slug: 200 };
const SLUG = /^[a-z0-9][a-z0-9-]*(\/[a-z0-9][a-z0-9-]*){0,5}$/;
const EMAIL = /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/;
const SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify";

const num = (v, d) => (v === undefined || v === "" || Number.isNaN(Number(v)) ? d : Number(v));

export function settings(env) {
  return {
    origins: String(env.ALLOWED_ORIGINS || "https://owensappliedthinking.com").split(",").map((s) => s.trim()).filter(Boolean),
    hostname: env.TURNSTILE_HOSTNAME || "owensappliedthinking.com",
    perHour: num(env.POSTS_PER_HOUR, 5),
    perDay: num(env.POSTS_PER_DAY, 20),
  };
}

async function sha256(s) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

// Same-length comparison of two hashes, so the time taken says nothing about the token.
async function tokenOk(got, want) {
  if (!want || !got) return false;
  const [a, b] = [await sha256(got), await sha256(want)];
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

const bearer = (request) => (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");

function reply(body, status, headers = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff", ...headers },
  });
}

function corsFor(origin, cfg) {
  if (!origin || !cfg.origins.includes(origin)) return null;
  return { "access-control-allow-origin": origin, "access-control-allow-methods": "GET, POST, OPTIONS", "access-control-allow-headers": "content-type", "access-control-max-age": "86400", vary: "Origin" };
}

// Plain text in, plain text out: trims, turns \r\n into \n, drops control characters other than newlines and tabs,
// and squeezes runs of blank lines. Nothing here makes it safe as HTML: it's never used as HTML.
export function clean(s, { multiline = false } = {}) {
  if (typeof s !== "string") return "";
  let t = s.replace(/\r\n?/g, "\n").normalize("NFC");
  t = multiline ? t.replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, "") : t.replace(/[\u0000-\u001f\u007f]/g, " ");
  if (multiline) t = t.replace(/\n{3,}/g, "\n\n");
  return t.trim();
}

// The fields of a post, or {error} naming the first problem.
export function validate(input) {
  if (!input || typeof input !== "object") return { error: "bad_request" };
  const slug = typeof input.slug === "string" ? input.slug.trim().replace(/^\/+|\/+$/g, "") : "";
  if (!slug || slug.length > LIMITS.slug || !SLUG.test(slug)) return { error: "bad_slug" };
  const name = clean(input.name);
  if (!name) return { error: "name_missing" };
  if ([...name].length > LIMITS.name) return { error: "name_too_long", max: LIMITS.name };
  const email = clean(input.email || "");
  if (email && (email.length > LIMITS.email || !EMAIL.test(email))) return { error: "bad_email" };
  const body = clean(input.body, { multiline: true });
  if (!body) return { error: "body_missing" };
  if ([...body].length > LIMITS.body) return { error: "body_too_long", max: LIMITS.body };
  const token = typeof input.token === "string" ? input.token : "";
  if (!token || token.length > 4096) return { error: "turnstile_missing" };
  return { slug, name, email: email || null, body, token };
}

// Cloudflare's server-side Turnstile check. True only for a fresh, successful answer from our own site.
export async function turnstileOk(token, ip, env, cfg, fetchImpl = fetch) {
  if (!env.TURNSTILE_SECRET) return false;
  const form = new FormData();
  form.append("secret", env.TURNSTILE_SECRET);
  form.append("response", token);
  if (ip) form.append("remoteip", ip);
  try {
    const r = await fetchImpl(SITEVERIFY, { method: "POST", body: form });
    if (!r.ok) return false;
    const out = await r.json();
    return out.success === true && (!out.hostname || out.hostname === cfg.hostname);
  } catch {
    return false;
  }
}

// The push: always this, whatever was posted. Anyone who knows the topic can read it, so it names nothing.
export const PUSH = { title: "OAT comments", body: "1 new comment on your site" };

function notifyPending(env, deps) {
  const topic = String(env.NTFY_TOPIC || "").trim();
  if (!topic) return;
  const send = deps.fetch || fetch;
  const push = Promise.resolve()
    .then(() => send("https://ntfy.sh/" + topic, { method: "POST", headers: { Title: PUSH.title }, body: PUSH.body }))
    .catch(() => {});   // a lost push is only a lost push
  if (deps.ctx && typeof deps.ctx.waitUntil === "function") deps.ctx.waitUntil(push);
}

const iso = (d) => d.toISOString().replace(/\.\d{3}Z$/, "Z");

async function listApproved(env, slug) {
  const { results } = await env.DB.prepare(
    "SELECT name, body, created_at FROM comments WHERE slug = ?1 AND status = 'approved' ORDER BY created_at, id"
  ).bind(slug).all();
  return results.map((r) => ({ name: r.name, body: r.body, created_at: r.created_at }));
}

async function postsSince(env, ipHash, since) {
  const row = await env.DB.prepare("SELECT COUNT(*) AS n FROM comments WHERE ip_hash = ?1 AND created_at >= ?2").bind(ipHash, since).first();
  return Number(row?.n || 0);
}

async function handlePost(request, env, cfg, cors, now, deps) {
  if (Number(request.headers.get("content-length") || 0) > 20000) return reply({ error: "too_long" }, 413, cors);
  const raw = await request.text();
  if (raw.length > 20000) return reply({ error: "too_long" }, 413, cors);
  let input;
  try { input = JSON.parse(raw); } catch { return reply({ error: "bad_request" }, 400, cors); }
  const v = validate(input);
  if (v.error) return reply(v, 400, cors);

  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  const ipHash = await sha256(`${env.IP_SALT || ""}|${ip}`);
  const hour = await postsSince(env, ipHash, iso(new Date(now.getTime() - 3600e3)));
  if (hour >= cfg.perHour) return reply({ error: "limit_hour" }, 429, cors);
  const day = await postsSince(env, ipHash, iso(new Date(now.getTime() - 86400e3)));
  if (day >= cfg.perDay) return reply({ error: "limit_day" }, 429, cors);

  if (!(await turnstileOk(v.token, ip === "unknown" ? null : ip, env, cfg, deps.fetch))) return reply({ error: "turnstile_failed" }, 403, cors);

  await env.DB.prepare(
    "INSERT INTO comments (slug, name, email, body, created_at, status, ip_hash) VALUES (?1, ?2, ?3, ?4, ?5, 'pending', ?6)"
  ).bind(v.slug, v.name, v.email, v.body, iso(now), ipHash).run();
  notifyPending(env, deps);
  return reply({ ok: true, status: "pending" }, 201, cors);
}

// ---------- admin ----------

async function handleAdmin(request, env, url) {
  const path = url.pathname;
  if (path === "/admin" && request.method === "GET") return adminPage();
  if (!(await tokenOk(bearer(request).trim(), String(env.ADMIN_TOKEN || "").trim()))) return reply({ error: "not_found" }, 404);
  if (path === "/admin/pending" && request.method === "GET") {
    const { results } = await env.DB.prepare(
      "SELECT id, slug, name, email, body, created_at FROM comments WHERE status = 'pending' ORDER BY created_at, id"
    ).all();
    const counts = await env.DB.prepare("SELECT status, COUNT(*) AS n FROM comments GROUP BY status").all();
    return reply({ pending: results, counts: Object.fromEntries(counts.results.map((r) => [r.status, Number(r.n)])) }, 200);
  }
  const m = /^\/admin\/(\d+)\/(approve|reject)$/.exec(path);
  if (m && request.method === "POST") {
    const status = m[2] === "approve" ? "approved" : "rejected";
    const r = await env.DB.prepare("UPDATE comments SET status = ?1 WHERE id = ?2").bind(status, Number(m[1])).run();
    if (!r.meta?.changes) return reply({ error: "no_such_comment" }, 404);
    return reply({ ok: true, id: Number(m[1]), status }, 200);
  }
  return reply({ error: "not_found" }, 404);
}

// The moderation page. It holds no data: its script asks for the token (or takes it from the address's #token=
// part, which browsers never send to a server), keeps it for this tab only, and loads the pending comments with it.
// Everything a commenter wrote is put on the page with textContent.
const ADMIN_SCRIPT = `
const box=document.getElementById('list'), msg=document.getElementById('msg'), form=document.getElementById('tok');
const say=t=>{msg.textContent=t||'';};
let token=sessionStorage.getItem('oat-comments-admin')||'';
const m=/[#&]token=([^&]+)/.exec(location.hash);
if(m){ token=decodeURIComponent(m[1]); sessionStorage.setItem('oat-comments-admin',token); history.replaceState(null,'',location.pathname); }
function el(tag,cls,text){ const e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; return e; }
async function call(path,method){
  const r=await fetch(path,{method:method||'GET',headers:{authorization:'Bearer '+token},cache:'no-store'});
  if(r.status===404){ sessionStorage.removeItem('oat-comments-admin'); token=''; form.hidden=false; throw new Error('Token not accepted.'); }
  if(!r.ok) throw new Error('HTTP '+r.status);
  return r.json();
}
async function load(){
  if(!token){ form.hidden=false; return; }
  form.hidden=true; say('Loading…');
  try{
    const d=await call('/admin/pending');
    box.textContent='';
    const c=d.counts||{};
    say((d.pending.length?d.pending.length+' waiting':'Nothing waiting')+' · '+(c.approved||0)+' approved · '+(c.rejected||0)+' rejected');
    for(const p of d.pending){
      const li=el('li');
      const head=el('div','head');
      const a=el('a',null,p.slug); a.href='https://owensappliedthinking.com/'+p.slug+'/'; a.rel='noreferrer';
      head.append(el('b',null,p.name),' · ',el('span',null,p.email||'no email'),' · ',el('span',null,new Date(p.created_at).toLocaleString()),' · ',a);
      li.append(head,el('p','body',p.body));
      const act=el('div','act');
      for(const [what,label] of [['approve','Approve'],['reject','Reject']]){
        const b=el('button',what,label);
        b.onclick=async()=>{ b.disabled=true; try{ await call('/admin/'+p.id+'/'+what,'POST'); li.remove(); load(); }catch(e){ say(e.message); b.disabled=false; } };
        act.append(b);
      }
      li.append(act); box.append(li);
    }
  }catch(e){ say(e.message); }
}
form.onsubmit=ev=>{ ev.preventDefault(); token=form.elements.t.value.trim(); sessionStorage.setItem('oat-comments-admin',token); form.reset(); load(); };
load();
`;

function adminPage() {
  const nonce = [...crypto.getRandomValues(new Uint8Array(16))].map((x) => x.toString(16).padStart(2, "0")).join("");
  const html = `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Comments waiting · OAT</title>
<style nonce="${nonce}">
body{font:15px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#1f2328}
h1{font-size:1.3rem} #msg{color:#5c636a} ul{list-style:none;padding:0}
li{border:1px solid #d8dadc;border-radius:6px;padding:.8rem 1rem;margin:.8rem 0}
.head{font-size:.85rem;color:#5c636a} .body{white-space:pre-wrap;overflow-wrap:anywhere;margin:.5rem 0}
button{font:inherit;padding:.3rem .9rem;margin-right:.5rem;border-radius:4px;border:1px solid #c9ccd0;background:#fff;cursor:pointer}
button.approve{border-color:#2d7d46;color:#2d7d46} button.reject{border-color:#b42318;color:#b42318}
@media (prefers-color-scheme:dark){body{background:#1f2328;color:#e6e6e6} li{border-color:#444} button{background:#2a2e33;color:#e6e6e6}}
</style></head><body>
<h1>Comments waiting for approval</h1>
<form id="tok" hidden><label>Admin token <input name="t" type="password" autocomplete="off" required></label> <button>Open</button></form>
<p id="msg" aria-live="polite"></p><ul id="list"></ul>
<script nonce="${nonce}">${ADMIN_SCRIPT}</script>
</body></html>`;
  return new Response(html, {
    status: 200,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "content-security-policy": `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'`,
      "referrer-policy": "no-referrer",
      "x-content-type-options": "nosniff",
    },
  });
}

// ---------- entry ----------

export async function handle(request, env, deps = {}) {
  const cfg = settings(env);
  const url = new URL(request.url);
  const now = deps.now ? deps.now() : new Date();

  if (url.pathname === "/health" && request.method === "GET") return reply({ ok: true }, 200);
  if (url.pathname === "/admin" || url.pathname.startsWith("/admin/")) return handleAdmin(request, env, url);
  if (url.pathname !== "/comments") return reply({ error: "not_found" }, 404);

  const cors = corsFor(request.headers.get("origin"), cfg);
  if (!cors) return reply({ error: "origin_not_allowed" }, 403);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
  if (request.method === "GET") {
    const slug = (url.searchParams.get("slug") || "").trim().replace(/^\/+|\/+$/g, "");
    if (!slug || slug.length > LIMITS.slug || !SLUG.test(slug)) return reply({ error: "bad_slug" }, 400, cors);
    return reply({ comments: await listApproved(env, slug) }, 200, { ...cors, "cache-control": "public, max-age=60" });
  }
  if (request.method === "POST") return handlePost(request, env, cfg, cors, now, deps);
  return reply({ error: "method_not_allowed" }, 405, cors);
}

export default { fetch: (request, env, ctx) => handle(request, env, { ctx }) };

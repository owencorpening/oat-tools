// Comments Worker tests: a real SQLite database (node:sqlite) stands in for D1, and Turnstile is stubbed, so
// nothing touches the network. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { handle, validate, clean, LIMITS, PUSH } from "../src/index.js";

const MIGRATION = readFileSync(new URL("../migrations/0001_comments.sql", import.meta.url), "utf8");

// The parts of the D1 API the Worker uses, over node:sqlite.
function fakeD1() {
  const db = new DatabaseSync(":memory:");
  db.exec(MIGRATION);
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    all: async () => ({ results: db.prepare(sql).all(...args) }),
    first: async () => db.prepare(sql).get(...args) ?? null,
    run: async () => { const r = db.prepare(sql).run(...args); return { meta: { changes: Number(r.changes) } }; },
  });
  return { prepare: (sql) => stmt(sql), raw: db };
}

const ORIGIN = "https://owensappliedthinking.com";
const SLUG = "writing/water/part-02-last-mile";
function setup(vars = {}) {
  const env = { DB: fakeD1(), TURNSTILE_SECRET: "ts-secret", ADMIN_TOKEN: "admin-s3cret", IP_SALT: "salt", ...vars };
  const verifies = [], pushes = [], waits = [];
  let pass = true, pushFails = false;
  const fetch = async (url, init) => {
    if (String(url).startsWith("https://ntfy.sh/")) {
      pushes.push({ url: String(url), method: init.method, headers: init.headers, body: init.body });
      if (pushFails) throw new TypeError("network down");
      return new Response("{}");
    }
    verifies.push({ url: String(url), secret: init.body.get("secret"), response: init.body.get("response"), ip: init.body.get("remoteip") });
    return new Response(JSON.stringify(pass ? { success: true, hostname: "owensappliedthinking.com" } : { success: false }), { headers: { "content-type": "application/json" } });
  };
  let clock = new Date("2026-12-12T15:00:00Z");
  const deps = { fetch, now: () => clock, ctx: { waitUntil: (p) => waits.push(p) } };
  return {
    env, deps, verifies, pushes, waits,
    fail: () => { pass = false; },
    failPushes: () => { pushFails = true; },
    settled: () => Promise.all(waits),
    advance: (ms) => { clock = new Date(clock.getTime() + ms); },
    call: (req) => handle(req, env, deps),
  };
}
const post = (fields, { origin = ORIGIN, ip = "203.0.113.5", raw } = {}) =>
  new Request("https://c.example/comments", {
    method: "POST",
    headers: { origin, "content-type": "application/json", "cf-connecting-ip": ip },
    body: raw ?? JSON.stringify({ slug: SLUG, name: "Dana", body: "Good piece.", token: "tok", ...fields }),
  });
const list = (slug = SLUG, origin = ORIGIN) => new Request(`https://c.example/comments?slug=${encodeURIComponent(slug)}`, { headers: { origin } });
const admin = (path, { method = "GET", token = "admin-s3cret" } = {}) =>
  new Request(`https://c.example${path}`, { method, headers: token ? { authorization: `Bearer ${token}` } : {} });

test("validation: names, bodies, emails and slugs", () => {
  assert.equal(validate({ slug: SLUG, name: " ", body: "x", token: "t" }).error, "name_missing");
  assert.equal(validate({ slug: SLUG, name: "n".repeat(61), body: "x", token: "t" }).error, "name_too_long");
  assert.equal(validate({ slug: SLUG, name: "n".repeat(60), body: "x", token: "t" }).name.length, 60);
  assert.equal(validate({ slug: SLUG, name: "n", body: "  \n ", token: "t" }).error, "body_missing");
  assert.equal(validate({ slug: SLUG, name: "n", body: "b".repeat(2001), token: "t" }).error, "body_too_long");
  assert.equal(validate({ slug: SLUG, name: "n", body: "b".repeat(2000), token: "t" }).body.length, 2000);
  assert.equal(validate({ slug: SLUG, name: "n", body: "b", email: "not-an-email", token: "t" }).error, "bad_email");
  assert.equal(validate({ slug: SLUG, name: "n", body: "b", email: "", token: "t" }).email, null);
  assert.equal(validate({ slug: "../etc/passwd", name: "n", body: "b", token: "t" }).error, "bad_slug");
  assert.equal(validate({ slug: "Writing/X", name: "n", body: "b", token: "t" }).error, "bad_slug");
  assert.equal(validate({ slug: SLUG, name: "n", body: "b" }).error, "turnstile_missing");
  assert.equal(validate({ slug: `/${SLUG}/`, name: "n", body: "b", token: "t" }).slug, SLUG);
  // Emoji count as one character each against the limits.
  assert.ok(!validate({ slug: SLUG, name: "😀".repeat(60), body: "x", token: "t" }).error);
});

test("cleaning: newlines kept, control characters dropped, blank runs squeezed", () => {
  assert.equal(clean("a\r\nb\u0000c\n\n\n\nd", { multiline: true }), "a\nbc\n\nd");
  assert.equal(clean(" Dana\tSmith\n "), "Dana Smith");
});

test("a post is saved as pending and is never shown publicly until approved", async () => {
  const t = setup();
  const r = await t.call(post({ email: "dana@example.com" }));
  assert.equal(r.status, 201);
  assert.deepEqual(await r.json(), { ok: true, status: "pending" });
  const rows = t.env.DB.raw.prepare("SELECT * FROM comments").all();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].status, "pending");
  assert.equal(rows[0].email, "dana@example.com");

  const pub = await (await t.call(list())).json();
  assert.deepEqual(pub, { comments: [] }, "pending is not public");

  // Rejected stays hidden too.
  await t.call(post({ name: "Spam", body: "buy now" }));
  const ids = t.env.DB.raw.prepare("SELECT id FROM comments ORDER BY id").all().map((x) => x.id);
  assert.equal((await t.call(admin(`/admin/${ids[0]}/approve`, { method: "POST" }))).status, 200);
  assert.equal((await t.call(admin(`/admin/${ids[1]}/reject`, { method: "POST" }))).status, 200);
  const after = await (await t.call(list())).json();
  assert.deepEqual(after.comments, [{ name: "Dana", body: "Good piece.", created_at: "2026-12-12T15:00:00Z" }]);
});

test("the public list has no email, IP hash, id or status, and only that article's comments", async () => {
  const t = setup();
  await t.call(post({ email: "dana@example.com" }));
  await t.call(post({ slug: "writing/cng/cng-manifesto", name: "Other" }));
  t.env.DB.raw.exec("UPDATE comments SET status = 'approved'");
  const r = await t.call(list());
  const text = await r.text();
  assert.ok(!/dana@example\.com|ip_hash|"id"|status|salt/.test(text), text);
  assert.deepEqual(Object.keys(JSON.parse(text).comments[0]).sort(), ["body", "created_at", "name"]);
  assert.equal(JSON.parse(text).comments.length, 1);
  assert.equal(r.headers.get("access-control-allow-origin"), ORIGIN);
});

test("approved comments come back oldest first", async () => {
  const t = setup();
  await t.call(post({ name: "First" }));
  t.advance(60e3);
  await t.call(post({ name: "Second" }));
  t.env.DB.raw.exec("UPDATE comments SET status = 'approved'");
  const { comments } = await (await t.call(list())).json();
  assert.deepEqual(comments.map((c) => c.name), ["First", "Second"]);
});

test("the raw IP is never stored, only a salted hash", async () => {
  const t = setup();
  await t.call(post({}, { ip: "198.51.100.77" }));
  const dump = JSON.stringify(t.env.DB.raw.prepare("SELECT * FROM comments").all());
  assert.ok(!dump.includes("198.51.100.77"));
  const t2 = setup({ IP_SALT: "another-salt" });
  await t2.call(post({}, { ip: "198.51.100.77" }));
  const [a] = t.env.DB.raw.prepare("SELECT ip_hash FROM comments").all();
  const [b] = t2.env.DB.raw.prepare("SELECT ip_hash FROM comments").all();
  assert.notEqual(a.ip_hash, b.ip_hash, "the salt changes the hash");
});

test("limits: 5 an hour and 20 a day per IP", async () => {
  const t = setup();
  for (let i = 0; i < 5; i++) assert.equal((await t.call(post({ name: `n${i}` }))).status, 201);
  const sixth = await t.call(post({ name: "n5" }));
  assert.equal(sixth.status, 429);
  assert.equal((await sixth.json()).error, "limit_hour");
  assert.equal((await t.call(post({ name: "other" }, { ip: "203.0.113.9" }))).status, 201, "another visitor isn't affected");
  // Spread over the day: 5 an hour until 20, then the day limit.
  for (let h = 1; h < 4; h++) {
    t.advance(3600e3 + 1000);
    for (let i = 0; i < 5; i++) assert.equal((await t.call(post({ name: `h${h}-${i}` }))).status, 201);
  }
  t.advance(3600e3 + 1000);
  const r = await t.call(post({ name: "21st" }));
  assert.equal(r.status, 429);
  assert.equal((await r.json()).error, "limit_day");
  t.advance(24 * 3600e3);
  assert.equal((await t.call(post({ name: "next day" }))).status, 201);
});

test("Turnstile: checked server-side with the secret and the visitor's IP; a failed answer saves nothing", async () => {
  const t = setup();
  await t.call(post({ token: "tok-1" }, { ip: "203.0.113.5" }));
  assert.deepEqual(t.verifies[0], { url: "https://challenges.cloudflare.com/turnstile/v0/siteverify", secret: "ts-secret", response: "tok-1", ip: "203.0.113.5" });
  t.fail();
  const r = await t.call(post({ name: "bot" }));
  assert.equal(r.status, 403);
  assert.equal((await r.json()).error, "turnstile_failed");
  assert.equal(t.env.DB.raw.prepare("SELECT COUNT(*) AS n FROM comments").get().n, 1);
});

test("Turnstile: an answer for another hostname, or no secret, is refused", async () => {
  const t = setup();
  t.deps.fetch = async () => new Response(JSON.stringify({ success: true, hostname: "evil.example" }));
  assert.equal((await t.call(post({}))).status, 403);
  const t2 = setup({ TURNSTILE_SECRET: "" });
  assert.equal((await t2.call(post({}))).status, 403);
});

test("CORS: only the site may read or post", async () => {
  const t = setup();
  assert.equal((await t.call(list(SLUG, "https://evil.example"))).status, 403);
  assert.equal((await t.call(post({}, { origin: "https://evil.example" }))).status, 403);
  const pre = await t.call(new Request("https://c.example/comments", { method: "OPTIONS", headers: { origin: ORIGIN } }));
  assert.equal(pre.status, 204);
  assert.match(pre.headers.get("access-control-allow-methods"), /POST/);
});

test("bad requests: unreadable JSON, oversized bodies, bad slugs", async () => {
  const t = setup();
  assert.equal((await t.call(post({}, { raw: "{not json" }))).status, 400);
  assert.equal((await t.call(post({}, { raw: JSON.stringify({ x: "y".repeat(30000) }) }))).status, 413);
  assert.equal((await t.call(list("../../x"))).status, 400);
});

test("admin: the token is required; wrong or missing looks like nothing is there", async () => {
  const t = setup();
  await t.call(post({ email: "dana@example.com" }));
  assert.equal((await t.call(admin("/admin/pending", { token: null }))).status, 404);
  assert.equal((await t.call(admin("/admin/pending", { token: "wrong" }))).status, 404);
  assert.equal((await t.call(admin("/admin/1/approve", { method: "POST", token: "wrong" }))).status, 404);
  const t2 = setup({ ADMIN_TOKEN: "" });
  assert.equal((await t2.call(admin("/admin/pending", { token: "" }))).status, 404, "no token configured: no admin");
  const d = await (await t.call(admin("/admin/pending"))).json();
  assert.equal(d.pending.length, 1);
  assert.equal(d.pending[0].email, "dana@example.com", "Owen sees the email");
  assert.ok(!("ip_hash" in d.pending[0]));
  assert.equal((await t.call(admin("/admin/999/approve", { method: "POST" }))).status, 404);
});

test("escaping: comment text is stored and returned as typed, and only ever shown as text", async () => {
  const t = setup();
  const evil = `<script>alert(1)</script> <a href="https://x.example">link</a> & "quotes"`;
  await t.call(post({ name: `<b>Mallory</b>`, body: evil }));
  t.env.DB.raw.exec("UPDATE comments SET status = 'approved'");
  const r = await t.call(list());
  assert.equal(r.headers.get("content-type"), "application/json");
  const { comments } = await r.json();
  assert.equal(comments[0].body, evil, "kept as plain text, not rewritten");
  assert.equal(comments[0].name, "<b>Mallory</b>");

  // The admin page is a fixed shell: no comment text in it, and its script only uses textContent.
  const page = await t.call(admin("/admin", { token: null }));
  assert.equal(page.status, 200);
  const html = await page.text();
  assert.ok(!html.includes("Mallory"));
  assert.ok(!/innerHTML|insertAdjacentHTML|document\.write/.test(html));
  const csp = page.headers.get("content-security-policy");
  assert.match(csp, /default-src 'none'/);
  assert.match(csp, /script-src 'nonce-[0-9a-f]{32}'/);
  assert.match(csp, /frame-ancestors 'none'/);
});

test("limits match the brief", () => {
  assert.deepEqual([LIMITS.name, LIMITS.body], [60, 2000]);
});

test("push: one per pending comment, with only the fixed text", async () => {
  const t = setup({ NTFY_TOPIC: "oat-comments-test" });
  const r = await t.call(post({ name: "Dana Secret", email: "dana@example.com", body: "My private words" }));
  assert.equal(r.status, 201);
  await t.settled();
  assert.equal(t.waits.length, 1, "sent with ctx.waitUntil");
  assert.deepEqual(t.pushes, [{ url: "https://ntfy.sh/oat-comments-test", method: "POST", headers: { Title: "OAT comments" }, body: "1 new comment on your site" }]);
  assert.deepEqual(PUSH, { title: "OAT comments", body: "1 new comment on your site" });
  const sent = JSON.stringify(t.pushes);
  for (const secret of ["Dana", "dana@example.com", "private", SLUG, "part-02"]) assert.ok(!sent.includes(secret), `push leaks ${secret}`);
  await t.call(post({ body: "A second one." }));
  await t.settled();
  assert.equal(t.pushes.length, 2, "one push per comment");
});

test("push: none for a refused or invalid post", async () => {
  const t = setup({ NTFY_TOPIC: "oat-comments-test" });
  assert.equal((await t.call(post({ name: "" }))).status, 400);
  assert.equal((await t.call(post({}, { raw: "{not json" }))).status, 400);
  assert.equal((await t.call(post({}, { origin: "https://evil.example" }))).status, 403);
  t.fail();
  assert.equal((await t.call(post({}))).status, 403, "Turnstile refused");
  await t.settled();
  assert.equal(t.pushes.length, 0);
});

test("push: none over the limit", async () => {
  const t = setup({ NTFY_TOPIC: "oat-comments-test", POSTS_PER_HOUR: "1" });
  assert.equal((await t.call(post({}))).status, 201);
  assert.equal((await t.call(post({}))).status, 429);
  await t.settled();
  assert.equal(t.pushes.length, 1);
});

test("push: none without NTFY_TOPIC, and the post still works", async () => {
  for (const topic of [undefined, "", "  "]) {
    const t = setup(topic === undefined ? {} : { NTFY_TOPIC: topic });
    assert.equal((await t.call(post({}))).status, 201);
    await t.settled();
    assert.equal(t.pushes.length, 0);
    assert.equal(t.waits.length, 0);
  }
});

test("push: a failed push never fails the post", async () => {
  const t = setup({ NTFY_TOPIC: "oat-comments-test" });
  t.failPushes();
  const r = await t.call(post({}));
  assert.equal(r.status, 201);
  await t.settled();
  assert.equal(t.pushes.length, 1);
  assert.equal(t.env.DB.raw.prepare("SELECT COUNT(*) AS n FROM comments WHERE status = 'pending'").get().n, 1);
});

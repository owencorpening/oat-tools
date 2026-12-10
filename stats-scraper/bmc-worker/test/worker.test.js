// BMC webhook Worker tests: signatures, event mapping, the ledger (duplicates, refunds before payments, test vs
// live), and the read token. No network. Run: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { handle } from "../src/index.js";
import { Ledger } from "../src/ledger.js";
import { toRecord, sign, sameString } from "../src/events.js";

const SECRET = "whsec-test";
const TOKEN = "read-test";

class MemStorage {
  constructor() { this.m = new Map(); }
  async get(k) { return this.m.get(k); }
  async put(k, v) { this.m.set(k, structuredClone(v)); }
  async list({ prefix }) { return new Map([...this.m].filter(([k]) => k.startsWith(prefix)).sort()); }
}

function makeEnv(extra = {}) {
  const obj = new Ledger({ storage: new MemStorage() }, {});
  const env = { WEBHOOK_SECRET: SECRET, READ_TOKEN: TOKEN, ...extra,
    LEDGER: { idFromName: () => "main", get: () => ({ fetch: (u, init) => obj.fetch(new Request(u, init)) }) } };
  return env;
}

const evt = (type, data, o = {}) => ({ event_id: o.id ?? Math.floor(Math.random() * 1e9), type, live_mode: o.live ?? true,
                                       created: 1765370000, attempt: 1, data });
const donation = (id, amount = 5, o = {}) => ({ id, object: "payment", status: "succeeded", refunded: "false", amount,
                                                currency: "USD", created_at: 1765370000, supporter_id: o.sup ?? 7,
                                                supporter_name: "Someone", supporter_email: "someone@example.com", message: "hi" });

async function post(env, body, sig) {
  const raw = JSON.stringify(body);
  return handle(new Request("https://w/webhook", { method: "POST", body: raw,
    headers: { "x-signature-sha256": sig ?? (await sign(SECRET, raw)) } }), env);
}
const stats = async (env, auth = `Bearer ${TOKEN}`) =>
  handle(new Request("https://w/stats", { headers: auth ? { authorization: auth } : {} }), env);

test("signature: known HMAC-SHA256 hex", async () => {
  assert.equal(await sign("key", "The quick brown fox jumps over the lazy dog"),
               "f7bc83f430538424b13298e6aa6fb143ef4d59a14946175997479dbc2d1a3cd8");
  assert.ok(sameString("abc", "abc"));
  assert.ok(!sameString("abc", "abd"));
  assert.ok(!sameString("abc", "abcd"));
});

test("unsigned, wrongly signed or unconfigured requests are refused and not stored", async () => {
  const env = makeEnv();
  assert.equal((await post(env, evt("donation.created", donation(1)), "00")).status, 401);
  assert.equal((await post(env, evt("donation.created", donation(1)), "")).status, 401);
  assert.equal((await post(makeEnv({ WEBHOOK_SECRET: "" }), evt("donation.created", donation(1)))).status, 503);
  const s = await (await stats(env)).json();
  assert.equal(s.payments.length, 0);
});

test("payments: stored once, refund marks them, even arriving first; nothing personal kept", async () => {
  const env = makeEnv();
  const e1 = evt("donation.created", donation(1, 15), { id: 100 });
  assert.equal((await post(env, e1)).status, 200);
  assert.equal((await post(env, e1)).status, 200);                 // BMC retry: same event_id
  await post(env, evt("extra_purchase.refunded", { id: 2 }));        // refund before its payment
  await post(env, evt("extra_purchase.created", donation(2, 3)));
  await post(env, evt("donation.created", donation(3, 5), { live: false }));  // dashboard test event
  const s = await (await stats(env)).json();
  const by = Object.fromEntries(s.payments.map((p) => [p.id, p]));
  assert.deepEqual(Object.keys(by).sort(), ["donation:1", "donation:3", "extra_purchase:2"]);
  assert.equal(by["donation:1"].amount, 1500);
  assert.equal(by["donation:1"].refunded, false);
  assert.equal(by["extra_purchase:2"].refunded, true);
  assert.equal(by["donation:3"].live, false);
  assert.deepEqual([s.events.live, s.events.test], [3, 1]);
  const raw = JSON.stringify(s);
  for (const word of ["Someone", "someone@example.com", "hi\""]) assert.ok(!raw.includes(word), word);
});

test("memberships keep their latest status", async () => {
  const env = makeEnv();
  const m = { id: 9, status: "active", amount: 5, currency: "usd", supporter_id: 4, supporter_email: "x@example.com" };
  await post(env, evt("membership.started", { object: "membership", ...m }));
  await post(env, evt("membership.cancelled", { object: "membership", ...m }));
  const s = await (await stats(env)).json();
  assert.deepEqual(s.subs.map((x) => [x.id, x.status, x.currency]), [["membership:9", "cancelled", "USD"]]);
});

test("stats needs the read token", async () => {
  const env = makeEnv();
  assert.equal((await stats(env, null)).status, 401);
  assert.equal((await stats(env, "Bearer nope")).status, 401);
  assert.equal((await stats(makeEnv({ READ_TOKEN: "" }), "Bearer ")).status, 401);
  assert.equal((await stats(env)).status, 200);
});

test("other paths and odd events", async () => {
  const env = makeEnv();
  assert.equal((await handle(new Request("https://w/"), env)).status, 404);
  assert.equal((await post(env, { hello: 1 })).status, 400);
  assert.equal(toRecord(evt("extra_purchase.updated", { id: 1 })).table, "ignored");
});

// Buy Me a Coffee webhooks -> a private ledger the stats dashboard reads (oat-tools #87).
//   POST /webhook  BMC delivers events here. Signed: x-signature-sha256 = hex HMAC-SHA256 of the raw body with
//                  WEBHOOK_SECRET. Unsigned or wrongly signed requests get 401 and are not stored.
//   GET  /stats    The ledger, for bmc_stats.py: Authorization: Bearer READ_TOKEN. No names, emails or messages.
// Anything else: 404.
import { toRecord, verify, sameString } from "./events.js";
export { Ledger } from "./ledger.js";

const MAX_BODY = 64 * 1024;

export async function handle(request, env) {
  const url = new URL(request.url);
  if (url.pathname === "/webhook" && request.method === "POST") {
    if (!env.WEBHOOK_SECRET) return text("not configured", 503);
    const body = await request.text();
    if (body.length > MAX_BODY) return text("too large", 413);
    if (!(await verify(env.WEBHOOK_SECRET, body, request.headers.get("x-signature-sha256")))) return text("bad signature", 401);
    let evt;
    try { evt = JSON.parse(body); } catch { return text("bad json", 400); }
    const record = toRecord(evt);
    if (!record) return text("not an event", 400);
    const r = await ledger(env, { op: "record", record });
    return r.ok ? text("ok", 200) : text("store failed", 500);
  }
  if (url.pathname === "/stats" && request.method === "GET") {
    const auth = request.headers.get("authorization") || "";
    if (!env.READ_TOKEN || !sameString(auth, `Bearer ${env.READ_TOKEN}`)) return text("unauthorized", 401);
    const r = await ledger(env, { op: "stats" });
    return new Response(JSON.stringify(await r.json()), { status: r.status, headers: { "content-type": "application/json" } });
  }
  return text("not found", 404);
}

async function ledger(env, msg) {
  const stub = env.LEDGER.get(env.LEDGER.idFromName("main"));
  return stub.fetch("https://ledger/", { method: "POST", body: JSON.stringify(msg) });
}

const text = (t, status) => new Response(t, { status, headers: { "content-type": "text/plain" } });

export default { fetch: handle };

// Turning Buy Me a Coffee webhook events into ledger records, and checking their signatures.
//
// Event envelope (BMC's OpenAPI spec, 2026-07): {event_id, type, live_mode, created, attempt, data}.
// Payments: donation / extra_purchase / commission_order / wishlist_payment, each ".created" and ".refunded";
// data.amount is the total paid (a number, e.g. 15.0), data.currency e.g. "USD", data.created_at Unix seconds.
// Memberships and monthly support: membership.* and recurring_donation.*, kept as their latest status.
//
// Kept per payment: id, kind, amount in cents, currency, time, refunded, live or test, and BMC's numeric supporter
// id (to count distinct supporters). Never names, emails or messages.

const PAYMENTS = ["donation", "extra_purchase", "commission_order", "wishlist_payment"];
const SUBS = ["membership", "recurring_donation"];
const SUB_STATUS = { started: "active", cancelled: "cancelled", paused: "paused" };

const truthy = (v) => v === true || v === 1 || v === "1" || String(v).toLowerCase() === "true";
const cents = (v) => Math.round(Number(v || 0) * 100);

export function toRecord(evt) {
  if (!evt || typeof evt.type !== "string" || typeof evt.data !== "object" || evt.data === null) return null;
  const [kind, action] = evt.type.split(".");
  const d = evt.data;
  const live = evt.live_mode !== false;
  const base = { eventId: String(evt.event_id ?? ""), type: evt.type, live, received: evt.created ?? null };
  if (PAYMENTS.includes(kind) && d.id != null) {
    const id = `${kind}:${d.id}`;
    if (action === "created")
      return { ...base, table: "payment", id, kind, amount: cents(d.amount), currency: String(d.currency || "USD").toUpperCase(),
               created: Number(d.created_at || evt.created || 0), refunded: truthy(d.refunded),
               supporter: d.supporter_id != null ? String(d.supporter_id) : null };
    if (action === "refunded") return { ...base, table: "refund", id };
    return { ...base, table: "ignored" }; // extra_purchase.updated: nothing a total needs
  }
  if (SUBS.includes(kind) && d.id != null)
    return { ...base, table: "sub", id: `${kind}:${d.id}`, kind, status: SUB_STATUS[action] || String(d.status || action),
             amount: cents(d.amount), currency: String(d.currency || "USD").toUpperCase(), updated: Number(evt.created || 0),
             supporter: d.supporter_id != null ? String(d.supporter_id) : null };
  return { ...base, table: "ignored" };
}

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");

// Equal-time string compare, so a wrong signature or token doesn't leak how much of it matched.
export function sameString(a, b) {
  a = String(a ?? ""); b = String(b ?? "");
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

// x-signature-sha256 = hex HMAC-SHA256 of the raw body, keyed with the webhook's signing secret.
export async function sign(secret, body) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(body)));
}

export async function verify(secret, body, signature) {
  if (!secret || !signature) return false;
  return sameString(await sign(secret, body), String(signature).trim().toLowerCase());
}

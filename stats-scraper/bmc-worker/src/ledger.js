// Ledger: one Durable Object holding every payment and membership the webhooks have reported.
// One object, one request at a time, strongly consistent storage: a retried delivery can't double-count, and a
// refund that arrives before its payment still marks it. Keys: "pay:<kind>:<id>", "sub:<kind>:<id>", "ev:<event id>".

export class Ledger {
  constructor(state, env) {
    this.storage = state.storage;
    this.env = env;
  }

  async fetch(request) {
    const msg = await request.json();
    if (msg.op === "record") return json(await this.record(msg.record));
    if (msg.op === "stats") return json(await this.stats());
    return json({ error: "unknown op" }, 400);
  }

  async record(r) {
    const evKey = `ev:${r.eventId}`;
    if (r.eventId && (await this.storage.get(evKey))) return { ok: true, duplicate: true };
    if (r.table === "payment") {
      const key = `pay:${r.id}`;
      const old = (await this.storage.get(key)) || {};
      await this.storage.put(key, { kind: r.kind, amount: r.amount, currency: r.currency, created: r.created,
                                    refunded: !!(old.refunded || r.refunded), supporter: r.supporter, live: r.live });
    } else if (r.table === "refund") {
      const key = `pay:${r.id}`;
      const old = (await this.storage.get(key)) || { live: r.live };
      await this.storage.put(key, { ...old, refunded: true });
    } else if (r.table === "sub") {
      await this.storage.put(`sub:${r.id}`, { kind: r.kind, status: r.status, amount: r.amount, currency: r.currency,
                                              updated: r.updated, supporter: r.supporter, live: r.live });
    }
    if (r.eventId) await this.storage.put(evKey, { type: r.type, live: r.live, at: Date.now() });
    return { ok: true };
  }

  async stats() {
    const rows = async (prefix) => [...(await this.storage.list({ prefix }))].map(([k, v]) => ({ id: k.slice(prefix.length), ...v }));
    const events = await rows("ev:");
    const last = (live) => events.filter((e) => e.live === live).reduce((m, e) => Math.max(m, e.at || 0), 0) || null;
    return {
      payments: await rows("pay:"),
      subs: await rows("sub:"),
      events: { live: events.filter((e) => e.live).length, test: events.filter((e) => !e.live).length,
                lastLive: last(true), lastTest: last(false) },
    };
  }
}

const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json" } });

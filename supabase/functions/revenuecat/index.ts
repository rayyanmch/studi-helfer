// RevenueCat-Webhook (POST, ohne JWT): setzt profiles.plan/plan_until je Kauf-Ereignis.
// Header „Authorization: Bearer <REVENUECAT_WEBHOOK_SECRET>“ (in RevenueCat als Authorization-Wert eintragen).
// app_user_id = Supabase-Nutzer-Id. Antwortet 200 auch für Ereignisse, die nichts ändern,
// damit RevenueCat sie nicht wiederholt; 5xx nur bei echten Fehlern (RevenueCat versucht es erneut).
import { adminClient } from "../_shared/http.ts";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HANDLED = new Set([
  "INITIAL_PURCHASE",
  "RENEWAL",
  "PRODUCT_CHANGE",
  "UNCANCELLATION",
  "CANCELLATION",
  "EXPIRATION",
]);

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** Vergleich in konstanter Zeit (über SHA-256, damit auch die Länge nichts verrät). */
async function safeEqual(a: string, b: string): Promise<boolean> {
  const enc = new TextEncoder();
  const [ha, hb] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(a)),
    crypto.subtle.digest("SHA-256", enc.encode(b)),
  ]);
  const x = new Uint8Array(ha);
  const y = new Uint8Array(hb);
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x[i] ^ y[i];
  return diff === 0;
}

function isoFromMs(v: unknown): string | null {
  return typeof v === "number" && Number.isFinite(v) && v > 0 ? new Date(v).toISOString() : null;
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return reply(405, { error: "method_not_allowed" });

  const secret = Deno.env.get("REVENUECAT_WEBHOOK_SECRET");
  if (!secret) {
    console.error("REVENUECAT_WEBHOOK_SECRET is not set");
    return reply(500, { error: "not_configured" });
  }
  if (!(await safeEqual(req.headers.get("authorization") ?? "", `Bearer ${secret}`))) {
    return reply(401, { error: "unauthorized" });
  }

  let event: Record<string, unknown>;
  try {
    const body = await req.json();
    event = body?.event;
    if (typeof event !== "object" || event === null || typeof event.type !== "string") throw new Error("event");
  } catch {
    return reply(400, { error: "bad_request" });
  }

  const type = event.type as string;
  if (!HANDLED.has(type)) return reply(200, { ok: true, result: "ignored" });
  const userId = typeof event.app_user_id === "string" ? event.app_user_id : "";
  if (!UUID.test(userId)) return reply(200, { ok: true, result: "unknown_user" });

  const { data, error } = await adminClient().rpc("rc_apply", {
    p_user: userId.toLowerCase(),
    p_type: type,
    p_expires: isoFromMs(event.expiration_at_ms),
    p_event_at: isoFromMs(event.event_timestamp_ms) ?? new Date().toISOString(),
  });
  if (error) {
    console.error("rc_apply failed", error);
    return reply(500, { error: "server_error" });
  }
  return reply(200, { ok: true, result: data });
});

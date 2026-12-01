// Nutzungsstatistik mit Einwilligung (ohne Anmeldung). Vertrag: docs/telemetry.md.
//   POST   { installId, app: { version, platform, os, uni }, events: [{ kind, at, props }] } → { ok: true, accepted }
//   DELETE { installId } → { ok: true, deleted }   (Kennung und Ereignisse; Tagessummen bleiben)
// Prüft streng gegen die festen Listen; die Datenbank (public.telemetry_ingest) prüft dieselben Regeln
// noch einmal und zählt das Tageslimit. Gespeichert werden nur geprüfte Felder, nie IP, User-Agent
// oder andere Header, und nichts aus der Anfrage wird geloggt.
import { adminClient, json, preflight } from "../_shared/http.ts";

const METHODS = "POST, DELETE, OPTIONS";
const MAX_BODY = 64 * 1024;
const MAX_EVENTS = 100;
const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
const MAX_AHEAD_MS = 10 * 60 * 1000;
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const WORD = /^[a-z0-9_.:-]{1,40}$/;
const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?(Z|[+-]\d{2}:\d{2})$/;

// Liste = feste Wörter, "word" = WORD, "number" = 0…10 000 000, "boolean".
type Rule = readonly string[] | "word" | "number" | "boolean";

// Gleiche Liste wie telemetry.clean_props (migrations/20261201120000_telemetry.sql); beide zusammen ändern.
const KINDS: Record<string, Record<string, Rule>> = {
  ping: {},
  view: {
    name: ["today", "calendar", "new", "courses", "course", "mail", "study", "progress", "places", "mensa", "search", "settings"],
  },
  sync: {
    result: ["ok", "error", "offline", "login", "cancelled", "ilias_down"],
    code: "word",
    seconds: "number",
    trigger: ["auto", "manual", "start", "background"],
    files: "number",
  },
  study: { action: ["review", "sheet_open", "sheet_create", "analyze", "glossary", "export"] },
  account: { action: ["sign_in", "sign_out", "delete"], method: ["email", "apple"] },
  error: { area: "word", code: "word" },
};

type Clean = { kind: string; at: string; props: Record<string, unknown> };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const word = (v: unknown): string => (typeof v === "string" && WORD.test(v) ? v : "");

function allowed(rule: Rule, v: unknown): boolean {
  if (rule === "word") return typeof v === "string" && WORD.test(v);
  if (rule === "number") return typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 10_000_000;
  if (rule === "boolean") return typeof v === "boolean";
  return typeof v === "string" && rule.includes(v);
}

/** ISO-Zeit mit Zeitzone oder Millisekunden seit 1970 → Millisekunden, sonst null. */
function parseAt(v: unknown): number | null {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v !== "string" || !ISO.test(v)) return null;
  const ms = Date.parse(v);
  return Number.isNaN(ms) ? null : ms;
}

/** Ein Ereignis prüfen: unbekannte Art oder ungültige Zeit → null, unbekannte Eigenschaft → weg. */
function cleanEvent(raw: unknown, now: number): Clean | null {
  if (!isObject(raw)) return null;
  const kind = raw.kind;
  if (typeof kind !== "string" || !Object.hasOwn(KINDS, kind)) return null;
  const at = parseAt(raw.at);
  if (at === null || at < now - MAX_AGE_MS || at > now + MAX_AHEAD_MS) return null;
  const rules = KINDS[kind];
  const props: Record<string, unknown> = {};
  if (isObject(raw.props)) {
    for (const [key, value] of Object.entries(raw.props)) {
      if (Object.hasOwn(rules, key) && allowed(rules[key], value)) props[key] = value;
    }
  }
  return { kind, at: new Date(at).toISOString(), props };
}

/** Body lesen, höchstens MAX_BODY Bytes (sonst null). */
async function readBody(req: Request): Promise<string | null> {
  if (Number(req.headers.get("content-length") ?? "0") > MAX_BODY) return null;
  if (!req.body) return "";
  const reader = req.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY) {
      await reader.cancel().catch(() => {});
      return null;
    }
    chunks.push(value);
  }
  const all = new Uint8Array(size);
  let offset = 0;
  for (const c of chunks) {
    all.set(c, offset);
    offset += c.byteLength;
  }
  return new TextDecoder().decode(all);
}

const bad = (req: Request, detail: string) => json(req, 400, { error: "bad_request", detail });

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return preflight(req, METHODS);
  if (req.method !== "POST" && req.method !== "DELETE") return json(req, 405, { error: "method_not_allowed" });

  const text = await readBody(req);
  if (text === null) return json(req, 413, { error: "too_large" });
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return bad(req, "json");
  }
  if (!isObject(body)) return bad(req, "json");
  const installId = typeof body.installId === "string" ? body.installId.toLowerCase() : "";
  if (!UUID_V4.test(installId)) return bad(req, "install_id");

  try {
    if (req.method === "DELETE") {
      const { data, error } = await adminClient().rpc("telemetry_forget", { p_install: installId });
      if (error) throw new Error(error.message);
      return json(req, 200, { ok: true, deleted: typeof data === "number" ? data : 0 });
    }

    const app = body.app;
    if (!isObject(app)) return bad(req, "app");
    if (app.platform !== "mac" && app.platform !== "ipad") return bad(req, "platform");
    if (!Array.isArray(body.events)) return bad(req, "events");
    if (body.events.length > MAX_EVENTS) return bad(req, "too_many");

    const now = Date.now();
    const events = body.events.map((e) => cleanEvent(e, now)).filter((e): e is Clean => e !== null);
    if (events.length === 0) return json(req, 200, { ok: true, accepted: 0 });

    const { data, error } = await adminClient().rpc("telemetry_ingest", {
      p_install: installId,
      p_app: { platform: app.platform, version: word(app.version), os: word(app.os), uni: word(app.uni) },
      p_events: events,
    });
    if (error) throw new Error(error.message);
    if (data?.result === "ok") return json(req, 200, { ok: true, accepted: Number(data.accepted) || 0 });
    if (data?.result === "rate_limited") return json(req, 429, { error: "rate_limited" });
    return bad(req, typeof data?.result === "string" ? data.result : "invalid");
  } catch (err) {
    // nur die Fehlermeldung der Datenbank, keine Anfragedaten
    console.error("events failed", err instanceof Error ? err.message : String(err));
    return json(req, 500, { error: "server_error" });
  }
});

// Gemeinsame Helfer der Edge Functions: CORS für die App, JSON-Antworten, Admin-Client, Nutzer aus dem JWT.
import { createClient, type SupabaseClient, type User } from "npm:@supabase/supabase-js@2.119.2";

// Herkunft der App: Mac (fester Port 38917, Entwicklung beliebig), iPad (Capacitor).
const ALLOWED_ORIGINS = [
  /^http:\/\/127\.0\.0\.1(:\d{1,5})?$/,
  /^http:\/\/localhost(:\d{1,5})?$/,
  /^capacitor:\/\/localhost$/,
];
const DEFAULT_HEADERS = "authorization, x-client-info, apikey, content-type";

export function corsHeaders(req: Request, methods = "POST, OPTIONS"): Record<string, string> {
  const origin = req.headers.get("origin") ?? "";
  if (!ALLOWED_ORIGINS.some((re) => re.test(origin))) return { Vary: "Origin" };
  const asked = req.headers.get("access-control-request-headers") ?? "";
  return {
    "Access-Control-Allow-Origin": origin,
    "Access-Control-Allow-Methods": methods,
    // angefragte Header zurückgeben (nur harmlose Zeichen), sonst die von supabase-js
    "Access-Control-Allow-Headers": /^[a-zA-Z0-9\-, ]{1,500}$/.test(asked) ? asked : DEFAULT_HEADERS,
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
}

export function preflight(req: Request, methods?: string): Response {
  return new Response(null, { status: 204, headers: corsHeaders(req, methods) });
}

export function json(req: Request, status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders(req), "content-type": "application/json" },
  });
}

function serviceKey(): string {
  const legacy = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (legacy) return legacy;
  // Projekte mit neuen API-Schlüsseln: JSON-Objekt mit benannten Secret Keys
  try {
    const keys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") ?? "{}");
    if (typeof keys.default === "string") return keys.default;
  } catch { /* fällt unten durch */ }
  throw new Error("service key missing");
}

export function adminClient(): SupabaseClient {
  const url = Deno.env.get("SUPABASE_URL");
  if (!url) throw new Error("SUPABASE_URL missing");
  return createClient(url, serviceKey(), {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
  });
}

/** Angemeldeter Nutzer aus „Authorization: Bearer <access token>“, sonst null. */
export async function userFrom(req: Request, admin: SupabaseClient): Promise<User | null> {
  const m = /^Bearer\s+(\S+)$/i.exec(req.headers.get("authorization") ?? "");
  if (!m) return null;
  const { data, error } = await admin.auth.getUser(m[1]);
  if (error || !data?.user) return null;
  return data.user;
}

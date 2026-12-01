// Update-Abfrage der Mac-App (GET, ohne Anmeldung). Vertrag: docs/telemetry.md.
//   GET /functions/v1/latest?platform=mac&channel=stable|beta&version=<commit>
// Liefert latest.json des passenden GitHub-Release unverändert (5 min im Speicher je Worker und Release):
// channel=stable → Release „stable“ (freigegebene Fassungen), alles andere → Release „latest“ (Beta; ältere
// Apps schicken channel=latest). Zählt dabei nur (Stunde, Plattform, Kanal, Version) über
// public.telemetry_update_check. Keine IP, kein User-Agent, keine Kennung. GitHub nicht erreichbar oder
// Release fehlt → 502 { error: "upstream" } (die App fragt dann GitHub direkt). Ein Fehler beim Zählen
// verhindert die Antwort nie.
import { adminClient, corsHeaders, json, preflight } from "../_shared/http.ts";

const METHODS = "GET, OPTIONS";
const DEFAULT_URL = "https://github.com/rayyanmch/studi-helfer/releases/download/{tag}/latest.json";
// LATEST_JSON_URL / LATEST_CACHE_SECONDS: nur für Tests (lokaler Server statt GitHub, kurzer Zwischenspeicher).
// „{tag}“ in LATEST_JSON_URL wird durch das Release ersetzt; ohne Platzhalter gilt die Adresse für beide.
const UPSTREAM = Deno.env.get("LATEST_JSON_URL") || DEFAULT_URL;
const TTL_MS = Math.min(Math.max(Number(Deno.env.get("LATEST_CACHE_SECONDS")) || 300, 1), 3600) * 1000;
const MAX_BYTES = 256 * 1024;
const FETCH_TIMEOUT_MS = 8000;
const COUNT_WAIT_MS = 1500;

type Tag = "stable" | "latest";
const tagFor = (channel: string | null): Tag => (channel === "stable" ? "stable" : "latest");

const cached = new Map<Tag, { text: string; at: number }>();
const pending = new Map<Tag, Promise<string>>();

async function fetchUpstream(tag: Tag): Promise<string> {
  const res = await fetch(UPSTREAM.replaceAll("{tag}", tag), {
    redirect: "follow",
    signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    headers: { accept: "application/json" },
  });
  if (!res.ok) {
    await res.body?.cancel();
    throw new Error(`status ${res.status}`);
  }
  const text = await res.text();
  if (text.length > MAX_BYTES) throw new Error("too large");
  JSON.parse(text); // nur gültiges JSON weitergeben und zwischenspeichern (keine Fehlerseite)
  return text;
}

/** latest.json aus dem Zwischenspeicher, sonst von GitHub (gleichzeitige Anfragen teilen sich einen Abruf). */
function latest(tag: Tag): Promise<string> {
  const hit = cached.get(tag);
  if (hit && Date.now() - hit.at < TTL_MS) return Promise.resolve(hit.text);
  let running = pending.get(tag);
  if (!running) {
    running = fetchUpstream(tag)
      .then((text) => {
        cached.set(tag, { text, at: Date.now() });
        return text;
      })
      .finally(() => {
        pending.delete(tag);
      });
    pending.set(tag, running);
  }
  return running;
}

/** Abfrage zählen; wirft nie. */
async function count(url: URL): Promise<void> {
  const param = (name: string) => url.searchParams.get(name)?.slice(0, 200) ?? null;
  try {
    const { error } = await adminClient().rpc("telemetry_update_check", {
      p_platform: param("platform"),
      p_channel: param("channel"),
      p_version: param("version"),
    });
    if (error) console.error("telemetry_update_check failed", error.message);
  } catch (err) {
    console.error("telemetry_update_check failed", err instanceof Error ? err.message : String(err));
  }
}

/** Kurz auf das Zählen warten, sonst im Hintergrund zu Ende zählen lassen. */
async function settle(counting: Promise<void>): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const done = await Promise.race([
    counting.then(() => true),
    new Promise<boolean>((resolve) => (timer = setTimeout(() => resolve(false), COUNT_WAIT_MS))),
  ]);
  clearTimeout(timer);
  if (!done) (globalThis as { EdgeRuntime?: { waitUntil(p: Promise<unknown>): void } }).EdgeRuntime?.waitUntil(counting);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return preflight(req, METHODS);
  if (req.method !== "GET") return json(req, 405, { error: "method_not_allowed" });

  const url = new URL(req.url);
  const counting = count(url);
  let text: string | null = null;
  try {
    text = await latest(tagFor(url.searchParams.get("channel")));
  } catch (err) {
    console.error("latest upstream failed", err instanceof Error ? err.message : String(err));
  }
  await settle(counting);

  const headers = { ...corsHeaders(req, METHODS), "content-type": "application/json", "cache-control": "no-store" };
  if (text === null) return new Response(JSON.stringify({ error: "upstream" }), { status: 502, headers });
  return new Response(text, { status: 200, headers });
});

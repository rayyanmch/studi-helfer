// Tor für die bezahlten KI-Funktionen (POST, angemeldet).
// Prüft Plan „plus“ und Tageskontingent, ruft Anthropic mit dem Server-Key, zählt den Verbrauch.
// AI_MOCK=1 oder kein ANTHROPIC_API_KEY → feste Testantwort, kein Aufruf bei Anthropic.
//
// Body: { messages, model?, system?, max_tokens?, output_config?, thinking? } (Form der Messages API)
// Antwort 200: die Message von Anthropic. Fehler: { error: "not_signed_in" | "needs_plan" | "quota" | "upstream" | "bad_request" }
import Anthropic from "npm:@anthropic-ai/sdk@1.12.0";
import { adminClient, json, preflight, userFrom } from "../_shared/http.ts";

const MAX_REQUESTS_PER_DAY = 200;
const MAX_INPUT_TOKENS_PER_DAY = 2_000_000;
const MODELS = new Set(["claude-sonnet-5-5", "claude-haiku-5-5"]);
const DEFAULT_MODEL = "claude-sonnet-5-5";
const DEFAULT_MAX_TOKENS = 16_000;
const MAX_OUTPUT_TOKENS = 32_000;
const MAX_BODY_BYTES = 2_000_000;
const MAX_MESSAGES = 200;

type Body = {
  model?: unknown;
  messages?: unknown;
  system?: unknown;
  max_tokens?: unknown;
  output_config?: unknown;
  thinking?: unknown;
};

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** Prüft den Body und baut die Parameter für Anthropic (nur erlaubte Felder). */
function buildParams(body: Body): Record<string, unknown> | string {
  const model = body.model === undefined ? DEFAULT_MODEL : body.model;
  if (typeof model !== "string" || !MODELS.has(model)) return "model";
  if (!Array.isArray(body.messages) || body.messages.length === 0 || body.messages.length > MAX_MESSAGES) {
    return "messages";
  }
  const maxTokens = body.max_tokens === undefined ? DEFAULT_MAX_TOKENS : body.max_tokens;
  if (typeof maxTokens !== "number" || !Number.isInteger(maxTokens) || maxTokens < 1 || maxTokens > MAX_OUTPUT_TOKENS) {
    return "max_tokens";
  }
  const params: Record<string, unknown> = { model, max_tokens: maxTokens, messages: body.messages };
  if (body.system !== undefined) {
    if (typeof body.system !== "string" && !Array.isArray(body.system)) return "system";
    params.system = body.system;
  }
  if (body.output_config !== undefined) {
    if (!isObject(body.output_config)) return "output_config";
    params.output_config = body.output_config;
  }
  if (body.thinking !== undefined) {
    if (!isObject(body.thinking)) return "thinking";
    params.thinking = body.thinking;
  }
  // Lehnt Sonnet aus Sicherheitsgründen ab, übernimmt serverseitig ein Ersatzmodell
  if (model === "claude-sonnet-5-5") {
    params.betas = ["server-side-fallback-2026-07-01"];
    params.fallbacks = "default";
  }
  return params;
}

function mockMessage(model: string, inputTokens: number) {
  return {
    id: "msg_mock",
    type: "message",
    role: "assistant",
    model,
    content: [{ type: "text", text: "This is a test response from Ordo." }],
    stop_reason: "end_turn",
    stop_sequence: null,
    usage: { input_tokens: inputTokens, output_tokens: 8 },
    mock: true,
  };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return preflight(req);
  if (req.method !== "POST") return json(req, 405, { error: "method_not_allowed" });

  const admin = adminClient();
  const user = await userFrom(req, admin);
  if (!user) return json(req, 401, { error: "not_signed_in" });

  const raw = await req.text();
  if (new TextEncoder().encode(raw).length > MAX_BODY_BYTES) return json(req, 413, { error: "bad_request", detail: "body" });
  let body: Body;
  try {
    body = JSON.parse(raw);
  } catch {
    return json(req, 400, { error: "bad_request", detail: "json" });
  }
  if (!isObject(body)) return json(req, 400, { error: "bad_request", detail: "json" });
  const params = buildParams(body);
  if (typeof params === "string") return json(req, 400, { error: "bad_request", detail: params });

  const { data: gate, error: gateError } = await admin.rpc("ai_begin", {
    p_user: user.id,
    p_max_requests: MAX_REQUESTS_PER_DAY,
    p_max_input_tokens: MAX_INPUT_TOKENS_PER_DAY,
  });
  if (gateError) {
    console.error("ai_begin failed", gateError);
    return json(req, 500, { error: "server_error" });
  }
  if (gate === "needs_plan") return json(req, 402, { error: "needs_plan" });
  if (gate === "quota") return json(req, 429, { error: "quota" });

  const apiKey = Deno.env.get("ANTHROPIC_API_KEY");
  let message: Record<string, unknown> & { usage?: Record<string, number | null | undefined> };
  if (Deno.env.get("AI_MOCK") === "1" || !apiKey) {
    message = mockMessage(params.model as string, Math.ceil(raw.length / 4));
  } else {
    try {
      const client = new Anthropic({ apiKey, maxRetries: 2, timeout: 140_000 });
      // Streaming, damit lange Antworten nicht an HTTP-Zeitgrenzen scheitern
      // deno-lint-ignore no-explicit-any
      const stream = client.beta.messages.stream(params as any);
      message = (await stream.finalMessage()) as unknown as typeof message;
    } catch (err) {
      if (err instanceof Anthropic.APIError) {
        console.error("anthropic error", err.status, err.message);
        return json(req, 502, { error: "upstream", status: err.status ?? null });
      }
      console.error("anthropic call failed", err);
      return json(req, 502, { error: "upstream", status: null });
    }
  }

  const usage = message.usage ?? {};
  const input = (usage.input_tokens ?? 0) + (usage.cache_creation_input_tokens ?? 0) +
    (usage.cache_read_input_tokens ?? 0);
  const { error: finishError } = await admin.rpc("ai_finish", {
    p_user: user.id,
    p_input_tokens: input,
    p_output_tokens: usage.output_tokens ?? 0,
  });
  if (finishError) console.error("ai_finish failed", finishError);

  return json(req, 200, message);
});

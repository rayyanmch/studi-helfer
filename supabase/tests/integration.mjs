// Integrationstest gegen das laufende lokale Supabase (API, Auth, Realtime, Storage, Edge Functions).
//
//   supabase start
//   supabase functions serve --env-file <datei>     # AI_MOCK=1, REVENUECAT_WEBHOOK_SECRET=…
//   node --env-file=<datei> supabase/tests/integration.mjs
//
// Schlüssel kommen zur Laufzeit aus `supabase status -o json` (nichts fest im Code).
// Legt zwei Wegwerf-Nutzer an (einer per E-Mail-Code aus Mailpit, einer per Admin-API) und löscht sie wieder.
import { execFileSync } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createClient } from "../../web/node_modules/@supabase/supabase-js/dist/index.mjs";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const status = JSON.parse(execFileSync("supabase", ["status", "-o", "json"], { cwd: repo, encoding: "utf8" }));
const API = status.API_URL;
const MAILPIT = status.MAILPIT_URL;
const PUBLIC_KEY = status.PUBLISHABLE_KEY ?? status.ANON_KEY;
const SECRET_KEY = status.SECRET_KEY ?? status.SERVICE_ROLE_KEY;
const WEBHOOK_SECRET = process.env.REVENUECAT_WEBHOOK_SECRET;
if (!WEBHOOK_SECRET) throw new Error("REVENUECAT_WEBHOOK_SECRET fehlt (node --env-file=<datei>)");

let passed = 0;
let failed = 0;
function check(name, ok, detail) {
  if (process.env.VERBOSE && detail !== undefined) console.log("     ", typeof detail === "string" ? detail : JSON.stringify(detail).slice(0, 300));
  if (ok) {
    passed++;
    console.log(`ok   ${name}`);
  } else {
    failed++;
    console.log(`FAIL ${name}${detail === undefined ? "" : ` → ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`);
  }
}

const opts = { auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false } };
const client = () => createClient(API, PUBLIC_KEY, opts);
const admin = createClient(API, SECRET_KEY, opts);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const deviceId = () => randomBytes(9).toString("base64").replace(/[^a-z0-9]/g, "").padEnd(12, "x").slice(0, 12);
let counter = 0;
const hlc = (dev, offsetMs = 0) =>
  `${String(Date.now() + offsetMs).padStart(13, "0")}-${(counter++ % 65536).toString(16).padStart(4, "0")}-${dev}`;

async function mailCode(email) {
  for (let i = 0; i < 40; i++) {
    const res = await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${email}"`)}`);
    const list = await res.json();
    if (list.messages?.length) {
      const msg = await (await fetch(`${MAILPIT}/api/v1/message/${list.messages[0].ID}`)).json();
      const text = (msg.Text || msg.HTML || "").replace(/<[^>]+>/g, " ");
      return { subject: msg.Subject, code: /\b(\d{6})\b/.exec(text)?.[1] };
    }
    await sleep(250);
  }
  return { subject: null, code: null };
}

async function otpFor(email) {
  const { data, error } = await admin.auth.admin.generateLink({ type: "magiclink", email });
  if (error) throw error;
  return data.properties.email_otp;
}

function subscribe(sb, topic, timeoutMs = 10000) {
  const ch = sb.channel(topic, { config: { private: true } });
  const messages = [];
  const waiters = [];
  ch.on("broadcast", { event: "changed" }, (msg) => {
    messages.push(msg.payload);
    while (waiters.length) waiters.shift()();
  });
  const ready = new Promise((res) => {
    const timer = setTimeout(() => res("TIMED_OUT"), timeoutMs);
    ch.subscribe((s, err) => {
      if (s === "SUBSCRIBED" || s === "CHANNEL_ERROR" || s === "TIMED_OUT" || s === "CLOSED") {
        clearTimeout(timer);
        res(err ? `${s}: ${err.message}` : s);
      }
    });
  });
  const next = (ms = 10000) =>
    new Promise((res) => {
      if (messages.length) return res(messages.shift());
      const timer = setTimeout(() => res(null), ms);
      waiters.push(() => {
        clearTimeout(timer);
        res(messages.shift());
      });
    });
  return { ch, ready, next };
}

async function invoke(sb, name, body) {
  const { data, error } = await sb.functions.invoke(name, { body });
  if (!error) return { status: 200, body: data };
  const res = error.context;
  if (res && typeof res.status === "number") {
    let parsed = null;
    try {
      parsed = await res.json();
    } catch { /* kein JSON */ }
    return { status: res.status, body: parsed };
  }
  return { status: 0, body: String(error) };
}

async function webhook(event, auth = `Bearer ${WEBHOOK_SECRET}`) {
  const res = await fetch(`${API}/functions/v1/revenuecat`, {
    method: "POST",
    headers: { "content-type": "application/json", ...(auth ? { authorization: auth } : {}) },
    body: JSON.stringify({ api_version: "1.0", event }),
  });
  return { status: res.status, body: await res.json().catch(() => null) };
}

const tag = `${Date.now()}-${randomBytes(3).toString("hex")}`;
const emailA = `it-${tag}-a@example.com`;
const emailB = `it-${tag}-b@example.com`;
const devA1 = client();
const devA2 = client();
const userB = client();
const idA1 = deviceId();
const idA2 = deviceId();
const idB = deviceId();
let uidA = null;
let uidB = null;

try {
  // --- Anmeldung -----------------------------------------------------------------------------
  const otp = await devA1.auth.signInWithOtp({ email: emailA, options: { shouldCreateUser: true } });
  check("request email code", !otp.error, otp.error?.message);
  const mail = await mailCode(emailA);
  check("code mail arrives with Ordo subject", mail.subject === "Your Ordo sign-in code", mail.subject);
  check("mail contains a 6-digit code", /^\d{6}$/.test(mail.code ?? ""), mail.code);
  const v1 = await devA1.auth.verifyOtp({ email: emailA, token: mail.code, type: "email" });
  check("verify email code", !v1.error && v1.data.session, v1.error?.message);
  uidA = v1.data.user?.id;

  const v2 = await devA2.auth.verifyOtp({ email: emailA, token: await otpFor(emailA), type: "email" });
  check("second device signs in to same account", !v2.error && v2.data.user?.id === uidA, v2.error?.message);

  const created = await admin.auth.admin.createUser({ email: emailB, email_confirm: true });
  check("admin creates user B", !created.error, created.error?.message);
  uidB = created.data.user?.id;
  const vb = await userB.auth.verifyOtp({ email: emailB, token: await otpFor(emailB), type: "email" });
  check("user B signs in", !vb.error, vb.error?.message);

  const prof = await admin.from("profiles").select("plan").in("user_id", [uidA, uidB]);
  check("profiles created by trigger", prof.data?.length === 2 && prof.data.every((p) => p.plan === "free"), prof.data);

  // --- sync_hello ------------------------------------------------------------------------------
  const h1 = await devA1.rpc("sync_hello", { p_device: idA1, p_name: "Mac", p_platform: "mac", p_version: "it" });
  check("hello device 1", !h1.error && h1.data.plan === "free", h1.error ?? h1.data);
  const h2 = await devA2.rpc("sync_hello", { p_device: idA2, p_name: "iPad", p_platform: "ipad", p_version: "it" });
  check("hello device 2 lists both devices", h2.data?.devices?.length === 2, h2.data);
  check("server_time is a number in ms", typeof h2.data?.server_time === "number" && Math.abs(h2.data.server_time - Date.now()) < 60000, h2.data?.server_time);
  const hb = await userB.rpc("sync_hello", { p_device: idB, p_name: "Mac B", p_platform: "mac", p_version: "it" });
  check("user B sees only own device", hb.data?.devices?.length === 1, hb.data);
  const badPlatform = await devA1.rpc("sync_hello", { p_device: idA1, p_name: "x", p_platform: "android", p_version: "it" });
  check("invalid platform → OR004 invalid_platform", badPlatform.error?.code === "OR004" && badPlatform.error?.message === "invalid_platform", badPlatform.error);

  // --- Realtime + Push/Pull --------------------------------------------------------------------
  await devA2.realtime.setAuth(v2.data.session.access_token);
  const subA2 = subscribe(devA2, `sync:${uidA}`);
  check("device 2 joins private channel sync:<uid>", (await subA2.ready) === "SUBSCRIBED");
  await userB.realtime.setAuth(vb.data.session.access_token);
  const spy = subscribe(userB, `sync:${uidA}`, 8000);
  const spyState = await spy.ready;
  check("user B cannot join sync:<uid of A>", spyState !== "SUBSCRIBED", spyState);

  const p1 = await devA1.rpc("sync_push", {
    p_device: idA1,
    p_records: [
      { collection: "done", key: "c1|t|2026-12-01", value: 1796079570330, hlc: hlc(idA1) },
      { collection: "event", key: "e1", value: { id: "e1", title: "Study group" }, hlc: hlc(idA1) },
    ],
  });
  check("push applied 2", !p1.error && p1.data.applied === 2 && p1.data.ignored === 0, p1.error ?? p1.data);
  const signal = await subA2.next();
  check("device 2 receives changed {device}", signal?.device === idA1, signal);
  check("user B received nothing", (await spy.next(1500)) === null);

  const pull = await devA2.rpc("sync_pull", { p_since: 0, p_limit: 1000 });
  check("device 2 pulls both records", pull.data?.records?.length === 2 && pull.data.more === false && pull.data.reset === false, pull.error ?? pull.data);
  const cursor = pull.data?.next;
  const stale = await devA2.rpc("sync_push", {
    p_device: idA2,
    p_records: [{ collection: "event", key: "e1", value: { id: "e1", title: "old" }, hlc: `0000000000000-0000-${idA2}` }],
  });
  check("older hlc ignored via API", stale.data?.applied === 0 && stale.data?.ignored === 1, stale.error ?? stale.data);
  const del = await devA2.rpc("sync_push", {
    p_device: idA2,
    p_records: [{ collection: "event", key: "e1", value: null, hlc: hlc(idA2, 5) }],
  });
  check("tombstone pushed", del.data?.applied === 1, del.error ?? del.data);
  const pull2 = await devA1.rpc("sync_pull", { p_since: cursor });
  check("pull after cursor returns only the tombstone",
    pull2.data?.records?.length === 1 && pull2.data.records[0].key === "e1" && pull2.data.records[0].value === null, pull2.data);
  const skew = await devA1.rpc("sync_push", {
    p_device: idA1,
    p_records: [{ collection: "done", key: "x", value: 1, hlc: hlc(idA1, 11 * 60 * 1000) }],
  });
  check("clock skew → code OR001, message clock_skew", skew.error?.code === "OR001" && skew.error?.message === "clock_skew", skew.error);
  const pullB = await userB.rpc("sync_pull", { p_since: 0 });
  check("user B pulls nothing of A", pullB.data?.records?.length === 0, pullB.data);
  const direct = await devA1.from("records").insert({ user_id: uidA, collection: "done", key: "y", value: 1, hlc: hlc(idA1), device_id: idA1 });
  check("direct insert into records refused", !!direct.error, direct);
  const readOwn = await devA1.from("records").select("key");
  check("user reads own records via REST", readOwn.data?.length === 2, readOwn.data);

  // --- Storage ---------------------------------------------------------------------------------
  const pdf = Buffer.concat([Buffer.from("%PDF-1.4\n"), randomBytes(2048), Buffer.from("\n%%EOF\n")]);
  const sha = createHash("sha256").update(pdf).digest("hex");
  const path = `${uidA}/${sha}.pdf`;
  const signedUp = await devA1.storage.from("sheets").createSignedUploadUrl(path);
  check("signed upload URL for own folder", !signedUp.error && signedUp.data?.signedUrl, signedUp.error?.message);
  const put = await fetch(signedUp.data.signedUrl, { method: "PUT", headers: { "content-type": "application/pdf" }, body: pdf });
  check("raw PUT upload to signed URL", put.ok, `${put.status} ${await put.clone().text()}`);
  const signedDown = await devA2.storage.from("sheets").createSignedUrl(path, 60);
  check("other device gets signed download URL", !signedDown.error, signedDown.error?.message);
  const got = Buffer.from(await (await fetch(signedDown.data.signedUrl)).arrayBuffer());
  check("downloaded bytes match (sha256)", createHash("sha256").update(got).digest("hex") === sha);
  const again = await devA1.storage.from("sheets").createSignedUploadUrl(path, { upsert: true });
  const put2 = await fetch(again.data?.signedUrl ?? `${API}/x`, { method: "PUT", headers: { "content-type": "application/pdf" }, body: pdf });
  check("same hash again with upsert works", put2.ok, put2.status);
  const txtUp = await devA1.storage.from("sheets").createSignedUploadUrl(`${uidA}/note.txt`);
  const putTxt = await fetch(txtUp.data.signedUrl, { method: "PUT", headers: { "content-type": "text/plain" }, body: "hello" });
  check("non-PDF upload rejected", !putTxt.ok, putTxt.status);
  const foreignDown = await userB.storage.from("sheets").createSignedUrl(path, 60);
  check("user B cannot sign A's file", !!foreignDown.error);
  const foreignUp = await userB.storage.from("sheets").createSignedUploadUrl(`${uidA}/evil.pdf`);
  check("user B cannot upload into A's folder", !!foreignUp.error);
  const second = await devA1.storage.from("sheets").upload(`${uidA}/sub/two.pdf`, pdf, { contentType: "application/pdf" });
  check("second file in subfolder", !second.error, second.error?.message);

  // --- KI und Plan -----------------------------------------------------------------------------
  const ask = { messages: [{ role: "user", content: "Hello" }] };
  const free = await invoke(devA1, "ai", ask);
  check("ai on free plan → 402 needs_plan", free.status === 402 && free.body?.error === "needs_plan", free);
  const anon = await invoke(client(), "ai", ask);
  check("ai without sign-in → 401", anon.status === 401, anon);
  check("webhook with wrong secret → 401", (await webhook({ type: "TEST" }, "Bearer nope")).status === 401);
  check("webhook without secret → 401", (await webhook({ type: "TEST" }, null)).status === 401);
  const test = await webhook({ type: "TEST", app_user_id: "x", event_timestamp_ms: Date.now() });
  check("webhook TEST event ignored", test.status === 200 && test.body?.result === "ignored", test);
  const rcAnon = await webhook({ type: "RENEWAL", app_user_id: "$RCAnonymousID:abc", expiration_at_ms: Date.now() + 864e5, event_timestamp_ms: Date.now() });
  check("webhook with non-UUID user → unknown_user", rcAnon.status === 200 && rcAnon.body?.result === "unknown_user", rcAnon);
  const rcGhost = await webhook({ type: "RENEWAL", app_user_id: "00000000-0000-4000-8000-000000000000", expiration_at_ms: Date.now() + 864e5, event_timestamp_ms: Date.now() });
  check("webhook with unknown UUID → unknown_user", rcGhost.body?.result === "unknown_user", rcGhost);
  const purchase = { type: "INITIAL_PURCHASE", id: `evt-${tag}`, app_user_id: uidA, expiration_at_ms: Date.now() + 30 * 864e5, event_timestamp_ms: Date.now() };
  const rc1 = await webhook(purchase);
  check("INITIAL_PURCHASE → applied", rc1.status === 200 && rc1.body?.result === "applied", rc1);
  const rc1b = await webhook(purchase);
  check("same event again is idempotent", rc1b.status === 200 && rc1b.body?.result === "applied", rc1b);
  const plus = await invoke(devA1, "ai", ask);
  check("ai on plus plan → mock answer", plus.status === 200 && plus.body?.mock === true && plus.body?.content?.[0]?.type === "text", plus);
  const badModel = await invoke(devA1, "ai", { ...ask, model: "claude-opus-5-5" });
  check("model outside allow list → 400", badModel.status === 400 && badModel.body?.detail === "model", badModel);
  const usage = await devA1.from("ai_usage").select("requests,input_tokens,output_tokens");
  check("usage counted once", usage.data?.length === 1 && usage.data[0].requests === 1 && usage.data[0].output_tokens === 8, usage.data);
  const hPlus = await devA1.rpc("sync_hello", { p_device: idA1, p_name: "Mac", p_platform: "mac", p_version: "it" });
  check("hello reports plus", hPlus.data?.plan === "plus" && !!hPlus.data.plan_until, hPlus.data);
  const cors = await fetch(`${API}/functions/v1/ai`, {
    method: "POST",
    headers: { origin: "capacitor://localhost", authorization: `Bearer ${v1.data.session.access_token}`, apikey: PUBLIC_KEY, "content-type": "application/json" },
    body: JSON.stringify(ask),
  });
  const acao = cors.headers.get("access-control-allow-origin");
  check("CORS header on response for capacitor://localhost", acao === "capacitor://localhost" || acao === "*", acao);
  const rcExp = await webhook({ type: "EXPIRATION", app_user_id: uidA, expiration_at_ms: Date.now(), event_timestamp_ms: Date.now() + 1000 });
  check("EXPIRATION → applied", rcExp.body?.result === "applied", rcExp);
  const expired = await invoke(devA1, "ai", ask);
  check("ai after expiration → needs_plan", expired.status === 402, expired);

  // --- Konto löschen ---------------------------------------------------------------------------
  const gone = await invoke(devA1, "account-delete", {});
  check("account-delete → ok", gone.status === 200 && gone.body?.ok === true && gone.body.files === 2, gone);
  const lookup = await admin.auth.admin.getUserById(uidA);
  check("auth user removed", !!lookup.error || !lookup.data?.user, lookup.data);
  const left = await Promise.all(["records", "devices", "profiles", "ai_usage"].map((t) =>
    admin.from(t).select("*", { count: "exact", head: true }).eq("user_id", uidA)));
  check("records/devices/profile/usage removed", left.every((r) => r.count === 0), left.map((r) => r.count));
  const files = await admin.storage.from("sheets").list(uidA);
  const sub = await admin.storage.from("sheets").list(`${uidA}/sub`);
  check("storage folder empty", files.data?.length === 0 && sub.data?.length === 0, [files.data, sub.data]);
  const after = await devA2.rpc("sync_push", { p_device: idA2, p_records: [{ collection: "done", key: "z", value: 1, hlc: hlc(idA2) }] });
  check("old token after delete → not_signed_in", after.error?.message === "not_signed_in", after.error);
  const refresh = await devA2.auth.refreshSession();
  check("refresh after delete fails", !!refresh.error);
  uidA = null;

  await devA2.removeAllChannels();
  await userB.removeAllChannels();
} catch (err) {
  failed++;
  console.log("FAIL unexpected error:", err);
} finally {
  for (const uid of [uidA, uidB]) if (uid) await admin.auth.admin.deleteUser(uid);
  for (const sb of [devA1, devA2, userB]) sb.realtime.disconnect();
}

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);

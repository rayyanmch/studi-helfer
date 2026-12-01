// Integrationstest Nutzungsstatistik (docs/telemetry.md) gegen das laufende lokale Supabase:
// Edge Functions „events“ (POST/DELETE) und „latest“, Schemas telemetry/stats nicht über die API.
//
//   supabase start
//   supabase functions serve --env-file <datei>
//   node --env-file=<datei> supabase/tests/telemetry.integration.mjs
//
// <datei> (außerhalb des Repos) braucht für „latest“ zusätzlich:
//   LATEST_JSON_URL=http://host.docker.internal:54390/latest.json   (dieser Test startet dort einen Server)
//   LATEST_CACHE_SECONDS=2                                          (kurzer Zwischenspeicher, sonst 5 min)
// Die Datenbank prüft der Test über psql im Container (telemetry ist absichtlich nicht über die API erreichbar).
// Seine Zeilen räumt er am Ende wieder weg.
import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import http from "node:http";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createClient } from "../../web/node_modules/@supabase/supabase-js/dist/index.mjs";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const status = JSON.parse(execFileSync("supabase", ["status", "-o", "json"], { cwd: repo, encoding: "utf8" }));
const API = status.API_URL;
const PUBLIC_KEY = status.PUBLISHABLE_KEY ?? status.ANON_KEY;
const SECRET_KEY = status.SECRET_KEY ?? status.SERVICE_ROLE_KEY;
const projectId = /"project_id"\s*:\s*"([^"]+)"/.exec(readFileSync(resolve(repo, "supabase/config.jsonc"), "utf8"))?.[1];
const DB_CONTAINER = process.env.SUPABASE_DB_CONTAINER || `supabase_db_${projectId}`;
const LATEST_URL = process.env.LATEST_JSON_URL;
if (!LATEST_URL) throw new Error("LATEST_JSON_URL fehlt (z. B. http://host.docker.internal:54390/latest.json in der env-Datei)");
const TTL_S = Number(process.env.LATEST_CACHE_SECONDS) || 300;

let passed = 0;
let failed = 0;
let skipped = 0;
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
function skip(name, why) {
  skipped++;
  console.log(`skip ${name} (${why})`);
}

/** Zeilen einer Abfrage als JSON (psql im DB-Container). */
function rows(query) {
  const out = execFileSync("docker", ["exec", "-i", DB_CONTAINER, "psql", "-U", "postgres", "-At", "-q", "-v", "ON_ERROR_STOP=1"], {
    input: `select coalesce(json_agg(t), '[]') from (${query}) t;`,
    encoding: "utf8",
  });
  return JSON.parse(out.trim());
}
function run(statements) {
  execFileSync("docker", ["exec", "-i", DB_CONTAINER, "psql", "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1"], { input: statements, encoding: "utf8" });
}
const lit = (s) => `'${String(s).replace(/'/g, "''")}'`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Kopfzeilen, die nirgends gespeichert werden dürfen
const tag = `${Date.now().toString(36)}${randomBytes(2).toString("hex")}`;
const VERSION = `it-${tag}`;
const PROBE = { "user-agent": `ordo-it-ua-${tag}`, "x-forwarded-for": "203.0.113.77", "x-real-ip": "203.0.113.77" };

async function call(method, path, body, headers = {}) {
  const res = await fetch(`${API}/functions/v1/${path}`, {
    method,
    headers: { ...PROBE, ...(body !== undefined ? { "content-type": "application/json" } : {}), ...headers },
    body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
  });
  const text = await res.text();
  let json = null;
  try {
    json = JSON.parse(text);
  } catch { /* kein JSON */ }
  return { status: res.status, headers: res.headers, text, json };
}

// Ersatz für GitHub: Weiterleitung wie beim Release-Download, dann die Datei
const up = new URL(LATEST_URL);
const upstream = { status: 200, body: "{}", hits: 0 };
const server = http.createServer((req, res) => {
  if (req.url === up.pathname) {
    res.writeHead(302, { location: `/download${up.pathname}` });
    return res.end();
  }
  if (req.url === `/download${up.pathname}`) {
    upstream.hits++;
    res.writeHead(upstream.status, { "content-type": "application/octet-stream" });
    return res.end(upstream.status === 200 ? upstream.body : "Not Found");
  }
  res.writeHead(404);
  res.end();
});
await new Promise((r) => server.listen(Number(up.port || 80), "127.0.0.1", r));

const iso = (offsetMs = 0) => new Date(Date.now() + offsetMs).toISOString();
const DAY = 24 * 60 * 60 * 1000;
const app = { version: VERSION, platform: "mac", os: "macos-27.2", uni: "uni-koeln" };
const idA = randomUUID();
const idB = randomUUID();
const idC = randomUUID();

try {
  // --- nicht über die API erreichbar ------------------------------------------------------------
  for (const [schema, table] of [["telemetry", "events"], ["stats", "active_devices"]]) {
    const res = await fetch(`${API}/rest/v1/${table}?select=*`, {
      headers: { apikey: SECRET_KEY, authorization: `Bearer ${SECRET_KEY}`, "accept-profile": schema },
    });
    const body = await res.json().catch(() => null);
    check(`schema ${schema} not exposed via REST (even with secret key)`, res.status === 406 && body?.code === "PGRST106", { status: res.status, body });
  }
  const anon = createClient(API, PUBLIC_KEY, { auth: { persistSession: false } });
  const anonRpc = await anon.rpc("telemetry_ingest", { p_install: idA, p_app: { platform: "mac" }, p_events: [] });
  check("anon cannot call telemetry_ingest via REST", anonRpc.error?.code === "42501", anonRpc.error);

  // --- POST /events ---------------------------------------------------------------------------
  const r1 = await call("POST", "events", {
    installId: idA.toUpperCase(),
    app,
    events: [
      { kind: "ping", at: iso() },
      { kind: "view", at: iso(), props: { name: "mail", path: "/Users/x/Uni" } },
      { kind: "sync", at: Date.now(), props: { result: "ok", seconds: 12.5, files: 3, trigger: "manual", code: "Bad Word", extra: 1 } },
      { kind: "view", at: iso(), props: { name: "BWL Klausur" } },
      { kind: "ping", at: iso(-DAY) },
      { kind: "search", at: iso(), props: { q: "klausur" } },
      { kind: "__proto__", at: iso() },
      { kind: "ping", at: iso(-8 * DAY) },
      { kind: "ping", at: iso(60 * 60 * 1000) },
      { kind: "ping", at: "yesterday" },
      "nonsense",
    ],
  }, { origin: "capacitor://localhost" });
  check("POST events → 200 { ok: true, accepted: 5 }", r1.status === 200 && r1.json?.ok === true && r1.json.accepted === 5, r1.json ?? r1.text);
  const acao = r1.headers.get("access-control-allow-origin");
  check("CORS header for capacitor://localhost", acao === "capacitor://localhost" || acao === "*", acao);
  const storedA = rows(`select kind, props, platform, app_version from telemetry.events where install_id = ${lit(idA)} order by id`);
  check("stored: only allowed kinds and properties",
    JSON.stringify(storedA.map((e) => [e.kind, e.props])) === JSON.stringify([
      ["ping", {}],
      ["view", { name: "mail" }],
      ["sync", { files: 3, result: "ok", seconds: 12.5, trigger: "manual" }],
      ["view", {}],
      ["ping", {}],
    ]) && storedA.every((e) => e.platform === "mac" && e.app_version === VERSION), storedA);
  const instA = rows(`select first_day, last_day, platform, app_version, os, uni from telemetry.installs where install_id = ${lit(idA)}`);
  check("install row with app info, first_day = yesterday",
    instA.length === 1 && instA[0].os === "macos-27.2" && instA[0].uni === "uni-koeln" &&
      instA[0].first_day === iso(-DAY).slice(0, 10) && instA[0].last_day === iso().slice(0, 10), instA);

  const r2 = await call("POST", "events", { installId: idB, app, events: [{ kind: "search", at: iso() }, { kind: "view", at: iso(-30 * DAY) }] });
  check("only invalid events → accepted 0", r2.status === 200 && r2.json?.accepted === 0, r2.json);
  check("no install row without accepted events", rows(`select 1 from telemetry.installs where install_id = ${lit(idB)}`).length === 0);

  const bad = [
    ["installId not a UUID → 400 install_id", { installId: "not-a-uuid", app, events: [] }, 400, "install_id"],
    ["installId UUID v1 → 400 install_id", { installId: "6ba7b810-9dad-11d1-80b4-00c04fd430c8", app, events: [] }, 400, "install_id"],
    ["platform android → 400 platform", { installId: idB, app: { ...app, platform: "android" }, events: [] }, 400, "platform"],
    ["missing app → 400 app", { installId: idB, events: [] }, 400, "app"],
    ["101 events → 400 too_many", { installId: idB, app, events: Array.from({ length: 101 }, () => ({ kind: "ping", at: iso() })) }, 400, "too_many"],
    ["broken JSON → 400 json", "{", 400, "json"],
    ["body over 64 KB → 413 too_large", { installId: idB, app, events: [], pad: "x".repeat(70 * 1024) }, 413, null],
  ];
  for (const [name, body, code, detail] of bad) {
    const r = await call("POST", "events", body);
    check(name, r.status === code && (detail === null ? r.json?.error === "too_large" : r.json?.detail === detail), { status: r.status, body: r.json });
  }
  const get = await call("GET", "events");
  check("GET events → 405", get.status === 405, get.status);

  // Tageslimit: 20 × 100 Ereignisse, dann ist Schluss
  const views = ["today", "calendar", "new", "courses", "course", "mail", "study", "progress", "places", "mensa", "search", "settings"];
  let sum = 0;
  for (let i = 0; i < 20; i++) {
    const r = await call("POST", "events", {
      installId: idC,
      app,
      events: Array.from({ length: 100 }, (_, j) => ({ kind: "view", at: iso(), props: { name: views[(i + j) % views.length] } })),
    });
    sum += r.json?.accepted ?? 0;
  }
  check("2000 events in one day accepted", sum === 2000, sum);
  const limited = await call("POST", "events", { installId: idC, app, events: [{ kind: "ping", at: iso() }] });
  check("event 2001 → 429 rate_limited", limited.status === 429 && limited.json?.error === "rate_limited", limited);
  check("rate-limited call stored nothing",
    rows(`select count(*)::int n from telemetry.events where install_id = ${lit(idC)}`)[0].n === 2000);

  const pre = await fetch(`${API}/functions/v1/events`, {
    method: "OPTIONS",
    headers: { origin: "capacitor://localhost", "access-control-request-method": "DELETE", "access-control-request-headers": "content-type" },
  });
  check("preflight allows DELETE", pre.ok && /DELETE/i.test(pre.headers.get("access-control-allow-methods") ?? ""),
    { status: pre.status, methods: pre.headers.get("access-control-allow-methods") });

  // --- GET /latest ----------------------------------------------------------------------------
  const counted = () => rows(`select coalesce(sum(count), 0)::int n from telemetry.update_checks
                              where platform = 'mac' and channel = 'latest' and app_version = ${lit(VERSION)}`)[0].n;
  const latestPath = `latest?platform=mac&channel=latest&version=${encodeURIComponent(`It-${tag}!`)}`;
  const shortTtl = TTL_S <= 10;
  if (shortTtl) await sleep(TTL_S * 1000 + 300); // Zwischenspeicher früherer Läufe abgelaufen
  const bodyA = `{\n  "commit": "${tag}a",\n  "zip": "Ordo-arm64.zip",\n  "size": 123\n}\n`;
  const bodyB = `{"commit":"${tag}b","zip":"Ordo-arm64.zip","size":456}`;
  upstream.body = bodyA;
  const hits0 = upstream.hits;
  const l1 = await call("GET", latestPath);
  check("latest → 200 with the upstream file unchanged (after redirect)", l1.status === 200 && l1.text === bodyA, { status: l1.status, text: l1.text });
  check("latest headers: application/json, no-store",
    l1.headers.get("content-type") === "application/json" && l1.headers.get("cache-control") === "no-store",
    { type: l1.headers.get("content-type"), cache: l1.headers.get("cache-control") });
  check("latest counted once (version cut to allowed characters)", counted() === 1, counted());
  const l2 = await call("GET", latestPath);
  check("second request served from cache", l2.status === 200 && l2.text === bodyA && upstream.hits - hits0 === 1, { hits: upstream.hits - hits0 });
  check("second request counted once more", counted() === 2, counted());
  let requests = 2;
  if (shortTtl) {
    upstream.body = bodyB;
    await sleep(TTL_S * 1000 + 300);
    const l3 = await call("GET", latestPath);
    requests++;
    check("after the cache time the new file is served", l3.status === 200 && l3.text === bodyB, l3.text);
    upstream.status = 500;
    await sleep(TTL_S * 1000 + 300);
    const l4 = await call("GET", latestPath);
    requests++;
    check("upstream error → 502 { error: upstream }", l4.status === 502 && l4.json?.error === "upstream", { status: l4.status, body: l4.text });
    upstream.status = 200;
  } else {
    skip("cache expiry and 502", `LATEST_CACHE_SECONDS=${TTL_S} is too long for the test`);
  }
  check("every request counted exactly once (also on 502)", counted() === requests, { counted: counted(), requests });
  const post = await call("POST", "latest", {});
  check("POST latest → 405", post.status === 405, post.status);

  // --- nirgends IP, User-Agent oder Header ------------------------------------------------------
  const columns = rows(`select table_name, column_name from information_schema.columns
                        where table_schema = 'telemetry' order by table_name, ordinal_position`);
  const expected = {
    daily: "day,kind,platform,app_version,events,installs",
    events: "id,install_id,day,at,kind,props,platform,app_version",
    installs: "install_id,first_day,last_day,platform,app_version,os,uni",
    update_checks: "hour,platform,channel,app_version,count",
    usage_daily: "day,platform,app_version,devices_1d,devices_7d,devices_30d,accounts_1d,accounts_7d,accounts_30d",
  };
  const actual = {};
  for (const c of columns) (actual[c.table_name] ??= []).push(c.column_name);
  check("telemetry tables have exactly the contract columns",
    JSON.stringify(Object.fromEntries(Object.entries(actual).map(([t, cs]) => [t, cs.join(",")]))) === JSON.stringify(expected), actual);
  const leaks = rows(`select x.t, x.s from (
      select 'events' t, e::text s from telemetry.events e
      union all select 'installs', i::text from telemetry.installs i
      union all select 'update_checks', u::text from telemetry.update_checks u
      union all select 'daily', d::text from telemetry.daily d
      union all select 'usage_daily', u::text from telemetry.usage_daily u) x
    where x.s ~* '203\\.0\\.113|ordo-it-ua|undici|mozilla|host\\.docker|127\\.0\\.0\\.1|\\m\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}\\M'`);
  check("no IP, user agent or header value in any telemetry row", leaks.length === 0, leaks.slice(0, 5));

  // --- DELETE /events -------------------------------------------------------------------------
  run("select private.telemetry_rollup();"); // wie der nächtliche Job: gestern wird zur Tagessumme
  const dailyBefore = rows(`select day, kind, events, installs from telemetry.daily where app_version = ${lit(VERSION)} order by day, kind`);
  check("rollup put yesterday's ping into daily", dailyBefore.length === 1 && dailyBefore[0].kind === "ping" && dailyBefore[0].events === 1, dailyBefore);
  const d1 = await call("DELETE", "events", { installId: idA }, { origin: "capacitor://localhost" });
  check("DELETE events → 200 { ok: true, deleted: 5 }", d1.status === 200 && d1.json?.ok === true && d1.json.deleted === 5, d1.json ?? d1.text);
  check("install and events of the id are gone",
    rows(`select 1 from telemetry.installs where install_id = ${lit(idA)} union all
          select 1 from telemetry.events where install_id = ${lit(idA)}`).length === 0);
  const dailyAfter = rows(`select day, kind, events, installs from telemetry.daily where app_version = ${lit(VERSION)} order by day, kind`);
  check("daily sums stay", JSON.stringify(dailyAfter) === JSON.stringify(dailyBefore), dailyAfter);
  const d2 = await call("DELETE", "events", { installId: idC });
  check("DELETE id with 2000 events → deleted 2000", d2.json?.deleted === 2000, d2.json);
  const d3 = await call("DELETE", "events", { installId: randomUUID() });
  check("DELETE unknown id → deleted 0", d3.status === 200 && d3.json?.ok === true && d3.json.deleted === 0, d3.json);
  const d4 = await call("DELETE", "events", { installId: "x" });
  check("DELETE invalid id → 400", d4.status === 400 && d4.json?.error === "bad_request", d4.json);
} catch (err) {
  failed++;
  console.log("FAIL unexpected error:", err);
} finally {
  try {
    run(`delete from telemetry.installs where install_id in (${[idA, idB, idC].map(lit).join(", ")});
         delete from telemetry.update_checks where app_version = ${lit(VERSION)};
         delete from telemetry.daily where app_version = ${lit(VERSION)};`);
  } catch (err) {
    console.log("cleanup failed:", err.message);
  }
  server.close();
}

console.log(`\n${passed} passed, ${failed} failed${skipped ? `, ${skipped} skipped` : ""}`);
process.exit(failed ? 1 : 0);

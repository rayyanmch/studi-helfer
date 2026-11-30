// Integrationstest gegen das laufende lokale Supabase: echte RPCs, Realtime und Storage, drei Geräte eines Nutzers.
//   supabase start   (im Repo; Schlüssel kommen zur Laufzeit aus `supabase status -o json`)
//   node --test "web/src/lib/sync/test/*.test.ts"
// Läuft Supabase nicht oder fehlen die RPCs (sync_push), wird der Test mit Hinweis übersprungen.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { register } from "node:module";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import type { SyncBackendApi } from "../../desktop";

register("./resolve.mjs", import.meta.url);
const sim = await import("./sim");
const { supabaseRemote } = await import("../remote");
const { SyncEngine, TEXT } = await import("../engine");
const { memoryMeta } = await import("../meta");
const { FakeBackend, MemStorage, semantic, rng, makeAnalysis, makeSheet, makeEvent, sha256, fileData } = sim;

const REPO = fileURLToPath(new URL("../../../../../", import.meta.url));
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ Ist das lokale Supabase da?

type Status = { API_URL: string; PUBLISHABLE_KEY?: string; ANON_KEY?: string; SECRET_KEY?: string; SERVICE_ROLE_KEY?: string };
let status: Status | null = null;
let skip: string | false = false;
try {
  status = JSON.parse(execFileSync("supabase", ["status", "-o", "json"], { cwd: REPO, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 30_000 }));
} catch {
  skip = "local Supabase is not running (supabase start)";
}
const opts = { auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false } };
const PUBLIC = status?.PUBLISHABLE_KEY ?? status?.ANON_KEY ?? "";
const admin: SupabaseClient | null = status ? createClient(status.API_URL, status.SECRET_KEY ?? status.SERVICE_ROLE_KEY ?? "", opts) : null;

const email = `sync-it-${Date.now()}-${randomBytes(3).toString("hex")}@example.com`;
const password = randomBytes(18).toString("base64url");
let userId = "";

if (!skip && admin) {
  try {
    const { data, error } = await admin.auth.admin.createUser({ email, password, email_confirm: true });
    if (error) throw error;
    userId = data.user.id;
    const probe = await signedIn();
    const r = await probe.rpc("sync_push", { p_device: "probeprobe01", p_records: [] });
    if (r.error && (r.error.code === "PGRST202" || /not find|does not exist/i.test(r.error.message))) skip = "server RPC sync_push is missing (migrations not applied yet)";
    else if (r.error) skip = `sync_push failed: ${r.error.message}`;
  } catch (e) {
    skip = `local Supabase not usable: ${(e as Error).message}`;
  }
}
if (skip) console.log(`[integration] skipped: ${skip}`);

async function signedIn(): Promise<SupabaseClient> {
  const c = createClient(status!.API_URL, PUBLIC, opts);
  const { error } = await c.auth.signInWithPassword({ email, password });
  if (error) throw error;
  return c;
}

// ------------------------------------------------------------------ Geräte mit echtem Server, Dateien im Speicher

/** Backend wie FakeBackend, aber PDFs gehen per fetch an die echten signierten Adressen (wie sync-files.js). */
class HttpBackend extends FakeBackend {
  async blobUpload(ref: { kind: "sheet"; id: string }, url: string): ReturnType<SyncBackendApi["blobUpload"]> {
    const s = (this.get("study/sheets.json").sheets as Record<string, unknown>[]).find((x) => x.id === ref.id);
    const content = s && typeof s.pdf === "string" ? this.pdfs.get(s.pdf) : undefined;
    if (!s || content === undefined) return { ok: false as const, code: "invalid" as const, message: "no pdf" };
    const res = await fetch(url, { method: "PUT", headers: { "content-type": "application/pdf" }, body: content });
    if (!res.ok) return { ok: false as const, code: "internal" as const, message: `upload ${res.status} ${await res.text()}` };
    return { ok: true as const, sha: sha256(content), size: content.length };
  }
  async blobDownload(ref: { kind: "sheet"; id: string }, url: string, sha: string): ReturnType<SyncBackendApi["blobDownload"]> {
    const res = await fetch(url);
    if (!res.ok) return { ok: false as const, code: "internal" as const, message: `download ${res.status}` };
    const content = await res.text();
    if (sha256(content) !== sha) return { ok: false as const, code: "invalid" as const, message: "damaged" };
    const data = this.get("study/sheets.json");
    const s = (data.sheets as Record<string, unknown>[]).find((x) => x.id === ref.id)!;
    const path = `/Uni/Study sheets/${String(s.title)}.pdf`;
    this.pdfs.set(path, content);
    Object.assign(s, { pdf: path, pdfSha: sha, pdfSize: content.length });
    this.write("study/sheets.json", data);
    return { ok: true as const, path };
  }
}

interface Dev {
  name: string;
  client: SupabaseClient;
  backend: HttpBackend;
  storage: InstanceType<typeof MemStorage>;
  engine: InstanceType<typeof SyncEngine>;
  offset: number;
}

async function device(name: string, prepare?: (d: Dev) => void): Promise<Dev> {
  const client = await signedIn();
  const d = { name, client, backend: new HttpBackend(new sim.FakeServer()), storage: new MemStorage(), offset: 0 } as Dev;
  prepare?.(d);
  d.engine = new SyncEngine({
    store: memoryMeta(),
    remote: supabaseRemote(client),
    backend: d.backend,
    storage: d.storage,
    device: { name, platform: "mac", version: "it" },
    now: () => Date.now() + d.offset,
  });
  await d.engine.open();
  await d.engine.setUser({ id: userId, email });
  return d;
}

async function cycleAll(list: Dev[], rounds = 3) {
  for (let i = 0; i < rounds; i++)
    for (const d of list) assert.ok(await d.engine.cycle(), `${d.name}: ${d.engine.status.error}`);
}

const sem = (d: Dev) => semantic({ backend: d.backend, storage: d.storage, engine: d.engine } as unknown as Parameters<typeof semantic>[0]);

// ------------------------------------------------------------------ Test

test("integration: three devices against local Supabase (RPCs, Realtime, Storage)", { skip, timeout: 120_000 }, async (t) => {
  const r = rng(42);
  // C hat schon Daten, bevor es sich anmeldet (erste Übernahme gegen einen gefüllten Server)
  const [a, b] = [await device("Mac"), await device("iPad")];
  t.after(async () => {
    for (const d of [a, b]) await d.client.removeAllChannels();
    const files = await admin!.storage.from("sheets").list(userId);
    if (files.data?.length) await admin!.storage.from("sheets").remove(files.data.map((f) => `${userId}/${f.name}`));
    await admin!.auth.admin.deleteUser(userId);
  });

  // Realtime: B hört mit
  const signals: (string | null)[] = [];
  let live = false;
  const stop = b.engine.listen(
    (dev) => signals.push(dev),
    (l) => (live = l),
  );
  for (let i = 0; i < 40 && !live; i++) await sleep(250);
  assert.ok(live, "realtime channel subscribed");

  // Mac: Änderungen in jeder Art
  a.backend.toggleDone("crs-1|homework 3|2026-12-07");
  a.backend.saveEvent(makeEvent("ev-int001", "   Study   group  "), true); // ungesäubert → kein Echo erlaubt
  a.backend.setHidden("sess|mod-crs-1001|lecture|3|10:00", true);
  a.backend.setSlot("mod-crs-1002", "exercise|0|12:00|", true);
  a.backend.rename("mod-crs-1001", "Stats I");
  a.backend.color("mod-crs-1001", "teal");
  a.backend.addCalendar("cal-it1", "https://example.org/t.ics", "Timetable");
  a.backend.markSeen(["crs-1:Week 3/Slides 03.pdf"]);
  a.backend.review("0123456789abcdef:0", true);
  for (let i = 0; i < 30; i++) a.backend.saveAnalysis(sha256(`it-${i}`), makeAnalysis(r));
  a.backend.saveSheet(makeSheet(r, "s-int-1", "W2 sheet"), "%PDF-1.4 integration one");
  a.backend.glossaryAdd("mod-crs-1001", { id: "g1", kind: "term", term: "Demand", definition: "…", note: "", at: 1 });
  a.backend.weekTitle("mod-crs-1001", { sig: "s1", titles: { w1: "Intro" }, at: 2 });
  a.backend.setCourses([{ id: "crs-1", kind: "crs", refId: "1", title: "[WS26/27] Stats", selected: true, videos: false, folder: "Stats" }]);
  a.storage.setItem("studi.calMode", "month");
  a.storage.setItem("studi.docTypes", JSON.stringify({ "crs-1:a.pdf": "solution" }));
  assert.ok(await a.engine.cycle(), a.engine.status.error);
  assert.equal(a.engine.status.pending, 0);
  for (let i = 0; i < 40 && !signals.length; i++) await sleep(250);
  assert.ok(signals.includes(a.engine.device), "B got the realtime signal with A's device id");

  const c = await device("Second Mac", (d) => {
    d.backend.toggleDone("only-on-c");
    d.backend.rename("mod-crs-1001", "Local name loses");
    d.storage.setItem("studi.calMode", "week");
  });
  await cycleAll([a, b, c]);
  const [sa, sb, sc] = await Promise.all([a, b, c].map(sem));
  assert.equal(sb, sa, "iPad equals Mac");
  assert.equal(sc, sa, "second Mac equals Mac");
  const cfg = (await fileData(c.backend, "config.json")) as { modules: Record<string, { name: string }>; courses: unknown[] };
  assert.equal(cfg.modules["mod-crs-1001"].name, "Stats I", "first takeover: server wins");
  assert.deepEqual(cfg.courses, [], "course never written");
  assert.deepEqual(c.engine.remoteCourses()["crs-1"], { selected: true, videos: false, title: "[WS26/27] Stats" });
  assert.ok("only-on-c" in ((await fileData(b.backend, "deadlines-done.json")) as { done: object }).done, "C's own key reached B");
  await a.engine.cycle(true); // Geräteliste neu (wie „Sync now“)
  assert.equal(a.engine.status.devices.length, 3, "three devices listed");
  assert.ok(a.engine.status.devices.some((d) => d.current && d.id === a.engine.device));

  // Echo-Freiheit: zwei weitere Runden ohne Push
  const before = await countRecords();
  const seqBefore = await maxSeq();
  await cycleAll([a, b, c], 2);
  assert.equal(await maxSeq(), seqBefore, "no pushes after convergence (seq unchanged)");
  assert.equal(await countRecords(), before);

  // Storage: PDF einmal hochgeladen, auf Abruf geladen, beim Löschen weg
  const listed = await admin!.storage.from("sheets").list(userId);
  assert.equal(listed.data?.length, 1, "one PDF in storage");
  const got = await b.engine.fetchSheet("s-int-1");
  assert.ok(got.ok, JSON.stringify(got));
  assert.equal(b.backend.pdfs.get((got as { path: string }).path), "%PDF-1.4 integration one");
  a.backend.deleteSheet("s-int-1");
  await cycleAll([a, b, c], 2);
  assert.equal((await admin!.storage.from("sheets").list(userId)).data?.length, 0, "last reference gone → PDF deleted");

  // Uhr 3 h vor: der echte Server lehnt ab, Hinweis im Status, nichts geht verloren
  c.offset = 3 * 3600_000;
  c.backend.toggleDone("skewed-change");
  await c.engine.cycle();
  await c.engine.cycle();
  assert.equal(c.engine.status.error, TEXT.clock);
  assert.equal(c.engine.status.pending, 1);
  c.offset = 0;
  await cycleAll([a, b, c], 2);
  assert.ok("skewed-change" in ((await fileData(a.backend, "deadlines-done.json")) as { done: object }).done);

  // Gerät vergessen
  await a.engine.forgetDevice(c.engine.device);
  assert.ok(!a.engine.status.devices.some((d) => d.id === c.engine.device));
  stop();
  t.diagnostic(`records on server: ${await countRecords()}, devices: ${a.engine.status.devices.length}`);
});

async function countRecords() {
  const { count } = await admin!.from("records").select("*", { count: "exact", head: true }).eq("user_id", userId);
  return count ?? 0;
}

async function maxSeq() {
  const { data } = await admin!.from("records").select("seq").eq("user_id", userId).order("seq", { ascending: false }).limit(1);
  return Number(data?.[0]?.seq ?? 0);
}

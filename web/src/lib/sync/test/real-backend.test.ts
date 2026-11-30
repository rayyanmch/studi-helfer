// Abgleich gegen das echte Backend der Mac-App (desktop/lib/sync-files.js mit backend.js, echte Regeln und Säubern).
// Jedes Gerät bekommt einen eigenen Datenordner unter $TMPDIR und eine eigene Instanz der Module.
//   node --test "web/src/lib/sync/test/*.test.ts"

import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire, register } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

register("./resolve.mjs", import.meta.url);
const sim = await import("./sim");
const { Device, FakeServer, fakeFetch, settle, semantic, rng, makeAnalysis, makeSheet, makeEvent, sha256, localDay } = sim;
import type { SyncBackendApi } from "../../desktop";

const require = createRequire(import.meta.url);
const REPO = fileURLToPath(new URL("../../../../../", import.meta.url));

type Real = {
  api: SyncBackendApi & { patches: number };
  be: Record<string, (...a: unknown[]) => unknown>;
  dir: string;
  uni: string;
};

/** Eigene Modul-Instanz mit eigenem Datenordner (DATA_DIR wird beim Laden von backend.js gelesen). */
function realBackend(server: InstanceType<typeof FakeServer>): Real {
  const dir = mkdtempSync(join(tmpdir(), "ordo-sync-test-"));
  for (const k of Object.keys(require.cache)) if (k.includes(`${REPO}desktop/lib/`)) delete require.cache[k];
  process.env.STUDI_DATA_DIR = dir;
  const sf = require(join(REPO, "desktop/lib/sync-files.js"));
  const be = require(join(REPO, "desktop/lib/backend.js"));
  const uni = join(dir, "Uni");
  mkdirSync(join(uni, "Study sheets"), { recursive: true });
  be.saveConfig({ ...be.loadConfig(), targetDir: uni, schedule: { enabled: false, time: "07:00" } });
  const raw = sf.createSyncFiles({ fetchImpl: fakeFetch(server) });
  const api = {
    patches: 0,
    stamps: async () => raw.stamps(),
    read: async (f: string) => raw.read(f),
    patch: async (f: string, ops: unknown[]) => {
      const r = raw.patch(f, ops);
      if (r.ok && r.applied) api.patches += 1;
      return r;
    },
    blobInfo: async (ref: unknown) => raw.blobInfo(ref),
    blobUpload: (ref: unknown, url: string) => raw.blobUpload(ref, url),
    blobDownload: (ref: unknown, url: string, sha: string) => raw.blobDownload(ref, url, sha),
  } as unknown as Real["api"];
  return { api, be, dir, uni };
}

// Nutzeraktionen wie in der App: backend.js für Fristen/Termine/Module, study.js schreibt seine Dateien direkt
function study(r: Real, file: string, fn: (d: Record<string, unknown>) => void, empty: Record<string, unknown> = {}) {
  const p = join(r.dir, "study", file);
  mkdirSync(join(r.dir, "study"), { recursive: true });
  let d: Record<string, unknown>;
  try {
    d = JSON.parse(readFileSync(p, "utf8"));
  } catch {
    d = empty;
  }
  fn(d);
  writeFileSync(p, JSON.stringify(d));
}

function review(r: Real, cardId: string) {
  const day = localDay();
  let fresh = false;
  study(r, "cards.json", (d) => {
    const cur = (d[cardId] ?? { box: 0, reviews: 0 }) as { box: number; reviews: number };
    fresh = !cur.box;
    d[cardId] = { ...cur, box: Math.min(5, Math.max(1, cur.box) + 1), due: day, reviews: cur.reviews + 1 };
  });
  study(
    r,
    "log.json",
    (d) => {
      const days = (d.days ?? {}) as Record<string, number>;
      days[day] = (days[day] ?? 0) + 1;
      d.days = days;
      if (fresh) d.newDays = { ...((d.newDays as object) ?? {}), [day]: (((d.newDays as Record<string, number>) ?? {})[day] ?? 0) + 1 };
    },
    { days: {} },
  );
}

function addSheet(r: Real, sheet: Record<string, unknown>, pdf: string) {
  const path = join(r.uni, "Study sheets", `${String(sheet.title)}.pdf`);
  writeFileSync(path, pdf);
  study(r, "sheets.json", (d) => (d.sheets = [{ ...sheet, pdf: path }, ...((d.sheets as object[]) ?? [])]), { sheets: [] });
}

async function setup(n: number) {
  const server = new FakeServer();
  const reals: Real[] = [];
  const list: InstanceType<typeof Device>[] = [];
  for (let i = 0; i < n; i++) {
    const r = realBackend(server);
    reals.push(r);
    list.push(await new Device(server, `real${i}`, { backend: r.api }).start());
  }
  return { server, reals, list };
}

async function assertSame(list: InstanceType<typeof Device>[]) {
  const s = await Promise.all(list.map(semantic));
  for (let i = 1; i < s.length; i++) assert.equal(s[i], s[0], `${list[i].name} differs`);
}

async function assertQuiet(list: InstanceType<typeof Device>[], reals: Real[]) {
  const pushes = list[0].server.metrics.calls.push ?? 0;
  const writes = reals.map((r) => r.api.patches);
  for (let i = 0; i < 2; i++) for (const d of list) assert.ok(await d.cycle(), `${d.name}: ${d.engine.status.error}`);
  assert.equal(list[0].server.metrics.calls.push ?? 0, pushes, "no pushes after convergence");
  assert.deepEqual(
    reals.map((r) => r.api.patches),
    writes,
    "no file writes after convergence",
  );
}

test("real backend: every collection syncs, cleaned values cause no echo", async () => {
  const { server, reals, list } = await setup(3);
  const [a] = reals;
  const r = rng(5);
  a.be.setDeadlineDone("crs-1|homework 3|2026-12-07", true);
  a.be.saveCustomEvent(makeEvent("ev-real01", "Study group"));
  a.be.setEventHidden("sess|mod-crs-1001|lecture|3|10:00", true);
  a.be.setSlotChoice("mod-crs-1002", "exercise|0|12:00|", true);
  a.be.renameModule("mod-crs-1001", "Stats I");
  a.be.setModuleColor("mod-crs-1001", "teal");
  a.be.saveCalendar("https://example.org/timetable.ics", "Timetable");
  a.be.markSeen(["crs-1:Week 3/Slides 03.pdf"]);
  review(a, "0123456789abcdef:0");
  review(a, "0123456789abcdef:1");
  study(a, "analyses.json", (d) => (d[sha256("lecture-1")] = makeAnalysis(r)));
  addSheet(a, makeSheet(r, "s-real-1", "W2 study sheet"), "%PDF-1.4 real one");
  study(a, "glossary.json", (d) => (d["mod-crs-1001"] = { custom: [{ id: "g1", kind: "term", term: "Demand", definition: "How much", note: "", at: 1 }], edits: { "auto/x": { hidden: true } } }));
  study(a, "week-titles.json", (d) => (d["mod-crs-1001"] = { sig: "s1", titles: { w1: "Intro" }, at: 2 }));
  list[0].storage.setItem("studi.docTypes", JSON.stringify({ "crs-1:a.pdf": "solution" }));
  await settle(list);
  await assertSame(list);
  assert.equal(server.blobs.size, 1);
  // Werte, die das Backend säubert: kein Echo
  const cfgPath = join(a.dir, "config.json");
  const cfg = JSON.parse(readFileSync(cfgPath, "utf8"));
  cfg.modules["mod-crs-1003"] = { name: "   Spaced    name   " };
  writeFileSync(cfgPath, JSON.stringify(cfg));
  study(a, "week-titles.json", (d) => (d["mod-crs-1002"] = { sig: "s2", titles: { w1: "x".repeat(90), bad: "dropped" }, at: 3, extra: 1 }));
  await settle(list);
  const other = JSON.parse(readFileSync(join(reals[1].dir, "config.json"), "utf8"));
  assert.equal(other.modules["mod-crs-1003"].name, "Spaced name");
  await assertQuiet(list, reals);
  // PDF auf Abruf auf einem anderen Gerät
  const got = await list[2].engine.fetchSheet("s-real-1");
  assert.ok(got.ok, JSON.stringify(got));
  assert.equal(readFileSync((got as { path: string }).path, "utf8"), "%PDF-1.4 real one");
  await settle(list);
  await assertQuiet(list, reals);
  for (const x of reals) rmSync(x.dir, { recursive: true, force: true });
});

test("real backend: random user actions converge without echo (3 seeds × 3 devices × 150 steps)", async () => {
  for (const seed of [7, 8, 9]) {
    const { reals, list } = await setup(3);
    const rr = rng(seed);
    const MODS = ["mod-crs-1001", "mod-crs-1002"];
    for (let step = 0; step < 150; step++) {
      const i = rr.int(3);
      const x = reals[i];
      const d = list[i];
      switch (rr.int(11)) {
        case 0:
          x.be.setDeadlineDone(`crs-1|hw ${rr.int(5)}|2026-12-0${rr.int(9) + 1}`, rr.chance(0.6));
          break;
        case 1:
          x.be.saveCustomEvent(makeEvent(`ev-rnd${rr.int(4)}`, rr.pick(["Lab", "  Group  ", "Exam prep"])));
          break;
        case 2:
          x.be.deleteCustomEvent(`ev-rnd${rr.int(4)}`);
          break;
        case 3:
          x.be.setEventHidden(`sess|${rr.pick(MODS)}|lecture|${rr.int(4)}|10:00`, rr.chance(0.6));
          break;
        case 4:
          x.be.setSlotChoice(rr.pick(MODS), `exercise|${rr.int(3)}|12:00|`, rr.chance(0.6));
          break;
        case 5:
          x.be.renameModule(rr.pick(MODS), rr.pick(["Stats", " BWL ", "", `N${step}`]));
          break;
        case 6:
          x.be.setModuleColor(rr.pick(MODS), rr.pick(["blue", "rose", null]));
          break;
        case 7:
          x.be.markSeen([`crs-1:W${rr.int(6)}.pdf`]);
          break;
        case 8:
          review(x, `000000000000000${rr.int(8)}:${rr.int(2)}`);
          break;
        case 9:
          d.net.offline = !d.net.offline;
          break;
        default:
          await d.cycle();
      }
      if (rr.chance(0.3)) await rr.pick(list).engine.scan("kick");
    }
    await settle(list, 20);
    await assertSame(list);
    await assertQuiet(list, reals);
    for (const x of reals) rmSync(x.dir, { recursive: true, force: true });
  }
});

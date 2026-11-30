// Abgleich mit simuliertem Server und mehreren Geräten.
//   node --test "web/src/lib/sync/test/*.test.ts"
// (Node 24 führt .ts direkt aus; resolve.mjs ergänzt die Endung bei Importen ohne „.ts“.)

import assert from "node:assert/strict";
import { register } from "node:module";
import test from "node:test";

register("./resolve.mjs", import.meta.url);
const { Clock, formatHlc, parseHlc, zeroHlc } = await import("../hlc");
const { canonical, hashOf } = await import("../canon");
const { splitPrefs, applyPrefs } = await import("../prefs");
const { FILES, splitFile, opsFor, applyOps, splitRid } = await import("../collections");
const { TEXT } = await import("../engine");
const sim = await import("./sim");
const { Device, FakeServer, MemStorage, settle, semantic, rng, makeAnalysis, makeSheet, makeEvent, sha256, localDay } = sim;

type Dev = InstanceType<typeof Device>;

async function devices(n: number, opts: { prefetch?: boolean[] } = {}) {
  const server = new FakeServer();
  const list: Dev[] = [];
  for (let i = 0; i < n; i++) list.push(await new Device(server, `dev${i}`, { prefetch: opts.prefetch?.[i] }).start());
  return { server, list };
}

async function assertSame(list: Dev[]) {
  const states = await Promise.all(list.map(semantic));
  for (let i = 1; i < states.length; i++) {
    if (states[i] === states[0]) continue;
    const a = JSON.parse(states[0]);
    const b = JSON.parse(states[i]);
    const diff = (x: Record<string, unknown>, y: Record<string, unknown>, path: string): string => {
      for (const k of new Set([...Object.keys(x ?? {}), ...Object.keys(y ?? {})])) {
        const [u, v] = [JSON.stringify(x?.[k]), JSON.stringify(y?.[k])];
        if (u === v) continue;
        const both = x?.[k] && y?.[k] && typeof x[k] === "object" && typeof y[k] === "object";
        return both ? diff(x[k] as Record<string, unknown>, y[k] as Record<string, unknown>, `${path}.${k}`) : `${path}.${k}: ${String(u).slice(0, 300)} ≠ ${String(v).slice(0, 300)}`;
      }
      return path;
    };
    assert.fail(`${list[i].name} differs from ${list[0].name} at ${diff(a, b, "")}`);
  }
}

/** Nach Ruhe: zwei weitere Runden ohne einen einzigen Push und ohne Anwenden (Echo-Freiheit). */
async function assertQuiet(list: Dev[]) {
  const server = list[0].server;
  const pushes = server.metrics.calls.push ?? 0;
  const patches = list.map((d) => d.fake?.patches ?? 0);
  for (let i = 0; i < 2; i++) for (const d of list) assert.ok(await d.cycle());
  assert.equal(server.metrics.calls.push ?? 0, pushes, "no pushes after convergence");
  assert.deepEqual(
    list.map((d) => d.fake?.patches ?? 0),
    patches,
    "no file writes after convergence",
  );
}

// ------------------------------------------------------------------ Bausteine

test("HLC: format, order, counter, observe, reset", () => {
  assert.equal(formatHlc(1795261779969, 3, "k3j9x0p2m1qa"), "1795261779969-0003-k3j9x0p2m1qa");
  assert.deepEqual(parseHlc("1795261779969-000a-k3j9x0p2m1qa"), { ms: 1795261779969, counter: 10, device: "k3j9x0p2m1qa" });
  assert.equal(zeroHlc("aaaaaaaaaaaa"), "0000000000000-0000-aaaaaaaaaaaa");
  const c = new Clock("aaaaaaaaaaaa");
  const a = c.next(1000);
  const b = c.next(1000);
  const d = c.next(500); // Uhr läuft rückwärts: HLC wächst trotzdem
  assert.ok(a < b && b < d, "monoton");
  assert.equal(parseHlc(d)!.ms, 1000);
  c.observe(formatHlc(5000, 7, "bbbbbbbbbbbb"));
  assert.equal(c.next(1000), formatHlc(5000, 8, "aaaaaaaaaaaa"));
  c.reset(2000, formatHlc(1500, 0, "bbbbbbbbbbbb"));
  assert.equal(c.next(2000), formatHlc(2000, 1, "aaaaaaaaaaaa"));
  assert.ok(zeroHlc("zzzzzzzzzzzz") < formatHlc(1, 0, "aaaaaaaaaaaa"), "erste Übernahme verliert immer");
});

test("canonical JSON ignores key order", () => {
  assert.equal(canonical({ b: 1, a: [1, { d: 2, c: 3 }] }), canonical({ a: [1, { c: 3, d: 2 }], b: 1 }));
  assert.equal(hashOf({ b: 1, a: 2 }), hashOf({ a: 2, b: 1 }));
  assert.notEqual(hashOf({ a: 1 }), hashOf({ a: 2 }));
});

test("prefs: raw text stays raw, map/set per entry, demo keys never", () => {
  const s = new MemStorage();
  s.setItem("studi.calMode", "month");
  s.setItem("studi.reviewSince", "2026-11-21");
  s.setItem("studi.showClasses", "0");
  s.setItem("studi.math.mod-crs-1003", "on");
  s.setItem("studi.docTypes", JSON.stringify({ "crs-1:a.pdf": "solution" }));
  s.setItem("studi.examRegistered", JSON.stringify(["x|exam|2027-02-11"]));
  s.setItem("studi.snoozed.demo", JSON.stringify({ m1: "2026-12-01T09:00" }));
  s.setItem("studi-theme", "dark");
  const split = splitPrefs(s);
  assert.deepEqual([...split.keys()].sort(), [
    "pref:studi.calMode",
    "pref:studi.docTypes#crs-1:a.pdf",
    "pref:studi.examRegistered#x|exam|2027-02-11",
    "pref:studi.math.mod-crs-1003",
    "pref:studi.reviewSince",
    "pref:studi.showClasses",
  ]);
  const t = new MemStorage();
  applyPrefs(
    t,
    [...split].map(([id, v]) => ({ k: splitRid(id).k, v })),
  );
  for (const k of ["studi.calMode", "studi.reviewSince", "studi.showClasses", "studi.math.mod-crs-1003"]) assert.equal(t.getItem(k), s.getItem(k), k);
  assert.deepEqual(JSON.parse(t.getItem("studi.docTypes")!), { "crs-1:a.pdf": "solution" });
  applyPrefs(t, [{ k: "studi.examRegistered#x|exam|2027-02-11", v: null }, { k: "studi.docTypes#crs-1:b.pdf", v: "lecture" }]);
  assert.equal(t.getItem("studi.examRegistered"), "[]");
  assert.deepEqual(JSON.parse(t.getItem("studi.docTypes")!), { "crs-1:a.pdf": "solution", "crs-1:b.pdf": "lecture" });
  applyPrefs(t, [{ k: "studi.sheetTone", v: "1" }]); // Text „1“ muss als JSON-Text stehen, sonst liest man die Zahl
  assert.equal(splitPrefs(t).get("pref:studi.sheetTone"), "1");
});

test("collections: split → ops → split round trip for every file", () => {
  const r = rng(7);
  const me = "aaaaaaaaaaaa";
  const data: Record<string, unknown> = {
    "deadlines-done.json": { done: { "crs-1|homework 3|2026-12-07": 1795000000000 } },
    "custom-events.json": { events: [makeEvent("ev-abcd1", "Tutorial")], hidden: ["sess|mod-crs-1|lecture|3|10:00"] },
    "seen.json": { seen: { "crs-1:Week 3/Slides 03.pdf": 1795000000001 } },
    "config.json": {
      slotChoices: { "mod-crs-1002": ["exercise|0|12:00|", "tutorial|3|16:00|"] },
      modules: { "mod-crs-1001": { name: "Stats I", color: "teal" } },
      calendars: [{ id: "cal-abc", url: "https://example.org/a.ics", name: "Timetable" }],
      courses: [{ id: "crs-1", selected: true, videos: false, title: "[WS26/27] Stats", folder: "Stats" }],
    },
    "study/cards.json": { "0123456789abcdef:3": { box: 2, due: "2026-12-04", reviews: 3 } },
    "study/log.json": { days: { [localDay()]: 4 }, newDays: { [localDay()]: 2 }, remote: { bbbbbbbbbbbb: { days: { [localDay()]: 1 } } } },
    "study/analyses.json": { [sha256("x")]: makeAnalysis(r) },
    "study/sheets.json": { sheets: [makeSheet(r, "s-1", "Week 2 – Study sheet")] },
    "study/glossary.json": { "mod-crs-1001": { custom: [{ id: "g1", kind: "term", term: "Demand", definition: "…", note: "", at: 1 }], edits: { "auto/demand": { hidden: true } } } },
    "study/week-titles.json": { "mod-crs-1001": { sig: "abc", titles: { w1: "Intro" }, at: 1 } },
  };
  const ctx = { device: me, since: "2000-01-01", blobs: new Map() };
  for (const file of FILES) {
    const split = splitFile(file, data[file], ctx);
    assert.ok(split.size > 0, file);
    let work: unknown = {};
    for (const [id, v] of split) {
      const { c, k } = splitRid(id);
      if (c === "studylog" && k.endsWith(me)) continue; // eigene Zähler stehen nie unter remote
      work = applyOps(work, opsFor(c, k, v, work));
    }
    const back = splitFile(file, work, ctx);
    for (const [id, v] of split) {
      const { c, k } = splitRid(id);
      if (c === "course" || (c === "studylog" && k.endsWith(me))) continue;
      assert.deepEqual(back.get(id), v, `${file} ${id}`);
    }
    // löschen
    for (const id of back.keys()) {
      const { c, k } = splitRid(id);
      work = applyOps(work, opsFor(c, k, null, work));
    }
    const rest = [...splitFile(file, work, ctx).keys()].filter((id) => !id.startsWith("course:") && !id.startsWith("studylog:"));
    assert.deepEqual(rest, [], `${file} after delete`);
  }
});

// ------------------------------------------------------------------ Szenarien

test("every collection reaches the other device; course only as a hint; resume offer", async () => {
  const { server, list } = await devices(2);
  const [a, b] = list;
  const r = rng(1);
  await settle(list);
  a.fake.toggleDone("crs-1|homework 3|2026-12-07");
  a.fake.saveEvent(makeEvent("ev-abcd1", "Study group"));
  a.fake.setHidden("sess|mod-crs-1001|lecture|3|10:00", true);
  a.fake.setSlot("mod-crs-1002", "exercise|0|12:00|", true);
  a.fake.rename("mod-crs-1001", "Stats I");
  a.fake.color("mod-crs-1001", "teal");
  a.fake.addCalendar("cal-k1", "https://example.org/timetable.ics", "Timetable");
  a.fake.markSeen(["crs-1:Week 3/Slides 03.pdf"]);
  a.fake.review("0123456789abcdef:0", true);
  a.fake.saveAnalysis(sha256("lecture-1"), makeAnalysis(r));
  a.fake.saveSheet(makeSheet(r, "s-1", "Week 2 – Study sheet"), "%PDF fake 1");
  a.fake.glossaryAdd("mod-crs-1001", { id: "g1", kind: "term", term: "Demand", definition: "How much buyers want", note: "", at: 1 });
  a.fake.glossaryEdit("mod-crs-1001", "auto/supply", { hidden: true });
  a.fake.weekTitle("mod-crs-1001", { sig: "s1", titles: { w1: "Intro", w2: "Markets" }, at: 5 });
  a.fake.setCourses([{ id: "crs-1", kind: "crs", refId: "1", title: "[WS26/27] Stats", selected: true, videos: false, folder: "Stats" }]);
  a.storage.setItem("studi.docTypes", JSON.stringify({ "crs-1:a.pdf": "solution" }));
  a.storage.setItem("studi.calMode", "month");
  a.storage.setItem("studi.math.mod-crs-1003", "on");
  a.storage.setItem("studi.examRegistered", JSON.stringify(["exam-1"]));
  a.storage.setItem("studi.weather", "{}"); // nie abgleichen
  a.engine.setResume({ view: "course", id: "mod-crs-1001" });
  await a.engine.scan("hide");
  await settle(list);
  await assertSame(list);
  assert.equal(b.storage.getItem("studi.calMode"), "month");
  assert.equal(b.storage.getItem("studi.weather"), null);
  assert.deepEqual((await b.backend!.read("config.json") as { data: { courses: unknown[] } }).data.courses, [], "course is never written");
  assert.deepEqual(b.engine.remoteCourses(), { "crs-1": { selected: true, videos: false, title: "[WS26/27] Stats" } });
  assert.deepEqual(b.engine.resumeOffer()?.screen, { view: "course", id: "mod-crs-1001" });
  assert.equal(a.engine.resumeOffer(), null, "own screen is no offer");
  b.engine.setResume({ view: "today" });
  assert.equal(b.engine.resumeOffer(), null, "using this device hides the offer");
  const synced = new Set(b.events.filter((e) => e.type === "studi:synced").flatMap((e) => (e.detail as { collections: string[] }).collections));
  for (const c of ["done", "event", "hidden", "slot", "module", "calendar", "seen", "card", "studylog", "analysis", "sheet", "glossary", "weektitle", "pref"])
    assert.ok(synced.has(c), `studi:synced has ${c}`);
  const prefKeys = b.events.filter((e) => e.type === "studi:prefs").flatMap((e) => (e.detail as { keys: string[] }).keys);
  assert.ok(prefKeys.includes("studi.docTypes") && prefKeys.includes("studi.calMode"));
  assert.equal(server.blobs.size, 1, "PDF uploaded once");
  await assertQuiet(list);
});

test("echo-free with values the backend cleans; deletes travel", async () => {
  const { list } = await devices(3);
  const [a, b, c] = list;
  await settle(list);
  a.fake.saveEvent(makeEvent("ev-echo1", "   Lecture   with  spaces  "), true); // ohne Säubern direkt in die Datei
  a.fake.rename("mod-crs-1001", "  Stats   I  ");
  await settle(list);
  const ev = (await b.backend!.read("custom-events.json")) as { data: { events: { title: string }[] } };
  assert.equal(ev.data.events[0].title, "Lecture   with  spaces", "B stores the cleaned value");
  await assertSame(list);
  await assertQuiet(list);
  c.fake.deleteEvent("ev-echo1");
  await settle(list);
  for (const d of list) assert.deepEqual(((await d.backend!.read("custom-events.json")) as { data: { events: unknown[] } }).data.events, []);
  await assertQuiet(list);
});

test("concurrent change of the same key: newest HLC wins everywhere", async () => {
  const { list } = await devices(2);
  const [a, b] = list;
  await settle(list);
  a.net.offline = b.net.offline = true;
  a.fake.rename("mod-crs-1001", "From A");
  b.fake.color("mod-crs-1001", "rose");
  await a.engine.scan("kick");
  await new Promise((r) => setTimeout(r, 5));
  b.fake.rename("mod-crs-1001", "From B");
  await b.engine.scan("kick");
  await settle(list);
  await assertSame(list);
  const cfg = (await a.backend!.read("config.json")) as { data: { modules: Record<string, { name: string; color: string }> } };
  assert.deepEqual(cfg.data.modules["mod-crs-1001"], { name: "From B", color: "rose" }, "later edit wins, other field kept");
  await assertQuiet(list);
});

test("delete vs. change: the later one wins, in both orders", async () => {
  for (const deleteFirst of [true, false]) {
    const { list } = await devices(2);
    const [a, b] = list;
    a.fake.saveEvent(makeEvent("ev-dvc01", "Lab"));
    await settle(list);
    a.net.offline = b.net.offline = true;
    const del = async () => {
      a.fake.deleteEvent("ev-dvc01");
      await a.engine.scan("kick");
    };
    const change = async () => {
      b.fake.saveEvent({ ...makeEvent("ev-dvc01", "Lab"), location: "Room 2" });
      await b.engine.scan("kick");
    };
    if (deleteFirst) await del();
    else await change();
    await new Promise((r) => setTimeout(r, 5));
    if (deleteFirst) await change();
    else await del();
    await settle(list);
    await assertSame(list);
    const events = ((await a.backend!.read("custom-events.json")) as { data: { events: { location: string }[] } }).data.events;
    if (deleteFirst) assert.equal(events[0]?.location, "Room 2", "change after delete restores the event");
    else assert.deepEqual(events, [], "delete after change removes it");
    await assertQuiet(list);
  }
});

test("clock 3 h ahead: paused with a hint, nothing lost, resumes when fixed; 3 h behind: causal order holds", async () => {
  const { list } = await devices(3);
  const [a, ahead, behind] = list;
  await settle(list);
  ahead.clockOffset = 3 * 3600_000;
  ahead.fake.toggleDone("crs-1|sheet 4|2026-12-10");
  await ahead.engine.cycle(); // erste Runde: hello merkt nichts (schon begrüßt) → Server lehnt ab
  await ahead.engine.cycle();
  assert.equal(ahead.engine.status.state, "error");
  assert.equal(ahead.engine.status.error, TEXT.clock);
  assert.equal(ahead.engine.status.pending, 1, "change waits");
  a.fake.toggleDone("crs-1|sheet 5|2026-12-11");
  await a.cycle();
  await ahead.engine.cycle();
  assert.ok("crs-1|sheet 5|2026-12-11" in ((await ahead.backend!.read("deadlines-done.json")) as { data: { done: object } }).data.done, "still pulls while paused");
  ahead.clockOffset = 0;
  await settle(list);
  await assertSame(list);
  assert.equal(ahead.engine.status.state, "idle");
  // Uhr 3 h zurück: wer vorher geholt hat, gewinnt trotzdem
  behind.clockOffset = -3 * 3600_000;
  a.fake.rename("mod-crs-1001", "Name from A");
  await settle(list);
  behind.fake.rename("mod-crs-1001", "Name from behind (later)");
  await settle(list);
  await assertSame(list);
  const cfg = (await a.backend!.read("config.json")) as { data: { modules: Record<string, { name: string }> } };
  assert.equal(cfg.data.modules["mod-crs-1001"].name, "Name from behind (later)");
  await assertQuiet(list);
});

test("first takeover: server wins, seen max, card with more reviews, unknown keys added", async () => {
  const server = new FakeServer();
  const a = new Device(server, "mac");
  const b = new Device(server, "ipad");
  const day = localDay();
  a.fake.rename("mod-crs-1001", "Name A");
  a.fake.markSeen(["crs-1:x.pdf"], 1000);
  a.fake.markSeen(["crs-1:y.pdf"], 9000);
  for (let i = 0; i < 5; i++) a.fake.review("0123456789abcdef:0", true, day);
  a.fake.toggleDone("only-on-a");
  a.storage.setItem("studi.calMode", "month");
  b.fake.rename("mod-crs-1001", "Name B");
  b.fake.markSeen(["crs-1:x.pdf"], 2000);
  b.fake.markSeen(["crs-1:y.pdf"], 3000);
  for (let i = 0; i < 2; i++) b.fake.review("0123456789abcdef:0", false, day);
  for (let i = 0; i < 3; i++) b.fake.review("0123456789abcdef:1", true, day);
  b.fake.toggleDone("only-on-b");
  b.storage.setItem("studi.calMode", "week");
  await a.start();
  await a.cycle();
  await b.start();
  await settle([a, b]);
  await assertSame([a, b]);
  const cfg = (await b.backend!.read("config.json")) as { data: { modules: Record<string, { name: string }> } };
  assert.equal(cfg.data.modules["mod-crs-1001"].name, "Name A", "server (first device) wins");
  const seen = ((await a.backend!.read("seen.json")) as { data: { seen: Record<string, number> } }).data.seen;
  assert.deepEqual(seen, { "crs-1:x.pdf": 2000, "crs-1:y.pdf": 9000 }, "seen: larger time wins both ways");
  const cards = ((await b.backend!.read("study/cards.json")) as { data: Record<string, { reviews: number }> }).data;
  assert.equal(cards["0123456789abcdef:0"].reviews, 5, "card with more reviews wins");
  assert.equal(cards["0123456789abcdef:1"].reviews, 3);
  const done = ((await a.backend!.read("deadlines-done.json")) as { data: { done: object } }).data.done;
  assert.deepEqual(Object.keys(done).sort(), ["only-on-a", "only-on-b"]);
  assert.equal(b.storage.getItem("studi.calMode"), "month");
  await assertQuiet([a, b]);
});

test("study log is a G-counter: counts of every device add up, nothing lost", async () => {
  const { list } = await devices(3);
  const day = localDay();
  list.forEach((d, i) => {
    for (let n = 0; n <= i; n++) d.fake.review(`0123456789abcde${i}:${n}`, true, day);
  });
  await settle(list);
  await assertSame(list);
  for (const d of list) {
    const log = ((await d.backend!.read("study/log.json")) as { data: { days: Record<string, number>; remote?: Record<string, { days: Record<string, number> }> } }).data;
    const total = (log.days[day] ?? 0) + Object.values(log.remote ?? {}).reduce((s, x) => s + (x.days?.[day] ?? 0), 0);
    assert.equal(total, 1 + 2 + 3, `${d.name} sums all devices`);
  }
  await assertQuiet(list);
});

test("resync after the horizon: records the server forgot are removed locally", async () => {
  const { server, list } = await devices(2);
  const [a, b] = list;
  a.fake.saveEvent(makeEvent("ev-gone1", "Old"));
  a.fake.saveEvent(makeEvent("ev-keep1", "Keep"));
  a.fake.toggleDone("d-gone");
  await settle(list);
  b.net.offline = true;
  b.fake.toggleDone("d-offline-on-b"); // eigene Änderung während der Abwesenheit
  await b.engine.scan("kick");
  a.fake.deleteEvent("ev-gone1");
  a.fake.toggleDone("d-gone");
  a.fake.saveEvent(makeEvent("ev-new01", "New"));
  await a.cycle();
  server.gc();
  assert.ok(server.horizon > 0);
  await settle(list);
  await assertSame(list);
  const ids = ((await b.backend!.read("custom-events.json")) as { data: { events: { id: string }[] } }).data.events.map((e) => e.id).sort();
  assert.deepEqual(ids, ["ev-keep1", "ev-new01"]);
  const done = ((await b.backend!.read("deadlines-done.json")) as { data: { done: object } }).data.done;
  assert.deepEqual(Object.keys(done), ["d-offline-on-b"]);
  await assertQuiet(list);
});

test("network failure mid-push and large pushes in chunks: nothing lost, nothing doubled", async () => {
  const { server, list } = await devices(2);
  const [a, b] = list;
  await settle(list);
  for (let i = 0; i < 1200; i++) a.fake.review(`${String(i).padStart(16, "0").replace(/./g, (ch) => "0123456789abcdef"[Number(ch)])}:${i % 7}`, i % 3 === 0);
  a.net.failAfter = 1; // erstes Paket kommt an, Antwort geht verloren
  assert.equal(await a.cycle(), false);
  assert.equal(a.engine.status.state, "offline");
  a.net.failBefore = 1;
  assert.equal(await a.cycle(), false);
  await settle(list);
  await assertSame(list);
  const cards = Object.keys(((await b.backend!.read("study/cards.json")) as { data: object }).data);
  assert.ok(cards.length >= 1100, `B has ${cards.length} cards`);
  const pushes = server.metrics.calls.push;
  assert.ok(pushes >= 3, "split into chunks of ≤ 500");
  await assertQuiet(list);
});

test("study sheet PDFs: upload once per content, iPad prefetch, delete frees storage, fetch on demand", async () => {
  const { server, list } = await devices(3, { prefetch: [false, true, false] });
  const [mac, ipad, other] = list;
  const r = rng(3);
  mac.fake.saveSheet(makeSheet(r, "s-1", "W2 sheet"), "%PDF one");
  mac.fake.saveSheet(makeSheet(r, "s-2", "W2 sheet copy"), "%PDF one"); // gleicher Inhalt
  mac.fake.saveSheet(makeSheet(r, "s-3", "W3 sheet"), "%PDF three");
  await settle(list);
  await new Promise((res) => setTimeout(res, 20)); // Vorab-Laden läuft im Hintergrund
  assert.equal(server.blobs.size, 2, "same content uploaded once");
  const ipadSheets = ((await ipad.backend!.read("study/sheets.json")) as { data: { sheets: { id: string; pdf?: string }[] } }).data.sheets;
  assert.ok(ipadSheets.every((s) => s.pdf), "iPad prefetched all PDFs");
  const otherSheets = ((await other.backend!.read("study/sheets.json")) as { data: { sheets: { pdf?: string }[] } }).data.sheets;
  assert.ok(otherSheets.every((s) => !s.pdf), "Mac does not prefetch");
  const got = await other.engine.fetchSheet("s-3");
  assert.ok(got.ok && got.path.endsWith(".pdf"));
  assert.equal(other.fake.pdfs.get((got as { path: string }).path), "%PDF three");
  mac.fake.deleteSheet("s-1");
  await settle(list);
  assert.equal(server.blobs.size, 2, "still referenced by s-2");
  mac.fake.deleteSheet("s-2");
  await settle(list);
  assert.equal(server.blobs.size, 1, "last reference gone → object deleted");
  ipad.net.offline = true;
  const off = await ipad.engine.fetchSheet("s-3");
  assert.ok(off.ok, "local copy works offline");
  ipad.net.offline = false;
  await assertSame(list);
  await assertQuiet(list);
});

// ------------------------------------------------------------------ Zufall

const MODS = ["mod-crs-1001", "mod-crs-1002", "mod-crs-1003"];
const COLORS = ["blue", "teal", "rose", null];

async function randomStep(d: Dev, r: ReturnType<typeof rng>, step: number) {
  const f = d.fake;
  const choice = r.int(26);
  switch (choice) {
    case 0:
      return f.toggleDone(`crs-1|homework ${r.int(6)}|2026-12-0${r.int(9) + 1}`);
    case 1:
      return f.saveEvent(makeEvent(`ev-ev${r.int(5)}x`, r.pick(["Lab", "Tutorial", "  Group  ", "Exam prep"])), r.chance(0.3));
    case 2:
      return f.deleteEvent(`ev-ev${r.int(5)}x`);
    case 3:
      return f.setHidden(`sess|${r.pick(MODS)}|lecture|${r.int(5)}|10:00`, r.chance(0.6));
    case 4:
      return f.setSlot(r.pick(MODS), `exercise|${r.int(3)}|12:00|`, r.chance(0.6));
    case 5:
      return f.rename(r.pick(MODS), r.pick(["Stats", "  BWL  ", "SE", "", `Name ${step}`]));
    case 6:
      return f.color(r.pick(MODS), r.pick(COLORS));
    case 7:
      return f.markSeen([`crs-1:Week ${r.int(8)}/Slides.pdf`]);
    case 8:
    case 9:
      return f.review(`000000000000000${r.int(10).toString(16)}:${r.int(3)}`, r.chance(0.7));
    case 10:
      return f.saveAnalysis(sha256(`file-${r.int(4)}`), makeAnalysis(r));
    case 11:
      return f.saveSheet(makeSheet(r, `s-${r.int(3)}`, `Sheet ${step}`), `%PDF ${r.int(3)}`);
    case 12:
      return f.deleteSheet(`s-${r.int(3)}`);
    case 13:
      return f.glossaryAdd(r.pick(MODS), { id: `g${r.int(4)}`, kind: "term", term: `Term ${step}`, definition: "…", note: "", at: step });
    case 14:
      return f.glossaryRemove(r.pick(MODS), `g${r.int(4)}`);
    case 15:
      return f.glossaryEdit(r.pick(MODS), `auto/${r.int(3)}`, r.chance(0.5) ? { hidden: true } : null);
    case 16:
      return f.weekTitle(r.pick(MODS), { sig: `s${step}`, titles: { w1: `Intro ${step}` }, at: step });
    case 17: {
      const cur = JSON.parse(d.storage.getItem("studi.docTypes") ?? "{}");
      cur[`crs-1:f${r.int(4)}.pdf`] = r.pick(["lecture", "solution", "sheet"]);
      if (r.chance(0.3)) delete cur[`crs-1:f${r.int(4)}.pdf`];
      return d.storage.setItem("studi.docTypes", JSON.stringify(cur));
    }
    case 18: {
      const cur: string[] = JSON.parse(d.storage.getItem("studi.examRegistered") ?? "[]");
      const id = `exam-${r.int(3)}`;
      return d.storage.setItem("studi.examRegistered", JSON.stringify(cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
    }
    case 19:
      return d.storage.setItem("studi.calMode", r.pick(["week", "month"]));
    case 20:
      d.net.offline = !d.net.offline;
      return;
    case 21:
      if (r.chance(0.5)) d.net.failAfter = 1;
      else d.net.failBefore = 1;
      return;
    case 22:
      await d.start(); // Neustart der App
      return;
    case 23:
      if (r.chance(0.3)) d.server.gc(); // Grabsteine aufgeräumt → Neuabgleich für Geräte mit altem Cursor
      return;
    case 24:
      d.clockOffset = r.pick([0, 0, 0, 2 * 60_000, -3 * 3600_000, 3 * 3600_000]); // Uhr falsch (vor/nach)
      return;
    default:
      await d.cycle();
  }
}

// Mehr Durchläufe: SYNC_FUZZ_SEEDS=200 node --test …
const SEEDS = Array.from({ length: Number(process.env.SYNC_FUZZ_SEEDS) || 5 }, (_, i) => 11 * (i + 1));

test(`random operations with offline phases, lost responses and restarts converge (${SEEDS.length} seeds × 3 devices × 400 steps)`, async () => {
  for (const seed of SEEDS) {
    const r = rng(seed);
    const { list } = await devices(3);
    for (let step = 0; step < 400; step++) {
      const d = r.pick(list);
      await randomStep(d, r, step);
      if (r.chance(0.25)) await r.pick(list).engine.scan("kick");
    }
    await settle(list, 20).catch((e) => assert.fail(`seed ${seed}: ${e.message}`));
    await assertSame(list).catch((e) => assert.fail(`seed ${seed}: ${e.message}`));
    await assertQuiet(list).catch((e) => assert.fail(`seed ${seed}: ${e.message}`));
  }
});

// ------------------------------------------------------------------ Kosten

test("cost per user action (requests, records, bytes)", async (t) => {
  const { server, list } = await devices(2);
  const [a, b] = list;
  const r = rng(9);
  // realistischer Bestand: 90 Auswertungen, 300 gesehene Dateien, 200 Karten, 8 Lernzettel, Einstellungen
  for (let i = 0; i < 90; i++) a.fake.saveAnalysis(sha256(`f${i}`), makeAnalysis(r));
  a.fake.markSeen(Array.from({ length: 300 }, (_, i) => `crs-${i % 6}:Week ${i % 12}/File ${i}.pdf`));
  for (let i = 0; i < 200; i++) a.fake.review(`${(1e15 + i).toString(16).padStart(16, "0").slice(-16)}:${i % 12}`, true);
  for (let i = 0; i < 8; i++) a.fake.saveSheet(makeSheet(r, `s-${i}`, `Sheet ${i}`), `%PDF ${i} ${"x".repeat(1000)}`);
  a.storage.setItem("studi.progress", JSON.stringify({ levels: { "mod-crs-1001": { w1: 4, w2: 2 } }, ects: {}, hours: 15 }));
  const rows: string[] = [];
  const measure = async (label: string, fn: () => Promise<void>) => {
    const before = structuredClone(server.metrics);
    await fn();
    const m = server.metrics;
    const calls = Object.entries(m.calls)
      .map(([k, v]) => [k, v - (before.calls[k] ?? 0)] as const)
      .filter(([, v]) => v > 0)
      .map(([k, v]) => `${k} ${v}`)
      .join(", ");
    rows.push(
      `${label.padEnd(38)} | ${calls.padEnd(48)} | records ↑${m.recordsUp - before.recordsUp} ↓${m.recordsDown - before.recordsDown} | bytes ↑${m.bytesUp - before.bytesUp} ↓${m.bytesDown - before.bytesDown}`,
    );
  };
  await measure("first takeover, Mac with data", async () => void (await a.cycle()));
  await measure("first takeover, second device (empty)", async () => void (await b.cycle()));
  await settle(list);
  // eine Aktion: Gerät A scannt und sendet (wie der Runner nach 1,5 s), B holt auf das Signal
  const action = (label: string, act: () => void) =>
    measure(label, async () => {
      act();
      await a.engine.scan("kick");
      await a.engine.push();
      await b.engine.cycle();
    });
  await action("tick off a deadline", () => a.fake.toggleDone("crs-1|homework 3|2026-12-07"));
  await action("save own event", () => a.fake.saveEvent(makeEvent("ev-cost1", "Study group")));
  await action("review a flashcard (card + 1-2 log)", () => a.fake.review("00000000000000ff:1", true));
  await action("change a preference (docTypes)", () => a.storage.setItem("studi.docTypes", JSON.stringify({ "crs-1:a.pdf": "solution" })));
  await action("new study sheet with 40 KB PDF", () => a.fake.saveSheet(makeSheet(r, "s-new", "New sheet"), `%PDF ${"y".repeat(40_000)}`));
  await measure("idle round (nothing changed)", async () => {
    await a.engine.cycle();
  });
  t.diagnostic("\n" + rows.join("\n"));
  console.log("\nCosts (simulated server, without HTTP headers):\n" + rows.join("\n"));
  await assertSame(list);
});

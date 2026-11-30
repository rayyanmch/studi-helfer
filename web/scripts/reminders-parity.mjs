#!/usr/bin/env node
// Gleichheit der Erinnerungsregeln: web/src/lib/reminders.ts (iPad/iPhone) gegen desktop/lib/reminders.js (Mac,
// Quelle der Wahrheit) und reminderItems() aus desktop/main.js. Zufällige, aber feste Eingaben (Seed),
// in zwei Zeitzonen. Dazu Prüfungen für planReminders() (was iOS vorausgeplant bekommt).
//
// Aufruf (aus web/):  node scripts/reminders-parity.mjs        Exit-Code 1 bei Abweichung

import { register, createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// TS-Dateien in web/src/lib importieren einander ohne Endung („./platform“); Node braucht „.ts“
register(
  "data:text/javascript," +
    encodeURIComponent(
      `export async function resolve(s, c, n) { try { return await n(s, c); } catch (e) { if (s.startsWith(".") && !/\\.[a-z]+$/i.test(s)) return n(s + ".ts", c); throw e; } }`,
    ),
);

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, "../..");
const require = createRequire(import.meta.url);
const mac = require(join(REPO, "desktop/lib/reminders.js"));
const web = await import(join(REPO, "web/src/lib/reminders.ts"));

// reminderItems() steht in desktop/main.js (braucht Electron) → Funktion herausschneiden und mit einem
// nachgebauten backend auswerten. So wird genau der Mac-Code verglichen, nicht eine Abschrift.
const mainSrc = readFileSync(join(REPO, "desktop/main.js"), "utf8");
const fnSrc = mainSrc.match(/function reminderItems\(\) \{[\s\S]*?\n\}\n/)?.[0];
if (!fnSrc) {
  console.error("reminderItems() nicht in desktop/main.js gefunden");
  process.exit(1);
}
const macReminderItems = (backend) => new Function("backend", `${fnSrc}; return reminderItems();`)(backend);

// ------------------------------------------------------------------ Zufall mit Seed

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const rand = rng(20261130);
const pick = (xs) => xs[Math.floor(rand() * xs.length)];
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

const TIMES = ["by 23:55", "by 10:00", "12:00–13:30", "14:00 - 15:30", "all day", "24:00", "by midnight", "9:05", "", undefined, "10.00", "by 0:30", "18:00", "08:15"];
const KINDS = ["abgabe", "abgabe", "klausur", "termin", "registration"];
const COURSES = ["BWL", "Mathe I", "SE", undefined, ""];
const BASE = new Date(2026, 9, 1); // 1. Okt 2026: umfasst Zeitumstellung (25.10.) und Jahreswechsel

function randomDate() {
  const d = new Date(BASE);
  d.setDate(d.getDate() + Math.floor(rand() * 150));
  return iso(d);
}

function randomItems(n) {
  const out = [];
  for (let i = 0; i < n; i++) {
    const r = rand();
    if (r < 0.02) {
      out.push(null); // kaputter Eintrag: beide überspringen
      continue;
    }
    out.push({
      id: `d${i}`,
      kind: pick(KINDS),
      title: pick(["Homework 3", "1st date", "Submit Essay", "Exam · 2nd date", "Semester fee"]),
      date: r < 0.04 ? pick(["2026-1-5", "", "26-11-20", "2026-11-20T10:00"]) : randomDate(),
      time: pick(TIMES),
      course: pick(COURSES),
      early: rand() < 0.15,
    });
  }
  return out;
}

// ------------------------------------------------------------------ Vergleich

let checks = 0;
let failures = 0;
function same(label, a, b) {
  checks++;
  const ja = JSON.stringify(a);
  const jb = JSON.stringify(b);
  if (ja !== jb) {
    failures++;
    if (failures <= 10) console.error(`✗ ${label}\n  mac: ${ja.slice(0, 400)}\n  web: ${jb.slice(0, 400)}`);
  }
}
function ok(label, cond) {
  checks++;
  if (!cond) {
    failures++;
    if (failures <= 10) console.error(`✗ ${label}`);
  }
}

for (const tz of ["Europe/Berlin", "America/New_York"]) {
  process.env.TZ = tz;

  // timeOf
  for (const t of [...TIMES, "7:5", "by 7:05 pm", null, 1230, "123:45"]) same(`[${tz}] timeOf(${JSON.stringify(t)})`, mac.timeOf(t), web.timeOf(t));

  for (let round = 0; round < 300; round++) {
    const items = randomItems(1 + Math.floor(rand() * 25));
    same(`[${tz}] remindersFor #${round}`, mac.remindersFor(items), web.remindersFor(items));

    const valid = items.filter(Boolean);
    const now = new Date(BASE).getTime() + Math.floor(rand() * 150 * 86_400_000);
    const all = mac.remindersFor(items);
    const sent = new Set(all.filter(() => rand() < 0.3).map((r) => r.key));
    same(`[${tz}] dueNow #${round}`, mac.dueNow(items, now, sent), web.dueNow(items, now, sent));
    // Genau auf eine Erinnerungszeit (Grenzfälle fireAt, fireAt + 6 h, until)
    for (const r of all.slice(0, 3)) {
      for (const t of [r.fireAt, r.fireAt - 1, r.fireAt + 6 * 3600_000, r.until, r.until - 1]) {
        same(`[${tz}] dueNow edge #${round}`, mac.dueNow(items, t, new Set()), web.dueNow(items, t, new Set()));
      }
    }
    const day = valid[0]?.date;
    if (day && /^\d{4}-\d{2}-\d{2}$/.test(day)) {
      const [y, m, d] = day.split("-").map(Number);
      for (const h of [0, 9, 12, 18, 23]) {
        const t = new Date(y, m - 1, d, h, 30).getTime();
        same(`[${tz}] todayCount #${round}`, mac.todayCount(valid, t), web.todayCount(valid, t));
      }
    }

    // reminderItems: erkannte Fristen + eigene Termine, erledigt/ausgeblendet
    const modules = [
      { id: "mod-1", name: "BWL" },
      { id: "mod-2", name: "Mathe I" },
    ];
    const done = [];
    const hidden = [];
    const deadlines = valid.map((x, i) => {
      const d = { ...x, moduleId: pick(["mod-1", "mod-2", null, "mod-gone"]), category: pick(["exercise", "sheet", "uni", "session", "schedule"]), time: x.time ?? "" };
      delete d.course;
      delete d.early;
      if (rand() < 0.2) done.push(d.id);
      d.done = done.includes(d.id); // so liefert backend.getDeadlines() sie (Haken schon eingerechnet)
      if (rand() < 0.1) hidden.push(d.id);
      if (rand() < 0.1) {
        d.seriesId = `series-${i}`;
        if (rand() < 0.5) hidden.push(d.seriesId);
      }
      return d;
    });
    const events = Array.from({ length: Math.floor(rand() * 6) }, (_, i) => ({
      id: `ev-${round}-${i}`,
      title: pick(["Group work", "Mock exam", "Hand in report"]),
      kind: pick(["abgabe", "klausur", "termin"]),
      date: randomDate(),
      start: pick(["10:00", null, "18:30", ""]),
      moduleId: pick(["mod-1", null, "mod-x"]),
      repeat: pick(["none", "none", "weekly", undefined]),
    }));
    for (const ev of events) if (rand() < 0.25) done.push(`custom|${ev.id}|${ev.date}`);
    const backend = {
      loadConfig: () => ({ username: "mmuster1" }),
      currentModules: () => ({ modules }),
      getCustomEvents: () => ({ events, hidden }),
      getDoneDeadlines: () => done,
      getDeadlines: () => ({ deadlines }),
    };
    const macItems = macReminderItems(backend);
    const webItems = web.reminderItems({ deadlines, done, events, hidden, moduleName: (id) => modules.find((m) => m.id === id)?.name });
    same(`[${tz}] reminderItems #${round}`, macItems, webItems);

    // planReminders: was iOS vorausgeplant bekommt
    const plan = web.planReminders(webItems, now, { days: 14, max: 64 });
    const keys = plan.flatMap((p) => p.keys);
    ok(`[${tz}] plan: höchstens 64 #${round}`, plan.length <= 64);
    ok(`[${tz}] plan: Ids eindeutig #${round}`, new Set(plan.map((p) => p.id)).size === plan.length);
    ok(`[${tz}] plan: Ids positiv, Int32 #${round}`, plan.every((p) => Number.isInteger(p.id) && p.id > 0 && p.id < 2 ** 31));
    ok(`[${tz}] plan: nur Zukunft, 14 Tage #${round}`, plan.every((p) => p.at > now && p.at <= now + 14 * 86_400_000));
    ok(`[${tz}] plan: zeitlich sortiert #${round}`, plan.every((p, i) => i === 0 || plan[i - 1].at <= p.at));
    same(`[${tz}] plan: gleiche Eingabe, gleiche Ids #${round}`, plan, web.planReminders(webItems, now, { days: 14, max: 64 }));
    // Der Mac zeigt zur selben Zeit genau dasselbe (dueNow mit allem Früheren als schon gezeigt)
    // (bis zu zwei gleichzeitige sind zwei Einträge, ab drei einer; deshalb je Zeitpunkt vergleichen)
    const macAll = mac.remindersFor(macItems);
    const slots = [...new Set(plan.map((p) => p.at))];
    for (const at of slots) {
      const here = plan.filter((p) => p.at === at);
      const sentBefore = new Set(macAll.filter((r) => r.fireAt < at).map((r) => r.key));
      const due = mac.dueNow(macItems, at, sentBefore);
      same(`[${tz}] plan = Mac zur selben Zeit #${round}`, due.map((r) => r.key).sort(), here.flatMap((p) => p.keys).sort());
      if (due.length <= 2) {
        ok(`[${tz}] plan: bis zwei einzeln #${round}`, here.length === due.length && here.every((p) => p.keys.length === 1));
        for (const p of here) {
          const r = due.find((x) => x.key === p.keys[0]);
          same(`[${tz}] plan: Text wie Mac #${round}`, [r?.title, r?.body], [p.title, p.body]);
        }
      } else {
        ok(`[${tz}] plan: ab drei eine Sammelmeldung #${round}`, here.length === 1 && here[0].title === `${due.length} reminders`);
      }
    }
    // Alle künftigen Mac-Erinnerungen der 14 Tage sind eingeplant (solange es nicht über 64 sind)
    if (plan.length < 64) {
      const expected = macAll.filter((r) => r.fireAt > now && r.fireAt < r.until && r.fireAt <= now + 14 * 86_400_000).map((r) => r.key).sort();
      same(`[${tz}] plan: vollständig #${round}`, [...keys].sort(), expected);
    }
  }
}

// Feste Fälle: Sammelmeldung und Obergrenze
{
  process.env.TZ = "Europe/Berlin";
  const now = new Date(2026, 10, 30, 12, 0).getTime();
  const three = ["A", "B", "C"].map((t, i) => ({ id: `x${i}`, kind: "abgabe", title: `Sheet ${t}`, date: "2026-12-03", time: "by 23:55", course: "SE" }));
  const plan = web.planReminders(three, now);
  const summary = plan.find((p) => p.keys.length === 3);
  same("Sammelmeldung: Titel/Text wie Mac", [summary?.title, summary?.body], ["3 reminders", "Sheet A, Sheet B, Sheet C"]);
  const many = Array.from({ length: 80 }, (_, i) => ({ id: `m${i}`, kind: "klausur", title: `Exam ${i}`, date: iso(new Date(2026, 11, 1 + (i % 12))), time: `${String(8 + (i % 10)).padStart(2, "0")}:00` }));
  ok("Obergrenze max", web.planReminders(many, now, { days: 14, max: 10 }).length === 10);
  ok("Obergrenze 64", web.planReminders(many, now, { days: 30, max: 64 }).length <= 64);
  ok("Id stabil", web.reminderId("abc|1d") === web.reminderId("abc|1d") && web.reminderId("abc|1d") !== web.reminderId("abc|3h"));
}

console.log(`${checks - failures}/${checks} Prüfungen gleich${failures ? `, ${failures} abweichend` : ""}`);
process.exit(failures ? 1 : 0);

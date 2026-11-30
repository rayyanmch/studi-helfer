#!/usr/bin/env node
// Paritätstest, Node-Seite (Quelle der Wahrheit): ruft desktop/lib/*.js auf einer Datenkopie auf und gibt JSON aus.
// Aufruf (immer mit STUDI_DATA_DIR=<Kopie>, nie auf den echten Daten):
//   node node_dump.js read                 Lesende Methoden (getFiles, getDeadlines, …)
//   node node_dump.js scenario <datei>     Folge von [Methode, Argumente] (auch schreibende), Ergebnisse als Liste
//   node node_dump.js pure <datei>         Reine Funktionen (modules.js, schedule.js, uni-dates.js, localeCompare)
//   node node_dump.js payload <datei>      listCourses() aus main.js mit einer gespeicherten Kursliste vom Helfer
// Funktionen aus main.js (listCourses, saveSetup, addCalendar, removeCalendar) brauchen dort Electron und sind
// hier wörtlich nachgebaut (ohne launchd und ohne Fenster-Nachrichten).

const fs = require("node:fs");
const path = require("node:path");

if (!process.env.STUDI_DATA_DIR) {
  console.error("STUDI_DATA_DIR fehlt (nur auf einer Datenkopie laufen lassen)");
  process.exit(2);
}
const REPO = path.resolve(__dirname, "..", "..");
const backend = require(path.join(REPO, "desktop/lib/backend.js"));
const modulesJs = require(path.join(REPO, "desktop/lib/modules.js"));
const scheduleJs = require(path.join(REPO, "desktop/lib/schedule.js"));
const { uniDates } = require(path.join(REPO, "desktop/lib/uni-dates.js"));
const { buildModules } = modulesJs;

// ------------------------------------------------------------------ Nachbau aus desktop/main.js

/** listCourses() ohne den Helfer-Aufruf: res.courses kommt als Argument. */
function listCoursesPayload(resCourses) {
  const cfg = backend.loadConfig();
  const saved = new Map(cfg.courses.map((c) => [c.id, c]));
  const firstSetup = cfg.courses.length === 0;
  const courses = resCourses.map((c) => {
    const s = saved.get(c.id);
    return {
      id: c.id,
      kind: c.kind,
      refId: c.refId,
      title: c.title,
      semester: c.semester,
      parent: c.parent ?? null,
      suggested: c.suggested,
      selected: s ? Boolean(s.selected) : firstSetup && c.suggested,
      videos: s ? Boolean(s.videos) : false,
    };
  });
  const { modules } = buildModules(courses, cfg.modules || {});
  const byId = new Map(courses.map((c) => [c.id, c]));
  const out = modules.map((m) => {
    const parts = m.parts.map((p) => byId.get(p.courseId));
    const groupsOnly = parts.every((p) => p.kind === "grp");
    return {
      id: m.id,
      name: m.name,
      fullName: m.fullName,
      semester: m.semester,
      parts: m.parts.map((p) => ({ courseId: p.courseId, label: p.label })),
      suggested: m.semester === "current" && !groupsOnly && parts.some((p) => p.suggested || p.kind === "crs"),
      selected: parts.some((p) => p.selected),
      videos: parts.some((p) => p.videos),
    };
  });
  return { ok: true, courses, modules: out };
}

/** saveSetup() aus main.js ohne applySchedule (launchd). */
async function saveSetup(setup) {
  const cfg = backend.loadConfig();
  if (!setup || !Array.isArray(setup.courses)) {
    return { ok: false, code: "invalid", message: "Invalid setup." };
  }
  const targetDir = setup.targetDir || cfg.targetDir || backend.DEFAULT_TARGET;
  if (!path.isAbsolute(targetDir)) {
    return { ok: false, code: "invalid", message: "The destination folder must be an absolute path." };
  }
  const saved = new Map(cfg.courses.map((c) => [c.id, c]));
  const used = new Set();
  const courses = [];
  for (const c of setup.courses) {
    if (!/^(crs|grp)-\d+$/.test(c.id) || String(c.refId) !== c.id.split("-")[1]) continue;
    let folder = saved.get(c.id)?.folder || backend.folderName(String(c.title));
    if (used.has(folder.toLowerCase())) folder = `${folder} (${c.refId})`;
    used.add(folder.toLowerCase());
    courses.push({
      id: c.id,
      kind: c.kind === "grp" ? "grp" : "crs",
      refId: String(c.refId),
      title: String(c.title),
      folder,
      semester: ["current", "past", "unknown"].includes(c.semester) ? c.semester : undefined,
      parent: typeof c.parent === "string" && /^crs-\d+$/.test(c.parent) ? c.parent : null,
      selected: Boolean(c.selected),
      videos: Boolean(c.videos),
    });
  }
  cfg.targetDir = targetDir;
  cfg.courses = courses;
  const firstSchedule = !fs.existsSync(path.join(backend.DATA_DIR, "schedule-set"));
  if (firstSchedule) {
    cfg.schedule = { enabled: true, time: "07:00" };
    fs.writeFileSync(path.join(backend.DATA_DIR, "schedule-set"), "");
  }
  backend.saveConfig(cfg);
  backend.applyLayout();
  return { ok: true };
}

async function addCalendar(url, name) {
  if (typeof url !== "string" || url.length > 2000) return { ok: false, code: "invalid", message: "Paste a calendar link." };
  const test = await backend.runHelper(false, ["calendar-test", "--url", url.trim()], { timeoutMs: 60_000 });
  if (test.type !== "result") return { ok: false, code: test.code, message: test.message };
  backend.saveCalendar(url.trim(), name);
  await backend.runHelper(false, ["calendars"], { timeoutMs: 120_000 });
  return { ok: true, count: test.count };
}

async function removeCalendar(id) {
  backend.removeCalendar(id);
  await backend.runHelper(false, ["calendars"], { timeoutMs: 120_000 });
  return { ok: true };
}

// IPC-Handler in main.js wandeln manche Argumente um (Boolean(), String()); hier genauso.
const METHODS = {
  getFiles: () => backend.listFiles(),
  getDeadlines: () => backend.getDeadlines(),
  getCustomEvents: () => backend.getCustomEvents(),
  getDoneDeadlines: () => backend.getDoneDeadlines(),
  getCalendars: () => backend.getCalendars(),
  markSeen: (ids) => backend.markSeen(ids),
  renameModule: (id, name) => backend.renameModule(id, name),
  setModuleColor: (id, color) => backend.setModuleColor(id, color),
  setDeadlineDone: (id, done) => backend.setDeadlineDone(id, Boolean(done)),
  setSlotChoice: (moduleId, key, on) => backend.setSlotChoice(moduleId, key, Boolean(on)),
  saveCustomEvent: (ev) => backend.saveCustomEvent(ev),
  deleteCustomEvent: (id) => backend.deleteCustomEvent(String(id)),
  setEventHidden: (key, hidden) => backend.setEventHidden(key, Boolean(hidden)),
  saveSetup,
  addCalendar,
  removeCalendar,
  // Hilfe für den Test: Id des ersten Kalenders hängt von Date.now() ab
  removeFirstCalendar: () => removeCalendar((backend.loadConfig().calendars || [])[0]?.id),
};

async function callSafe(name, args) {
  try {
    const res = await METHODS[name](...args);
    return res === undefined ? null : res;
  } catch (e) {
    return { __error: e.constructor.name };
  }
}

// ------------------------------------------------------------------ Reine Funktionen

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const dayOf = (s) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d, 12);
};
const mapToObj = (m) => Object.fromEntries([...m].map(([k, v]) => [k, v === undefined ? null : v]));

function pure(cases) {
  const out = {};
  out.splitTitle = cases.titles.map((t) => modulesJs.splitTitle(t));
  out.groupLabel = cases.titles.map((t) => modulesJs.groupLabel(t));
  out.shortName = cases.titles.map((t) => modulesJs.shortName(modulesJs.splitTitle(t).base));
  out.shortNameFiles = cases.shortWithFiles.map(([base, names]) => modulesJs.shortName(base, names));
  out.buildModules = cases.moduleSets.map((s) => {
    const r = buildModules(s.courses, s.custom, s.fileNames);
    return { modules: r.modules, moduleOfCourse: mapToObj(r.moduleOfCourse) };
  });
  out.categoryOf = cases.files.map(([name, folder, part]) => modulesJs.categoryOf(name, folder, part));
  out.unitNumber = cases.files.map(([name, folder]) => modulesJs.unitNumber(name, folder));
  out.matchModule = cases.matchTitles.map((t) => modulesJs.matchModule(t, cases.matchModules)?.id ?? null);
  out.lecturePeriod = cases.periodDays.map((s) => {
    const p = scheduleJs.lecturePeriod(dayOf(s));
    return { start: iso(p.start), end: iso(p.end), winter: p.winter, year: p.year };
  });
  const closed = scheduleJs.closedDays(cases.closedYears);
  out.closedDays = { full: [...closed.full].sort(), afternoon: [...closed.afternoon].sort() };
  out.buildSchedule = cases.schedule.map((s) => {
    const { moduleOfCourse } = buildModules(s.courses, s.custom, {});
    const modules = buildModules(s.courses, s.custom, {}).modules;
    const moduleOf = (courseId) => (String(courseId).startsWith("mod-") ? courseId : moduleOfCourse.get(courseId));
    const r = scheduleJs.buildSchedule({ orga: s.orga, cfg: s.cfg, moduleOf, modules, today: dayOf(s.today) });
    return { events: r.events, slotsByModule: mapToObj(r.slotsByModule) };
  });
  out.overlaps = cases.overlaps.map(([existing, ev]) => scheduleJs.overlaps(existing, ev));
  out.uniDates = uniDates();
  out.collation = cases.collation.map(({ strings, numeric }) => {
    const opts = numeric ? ["de", { numeric: true }] : [];
    const sorted = strings
      .map((s, i) => [s, i])
      .sort((a, b) => a[0].localeCompare(b[0], ...opts))
      .map(([, i]) => i);
    const signs = sorted.slice(1).map((i, k) => Math.sign(strings[sorted[k]].localeCompare(strings[i], ...opts)));
    return { sorted, signs };
  });
  return out;
}

// ------------------------------------------------------------------ Start

async function main() {
  const [mode, file] = process.argv.slice(2);
  let result;
  if (mode === "read") {
    result = {};
    for (const name of ["getFiles", "getDeadlines", "getCustomEvents", "getDoneDeadlines", "getCalendars"]) {
      result[name] = await callSafe(name, []);
    }
    const { modules, moduleOfCourse } = backend.currentModules();
    result.currentModules = { modules, moduleOfCourse: mapToObj(moduleOfCourse) };
  } else if (mode === "scenario") {
    const steps = JSON.parse(fs.readFileSync(file, "utf8"));
    result = [];
    for (const [name, args] of steps) result.push(await callSafe(name, args));
  } else if (mode === "pure") {
    result = pure(JSON.parse(fs.readFileSync(file, "utf8")));
  } else if (mode === "payload") {
    result = listCoursesPayload(JSON.parse(fs.readFileSync(file, "utf8")));
  } else {
    console.error("Modus: read | scenario <datei> | pure <datei> | payload <datei>");
    process.exit(2);
  }
  process.stdout.write(JSON.stringify(result));
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});

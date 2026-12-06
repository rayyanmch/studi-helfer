/**
 * Kurseinrichtung: Kursliste für die Einrichtung (listCourses) und Speichern der Auswahl (saveSetup).
 * Ohne Electron, damit main.js und der Paritätstest (mobile/parity/node_dump.js) denselben Code nutzen.
 * Python-Gegenstück: services/ilias-sync/studi_sync/appapi/files.py (courses_payload, save_setup).
 *
 * Quellen (desktop/lib/sources.js): Eine Einrichtung speichert immer nur die Kurse ihrer Quelle, die der anderen
 * bleiben stehen (keptOnSave). Ohne Moodle-Einträge in config.json verhält sich alles wie vorher.
 */

const fs = require("node:fs");
const path = require("node:path");
const backend = require("./backend");
const { buildModules } = require("./modules");
const sources = require("./sources");

const { ILIAS, MOODLE } = sources;

/** listCourses() nach dem Helfer-Aufruf: Auswahl aus config.json, Module für die Einrichtung. */
function coursesPayload(resCourses) {
  const cfg = backend.loadConfig();
  const saved = new Map(cfg.courses.map((c) => [c.id, c]));
  // Erste Einrichtung = noch kein ILIAS-Kurs gespeichert (Moodle-Kurse zählen nicht, sonst schlüge die
  // ILIAS-Einrichtung nach einer Moodle-Einrichtung nichts mehr vor). Ungültige Einträge zählen wie bisher mit.
  const firstSetup = !cfg.courses.some((c) => sources.courseSource(c) !== MOODLE);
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
  // Module für die Einrichtung: Kurs + Übung + Übungsgruppe als eine Kachel.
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
      // Vorschlag: aktuelles Semester und mindestens ein richtiger Kurs (Gruppen wie „Altklausuren“ nur auf Wunsch)
      suggested: m.semester === "current" && !groupsOnly && parts.some((p) => p.suggested || p.kind === "crs"),
      selected: parts.some((p) => p.selected),
      videos: parts.some((p) => p.videos),
    };
  });
  return { ok: true, courses, modules: out };
}

/**
 * Speichert Zielordner und Kursauswahl einer Quelle. Ordnernamen werden einmal vergeben und bleiben dann stabil.
 * setup.source fehlt oder "ilias": ILIAS wie bisher; "moodle": nur mit Schalter an und Moodle-Konto.
 * Gibt bei Erfolg { ok: true, firstSchedule } zurück; den launchd-Zeitplan setzt main.js (applySchedule).
 * @param {{targetDir?: string, source?: string, courses: {id: string, kind: string, refId: string, title: string, selected: boolean, videos?: boolean}[]}} setup
 */
function saveSetup(setup, env = process.env) {
  const cfg = backend.loadConfig();
  if (!setup || !Array.isArray(setup.courses)) {
    return { ok: false, code: "invalid", message: "Invalid setup." };
  }
  const source = setup.source === undefined || setup.source === null ? ILIAS : setup.source;
  if (source !== ILIAS && source !== MOODLE) {
    return { ok: false, code: "invalid", message: "Invalid setup." };
  }
  if (source === MOODLE && !sources.moodleSwitch(cfg, env)) {
    return { ok: false, code: "invalid", message: "Moodle is turned off." };
  }
  if (source === MOODLE && !sources.moodleAccount(cfg)) {
    return { ok: false, code: "not_logged_in", message: "You are not signed in to Moodle." };
  }
  const targetDir = setup.targetDir || cfg.targetDir || backend.DEFAULT_TARGET;
  if (!path.isAbsolute(targetDir)) {
    return { ok: false, code: "invalid", message: "The destination folder must be an absolute path." };
  }
  // Gespeicherte Ordner: ILIAS wie bisher aus allen Einträgen, Moodle nur aus gültigen Moodle-Kursen.
  const own = source === ILIAS ? cfg.courses : cfg.courses.filter((c) => sources.courseSource(c) === MOODLE);
  const saved = new Map(own.map((c) => [c.id, c]));
  // Ordner, die stehen bleiben (andere Quelle, auch lockere ILIAS-Einträge): nichts darauf, darin oder darüber.
  const other = sources.foldersInUse(cfg.courses, source);
  // Untereinander vergleicht ILIAS wie bisher ohne Groß/klein, Moodle in Vergleichsform (wie APFS).
  const ownKey = source === ILIAS ? (f) => f.toLowerCase() : sources.folderKey;
  const used = new Set();
  const taken = (f) => used.has(ownKey(f)) || sources.folderClash(f, other);
  const courses = [];
  for (const c of setup.courses) {
    if (source === ILIAS) {
      if (!/^(crs|grp)-\d+$/.test(c.id) || String(c.refId) !== c.id.split("-")[1]) continue;
    } else if (c === null || typeof c !== "object" || sources.courseSource({ id: c.id, refId: String(c.refId) }) !== MOODLE) {
      continue;
    }
    const title = source === ILIAS ? String(c.title) : sources.cleanTitle(String(c.title));
    // Ein gespeicherter Ordner bleibt, solange er keinen bleibenden Ordner berührt; sonst neu aus dem Titel (ohne „/“),
    // damit der Zusatz sicher aus einem fremden Baum herausführt (sonst endlose Schleife, Prüfer R28).
    const prev = saved.get(c.id)?.folder;
    const base = prev && !sources.folderClash(prev, other) ? prev : backend.folderName(title);
    let folder = base;
    if (taken(folder)) folder = `${base} (${c.refId})`;
    for (let n = 2; taken(folder); n++) folder = `${base} (${c.refId}, ${n})`;
    used.add(ownKey(folder));
    const semester = ["current", "past", "unknown"].includes(c.semester) ? c.semester : undefined;
    if (source === ILIAS) {
      courses.push({
        id: c.id,
        kind: c.kind === "grp" ? "grp" : "crs",
        refId: String(c.refId),
        title,
        folder,
        semester,
        parent: typeof c.parent === "string" && /^crs-\d+$/.test(c.parent) ? c.parent : null,
        selected: Boolean(c.selected),
        videos: Boolean(c.videos),
      });
    } else {
      // Form aus docs/moodle/README.md („Konfiguration“); Videos gibt es bei Moodle nicht als eigene Wahl.
      courses.push({
        id: c.id,
        source: MOODLE,
        kind: "crs",
        refId: String(c.refId),
        title,
        folder,
        semester,
        parent: null,
        selected: Boolean(c.selected),
      });
    }
  }
  cfg.targetDir = targetDir;
  const kept = sources.keptOnSave(cfg.courses, source);
  cfg.courses = source === ILIAS ? courses.concat(kept) : kept.concat(courses);
  const firstSchedule = !fs.existsSync(path.join(backend.DATA_DIR, "schedule-set"));
  if (firstSchedule) {
    cfg.schedule = { enabled: true, time: "07:00" };
    fs.writeFileSync(path.join(backend.DATA_DIR, "schedule-set"), "");
  }
  backend.saveConfig(cfg);
  // Ordner an die Module anpassen („~/Uni/Mathe I/Exercises“), bestehende werden verschoben.
  backend.applyLayout();
  return { ok: true, firstSchedule, schedule: cfg.schedule };
}

module.exports = { coursesPayload, saveSetup };

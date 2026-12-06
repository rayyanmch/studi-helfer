"use strict";
// Quellen (ILIAS, Moodle) und der Moodle-Schalter: reine Regeln ohne Nebenwirkungen.
// Gleiche Regeln wie services/ilias-sync/studi_sync/sources.py (dort beschrieben); services/ilias-sync/tests/
// test_sources.py vergleicht beide. Noch nirgends eingebunden (M3, docs/moodle/README.md „Schalter und Quellen“).

const ILIAS = "ilias";
const MOODLE = "moodle";
const SOURCES = [ILIAS, MOODLE]; // Reihenfolge in der Kursliste: erst ILIAS, dann Moodle
const SWITCH_ENV = "ORDO_MOODLE";
const LOGINS = ["password", "sso"];
const SECRET_KEYS = ["token", "privatetoken", "password", "wstoken"];

const ID_RE = /^(crs|grp|mdl)-([1-9][0-9]{0,17})$/;
const LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
const URL_RE = new RegExp(
  `^(?:(https)://(${LABEL}(?:\\.${LABEL})*)(?::([1-9][0-9]{0,4}))?((?:/[A-Za-z0-9._~%+-]+)*)` +
    "|(http)://(localhost|127\\.0\\.0\\.1|\\[::1\\])(?::([1-9][0-9]{0,4}))?((?:/[A-Za-z0-9._~%+-]+)*))$",
);
const TAIL_PAGES = ["/login/index.php", "/my/courses.php", "/my/index.php", "/my", "/index.php"];
const BAD_CHAR = /[\p{C}\p{Z}]/u; // Unicode-Kategorien C* und Z*, wie unicodedata.category in Python

function isObject(x) {
  return x !== null && typeof x === "object" && !Array.isArray(x);
}

function has(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

/** Ist der Moodle-Weg an? ORDO_MOODLE=1/0 gewinnt (nur im Vordergrund), sonst moodle.enabled === true. */
function moodleSwitch(cfg, env = process.env) {
  const value = env[SWITCH_ENV];
  if (value === "1") return true;
  if (value === "0") return false;
  const block = isObject(cfg) ? cfg.moodle : undefined;
  return isObject(block) && block.enabled === true;
}

/** "ilias", "moodle" oder null (ungültiger Eintrag). */
function courseSource(course) {
  if (!isObject(course) || typeof course.id !== "string") return null;
  const m = ID_RE.exec(course.id);
  if (!m || course.refId !== m[2]) return null; // refId nur als Text (so schreibt ihn saveSetup)
  const source = m[1] === "mdl" ? MOODLE : ILIAS;
  // undefined und null zählen beide als „nicht angegeben“ (wie None in Python)
  if (course.source !== undefined && course.source !== null && course.source !== source) return null;
  return source;
}

/** Kurse einer Quelle in der Reihenfolge der Konfiguration; Moodle-Kurse nur mit Schalter an. */
function coursesOf(cfg, source, env = process.env, selectedOnly = true) {
  if (!SOURCES.includes(source)) throw new Error(`unbekannte Quelle: ${source}`);
  if (source === MOODLE && !moodleSwitch(cfg, env)) return [];
  const courses = isObject(cfg) ? cfg.courses : undefined;
  if (!Array.isArray(courses)) return [];
  return courses.filter((c) => courseSource(c) === source && (!selectedOnly || c.selected === true));
}

/** Neue Kursliste beim Speichern einer Quelle: die andere Quelle bleibt, ungültige Einträge fallen weg, erst ILIAS. */
function replaceCourses(existing, incoming, source) {
  if (!SOURCES.includes(source)) throw new Error(`unbekannte Quelle: ${source}`);
  const lists = { [ILIAS]: [], [MOODLE]: [] };
  for (const c of Array.isArray(existing) ? existing : []) {
    const s = courseSource(c);
    if (s !== null && s !== source) lists[s].push(c);
  }
  for (const c of Array.isArray(incoming) ? incoming : []) {
    if (courseSource(c) === source) lists[source].push(c);
  }
  return SOURCES.flatMap((s) => lists[s]);
}

/** Vergleichsform eines Ordnernamens: APFS unterscheidet weder Groß/klein (auch ß/SS, ς/σ, ſ/s) noch NFC/NFD. */
function folderKey(name) {
  return name.normalize("NFC").toUpperCase().toLowerCase().normalize("NFC");
}

function byCodePoint(a, b) {
  const x = Array.from(a, (ch) => ch.codePointAt(0));
  const y = Array.from(b, (ch) => ch.codePointAt(0));
  for (let i = 0; i < Math.min(x.length, y.length); i++) if (x[i] !== y[i]) return x[i] - y[i];
  return x.length - y.length;
}

/** Ordner (Vergleichsform, sortiert) der gültigen Kurse aller anderen Quellen: für die Menge used in saveSetup. */
function foldersInUse(existing, exceptSource) {
  if (!Array.isArray(existing)) return [];
  const keys = new Set();
  for (const c of existing) {
    const s = courseSource(c);
    if (s !== null && s !== exceptSource && typeof c.folder === "string" && c.folder !== "") keys.add(folderKey(c.folder));
  }
  return [...keys].sort(byCodePoint);
}

function textOk(value) {
  return typeof value === "string" && value !== "" && !BAD_CHAR.test(value);
}

/** Adresse in der Form von normalize_url in services/ilias-sync/studi_sync/moodle/client.py. */
function moodleUrlOk(url) {
  const m = typeof url === "string" ? URL_RE.exec(url) : null;
  if (!m) return false;
  if (m[1] && m[2].length > 253) return false; // Gesamtlänge des Hosts wie client.py
  const [scheme, port, path] = m[1] ? [m[1], m[3], m[4]] : [m[5], m[7], m[8]];
  if (port !== undefined && (Number(port) > 65535 || Number(port) === (scheme === "https" ? 443 : 80))) return false;
  return !TAIL_PAGES.some((tail) => path.endsWith(tail));
}

/** Gültiges Moodle-Konto aus dem Block moodle oder null, unabhängig vom Schalter; ein Block mit Geheimnissen ist ungültig. */
function moodleAccount(cfg) {
  const block = isObject(cfg) ? cfg.moodle : undefined;
  if (!isObject(block) || SECRET_KEYS.some((k) => has(block, k))) return null;
  const { url, username, login } = block;
  if (!moodleUrlOk(url) || !textOk(username) || !LOGINS.includes(login)) return null;
  return { url, username, login };
}

/** ILIAS-Kennung (Feld username wie heute) oder null. */
function iliasAccount(cfg) {
  const value = isObject(cfg) ? cfg.username : undefined;
  return textOk(value) ? value : null;
}

module.exports = {
  ILIAS, MOODLE, SOURCES, SWITCH_ENV, moodleSwitch, courseSource, coursesOf, replaceCourses, folderKey, foldersInUse,
  moodleUrlOk, moodleAccount, iliasAccount,
};

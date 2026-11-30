// Abgleich zwischen Geräten (Vertrag: docs/sync.md, Typen: SyncBackendApi in web/src/lib/desktop.ts).
// window.studi.sync → IPC „studi:sync:*“ → hier. Gegenstück auf dem iPad: studi_sync/appapi/syncfiles.py
// (gleiches Verhalten, Paritätstest mobile/parity/sync_parity.py).
//
// Der Abgleich selbst läuft in der Oberfläche (web/src/lib/sync/). Hier nur: Marken, Dateien lesen, Änderungen
// auf erlaubten Wegen anwenden (Werte gesäubert mit denselben Regeln wie die Aktionen in backend.js/study.js),
// danach Folgen auslösen, und die PDFs der Lernzettel hoch- und herunterladen.

const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const backend = require("./backend");
const { pdfPathFor } = require("./study");

const DATA_DIR = backend.DATA_DIR;
const MAX_BLOB = 25 * 1024 * 1024; // wie der Speicher-Bucket „sheets“
const BAD_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const SHA = /^[0-9a-f]{64}$/;
const CARD_ID = /^[0-9a-f]{16}:\d+$/;
const DEVICE_ID = /^[a-z0-9]{12}$/;
const LOG_DAYS = 400; // fremde Lernstatistik nur so weit zurück

const fail = (code, message) => ({ ok: false, code, message });
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const okKey = (k, max) => typeof k === "string" && k.length > 0 && k.length <= max && !BAD_KEYS.has(k);
const okCount = (n) => Number.isInteger(n) && n >= 0;
const json = (v) => JSON.stringify(v);

function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return fallback;
  }
}

/** Erst tmp, dann umbenennen (nie halbe Dateien). Format wie der jeweilige Schreiber: backend.js eingerückt, study.js kompakt. */
function writeFile(full, data, pretty) {
  fs.mkdirSync(path.dirname(full), { recursive: true });
  const tmp = `${full}.sync.tmp`;
  fs.writeFileSync(tmp, pretty ? JSON.stringify(data, null, 2) : JSON.stringify(data));
  fs.renameSync(tmp, full);
}

function stampOf(full) {
  try {
    const st = fs.statSync(full);
    return `${st.mtimeMs}:${st.size}`;
  } catch {
    return "";
  }
}

function localDay(offsetDays = 0) {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// ------------------------------------------------------------------ Wege je Datei

function patchDone(data, op) {
  const [way, id, ...rest] = op.path;
  if (way !== "done" || rest.length || !okKey(id, 300)) return false; // Id-Regel wie setDeadlineDone
  if (!isObj(data.done)) data.done = {};
  if (op.op === "set" && okCount(op.value)) data.done[id] = op.value;
  else if (op.op === "del") delete data.done[id];
  else return false;
  return true;
}

function patchCustomEvents(data, op) {
  const [way, ...rest] = op.path;
  if (rest.length) return false;
  if (!Array.isArray(data.events)) data.events = [];
  if (!Array.isArray(data.hidden)) data.hidden = [];
  if (way === "events") {
    if (op.op === "pull") {
      data.events = data.events.filter((e) => !(e && e.id === op.id));
      return true;
    }
    if (op.op !== "put" || !isObj(op.value) || op.value.id !== op.id) return false;
    const clean = backend.cleanEvent(op.value);
    if (!clean) return false;
    const i = data.events.findIndex((e) => e && e.id === clean.id);
    if (i >= 0) data.events[i] = clean;
    else if (data.events.length < 500) data.events.push(clean); // Obergrenze wie saveCustomEvent
    else return false;
    return true;
  }
  if (way === "hidden") {
    // Regeln wie setEventHidden („*“ = alle zeigen gibt es nur als Aktion, nicht als Datensatz)
    if (typeof op.value !== "string" || !op.value || op.value.length > 300 || op.value === "*") return false;
    if (op.op === "add") {
      if (!data.hidden.includes(op.value)) data.hidden.push(op.value);
      data.hidden = data.hidden.slice(-2000);
    } else if (op.op === "rm") data.hidden = data.hidden.filter((h) => h !== op.value);
    else return false;
    return true;
  }
  return false;
}

function patchSeen(data, op) {
  const [way, id, ...rest] = op.path;
  if (way !== "seen" || rest.length || !okKey(id, 1000)) return false;
  if (!isObj(data.seen)) data.seen = {};
  if (op.op === "set" && okCount(op.value)) {
    const cur = Object.hasOwn(data.seen, id) ? data.seen[id] : null;
    data.seen[id] = typeof cur === "number" && cur > op.value ? cur : op.value; // gesehen: größerer Zeitpunkt gewinnt
  } else if (op.op === "del") delete data.seen[id];
  else return false;
  return true;
}

function patchConfig(cfg, op) {
  const [way, mod, field, ...rest] = op.path;
  if (rest.length) return false;
  if (way === "slotChoices") {
    // Regeln wie setSlotChoice: Modul „mod-…“, Schlüssel bis 80 Zeichen, leere Liste → Eintrag weg
    if (field !== undefined || !okKey(mod, 100) || !mod.startsWith("mod-")) return false;
    const okSlot = (k) => typeof k === "string" && k.length <= 80;
    if (!isObj(cfg.slotChoices)) cfg.slotChoices = {};
    const cur = Array.isArray(cfg.slotChoices[mod]) ? cfg.slotChoices[mod] : [];
    let next;
    if (op.op === "add" && okSlot(op.value)) next = cur.includes(op.value) ? cur : [...cur, op.value];
    else if (op.op === "rm" && typeof op.value === "string") next = cur.filter((k) => k !== op.value);
    else if (op.op === "set" && Array.isArray(op.value) && op.value.every(okSlot)) next = [...new Set(op.value)];
    else if (op.op === "del") next = [];
    else return false;
    if (next.length) cfg.slotChoices[mod] = next;
    else delete cfg.slotChoices[mod];
    return true;
  }
  if (way === "modules") {
    if (!okKey(mod, 100) || !mod.startsWith("mod-")) return false;
    if (!isObj(cfg.modules)) cfg.modules = {};
    const entry = isObj(cfg.modules[mod]) ? { ...cfg.modules[mod] } : {};
    if (field === "name" && op.op === "set" && typeof op.value === "string") {
      const clean = op.value.replace(/\s+/g, " ").trim().slice(0, 40); // Namensregel wie renameModule
      if (clean) entry.name = clean;
      else delete entry.name;
    } else if (field === "color" && op.op === "set" && backend.COLORS.includes(op.value)) entry.color = op.value;
    else if ((field === "name" || field === "color") && op.op === "del") delete entry[field];
    else return false;
    if (Object.keys(entry).length) cfg.modules[mod] = entry;
    else delete cfg.modules[mod];
    return true;
  }
  if (way === "calendars" && mod === undefined) {
    if (!Array.isArray(cfg.calendars)) cfg.calendars = [];
    if (op.op === "pull") {
      cfg.calendars = cfg.calendars.filter((c) => !(c && c.id === op.id));
      return true;
    }
    const v = op.value;
    if (op.op !== "put" || !/^cal-[0-9a-z]{1,16}$/.test(op.id) || !isObj(v) || v.id !== op.id || typeof v.url !== "string") return false;
    const url = v.url.trim();
    if (url.length > 2000 || !/^(https?|webcals?):\/\/\S/i.test(url)) return false;
    // Name wie saveCalendar
    const cal = { id: op.id, url, name: String(v.name || "").trim().slice(0, 40) || "Calendar" };
    const i = cfg.calendars.findIndex((c) => c && c.id === op.id);
    if (i >= 0) cfg.calendars[i] = cal;
    else if (cfg.calendars.length < 50) cfg.calendars.push(cal);
    else return false;
    return true;
  }
  return false; // u. a. „courses“: wird nie geschrieben (nur Vorauswahl für die Einrichtung)
}

function patchCards(data, op) {
  const [id, ...rest] = op.path;
  if (rest.length || typeof id !== "string" || !CARD_ID.test(id)) return false;
  if (op.op === "del") {
    delete data[id];
    return true;
  }
  const v = op.value;
  if (op.op !== "set" || !isObj(v) || !okCount(v.box) || v.box > 5 || !okCount(v.reviews)) return false;
  if (v.due != null && !(typeof v.due === "string" && ISO_DAY.test(v.due))) return false;
  data[id] = { box: v.box, reviews: v.reviews, ...(v.due != null ? { due: v.due } : {}), ...(v.suspended === true ? { suspended: true } : {}) };
  return true;
}

function patchAnalyses(data, op) {
  const [sha, ...rest] = op.path;
  if (rest.length || typeof sha !== "string" || !SHA.test(sha)) return false;
  if (op.op === "del") {
    delete data[sha];
    return true;
  }
  // get() in study.js braucht cards als Liste
  if (op.op !== "set" || !isObj(op.value) || !Array.isArray(op.value.cards) || !op.value.cards.every(isObj)) return false;
  const { id: _id, ...analysis } = op.value; // die Kurz-Id bildet get() selbst
  data[sha] = analysis;
  return true;
}

/** Eigener Glossar-Eintrag, Regeln wie glossarySave in study.js. */
function cleanGlossaryEntry(e) {
  const cut = (x, n) => String(x ?? "").slice(0, n);
  return {
    id: cut(e.id, 64),
    kind: e.kind === "formula" ? "formula" : "term",
    term: cut(e.term, 300),
    definition: cut(e.definition, 4000),
    note: cut(e.note, 1000),
    at: Number(e.at) || Date.now(),
  };
}

function cleanGlossaryEdit(v) {
  const cut = (x, n) => String(x ?? "").slice(0, n);
  return {
    ...(v.term != null ? { term: cut(v.term, 300) } : {}),
    ...(v.definition != null ? { definition: cut(v.definition, 4000) } : {}),
    ...(v.hidden ? { hidden: true } : {}),
  };
}

function patchGlossary(all, op) {
  const [mod, part, key, ...rest] = op.path;
  if (rest.length || !okKey(mod, 100)) return false;
  const g = isObj(all[mod]) ? all[mod] : {};
  let custom = Array.isArray(g.custom) ? [...g.custom] : [];
  const edits = isObj(g.edits) ? { ...g.edits } : {};
  if (part === "custom" && key === undefined) {
    if (op.op === "pull") custom = custom.filter((e) => !(e && e.id === op.id));
    else if (op.op === "put" && op.id.length <= 64 && isObj(op.value)) {
      const entry = cleanGlossaryEntry({ ...op.value, id: op.id });
      const i = custom.findIndex((e) => e && e.id === entry.id);
      if (i >= 0) custom[i] = entry;
      else if (custom.length < 2000) custom.push(entry);
      else return false;
    } else return false;
  } else if (part === "edits" && okKey(key, 400)) {
    if (op.op === "set" && isObj(op.value)) edits[key] = cleanGlossaryEdit(op.value);
    else if (op.op === "del") delete edits[key];
    else return false;
  } else return false;
  if (custom.length || Object.keys(edits).length) all[mod] = { custom, edits };
  else delete all[mod];
  return true;
}

function patchWeekTitles(data, op) {
  const [mod, ...rest] = op.path;
  if (rest.length || !okKey(mod, 100)) return false;
  if (op.op === "del") {
    delete data[mod];
    return true;
  }
  const v = op.value;
  if (op.op !== "set" || !isObj(v) || typeof v.sig !== "string" || v.sig.length > 128 || !isObj(v.titles)) return false;
  const titles = {};
  for (const [k, t] of Object.entries(v.titles)) if (/^w\d{1,2}$/.test(k) && typeof t === "string") titles[k] = t.slice(0, 60);
  data[mod] = { sig: v.sig, titles, at: Number.isFinite(v.at) ? v.at : 0 };
  return true;
}

function patchLog(log, op) {
  const [way, dev, field, day, ...rest] = op.path;
  if (way !== "remote" || rest.length || typeof dev !== "string" || !DEVICE_ID.test(dev)) return false;
  if (!isObj(log.remote)) log.remote = {};
  if (field === undefined) {
    if (op.op !== "del") return false;
    delete log.remote[dev];
    return true;
  }
  if ((field !== "days" && field !== "newDays") || typeof day !== "string" || !ISO_DAY.test(day)) return false;
  const entry = isObj(log.remote[dev]) ? { ...log.remote[dev] } : {};
  const counts = isObj(entry[field]) ? { ...entry[field] } : {};
  if (op.op === "set" && okCount(op.value)) counts[day] = op.value;
  else if (op.op === "del") delete counts[day];
  else return false;
  entry[field] = counts;
  log.remote[dev] = entry;
  return true;
}

/** Fremde Lernstatistik: nur die letzten 400 Tage, leere Einträge weg. */
function tidyLog(log) {
  if (!isObj(log.remote)) return;
  const oldest = localDay(-LOG_DAYS);
  for (const [dev, entry] of Object.entries(log.remote)) {
    if (!isObj(entry)) {
      delete log.remote[dev];
      continue;
    }
    for (const field of ["days", "newDays"]) {
      if (!isObj(entry[field])) continue;
      for (const day of Object.keys(entry[field])) if (day < oldest) delete entry[field][day];
      if (!Object.keys(entry[field]).length) delete entry[field];
    }
    if (!Object.keys(entry).length) delete log.remote[dev];
  }
  if (!Object.keys(log.remote).length) delete log.remote;
}

function patchSheets(store, op) {
  const [way, ...rest] = op.path;
  if (way !== "sheets" || rest.length) return false;
  if (!Array.isArray(store.sheets)) store.sheets = [];
  if (op.op === "pull") {
    store.sheets = store.sheets.filter((s) => !(s && s.id === op.id));
    return true;
  }
  if (op.op !== "put" || op.id.length > 64 || !/^[A-Za-z0-9_-]+$/.test(op.id) || !isObj(op.value) || op.value.id !== op.id) return false;
  const { pdf: _ignored, ...next } = op.value; // Pfad gilt nur auf dem Gerät, das die PDF hat
  if (next.pdfSha !== undefined && !(typeof next.pdfSha === "string" && SHA.test(next.pdfSha))) return false;
  if (next.pdfSize !== undefined && !okCount(next.pdfSize)) return false;
  const i = store.sheets.findIndex((s) => s && s.id === op.id);
  const cur = i >= 0 ? store.sheets[i] : null;
  // Lokale PDF bleibt, außer sie ist nachweislich eine andere Fassung (pdfSha geändert)
  if (cur && typeof cur.pdf === "string" && cur.pdf && !(cur.pdfSha && next.pdfSha && cur.pdfSha !== next.pdfSha)) next.pdf = cur.pdf;
  if (i >= 0) store.sheets[i] = next;
  else {
    // neueste zuerst, wie createSheet
    const at = (s) => Number(s && s.createdAt) || 0;
    const pos = store.sheets.findIndex((s) => at(s) < at(next));
    if (pos < 0) store.sheets.push(next);
    else store.sheets.splice(pos, 0, next);
  }
  return true;
}

/**
 * Dateien, die der Abgleich lesen und ändern darf. empty = Standard, wenn die Datei fehlt (wie backend.js/study.js),
 * pretty = eingerückt geschrieben (Dateien von backend.js), effects = Folgen je geändertem Weg.
 */
const FILES = {
  "deadlines-done.json": { empty: () => ({ done: {} }), pretty: true, apply: patchDone, effects: { done: ["deadlines"] } },
  "custom-events.json": { empty: () => ({ events: [], hidden: [] }), pretty: true, apply: patchCustomEvents, effects: { events: ["deadlines"], hidden: ["deadlines"] } },
  "seen.json": { empty: () => ({ seen: {} }), pretty: true, apply: patchSeen, effects: { seen: ["files"] } },
  "config.json": {
    empty: () => backend.loadConfig(),
    pretty: true,
    apply: patchConfig,
    effects: { modules: ["layout", "deadlines", "files"], calendars: ["calendars", "deadlines"], slotChoices: ["deadlines", "files"] },
  },
  "study/cards.json": { empty: () => ({}), apply: patchCards },
  "study/log.json": { empty: () => ({ days: {} }), apply: patchLog, tidy: tidyLog },
  "study/analyses.json": { empty: () => ({}), apply: patchAnalyses },
  "study/sheets.json": { empty: () => ({ sheets: [] }), apply: patchSheets },
  "study/glossary.json": { empty: () => ({}), apply: patchGlossary },
  "study/week-titles.json": { empty: () => ({}), apply: patchWeekTitles },
};
const EFFECT_ORDER = ["layout", "calendars", "deadlines", "files"];
const OPS = new Set(["set", "del", "put", "pull", "add", "rm"]);

function load(file) {
  if (file === "config.json") return backend.loadConfig();
  const data = readJson(path.join(DATA_DIR, file), null);
  return isObj(data) ? data : FILES[file].empty();
}

function validOp(op) {
  if (!isObj(op) || !OPS.has(op.op) || !Array.isArray(op.path) || op.path.length < 1 || op.path.length > 6) return false;
  if (!op.path.every((s) => okKey(s, 512))) return false;
  return op.op !== "put" && op.op !== "pull" ? true : okKey(op.id, 512);
}

// ------------------------------------------------------------------ Schnittstelle

/**
 * @param {{ notify?: (effects: string[]) => void, refreshCalendars?: () => Promise<unknown>|void, fetchImpl?: typeof fetch }} deps
 *   notify: Fenster benachrichtigen („deadlines“, „files“); refreshCalendars: Kalender-Abos im Hintergrund neu holen.
 */
function createSyncFiles({ notify = () => {}, refreshCalendars = () => {}, fetchImpl = globalThis.fetch } = {}) {
  function stamps() {
    return Object.fromEntries(Object.keys(FILES).map((f) => [f, stampOf(path.join(DATA_DIR, f))]));
  }

  function read(file) {
    if (!Object.hasOwn(FILES, file)) return fail("invalid", "Unknown file.");
    const stamp = stampOf(path.join(DATA_DIR, file)); // vor dem Lesen: ändert sich die Datei dazwischen, liest der nächste Durchlauf neu
    return { ok: true, data: load(file), stamp };
  }

  function patch(file, ops) {
    if (!Object.hasOwn(FILES, file)) return fail("invalid", "Unknown file.");
    if (!Array.isArray(ops)) return fail("invalid", "Invalid changes.");
    const spec = FILES[file];
    const full = path.join(DATA_DIR, file);
    const data = load(file);
    const beforeText = json(data);
    const before = JSON.parse(beforeText);
    let applied = 0;
    let rejected = 0;
    for (const op of ops) {
      let ok = false;
      try {
        ok = validOp(op) && spec.apply(data, op);
      } catch (e) {
        console.error("[sync] patch", file, e.message);
      }
      if (ok) applied += 1;
      else rejected += 1;
    }
    if (applied) spec.tidy?.(data);
    const effects = new Set();
    if (json(data) !== beforeText) {
      writeFile(full, data, spec.pretty);
      for (const [way, list] of Object.entries(spec.effects || {})) if (json(data[way]) !== json(before[way])) for (const e of list) effects.add(e);
    }
    const out = EFFECT_ORDER.filter((e) => effects.has(e));
    if (effects.has("layout")) {
      try {
        backend.applyLayout(); // Ordner zieht mit dem Modulnamen um (wie renameModule); läuft ein Abruf, beim nächsten Start
      } catch (e) {
        console.error("[sync] layout", e);
      }
    }
    if (effects.has("calendars")) {
      Promise.resolve()
        .then(() => refreshCalendars())
        .catch((e) => console.error("[sync] calendars", e));
    }
    if (out.length) notify(out);
    return { ok: true, stamp: stampOf(full), applied, rejected, effects: out };
  }

  // ---------------------------------------------------------------- PDFs der Lernzettel

  const SHEETS = path.join(DATA_DIR, "study", "sheets.json");
  const sha256 = (buf) => crypto.createHash("sha256").update(buf).digest("hex");

  function sheetOf(ref) {
    if (!isObj(ref) || ref.kind !== "sheet" || typeof ref.id !== "string" || !ref.id) return null;
    const store = readJson(SHEETS, { sheets: [] });
    return (Array.isArray(store?.sheets) ? store.sheets : []).find((s) => s && s.id === ref.id) || null;
  }

  /** PDF nur aus dem Uni-Ordner oder dem PDF-Ordner der App-Daten (wie pdfPathFor). */
  function localPdf(sheet) {
    const p = sheet?.pdf;
    if (typeof p !== "string" || !path.isAbsolute(p) || !/\.pdf$/i.test(p)) return null;
    const rel = path.relative(path.join(DATA_DIR, "study", "pdf"), path.resolve(p));
    if (!backend.insideTarget(p) && (rel.startsWith("..") || path.isAbsolute(rel))) return null;
    try {
      return fs.statSync(p).isFile() ? p : null;
    } catch {
      return null;
    }
  }

  function okUrl(u) {
    try {
      const url = new URL(u);
      // http nur für ein lokales Supabase beim Entwickeln
      return url.protocol === "https:" || (url.protocol === "http:" && ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname));
    } catch {
      return false;
    }
  }

  /** pdf, pdfSha, pdfSize eines Lernzettels setzen (frisch gelesen, das Laden dauert). */
  function setSheetPdf(id, pdf, sha, size) {
    const store = readJson(SHEETS, null);
    if (!isObj(store) || !Array.isArray(store.sheets)) return;
    const sheet = store.sheets.find((s) => s && s.id === id);
    if (!sheet || (sheet.pdf === pdf && sheet.pdfSha === sha && sheet.pdfSize === size)) return;
    Object.assign(sheet, { pdf, pdfSha: sha, pdfSize: size });
    writeFile(SHEETS, store, false);
  }

  function blobInfo(ref) {
    const sheet = sheetOf(ref);
    if (!sheet) return fail("invalid", "This study sheet no longer exists.");
    const p = localPdf(sheet);
    if (!p) return { ok: true, exists: false };
    const buf = fs.readFileSync(p);
    return { ok: true, exists: true, sha: sha256(buf), size: buf.length };
  }

  async function blobUpload(ref, signedUrl) {
    const sheet = sheetOf(ref);
    if (!sheet) return fail("invalid", "This study sheet no longer exists.");
    const p = localPdf(sheet);
    if (!p) return fail("invalid", "This study sheet's PDF isn't on this device.");
    if (!okUrl(signedUrl)) return fail("invalid", "Invalid address.");
    const body = fs.readFileSync(p);
    if (body.length > MAX_BLOB) return fail("invalid", "This PDF is too large to sync.");
    const sha = sha256(body);
    let res;
    try {
      res = await fetchImpl(signedUrl, { method: "PUT", headers: { "content-type": "application/pdf" }, body });
    } catch (e) {
      console.error("[sync] upload", e.message);
      return fail("unreachable", "Couldn't reach the server. Check your internet connection.");
    }
    if (!res.ok) {
      console.error("[sync] upload status", res.status);
      return fail("internal", "The server didn't accept the file. Please try again.");
    }
    setSheetPdf(ref.id, p, sha, body.length);
    return { ok: true, sha, size: body.length };
  }

  async function blobDownload(ref, signedUrl, sha) {
    const sheet = sheetOf(ref);
    if (!sheet) return fail("invalid", "This study sheet no longer exists.");
    if (typeof sha !== "string" || !SHA.test(sha)) return fail("invalid", "Invalid checksum.");
    if (!okUrl(signedUrl)) return fail("invalid", "Invalid address.");
    const have = localPdf(sheet);
    if (have) {
      const buf = fs.readFileSync(have);
      if (sha256(buf) === sha) {
        setSheetPdf(ref.id, have, sha, buf.length);
        return { ok: true, path: have };
      }
    }
    let buf;
    try {
      const res = await fetchImpl(signedUrl);
      if (!res.ok) {
        console.error("[sync] download status", res.status);
        return fail("internal", "Couldn't download the study sheet. Please try again.");
      }
      if (Number(res.headers.get("content-length")) > MAX_BLOB) return fail("invalid", "This PDF is too large to sync.");
      buf = Buffer.from(await res.arrayBuffer());
    } catch (e) {
      console.error("[sync] download", e.message);
      return fail("unreachable", "Couldn't reach the server. Check your internet connection.");
    }
    if (buf.length > MAX_BLOB) return fail("invalid", "This PDF is too large to sync.");
    if (sha256(buf) !== sha) return fail("invalid", "The downloaded study sheet was damaged. Please try again.");
    const target = pdfPathFor(sheet, sheet.moduleName); // freier Name, eine alte Fassung bleibt liegen
    fs.mkdirSync(path.dirname(target), { recursive: true });
    const tmp = `${target}.download`;
    fs.writeFileSync(tmp, buf);
    fs.renameSync(tmp, target);
    setSheetPdf(ref.id, target, sha, buf.length);
    return { ok: true, path: target };
  }

  return { stamps, read, patch, blobInfo, blobUpload, blobDownload };
}

function register(handle, deps) {
  const s = createSyncFiles(deps);
  handle("studi:sync:stamps", () => s.stamps());
  handle("studi:sync:read", (file) => s.read(file));
  handle("studi:sync:patch", (file, ops) => s.patch(file, ops));
  handle("studi:sync:blobInfo", (ref) => s.blobInfo(ref));
  handle("studi:sync:blobUpload", (ref, url) => s.blobUpload(ref, url));
  handle("studi:sync:blobDownload", (ref, url, sha) => s.blobDownload(ref, url, sha));
}

module.exports = { register, createSyncFiles, SYNC_FILES: Object.keys(FILES) };

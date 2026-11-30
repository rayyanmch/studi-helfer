#!/usr/bin/env node
// Paritätstest Abgleich + Study, Node-Seite (Quelle der Wahrheit): desktop/lib/sync-files.js und die KI-freien Teile
// von desktop/lib/study.js auf einer Datenkopie. Aufruf nur über sync_parity.py:
//   STUDI_DATA_DIR=<Kopie> node sync_node.js <schritte.json>
// Schritte: [Methode, Argumente] mit Methoden wie window.studi („sync.patch“, „study.review“ …). Ausgabe:
// { results: [...], calendarRefreshes: n, notified: [[…effects]] }. Folgen ohne Netz: Kalender holen ist ersetzt.

const fs = require("node:fs");
const path = require("node:path");

if (!process.env.STUDI_DATA_DIR) {
  console.error("STUDI_DATA_DIR fehlt (nur auf einer Datenkopie laufen lassen)");
  process.exit(2);
}
const REPO = path.resolve(__dirname, "..", "..");
const { createSyncFiles } = require(path.join(REPO, "desktop/lib/sync-files.js"));
const { createStudy } = require(path.join(REPO, "desktop/lib/study.js"));

let calendarRefreshes = 0;
const notified = [];
const sync = createSyncFiles({
  notify: (effects) => notified.push(effects),
  refreshCalendars: () => {
    calendarRefreshes += 1;
  },
});
// Wie register() in study.js, ohne Fenster: Papierkorb = löschen
const study = createStudy({
  packaged: () => false,
  broadcast: () => {},
  BrowserWindow: null,
  shell: { trashItem: async (p) => fs.rmSync(p, { force: true }), openPath: async () => "", showItemInFolder: () => {} },
});

// Argumente wie die Handler in study.js register() bzw. sync-files.js register()
const METHODS = {
  "sync.stamps": () => sync.stamps(),
  "sync.read": (file) => sync.read(file),
  "sync.patch": (file, ops) => sync.patch(file, ops),
  "sync.blobInfo": (ref) => sync.blobInfo(ref),
  "sync.blobUpload": (ref, url) => sync.blobUpload(ref, url),
  "sync.blobDownload": (ref, url, sha) => sync.blobDownload(ref, url, sha),
  "study.get": (paths) => study.get(paths),
  "study.review": (cardId, knew, practice) => study.review(cardId, Boolean(knew), Boolean(practice)),
  "study.suspend": (cardId, on) => study.suspend(cardId, Boolean(on)),
  "study.resetCards": (ids) => study.resetCards(ids),
  "study.sheets": (moduleId) => study.listSheets(moduleId ? String(moduleId) : null),
  "study.deleteSheet": (id) => study.deleteSheet(String(id)),
  "study.sheetState": () => study.sheetState(),
  "study.glossary": (moduleId) => study.glossaryGet(String(moduleId || "")),
  "study.saveGlossary": (moduleId, data) => study.glossarySave(String(moduleId || ""), data),
  "study.weekTitles": (moduleId, moduleName, weeks) => study.weekTitles(String(moduleId || ""), String(moduleName || ""), weeks),
};

async function main() {
  const steps = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
  const results = [];
  for (const [name, args] of steps) {
    const fn = METHODS[name];
    if (!fn) throw new Error(`Unbekannte Methode im Test: ${name}`);
    results.push(await fn(...args));
  }
  process.stdout.write(JSON.stringify({ results, calendarRefreshes, notified }));
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});

// Graph-Ansicht (Courses → „Graph“): Volltext und Themenwörter der PDFs, ohne KI.
// Der Python-Helfer liest den Text (textindex.py, Befehl „text-index“, nur neue/geänderte Dateien) und schreibt
// text-index.json (Wortstämme mit Seiten, für die Suche) und text-topics.json (Themen + ähnliche Dateien).
// Genutzt von der Suche (⌘F) und dem Graph. Hier: lesen, bauen (mit Zwischenständen an die Oberfläche), nach jedem
// Abruf aktuell halten.

const fs = require("fs");
const path = require("path");
const backend = require("./backend");

const INDEX = path.join(backend.DATA_DIR, "text-index.json");
const TOPICS = path.join(backend.DATA_DIR, "text-topics.json");

let running = null; // laufender Bau (Promise), nie zwei gleichzeitig
let progress = null; // { done, total } während des Baus

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return null;
  }
}

/** Gibt es den Index schon? */
function built() {
  return fs.existsSync(INDEX) && fs.existsSync(TOPICS);
}

function create({ packaged, broadcast }) {
  function build() {
    if (running) return running;
    progress = { done: 0, total: 0 };
    broadcast("studi:graph:progress", progress);
    running = backend
      .runHelper(packaged(), ["text-index"], {
        timeoutMs: 20 * 60_000,
        onProgress: (p) => {
          progress = { done: p.done ?? 0, total: p.total ?? 0 };
          broadcast("studi:graph:progress", progress);
        },
      })
      .then((res) => {
        if (res.type === "result" && res.changed) broadcast("studi:graph:changed");
        return res.type === "result"
          ? { ok: true, count: res.count, read: res.read }
          : { ok: false, code: res.code ?? "internal", message: res.message ?? "Could not read your files." };
      })
      .finally(() => {
        running = null;
        progress = null;
        broadcast("studi:graph:progress", null);
      });
    return running;
  }

  return {
    build,
    /** Beim Start und nach jedem Abruf: neue/geänderte PDFs lesen. Fehlt der Index, wird er jetzt gebaut (ca. 30 s
     *  im Hintergrund), damit die Suche (⌘F) schon beim ersten Mal im Text der PDFs findet. */
    refresh() {
      build().catch((e) => console.error("[graph]", e));
    },
    register(handle) {
      handle("studi:graph:topics", () => {
        const data = readJson(TOPICS);
        return data ? { built: data.built ?? null, files: data.files ?? {} } : { built: null, files: {} };
      });
      handle("studi:graph:index", () => {
        const data = readJson(INDEX);
        const files = {};
        for (const [p, e] of Object.entries(data?.files ?? {})) if (e?.t) files[p] = e.t;
        return { built: data?.built ?? null, files };
      });
      handle("studi:graph:build", () => build());
      handle("studi:graph:progress", () => progress);
    },
  };
}

module.exports = { create, built };

// PDF-Vorschau in der App (Suche → Trefferseite). pdf.js liegt fertig in web/public/pdfjs (gleiche Fassung wie
// desktop/lib/vendor, 4.10.38) und wird erst geladen, wenn jemand eine Vorschau öffnet: an Turbopack vorbei, ohne
// npm-Paket. Dazu: wo die Suchwörter auf einer Seite stehen, mit denselben Regeln wie die Volltextsuche.

import { foldWord, queryWords, stem } from "./graph-text";

export interface PdfViewport {
  width: number;
  height: number;
  transform: number[];
}
export interface PdfTextItem {
  str: string;
  transform: number[];
  width: number;
}
export interface PdfRenderTask {
  promise: Promise<void>;
  cancel(): void;
}
export interface PdfPage {
  getViewport(o: { scale: number }): PdfViewport;
  render(o: { canvasContext: CanvasRenderingContext2D; viewport: PdfViewport }): PdfRenderTask;
  getTextContent(): Promise<{ items: (PdfTextItem | { type: string })[] }>;
}
export interface PdfDocument {
  numPages: number;
  getPage(n: number): Promise<PdfPage>;
  destroy(): Promise<void>;
}
interface PdfJs {
  GlobalWorkerOptions: { workerSrc: string };
  getDocument(src: { data: Uint8Array }): { promise: Promise<PdfDocument> };
  Util: { transform(a: number[], b: number[]): number[] };
}

let lib: Promise<PdfJs> | null = null;

/** pdf.js einmal laden (ca. 350 KB, dazu der Worker); bei einem Fehler beim nächsten Mal neu versuchen. */
export function loadPdfJs(): Promise<PdfJs> {
  if (!lib) {
    const base = new URL("/pdfjs/", window.location.href).href;
    // Laufzeit-Import: Turbopack soll die fertige Datei aus public/ nicht bündeln
    const runtimeImport = new Function("u", "return import(u)") as (u: string) => Promise<PdfJs>;
    const loading = runtimeImport(`${base}pdf.min.mjs`).then((m) => {
      m.GlobalWorkerOptions.workerSrc = `${base}pdf.worker.min.mjs`;
      return m;
    });
    loading.catch(() => {
      lib = null;
    });
    lib = loading;
  }
  return lib;
}

/** Markierung auf einer Seite, als Anteil von Breite und Höhe (0–1, oben links), damit sie zu jeder Größe passt. */
export interface Mark {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Treffer einer Seite: genaue (gleicher Stamm, Wortanfang) und nur Stamm mitten im Wort (gilt nur, wenn es im
 *  ganzen Dokument keinen genauen gibt, wie bei der Suche: sonst fände „Porter“ auch „Support“). */
export interface PageMarks {
  direct: Mark[];
  inner: Mark[];
}

const WORD = /[A-Za-zÀ-ÖØ-öø-ÿ]+/g;

let measureCtx: CanvasRenderingContext2D | null = null;
/** Breite eines Textstücks in einer gewöhnlichen Schrift: genauer als Zeichen zählen, um Wörter in einer Zeile zu finden. */
function measure(text: string): number {
  measureCtx ??= document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length;
  measureCtx.font = "100px Helvetica, Arial, sans-serif";
  return measureCtx.measureText(text).width;
}

/** Wo stehen die Wörter der Suche auf dieser Seite? `viewport` mit scale 1. */
export function findMarks(
  items: (PdfTextItem | { type: string })[],
  viewport: PdfViewport,
  query: string,
  transform: PdfJs["Util"]["transform"],
): PageMarks {
  const words = queryWords(query);
  const out: PageMarks = { direct: [], inner: [] };
  if (!words.length) return out;
  for (const it of items) {
    if (!("str" in it) || !it.str.trim()) continue;
    const tx = transform(viewport.transform, it.transform);
    const size = Math.hypot(tx[2], tx[3]);
    if (!size || Math.abs(tx[1]) > 0.05 * size) continue; // gedrehter Text (Achsenbeschriftung): auslassen
    const total = measure(it.str);
    if (!total) continue;
    for (const m of it.str.matchAll(WORD)) {
      const w = m[0];
      const s = stem(w);
      const f = foldWord(w);
      let kind: "direct" | "inner" | null = null;
      for (const q of words) {
        if (s === q.stem || (q.stem.length > 3 && f.startsWith(q.word))) {
          kind = "direct";
          break;
        }
        if (q.stem.length > 3 && s.includes(q.stem)) kind = "inner";
      }
      if (!kind) continue;
      const i = m.index ?? 0;
      const x0 = tx[4] + it.width * (measure(it.str.slice(0, i)) / total);
      const x1 = tx[4] + it.width * (measure(it.str.slice(0, i + w.length)) / total);
      // etwas Rand links und rechts: die Schrift der PDF ist selten genau so breit wie die zum Messen
      const pad = size * 0.12;
      out[kind].push({
        x: (x0 - pad) / viewport.width,
        y: (tx[5] - size * 0.88) / viewport.height,
        w: (Math.max(x1 - x0, 2) + 2 * pad) / viewport.width,
        h: (size * 1.16) / viewport.height,
      });
    }
  }
  return out;
}

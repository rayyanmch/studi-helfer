"use client";

// Vorschau einer PDF in der App: öffnet direkt auf der Trefferseite und markiert die gesuchten Wörter (Suche ⌘F →
// „Inside files“). Einmal in der Übersicht eingehängt (<PdfPreviewHost />), öffnen mit openPreview({ file, page, query }).
// Nur Mac (window.studi.readPdf); sonst öffnet openPreview die Datei wie gewohnt im eigenen Programm.

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { Button, Spinner, colorOf, nameOf } from "./ui";
import { DocTile } from "./files";
import { displayName } from "@/lib/names";
import { getDesktop } from "@/lib/desktop";
import * as store from "@/lib/app-store";
import { appStore } from "@/lib/app-store";
import type { Course, CourseFile } from "@/lib/mock-data";
import { type Mark, type PageMarks, type PdfDocument, findMarks, loadPdfJs } from "@/lib/pdf";

export interface PreviewTarget {
  file: CourseFile;
  page?: number;
  query?: string;
  where?: string; // Unterzeile, z. B. „BWL · Lecture slides“
}

let current: PreviewTarget | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const close = () => {
  current = null;
  emit();
};
const useCurrent = () =>
  useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => current,
    () => null,
  );

/** Kann diese Datei in der App gezeigt werden? (PDF, Mac-App mit Vorschau) */
export function canPreview(file: CourseFile): boolean {
  return Boolean(file.path && /\.pdf$/i.test(file.path) && getDesktop()?.readPdf);
}

/** Vorschau öffnen; geht das nicht (iPad, keine PDF), wie gewohnt im eigenen Programm öffnen. */
export function openPreview(target: PreviewTarget) {
  const { file } = target;
  if (!canPreview(file)) {
    store.openFile(file.path, file.id);
    return;
  }
  current = target;
  emit();
  if (file.isNew || file.changeNote) void store.markSeen([file.id]);
}

/** Seiten als Knöpfe („p. 8 9 12–15 +3“): ein Klick zeigt die Seite in der Vorschau, mit markiertem Wort. */
export function PageLinks({ pages, onPage }: { pages: number[]; onPage: (page: number) => void }) {
  const runs: [number, number][] = [];
  for (const n of pages) {
    const last = runs[runs.length - 1];
    if (last && n === last[1] + 1) last[1] = n;
    else runs.push([n, n]);
  }
  const shown = runs.slice(0, 6);
  const rest = runs.slice(6).reduce((k, [a, b]) => k + b - a + 1, 0);
  return (
    <>
      p.
      {shown.map(([a, b]) => (
        <button
          key={a}
          onClick={() => onPage(a)}
          title={`Show page ${a}`}
          className="ml-0.5 rounded-[4px] px-1 font-medium text-text tabular-nums hover:bg-[var(--row-hover,var(--hover))] hover:underline"
        >
          {a === b ? a : b === a + 1 ? `${a}, ${b}` : `${a}–${b}`}
        </button>
      ))}
      {rest > 0 && <span className="ml-1">+{rest} more</span>}
    </>
  );
}

export function PdfPreviewHost() {
  const t = useCurrent();
  return t ? <PdfPreview key={`${t.file.id}|${t.page}|${t.query}`} target={t} /> : null;
}

const GAP = 16; // Abstand zwischen Seiten
const PAD = 20; // Rand oben im Lesebereich

type Size = { w: number; h: number };
type Loaded = { doc: PdfDocument; first: Size };
type Match = { page: number; i: number };

function PdfPreview({ target }: { target: PreviewTarget }) {
  const { file, query = "" } = target;
  const course = appStore.get().courses.find((c) => c.folders.some((f) => f.files.some((x) => x.id === file.id))) as Course | undefined;
  const color = course ? colorOf(course) : "blue";
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sizes, setSizes] = useState<Map<number, Size>>(() => new Map());
  const [marks, setMarks] = useState<Map<number, PageMarks>>(() => new Map());
  const [scanned, setScanned] = useState(false);
  const [width, setWidth] = useState(0);
  const [pageNow, setPageNow] = useState(target.page ?? 1);
  const [active, setActive] = useState<Match | null>(null);
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);

  // PDF laden (vom Mac über IPC, nur aus dem Uni-Ordner)
  useEffect(() => {
    let alive = true;
    let doc: PdfDocument | null = null;
    void (async () => {
      try {
        const bytes = await getDesktop()?.readPdf?.(file.path!);
        if (!bytes || !(bytes instanceof Uint8Array)) throw new Error(bytes && "message" in bytes ? bytes.message : "This file can't be previewed.");
        const pdfjs = await loadPdfJs();
        doc = await pdfjs.getDocument({ data: bytes }).promise;
        if (!alive) return void doc.destroy();
        const vp = (await doc.getPage(1)).getViewport({ scale: 1 });
        if (alive) setLoaded({ doc, first: { w: vp.width, h: vp.height } });
      } catch (e) {
        if (alive) setError(e instanceof Error && e.message ? e.message : "This file can't be previewed.");
      }
    })();
    return () => {
      alive = false;
      void doc?.destroy();
    };
  }, [file.path]);

  // Text aller Seiten nach den Suchwörtern durchsehen: Trefferseite zuerst, dann der Reihe nach
  useEffect(() => {
    if (!loaded) return;
    let alive = true;
    void (async () => {
      const { doc } = loaded;
      const pdfjs = await loadPdfJs();
      const start = Math.min(Math.max(target.page ?? 1, 1), doc.numPages);
      const order = [start, ...Array.from({ length: doc.numPages }, (_, i) => i + 1).filter((n) => n !== start)];
      const found = new Map<number, PageMarks>();
      const known = new Map<number, Size>();
      let last = performance.now();
      for (const n of order) {
        if (!alive) return;
        try {
          const page = await doc.getPage(n);
          const vp = page.getViewport({ scale: 1 });
          known.set(n, { w: vp.width, h: vp.height });
          if (query) found.set(n, findMarks((await page.getTextContent()).items, vp, query, pdfjs.Util.transform));
        } catch {
          // Seite ohne lesbaren Text: auslassen
        }
        // Zwischenstand zeigen (Trefferseite sofort, danach höchstens alle 300 ms)
        if (n === start || performance.now() - last > 300) {
          last = performance.now();
          if (!alive) return;
          setMarks(new Map(found));
          setSizes(new Map(known));
        }
      }
      if (!alive) return;
      setMarks(found);
      setSizes(known);
      setScanned(true);
    })();
    return () => {
      alive = false;
    };
  }, [loaded, query, target.page]);

  // Breite des Lesebereichs → Maßstab (in Stufen, damit beim Ziehen am Fenster nicht jede Seite neu gezeichnet wird)
  useEffect(() => {
    if (!scroller) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width / 40) * 40));
    ro.observe(scroller);
    return () => ro.disconnect();
  }, [scroller]);

  const numPages = loaded?.doc.numPages ?? 0;
  const first = useMemo(() => loaded?.first ?? { w: 595, h: 842 }, [loaded]);
  const maxW = first.w > first.h ? 1040 : 860; // Folien breiter als Skripte
  const scale = width > 0 ? Math.max(0.3, Math.min(width - 48, maxW) / first.w) : 0;
  const sizeOf = useCallback((n: number) => sizes.get(n) ?? first, [sizes, first]);

  // Lage jeder Seite im Lesebereich (für Sprung und „Page 12 of 26“)
  const tops = useMemo(() => {
    const out: number[] = [0, PAD];
    for (let n = 1; n <= numPages; n++) out[n + 1] = out[n] + sizeOf(n).h * scale + GAP;
    return out;
  }, [numPages, sizeOf, scale]);

  // Genaue Treffer zählen; nur wenn es im ganzen Dokument keinen gibt, auch Wortteile (wie die Suche)
  const useInner = scanned && [...marks.values()].every((m) => m.direct.length === 0);
  const marksOf = useCallback((n: number): Mark[] => (useInner ? marks.get(n)?.inner : marks.get(n)?.direct) ?? [], [marks, useInner]);
  const matches = useMemo(() => {
    const out: Match[] = [];
    for (let n = 1; n <= numPages; n++) marksOf(n).forEach((_, i) => out.push({ page: n, i }));
    return out;
  }, [numPages, marksOf]);

  const scrollToMark = useCallback(
    (m: Match, smooth = true) => {
      if (!scroller || !scale) return;
      const mark = marksOf(m.page)[m.i];
      const y = tops[m.page] + (mark ? mark.y * sizeOf(m.page).h * scale : 0) - scroller.clientHeight * 0.3;
      scroller.scrollTo({ top: Math.max(0, y), behavior: smooth ? "smooth" : "auto" });
    },
    [scroller, scale, marksOf, tops, sizeOf],
  );

  // Einmal auf die Trefferseite springen, sobald der Maßstab feststeht; erster Treffer dort wird der aktive
  const jumped = useRef(false);
  useLayoutEffect(() => {
    if (jumped.current || !scroller || !scale || !loaded) return;
    jumped.current = true;
    scroller.scrollTo({ top: Math.max(0, tops[Math.min(target.page ?? 1, numPages)] - PAD + 4) });
    scroller.focus({ preventScroll: true });
  }, [scroller, scale, loaded, tops, target.page, numPages]);
  const startMark = useMemo(() => matches.find((m) => m.page === (target.page ?? 1)) ?? null, [matches, target.page]);
  const activeNow = active ?? startMark;

  const step = useCallback(
    (dir: 1 | -1) => {
      if (!matches.length) return;
      const at = activeNow ? matches.findIndex((m) => m.page === activeNow.page && m.i === activeNow.i) : -1;
      const next = matches[(at + dir + matches.length) % matches.length];
      setActive(next);
      scrollToMark(next);
    },
    [matches, activeNow, scrollToMark],
  );

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
      else if (e.key === "Enter" || (e.key.toLowerCase() === "g" && e.metaKey)) {
        e.preventDefault();
        step(e.shiftKey ? -1 : 1);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [step]);

  const onScroll = () => {
    if (!scroller) return;
    const y = scroller.scrollTop + scroller.clientHeight * 0.35;
    let n = 1;
    while (n < numPages && tops[n + 1] <= y) n++;
    if (n !== pageNow) setPageNow(n);
  };

  const at = activeNow ? matches.findIndex((m) => m.page === activeNow.page && m.i === activeNow.i) : -1;
  const where = target.where ?? (course ? nameOf(course) : "");

  return (
    <div className="no-drag fixed inset-0 z-50 flex justify-center bg-black/30 px-4 pb-4 pt-10 sm:px-6 sm:pb-6" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div role="dialog" aria-modal="true" aria-label={displayName(file.name)} className="flex h-full w-[1120px] max-w-full flex-col overflow-hidden rounded-[14px] bg-bg shadow-[0_0_0_1px_var(--line),0_24px_60px_rgba(0,0,0,0.28)]">
        <header className="flex min-h-[60px] flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2.5">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <DocTile name={file.name} kind={file.kind} color={color} size={30} />
            <div className="min-w-0">
              <p className="truncate font-semibold" title={file.name}>
                {displayName(file.name)}
              </p>
              <p className="truncate text-[12px] text-muted">
                {[where, numPages ? `Page ${pageNow} of ${numPages}` : null].filter(Boolean).join(" · ")}
              </p>
            </div>
          </div>
          {query && loaded && (
            <div className="flex items-center gap-1 rounded-full bg-surface py-1 pl-3 pr-1 text-[13px]" aria-live="polite">
              <span className="max-w-[220px] truncate font-medium">“{query}”</span>
              <span className="min-w-[64px] text-center text-muted">
                {!scanned ? "…" : matches.length === 0 ? "not found" : `${at + 1 || "–"} of ${matches.length}`}
              </span>
              <button onClick={() => step(-1)} disabled={!matches.length} aria-label="Previous match" title="Previous match (⇧↩)" className="flex size-7 items-center justify-center rounded-full text-muted hover:bg-hover hover:text-text disabled:opacity-40">
                <ChevronUp size={15} aria-hidden />
              </button>
              <button onClick={() => step(1)} disabled={!matches.length} aria-label="Next match" title="Next match (↩)" className="flex size-7 items-center justify-center rounded-full text-muted hover:bg-hover hover:text-text disabled:opacity-40">
                <ChevronDown size={15} aria-hidden />
              </button>
            </div>
          )}
          <div className="flex items-center gap-1.5">
            <Button className="h-8 px-3" onClick={() => store.openFile(file.path, file.id)} title="Open in your PDF app">
              Open
            </Button>
            <button onClick={close} aria-label="Close" title="Close (Esc)" className="flex size-8 items-center justify-center rounded-md text-muted hover:bg-hover hover:text-text">
              <X size={16} aria-hidden />
            </button>
          </div>
        </header>
        <div ref={setScroller} tabIndex={-1} onScroll={onScroll} className="relative min-h-0 flex-1 overflow-auto bg-sunken outline-none">
          {error ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
              <p className="text-muted">{error}</p>
              <Button onClick={() => store.openFile(file.path, file.id)}>Open in your PDF app</Button>
            </div>
          ) : !loaded || !scale ? (
            <div className="flex h-full items-center justify-center gap-2 text-muted">
              <Spinner /> Opening…
            </div>
          ) : (
            <div className="flex flex-col items-center" style={{ paddingTop: PAD, paddingBottom: PAD, gap: GAP }}>
              {Array.from({ length: numPages }, (_, i) => i + 1).map((n) => (
                <PageView
                  key={n}
                  doc={loaded.doc}
                  n={n}
                  size={sizeOf(n)}
                  scale={scale}
                  root={scroller}
                  marks={marksOf(n)}
                  active={activeNow?.page === n ? activeNow.i : -1}
                />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Eine Seite: wird erst gezeichnet, wenn sie in die Nähe kommt, und weit weg wieder freigegeben (Speicher). */
function PageView({ doc, n, size, scale, root, marks, active }: { doc: PdfDocument; n: number; size: Size; scale: number; root: HTMLElement | null; marks: Mark[]; active: number }) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [near, setNear] = useState(false);

  useEffect(() => {
    if (!box.current || !root) return;
    const io = new IntersectionObserver(([e]) => setNear(e.isIntersecting), { root, rootMargin: "1400px 0px" });
    io.observe(box.current);
    return () => io.disconnect();
  }, [root]);

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    if (!near) {
      c.width = 0;
      c.height = 0;
      return;
    }
    let alive = true;
    let task: { cancel(): void } | null = null;
    void (async () => {
      try {
        const page = await doc.getPage(n);
        if (!alive) return;
        const vp = page.getViewport({ scale: scale * Math.min(window.devicePixelRatio || 1, 2) });
        const ctx = c.getContext("2d");
        if (!ctx) return;
        c.width = Math.floor(vp.width);
        c.height = Math.floor(vp.height);
        const t = page.render({ canvasContext: ctx, viewport: vp });
        task = t;
        await t.promise;
      } catch {
        // abgebrochen (weggescrollt, neuer Maßstab) oder Seite defekt
      }
    })();
    return () => {
      alive = false;
      task?.cancel();
    };
  }, [near, doc, n, scale]);

  return (
    <div
      ref={box}
      className="relative shrink-0 overflow-hidden rounded-[3px] bg-white shadow-[0_0_0_1px_rgba(0,0,0,0.06),0_2px_10px_rgba(0,0,0,0.08)]"
      style={{ width: Math.round(size.w * scale), height: Math.round(size.h * scale) }}
      aria-label={`Page ${n}`}
    >
      <canvas ref={canvas} className="absolute inset-0 size-full" />
      {marks.map((m, i) => (
        <span
          key={i}
          aria-hidden
          // Ohne Mischmodus: „multiply“ wird auf dunklen Flächen (farbige Titelleisten) zu einem dunklen Kasten
          className="pointer-events-none absolute rounded-[2px]"
          style={{
            left: `${m.x * 100}%`,
            top: `${m.y * 100}%`,
            width: `${m.w * 100}%`,
            height: `${m.h * 100}%`,
            background: i === active ? "rgba(255, 149, 0, 0.42)" : "rgba(255, 214, 10, 0.34)",
            boxShadow: i === active ? "0 0 0 2px rgb(255, 149, 0)" : "inset 0 0 0 1px rgba(214, 160, 0, 0.55)",
          }}
        />
      ))}
    </div>
  );
}

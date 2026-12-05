"use client";

// Graph-Ansicht (Courses → „Graph“): alle Dateien als Sternbilder je Kurs, ohne KI.
// Punkte = Dateien (Größe nach Seiten), Ringe = Themenwochen, große Kreise = Kurse. Gestrichelt: ähnliche Themen,
// auch über Kurse hinweg; dazwischen gemeinsame Fachbegriffe. Suche findet Wörter in allen PDFs mit Seitenzahlen.
// Zeichnen und Layout: graph-scene.ts. Daten: lib/graph-data.ts (Modell, Einstellungen), lib/graph-text.ts (Suche).

import { type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  FileText,
  FolderOpen,
  ListFilter,
  Minus,
  Pause,
  Play,
  Plus,
  Scan,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { Button, Spinner, Swatch, colorOf, tone } from "./ui";
import { reducedMotion } from "./motion";
import { GraphScene, type Theme, brighten, typeColor, weekColor } from "./graph-scene";
import * as store from "@/lib/app-store";
import { realCourses, useApp } from "@/lib/app-store";
import type { Course, CourseColor } from "@/lib/mock-data";
import { DOC_LABEL, DOC_TYPES, type DocType, docTypeOf } from "@/lib/doctype";
import { displayName, shortWhere } from "@/lib/names";
import { lectureWeek, semesterStart } from "@/lib/weeks";
import { isIos } from "@/lib/platform";
import {
  type ColorBy,
  type GNode,
  type GraphModel,
  type GraphPrefs,
  type GraphTheme,
  type LabelMode,
  type LinkMode,
  type SizeBy,
  DEFAULT_PREFS,
  buildGraph,
  setGraphPrefs,
  useGraphPrefs,
  useGraphTopics,
} from "@/lib/graph-data";
import { type TextHit, pagesLabel } from "@/lib/graph-text";
import { useFileText } from "@/lib/file-text";
import { PageLinks, openPreview } from "./PdfPreview";
import type { GraphTopicFile } from "@/lib/desktop";

const PANEL = 320; // Breite der Seitenleiste rechts

interface SearchState {
  hits: TextHit[];
  forms: string[];
  words: number;
  byName: GNode[]; // nur im Dateinamen gefunden
  heat: Map<string, number>; // Knoten → Stärke 0–1 (Ringe im Graph)
  loading: boolean; // Volltext lädt noch
}
const COLORS: CourseColor[] = ["blue", "orange", "green", "plum", "ochre", "teal", "rose", "indigo"];
const DAY = 86_400_000;

// ------------------------------------------------------------------ Farben aus dem CSS (hell/dunkel)

function readTheme(el: HTMLElement): Theme {
  const cs = getComputedStyle(el);
  const v = (n: string) => cs.getPropertyValue(n).trim();
  const bg = v("--bg");
  const [r, g, b] = (bg.match(/[0-9a-f]{2}/gi) ?? ["ff", "ff", "ff"]).map((x) => parseInt(x, 16));
  const dark = 0.299 * r + 0.587 * g + 0.114 * b < 128;
  // Hell: Kursfarben für Punkte im Ton anheben (die App-Farben sind dort für weiße Schrift abgedunkelt)
  const dot = (c: string) => (dark ? c : brighten(c));
  return {
    bg,
    surface: v("--surface"),
    text: v("--text"),
    muted: v("--muted"),
    line: v("--line"),
    focus: v("--focus"),
    onSolid: v("--on-solid"),
    gray: dark ? v("--muted") : brighten(v("--muted"), 0.16, 0),
    course: Object.fromEntries(COLORS.map((c) => [c, { solid: dot(v(`--c-${c}`)), soft: v(`--c-${c}-soft`), ink: v(`--c-${c}-ink`) }])) as Theme["course"],
    font: getComputedStyle(document.body).fontFamily,
    dark,
  };
}

/** Farben am Graph-Bereich lesen (eigenes Hell/Dunkel), neu bei Wechsel der Einstellung, des Macs oder der App. */
function useTheme(el: HTMLElement | null, mode: GraphTheme): Theme | null {
  const [theme, setTheme] = useState<Theme | null>(null);
  useEffect(() => {
    if (!el) return;
    const update = () => setTheme(readTheme(el));
    update();
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", update);
    const mo = new MutationObserver(update);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      mq.removeEventListener("change", update);
      mo.disconnect();
    };
  }, [el, mode]);
  return theme;
}

// ------------------------------------------------------------------ Ansicht

export function GraphView({ courseId, onBack, onOpenCourse }: { courseId: string | null; onBack: () => void; onOpenCourse: (id: string) => void }) {
  const app = useApp();
  const prefs = useGraphPrefs();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const theme = useTheme(root, prefs.theme);
  const [only, setOnly] = useState<string | null>(courseId); // von der Kursseite: nur dieser Kurs (nicht gespeichert)
  const [query, setQuery] = useState("");
  const [searchOn, setSearchOn] = useState(false); // Suchfeld schon benutzt → Volltext laden
  const [selected, setSelected] = useState<string | null>(null);
  const [hoverRow, setHoverRow] = useState<string | null>(null);
  const [time, setTime] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const [scene, setScene] = useState<GraphScene | null>(null);
  const [now] = useState(() => Date.now());

  // Kurse mit fester Farbe (fehlt sie, vergibt die Oberfläche eine)
  const all = useMemo(() => realCourses(app.courses).map((c) => ({ ...c, color: colorOf(c) })), [app.courses]);
  const hasPast = all.some((c) => c.semester === "past");
  const visible = useMemo(
    () =>
      all.filter((c) => (only ? c.id === only : (prefs.earlier || c.semester !== "past") && !prefs.hiddenCourses.includes(c.id))),
    [all, only, prefs.earlier, prefs.hiddenCourses],
  );
  const topics = useGraphTopics(all);
  const model = useMemo(
    () =>
      buildGraph({
        courses: visible,
        today: app.today,
        topics: topics.files,
        links: prefs.links,
        terms: prefs.terms,
        hiddenTypes: prefs.hiddenTypes,
        onlyNew: prefs.onlyNew,
        crossMinShared: topics.source === "demo" ? 1 : 3,
      }),
    [visible, app.today, topics.files, topics.source, prefs.links, prefs.terms, prefs.hiddenTypes, prefs.onlyNew],
  );

  // Suche im Volltext (lädt erst, wenn jemand ins Suchfeld klickt)
  const { index } = useFileText(searchOn || query.length > 0, all);
  const q = query.trim();
  const search = useMemo((): SearchState | null => {
    if (q.length < 2) return null;
    const paths = new Set(model.byPath.keys());
    const res = index ? index.search(q, paths) : { hits: [], forms: [], words: 0 };
    const lower = q.toLowerCase();
    const textIds = new Set(res.hits.map((h) => model.byPath.get(h.path)?.id));
    const byName = model.nodes.filter((n) => n.kind === "file" && !textIds.has(n.id) && displayName(n.label).toLowerCase().includes(lower));
    const max = Math.max(1, ...res.hits.map((h) => h.count));
    const heat = new Map<string, number>();
    for (const h of res.hits) {
      const n = model.byPath.get(h.path);
      if (n) heat.set(n.id, Math.log(1 + h.count) / Math.log(1 + max));
    }
    for (const n of byName) heat.set(n.id, 0.5);
    for (const t of model.nodes) if (t.kind === "term" && t.label.toLowerCase() === lower) heat.set(t.id, 1);
    return { ...res, byName, heat, loading: !index };
  }, [q, index, model]);

  // Weggefilterte Auswahl gilt als keine (kommt zurück, wenn der Knoten wieder sichtbar ist)
  const sel = selected ? (model.byId.get(selected) ?? null) : null;
  const panelOpen = Boolean(sel || search);

  // ---------------------------------------------------------------- Szene

  const handlers = useRef<{ onSelect: (n: GNode | null) => void; onOpen: (n: GNode) => void }>({ onSelect: () => {}, onOpen: () => {} });
  useLayoutEffect(() => {
    handlers.current = {
      onSelect: (n) => {
        if (n?.kind === "term") {
          setQuery(n.label);
          setSearchOn(true);
          setSelected(null);
          return;
        }
        setSelected(n?.id ?? null);
      },
      onOpen: (n) => {
        // Datei mit Suchtreffer: Vorschau auf der ersten Trefferseite, sonst wie gewohnt öffnen
        const hit = n.kind === "file" ? search?.hits.find((h) => h.path === n.path) : undefined;
        if (n.kind === "file" && n.file && hit) openPreview({ file: n.file, page: hit.pages[0] ?? 1, query: q });
        else if (n.kind === "file" && n.file?.path) store.openFile(n.file.path, n.file.id);
        else if (n.kind === "course" && n.courseId) onOpenCourse(n.courseId);
      },
    };
  });

  // Szene hängt am <canvas> (Callback-Ref mit Aufräumen, React 19)
  const canvasRef = useCallback((canvas: HTMLCanvasElement | null) => {
    if (!canvas) return;
    const s = new GraphScene(canvas, {
      onHover: () => {},
      onSelect: (n) => handlers.current.onSelect(n),
      onOpen: (n) => handlers.current.onOpen(n),
    });
    setScene(s);
    return () => {
      s.destroy();
      setScene(null);
    };
  }, []);

  useEffect(() => {
    if (scene && theme) scene.setTheme(theme);
  }, [scene, theme]);

  const courseKey = visible.map((c) => c.id).join("|");
  const lastCourseKey = useRef<string | null>(null);
  useEffect(() => {
    if (!scene) return;
    const refit = lastCourseKey.current !== null && lastCourseKey.current !== courseKey;
    lastCourseKey.current = courseKey;
    scene.setModel(model, refit);
  }, [scene, model, courseKey]);

  useEffect(() => {
    scene?.setStyle({ colorBy: prefs.colorBy, sizeBy: prefs.sizeBy, labels: prefs.labels, glow: prefs.glow, reduced: reducedMotion(), now: Date.now() });
  }, [scene, prefs.colorBy, prefs.sizeBy, prefs.labels, prefs.glow]);

  useEffect(() => {
    scene?.setFocus({ selected: sel?.id ?? null, hover: hoverRow, hits: search?.heat ?? null, timeCut: time });
  }, [scene, sel, hoverRow, search, time]);

  // Kurs-Filter links (236 px) und Legende oder Seitenleiste rechts halten die Kamera frei
  const keyShown = prefs.colorBy !== "course" && prefs.keyOpen;
  useEffect(() => {
    scene?.setInsets(252, panelOpen ? PANEL + 24 : keyShown ? 240 : 0);
  }, [scene, panelOpen, keyShown]);

  // Kurz nach dem Tippen: Kamera zu den Treffern (nicht bei jedem Buchstaben)
  const hitKey = search && !search.loading ? [...search.heat.keys()].sort().join("|") : "";
  useEffect(() => {
    if (!scene || !hitKey) return;
    const t = window.setTimeout(() => scene.fitTo(hitKey.split("|")), 450);
    return () => window.clearTimeout(t);
  }, [scene, hitKey]);

  const select = (id: string | null, center = true) => {
    setSelected(id);
    if (id && center) scene?.centerOn(id);
  };

  // ---------------------------------------------------------------- Zeitreise

  const start = model.minTime;
  const end = Math.max(model.maxTime, now);
  const canTravel = model.stats.files > 3 && end - start > 7 * DAY;
  const timeRef = useRef(time);
  useEffect(() => {
    timeRef.current = time;
  });
  useEffect(() => {
    if (!playing) return;
    // Eine Woche alle 0,7 s; am Ende steht die Zeitleiste wieder auf „Today“
    const id = window.setInterval(() => {
      const next = (timeRef.current ?? start) + 7 * DAY;
      if (next >= end) {
        setPlaying(false);
        setTime(null);
      } else setTime(next);
    }, 700);
    return () => window.clearInterval(id);
  }, [playing, start, end]);
  const play = () => {
    if (playing) return setPlaying(false);
    if (time == null || time >= end) setTime(start);
    setPlaying(true);
  };

  // ---------------------------------------------------------------- Tastatur

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        searchRef.current?.focus();
        searchRef.current?.select();
        return;
      }
      if (typing) return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key === "Escape") {
        if (selected) setSelected(null);
        else if (query) setQuery("");
      } else if (e.key === "0" || e.key === "f") scene?.fit();
      else if (e.key === "+" || e.key === "=") scene?.zoomBy(1.3);
      else if (e.key === "-") scene?.zoomBy(1 / 1.3);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected, query, scene]);

  // ---------------------------------------------------------------- Oberfläche

  const filtersOn =
    !only &&
    (prefs.hiddenCourses.length > 0 || prefs.hiddenTypes.length > 0 || prefs.onlyNew || (hasPast && prefs.earlier));
  const building = topics.progress;

  return (
    <div
      ref={setRoot}
      data-graph-theme={prefs.theme === "app" ? undefined : prefs.theme}
      className="relative flex h-full min-h-0 flex-col bg-bg text-text"
    >
      <header className="drag flex h-[52px] shrink-0 items-center gap-3 pl-4 pr-4">
        <button
          onClick={onBack}
          className="no-drag flex items-center gap-0.5 rounded-md px-2 py-1 text-[13px] font-semibold text-muted hover:bg-hover hover:text-text"
        >
          <ChevronLeft size={15} aria-hidden /> Courses
        </button>
        <div className="min-w-0 flex-1 truncate">
          <span className="text-[15px] font-bold">Graph</span>
          <span className="ml-2 text-[13px] text-muted">
            {model.stats.files} files
            {model.stats.pages > 0 && ` · ${model.stats.pages.toLocaleString("en-US")} pages`}
          </span>
        </div>
        <label className="no-drag flex h-8 w-[280px] items-center gap-2 rounded-lg bg-surface px-2.5 shadow-[inset_0_0_0_1px_var(--line)] focus-within:shadow-[inset_0_0_0_2px_var(--focus)]">
          {search?.loading ? <Spinner size={13} /> : <Search size={14} className="shrink-0 text-muted" aria-hidden />}
          <input
            ref={searchRef}
            value={query}
            onFocus={() => setSearchOn(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelected(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.stopPropagation();
                if (query) setQuery("");
                else searchRef.current?.blur();
              }
            }}
            placeholder="Search inside your files"
            aria-label="Search inside your files"
            className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted focus-visible:outline-none"
          />
          {query ? (
            <button
              onClick={() => {
                setQuery("");
                searchRef.current?.focus();
              }}
              aria-label="Clear search"
              className="flex size-[18px] items-center justify-center rounded-full bg-muted/40 text-surface hover:bg-muted/60"
            >
              <X size={11} strokeWidth={3} aria-hidden />
            </button>
          ) : (
            <kbd className="font-sans text-[12px] text-muted">⌘F</kbd>
          )}
        </label>
        <FilterButton prefs={prefs} hasPast={hasPast} active={filtersOn} model={model} />
        <DisplayButton prefs={prefs} />
      </header>

      <div className="relative min-h-0 flex-1 overflow-hidden">
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={`Graph of ${model.stats.files} files in ${model.stats.courses} courses`}
          className="absolute inset-0 h-full w-full touch-none select-none"
        />

        {/* Oben links: immer die Kurse, zugleich Filter */}
        <CourseFilter all={all} prefs={prefs} only={only} setOnly={setOnly} theme={theme} />

        {/* Oben rechts: was die Farben bedeuten (ausfahrbar), nicht bei Farbe nach Kurs */}
        {theme && prefs.colorBy !== "course" && model.stats.files > 0 && (
          <ColorKey prefs={prefs} theme={theme} courses={visible} model={model} right={panelOpen ? PANEL + 28 : 16} />
        )}

        {/* Oben Mitte: Index wird gebaut */}
        {(building || topics.error) && (
          <div className="absolute left-1/2 top-3 w-[min(420px,calc(100%-32px))] -translate-x-1/2 rounded-[10px] bg-surface px-3.5 py-2.5 text-[13px] shadow-[0_0_0_1px_var(--line),0_6px_20px_rgba(0,0,0,0.06)]">
            {topics.error ? (
              <span className="text-danger">{topics.error}</span>
            ) : (
              <>
                <div className="flex items-center gap-2">
                  <Spinner size={13} />
                  <span className="min-w-0 flex-1 truncate">Reading your files for topics and search</span>
                  {building && building.total > 0 && (
                    <span className="tabular-nums text-muted">
                      {building.done} of {building.total}
                    </span>
                  )}
                </div>
                <div className="mt-2 h-[3px] overflow-hidden rounded-full bg-sunken">
                  <div
                    className="h-full rounded-full bg-accent transition-[width] duration-300"
                    style={{ width: `${building && building.total ? Math.round((building.done / building.total) * 100) : 4}%` }}
                  />
                </div>
                <p className="mt-1.5 text-[12px] text-muted">Only the first time. Everything stays on your {isIos() ? "iPad" : "Mac"}.</p>
              </>
            )}
          </div>
        )}

        {model.stats.files === 0 && (
          <div className="absolute inset-0 flex items-center justify-center">
            <p className="max-w-[320px] text-center text-muted">
              {all.length === 0 ? "No courses yet." : "No files match your filters."}
              {filtersOn && (
                <button onClick={() => setGraphPrefs({ hiddenCourses: [], hiddenTypes: [], onlyNew: false })} className="ml-1 font-semibold text-[var(--focus)] hover:underline">
                  Reset filters
                </button>
              )}
            </p>
          </div>
        )}


        {/* Unten rechts: Zoom */}
        <div
          className="absolute bottom-4 flex flex-col overflow-hidden rounded-[10px] bg-surface shadow-[0_0_0_1px_var(--line)] transition-[right] duration-200"
          style={{ right: panelOpen ? PANEL + 28 : 16 }}
        >
          <IconBtn label="Zoom in" onClick={() => scene?.zoomBy(1.3)}>
            <Plus size={15} />
          </IconBtn>
          <IconBtn label="Fit to screen (0)" onClick={() => scene?.fit()}>
            <Scan size={14} />
          </IconBtn>
          <IconBtn label="Zoom out" onClick={() => scene?.zoomBy(1 / 1.3)}>
            <Minus size={15} />
          </IconBtn>
        </div>

        {canTravel && (
          <TimeBar
            start={start}
            end={end}
            time={time}
            playing={playing}
            onPlay={play}
            onChange={(t) => {
              setPlaying(false);
              setTime(t >= end - DAY / 2 ? null : t);
            }}
            right={panelOpen ? PANEL + 28 : 0}
            visibleFiles={time == null ? model.stats.files : model.nodes.filter((n) => n.kind === "file" && n.time <= time).length}
            today={app.today}
          />
        )}

        {panelOpen && (
          <aside
            key={sel ? "sel" : "search"}
            className="card-in absolute bottom-3 right-3 top-3 flex flex-col overflow-hidden rounded-[12px] bg-surface shadow-[0_0_0_1px_var(--line),0_10px_30px_rgba(0,0,0,0.08)]"
            style={{ width: PANEL }}
            aria-label={sel ? "Details" : "Search results"}
          >
            {sel ? (
              <Details
                node={sel}
                model={model}
                topics={topics.files}
                search={search}
                query={q}
                onBack={search ? () => setSelected(null) : null}
                onClose={() => setSelected(null)}
                onSelect={(id) => select(id)}
                onHoverRow={setHoverRow}
                onSearch={(t) => {
                  setQuery(t);
                  setSearchOn(true);
                  setSelected(null);
                }}
                onOpenCourse={onOpenCourse}
                onOnly={(id) => {
                  setOnly(id);
                  setSelected(null);
                }}
              />
            ) : search ? (
              <Results query={q} search={search} model={model} onSelect={(id) => select(id)} onHoverRow={setHoverRow} onClose={() => setQuery("")} />
            ) : null}
          </aside>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Bausteine

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button onClick={onClick} title={label} aria-label={label} className="press flex size-8 items-center justify-center text-muted hover:bg-hover hover:text-text">
      {children}
    </button>
  );
}

function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-[8px] bg-sunken p-0.5">
      {options.map(([v, text]) => (
        <button
          key={v}
          role="radio"
          aria-checked={value === v}
          onClick={() => onChange(v)}
          className={`h-7 flex-1 rounded-[6px] px-2 text-[12px] font-semibold transition-colors ${
            value === v ? "bg-surface text-text shadow-[0_1px_2px_rgba(0,0,0,0.08),0_0_0_1px_var(--line)]" : "text-muted hover:text-text"
          }`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-default items-center justify-between gap-3 py-1 text-[13px]">
      <span>{label}</span>
      <span className="relative inline-flex items-center">
        <input type="checkbox" role="switch" checked={on} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
        <span
          aria-hidden
          className={`relative h-[20px] w-[34px] shrink-0 rounded-full transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--focus)] ${
            on ? "bg-accent" : "bg-line"
          }`}
        >
          <span className={`absolute top-[2px] size-[16px] rounded-full bg-white shadow-sm transition-[left] duration-200 ${on ? "left-[16px]" : "left-[2px]"}`} />
        </span>
      </span>
    </label>
  );
}

// Wie Button (secondary) aus ui.tsx, aber mit ref für das kleine Fenster
const TOOL_BTN =
  "press no-drag inline-flex h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-surface px-3 text-[13px] font-semibold transition-colors hover:bg-hover active:bg-hover disabled:opacity-45 aria-expanded:bg-hover";

const Heading = ({ children }: { children: ReactNode }) => <p className="mb-1.5 mt-3 text-[12px] font-semibold text-muted first:mt-0">{children}</p>;

/** Knopf mit kleinem Fenster darunter (wie in Progress); schließt bei Klick daneben und mit Esc. */
function ToolPopover({
  label,
  icon,
  width,
  disabled,
  title,
  badge,
  children,
}: {
  label: string;
  icon: ReactNode;
  width: number;
  disabled?: boolean;
  title?: string;
  badge?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    const b = btn.current;
    if (!open || !el || !b) return;
    const r = b.getBoundingClientRect();
    const left = Math.max(12, Math.min(window.innerWidth - el.offsetWidth - 12, r.right - el.offsetWidth));
    el.style.left = `${left}px`;
    el.style.top = `${r.bottom + 8}px`;
    el.style.setProperty("--menu-origin", `${Math.round(r.left + r.width / 2 - left)}px 0`);
    el.style.visibility = "visible";
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopImmediatePropagation();
        setOpen(false);
        btn.current?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [open]);
  return (
    <>
      <button ref={btn} onClick={() => setOpen((o) => !o)} aria-expanded={open} disabled={disabled} title={title} className={`relative ${TOOL_BTN}`}>
        {icon} {label}
        {badge && <span aria-label="Filters on" className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-[var(--focus)]" />}
      </button>
      {open && (
        <div
          ref={box}
          role="dialog"
          aria-label={label}
          className="popover no-drag fixed z-50 max-h-[calc(100vh-80px)] overflow-y-auto rounded-[12px] bg-surface p-3.5 shadow-[0_12px_40px_rgba(0,0,0,0.18),0_0_0_1px_var(--line)]"
          style={{ width, visibility: "hidden", top: 0, left: 0 }}
        >
          {children}
        </div>
      )}
    </>
  );
}

function DisplayButton({ prefs }: { prefs: GraphPrefs }) {
  return (
    <ToolPopover label="Display" icon={<SlidersHorizontal size={14} aria-hidden />} width={300}>
          <Heading>Background</Heading>
          <Seg<GraphTheme>
            label="Background"
            value={prefs.theme}
            onChange={(theme) => setGraphPrefs({ theme })}
            options={[
              ["dark", "Dark"],
              ["light", "Light"],
              ["app", "Like app"],
            ]}
          />
          <Heading>Color by</Heading>
          <Seg<ColorBy>
            label="Color by"
            value={prefs.colorBy}
            onChange={(colorBy) => setGraphPrefs({ colorBy })}
            options={[
              ["course", "Course"],
              ["type", "Type"],
              ["week", "Week"],
              ["age", "Age"],
            ]}
          />
          <Heading>Dot size</Heading>
          <Seg<SizeBy>
            label="Dot size"
            value={prefs.sizeBy}
            onChange={(sizeBy) => setGraphPrefs({ sizeBy })}
            options={[
              ["pages", "Pages"],
              ["bytes", "File size"],
              ["equal", "Same"],
            ]}
          />
          <Heading>Topic links</Heading>
          <Seg<LinkMode>
            label="Topic links"
            value={prefs.links}
            onChange={(links) => setGraphPrefs({ links })}
            options={[
              ["off", "Off"],
              ["strong", "Strong"],
              ["more", "More"],
            ]}
          />
          <Heading>Labels</Heading>
          <Seg<LabelMode>
            label="Labels"
            value={prefs.labels}
            onChange={(labels) => setGraphPrefs({ labels })}
            options={[
              ["auto", "Auto"],
              ["all", "All"],
              ["none", "On hover"],
            ]}
          />
          <div className="mt-3 border-t border-line pt-2">
            <Toggle label="Glow" on={prefs.glow} onChange={(glow) => setGraphPrefs({ glow })} />
            <Toggle label="Shared terms between courses" on={prefs.terms} onChange={(terms) => setGraphPrefs({ terms })} />
          </div>
          <button
            onClick={() =>
              setGraphPrefs({
                colorBy: DEFAULT_PREFS.colorBy,
                sizeBy: DEFAULT_PREFS.sizeBy,
                links: DEFAULT_PREFS.links,
                labels: DEFAULT_PREFS.labels,
                terms: DEFAULT_PREFS.terms,
                glow: DEFAULT_PREFS.glow,
                theme: DEFAULT_PREFS.theme,
              })
            }
            className="mt-2 text-[12px] font-semibold text-muted hover:text-text"
          >
            Back to default
          </button>
    </ToolPopover>
  );
}

function FilterButton({ prefs, hasPast, active, model }: { prefs: GraphPrefs; hasPast: boolean; active: boolean; model: GraphModel }) {
  const types = useMemo(() => {
    const present = new Set<DocType>(prefs.hiddenTypes);
    for (const n of model.nodes) if (n.type) present.add(n.type);
    return DOC_TYPES.filter((d) => present.has(d.type));
  }, [model, prefs.hiddenTypes]);
  const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <ToolPopover label="Filter" icon={<ListFilter size={14} aria-hidden />} width={300} badge={active}>
          <Heading>Types</Heading>
          <div className="flex flex-wrap gap-1.5">
            {types.map((d) => {
              const on = !prefs.hiddenTypes.includes(d.type);
              return (
                <button
                  key={d.type}
                  onClick={() => setGraphPrefs({ hiddenTypes: toggle(prefs.hiddenTypes, d.type) })}
                  aria-pressed={on}
                  className={`rounded-full px-2.5 py-1 text-[12px] font-medium transition-colors ${
                    on ? "bg-sunken text-text" : "text-muted line-through decoration-muted/60 hover:text-text"
                  }`}
                >
                  {d.label}
                </button>
              );
            })}
          </div>
          <div className="mt-3 border-t border-line pt-2">
            <Toggle label="Only new files" on={prefs.onlyNew} onChange={(onlyNew) => setGraphPrefs({ onlyNew })} />
            {hasPast && <Toggle label="Earlier semesters" on={prefs.earlier} onChange={(earlier) => setGraphPrefs({ earlier })} />}
          </div>
          {active && (
            <button onClick={() => setGraphPrefs({ hiddenCourses: [], hiddenTypes: [], onlyNew: false, earlier: false })} className="mt-2 text-[12px] font-semibold text-muted hover:text-text">
              Reset filters
            </button>
          )}
    </ToolPopover>
  );
}

/**
 * Oben links, immer: die Kurse als Filter. Klick blendet ein/aus, „Only“ (beim Überfahren) zeigt nur diesen Kurs.
 * Von der Kursseite kommt man mit einem Kurs (only); ein Klick auf einen anderen macht daraus normale Filter.
 */
function CourseFilter({
  all,
  prefs,
  only,
  setOnly,
  theme,
}: {
  all: Course[];
  prefs: GraphPrefs;
  only: string | null;
  setOnly: (id: string | null) => void;
  theme: Theme | null;
}) {
  const colorOfCourse = (c: Course) => (theme ? theme.course[c.color!].solid : tone(c.color!));
  const shown = all.filter((c) => prefs.earlier || c.semester !== "past" || c.id === only);
  if (!shown.length) return null;
  const isOn = (id: string) => (only ? id === only : !prefs.hiddenCourses.includes(id));
  const hidden = shown.filter((c) => !isOn(c.id)).length;
  const others = (keep: string[]) => shown.map((c) => c.id).filter((id) => !keep.includes(id));
  const toggle = (id: string) => {
    if (only) {
      if (id === only) return;
      setOnly(null);
      setGraphPrefs({ hiddenCourses: others([only, id]) });
      return;
    }
    const next = prefs.hiddenCourses.includes(id) ? prefs.hiddenCourses.filter((x) => x !== id) : [...prefs.hiddenCourses, id];
    if (next.length >= shown.length) return; // nie alles ausblenden
    setGraphPrefs({ hiddenCourses: next });
  };
  const solo = (id: string) => {
    setOnly(null);
    setGraphPrefs({ hiddenCourses: others([id]) });
  };
  return (
    <div
      role="group"
      aria-label="Courses"
      className="absolute left-4 top-3 max-h-[calc(100%-90px)] w-[236px] overflow-y-auto rounded-[10px] bg-surface/95 p-1 text-[12px] shadow-[0_0_0_1px_var(--line)] backdrop-blur-sm"
    >
      {shown.map((c) => {
        const on = isOn(c.id);
        const files = c.folders.reduce((n, f) => n + f.files.length, 0);
        return (
          <div key={c.id} className="group flex items-center rounded-md hover:bg-hover">
            <button
              onClick={() => toggle(c.id)}
              aria-pressed={on}
              title={on ? `Hide ${c.name}` : `Show ${c.name}`}
              className={`flex min-w-0 flex-1 items-center gap-2 px-2 py-1 text-left transition-opacity ${on ? "" : "opacity-45"}`}
            >
              <span
                aria-hidden
                className="size-2 shrink-0 rounded-[3px]"
                style={on ? { background: colorOfCourse(c) } : { boxShadow: `inset 0 0 0 1.5px ${colorOfCourse(c)}` }}
              />
              <span className="min-w-0 flex-1 truncate font-medium">{c.name}</span>
              <span className="tabular-nums text-muted group-hover:hidden">{files}</span>
            </button>
            <button
              onClick={() => solo(c.id)}
              title={`Show only ${c.name}`}
              className="mr-1 hidden rounded px-1.5 py-0.5 text-[11px] font-semibold text-muted hover:bg-surface hover:text-text focus-visible:inline-block group-hover:inline-block"
            >
              Only
            </button>
          </div>
        );
      })}
      {hidden > 0 && (
        <button
          onClick={() => {
            setOnly(null);
            setGraphPrefs({ hiddenCourses: [] });
          }}
          className="mt-0.5 w-full rounded-md px-2 py-1 text-left font-semibold text-muted hover:bg-hover hover:text-text"
        >
          Show all courses
        </button>
      )}
    </div>
  );
}

/** Oben rechts, ausfahrbar: was die Farben bedeuten (Art, Woche, Alter). Bei „Art“ zugleich Filter. */
function ColorKey({ prefs, theme, courses, model, right }: { prefs: GraphPrefs; theme: Theme; courses: Course[]; model: GraphModel; right: number }) {
  const open = prefs.keyOpen;
  const title = prefs.colorBy === "type" ? "Types" : prefs.colorBy === "week" ? "Weeks" : "Age";
  // Arten aller Dateien der sichtbaren Kurse (auch ausgeblendete, damit man sie zurückholen kann)
  const types = useMemo(() => {
    const counts = new Map<DocType, number>();
    for (const c of courses) for (const f of c.folders) for (const file of f.files) {
      const t = docTypeOf(file, f);
      counts.set(t, (counts.get(t) ?? 0) + 1);
    }
    return DOC_TYPES.filter((d) => counts.has(d.type)).map((d) => ({ ...d, n: counts.get(d.type)! }));
  }, [courses]);
  const maxWeek = Math.max(1, ...model.nodes.map((n) => n.weekN ?? 0));
  const weekStops = Array.from({ length: 6 }, (_, i) => weekColor(theme, 1 + ((maxWeek - 1) * i) / 5));
  const preview =
    prefs.colorBy === "type"
      ? types.filter((t) => !prefs.hiddenTypes.includes(t.type)).slice(0, 5).map((t) => typeColor(theme, t.type))
      : prefs.colorBy === "week"
        ? weekStops.filter((_, i) => i % 2 === 0)
        : [theme.text, theme.muted, theme.line];
  return (
    <div className="absolute top-3 flex flex-col items-end transition-[right] duration-200" style={{ right }}>
      <button
        onClick={() => setGraphPrefs({ keyOpen: !open })}
        aria-expanded={open}
        className="press flex h-8 items-center gap-2 rounded-[10px] bg-surface/95 px-3 text-[12px] font-semibold shadow-[0_0_0_1px_var(--line)] backdrop-blur-sm hover:bg-surface"
      >
        <span aria-hidden className="flex -space-x-0.5">
          {preview.map((c, i) => (
            <span key={i} className="size-2 rounded-full ring-[1.5px] ring-[var(--surface)]" style={{ background: c }} />
          ))}
        </span>
        {title}
        <ChevronLeft size={14} aria-hidden className={`text-muted transition-transform duration-200 ${open ? "-rotate-90" : ""}`} />
      </button>
      {open && (
        <div className="card-in mt-1.5 max-h-[calc(100vh-260px)] w-[220px] overflow-y-auto rounded-[10px] bg-surface/95 p-1 text-[12px] shadow-[0_0_0_1px_var(--line)] backdrop-blur-sm">
          {prefs.colorBy === "type" && (
            <>
              {types.map((d) => {
                const on = !prefs.hiddenTypes.includes(d.type);
                return (
                  <button
                    key={d.type}
                    onClick={() =>
                      setGraphPrefs({ hiddenTypes: on ? [...prefs.hiddenTypes, d.type] : prefs.hiddenTypes.filter((t) => t !== d.type) })
                    }
                    aria-pressed={on}
                    title={on ? `Hide ${DOC_LABEL[d.type].toLowerCase()} files` : `Show ${DOC_LABEL[d.type].toLowerCase()} files`}
                    className={`flex w-full items-center gap-2 rounded-md px-2 py-1 text-left transition-opacity hover:bg-hover ${on ? "" : "opacity-45"}`}
                  >
                    <span
                      aria-hidden
                      className="size-2 shrink-0 rounded-full"
                      style={on ? { background: typeColor(theme, d.type) } : { boxShadow: `inset 0 0 0 1.5px ${typeColor(theme, d.type)}` }}
                    />
                    <span className="min-w-0 flex-1 font-medium">{d.label}</span>
                    <span className="pl-2 tabular-nums text-muted">{d.n}</span>
                  </button>
                );
              })}
              {prefs.hiddenTypes.length > 0 && (
                <button
                  onClick={() => setGraphPrefs({ hiddenTypes: [] })}
                  className="mt-0.5 w-full rounded-md px-2 py-1 text-left font-semibold text-muted hover:bg-hover hover:text-text"
                >
                  Show all types
                </button>
              )}
            </>
          )}
          {prefs.colorBy === "week" && (
            <div className="flex flex-col gap-2 px-2 py-1.5">
              <span aria-hidden className="h-2 w-full rounded-full" style={{ background: `linear-gradient(90deg, ${weekStops.join(", ")})` }} />
              <span className="flex justify-between text-muted">
                <span>Week 1</span>
                <span>Week {maxWeek}</span>
              </span>
              <span className="flex items-center gap-1.5 text-muted">
                <span aria-hidden className="size-2 rounded-full" style={{ background: theme.gray }} /> Course info
              </span>
              <span className="flex items-center gap-1.5 text-muted">
                <span aria-hidden className="size-2 rounded-full" style={{ background: theme.course.rose.solid }} /> Exam prep
              </span>
            </div>
          )}
          {prefs.colorBy === "age" && (
            <div className="flex flex-col gap-2 px-2 py-1.5">
              <span aria-hidden className="h-2 w-full rounded-full" style={{ background: `linear-gradient(90deg, ${theme.text}, ${theme.line})` }} />
              <span className="flex justify-between text-muted">
                <span>New</span>
                <span>3 months ago</span>
              </span>
              <span className="text-muted">Each course keeps its color, older files fade.</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** „Week 7 · Nov 23“ in der Vorlesungszeit, sonst nur das Datum. */
const dateLabel = (t: number, today: string) => {
  const d = new Date(t);
  const date = `${MONTHS[d.getMonth()]} ${d.getDate()}`;
  const start = semesterStart(today);
  if (d.getTime() < start.getTime() - 86_400_000) return date;
  const n = lectureWeek(d, start);
  return n <= 15 ? `Week ${n} · ${date}` : date;
};

function TimeBar(props: {
  start: number;
  end: number;
  time: number | null;
  playing: boolean;
  onPlay: () => void;
  onChange: (t: number) => void;
  right: number;
  visibleFiles: number;
  today: string;
}) {
  const value = props.time ?? props.end;
  return (
    <div
      className="absolute bottom-4 left-1/2 flex w-[min(480px,calc(100%-32px))] items-center gap-2.5 rounded-[10px] bg-surface/95 py-1.5 pl-1.5 pr-3 shadow-[0_0_0_1px_var(--line)] backdrop-blur-sm transition-transform duration-200"
      style={{ transform: `translateX(calc(-50% - ${props.right / 2}px))` }}
    >
      <button
        onClick={props.onPlay}
        aria-label={props.playing ? "Pause" : "Play the semester"}
        title={props.playing ? "Pause" : "Watch your semester grow"}
        className="press flex size-7 shrink-0 items-center justify-center rounded-[7px] text-text hover:bg-hover"
      >
        {props.playing ? <Pause size={14} fill="currentColor" /> : <Play size={14} fill="currentColor" />}
      </button>
      <input
        type="range"
        min={props.start}
        max={props.end}
        step={DAY}
        value={value}
        onChange={(e) => props.onChange(Number(e.target.value))}
        aria-label="Semester timeline"
        aria-valuetext={props.time == null ? "Today" : dateLabel(value, props.today)}
        className="h-1 min-w-0 flex-1 accent-[var(--accent)]"
      />
      <span className="w-[150px] shrink-0 text-right text-[12px] tabular-nums text-muted">
        <span className="font-semibold text-text">{props.time == null ? "Today" : dateLabel(value, props.today)}</span> · {props.visibleFiles} files
      </span>
    </div>
  );
}

// ------------------------------------------------------------------ Seitenleiste

function PanelHead({ title, sub, onBack, onClose }: { title: ReactNode; sub?: ReactNode; onBack?: (() => void) | null; onClose: () => void }) {
  return (
    <div className="flex items-start gap-2 border-b border-line px-4 pb-3 pt-3.5">
      {onBack && (
        <button onClick={onBack} aria-label="Back to results" className="-ml-1.5 mt-0.5 rounded-md p-0.5 text-muted hover:bg-hover hover:text-text">
          <ChevronLeft size={16} />
        </button>
      )}
      <div className="min-w-0 flex-1">
        <div className="text-[15px] font-bold leading-snug [overflow-wrap:anywhere]">{title}</div>
        {sub && <div className="mt-0.5 text-[12px] text-muted">{sub}</div>}
      </div>
      <button onClick={onClose} aria-label="Close" className="-mr-1 rounded-md p-1 text-muted hover:bg-hover hover:text-text">
        <X size={15} />
      </button>
    </div>
  );
}

function FileRowMini({ node, right, sub, onSelect, onHoverRow }: { node: GNode; right?: ReactNode; sub?: ReactNode; onSelect: (id: string) => void; onHoverRow: (id: string | null) => void }) {
  return (
    <li>
      <button
        onClick={() => onSelect(node.id)}
        onMouseEnter={() => onHoverRow(node.id)}
        onMouseLeave={() => onHoverRow(null)}
        onFocus={() => onHoverRow(node.id)}
        onBlur={() => onHoverRow(null)}
        className="flex w-full items-start gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-hover"
      >
        <span aria-hidden className="mt-[5px] size-2 shrink-0 rounded-full" style={{ background: tone(node.color ?? "blue") }} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] font-medium">{displayName(node.label)}</span>
          {sub && <span className="block truncate text-[12px] text-muted">{sub}</span>}
        </span>
        {right && <span className="shrink-0 pt-px text-[12px] tabular-nums text-muted">{right}</span>}
      </button>
    </li>
  );
}

function Results({
  query,
  search,
  model,
  onSelect,
  onHoverRow,
  onClose,
}: {
  query: string;
  search: SearchState;
  model: GraphModel;
  onSelect: (id: string) => void;
  onHoverRow: (id: string | null) => void;
  onClose: () => void;
}) {
  const rows = search.hits.map((h) => ({ h, n: model.byPath.get(h.path) })).filter((r): r is { h: (typeof search.hits)[number]; n: GNode } => Boolean(r.n));
  const total = rows.length + search.byName.length;
  const courseOf = (n: GNode) => model.byId.get(`c:${n.courseId}`)?.label ?? "";
  return (
    <>
      <PanelHead
        title={search.loading ? "Searching…" : total ? `${total} ${total === 1 ? "file" : "files"}` : "Nothing found"}
        sub={
          search.loading ? null : rows.length ? (
            <>
              mention “{query}”{search.forms.length > 1 && <> · also {search.forms.filter((f) => f.toLowerCase() !== query.toLowerCase()).slice(0, 2).join(", ")}</>}
            </>
          ) : search.byName.length ? (
            <>in file names</>
          ) : (
            <>No file mentions “{query}”.</>
          )
        }
        onClose={onClose}
      />
      <div className="scroll min-h-0 flex-1 px-2 py-2">
        {!search.loading && total === 0 && (
          <p className="px-2 py-2 text-[13px] text-muted">Scanned PDFs and slides made of images have no text to search.</p>
        )}
        <ul>
          {rows.map(({ h, n }) => (
            <FileRowMini
              key={n.id}
              node={n}
              onSelect={onSelect}
              onHoverRow={onHoverRow}
              sub={
                <>
                  {courseOf(n)} · {pagesLabel(h.pages, 5)}
                </>
              }
              right={`${h.count}×`}
            />
          ))}
        </ul>
        {search.byName.length > 0 && (
          <>
            {rows.length > 0 && <p className="mb-1 mt-3 px-2 text-[12px] font-semibold text-muted">In file names</p>}
            <ul>
              {search.byName.map((n) => (
                <FileRowMini key={n.id} node={n} onSelect={onSelect} onHoverRow={onHoverRow} sub={courseOf(n)} />
              ))}
            </ul>
          </>
        )}
      </div>
    </>
  );
}

function Chip({ children, onClick, title }: { children: ReactNode; onClick?: () => void; title?: string }) {
  return (
    <button onClick={onClick} title={title} className="rounded-full bg-sunken px-2.5 py-1 text-[12px] font-medium hover:bg-hover hover:shadow-[inset_0_0_0_1px_var(--line)]">
      {children}
    </button>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-3 py-0.5 text-[13px]">
      <span className="w-[68px] shrink-0 text-muted">{label}</span>
      <span className="min-w-0 flex-1">{children}</span>
    </div>
  );
}

function Details({
  node,
  model,
  topics,
  search,
  query,
  onBack,
  onClose,
  onSelect,
  onHoverRow,
  onSearch,
  onOpenCourse,
  onOnly,
}: {
  node: GNode;
  model: GraphModel;
  topics: Record<string, GraphTopicFile> | null;
  search: SearchState | null;
  query: string;
  onBack: (() => void) | null;
  onClose: () => void;
  onSelect: (id: string) => void;
  onHoverRow: (id: string | null) => void;
  onSearch: (term: string) => void;
  onOpenCourse: (id: string) => void;
  onOnly: (id: string) => void;
}) {
  const course = node.courseId ? model.byId.get(`c:${node.courseId}`) : null;
  const neighbors = [...(model.neighbors.get(node.id) ?? [])].map((id) => model.byId.get(id)!).filter(Boolean);

  if (node.kind === "file") {
    const f = node.file!;
    const t = topics?.[node.path!];
    const hit = search?.hits.find((h) => h.path === node.path);
    const week = model.byId.get(`w:${node.courseId}:${node.weekKey}`);
    const solutionLinks = model.links.filter((l) => l.kind === "solution" && ((l.source as GNode).id === node.id || (l.target as GNode).id === node.id));
    const pair = solutionLinks.map((l) => ((l.source as GNode).id === node.id ? (l.target as GNode) : (l.source as GNode)));
    const similar = (t?.near ?? [])
      .map(([p, sim, shared]) => ({ n: model.byPath.get(p), sim, shared }))
      .filter((x): x is { n: GNode; sim: number; shared: string[] } => Boolean(x.n) && x.shared.length >= 2)
      .slice(0, 5);
    const facts = [
      node.pages ? `${node.pages} ${node.pages === 1 ? "page" : "pages"}` : null,
      f.size,
      f.updated,
    ].filter(Boolean);
    return (
      <>
        <PanelHead title={displayName(f.name)} sub={f.where ? shortWhere(f.where) : undefined} onBack={onBack} onClose={onClose} />
        <div className="scroll min-h-0 flex-1 px-4 py-3">
          {store.appStore.get().mode === "desktop" && f.path && (
            <div className="mb-3 flex gap-2">
              <Button variant="primary" onClick={() => store.openFile(f.path, f.id)} className="flex-1">
                <FileText size={14} aria-hidden /> Open
              </Button>
              <Button onClick={() => store.revealFile(f.path)} className="flex-1">
                <FolderOpen size={14} aria-hidden /> {isIos() ? "Show in Files" : "Show in Finder"}
              </Button>
            </div>
          )}
          {course && (
            <Fact label="Course">
              <button onClick={() => onSelect(course.id)} className="flex items-center gap-1.5 font-medium hover:underline">
                <Swatch color={course.color ?? "blue"} size={8} /> {course.label}
              </button>
            </Fact>
          )}
          {node.type && <Fact label="Type">{DOC_LABEL[node.type]}</Fact>}
          {week && (
            <Fact label="Week">
              <button onClick={() => onSelect(week.id)} className="text-left font-medium hover:underline">
                {week.label}
                {week.sub ? ` · ${week.sub}` : ""}
              </button>
            </Fact>
          )}
          <Fact label="File">
            {facts.join(" · ")}
            {node.isNew && <span className="ml-1.5 font-semibold text-ok">New</span>}
          </Fact>

          {hit && search && (
            <div className="mt-3 rounded-[8px] bg-sunken px-3 py-2 text-[13px]">
              <span className="font-semibold">{hit.count}×</span> {search.forms[0] ?? ""}
              <span className="block text-[12px] text-muted">
                <PageLinks pages={hit.pages} onPage={(page) => openPreview({ file: f, page, query, where: course?.label })} />
              </span>
            </div>
          )}

          {pair.length > 0 && (
            <>
              <Heading>{node.type === "solution" ? "Sheet" : "Solution"}</Heading>
              <ul className="-mx-2">
                {pair.map((n) => (
                  <FileRowMini key={n.id} node={n} onSelect={onSelect} onHoverRow={onHoverRow} />
                ))}
              </ul>
            </>
          )}

          {t && t.top.length > 0 ? (
            <>
              <Heading>Key terms</Heading>
              <div className="flex flex-wrap gap-1.5">
                {t.top.slice(0, 8).map(([, label]) => (
                  <Chip key={label} onClick={() => onSearch(label)} title={`Find “${label}” in all files`}>
                    {label}
                  </Chip>
                ))}
              </div>
            </>
          ) : (
            t && f.kind === "pdf" && <p className="mt-3 text-[12px] text-muted">No text to read in this file (scanned or slides made of images).</p>
          )}

          {similar.length > 0 && (
            <>
              <Heading>Similar topics</Heading>
              <ul className="-mx-2">
                {similar.map(({ n, shared }) => (
                  <FileRowMini
                    key={n.id}
                    node={n}
                    onSelect={onSelect}
                    onHoverRow={onHoverRow}
                    sub={(n.courseId !== node.courseId ? `${model.byId.get(`c:${n.courseId}`)?.label ?? ""} · ` : "") + shared.slice(0, 3).join(", ")}
                  />
                ))}
              </ul>
            </>
          )}
        </div>
      </>
    );
  }

  if (node.kind === "week") {
    const files = neighbors.filter((n) => n.kind === "file").sort((a, b) => a.time - b.time);
    const pages = files.reduce((n, f) => n + (f.pages ?? 0), 0);
    return (
      <>
        <PanelHead
          title={node.sub ? `${node.label} · ${node.sub}` : node.label}
          sub={[course?.label, node.week?.range, node.current ? "This week" : null].filter(Boolean).join(" · ")}
          onBack={onBack}
          onClose={onClose}
        />
        <div className="scroll min-h-0 flex-1 px-2 py-2">
          <p className="px-2 pb-1 text-[12px] text-muted">
            {files.length} {files.length === 1 ? "file" : "files"}
            {pages > 0 && ` · ${pages} pages`}
          </p>
          <ul>
            {files.map((n) => (
              <FileRowMini key={n.id} node={n} onSelect={onSelect} onHoverRow={onHoverRow} sub={n.type ? DOC_LABEL[n.type] : undefined} right={n.pages ? `${n.pages} p.` : undefined} />
            ))}
          </ul>
        </div>
      </>
    );
  }

  // Kurs
  const files = model.nodes.filter((n) => n.kind === "file" && n.courseId === node.courseId);
  const weeks = neighbors.filter((n) => n.kind === "week" && n.weekN != null).length;
  const terms = new Map<string, number>();
  for (const f of files) for (const [, label, w] of topics?.[f.path!]?.top.slice(0, 12) ?? []) terms.set(label, (terms.get(label) ?? 0) + w);
  const topTerms = [...terms.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
  const bridges = model.nodes.filter((n) => n.kind === "term" && [...(model.neighbors.get(n.id) ?? [])].some((id) => model.byId.get(id)?.courseId === node.courseId));
  return (
    <>
      <PanelHead title={node.label} sub={node.sub} onBack={onBack} onClose={onClose} />
      <div className="scroll min-h-0 flex-1 px-4 py-3">
        <p className="text-[13px] text-muted">
          {files.length} files · {weeks} {weeks === 1 ? "week" : "weeks"}
          {node.pages ? ` · ${node.pages.toLocaleString("en-US")} pages` : ""}
        </p>
        <div className="mt-3 flex gap-2">
          <Button variant="primary" onClick={() => onOpenCourse(node.courseId!)} className="flex-1">
            Open course
          </Button>
          <Button onClick={() => onOnly(node.courseId!)} className="flex-1">
            Only this course
          </Button>
        </div>
        {topTerms.length > 0 && (
          <>
            <Heading>Key terms</Heading>
            <div className="flex flex-wrap gap-1.5">
              {topTerms.map(([label]) => (
                <Chip key={label} onClick={() => onSearch(label)} title={`Find “${label}” in all files`}>
                  {label}
                </Chip>
              ))}
            </div>
          </>
        )}
        {bridges.length > 0 && (
          <>
            <Heading>Shared with other courses</Heading>
            <div className="flex flex-wrap gap-1.5">
              {bridges.map((b) => (
                <Chip key={b.id} onClick={() => onSearch(b.label)}>
                  {b.label}
                </Chip>
              ))}
            </div>
          </>
        )}
      </div>
    </>
  );
}

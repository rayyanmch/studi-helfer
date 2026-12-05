// Graph-Ansicht (Courses → „Graph“): Modell aus Kursen, Wochen und Dateien, ohne KI.
//
// Aufbau: jedes Modul ist ein großer Knoten, seine Themenwochen (weeks.ts) kleine Ringe, die Dateien hängen an ihrer
// Woche. Dazu Linien: Lösung ↔ Blatt (solutions.ts) und ähnliche Themen (textindex.py vergleicht die Fachbegriffe der
// PDFs, auch über Kurse hinweg). Begriffe, die zwei Kurse verbinden („Verhandlungsmacht“ in BWL und ISM), werden
// eigene kleine Knoten zwischen den Sternbildern.
// Einstellungen (Farbe, Größe, Filter) liegen in localStorage „studi.graph“ und werden zwischen Geräten abgeglichen.

import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { CourseColor, Course, CourseFile, Folder } from "./mock-data";
import { type DocType, isStudyDoc } from "./doctype";
import { type Week, weeksOf } from "./weeks";
import { linkSolutions } from "./solutions";
import { getDesktop, type GraphTopicFile } from "./desktop";
import { TextIndex } from "./graph-text";

// ------------------------------------------------------------------ Einstellungen

export type ColorBy = "course" | "type" | "week" | "age";
export type SizeBy = "pages" | "bytes" | "equal";
export type LinkMode = "off" | "strong" | "more";
export type LabelMode = "auto" | "all" | "none";
export type GraphTheme = "dark" | "light" | "app"; // app = folgt dem Erscheinungsbild von Ordo

export interface GraphPrefs {
  colorBy: ColorBy;
  sizeBy: SizeBy;
  links: LinkMode;
  terms: boolean; // gemeinsame Begriffe als Knoten
  glow: boolean; // weicher Schein um die Punkte
  keyOpen: boolean; // Farbschlüssel oben rechts ausgeklappt
  theme: GraphTheme; // Graph-Bereich standardmäßig dunkel, unabhängig von der App
  labels: LabelMode;
  hiddenCourses: string[];
  hiddenTypes: DocType[];
  earlier: boolean; // frühere Semester zeigen
  onlyNew: boolean;
}

export const DEFAULT_PREFS: GraphPrefs = {
  colorBy: "type",
  sizeBy: "pages",
  links: "more",
  terms: true,
  glow: true,
  keyOpen: false,
  theme: "dark",
  labels: "auto",
  hiddenCourses: [],
  hiddenTypes: [],
  earlier: false,
  onlyNew: false,
};

const KEY = "studi.graph";
let prefs: GraphPrefs = DEFAULT_PREFS;
let loaded = false;
const listeners = new Set<() => void>();

function load() {
  if (loaded || typeof window === "undefined") return;
  loaded = true;
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) prefs = { ...DEFAULT_PREFS, ...(JSON.parse(raw) as Partial<GraphPrefs>) };
  } catch {
    // privates Fenster oder kaputter Wert: Standard
  }
}

function subscribe(cb: () => void) {
  load();
  listeners.add(cb);
  // Abgleich zwischen Geräten schreibt localStorage und meldet „studi:prefs“
  const reload = () => {
    loaded = false;
    load();
    for (const l of listeners) l();
  };
  window.addEventListener("studi:prefs", reload);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("studi:prefs", reload);
  };
}

export function useGraphPrefs(): GraphPrefs {
  return useSyncExternalStore(
    subscribe,
    () => {
      load();
      return prefs;
    },
    () => DEFAULT_PREFS,
  );
}

export function setGraphPrefs(change: Partial<GraphPrefs>) {
  load();
  prefs = { ...prefs, ...change };
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    // ohne Speicher gilt die Wahl bis zum Neustart
  }
  for (const l of listeners) l();
}

// ------------------------------------------------------------------ Daten vom Mac/iPad (oder Beispieldaten)

export type BuildProgress = { done: number; total: number } | null;

export interface GraphTopics {
  /** null = lädt noch; {} = keine Themen (noch nicht gebaut oder keine PDFs) */
  files: Record<string, GraphTopicFile> | null;
  built: number | null;
  progress: BuildProgress; // Index wird gerade gebaut
  error: string | null;
  /** Gibt es Volltext und Themen auf diesem Gerät? Im Browser: Beispieldaten. */
  source: "desktop" | "demo";
  version: number; // zählt hoch, wenn sich der Index geändert hat (Suche neu laden)
}

/** Themen laden; beim ersten Öffnen den Index bauen (ca. 30 s), danach hält ihn die App selbst aktuell. */
export function useGraphTopics(courses: Course[]): GraphTopics {
  const api = typeof window === "undefined" ? null : (getDesktop()?.graph ?? null);
  const [state, setState] = useState<Omit<GraphTopics, "source">>({ files: null, built: null, progress: null, error: null, version: 0 });
  const demo = useMemo(() => (api ? null : demoTopics(courses)), [api, courses]);

  useEffect(() => {
    if (!api) return;
    let alive = true;
    const reload = async () => {
      const t = await api.topics();
      if (alive) setState((s) => ({ ...s, files: t.files, built: t.built, version: s.version + 1 }));
      return t;
    };
    const offProgress = api.onProgress((p) => alive && setState((s) => ({ ...s, progress: p })));
    const offChanged = api.onChanged(() => void reload());
    void (async () => {
      const t = await reload();
      const p = await api.progress();
      if (alive && p) setState((s) => ({ ...s, progress: p }));
      // Noch nie gebaut: jetzt (nur wenn nicht schon ein Bau läuft)
      if (!t.built && !p) {
        setState((s) => ({ ...s, progress: { done: 0, total: 0 } }));
        const res = await api.build();
        if (!alive) return;
        if (!res.ok) setState((s) => ({ ...s, progress: null, error: res.message }));
        else await reload();
      }
    })();
    return () => {
      alive = false;
      offProgress();
      offChanged();
    };
  }, [api]);

  if (demo) return { files: demo.topics, built: 1, progress: null, error: null, source: "demo", version: 1 };
  return { ...state, source: "desktop" };
}

let indexCache: { version: number; index: TextIndex } | null = null;

/** Volltext erst laden, wenn jemand sucht (ca. 2 MB); bleibt bis zur nächsten Änderung im Speicher. */
export function useTextIndex(enabled: boolean, topics: GraphTopics, courses: Course[]): TextIndex | null {
  const [loaded, setLoaded] = useState<{ version: number; index: TextIndex } | null>(null);
  const api = typeof window === "undefined" ? null : (getDesktop()?.graph ?? null);
  const cached = indexCache?.version === topics.version ? indexCache.index : null;
  const index = loaded?.version === topics.version ? loaded.index : cached;
  useEffect(() => {
    if (!enabled || index || topics.files === null || topics.progress) return;
    let alive = true;
    const version = topics.version;
    void (async () => {
      const files = api ? (await api.index()).files : demoTopics(courses).index;
      const ti = new TextIndex(files);
      if (api) indexCache = { version, index: ti };
      if (alive) setLoaded({ version, index: ti });
    })();
    return () => {
      alive = false;
    };
  }, [enabled, index, topics.version, topics.files, topics.progress, api, courses]);
  return index;
}

// ------------------------------------------------------------------ Modell

export type NodeKind = "course" | "week" | "file" | "term";

export interface GNode {
  id: string;
  kind: NodeKind;
  courseId: string | null;
  color: CourseColor | null;
  label: string;
  sub?: string;
  // Dateien
  file?: CourseFile;
  folder?: Folder;
  path?: string; // Schlüssel in den Themen (Pfad auf dem Mac, im Browser die Id)
  type?: DocType;
  weekKey?: string;
  weekN?: number | null;
  pages: number | null;
  bytes: number;
  words: number;
  isNew: boolean;
  // Wochen
  week?: Week;
  current?: boolean;
  // Begriffe
  term?: string;
  // Zeitreise: ab wann es den Knoten gibt (ms)
  time: number;
  past: boolean;
  // d3-force
  x?: number;
  y?: number;
  vx?: number;
  vy?: number;
  fx?: number | null;
  fy?: number | null;
  index?: number;
}

export type LinkKind = "tree" | "solution" | "topic" | "term";

export interface GLink {
  source: string | GNode;
  target: string | GNode;
  kind: LinkKind;
  w: number; // Stärke 0–1 (Ähnlichkeit)
  cross?: boolean; // verbindet zwei Kurse
  shared?: string[]; // gemeinsame Begriffe
}

export interface GraphModel {
  nodes: GNode[];
  links: GLink[];
  byId: Map<string, GNode>;
  neighbors: Map<string, Set<string>>;
  byPath: Map<string, GNode>;
  minTime: number;
  maxTime: number;
  stats: { files: number; pages: number; courses: number };
}

const SIZE_UNITS: Record<string, number> = { B: 1, KB: 1024, MB: 1024 ** 2, GB: 1024 ** 3 };

export function parseSize(size: string): number {
  const m = size.match(/([\d.,]+)\s*(B|KB|MB|GB)/i);
  if (!m) return 0;
  return Number(m[1].replace(",", ".")) * (SIZE_UNITS[m[2].toUpperCase()] ?? 1);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Zeitpunkt einer Datei: echte Änderungszeit, sonst aus dem Anzeigetext („today“, „Nov 12“) der Beispieldaten. */
function timeOf(file: CourseFile, today: string): number {
  if (file.modifiedAt) return file.modifiedAt;
  const base = Date.parse(`${today}T12:00:00`);
  if (/^today/i.test(file.updated)) return base;
  if (/^yesterday/i.test(file.updated)) return base - 86_400_000;
  const m = file.updated.match(/^([A-Z][a-z]{2}) (\d{1,2})/);
  if (m && MONTHS.includes(m[1])) {
    const y = Number(today.slice(0, 4));
    const t = new Date(y, MONTHS.indexOf(m[1]), Number(m[2]), 12).getTime();
    return t > base ? new Date(y - 1, MONTHS.indexOf(m[1]), Number(m[2]), 12).getTime() : t;
  }
  return base;
}

const keyOf = (f: CourseFile) => f.path ?? f.id;

/**
 * Zeitreise: ab wann eine Datei „da“ ist. Das Dateidatum allein taugt nicht: Viele Lehrende laden schon vor dem
 * Semester alles hoch (BWL Woche 7 am 7. September), Lerneinheiten tragen den Tag, an dem Ordo sie gedruckt hat.
 * Deshalb: frühestens der Montag ihrer Vorlesungswoche; kam sie danach (Lösung zwei Wochen später), ihr Datum;
 * mehr als drei Wochen danach ist es meist ein Druck- oder Kopierdatum, dann wieder die Woche.
 * Kursinfo und Altklausuren: frühestens zu Beginn der Vorlesungszeit.
 */
export function appearTime(fileTime: number, week: Pick<Week, "kind" | "from">): number {
  const from = week.from;
  if (from == null) return fileTime;
  if (week.kind !== "week") return Math.max(from, fileTime);
  if (fileTime < from || fileTime > from + 21 * 86_400_000) return from;
  return fileTime;
}

/** Zeitreise: ein gemeinsamer Begriff gibt es erst, wenn ihn zwei Kurse haben (frühestes Datum je Kurs, das zweite). */
function sharedSince(holders: GNode[]): number {
  const first = new Map<string | null, number>();
  for (const h of holders) first.set(h.courseId, Math.min(first.get(h.courseId) ?? Infinity, h.time));
  return [...first.values()].sort((x, y) => x - y)[1] ?? Infinity;
}

export interface BuildOptions {
  courses: Course[];
  today: string;
  topics: Record<string, GraphTopicFile> | null;
  links: LinkMode;
  terms: boolean;
  hiddenTypes: DocType[];
  onlyNew: boolean;
  maxTerms?: number;
  /** Gemeinsame Begriffe für eine Linie zwischen zwei Kursen (Beispieldaten haben nur wenige Begriffe je Datei). */
  crossMinShared?: number;
}

/** Knoten und Linien für die sichtbaren Kurse. Positionen setzt die Szene (graph-scene.ts). */
export function buildGraph(o: BuildOptions): GraphModel {
  const nodes: GNode[] = [];
  const links: GLink[] = [];
  const byId = new Map<string, GNode>();
  const byPath = new Map<string, GNode>();
  const add = (n: GNode) => {
    nodes.push(n);
    byId.set(n.id, n);
  };
  let pages = 0;

  for (const course of o.courses) {
    const past = course.semester === "past";
    const hub: GNode = {
      id: `c:${course.id}`,
      kind: "course",
      courseId: course.id,
      color: course.color ?? null,
      label: course.name,
      sub: course.fullName && course.fullName !== course.name ? course.fullName : undefined,
      pages: 0,
      bytes: 0,
      words: 0,
      isNew: false,
      time: Infinity,
      past,
    };
    const weeks = weeksOf(course, { today: o.today }); // ohne KI-Titel
    const placed = new Set<string>();
    const courseFiles: GNode[] = [];

    for (const week of weeks) {
      const members = week.files.filter(
        (wf) => !placed.has(wf.file.id) && !o.hiddenTypes.includes(wf.type) && (!o.onlyNew || wf.file.isNew || wf.file.changeNote),
      );
      if (!members.length) continue;
      const wn: GNode = {
        id: `w:${course.id}:${week.key}`,
        kind: "week",
        courseId: course.id,
        color: course.color ?? null,
        label: week.kind === "week" ? `Week ${week.n}` : week.kind === "info" ? "Course info" : "Exam prep",
        sub: week.title || undefined,
        week,
        current: week.current,
        weekN: week.n,
        pages: 0,
        bytes: 0,
        words: 0,
        isNew: false,
        time: Infinity,
        past,
      };
      add(wn);
      links.push({ source: hub.id, target: wn.id, kind: "tree", w: 1 });
      for (const wf of members) {
        placed.add(wf.file.id);
        const t = o.topics?.[keyOf(wf.file)];
        const fn: GNode = {
          id: `f:${wf.file.id}`,
          kind: "file",
          courseId: course.id,
          color: course.color ?? null,
          label: wf.file.name,
          file: wf.file,
          folder: wf.folder,
          path: keyOf(wf.file),
          type: wf.type,
          weekKey: week.key,
          weekN: week.kind === "week" ? week.n : null,
          pages: wf.file.pages ?? (t?.pages || null),
          bytes: parseSize(wf.file.size),
          words: t?.words ?? 0,
          isNew: Boolean(wf.file.isNew || wf.file.changeNote),
          time: appearTime(timeOf(wf.file, o.today), week),
          past,
        };
        add(fn);
        byPath.set(fn.path!, fn);
        courseFiles.push(fn);
        links.push({ source: wn.id, target: fn.id, kind: "tree", w: 1 });
        wn.time = Math.min(wn.time, fn.time);
        wn.pages = (wn.pages ?? 0) + (fn.pages ?? 0);
        pages += fn.pages ?? 0;
      }
    }
    if (!courseFiles.length && o.onlyNew) continue;
    hub.time = Math.min(...courseFiles.map((f) => f.time), Date.parse(`${o.today}T12:00:00`));
    hub.pages = courseFiles.reduce((n, f) => n + (f.pages ?? 0), 0);
    hub.words = courseFiles.length; // Anzahl Dateien (für die Größe des Kursknotens)
    add(hub);

    // Lösung ↔ Blatt
    const sol = linkSolutions(courseFiles.map((f) => f.file!));
    for (const [solId, sheet] of sol.sheetOf) {
      if (byId.has(`f:${solId}`) && byId.has(`f:${sheet.id}`)) links.push({ source: `f:${solId}`, target: `f:${sheet.id}`, kind: "solution", w: 1 });
    }
  }

  // Ähnliche Themen (aus textindex.py: Kosinus über die Fachbegriffe, mind. 2 gemeinsame Begriffe)
  const crossPairs: { a: GNode; b: GNode; shared: string[]; sim: number }[] = [];
  if (o.topics) {
    const within = o.links === "more" ? { sim: 0.1, per: 4 } : { sim: 0.18, per: 2 };
    const seen = new Set<string>();
    const count = new Map<string, number>();
    const files = nodes.filter((n) => n.kind === "file" && n.type && isStudyDoc(n.type));
    for (const a of files) {
      for (const [path, sim, shared] of o.topics[a.path!]?.near ?? []) {
        const b = byPath.get(path);
        if (!b || b === a || !b.type || !isStudyDoc(b.type)) continue;
        const key = a.id < b.id ? `${a.id}|${b.id}` : `${b.id}|${a.id}`;
        if (seen.has(key)) continue;
        const cross = a.courseId !== b.courseId;
        if (cross) {
          // Über Kurse hinweg nur mit mind. 3 gemeinsamen Fachbegriffen, sonst ist es meist Zufall („Funktion“)
          if (shared.length < (o.crossMinShared ?? 3) || sim < 0.06) continue;
          seen.add(key);
          crossPairs.push({ a, b, shared, sim });
          if (o.links !== "off") links.push({ source: a.id, target: b.id, kind: "topic", w: sim, cross: true, shared });
          continue;
        }
        if (shared.length < Math.min(2, o.crossMinShared ?? 2)) continue;
        if (o.links === "off" || sim < within.sim || (count.get(a.id) ?? 0) >= within.per || (count.get(b.id) ?? 0) >= within.per) continue;
        // Zur selben Woche gehören sie schon, die Linie zeigt nur Neues
        if (a.weekKey === b.weekKey) continue;
        seen.add(key);
        count.set(a.id, (count.get(a.id) ?? 0) + 1);
        count.set(b.id, (count.get(b.id) ?? 0) + 1);
        links.push({ source: a.id, target: b.id, kind: "topic", w: sim, shared });
      }
    }
  }

  // Gemeinsame Begriffe: jede Verbindung zwischen zwei Kursen bekommt genau einen Begriff als eigenen Knoten.
  // Gierig: der Begriff, der die meisten noch offenen Verbindungen erklärt, gewinnt (bei Gleichstand der weiter vorn
  // stehende). So steht „ERP“ zwischen BWL und ISM, nicht ein zufälliges Wort einer einzelnen Verbindung.
  if (o.terms && o.topics && crossPairs.length) {
    const max = o.maxTerms ?? 8;
    const cands = crossPairs.map((p) => p.shared.slice(0, 3).map((t) => t.toLowerCase()));
    const label = new Map<string, string>();
    for (const p of crossPairs) for (const t of p.shared.slice(0, 3)) if (!label.has(t.toLowerCase())) label.set(t.toLowerCase(), t);
    const open = new Set(cands.map((_, i) => i));
    const banned = new Set<string>();
    let added = 0;
    while (open.size && added < max) {
      const score = new Map<string, { n: number; rank: number }>();
      for (const i of open) {
        cands[i].forEach((t, r) => {
          if (banned.has(t)) return;
          const e = score.get(t) ?? { n: 0, rank: 0 };
          e.n += 1;
          e.rank += r;
          score.set(t, e);
        });
      }
      const best = [...score.entries()].sort((x, y) => y[1].n - x[1].n || x[1].rank - y[1].rank)[0];
      if (!best) break;
      const key = best[0];
      const term = label.get(key)!;
      const holders = nodes.filter(
        (n) =>
          n.kind === "file" &&
          n.type &&
          isStudyDoc(n.type) &&
          (o.topics![n.path!]?.top ?? []).some(([, l, w]) => l.toLowerCase() === key && w >= 0.04),
      );
      if (new Set(holders.map((h) => h.courseId)).size < 2) {
        banned.add(key);
        continue;
      }
      for (const i of [...open]) if (cands[i].includes(key)) open.delete(i);
      const tn: GNode = {
        id: `t:${term}`,
        kind: "term",
        courseId: null,
        color: null,
        label: term,
        term,
        pages: null,
        bytes: 0,
        words: holders.length,
        isNew: false,
        time: sharedSince(holders),
        past: holders.every((h) => h.past),
      };
      add(tn);
      added++;
      for (const h of holders) links.push({ source: tn.id, target: h.id, kind: "term", w: 0.5 });
    }
  }

  const neighbors = new Map<string, Set<string>>();
  for (const l of links) {
    const s = typeof l.source === "string" ? l.source : l.source.id;
    const t = typeof l.target === "string" ? l.target : l.target.id;
    if (!neighbors.has(s)) neighbors.set(s, new Set());
    if (!neighbors.has(t)) neighbors.set(t, new Set());
    neighbors.get(s)!.add(t);
    neighbors.get(t)!.add(s);
  }
  const fileTimes = nodes.filter((n) => n.kind === "file").map((n) => n.time);
  return {
    nodes,
    links,
    byId,
    neighbors,
    byPath,
    minTime: fileTimes.length ? Math.min(...fileTimes) : 0,
    maxTime: fileTimes.length ? Math.max(...fileTimes) : 0,
    stats: { files: fileTimes.length, pages, courses: nodes.filter((n) => n.kind === "course").length },
  };
}

// ------------------------------------------------------------------ Beispieldaten (Browser)

// Damit die Ansicht auch ohne Mac-App etwas zeigt (Design, Demo-Modus): erfundene Fachbegriffe je Kurs,
// ein paar davon absichtlich in zwei Kursen, damit Begriffs-Knoten entstehen.
const DEMO_TERMS: Record<string, string[]> = {
  softwaretechnik: ["Entwurfsmuster", "Anforderungen", "UML", "Klassendiagramm", "Observer", "Architektur", "Vererbung", "Schnittstelle", "Refactoring", "Testfall"],
  bwl: ["Kostenrechnung", "Deckungsbeitrag", "Marketing", "Geschäftsprozess", "Fixkosten", "Absatz", "Logistik", "Controlling", "Wertschöpfung", "Prozessmodell"],
  mathe: ["Grenzwert", "Folge", "Stetigkeit", "Induktion", "Relation", "Abbildung", "Menge", "Beweis", "Funktion", "Reihe"],
  datenbanken: ["SQL", "Relation", "Normalform", "Schlüssel", "Transaktion", "Schema", "Anfrage", "Prozessmodell", "Index", "Join"],
  rechnernetze: ["Protokoll", "Routing", "TCP", "Paket", "Schichtenmodell", "Latenz", "Schnittstelle", "DNS"],
  programmierung: ["Klasse", "Objekt", "Vererbung", "Schnittstelle", "Rekursion", "Algorithmus", "Datentyp", "Liste"],
  linalg: ["Matrix", "Vektor", "Determinante", "Eigenwert", "Abbildung", "Basis", "Gleichungssystem"],
  englisch: ["Vocabulary", "Essay", "Grammar", "Presentation", "Argument"],
};

function hash(s: string) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

let demoCache: { key: Course[]; topics: Record<string, GraphTopicFile>; index: Record<string, string> } | null = null;

function demoTopics(courses: Course[]) {
  if (demoCache?.key === courses) return demoCache;
  const topics: Record<string, GraphTopicFile> = {};
  const index: Record<string, string> = {};
  const vec = new Map<string, Map<string, number>>();
  for (const c of courses) {
    const pool = DEMO_TERMS[c.id] ?? ["Grundlagen", "Methode", "Modell", "Analyse", "Praxis"];
    for (const f of c.folders.flatMap((x) => x.files)) {
      const h = hash(f.id);
      const pages = f.kind === "pdf" ? 4 + (h % 46) : 1;
      const pick = [0, 1, 2, 3].map((i) => pool[(h + i * 7 + (h >> (i + 3))) % pool.length]).filter((t, i, a) => a.indexOf(t) === i);
      const weights = pick.map((_, i) => 1 / (i + 1.4));
      const norm = Math.hypot(...weights);
      topics[f.id] = { pages, words: pages * 180, top: pick.map((t, i) => [t.toLowerCase(), t, weights[i] / norm]), near: [] };
      vec.set(f.id, new Map(pick.map((t, i) => [t, weights[i] / norm])));
      index[f.id] = pick.map((t, i) => `${t.toLowerCase()}\t${12 - i * 3}\t${[1, 2 + (h % 5), 6 + (h % 9)].join(",")}\t${t}`).join("\n");
    }
  }
  const ids = [...vec.keys()];
  for (const a of ids) {
    const near: [string, number, string[]][] = [];
    for (const b of ids) {
      if (a === b) continue;
      const va = vec.get(a)!;
      const vb = vec.get(b)!;
      const shared = [...va.keys()].filter((t) => vb.has(t));
      if (!shared.length) continue;
      const sim = shared.reduce((n, t) => n + va.get(t)! * vb.get(t)!, 0);
      near.push([b, sim, shared]);
    }
    near.sort((x, y) => y[1] - x[1]);
    topics[a].near = near.slice(0, 6);
  }
  demoCache = { key: courses, topics, index };
  return demoCache;
}

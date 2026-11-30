// Arten (collections) und wo sie in den Datendateien des Backends liegen (docs/sync.md, Tabelle „Arten“).
// Je Datei: zerlegen (Datei → Datensätze) und anwenden (Datensatz → Patch-Schritte für window.studi.sync.patch).

import type { SyncFile, SyncPatchOp } from "../desktop";
import { isObj } from "./canon";

export type Collection =
  | "done"
  | "event"
  | "hidden"
  | "slot"
  | "module"
  | "calendar"
  | "seen"
  | "course"
  | "card"
  | "studylog"
  | "analysis"
  | "sheet"
  | "glossary"
  | "weektitle"
  | "pref"
  | "resume";

/** Quelle eines Datensatzes: eine Backend-Datei, der localStorage oder nur der Abgleich selbst. */
export type Source = SyncFile | "prefs" | "resume";

export const SOURCE_OF: Record<Collection, Source> = {
  done: "deadlines-done.json",
  event: "custom-events.json",
  hidden: "custom-events.json",
  slot: "config.json",
  module: "config.json",
  calendar: "config.json",
  course: "config.json",
  seen: "seen.json",
  card: "study/cards.json",
  studylog: "study/log.json",
  analysis: "study/analyses.json",
  sheet: "study/sheets.json",
  glossary: "study/glossary.json",
  weektitle: "study/week-titles.json",
  pref: "prefs",
  resume: "resume",
};

export const COLLECTIONS = Object.keys(SOURCE_OF) as Collection[];
export const isCollection = (c: string): c is Collection => c in SOURCE_OF;

export const FILES: SyncFile[] = [
  "deadlines-done.json",
  "custom-events.json",
  "seen.json",
  "config.json",
  "study/cards.json",
  "study/log.json",
  "study/analyses.json",
  "study/sheets.json",
  "study/glossary.json",
  "study/week-titles.json",
];

export const MAX_KEY = 512;

/** Datensatz-Id im Abgleich: "<art>:<schlüssel>" (Arten enthalten keinen Doppelpunkt). */
export const rid = (c: Collection, k: string) => `${c}:${k}`;
export function splitRid(id: string): { c: Collection; k: string } {
  const i = id.indexOf(":");
  return { c: id.slice(0, i) as Collection, k: id.slice(i + 1) };
}

/** Lernstatistik: Schlüssel eines Geräts gehören nur diesem Gerät (G-Counter). Alles andere darf jedes Gerät ändern. */
export function owned(c: Collection, k: string, device: string): boolean {
  return c !== "studylog" || k.slice(k.lastIndexOf("/") + 1) === device;
}

export interface SplitCtx {
  device: string;
  /** Lernstatistik nur ab diesem Tag (YYYY-MM-DD, 400 Tage zurück). */
  since: string;
  /** Lokale PDF je Lernzettel-Id (aus blobInfo), fehlt = keine lokale PDF. */
  blobs: Map<string, { sha: string; size: number }>;
}

type Out = Map<string, unknown>;

function put(out: Out, c: Collection, k: string, v: unknown) {
  if (v === undefined || v === null || k.length === 0 || k.length > MAX_KEY) return;
  out.set(rid(c, k), v);
}

const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const obj = (v: unknown): Record<string, unknown> => (isObj(v) ? v : {});
const byId = (out: Out, c: Collection, items: unknown) => {
  for (const it of list(items)) if (isObj(it) && typeof it.id === "string") put(out, c, it.id, it);
};

/** Datei in Datensätze zerlegen (rid → Wert). */
export function splitFile(file: SyncFile, data: unknown, ctx: SplitCtx): Out {
  const out: Out = new Map();
  const d = obj(data);
  switch (file) {
    case "deadlines-done.json":
      for (const [k, v] of Object.entries(obj(d.done))) put(out, "done", k, v);
      break;
    case "custom-events.json":
      byId(out, "event", d.events);
      for (const k of list(d.hidden)) if (typeof k === "string") put(out, "hidden", k, true);
      break;
    case "seen.json":
      for (const [k, v] of Object.entries(obj(d.seen))) put(out, "seen", k, v);
      break;
    case "config.json":
      for (const [mod, slots] of Object.entries(obj(d.slotChoices)))
        for (const s of list(slots)) if (typeof s === "string") put(out, "slot", `${mod}/${s}`, true);
      for (const [mod, m] of Object.entries(obj(d.modules))) {
        const mm = obj(m);
        if (typeof mm.name === "string") put(out, "module", `${mod}/name`, mm.name);
        if (typeof mm.color === "string") put(out, "module", `${mod}/color`, mm.color);
      }
      for (const cal of list(d.calendars))
        if (isObj(cal) && typeof cal.id === "string") put(out, "calendar", cal.id, { id: cal.id, url: cal.url, name: cal.name });
      for (const c of list(d.courses))
        if (isObj(c) && typeof c.id === "string")
          put(out, "course", c.id, { selected: Boolean(c.selected), videos: Boolean(c.videos), title: String(c.title ?? ""), folder: c.folder ?? null });
      break;
    case "study/cards.json":
      for (const [k, v] of Object.entries(d)) put(out, "card", k, v);
      break;
    case "study/log.json": {
      const days = (dev: string, src: unknown) => {
        const s = obj(src);
        for (const [day, n] of Object.entries(obj(s.days))) if (day >= ctx.since) put(out, "studylog", `d/${day}/${dev}`, n);
        for (const [day, n] of Object.entries(obj(s.newDays))) if (day >= ctx.since) put(out, "studylog", `n/${day}/${dev}`, n);
      };
      days(ctx.device, d);
      for (const [dev, s] of Object.entries(obj(d.remote))) if (dev !== ctx.device) days(dev, s);
      break;
    }
    case "study/analyses.json":
      for (const [k, v] of Object.entries(d)) put(out, "analysis", k, v);
      break;
    case "study/sheets.json":
      for (const s of list(d.sheets)) {
        if (!isObj(s) || typeof s.id !== "string") continue;
        const { pdf: _pdf, ...rest } = s; // eslint-disable-line @typescript-eslint/no-unused-vars
        const blob = ctx.blobs.get(s.id);
        put(out, "sheet", s.id, blob ? { ...rest, pdfSha: blob.sha, pdfSize: blob.size } : rest);
      }
      break;
    case "study/glossary.json":
      for (const [mod, g] of Object.entries(d)) {
        const gg = obj(g);
        for (const e of list(gg.custom)) if (isObj(e) && typeof e.id === "string") put(out, "glossary", `${mod}/c/${e.id}`, e);
        for (const [k, v] of Object.entries(obj(gg.edits))) put(out, "glossary", `${mod}/e/${k}`, v);
      }
      break;
    case "study/week-titles.json":
      for (const [k, v] of Object.entries(d)) put(out, "weektitle", k, v);
      break;
  }
  return out;
}

/** Text bis zum n-ten "/" abtrennen: cut("a/b/c/d", 2) → ["a", "b", "c/d"]. */
function cut(k: string, n: number): string[] {
  const parts: string[] = [];
  let rest = k;
  for (let i = 0; i < n; i++) {
    const j = rest.indexOf("/");
    if (j < 0) return [];
    parts.push(rest.slice(0, j));
    rest = rest.slice(j + 1);
  }
  return [...parts, rest];
}

/**
 * Patch-Schritte, die einen Datensatz in die Datei schreiben (v = null: löschen). work = Arbeitskopie der Datei mit den
 * Schritten davor, damit z. B. „leere Liste → Modul-Eintrag löschen“ stimmt. course wird nie geschrieben.
 */
export function opsFor(c: Collection, k: string, v: unknown, work: unknown): SyncPatchOp[] {
  const del = v === null || v === undefined;
  const setOrDel = (path: string[]): SyncPatchOp[] => [del ? { op: "del", path } : { op: "set", path, value: v }];
  switch (c) {
    case "done":
      return setOrDel(["done", k]);
    case "seen":
      return setOrDel(["seen", k]);
    case "event":
      return [del ? { op: "pull", path: ["events"], id: k } : { op: "put", path: ["events"], id: k, value: obj(v) }];
    case "hidden":
      return [{ op: del ? "rm" : "add", path: ["hidden"], value: k }];
    case "slot": {
      const [mod, slot] = cut(k, 1);
      if (!mod || !slot) return [];
      if (!del) return [{ op: "add", path: ["slotChoices", mod], value: slot }];
      const left = list(obj(obj(work).slotChoices)[mod]).filter((s) => s !== slot);
      return left.length
        ? [{ op: "rm", path: ["slotChoices", mod], value: slot }]
        : [{ op: "rm", path: ["slotChoices", mod], value: slot }, { op: "del", path: ["slotChoices", mod] }];
    }
    case "module": {
      const [mod, field] = cut(k, 1);
      return mod && (field === "name" || field === "color") ? setOrDel(["modules", mod, field]) : [];
    }
    case "calendar":
      return [del ? { op: "pull", path: ["calendars"], id: k } : { op: "put", path: ["calendars"], id: k, value: obj(v) }];
    case "card":
    case "analysis":
    case "weektitle":
      return setOrDel([k]);
    case "sheet":
      return [del ? { op: "pull", path: ["sheets"], id: k } : { op: "put", path: ["sheets"], id: k, value: obj(v) }];
    case "glossary": {
      const [mod, kind, id] = cut(k, 2);
      if (!mod || !id) return [];
      if (kind === "c") return [del ? { op: "pull", path: [mod, "custom"], id } : { op: "put", path: [mod, "custom"], id, value: obj(v) }];
      if (kind === "e") return setOrDel([mod, "edits", id]);
      return [];
    }
    case "studylog": {
      const [kind, day, dev] = cut(k, 2);
      const field = kind === "d" ? "days" : kind === "n" ? "newDays" : null;
      return field && day && dev ? setOrDel(["remote", dev, field, day]) : [];
    }
    default:
      return []; // course, pref, resume: nicht in Backend-Dateien
  }
}

/** Patch-Schritte auf eine Kopie anwenden (gleiche Bedeutung wie im Backend, ohne Säubern). Gibt die neue Wurzel zurück. */
export function applyOps(data: unknown, ops: SyncPatchOp[]): Record<string, unknown> {
  const root: Record<string, unknown> = isObj(data) ? data : {};
  const parent = (path: string[], create: boolean) => {
    let cur: Record<string, unknown> = root;
    for (const p of path.slice(0, -1)) {
      if (!isObj(cur[p])) {
        if (!create) return null;
        cur[p] = {};
      }
      cur = cur[p] as Record<string, unknown>;
    }
    return cur;
  };
  const listAt = (path: string[]) => {
    const p = parent(path, true)!;
    const last = path[path.length - 1];
    if (!Array.isArray(p[last])) p[last] = [];
    return { p, last, arr: p[last] as unknown[] };
  };
  for (const op of ops) {
    if (!op.path.length) continue;
    const last = op.path[op.path.length - 1];
    if (op.op === "set") parent(op.path, true)![last] = op.value;
    else if (op.op === "del") {
      const p = parent(op.path, false);
      if (p) delete p[last];
    } else if (op.op === "put" || op.op === "pull") {
      const { p, last: l, arr } = listAt(op.path);
      const i = arr.findIndex((x) => isObj(x) && x.id === op.id);
      if (op.op === "pull") p[l] = arr.filter((x) => !(isObj(x) && x.id === op.id));
      else if (i >= 0) arr[i] = { ...op.value, id: op.id };
      else arr.push({ ...op.value, id: op.id });
    } else {
      const { p, last: l, arr } = listAt(op.path);
      if (op.op === "add") {
        if (!arr.includes(op.value)) arr.push(op.value);
      } else p[l] = arr.filter((x) => x !== op.value);
    }
  }
  return root;
}

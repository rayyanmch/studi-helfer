// Einstellungen der Oberfläche aus dem localStorage (Art „pref“, docs/sync.md „localStorage-Whitelist“).
//   value: ganzer Wert ist ein Datensatz       → Schlüssel = Speicher-Schlüssel
//   map:   je Eigenschaft eines Objekts        → "<schlüssel>#<eigenschaft>"
//   set:   je Eintrag einer Liste von Texten   → "<schlüssel>#<eintrag>", Wert true
// Manche Werte stehen als roher Text im Speicher („week“, „on“, Datum), andere als JSON. Gelesen wird JSON, wenn es
// sich parsen lässt, sonst der Text; geschrieben wird ein Text roh, solange er kein gültiges JSON ist.

import { isObj } from "./canon";
import { MAX_KEY, rid } from "./collections";

export interface StorageLike {
  readonly length: number;
  key(index: number): string | null;
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

type Mode = "value" | "map" | "set";

const MODES: Record<string, Mode> = {
  "studi.weeksReviewed": "map", // { modul: Wochen-Keys[] }
  "studi.hiddenWeeks": "map", // { modul: Wochen-Keys[] }
  "studi.docTypes": "map", // { dateiId: Art }
  "studi.snoozed": "map", // { mailId: ISO-Zeit }
  "studi.examRegistered": "set",
  "studi.unsubscribed": "set",
  "studi.ignoredEvents": "set",
  "studi.placeFavs": "set",
  "studi.progress": "value",
  "studi.mensa.prefs": "value",
  "studi.sheetTone": "value", // roher Text
  "studi.sheetPrefs3": "value",
  "studi.filesGroup": "value", // roher Text
  "studi.showClasses": "value", // "0"/"1"
  "studi.calMode": "value", // roher Text
  "studi.welcomeSeen": "value", // "1"
  "studi.reviewSince": "value", // Datum als roher Text
  "studi.calendars": "value", // { ilias, google } (Kalender-Haken, nicht die Kalender-Abos)
  "studi.graph": "value", // Graph-Ansicht: Farbe, Größe, Filter (graph-data.ts)
};
const PREFIXES = ["studi.math.", "studi.glossarySeen."]; // je Modul, Wert

export function prefMode(key: string): Mode | null {
  if (key.endsWith(".demo")) return null;
  return MODES[key] ?? (PREFIXES.some((p) => key.startsWith(p) && key.length > p.length) ? "value" : null);
}

function parse(raw: string): unknown {
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

function encode(v: unknown): string {
  if (typeof v !== "string") return JSON.stringify(v);
  try {
    JSON.parse(v);
    return JSON.stringify(v); // "1" als Text muss als "\"1\"" stehen, sonst liest man die Zahl 1
  } catch {
    return v;
  }
}

/** Alle abzugleichenden Einstellungen als Datensätze (rid → Wert). */
export function splitPrefs(storage: StorageLike): Map<string, unknown> {
  const out = new Map<string, unknown>();
  const add = (k: string, v: unknown) => {
    if (k.length <= MAX_KEY && v !== null && v !== undefined) out.set(rid("pref", k), v);
  };
  const keys: string[] = [];
  for (let i = 0; i < storage.length; i++) {
    const k = storage.key(i);
    if (k && prefMode(k)) keys.push(k);
  }
  for (const key of keys) {
    const raw = storage.getItem(key);
    if (raw === null) continue;
    const v = parse(raw);
    const mode = prefMode(key);
    if (mode === "value") add(key, v);
    else if (mode === "map" && isObj(v)) for (const [p, pv] of Object.entries(v)) add(`${key}#${p}`, pv);
    else if (mode === "set" && Array.isArray(v)) for (const x of v) if (typeof x === "string") add(`${key}#${x}`, true);
  }
  return out;
}

/** Datensätze in den Speicher schreiben (v = null: löschen). Gibt die geänderten Speicher-Schlüssel zurück. */
export function applyPrefs(storage: StorageLike, items: { k: string; v: unknown }[]): string[] {
  const byKey = new Map<string, { part: string | null; v: unknown }[]>();
  for (const { k, v } of items) {
    const i = k.indexOf("#");
    const key = i < 0 ? k : k.slice(0, i);
    const part = i < 0 ? null : k.slice(i + 1);
    byKey.set(key, [...(byKey.get(key) ?? []), { part, v }]);
  }
  const changed: string[] = [];
  for (const [key, list] of byKey) {
    const mode = prefMode(key);
    if (!mode) continue;
    const raw = storage.getItem(key);
    const cur = raw === null ? null : parse(raw);
    let next: string | null;
    if (mode === "value") {
      const v = list[list.length - 1].v;
      next = v === null || v === undefined ? null : encode(v);
    } else if (mode === "map") {
      const o: Record<string, unknown> = isObj(cur) ? { ...cur } : {};
      for (const { part, v } of list) {
        if (part === null) continue;
        if (v === null || v === undefined) delete o[part];
        else o[part] = v;
      }
      next = JSON.stringify(o);
    } else {
      let arr = Array.isArray(cur) ? cur.filter((x): x is string => typeof x === "string") : [];
      for (const { part, v } of list) {
        if (part === null) continue;
        if (v === null || v === undefined) arr = arr.filter((x) => x !== part);
        else if (!arr.includes(part)) arr.push(part);
      }
      next = JSON.stringify(arr);
    }
    if (next === raw) continue;
    try {
      if (next === null) storage.removeItem(key);
      else storage.setItem(key, next);
      changed.push(key);
    } catch {
      // Speicher voll oder gesperrt: bleibt beim alten Wert, der nächste Scan meldet den Unterschied nicht als Änderung
    }
  }
  return changed;
}

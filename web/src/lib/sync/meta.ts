// Lokale Metadaten des Abgleichs (IndexedDB „ordo-sync“, ohne Bibliothek): Geräte-Id, Nutzer, Pull-Cursor,
// letzte HLC, je Datensatz {hlc, h} (Stand auf dem Server) und die Outbox (lokale Änderungen, noch nicht gesendet).
// Ohne IndexedDB (alte Browser, private Fenster) liegt alles nur im Speicher; dann beginnt der Abgleich nach einem
// Neustart mit der ersten Übernahme, was dank „Server gewinnt“ nichts kaputt macht.

import type { Collection } from "./collections";

export interface RecMeta {
  hlc: string;
  h: string; // Hash des Werts (TOMB = gelöscht)
  sha?: string; // nur Lernzettel: Hash der PDF (zum Aufräumen im Storage)
}

export interface OutEntry {
  c: Collection;
  k: string;
  v: unknown; // null = löschen
  h: string;
  hlc: string;
}

export interface MetaSnapshot {
  kv: Record<string, unknown>;
  records: Map<string, RecMeta>;
  outbox: Map<string, OutEntry>;
}

export interface MetaChange {
  clear?: boolean; // vorher alles löschen (neuer Nutzer, Konto gelöscht)
  kv: [string, unknown][];
  records: [string, RecMeta | null][];
  outbox: [string, OutEntry | null][];
}

export interface MetaStore {
  load(): Promise<MetaSnapshot>;
  save(change: MetaChange): Promise<void>;
}

/** Im Speicher (Tests und Notlösung). Übersteht einen „Neustart“ der Engine, solange das Objekt lebt. */
export function memoryMeta(): MetaStore & { snapshot: MetaSnapshot } {
  const snapshot: MetaSnapshot = { kv: {}, records: new Map(), outbox: new Map() };
  const copy = <T>(v: T): T => (v === undefined ? v : structuredClone(v));
  return {
    snapshot,
    async load() {
      return { kv: copy(snapshot.kv), records: copy(snapshot.records), outbox: copy(snapshot.outbox) };
    },
    async save(ch) {
      if (ch.clear) {
        snapshot.kv = {};
        snapshot.records.clear();
        snapshot.outbox.clear();
      }
      for (const [k, v] of ch.kv) snapshot.kv[k] = copy(v);
      for (const [k, v] of ch.records) {
        if (v) snapshot.records.set(k, copy(v));
        else snapshot.records.delete(k);
      }
      for (const [k, v] of ch.outbox) {
        if (v) snapshot.outbox.set(k, copy(v));
        else snapshot.outbox.delete(k);
      }
    },
  };
}

const STORES = ["kv", "records", "outbox"] as const;

function done<T>(r: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

function finished(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

export async function indexedDbMeta(name = "ordo-sync"): Promise<MetaStore | null> {
  if (typeof indexedDB === "undefined") return null;
  let db: IDBDatabase;
  try {
    const open = indexedDB.open(name, 1);
    open.onupgradeneeded = () => {
      for (const s of STORES) if (!open.result.objectStoreNames.contains(s)) open.result.createObjectStore(s);
    };
    db = await done(open);
  } catch {
    return null;
  }
  return {
    async load() {
      const tx = db.transaction([...STORES], "readonly");
      const all = async (s: (typeof STORES)[number]) => {
        const store = tx.objectStore(s);
        const [keys, values] = await Promise.all([done(store.getAllKeys()), done(store.getAll())]);
        return keys.map((k, i) => [String(k), values[i]] as [string, unknown]);
      };
      const [kv, records, outbox] = await Promise.all([all("kv"), all("records"), all("outbox")]);
      return {
        kv: Object.fromEntries(kv),
        records: new Map(records as [string, RecMeta][]),
        outbox: new Map(outbox as [string, OutEntry][]),
      };
    },
    async save(ch) {
      const tx = db.transaction([...STORES], "readwrite");
      const write = (s: (typeof STORES)[number], list: [string, unknown][]) => {
        const store = tx.objectStore(s);
        if (ch.clear) store.clear();
        for (const [k, v] of list) {
          if (v === null || v === undefined) store.delete(k);
          else store.put(v, k);
        }
      };
      write("kv", ch.kv);
      write("records", ch.records);
      write("outbox", ch.outbox);
      await finished(tx);
    },
  };
}

/**
 * Arbeitsstand im Speicher mit Merkliste der Änderungen. flush() schreibt alles Geänderte in einem Rutsch
 * (eine IndexedDB-Transaktion: Datensätze und Cursor ändern sich immer zusammen).
 */
export class Meta {
  kv: Record<string, unknown> = {};
  records = new Map<string, RecMeta>();
  outbox = new Map<string, OutEntry>();
  private store: MetaStore;
  private dirtyKv = new Set<string>();
  private dirtyRec = new Set<string>();
  private dirtyOut = new Set<string>();
  private cleared = false;
  private writing: Promise<void> = Promise.resolve();

  constructor(store: MetaStore) {
    this.store = store;
  }

  async load() {
    const s = await this.store.load();
    this.kv = s.kv;
    this.records = s.records;
    this.outbox = s.outbox;
  }

  get<T>(k: string): T | undefined {
    return this.kv[k] as T | undefined;
  }

  set(k: string, v: unknown) {
    this.kv[k] = v;
    this.dirtyKv.add(k);
  }

  setRec(id: string, m: RecMeta | null) {
    if (m) this.records.set(id, m);
    else this.records.delete(id);
    this.dirtyRec.add(id);
  }

  setOut(id: string, e: OutEntry | null) {
    if (e) this.outbox.set(id, e);
    else this.outbox.delete(id);
    this.dirtyOut.add(id);
  }

  /** Alles vergessen außer den genannten kv-Schlüsseln (z. B. Geräte-Id). */
  reset(keep: string[]) {
    const kept = Object.fromEntries(keep.filter((k) => k in this.kv).map((k) => [k, this.kv[k]]));
    this.kv = {};
    this.records.clear();
    this.outbox.clear();
    this.dirtyKv.clear();
    this.dirtyRec.clear();
    this.dirtyOut.clear();
    this.cleared = true;
    for (const [k, v] of Object.entries(kept)) this.set(k, v);
  }

  flush(): Promise<void> {
    const ch: MetaChange = {
      clear: this.cleared,
      kv: [...this.dirtyKv].map((k) => [k, this.kv[k] ?? null]),
      records: [...this.dirtyRec].map((k) => [k, this.records.get(k) ?? null]),
      outbox: [...this.dirtyOut].map((k) => [k, this.outbox.get(k) ?? null]),
    };
    this.cleared = false;
    this.dirtyKv.clear();
    this.dirtyRec.clear();
    this.dirtyOut.clear();
    if (!ch.clear && !ch.kv.length && !ch.records.length && !ch.outbox.length) return this.writing;
    this.writing = this.writing.then(
      () => this.store.save(ch),
      () => this.store.save(ch),
    );
    return this.writing;
  }
}

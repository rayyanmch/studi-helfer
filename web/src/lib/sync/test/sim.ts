// Prüfstand für den Abgleich: simulierter Server (gleiche Bedeutung wie die SQL-Funktionen in docs/sync.md),
// simulierte Backend-Dateien (Regeln wie desktop/lib/sync-files.js, inkl. Säubern), localStorage im Speicher und
// Geräte, die alles zusammenstecken. Nur ausgedachte Daten.

import { createHash } from "node:crypto";
import type { SyncBackendApi, SyncFile, SyncPatchOp } from "../../desktop";
import { canonical, clone, isObj } from "../canon";
import { FILES, applyOps } from "../collections";
import { SyncEngine } from "../engine";
import { memoryMeta } from "../meta";
import { splitPrefs, type StorageLike } from "../prefs";
import { SyncError, type HelloResult, type PullResult, type Remote, type WireRecord } from "../remote";

export const sha256 = (s: string | Uint8Array) => createHash("sha256").update(s).digest("hex");
const bytes = (v: unknown) => Buffer.byteLength(JSON.stringify(v ?? null));

// ------------------------------------------------------------------ Zufall mit Startwert

export function rng(seed: number) {
  let a = seed >>> 0;
  const next = () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return {
    next,
    int: (n: number) => Math.floor(next() * n),
    pick: <T>(arr: readonly T[]): T => arr[Math.floor(next() * arr.length)],
    chance: (p: number) => next() < p,
  };
}

// ------------------------------------------------------------------ Server

interface Row {
  collection: string;
  key: string;
  value: unknown;
  hlc: string;
  device: string;
  seq: number;
}

export interface Metrics {
  calls: Record<string, number>;
  recordsUp: number;
  recordsDown: number;
  bytesUp: number;
  bytesDown: number;
  applied: number;
  signals: number;
}

const newMetrics = (): Metrics => ({ calls: {}, recordsUp: 0, recordsDown: 0, bytesUp: 0, bytesDown: 0, applied: 0, signals: 0 });

/** Ein Nutzer, gleiche Regeln wie sync_hello/sync_push/sync_pull (Postgres: hlc collate "C" = Textvergleich). */
export class FakeServer {
  rows = new Map<string, Row>();
  seq = 0;
  horizon = 0;
  devices = new Map<string, { id: string; name: string; platform: string; app_version: string; last_seen: number }>();
  blobs = new Map<string, Uint8Array>();
  listeners = new Set<(device: string) => void>();
  metrics = newMetrics();
  maxRecords = 50_000;

  count(call: string, up: unknown, down: unknown) {
    this.metrics.calls[call] = (this.metrics.calls[call] ?? 0) + 1;
    this.metrics.bytesUp += bytes(up);
    this.metrics.bytesDown += bytes(down);
  }

  hello(p: { device: string; name: string; platform: string; version: string }): HelloResult {
    this.devices.set(p.device, { id: p.device, name: p.name, platform: p.platform, app_version: p.version, last_seen: Date.now() });
    const res: HelloResult = {
      plan: "free",
      planUntil: null,
      devices: [...this.devices.values()].map((d) => ({ id: d.id, name: d.name, platform: d.platform as "mac", appVersion: d.app_version, lastSeen: d.last_seen })),
      serverTime: Date.now(),
    };
    this.count("hello", p, res);
    return res;
  }

  push(device: string, records: WireRecord[]) {
    if (!Array.isArray(records) || records.length > 500) throw new SyncError("server", "too many records");
    const limit = Date.now() + 10 * 60_000;
    for (const r of records) {
      if (!/^[a-z]{2,20}$/.test(r.collection) || !r.key || r.key.length > 512) throw new SyncError("server", "invalid record");
      const m = /^(\d{13})-[0-9a-f]{4}-[a-z0-9]{12}$/.exec(r.hlc);
      if (!m) throw new SyncError("server", "invalid hlc");
      if (Number(m[1]) > limit) throw new SyncError("clock_skew", "clock_skew");
      if (bytes(r.value) > 256 * 1024) throw new SyncError("too_large", "too_large");
    }
    let applied = 0;
    let ignored = 0;
    for (const r of records) {
      const id = `${r.collection}\u0000${r.key}`;
      const cur = this.rows.get(id);
      if (cur && !(r.hlc > cur.hlc)) {
        ignored += 1;
        continue;
      }
      if (!cur && this.rows.size >= this.maxRecords) throw new SyncError("quota", "quota");
      this.rows.set(id, { collection: r.collection, key: r.key, value: clone(r.value ?? null), hlc: r.hlc, device, seq: ++this.seq });
      applied += 1;
    }
    const res = { applied, ignored };
    this.metrics.recordsUp += records.length;
    this.metrics.applied += applied;
    this.count("push", { p_device: device, p_records: records }, res);
    if (applied > 0) {
      this.metrics.signals += 1;
      for (const l of [...this.listeners]) l(device); // ein Signal je Push
    }
    return res;
  }

  pull(since: number, limit: number, device?: string): PullResult {
    let res: PullResult;
    if (since > 0 && since < this.horizon) res = { records: [], next: since, more: false, reset: true };
    else {
      const rows = [...this.rows.values()].filter((r) => r.seq > since && (!device || r.device !== device)).sort((a, b) => a.seq - b.seq);
      const page = rows.slice(0, limit);
      res = {
        records: page.map((r) => ({ collection: r.collection, key: r.key, value: clone(r.value), hlc: r.hlc, seq: r.seq })),
        // wie der echte Server: ohne weitere Seite steht der Cursor auf der aktuellen Position (auch hinter eigenen Zeilen)
        next: rows.length > limit ? page[page.length - 1].seq : Math.max(since, page.length ? page[page.length - 1].seq : 0, this.seq),
        more: rows.length > limit,
        reset: false,
      };
    }
    this.metrics.recordsDown += res.records.length;
    this.count("pull", { p_since: since, p_limit: limit, ...(device ? { p_device: device } : {}) }, res);
    return res;
  }

  forget(device: string) {
    this.devices.delete(device);
    this.count("forget", { device }, null);
  }

  /** Aufräumen wie pg_cron: alle Grabsteine weg, horizon_seq nachziehen. */
  gc() {
    for (const [id, r] of this.rows)
      if (r.value === null) {
        this.rows.delete(id);
        this.horizon = Math.max(this.horizon, r.seq);
      }
  }

  value(collection: string, key: string) {
    return this.rows.get(`${collection}\u0000${key}`)?.value;
  }
}

export interface Net {
  offline: boolean;
  failBefore: number; // nächste Pushes brechen ab, bevor der Server sie sieht
  failAfter: number; // nächste Pushes kommen an, aber die Antwort geht verloren
}

export function fakeRemote(server: FakeServer, net: Net): Remote {
  const guard = () => {
    if (net.offline) throw new SyncError("offline", "Failed to fetch");
  };
  return {
    async hello(p) {
      guard();
      return server.hello(p);
    },
    async push(device, records) {
      guard();
      if (net.failBefore > 0) {
        net.failBefore -= 1;
        throw new SyncError("offline", "network down before commit");
      }
      const res = server.push(device, clone(records));
      if (net.failAfter > 0) {
        net.failAfter -= 1;
        throw new SyncError("offline", "network down after commit");
      }
      return res;
    },
    async pull(since, limit, device) {
      guard();
      return server.pull(since, limit, device);
    },
    async forgetDevice(id) {
      guard();
      server.forget(id);
    },
    listen(_uid, onChanged, onLive) {
      const fn = (d: string) => {
        if (!net.offline) onChanged(d);
      };
      server.listeners.add(fn);
      onLive(true);
      return () => server.listeners.delete(fn);
    },
    async uploadUrl(path) {
      guard();
      server.count("storageExists", path, null);
      if (server.blobs.has(path)) return null;
      server.count("storageSignUpload", path, null);
      return `https://fake.storage/upload/${path}`;
    },
    async downloadUrl(path) {
      guard();
      server.count("storageSignDownload", path, null);
      if (!server.blobs.has(path)) throw new SyncError("missing", "Object not found");
      return `https://fake.storage/download/${path}`;
    },
    async removeBlobs(paths) {
      guard();
      server.count("storageRemove", paths, null);
      for (const p of paths) server.blobs.delete(p);
    },
  };
}

/** fetch für signierte Adressen des simulierten Storage (für das echte sync-files.js). */
export function fakeFetch(server: FakeServer) {
  return async (url: string | URL, init?: { method?: string; body?: Uint8Array }) => {
    const u = String(url);
    const up = u.match(/^https:\/\/fake\.storage\/upload\/(.+)$/);
    if (up && init?.method === "PUT") {
      server.blobs.set(up[1], new Uint8Array(init.body!));
      server.metrics.bytesUp += init.body!.length;
      return new Response("{}", { status: 200 });
    }
    const down = u.match(/^https:\/\/fake\.storage\/download\/(.+)$/);
    const blob = down && server.blobs.get(down[1]);
    if (!blob) return new Response("not found", { status: 404 });
    server.metrics.bytesDown += blob.length;
    return new Response(blob as unknown as BodyInit, { status: 200, headers: { "content-length": String(blob.length) } });
  };
}

// ------------------------------------------------------------------ Backend-Dateien (Regeln wie sync-files.js)

const COLORS = ["blue", "orange", "green", "plum", "ochre", "teal", "rose", "indigo"];
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;
const str = (v: unknown, max: number) => (typeof v === "string" ? v.replace(/[\u0000-\u001f]/g, " ").trim().slice(0, max) : "");

/** Wie backend.cleanEvent. */
export function cleanEvent(ev: unknown): Record<string, unknown> | null {
  if (!isObj(ev) || typeof ev.id !== "string" || !/^ev-[a-z0-9]{4,24}$/.test(ev.id) || !ISO_DAY.test(String(ev.date ?? ""))) return null;
  const start = HHMM.test(String(ev.start ?? "")) ? ev.start : null;
  const end = start && HHMM.test(String(ev.end ?? "")) && String(ev.end) > String(start) ? ev.end : null;
  return {
    id: ev.id,
    title: str(ev.title, 80) || "Untitled",
    moduleId: typeof ev.moduleId === "string" && ev.moduleId.length < 60 ? ev.moduleId : null,
    color: COLORS.includes(String(ev.color)) ? ev.color : null,
    kind: ["termin", "abgabe", "klausur"].includes(String(ev.kind)) ? ev.kind : "termin",
    date: ev.date,
    start,
    end,
    location: str(ev.location, 120),
    notes: str(ev.notes, 1000),
    repeat: ["none", "daily", "weekly", "biweekly", "monthly"].includes(String(ev.repeat)) ? ev.repeat : "none",
    weekdays: Array.isArray(ev.weekdays) ? [...new Set(ev.weekdays.filter((d) => Number.isInteger(d) && d >= 0 && d <= 6))] : [],
    until: ISO_DAY.test(String(ev.until ?? "")) ? ev.until : null,
    skipHolidays: ev.skipHolidays !== false,
    exceptions: Array.isArray(ev.exceptions) ? ev.exceptions.filter((d) => ISO_DAY.test(String(d))).slice(0, 400) : [],
  };
}

const EMPTY: Record<SyncFile, () => Record<string, unknown>> = {
  "deadlines-done.json": () => ({ done: {} }),
  "custom-events.json": () => ({ events: [], hidden: [] }),
  "seen.json": () => ({ seen: {} }),
  "config.json": () => ({ courses: [], notifications: true }),
  "study/cards.json": () => ({}),
  "study/log.json": () => ({ days: {} }),
  "study/analyses.json": () => ({}),
  "study/sheets.json": () => ({ sheets: [] }),
  "study/glossary.json": () => ({}),
  "study/week-titles.json": () => ({}),
};

export const localDay = (ms = Date.now()) => {
  const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

type Obj = Record<string, unknown>;
const o = (v: unknown): Obj => (isObj(v) ? v : {});

/** Simuliertes Backend eines Geräts: Dateien im Speicher, Regeln und Säubern wie desktop/lib/sync-files.js. */
export class FakeBackend implements SyncBackendApi {
  files = new Map<SyncFile, Obj>();
  version = new Map<SyncFile, number>();
  pdfs = new Map<string, string>(); // Pfad → Inhalt
  server: FakeServer;
  device: () => string = () => "";
  patches = 0;

  constructor(server: FakeServer) {
    this.server = server;
  }

  get(file: SyncFile): Obj {
    return clone(this.files.get(file) ?? EMPTY[file]());
  }

  write(file: SyncFile, data: Obj) {
    this.files.set(file, clone(data));
    this.version.set(file, (this.version.get(file) ?? 0) + 1);
  }

  private stampOf(f: SyncFile) {
    return this.files.has(f) ? `${this.version.get(f)}:${JSON.stringify(this.files.get(f)).length}` : "";
  }

  async stamps(): ReturnType<SyncBackendApi["stamps"]> {
    return Object.fromEntries(FILES.map((f) => [f, this.stampOf(f)])) as Record<SyncFile, string>;
  }

  async read(file: SyncFile): ReturnType<SyncBackendApi["read"]> {
    return { ok: true as const, data: this.get(file), stamp: this.stampOf(file) };
  }

  async patch(file: SyncFile, ops: SyncPatchOp[]): ReturnType<SyncBackendApi["patch"]> {
    this.patches += 1;
    const data = this.get(file);
    const before = JSON.stringify(data);
    let applied = 0;
    let rejected = 0;
    for (const op of ops) {
      if (this.apply(file, data, op)) applied += 1;
      else rejected += 1;
    }
    if (JSON.stringify(data) !== before) this.write(file, data);
    return { ok: true as const, stamp: this.stampOf(file), applied, rejected };
  }

  private apply(file: SyncFile, data: Obj, op: SyncPatchOp): boolean {
    const p = op.path;
    const run = (x: SyncPatchOp) => (applyOps(data, [x]), true);
    switch (file) {
      case "deadlines-done.json":
        if (p[0] !== "done" || p.length !== 2) return false;
        return op.op === "del" || (op.op === "set" && Number.isInteger(op.value)) ? run(op) : false;
      case "custom-events.json":
        if (p.length !== 1) return false;
        if (p[0] === "events") {
          if (op.op === "pull") return run(op);
          if (op.op !== "put") return false;
          const clean = cleanEvent(op.value);
          return clean ? run({ ...op, value: clean }) : false;
        }
        return p[0] === "hidden" && (op.op === "add" || op.op === "rm") ? run(op) : false;
      case "seen.json": {
        if (p[0] !== "seen" || p.length !== 2) return false;
        if (op.op === "del") return run(op);
        if (op.op !== "set" || !Number.isInteger(op.value)) return false;
        const cur = o(data.seen)[p[1]];
        return run({ ...op, value: typeof cur === "number" && cur > (op.value as number) ? cur : op.value }); // max
      }
      case "config.json": {
        if (p[0] === "slotChoices" && p.length === 2) {
          const cur = (o(data.slotChoices)[p[1]] as string[] | undefined) ?? [];
          const next = op.op === "add" ? [...new Set([...cur, op.value as string])] : op.op === "rm" ? cur.filter((x) => x !== op.value) : op.op === "del" ? [] : null;
          if (!next) return false;
          return run(next.length ? { op: "set", path: p, value: next } : { op: "del", path: p });
        }
        if (p[0] === "modules" && p.length === 3) {
          if (op.op === "del") run(op);
          else if (op.op !== "set") return false;
          else if (p[2] === "name") {
            const clean = String(op.value).replace(/\s+/g, " ").trim().slice(0, 40);
            run(clean ? { ...op, value: clean } : { op: "del", path: p });
          } else if (p[2] === "color" && COLORS.includes(String(op.value))) run(op);
          else return false;
          const m = o(data.modules);
          if (isObj(m[p[1]]) && !Object.keys(m[p[1]] as Obj).length) delete m[p[1]];
          return true;
        }
        if (p[0] === "calendars" && p.length === 1) {
          if (op.op === "pull") return run(op);
          if (op.op !== "put" || !isObj(op.value) || typeof op.value.url !== "string") return false;
          return run({ ...op, value: { id: op.id, url: op.value.url.trim(), name: String(op.value.name || "").trim().slice(0, 40) || "Calendar" } });
        }
        return false;
      }
      case "study/cards.json": {
        if (p.length !== 1) return false;
        if (op.op === "del") return run(op);
        const v = o(op.op === "set" ? op.value : null);
        if (op.op !== "set" || !Number.isInteger(v.box) || !Number.isInteger(v.reviews)) return false;
        return run({ ...op, value: { box: v.box, reviews: v.reviews, ...(v.due != null ? { due: v.due } : {}), ...(v.suspended === true ? { suspended: true } : {}) } });
      }
      case "study/log.json":
        if (p[0] !== "remote" || p.length !== 4 || !/^[a-z0-9]{12}$/.test(p[1])) return false;
        return op.op === "del" || (op.op === "set" && Number.isInteger(op.value)) ? run(op) : false;
      case "study/analyses.json": {
        if (p.length !== 1) return false;
        if (op.op === "del") return run(op);
        if (op.op !== "set" || !isObj(op.value) || !Array.isArray(op.value.cards)) return false;
        const { id: _id, ...rest } = op.value; // eslint-disable-line @typescript-eslint/no-unused-vars
        return run({ ...op, value: rest });
      }
      case "study/sheets.json": {
        if (p[0] !== "sheets" || p.length !== 1) return false;
        if (op.op === "pull") return run(op);
        if (op.op !== "put") return false;
        const { pdf: _pdf, ...next } = op.value; // eslint-disable-line @typescript-eslint/no-unused-vars
        const cur = (data.sheets as Obj[] | undefined)?.find((s) => s.id === op.id);
        if (cur && typeof cur.pdf === "string" && !(cur.pdfSha && next.pdfSha && cur.pdfSha !== next.pdfSha)) next.pdf = cur.pdf;
        return run({ ...op, value: next });
      }
      case "study/glossary.json": {
        const [mod, part, key] = p;
        if (part === "custom" && p.length === 2) {
          if (op.op === "pull") run(op);
          else if (op.op === "put") {
            const e = o(op.value);
            const cut = (x: unknown, n: number) => String(x ?? "").slice(0, n);
            run({ ...op, value: { id: op.id, kind: e.kind === "formula" ? "formula" : "term", term: cut(e.term, 300), definition: cut(e.definition, 4000), note: cut(e.note, 1000), at: Number(e.at) || 0 } });
          } else return false;
        } else if (part === "edits" && key && p.length === 3) {
          if (op.op === "del") run(op);
          else if (op.op === "set" && isObj(op.value)) run(op);
          else return false;
        } else return false;
        const g = o(data[mod]);
        if (!(g.custom as unknown[] | undefined)?.length && !Object.keys(o(g.edits)).length) delete data[mod];
        return true;
      }
      case "study/week-titles.json":
        if (p.length !== 1) return false;
        return op.op === "del" || (op.op === "set" && isObj(op.value)) ? run(op) : false;
    }
    return false;
  }

  // ---------------------------------------------------------------- PDFs

  private sheet(id: string) {
    return (this.get("study/sheets.json").sheets as Obj[]).find((s) => s.id === id);
  }

  async blobInfo(ref: { kind: "sheet"; id: string }): ReturnType<SyncBackendApi["blobInfo"]> {
    const s = this.sheet(ref.id);
    if (!s) return { ok: false as const, code: "invalid" as const, message: "This study sheet no longer exists." };
    const content = typeof s.pdf === "string" ? this.pdfs.get(s.pdf) : undefined;
    return content === undefined ? { ok: true as const, exists: false } : { ok: true as const, exists: true, sha: sha256(content), size: content.length };
  }

  private setPdf(id: string, pdf: string, sha: string, size: number) {
    const data = this.get("study/sheets.json");
    const s = (data.sheets as Obj[]).find((x) => x.id === id);
    if (!s || (s.pdf === pdf && s.pdfSha === sha && s.pdfSize === size)) return;
    Object.assign(s, { pdf, pdfSha: sha, pdfSize: size });
    this.write("study/sheets.json", data);
  }

  async blobUpload(ref: { kind: "sheet"; id: string }, url: string): ReturnType<SyncBackendApi["blobUpload"]> {
    const s = this.sheet(ref.id);
    const content = s && typeof s.pdf === "string" ? this.pdfs.get(s.pdf) : undefined;
    const m = url.match(/^https:\/\/fake\.storage\/upload\/(.+)$/);
    if (!s || content === undefined || !m) return { ok: false as const, code: "invalid" as const, message: "no pdf" };
    this.server.blobs.set(m[1], new TextEncoder().encode(content));
    this.server.metrics.bytesUp += content.length;
    this.setPdf(ref.id, s.pdf as string, sha256(content), content.length);
    return { ok: true as const, sha: sha256(content), size: content.length };
  }

  async blobDownload(ref: { kind: "sheet"; id: string }, url: string, sha: string): ReturnType<SyncBackendApi["blobDownload"]> {
    const m = url.match(/^https:\/\/fake\.storage\/download\/(.+)$/);
    const blob = m && this.server.blobs.get(m[1]);
    const s = this.sheet(ref.id);
    if (!blob || !s) return { ok: false as const, code: "internal" as const, message: "Couldn't download the study sheet." };
    const content = new TextDecoder().decode(blob);
    if (sha256(content) !== sha) return { ok: false as const, code: "invalid" as const, message: "damaged" };
    this.server.metrics.bytesDown += blob.length;
    const path = `/Uni/Study sheets/${String(s.title)}.pdf`;
    this.pdfs.set(path, content);
    this.setPdf(ref.id, path, sha, content.length);
    return { ok: true as const, path };
  }

  // ---------------------------------------------------------------- Nutzeraktionen (wie backend.js / study.js)

  private edit(file: SyncFile, fn: (d: Obj) => void) {
    const d = this.get(file);
    fn(d);
    this.write(file, d);
  }

  toggleDone(id: string, now = Date.now()) {
    this.edit("deadlines-done.json", (d) => {
      const done = o(d.done);
      if (id in done) delete done[id];
      else done[id] = now;
      d.done = done;
    });
  }
  saveEvent(ev: Obj, raw = false) {
    const clean = raw ? ev : cleanEvent(ev);
    if (!clean) return;
    this.edit("custom-events.json", (d) => {
      const list = (d.events as Obj[]).filter((e) => e.id !== clean.id);
      d.events = [...list, clean];
    });
  }
  deleteEvent(id: string) {
    this.edit("custom-events.json", (d) => (d.events = (d.events as Obj[]).filter((e) => e.id !== id)));
  }
  setHidden(key: string, on: boolean) {
    this.edit("custom-events.json", (d) => {
      const s = new Set(d.hidden as string[]);
      if (on) s.add(key);
      else s.delete(key);
      d.hidden = [...s];
    });
  }
  setSlot(mod: string, key: string, on: boolean) {
    this.edit("config.json", (d) => {
      const sc = o(d.slotChoices);
      const s = new Set((sc[mod] as string[]) ?? []);
      if (on) s.add(key);
      else s.delete(key);
      if (s.size) sc[mod] = [...s];
      else delete sc[mod];
      d.slotChoices = sc;
    });
  }
  rename(mod: string, name: string) {
    this.edit("config.json", (d) => {
      const m = o(d.modules);
      const e = { ...o(m[mod]) };
      const clean = name.replace(/\s+/g, " ").trim().slice(0, 40);
      if (clean) e.name = clean;
      else delete e.name;
      m[mod] = e;
      d.modules = m;
    });
  }
  color(mod: string, color: string | null) {
    this.edit("config.json", (d) => {
      const m = o(d.modules);
      const e = { ...o(m[mod]) };
      if (color && COLORS.includes(color)) e.color = color;
      else delete e.color;
      m[mod] = e;
      d.modules = m;
    });
  }
  addCalendar(id: string, url: string, name: string) {
    this.edit("config.json", (d) => (d.calendars = [...((d.calendars as Obj[]) ?? []).filter((c) => c.id !== id), { id, url, name }]));
  }
  removeCalendar(id: string) {
    this.edit("config.json", (d) => (d.calendars = ((d.calendars as Obj[]) ?? []).filter((c) => c.id !== id)));
  }
  setCourses(courses: Obj[]) {
    this.edit("config.json", (d) => (d.courses = courses));
  }
  markSeen(ids: string[], now = Date.now()) {
    this.edit("seen.json", (d) => {
      const s = o(d.seen);
      for (const id of ids) s[id] = now;
      d.seen = s;
    });
  }
  review(cardId: string, knew: boolean, day = localDay()) {
    this.edit("study/cards.json", (d) => {
      const cur = o(d[cardId]);
      const box = knew ? Math.min(5, Math.max(1, Number(cur.box ?? 0)) + 1) : 1;
      d[cardId] = { ...cur, box, due: day, reviews: Number(cur.reviews ?? 0) + 1 };
      if (!cur.box) this.edit("study/log.json", (l) => (l.newDays = { ...o(l.newDays), [day]: Number(o(l.newDays)[day] ?? 0) + 1 }));
    });
    this.edit("study/log.json", (l) => (l.days = { ...o(l.days), [day]: Number(o(l.days)[day] ?? 0) + 1 }));
  }
  saveAnalysis(sha: string, a: Obj) {
    this.edit("study/analyses.json", (d) => (d[sha] = a));
  }
  deleteAnalysis(sha: string) {
    this.edit("study/analyses.json", (d) => delete d[sha]);
  }
  saveSheet(sheet: Obj, pdfContent?: string) {
    const s = { ...sheet };
    if (pdfContent !== undefined) {
      s.pdf = `/Uni/Study sheets/${String(s.title)}.pdf`;
      this.pdfs.set(s.pdf as string, pdfContent);
    }
    this.edit("study/sheets.json", (d) => (d.sheets = [s, ...(d.sheets as Obj[]).filter((x) => x.id !== s.id)]));
  }
  retitleSheet(id: string, title: string) {
    this.edit("study/sheets.json", (d) => (d.sheets = (d.sheets as Obj[]).map((x) => (x.id === id ? { ...x, title } : x))));
  }
  deleteSheet(id: string) {
    this.edit("study/sheets.json", (d) => (d.sheets = (d.sheets as Obj[]).filter((x) => x.id !== id)));
  }
  glossaryAdd(mod: string, e: Obj) {
    this.edit("study/glossary.json", (d) => {
      const g = o(d[mod]);
      d[mod] = { custom: [...((g.custom as Obj[]) ?? []).filter((x) => x.id !== e.id), e], edits: o(g.edits) };
    });
  }
  glossaryRemove(mod: string, id: string) {
    this.edit("study/glossary.json", (d) => {
      const g = o(d[mod]);
      const custom = ((g.custom as Obj[]) ?? []).filter((x) => x.id !== id);
      if (custom.length || Object.keys(o(g.edits)).length) d[mod] = { custom, edits: o(g.edits) };
      else delete d[mod];
    });
  }
  glossaryEdit(mod: string, key: string, edit: Obj | null) {
    this.edit("study/glossary.json", (d) => {
      const g = o(d[mod]);
      const edits = { ...o(g.edits) };
      if (edit) edits[key] = edit;
      else delete edits[key];
      const custom = (g.custom as Obj[]) ?? [];
      if (custom.length || Object.keys(edits).length) d[mod] = { custom, edits };
      else delete d[mod];
    });
  }
  weekTitle(mod: string, v: Obj) {
    this.edit("study/week-titles.json", (d) => (d[mod] = v));
  }
}

/** Inhalt einer Backend-Datei (Fehler → Ausnahme). */
export async function fileData(b: SyncBackendApi | null, file: SyncFile): Promise<Record<string, unknown>> {
  const r = await b!.read(file);
  if (!r.ok) throw new Error(r.message);
  return r.data as Record<string, unknown>;
}

// ------------------------------------------------------------------ localStorage

export class MemStorage implements StorageLike {
  map = new Map<string, string>();
  get length() {
    return this.map.size;
  }
  key(i: number) {
    return [...this.map.keys()][i] ?? null;
  }
  getItem(k: string) {
    return this.map.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.map.set(k, String(v));
  }
  removeItem(k: string) {
    this.map.delete(k);
  }
}

// ------------------------------------------------------------------ Gerät

export class Device {
  name: string;
  server: FakeServer;
  net: Net = { offline: false, failBefore: 0, failAfter: 0 };
  clockOffset = 0;
  backend: SyncBackendApi | null;
  storage = new MemStorage();
  store = memoryMeta();
  engine!: SyncEngine;
  events: { type: string; detail: unknown }[] = [];
  prefetch: boolean;

  constructor(server: FakeServer, name: string, opts: { backend?: SyncBackendApi | null; prefetch?: boolean } = {}) {
    this.name = name;
    this.server = server;
    this.backend = opts.backend === undefined ? new FakeBackend(server) : opts.backend;
    this.prefetch = Boolean(opts.prefetch);
  }

  get fake(): FakeBackend {
    return this.backend as FakeBackend;
  }

  /** Engine (neu) starten: gleicher Speicher, gleiche Dateien, wie ein Neustart der App. */
  async start(userId = "user-1") {
    this.engine = new SyncEngine({
      store: this.store,
      remote: fakeRemote(this.server, this.net),
      backend: this.backend,
      storage: this.storage,
      device: { name: this.name, platform: "mac", version: "test" },
      now: () => Date.now() + this.clockOffset,
      emit: (type, detail) => this.events.push({ type, detail }),
      prefetchSheets: this.prefetch,
    });
    await this.engine.open();
    await this.engine.setUser({ id: userId });
    return this;
  }

  cycle() {
    return this.engine.cycle();
  }
}

// ------------------------------------------------------------------ Vergleich und Ruhe

/** Stand eines Geräts in vergleichbarer Form (Reihenfolgen egal, gesäuberte Werte, Lernstatistik je Gerät). */
export async function semantic(d: Device): Promise<string> {
  const out: Obj = {};
  if (d.backend) {
    const get = async (f: SyncFile) => {
      const r = await d.backend!.read(f);
      if (!r.ok) throw new Error(r.message);
      return o(r.data);
    };
    const sortBy = (list: unknown, k = "id") => [...((list as Obj[]) ?? [])].sort((a, b) => String(a[k]).localeCompare(String(b[k])));
    out.done = o((await get("deadlines-done.json")).done);
    const ev = await get("custom-events.json");
    out.events = sortBy((ev.events as Obj[]).map((e) => cleanEvent(e)));
    out.hidden = [...((ev.hidden as string[]) ?? [])].sort();
    out.seen = o((await get("seen.json")).seen);
    const cfg = await get("config.json");
    out.slots = Object.fromEntries(Object.entries(o(cfg.slotChoices)).map(([k, v]) => [k, [...(v as string[])].sort()]));
    out.modules = Object.fromEntries(Object.entries(o(cfg.modules)).filter(([, m]) => Object.keys(o(m)).length)); // leere Einträge = nichts
    out.calendars = sortBy(cfg.calendars);
    out.cards = await get("study/cards.json");
    const log = await get("study/log.json");
    const since = localDay(Date.now() - 400 * 86_400_000);
    const recent = (m: unknown) => Object.fromEntries(Object.entries(o(m)).filter(([day]) => day >= since));
    const counts: Obj = { [d.engine.device]: { days: recent(log.days), newDays: recent(log.newDays) } };
    for (const [dev, s] of Object.entries(o(log.remote))) counts[dev] = { days: recent(o(s).days), newDays: recent(o(s).newDays) };
    for (const [dev, c] of Object.entries(counts)) if (!Object.keys(o(o(c).days)).length && !Object.keys(o(o(c).newDays)).length) delete counts[dev];
    out.log = counts;
    out.analyses = await get("study/analyses.json");
    // pdf/pdfSha/pdfSize sind gerätebezogen (lokaler Pfad; Hash setzt das Backend erst nach Upload/Download)
    out.sheets = sortBy(((await get("study/sheets.json")).sheets as Obj[]).map(({ pdf: _p, pdfSha: _s, pdfSize: _z, ...s }) => s)); // eslint-disable-line @typescript-eslint/no-unused-vars
    out.glossary = Object.fromEntries(
      Object.entries(await get("study/glossary.json")).map(([m, g]) => [m, { custom: sortBy(o(g).custom), edits: o(g).edits ?? {} }]),
    );
    out.weekTitles = await get("study/week-titles.json");
  }
  out.prefs = Object.fromEntries(splitPrefs(d.storage));
  return canonical(out);
}

/** Alle online, abgleichen bis sich nichts mehr bewegt. Gibt die Zahl der Runden zurück. */
export async function settle(devices: Device[], maxRounds = 15): Promise<number> {
  const server = devices[0].server;
  for (const d of devices) {
    Object.assign(d.net, { offline: false, failBefore: 0, failAfter: 0 });
    d.clockOffset = Math.min(d.clockOffset, 0); // Uhr vorgestellt: wird gestellt, sonst kann nichts raus (nachgehend ist erlaubt)
  }
  let quiet = 0;
  const fails = new Map<Device, number>();
  for (let round = 1; round <= maxRounds; round++) {
    const up = server.metrics.recordsUp;
    let failed = false;
    for (const d of devices) {
      // einmal scheitern ist erlaubt (z. B. Stempel von vorgestellter Uhr → clock_skew → nächste Runde stempelt neu)
      if (await d.cycle()) fails.set(d, 0);
      else {
        failed = true;
        fails.set(d, (fails.get(d) ?? 0) + 1);
        if (fails.get(d)! > 2) throw new Error(`${d.name}: ${d.engine.status.error}`);
      }
    }
    const busy = failed || server.metrics.recordsUp !== up || devices.some((d) => d.engine.status.pending > 0);
    quiet = busy ? 0 : quiet + 1;
    if (quiet >= 2) return round;
  }
  throw new Error("did not settle");
}

// ------------------------------------------------------------------ Ausgedachte, realistisch geformte Daten

const WORDS = "process market demand supply cost revenue model class object method pattern factory observer matrix vector limit sequence proof lemma theorem graph tree query index join transaction".split(" ");
const sentence = (r: ReturnType<typeof rng>, n: number) => Array.from({ length: n }, () => r.pick(WORDS)).join(" ");

export function makeAnalysis(r: ReturnType<typeof rng>) {
  return {
    name: `Lecture ${r.int(12) + 1}.pdf`,
    at: 1795000000000 + r.int(1e9),
    model: "sonnet",
    pages: 20 + r.int(30),
    partial: null,
    math: false,
    kind: "summary",
    summary: sentence(r, 60),
    keyPoints: Array.from({ length: 8 }, () => ({ text: sentence(r, 18), page: r.int(30) + 1 })),
    topics: Array.from({ length: 5 }, () => sentence(r, 2)),
    terms: Array.from({ length: 10 }, () => ({ term: sentence(r, 2), definition: sentence(r, 14), page: r.int(30) + 1 })),
    formulas: [],
    cards: Array.from({ length: 12 }, () => ({ q: `${sentence(r, 8)}?`, a: sentence(r, 16), type: "definition" })),
  };
}

export function makeSheet(r: ReturnType<typeof rng>, id: string, title: string) {
  return {
    id,
    moduleId: "mod-crs-1001",
    moduleName: "BWL",
    createdAt: 1795000000000 + r.int(1e9),
    focus: null,
    context: sentence(r, 15),
    math: false,
    subject: "business",
    weeks: ["w2", "w3"],
    kind: "study",
    include: { summary: true, beginner: false, analogies: true, examples: true, tables: true, terms: true },
    length: "study",
    tone: "focused",
    pages: 6,
    files: [`Week 2/Slides ${r.int(9)}.pdf`],
    language: "de",
    title,
    intro: sentence(r, 50),
    thread: Array.from({ length: 6 }, () => ({ topic: sentence(r, 2), where: "VL 3 S. 4", link: sentence(r, 10) })),
    parts: Array.from({ length: 6 }, () => ({ heading: sentence(r, 3), points: Array.from({ length: 6 }, () => sentence(r, 20)) })),
    bigPicture: Array.from({ length: 4 }, () => sentence(r, 12)),
    labels: ["VL 3", "Ü 2"],
    accent: null,
  };
}

export function makeEvent(id: string, title: string) {
  return {
    id,
    title,
    moduleId: "mod-crs-1002",
    color: null,
    kind: "termin",
    date: "2026-12-03",
    start: "10:00",
    end: "11:30",
    location: "Room 1.21",
    notes: "",
    repeat: "weekly",
    weekdays: [3],
    until: null,
    skipHolidays: true,
    exceptions: [],
  };
}

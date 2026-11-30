// Abgleich zwischen Geräten (docs/sync.md „Abgleich“): Scan → Outbox → Push, Pull → Anwenden, erste Übernahme,
// Neuabgleich. SyncEngine macht die Arbeit (ohne Zeitgeber, gut testbar), Runner entscheidet, wann (Zeitgeber,
// Sichtbarkeit, Realtime, Wiederholen mit wachsender Pause).

import type { Fail, Ok, SyncBackendApi, SyncFile } from "../desktop";
import { cleanupSheets, fetchSheet, pdfShaOf, prefetchSheets, sheetBlobs, uploadSheets, type BlobCache, type BlobCtx } from "./blobs";
import { TOMB, clone, hashOf, isObj } from "./canon";
import { FILES, SOURCE_OF, applyOps, isCollection, opsFor, owned, rid, splitFile, splitRid, type Collection, type Source } from "./collections";
import { Clock, newDeviceId, parseHlc, zeroHlc } from "./hlc";
import { Meta, type MetaStore, type OutEntry } from "./meta";
import { applyPrefs, splitPrefs, type StorageLike } from "./prefs";
import { SyncError, toSyncError, type Platform, type PulledRecord, type Remote, type RemoteDevice, type WireRecord } from "./remote";

export type EngineState = "off" | "idle" | "syncing" | "offline" | "error";

export interface EngineStatus {
  signedIn: boolean;
  userId?: string;
  email?: string;
  state: EngineState;
  error?: string;
  lastSyncAt?: number;
  pending: number;
  plan: "free" | "plus";
  devices: (RemoteDevice & { current: boolean })[];
}

export interface EngineOptions {
  store: MetaStore;
  remote: Remote;
  backend: SyncBackendApi | null; // null = nur Einstellungen (Browser ohne App, Demo)
  storage: StorageLike | null;
  device: { name: string; platform: Platform; version: string };
  now?: () => number;
  emit?: (type: "studi:synced" | "studi:prefs", detail: unknown) => void;
  prefetchSheets?: boolean; // iPad: neueste Lernzettel-PDFs vorab laden
  deviceIdStore?: { get(): Promise<string | null>; set(id: string): Promise<void> }; // zusätzliche Kopie der Geräte-Id
}

export interface ResumeOffer {
  deviceName: string;
  at: number;
  screen: unknown;
}

type ScanReason = "tick" | "kick" | "hide" | "full";
type Item = { id: string; c: Collection; k: string; v: unknown; hlc: string };

const PUSH_RECORDS = 500;
const PUSH_BYTES = 1_000_000; // größere Pakete teilen (Auswertungen sind je ~7 KB)
const PULL_LIMIT = 1000;
const MAX_VALUE = 256 * 1024;
const LOG_DAYS = 400;
const SKEW_MS = 9 * 60_000; // Server lehnt ab 10 min Vorlauf ab
const HELLO_EVERY = 10 * 60_000; // Geräteliste und Plan höchstens so alt
const NO_TOMBSTONE = new Set<Collection>(["studylog", "resume"]); // Zähler wachsen nur; „Weiter, wo du warst“ löscht man nicht

export const TEXT = {
  offline: "You're offline. Changes are saved and will sync when you're back online.",
  auth: "Your session has ended. Sign in again to keep syncing.",
  clock: "Check the date and time on this device. Sync is paused until they're correct.",
  quota: "Your sync space is full. Delete old study sheets, then try again.",
  missing: "Sync isn't available right now. Try again later.",
  server: "Sync isn't working right now. Ordo will try again shortly.",
  local: "Ordo couldn't read or save its data on this device. Restart Ordo, then try again.",
};

const utf8 = (s: string) => new TextEncoder().encode(s).length;
const pad = (n: number) => String(n).padStart(2, "0");

export class SyncEngine {
  meta: Meta;
  device = "";
  user: { id: string; email?: string } | null = null;
  status: EngineStatus = { signedIn: false, state: "off", pending: 0, plan: "free", devices: [] };
  /** Wird gerufen, wenn der Server die Anmeldung ablehnt (abgelaufen, Konto gelöscht). */
  onAuthLost: (() => void) | null = null;

  private opts: EngineOptions;
  private remote: Remote;
  private backend: SyncBackendApi | null;
  private storage: StorageLike | null;
  private now: () => number;
  private clock = new Clock("000000000000");
  private stamps: Partial<Record<SyncFile, string>> = {};
  private blobCache: BlobCache = new Map();
  private lock: Promise<unknown> = Promise.resolve();
  private listeners = new Set<() => void>();
  private helloDone = false;
  private helloAt = 0;
  private skewed = false;
  private initial = false;
  private resumeLocal: { device: string; deviceName: string; at: number; screen: unknown } | null = null;
  private offer: ResumeOffer | null = null;
  private changed = new Set<Collection>();
  private prefKeys = new Set<string>();

  constructor(opts: EngineOptions) {
    this.opts = opts;
    this.remote = opts.remote;
    this.backend = opts.backend;
    this.storage = opts.storage;
    this.now = opts.now ?? Date.now;
    this.meta = new Meta(opts.store);
  }

  // ---------------------------------------------------------------- Zustand

  subscribe(l: () => void) {
    this.listeners.add(l);
    return () => this.listeners.delete(l);
  }

  private patch(p: Partial<EngineStatus>) {
    const next: EngineStatus = { ...this.status, ...p, pending: this.meta.outbox.size };
    const offer = this.offer;
    this.updateOffer();
    const same = offer === this.offer && (Object.keys(next) as (keyof EngineStatus)[]).every((k) => next[k] === this.status[k]);
    if (same && Object.keys(next).length === Object.keys(this.status).length) return; // nichts Neues: kein Neuzeichnen alle 15 s
    this.status = next;
    for (const l of this.listeners) l();
  }

  async open() {
    await this.meta.load();
    const valid = (s: unknown): s is string => typeof s === "string" && /^[a-z0-9]{12}$/.test(s);
    let id = this.meta.get<string>("device");
    if (!valid(id)) id = (await this.opts.deviceIdStore?.get().catch(() => null)) ?? undefined;
    if (!valid(id)) id = newDeviceId();
    this.device = id;
    this.meta.set("device", id);
    void this.opts.deviceIdStore?.set(id).catch(() => undefined);
    this.clock = new Clock(id, this.meta.get<string>("hlc"));
    await this.meta.flush();
    this.patch({});
  }

  /** Angemeldeter Nutzer (null = abgemeldet). Anderer Nutzer als zuletzt → Metadaten neu, erste Übernahme. */
  setUser(user: { id: string; email?: string } | null) {
    return this.locked(async () => {
      this.user = user;
      this.helloDone = false;
      this.skewed = false;
      if (user && this.meta.get("user") !== user.id) {
        this.meta.reset(["device", "hlc"]);
        this.meta.set("user", user.id);
        this.stamps = {};
        await this.meta.flush();
      }
      this.patch(
        user
          ? { signedIn: true, userId: user.id, email: user.email, state: "idle", error: undefined }
          : { signedIn: false, userId: undefined, email: undefined, state: "off", error: undefined, devices: [], plan: "free" },
      );
    });
  }

  /** Nach dem Löschen des Kontos: alles über den Server vergessen (lokale Daten bleiben). */
  wipe() {
    return this.locked(async () => {
      this.meta.reset(["device", "hlc"]);
      this.stamps = {};
      await this.meta.flush();
    });
  }

  private ready() {
    return this.meta.get("ready") === true;
  }

  private locked<T>(fn: () => Promise<T>): Promise<T> {
    const run = this.lock.then(fn, fn);
    this.lock = run.catch(() => undefined);
    return run;
  }

  /** Eine Runde unter der Sperre; Fehler landen im Status. true = geklappt. */
  private guarded(fn: () => Promise<void>, contact: boolean): Promise<boolean> {
    return this.locked(async () => {
      if (!this.user) return false;
      if (contact) this.patch({ state: "syncing" });
      let ok = true;
      try {
        await fn();
        if (contact)
          this.patch(
            this.skewed
              ? { state: "error", error: TEXT.clock }
              : { state: "idle", error: undefined, lastSyncAt: this.now() },
          );
      } catch (e) {
        ok = false;
        this.fail(e);
      }
      this.meta.set("hlc", this.clock.last);
      await this.meta.flush().catch(() => undefined);
      this.emitChanges();
      this.patch({});
      return ok;
    });
  }

  private fail(e: unknown) {
    const err = toSyncError(e);
    if (!(e instanceof SyncError)) console.error("[sync]", e);
    switch (err.code) {
      case "offline":
        return this.patch({ state: "offline", error: TEXT.offline });
      case "auth":
        this.patch({ state: "off", error: TEXT.auth });
        this.onAuthLost?.();
        return;
      case "clock_skew":
        this.skewed = true;
        return this.patch({ state: "error", error: TEXT.clock });
      case "quota":
        return this.patch({ state: "error", error: TEXT.quota });
      case "missing":
        return this.patch({ state: "error", error: TEXT.missing });
      case "local":
        return this.patch({ state: "error", error: TEXT.local });
      default:
        return this.patch({ state: "error", error: TEXT.server });
    }
  }

  private emitChanges() {
    if (this.changed.size) this.opts.emit?.("studi:synced", { collections: [...this.changed] });
    if (this.prefKeys.size) this.opts.emit?.("studi:prefs", { keys: [...this.prefKeys] });
    const sheets = this.changed.has("sheet");
    this.changed.clear();
    this.prefKeys.clear();
    if (sheets && this.opts.prefetchSheets && this.backend) void prefetchSheets(this.blobCtx()).catch(() => undefined);
  }

  // ---------------------------------------------------------------- Öffentliche Schritte

  /** Alles: Anmelden beim Server, (erste Übernahme oder Scan + Pull), Push. fresh = Geräteliste/Plan neu holen. */
  cycle(fresh = false) {
    return this.guarded(async () => {
      await this.hello(fresh);
      if (!this.ready()) await this.takeover();
      else {
        await this.scanInner("tick");
        await this.pullAll();
      }
      await this.pushOut();
    }, true);
  }

  /** Nur lokal nach Änderungen suchen (billig, alle 15 s). */
  scan(reason: Exclude<ScanReason, "full"> = "kick") {
    return this.guarded(() => this.scanInner(reason), false);
  }

  push() {
    return this.guarded(async () => {
      await this.hello();
      if (!this.ready()) await this.takeover();
      await this.pushOut();
    }, true);
  }

  listen(onChanged: (device: string | null) => void, onLive: (live: boolean) => void): () => void {
    if (!this.user) return () => undefined;
    return this.remote.listen(this.user.id, onChanged, onLive);
  }

  async forgetDevice(id: string) {
    if (!this.user) return;
    try {
      await this.remote.forgetDevice(id);
      this.patch({ devices: this.status.devices.filter((d) => d.id !== id) });
    } catch (e) {
      this.fail(e);
    }
  }

  fetchSheet(id: string): Promise<Ok<{ path: string }> | Fail> {
    if (!this.backend) return Promise.resolve({ ok: false, code: "unsupported", message: "Study sheets open in the Ordo app." });
    return fetchSheet(this.blobCtx(), id);
  }

  remoteCourses(): Record<string, { selected: boolean; videos: boolean; title: string }> {
    const all = this.meta.get<Record<string, Record<string, unknown>>>("courses") ?? {};
    return Object.fromEntries(
      Object.entries(all).map(([id, c]) => [id, { selected: Boolean(c.selected), videos: Boolean(c.videos), title: String(c.title ?? "") }]),
    );
  }

  /** Aktueller Bildschirm für „Weiter, wo du warst“. Geht erst beim Verstecken/Verlassen der App raus (spart Anfragen). */
  setResume(screen: unknown) {
    this.resumeLocal = { device: this.device, deviceName: this.opts.device.name, at: this.now(), screen: screen ?? null };
    this.patch({});
  }

  resumeOffer(): ResumeOffer | null {
    return this.offer;
  }

  private updateOffer() {
    const r = this.meta.get<{ device?: string; deviceName?: string; at?: number; screen?: unknown }>("resume");
    const show = r && r.device !== this.device && r.screen != null && !(this.resumeLocal && this.resumeLocal.at > (r.at ?? 0));
    if (!show) this.offer = null;
    else if (!this.offer || this.offer.at !== r.at || this.offer.deviceName !== r.deviceName)
      this.offer = { deviceName: String(r.deviceName ?? "another device"), at: Number(r.at ?? 0), screen: r.screen };
  }

  // ---------------------------------------------------------------- Server

  private async hello(fresh = false) {
    if (this.helloDone && !this.skewed && !fresh && this.now() - this.helloAt < HELLO_EVERY) return;
    const r = await this.remote.hello({ device: this.device, ...this.opts.device });
    this.helloDone = true;
    this.helloAt = this.now();
    const ahead = this.now() - r.serverTime > SKEW_MS;
    if (this.skewed && !ahead) {
      // Uhr ist wieder richtig: Uhr zurücksetzen und wartende Änderungen neu stempeln
      this.clock.reset(this.now(), this.meta.get<string>("rmax") ?? null);
      for (const [id, e] of this.meta.outbox) {
        if (parseHlc(e.hlc)?.ms) this.meta.setOut(id, { ...e, hlc: this.clock.next(this.now()) });
      }
    }
    this.skewed = ahead;
    this.patch({ plan: r.plan, devices: r.devices.map((d) => ({ ...d, current: d.id === this.device })) });
  }

  // ---------------------------------------------------------------- Scan

  private logSince() {
    const d = new Date(this.now() - LOG_DAYS * 86_400_000);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  private available(src: Source) {
    return src === "prefs" ? Boolean(this.storage) : src === "resume" ? true : Boolean(this.backend);
  }

  private async readFile(file: SyncFile) {
    const r = await this.backend!.read(file);
    if (!r.ok) throw new SyncError("local", r.message);
    return { data: r.data, stamp: r.stamp };
  }

  private async split(file: SyncFile, data: unknown) {
    const blobs = file === "study/sheets.json" ? await sheetBlobs(this.backend!, data, this.blobCache) : new Map();
    return splitFile(file, data, { device: this.device, since: this.logSince(), blobs });
  }

  private resumeSplit() {
    return new Map<string, unknown>(this.resumeLocal ? [[rid("resume", "last"), this.resumeLocal]] : []);
  }

  private async localSplit(src: Source): Promise<Map<string, unknown>> {
    if (src === "prefs") return this.storage ? splitPrefs(this.storage) : new Map();
    if (src === "resume") return this.resumeSplit();
    return this.split(src, (await this.readFile(src)).data);
  }

  private async scanInner(reason: ScanReason) {
    if (!this.user || (!this.ready() && !this.initial)) return;
    if (this.backend) {
      const stamps = await this.backend.stamps();
      for (const file of FILES) {
        if (reason !== "full" && this.stamps[file] !== undefined && this.stamps[file] === (stamps[file] ?? "")) continue;
        const { data, stamp } = await this.readFile(file);
        this.stamps[file] = stamp;
        this.diffSource(file, await this.split(file, data));
      }
    }
    if (this.storage) this.diffSource("prefs", splitPrefs(this.storage));
    if (reason === "hide" || reason === "full") this.diffSource("resume", this.resumeSplit());
  }

  /** Lokalen Stand einer Quelle mit dem bekannten Server-Stand vergleichen; Unterschiede in die Outbox. */
  private diffSource(src: Source, split: Map<string, unknown>) {
    for (const [id, v] of split) {
      const { c, k } = splitRid(id);
      if (owned(c, k, this.device)) this.diffOne(id, c, k, v);
    }
    const gone = (id: string) => {
      if (split.has(id)) return;
      const { c, k } = splitRid(id);
      if (SOURCE_OF[c] === src && !NO_TOMBSTONE.has(c) && owned(c, k, this.device)) this.diffOne(id, c, k, null);
    };
    for (const id of this.meta.records.keys()) gone(id);
    for (const id of [...this.meta.outbox.keys()]) if (!this.meta.records.has(id)) gone(id); // neu und schon wieder weg
  }

  private diffOne(id: string, c: Collection, k: string, v: unknown) {
    const h = hashOf(v);
    const m = this.meta.records.get(id);
    const o = this.meta.outbox.get(id);
    if ((m?.h ?? TOMB) === h) {
      if (o) this.meta.setOut(id, null); // zurückgeändert, bevor es raus war
      return;
    }
    if (o?.h === h) return;
    if (this.meta.get<Record<string, string>>("skipped")?.[id] === h) return; // zu groß für den Server, schon gemeldet
    const hlc = this.initial && !m ? zeroHlc(this.device) : this.clock.next(this.now());
    this.meta.setOut(id, { c, k, v, h, hlc });
  }

  // ---------------------------------------------------------------- Pull

  /** Erste Übernahme: alles holen (Server gewinnt, seen max, card mehr reviews), dann lokal Unbekanntes mit HLC 0 senden. */
  private async takeover() {
    this.initial = true;
    try {
      await this.pullAll();
      await this.scanInner("full");
      this.meta.set("ready", true);
    } finally {
      this.initial = false;
    }
  }

  private async pullAll() {
    let since = this.meta.get<number>("cursor") ?? 0;
    // Neuabgleich: alle Datensätze, die noch kommen. Auch bei Cursor 0 mit bekannten Datensätzen (z. B. nur gesendet,
    // nie etwas geholt): der Server meldet dann kein reset, aufgeräumte Grabsteine fehlen trotzdem.
    let seen: Set<string> | null = since === 0 && this.meta.records.size > 0 ? new Set() : null;
    for (;;) {
      // Eigene Zeilen kennt das Gerät schon (spart das Echo jedes Pushs). Alles holen, wenn das nicht sicher ist:
      // Neuabgleich/erste Übernahme (Cursor 0, seen) oder ein Push ohne Antwort (vielleicht gespeichert, vielleicht nicht).
      const echo = Boolean(seen) || since === 0 || this.meta.get<boolean>("uncertain") === true;
      const res = await this.remote.pull(since, PULL_LIMIT, echo ? undefined : this.device);
      if (res.reset) {
        if (seen) throw new SyncError("server", "reset loop");
        seen = new Set();
        since = 0;
        continue;
      }
      if (seen) for (const r of res.records) seen.add(rid(r.collection as Collection, r.key));
      await this.applyRemote(res.records);
      since = res.records.length ? Math.max(res.next, ...res.records.map((r) => r.seq)) : Math.max(since, res.next);
      this.meta.set("cursor", since);
      this.meta.set("hlc", this.clock.last);
      await this.meta.flush();
      if (!res.more) {
        this.meta.set("uncertain", null); // alles nach dem Cursor gesehen, auch Zeilen eines Pushs ohne Antwort
        break;
      }
    }
    if (seen) await this.dropMissing(seen);
  }

  /** Server-Datensätze einordnen: bekannt → weg; wartende neuere lokale Änderung → bleibt; sonst anwenden. */
  private async applyRemote(records: PulledRecord[]) {
    const items: Item[] = [];
    const locals = new Map<Source, Map<string, unknown>>();
    const local = async (c: Collection, id: string) => {
      const src = SOURCE_OF[c];
      if (!locals.has(src)) locals.set(src, await this.localSplit(src));
      return locals.get(src)!.get(id);
    };
    let rmax = this.meta.get<string>("rmax") ?? "";
    for (const r of records) {
      if (!isCollection(r.collection) || typeof r.hlc !== "string") continue; // Art einer neueren App: überspringen
      const c = r.collection;
      const k = r.key;
      const id = rid(c, k);
      const v = r.value ?? null;
      this.clock.observe(r.hlc);
      if (r.hlc > rmax) rmax = r.hlc;
      if (c === "course") this.rememberCourse(k, v);
      const src = SOURCE_OF[c];
      if (!this.available(src)) continue;
      const m = this.meta.records.get(id);
      const o = this.meta.outbox.get(id);
      if (m && m.hlc >= r.hlc) {
        // kennen wir schon (auch das eigene Echo). Ist der Server-Stand älter als unserer, hat er unseren verloren
        // (Grabstein aufgeräumt, danach kam eine alte Änderung an): unseren Stand neu stempeln, sonst bleiben Geräte verschieden.
        if (m.hlc > r.hlc && !o && c !== "course" && c !== "resume" && owned(c, k, this.device)) {
          const lv = (await local(c, id)) ?? null;
          this.meta.setRec(id, { hlc: r.hlc, h: hashOf(v), sha: c === "sheet" ? pdfShaOf(v) : undefined }); // so steht es jetzt auf dem Server
          this.meta.setOut(id, { c, k, v: lv, h: hashOf(lv), hlc: this.clock.next(this.now()) });
        }
        continue;
      }
      const server = { hlc: r.hlc, h: hashOf(v), sha: c === "sheet" ? pdfShaOf(v) : undefined };
      if (o && o.hlc > r.hlc) {
        this.meta.setRec(id, server); // lokale Änderung ist neuer und geht gleich raus
        continue;
      }
      if (c === "seen" || c === "studylog" || (c === "card" && this.initial)) {
        const lv = await local(c, id);
        if (keepLocal(c, k, lv, v, this.device, this.initial)) {
          this.meta.setRec(id, server);
          this.meta.setOut(id, { c, k, v: lv, h: hashOf(lv), hlc: this.clock.next(this.now()) });
          continue;
        }
        if (c === "studylog" && owned(c, k, this.device)) {
          this.meta.setRec(id, { hlc: r.hlc, h: hashOf(lv ?? v) }); // eigene Zähler stehen nie unter remote
          if (o) this.meta.setOut(id, null);
          continue;
        }
      }
      if (o) this.meta.setOut(id, null);
      if (c === "course") {
        this.meta.setRec(id, { hlc: r.hlc, h: hashOf((await local(c, id)) ?? null) }); // nur senden, nie schreiben
        continue;
      }
      if (c === "resume") {
        this.meta.set("resume", v);
        this.meta.setRec(id, server);
        continue;
      }
      items.push({ id, c, k, v, hlc: r.hlc });
    }
    this.meta.set("rmax", rmax);
    await this.applyItems(items);
  }

  private rememberCourse(k: string, v: unknown) {
    const all = { ...(this.meta.get<Record<string, unknown>>("courses") ?? {}) };
    if (isObj(v)) all[k] = v;
    else delete all[k];
    this.meta.set("courses", all);
  }

  /** Neuabgleich: Was der Server nicht mehr kennt (Grabsteine aufgeräumt), lokal löschen. */
  private async dropMissing(seen: Set<string>) {
    const items: Item[] = [];
    for (const [id, m] of [...this.meta.records]) {
      if (seen.has(id) || this.meta.outbox.has(id)) continue;
      const { c, k } = splitRid(id);
      if (m.h === TOMB || c === "course" || c === "resume" || NO_TOMBSTONE.has(c) || !this.available(SOURCE_OF[c])) {
        if (m.h === TOMB || c === "course") this.meta.setRec(id, null);
        continue;
      }
      items.push({ id, c, k, v: null, hlc: m.hlc });
    }
    await this.applyItems(items, true);
  }

  /** Datensätze je Quelle mit einem patch schreiben, Datei neu lesen, Hash aus dem gespeicherten Wert (kein Echo). */
  private async applyItems(items: Item[], forget = false) {
    const bySource = new Map<Source, Item[]>();
    for (const it of items) {
      const src = SOURCE_OF[it.c];
      if (!bySource.has(src)) bySource.set(src, []);
      bySource.get(src)!.push(it);
    }
    for (const [src, list] of bySource) {
      let split: Map<string, unknown>;
      if (src === "resume") continue;
      if (src === "prefs") {
        for (const key of applyPrefs(this.storage!, list.map((it) => ({ k: it.k, v: it.v })))) this.prefKeys.add(key);
        split = splitPrefs(this.storage!);
      } else {
        const cur = await this.readFile(src);
        let work: unknown = clone(cur.data);
        const ops = [];
        for (const it of list) {
          const o = opsFor(it.c, it.k, it.v, work);
          work = applyOps(work, o);
          ops.push(...o);
        }
        let after = cur;
        if (ops.length) {
          const r = await this.backend!.patch(src, ops);
          if (!r.ok) throw new SyncError("local", r.message);
          after = await this.readFile(src);
        }
        this.stamps[src] = after.stamp;
        split = await this.split(src, after.data);
      }
      for (const it of list) {
        const stored = split.get(it.id) ?? null;
        this.meta.setRec(it.id, forget ? null : { hlc: it.hlc, h: hashOf(stored), sha: it.c === "sheet" ? pdfShaOf(stored) : undefined });
        this.changed.add(it.c);
      }
      this.diffSource(src, split); // lokale Änderungen in derselben Datei, die der Scan noch nicht gesehen hat
    }
  }

  // ---------------------------------------------------------------- Push

  private blobCtx(): BlobCtx {
    return { backend: this.backend!, remote: this.remote, meta: this.meta, userId: this.user?.id ?? null };
  }

  private async pushOut() {
    if (this.skewed) return;
    const entries = [...this.meta.outbox.entries()].filter(([, e]) => this.available(SOURCE_OF[e.c]));
    if (this.backend) {
      const sheets = entries.filter(([, e]) => e.c === "sheet" && pdfShaOf(e.v)).map(([, e]) => e.k);
      await uploadSheets(this.blobCtx(), sheets);
    }
    if (!entries.length) return;
    const freed = new Set<string>();
    let batch: [string, OutEntry][] = [];
    let bytes = 0;
    const flush = async () => {
      if (!batch.length) return;
      const sent = await this.send(batch);
      for (const [id, e] of sent) {
        if (this.meta.outbox.get(id)?.hlc === e.hlc) this.meta.setOut(id, null);
        const old = this.meta.records.get(id)?.sha;
        const sha = e.c === "sheet" ? pdfShaOf(e.v) : undefined;
        if (old && old !== sha) freed.add(old);
        this.meta.setRec(id, { hlc: e.hlc, h: e.h, sha });
        if (e.c === "resume") this.meta.set("resume", e.v);
      }
      this.meta.set("hlc", this.clock.last);
      await this.meta.flush();
      this.patch({});
      batch = [];
      bytes = 0;
    };
    for (const entry of entries) {
      const size = utf8(JSON.stringify(entry[1].v ?? null));
      if (size > MAX_VALUE) {
        this.skip(entry);
        continue;
      }
      if (batch.length >= PUSH_RECORDS || (batch.length && bytes + size > PUSH_BYTES)) await flush();
      batch.push(entry);
      bytes += size;
    }
    await flush();
    if (this.backend) await cleanupSheets(this.blobCtx(), freed);
  }

  /** Ein Paket senden. too_large → einzeln, Übeltäter überspringen. Gibt die erledigten Einträge zurück. */
  private async send(batch: [string, OutEntry][]): Promise<[string, OutEntry][]> {
    const wire: WireRecord[] = batch.map(([, e]) => ({ collection: e.c, key: e.k, value: e.v ?? null, hlc: e.hlc }));
    this.meta.set("uncertain", true); // bis die Antwort da ist: vielleicht gespeichert, vielleicht nicht
    try {
      const res = await this.remote.push(this.device, wire);
      // ignored > 0: Der Server hat für einen Schlüssel schon etwas Neueres, vielleicht von diesem Gerät selbst
      // (z. B. nach einer zurückgestellten Uhr). Dann holt der nächste Pull auch die eigenen Zeilen.
      this.meta.set("uncertain", res.ignored > 0 ? true : null);
      // Angenommene eigene Stempel hat der Server geprüft: zählen wie Gesehenes für einen späteren Uhr-Reset
      const top = wire.reduce((m, r) => (r.hlc > m ? r.hlc : m), this.meta.get<string>("rmax") ?? "");
      if (res.applied > 0 && top) this.meta.set("rmax", top);
      return batch;
    } catch (e) {
      this.meta.set("uncertain", true); // auch falls ein gleichzeitiger Pull die Marke inzwischen gelöscht hat
      const err = toSyncError(e);
      if (err.code === "clock_skew") {
        this.skewed = true;
        this.helloDone = false;
      }
      if (err.code !== "too_large") throw err;
      if (batch.length === 1) {
        this.skip(batch[0]);
        return [];
      }
      const done: [string, OutEntry][] = [];
      for (const one of batch) done.push(...(await this.send([one])));
      return done;
    }
  }

  private skip([id, e]: [string, OutEntry]) {
    console.warn(`[sync] ${e.c} ${e.k.slice(0, 40)} is too large to sync`);
    this.meta.set("skipped", { ...(this.meta.get<Record<string, string>>("skipped") ?? {}), [id]: e.h });
    this.meta.setOut(id, null);
  }
}

function keepLocal(c: Collection, k: string, local: unknown, remote: unknown, device: string, initial: boolean): boolean {
  if (local === undefined || local === null) return false;
  if (c === "seen") return typeof local === "number" && typeof remote === "number" && local > remote;
  if (c === "card") return initial && isObj(local) && isObj(remote) && Number(local.reviews ?? 0) > Number(remote.reviews ?? 0);
  if (c === "studylog") return owned(c, k, device) && hashOf(local) !== hashOf(remote);
  return false;
}

// ------------------------------------------------------------------ Wann abgleichen

export interface RunnerEnv {
  visible(): boolean;
  on(event: "visible" | "hidden" | "focus" | "blur" | "online" | "pagehide", fn: () => void): () => void;
  setTimeout(fn: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
  now(): number;
}

export function browserEnv(): RunnerEnv {
  return {
    visible: () => typeof document === "undefined" || document.visibilityState !== "hidden",
    on(event, fn) {
      if (event === "visible" || event === "hidden") {
        const h = () => {
          if ((document.visibilityState === "hidden") === (event === "hidden")) fn();
        };
        document.addEventListener("visibilitychange", h);
        return () => document.removeEventListener("visibilitychange", h);
      }
      window.addEventListener(event, fn);
      return () => window.removeEventListener(event, fn);
    },
    setTimeout: (fn, ms) => window.setTimeout(fn, ms),
    clearTimeout: (h) => window.clearTimeout(h as number),
    now: () => Date.now(),
  };
}

const TICK_MS = 15_000;
const PUSH_DELAY = 1_500;
const POLL_MS = 5 * 60_000;
const BACKOFF_MAX = 5 * 60_000;

/**
 * Scan alle 15 s und bei kick(), Push 1,5 s nach der letzten Änderung und sofort beim Verstecken, Pull beim Start,
 * bei Sichtbarkeit/Fokus/Netz und auf das Realtime-Signal anderer Geräte. Realtime nur, solange die App sichtbar ist;
 * ohne Signal alle 5 min abfragen. Fehler: neuer Versuch nach 2 s, 4 s … höchstens 5 min.
 */
export class Runner {
  private engine: SyncEngine;
  private env: RunnerEnv;
  private timers: Record<"tick" | "kick" | "push" | "cycle", unknown> = { tick: null, kick: null, push: null, cycle: null };
  private offs: (() => void)[] = [];
  private unlisten: (() => void) | null = null;
  private live = false;
  private failures = 0;
  private lastPull = 0;
  private started = false;

  constructor(engine: SyncEngine, env: RunnerEnv) {
    this.engine = engine;
    this.env = env;
  }

  start() {
    if (this.started) return;
    this.started = true;
    const { env } = this;
    this.offs = [
      env.on("visible", () => {
        this.connect();
        this.cycleSoon(0);
      }),
      env.on("hidden", () => {
        this.disconnect();
        void this.flush();
      }),
      env.on("pagehide", () => void this.flush()),
      env.on("blur", () => void this.flush()), // Mac: Fenster bleibt oft „sichtbar“ hinter anderen; beim Wechsel trotzdem senden
      env.on("focus", () => {
        if (!this.live || this.env.now() - this.lastPull > 60_000) this.cycleSoon(0); // mit Realtime kam Neues schon an
      }),
      env.on("online", () => this.cycleSoon(0)),
    ];
    this.tick();
    this.userChanged();
  }

  stop() {
    this.started = false;
    for (const off of this.offs) off();
    this.offs = [];
    for (const k of Object.keys(this.timers) as (keyof Runner["timers"])[]) this.clear(k);
    this.disconnect();
  }

  /** Nach An-/Abmelden: Realtime neu verbinden, gleich abgleichen. */
  userChanged() {
    this.disconnect();
    this.failures = 0;
    if (!this.engine.user) return;
    if (this.env.visible()) this.connect();
    this.cycleSoon(0);
  }

  kick() {
    this.later("kick", 250, async () => {
      await this.engine.scan("kick");
      if (this.engine.status.pending) this.pushSoon();
    });
  }

  async syncNow() {
    this.clear("cycle");
    await this.run(() => this.engine.cycle(true), true);
  }

  /** Beim Verstecken/Schließen: Bildschirm merken und sofort senden. */
  async flush() {
    if (!this.engine.user) return;
    await this.engine.scan("hide");
    if (this.engine.status.pending) await this.run(() => this.engine.push(), false);
  }

  private clear(k: keyof Runner["timers"]) {
    if (this.timers[k] !== null) this.env.clearTimeout(this.timers[k]);
    this.timers[k] = null;
  }

  private later(k: keyof Runner["timers"], ms: number, fn: () => Promise<void> | void) {
    this.clear(k);
    this.timers[k] = this.env.setTimeout(() => {
      this.timers[k] = null;
      void fn();
    }, ms);
  }

  private tick() {
    this.later("tick", TICK_MS, async () => {
      if (this.started && this.engine.user && this.env.visible()) {
        if (!this.live && this.env.now() - this.lastPull > POLL_MS) this.cycleSoon(0);
        else {
          await this.engine.scan("tick");
          if (this.engine.status.pending && this.timers.push === null && this.failures === 0) this.pushSoon(); // in der Pause nicht drängeln
        }
      }
      if (this.started) this.tick();
    });
  }

  private pushSoon() {
    this.later("push", PUSH_DELAY, () => this.run(() => this.engine.push(), false));
  }

  private cycleSoon(ms: number) {
    if (!this.engine.user) return;
    this.later("cycle", ms, () => this.run(() => this.engine.cycle(), true));
  }

  private async run(fn: () => Promise<boolean>, pull: boolean) {
    const ok = await fn();
    if (ok) {
      this.failures = 0;
      if (pull) this.lastPull = this.env.now();
      if (this.engine.status.error && this.engine.status.state === "error") this.cycleSoon(Math.min(BACKOFF_MAX, 60_000)); // Uhr falsch: regelmäßig nachsehen
    } else if (this.engine.user) {
      this.cycleSoon(Math.min(BACKOFF_MAX, 2000 * 2 ** this.failures++));
    }
  }

  private connect() {
    if (this.unlisten || !this.engine.user) return;
    this.unlisten = this.engine.listen(
      (device) => {
        if (device !== this.engine.device) this.cycleSoon(300);
      },
      (live) => {
        this.live = live;
      },
    );
  }

  private disconnect() {
    this.unlisten?.();
    this.unlisten = null;
    this.live = false;
  }
}

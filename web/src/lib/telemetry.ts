"use client";

// Nutzungsstatistik, nur mit Einwilligung (Vertrag: docs/telemetry.md, Entscheidung in NOTIZEN vom 01.12.).
//
//   track("study", { action: "export" });   // ohne Einwilligung: tut nichts und merkt sich nichts
//   trackView("mail");                       // höchstens einmal je Bereich und Stunde
//   setConsent(true | false);                // Frage in Setup/Today, Schalter in Settings → Privacy
//   const c = useTelemetryConsent();         // { available, consent, asked }
//
// Nur in der echten App (Mac, iPad). Im Browser mit Beispieldaten und im Demo-Modus des iPads ist getDesktop() null,
// dann ist die Statistik aus. Ohne NEXT_PUBLIC_SUPABASE_URL/_PUBLISHABLE_KEY beim Bauen ist sie still aus.
// Speicher je Gerät: „ordo.telemetry“ ({ consent, id, asked, … }) und „ordo.telemetry.queue“. Beide werden nicht
// zwischen Geräten abgeglichen (sync/prefs.ts gleicht nur bestimmte „studi.*“-Schlüssel ab).
// Nur feste Wörter aus den Listen unten und Zahlen verlassen das Gerät; alles andere wird schon hier verworfen,
// der Server prüft dasselbe noch einmal.

import { useSyncExternalStore } from "react";
import { getDesktop } from "./desktop";
import { isIos } from "./platform";

// ------------------------------------------------------------------ Vertrag (docs/telemetry.md „Ereignisse“)

export type TelemetryKind = "ping" | "view" | "sync" | "study" | "account" | "error";
export type TelemetryValue = string | number | boolean;
export type TelemetryProps = Record<string, TelemetryValue | null | undefined>;

export const VIEWS = ["today", "calendar", "new", "courses", "course", "mail", "study", "progress", "places", "mensa", "search", "settings"] as const;
export type TelemetryView = (typeof VIEWS)[number];
const SYNC_RESULTS = ["ok", "error", "offline", "login", "cancelled", "ilias_down"] as const;
const SYNC_TRIGGERS = ["auto", "manual", "start", "background"] as const;
const STUDY_ACTIONS = ["review", "sheet_open", "sheet_create", "analyze", "glossary", "export"] as const;
const ACCOUNT_ACTIONS = ["sign_in", "sign_out", "delete"] as const;
const ACCOUNT_METHODS = ["email", "apple"] as const;

type Rule = "word" | "number" | "bool" | readonly string[];
const RULES: Record<TelemetryKind, Record<string, Rule>> = {
  ping: {},
  view: { name: VIEWS },
  sync: { result: SYNC_RESULTS, code: "word", seconds: "number", trigger: SYNC_TRIGGERS, files: "number" },
  study: { action: STUDY_ACTIONS },
  account: { action: ACCOUNT_ACTIONS, method: ACCOUNT_METHODS },
  error: { area: "word", code: "word" },
};
/** Ohne diese Eigenschaft sagt ein Ereignis nichts: dann wird es verworfen. */
const REQUIRED: Partial<Record<TelemetryKind, string>> = { view: "name", sync: "result", study: "action", account: "action", error: "code" };

const WORD = /^[a-z0-9_.:-]{1,40}$/;
const MAX_NUMBER = 10_000_000;

const KEY = "ordo.telemetry";
const QUEUE_KEY = "ordo.telemetry.queue";
const MAX_QUEUE = 500;
const BATCH = 100;
const FLUSH_MS = 5 * 60_000;
const HOUR_MS = 3_600_000;
const MAX_AGE_MS = 7 * 24 * HOUR_MS; // älter nimmt der Server nicht an
const UNI = "uni-koeln";

/** Nur Wörter aus der Liste bzw. Zahlen; alles andere fällt weg. null = Ereignis verwerfen. */
export function cleanProps(kind: TelemetryKind, props: TelemetryProps = {}): Record<string, TelemetryValue> | null {
  const rules = RULES[kind];
  if (!rules) return null;
  const out: Record<string, TelemetryValue> = {};
  for (const [name, rule] of Object.entries(rules)) {
    const v = props[name];
    if (v === null || v === undefined) continue;
    if (rule === "number") {
      if (typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= MAX_NUMBER) out[name] = Math.round(v);
    } else if (rule === "bool") {
      if (typeof v === "boolean") out[name] = v;
    } else if (typeof v === "string" && WORD.test(v) && (rule === "word" || rule.includes(v))) {
      out[name] = v;
    }
  }
  const need = REQUIRED[kind];
  return need && !(need in out) ? null : out;
}

/** Text als Wort für den Server (App-Version u. Ä.): klein, unerlaubte Zeichen → „-“, höchstens 40 Zeichen. */
export function toWord(s: string): string | null {
  const w = s.toLowerCase().replace(/[^a-z0-9_.:-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  return WORD.test(w) ? w : null;
}

// ------------------------------------------------------------------ Kern (ohne Browser, im Test mit Attrappen)

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export interface AppInfo {
  version: string;
  platform: "mac" | "ipad";
  os: string;
  uni: string;
}

export interface TelemetryEnv {
  storage: StorageLike | null;
  /** …/functions/v1/events; null = Statistik aus */
  endpoint: string | null;
  apikey: string;
  /** echte App (Mac/iPad), nicht Browser-Vorschau oder Demo */
  enabled: () => boolean;
  appInfo: () => Promise<AppInfo>;
  fetch: typeof fetch;
  now?: () => number;
  uuid?: () => string;
}

interface Saved {
  consent: boolean;
  asked: boolean;
  id?: string; // Statistik-Kennung (UUID v4), entsteht erst mit der Einwilligung
  since?: number; // Einwilligung (ms): Abrufe davor werden nie gemeldet
  ping?: string; // Tag des letzten „ping“ (lokales Datum)
  last?: Record<string, number>; // gedrosselte Ereignisse: Schlüssel → Stunde
  run?: number; // Beginn (s) des zuletzt gemeldeten Abrufs
  forget?: string[]; // ausgeschaltet, aber der Server hat die Kennung noch nicht gelöscht (offline)
}

interface Queued {
  q: string; // nur lokal, zum Entfernen nach dem Senden
  kind: TelemetryKind;
  at: string;
  props: Record<string, TelemetryValue>;
}

export interface ConsentState {
  available: boolean;
  consent: boolean;
  asked: boolean;
}

/** Ein ILIAS-Abruf aus getRuns() (Form von SyncRun in desktop.ts, dazu iliasDown aus runs.jsonl). */
export interface RunLike {
  start: number; // s
  end: number; // s
  duration: number; // s
  trigger: string; // "manual" | "auto"
  status: string; // SyncRunStatus
  iliasDown?: boolean;
  added?: unknown[];
  courses?: Record<string, { status: string }>;
}

export type TrackOptions = { per?: "hour"; key?: string; at?: number };

export function createTelemetry(env: TelemetryEnv) {
  const now = env.now ?? (() => Date.now());
  const uuid = env.uuid ?? randomUuid;
  const listeners = new Set<() => void>();
  let sending: Promise<void> | null = null;
  let manualAt = 0; // Abruf über den Knopf angestoßen (nur im Speicher)
  const watched = new Set<number>(); // Abrufe, die die Oberfläche laufen sah (Beginn in s)

  const available = () => Boolean(env.endpoint && env.storage) && env.enabled();

  function load(): Saved {
    try {
      const raw = env.storage?.getItem(KEY);
      const v = raw ? JSON.parse(raw) : null;
      if (v && typeof v === "object") {
        const id = typeof v.id === "string" && /^[0-9a-f-]{36}$/.test(v.id) ? v.id : undefined;
        return { ...v, consent: v.consent === true && Boolean(id), asked: v.asked === true, id };
      }
    } catch {
      // kaputt oder kein Speicher: wie nie gefragt
    }
    return { consent: false, asked: false };
  }

  function save(s: Saved) {
    try {
      env.storage?.setItem(KEY, JSON.stringify(s));
    } catch {
      // ohne Speicher bleibt alles aus
    }
    for (const l of listeners) l();
  }

  function readQueue(): Queued[] {
    try {
      const v = JSON.parse(env.storage?.getItem(QUEUE_KEY) ?? "[]");
      return Array.isArray(v) ? v.filter((e) => e && typeof e.kind === "string" && typeof e.at === "string") : [];
    } catch {
      return [];
    }
  }

  function writeQueue(list: Queued[]) {
    try {
      if (list.length) env.storage?.setItem(QUEUE_KEY, JSON.stringify(list.slice(-MAX_QUEUE)));
      else env.storage?.removeItem(QUEUE_KEY);
    } catch {
      // voll: dann eben weniger
    }
  }

  function push(kind: TelemetryKind, props: Record<string, TelemetryValue>, at: number) {
    writeQueue([...readQueue(), { q: Math.random().toString(36).slice(2), kind, at: new Date(at).toISOString(), props }]);
  }

  function consenting(): Saved | null {
    if (!available()) return null;
    const s = load();
    return s.consent && s.id ? s : null;
  }

  function track(kind: TelemetryKind, props: TelemetryProps = {}, opts: TrackOptions = {}) {
    const s = consenting();
    if (!s) return; // ohne Einwilligung: nichts senden, nichts merken
    const clean = cleanProps(kind, props);
    if (!clean) return;
    if (opts.per === "hour") {
      const key = opts.key ?? `${kind}:${Object.values(clean).join(":")}`;
      const hour = Math.floor(now() / HOUR_MS);
      if (s.last?.[key] === hour) return;
      const last = Object.fromEntries(Object.entries(s.last ?? {}).filter(([, h]) => h === hour));
      save({ ...s, last: { ...last, [key]: hour } });
    }
    push(kind, clean, opts.at ?? now());
  }

  function pingIfDue() {
    const s = consenting();
    if (!s) return;
    const day = localDay(now());
    if (s.ping === day) return;
    save({ ...s, ping: day });
    push("ping", {}, now());
  }

  const headers = () => ({ "content-type": "application/json", apikey: env.apikey });

  /** Ausgeschaltete Kennungen beim Server löschen (DELETE /events); offline → beim nächsten Mal. */
  async function forgetPending(keepalive: boolean) {
    const ids = load().forget ?? [];
    if (!ids.length || !env.endpoint) return;
    const done: string[] = [];
    for (const installId of ids) {
      try {
        const res = await env.fetch(env.endpoint, { method: "DELETE", headers: headers(), body: JSON.stringify({ installId }), keepalive });
        if (res.ok || (res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429)) done.push(installId);
      } catch {
        // offline: später
      }
    }
    if (!done.length) return;
    const s = load();
    const left = (s.forget ?? []).filter((id) => !done.includes(id));
    save({ ...s, forget: left.length ? left : undefined });
  }

  /** Warteschlange gebündelt senden (höchstens 100 je Aufruf). Offline/Serverfehler: bleibt liegen. */
  async function flush(keepalive = false): Promise<void> {
    if (sending) return sending;
    sending = (async () => {
      if (!available()) return;
      await forgetPending(keepalive);
      for (let round = 0; round < 5; round++) {
        const s = consenting();
        if (!s) return;
        const queue = readQueue();
        const cutoff = now() - MAX_AGE_MS + 10 * 60_000;
        const fresh = queue.filter((e) => Date.parse(e.at) >= cutoff);
        if (fresh.length !== queue.length) writeQueue(fresh);
        if (!fresh.length) return;
        const batch = fresh.slice(0, BATCH);
        let res: Response;
        try {
          const app = await env.appInfo();
          const events = batch.map((e) => ({ kind: e.kind, at: e.at, props: e.props }));
          res = await env.fetch(env.endpoint!, {
            method: "POST",
            headers: headers(),
            body: JSON.stringify({ installId: s.id, app, events }),
            keepalive,
          });
        } catch {
          return; // offline: beim nächsten Mal
        }
        if (res.status >= 500 || res.status === 408) return; // Server hat gerade ein Problem: später
        // Angekommen oder abgelehnt (400 kaputt, 429 zu viele): aus der Warteschlange, sonst wächst sie endlos.
        // Inzwischen ausgeschaltet? Dann ist die Warteschlange schon leer.
        if (load().id !== s.id) return;
        const sent = new Set(batch.map((e) => e.q));
        writeQueue(readQueue().filter((e) => !sent.has(e.q)));
        if (!res.ok) return;
      }
    })().finally(() => {
      sending = null;
    });
    return sending;
  }

  /** Gleich senden, auch wenn gerade ein Senden läuft (dann direkt danach). */
  const flushSoon = () => void Promise.resolve(sending).then(() => flush());

  function setConsent(on: boolean) {
    if (!available()) return;
    const s = load();
    if (on) {
      if (s.consent && s.id) return;
      save({ consent: true, asked: true, id: uuid(), since: now(), forget: s.forget });
      pingIfDue();
      flushSoon();
      return;
    }
    // Widerruf: Kennung und Warteschlange hier weg, beim Server löschen lassen
    const forget = [...new Set([...(s.forget ?? []), ...(s.id ? [s.id] : [])])];
    writeQueue([]);
    save({ consent: false, asked: true, forget: forget.length ? forget : undefined });
    if (forget.length) flushSoon();
  }

  /** Frage gesehen und ohne Antwort weiter (bleibt aus): nicht noch einmal fragen. */
  function markAsked() {
    if (!available()) return;
    const s = load();
    if (!s.asked) save({ ...s, asked: true });
  }

  /** Ende eines ILIAS-Abrufs melden (einmal je Abruf, nie für Abrufe vor der Einwilligung). */
  function trackRun(run: RunLike | undefined) {
    const s = consenting();
    if (!run || !s || typeof run.start !== "number" || typeof run.end !== "number") return;
    if (!s.since || run.end * 1000 < s.since) return;
    if (s.run !== undefined && run.start <= s.run) return;
    save({ ...s, run: run.start });
    const sec = Math.floor(run.start);
    const trigger =
      run.trigger === "manual"
        ? Math.abs(manualAt - run.start * 1000) < 2 * 60_000
          ? "manual"
          : "start" // beim App-Start angestoßen
        : watched.has(sec)
          ? "auto"
          : "background"; // lief, während die App zu war
    const failed = Object.values(run.courses ?? {}).some((c) => c?.status === "error");
    track(
      "sync",
      {
        result: run.status === "offline" && run.iliasDown ? "ilias_down" : run.status,
        code: run.status === "error" && failed ? "course_failed" : undefined,
        seconds: run.duration,
        trigger,
        files: Array.isArray(run.added) ? run.added.length : undefined,
      },
      { at: run.end * 1000 },
    );
  }

  return {
    available,
    state(): ConsentState {
      const s = load();
      return { available: available(), consent: available() && s.consent, asked: s.asked };
    },
    track,
    pingIfDue,
    flush,
    setConsent,
    markAsked,
    trackRun,
    noteManualSync() {
      if (consenting()) manualAt = now();
    },
    noteRunSeen(startedAt: number | undefined) {
      if (typeof startedAt === "number" && consenting()) watched.add(Math.floor(startedAt));
    },
    subscribe(l: () => void) {
      listeners.add(l);
      return () => {
        listeners.delete(l);
      };
    },
  };
}

export type Telemetry = ReturnType<typeof createTelemetry>;

function localDay(ms: number) {
  const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function randomUuid(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  const b = new Uint8Array(16);
  c.getRandomValues(b);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// ------------------------------------------------------------------ In der App

const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL;
const SUPABASE_KEY = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
const ENDPOINT = SUPABASE_URL && SUPABASE_KEY ? `${SUPABASE_URL.replace(/\/+$/, "")}/functions/v1/events` : null;

/** Beim Bauen eingerichtet? Sonst gibt es keine Statistik und keinen Schalter. */
export const telemetrySupported = Boolean(ENDPOINT);

let appInfoPromise: Promise<AppInfo> | null = null;

/** App-Angaben: Version, Plattform, grobe Systemversion (Haupt- und Nebennummer), Uni. Keine Gerätemerkmale. */
function appInfo(): Promise<AppInfo> {
  appInfoPromise ??= (async (): Promise<AppInfo> => {
    const desktop = getDesktop();
    const ios = isIos();
    let version = "dev";
    try {
      if (ios) {
        const info = await (desktop as { deviceInfo?: () => Promise<{ version: string; build: string } | null> } | null)?.deviceInfo?.();
        if (info?.version) version = info.build ? `${info.version}-${info.build}` : info.version;
      } else {
        const sha = (await desktop?.updates?.getState())?.current?.sha;
        if (sha) version = sha.slice(0, 7);
      }
    } catch {
      // bleibt „dev“
    }
    return { version: toWord(version) ?? "dev", platform: ios ? "ipad" : "mac", os: await osVersion(ios), uni: UNI };
  })().catch((e) => {
    appInfoPromise = null;
    throw e;
  });
  return appInfoPromise;
}

async function osVersion(ios: boolean): Promise<string> {
  const base = ios ? "ipados" : "macos";
  try {
    if (ios) {
      // „(iPad; CPU OS 18_2 like Mac OS X)“; im Desktop-Modus meldet sich iPadOS als Mac ohne Version → nur „ipados“
      const m = navigator.userAgent.match(/CPU (?:iPhone )?OS (\d+)_(\d+)/);
      if (m) return `${base}-${m[1]}.${m[2]}`;
    } else {
      // Chromium (Electron) friert den User-Agent auf 10_15_7 ein; die echte Version nur über userAgentData
      const uad = (navigator as Navigator & { userAgentData?: { getHighEntropyValues(h: string[]): Promise<{ platformVersion?: string }> } }).userAgentData;
      const m = (await uad?.getHighEntropyValues(["platformVersion"]))?.platformVersion?.match(/^(\d+)\.(\d+)/);
      if (m) return `${base}-${m[1]}.${m[2]}`;
    }
  } catch {
    // dann ohne Version
  }
  return base;
}

function browserStorage(): StorageLike | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

let core: Telemetry | null = null;

function telemetry(): Telemetry | null {
  if (typeof window === "undefined") return null;
  core ??= createTelemetry({
    storage: browserStorage(),
    endpoint: ENDPOINT,
    apikey: SUPABASE_KEY ?? "",
    enabled: () => getDesktop() !== null, // null im Browser mit Beispieldaten und im Demo-Modus
    appInfo,
    fetch: (...args) => fetch(...args),
  });
  return core;
}

let started = false;

/** Einmal beim Start der echten App (app-store initApp): täglicher ping, Senden alle 5 min und beim Verstecken. */
export function startTelemetry() {
  const t = telemetry();
  if (started || !t || !t.available()) return;
  started = true;
  const tick = () => {
    t.pingIfDue(); // auch wenn die App tagelang offen bleibt
    void t.flush();
  };
  window.setTimeout(tick, 10_000);
  window.setInterval(tick, FLUSH_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") void t.flush(true);
  });
}

/** Ereignis merken (nur mit Einwilligung). Erlaubt sind nur die Arten und Wörter aus docs/telemetry.md. */
export function track(kind: TelemetryKind, props?: TelemetryProps, opts?: TrackOptions) {
  telemetry()?.track(kind, props, opts);
}

/** Bereich geöffnet: höchstens einmal je Bereich und Stunde. Unbekannte Namen (z. B. Kurs-Ids) fallen weg. */
export function trackView(view: string) {
  const name = view === "week" ? "today" : view;
  if ((VIEWS as readonly string[]).includes(name)) track("view", { name }, { per: "hour" });
}

/** Ende eines ILIAS-Abrufs (app-store refresh mit dem letzten Lauf aus getRuns). */
export function trackSyncRun(run: RunLike | undefined) {
  telemetry()?.trackRun(run);
}

/** Abruf über den Knopf („Get new files“, Einrichtung) angestoßen. */
export function noteManualSync() {
  telemetry()?.noteManualSync();
}

/** Die Oberfläche sieht einen laufenden Abruf (Unterschied „auto“ und „background“). */
export function noteRunSeen(startedAt: number | undefined) {
  telemetry()?.noteRunSeen(startedAt);
}

export function consent(): boolean {
  return telemetry()?.state().consent ?? false;
}

/** Einwilligung geben (neue Kennung) oder widerrufen (Kennung lokal weg, DELETE beim Server). */
export function setConsent(on: boolean) {
  telemetry()?.setConsent(on);
}

/** Frage in der Einrichtung gesehen und ohne Antwort weiter: bleibt aus, Startseite fragt nicht noch einmal. */
export function markConsentAsked() {
  telemetry()?.markAsked();
}

const SERVER: ConsentState = { available: false, consent: false, asked: true };
let snap: ConsentState = SERVER;

function snapshot(): ConsentState {
  const s = telemetry()?.state() ?? SERVER;
  if (s.available !== snap.available || s.consent !== snap.consent || s.asked !== snap.asked) snap = s;
  return snap;
}

const subscribeConsent = (l: () => void) => telemetry()?.subscribe(l) ?? (() => {});

/** Stand der Einwilligung für die Oberfläche. available = echte App und eingerichtet (sonst keine Frage zeigen). */
export function useTelemetryConsent(): ConsentState {
  return useSyncExternalStore(subscribeConsent, snapshot, () => SERVER);
}

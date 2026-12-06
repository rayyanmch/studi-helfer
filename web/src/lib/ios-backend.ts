// iPad/iPhone-Fassung von window.studi (Vertrag: StudiDesktop in desktop.ts).
//
// Auf dem Mac legt Electron window.studi an (desktop/preload.js). In der iOS-App (mobile/, Capacitor) gibt es
// stattdessen das native Plugin „OrdoCore“: Es startet Python in der App und beantwortet dieselben Methoden
// (services/ilias-sync/studi_sync/appapi). call() liefert das Ergebnis als JSON-Text in genau der Form von
// desktop.ts; Fehler als {ok:false, code, message}, unbekannte Methoden als code "unsupported".
//
// Ereignisse schickt die native Schicht keine. Den Abruf-Stand fragt diese Datei deshalb selbst ab
// (jede Sekunde, solange ein Abruf läuft oder gerade gestartet wurde, sonst alle 15 s) und meldet
// das Ende eines Abrufs als onDeadlinesChanged + onFilesChanged, wie Electron es tut.
//
// Optionale Bereiche: Das Uni-Postfach (unimail) gibt es auch auf dem iPad, über dieselbe Python-Seite
// (appapi/mail.py, Methoden „unimail.status“ …). Study gibt es ohne KI (appapi/study.py: lernen, Lernzettel öffnen,
// Glossar; Erstellen meldet „unsupported“), dazu der Abgleich zwischen Geräten (sync, appapi/syncfiles.py, docs/sync.md)
// und der sichere Speicher für die Anmeldung beim Ordo-Konto (secure, iOS-Schlüsselbund im Plugin). Google, VPN,
// Updates, Places und Mailtools (Newsletter abbestellen, Anhang speichern) bietet die iOS-Fassung noch nicht an; die
// Oberfläche blendet sie dann aus (siehe mailAvailable/vpnAvailable, canUnsubscribe/canSaveAttachments in mail-data.ts).
//
// installIosBackend() setzt window.studi; getDesktop() in desktop.ts ruft es beim ersten Zugriff auf.
// Demo-Modus für die App-Prüfung (localStorage „ordo.demo“ = "1"): dann wird nichts gesetzt und die
// Oberfläche läuft mit den Beispieldaten wie im Browser (siehe iosDemoMode()).

import type {
  DesktopCourse,
  DesktopDeadline,
  DesktopStatus,
  Fail,
  GraphBackendApi,
  GraphTopicFile,
  IliasCourse,
  Ok,
  SecureStoreApi,
  SetupModule,
  StudiDesktop,
  SyncBackendApi,
  SyncFile,
  SyncRun,
  SyncState,
} from "./desktop";
import type { GlossaryData, Sheet, SheetRun, StudyApi, StudyStats } from "./study";
import type { CustomEvent } from "./mock-data";
import type { GoogleFail, GoogleMail, UniMailApi } from "./google";
import { capPlugin, isIos, setDeviceIdiom } from "./platform";
import { onReminderTap } from "./reminders";

/** Antwort von OrdoCore.info(). */
export interface IosDeviceInfo {
  platform: "ios";
  idiom: "pad" | "phone";
  documents: string; // Documents-Ordner der App (in der Dateien-App „Auf meinem iPad › Ordo“)
  version: string;
  build: string;
}

/** Das native Plugin (mobile/ios, OrdoCore). Alles Promise-basiert. */
interface OrdoCorePlugin {
  // argsJson: Argumente schon als JSON (JS macht aus NaN/Infinity null; Swift müsste sonst abstürzen)
  call(options: { method: string; argsJson: string }): Promise<{ json: string }>;
  openFile(options: { path: string }): Promise<unknown>; // Vorschau (QuickLook) mit Teilen-Knopf
  revealFile(options: { path: string }): Promise<unknown>; // Dateien-App am Ordner
  shareFile(options: { path: string }): Promise<unknown>; // Teilen-Menü („In GoodNotes öffnen“)
  openUrl(options: { url: string }): Promise<unknown>; // Safari
  thumb(options: { url: string; size: "small" | "large" }): Promise<{ dataUrl: string | null }>;
  info(): Promise<IosDeviceInfo>;
  // Anmeldung beim Ordo-Konto im iOS-Schlüsselbund (eigener Eintrag, nicht der des Uni-Passworts)
  secureGet(options: { key: string }): Promise<{ value: string | null }>;
  secureSet(options: { key: string; value: string }): Promise<Ok | Fail>;
  secureRemove(options: { key: string }): Promise<Ok | Fail>;
  appleSignIn(options: { nonce: string }): Promise<AppleSignInResult | Fail>;
}

/** Antwort von Sign in with Apple. E-Mail und Name gibt Apple nur beim ersten Mal. */
export type AppleSignInResult = Ok<{ idToken: string; authorizationCode: string; email?: string; fullName?: string }>;

/** window.studi auf iOS: StudiDesktop plus Kennung und zwei Extras der nativen Schicht. */
export interface IosDesktop extends StudiDesktop {
  platform: "ios";
  /** Lernbereich ohne KI (appapi/study.py). */
  study: StudyApi;
  /** Teilen-Menü für eine Datei („In GoodNotes öffnen“, AirDrop …). */
  shareFile(path: string): Promise<Ok | Fail>;
  /** Gerät, Documents-Ordner und App-Fassung; null, wenn die native Schicht nicht antwortet. */
  deviceInfo(): Promise<IosDeviceInfo | null>;
}

const core = () => capPlugin<OrdoCorePlugin>("OrdoCore");

const HELPER_DOWN = "Ordo couldn’t reach its helper. Close the app and open it again.";

function fail(message = HELPER_DOWN, code: Fail["code"] = "internal"): Fail {
  return { ok: false, code, message };
}

function errorText(e: unknown): string {
  const m = e instanceof Error ? e.message : typeof e === "string" ? e : "";
  return m ? `${HELPER_DOWN} (${m})` : HELPER_DOWN;
}

/** Eine Methode der Python-Seite aufrufen. Wirft nie: Fehler kommen als {ok:false, …} zurück. */
async function call<T>(method: string, ...args: unknown[]): Promise<T | Fail> {
  const plugin = core();
  if (!plugin) return fail();
  // Fehlende Argumente am Ende nicht als null schicken (Python nimmt dann seine Standardwerte)
  while (args.length && args[args.length - 1] === undefined) args.pop();
  try {
    const res = await plugin.call({ method, argsJson: JSON.stringify(args) });
    return JSON.parse(res?.json ?? "null") as T;
  } catch (e) {
    console.error(`[ordo] ${method}`, e);
    return fail(errorText(e));
  }
}

const isFail = (v: unknown): v is Fail => Boolean(v) && typeof v === "object" && (v as { ok?: unknown }).ok === false;

/** Für Methoden, die eine Liste oder ein Objekt liefern: bei Fehlern lieber leer als kaputt. */
async function callOr<T>(method: string, fallback: T, valid: (v: unknown) => boolean, ...args: unknown[]): Promise<T> {
  const res = await call<T>(method, ...args);
  if (isFail(res) || !valid(res)) {
    if (isFail(res)) console.warn(`[ordo] ${method}: ${res.code} ${res.message}`);
    return fallback;
  }
  return res as T;
}

/** Native Aktion ohne Rückgabewert (Datei öffnen, Safari …) als Ok/Fail. */
async function native(run: (p: OrdoCorePlugin) => Promise<unknown>): Promise<Ok | Fail> {
  const plugin = core();
  if (!plugin) return fail();
  try {
    const res = await run(plugin);
    // Die native Seite meldet manche Fehler als { ok: false, … } statt als Ausnahme (z. B. Datei weg)
    if (isFail(res)) return { ok: false, code: res.code || "unexpected", message: res.message || "That didn’t work. Try again." };
    return { ok: true };
  } catch (e) {
    const msg = e instanceof Error ? e.message : "";
    return fail(msg || "That didn’t work. Try again.", "unexpected");
  }
}

const isArray = (v: unknown) => Array.isArray(v);
const isObject = (v: unknown) => Boolean(v) && typeof v === "object" && !Array.isArray(v);

// Ersatz, wenn die native Schicht beim Start nicht antwortet: Die App zeigt dann den Login statt nichts.
const NO_STATUS: DesktopStatus = {
  loggedIn: false,
  username: null,
  targetDir: null,
  defaultTargetDir: "",
  configured: false,
  schedule: { enabled: false, time: "07:00", every: "daily", active: false },
  lastSync: null,
  sync: { running: false },
  notifications: true,
  launchAtLogin: false,
};

// ------------------------------------------------------------------ Abruf-Stand abfragen statt Ereignisse

const syncListeners = new Set<(s: SyncState) => void>();
const deadlineListeners = new Set<() => void>();
const fileListeners = new Set<() => void>();
const commandListeners = new Set<(cmd: string) => void>();

const FAST_MS = 1000;
const SLOW_MS = 15_000;
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let polling = false;
let fastUntil = 0; // nach startSync/cancelSync eine Weile schnell nachsehen, bis der Lauf sichtbar ist
let lastJson = "";
let wasRunning: boolean | null = null;
let lastEnd: number | undefined;

function hasListeners() {
  return syncListeners.size + deadlineListeners.size + fileListeners.size > 0;
}

function schedulePoll(delay: number) {
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = setTimeout(() => void poll(), delay);
}

async function poll() {
  pollTimer = null;
  if (polling) return;
  polling = true;
  let state: SyncState | null = null;
  try {
    const res = await call<SyncState>("getSyncState");
    state = isFail(res) || !isObject(res) ? null : res;
  } finally {
    polling = false;
  }
  if (state) handleSyncState(state);
  if (state && !state.running) await checkDeadlineFiles();
  if (hasListeners()) schedulePoll(state?.running || Date.now() < fastUntil ? FAST_MS : SLOW_MS);
}

/**
 * Wie watchDeadlineFiles in main.js: Haben sich die Fristen-Dateien geändert (Regeln nach einem Update neu
 * gerechnet, Abruf im Hintergrund, Kalender-Abo), lädt die Oberfläche Fristen und Wochenplan neu.
 */
let deadlineStamp = "";
async function checkDeadlineFiles() {
  const res = await call<{ stamp?: string }>("deadlineStamp");
  const stamp = !isFail(res) && isObject(res) && typeof res.stamp === "string" ? res.stamp : "";
  if (!stamp) return;
  if (deadlineStamp && stamp !== deadlineStamp) fireDataChanged();
  deadlineStamp = stamp;
}

function fireDataChanged() {
  for (const l of deadlineListeners) l();
  for (const l of fileListeners) l(); // Wochenplan der Module hängt am Stundenplan
}

function handleSyncState(s: SyncState) {
  const json = JSON.stringify(s);
  if (json !== lastJson) {
    lastJson = json;
    for (const l of syncListeners) l(s);
  }
  const running = Boolean(s.running);
  // Lauf zu Ende, den wir laufen sahen – oder einer, der lief, während die App schlief (lastEnd hat sich geändert)
  const finished = wasRunning === true && !running;
  const missed = !running && lastEnd !== undefined && s.lastEnd !== undefined && s.lastEnd !== lastEnd;
  wasRunning = running;
  if (!running && s.lastEnd !== undefined) lastEnd = s.lastEnd;
  if (finished || missed) {
    // Kurz warten: Die Store-Aktualisierung über onSyncState läuft schon, das hier holt Nachzügler
    // (Fristen aus Übungsblättern, Stundenplan), die die Python-Seite nach dem Abruf rechnet.
    setTimeout(() => {
      for (const l of deadlineListeners) l();
      for (const l of fileListeners) l();
    }, 1500);
  }
}

function listen<T>(set: Set<T>, cb: T): () => void {
  set.add(cb);
  if (!pollTimer && !polling) schedulePoll(0);
  return () => {
    set.delete(cb);
  };
}

/** Befehl an die Oberfläche wie aus dem Mac-Menü („week“ = Today). Für den Tipp auf eine Erinnerung. */
export function emitCommand(cmd: string) {
  for (const l of commandListeners) l(cmd);
}

// ------------------------------------------------------------------ Uni-Postfach (gleiche Form wie desktop/lib/unimail.js)

function mailFail(res: Fail | GoogleFail): GoogleFail {
  return { ok: false, code: res.code, message: res.message };
}

function createUniMail(): UniMailApi {
  return {
    status: async () => {
      const res = await call<{ signedIn: boolean; connected: boolean; address: string }>("unimail.status");
      return isFail(res) || !isObject(res) ? { signedIn: false, connected: false, address: "" } : res;
    },
    connect: async () => {
      const res = await call<{ ok: true; address: string } | GoogleFail>("unimail.connect");
      return isFail(res) ? mailFail(res) : res;
    },
    disconnect: async () => {
      await call("unimail.disconnect");
      return { ok: true };
    },
    mails: async () => {
      const res = await call<{ ok: true; mails: GoogleMail[] } | GoogleFail>("unimail.mails");
      if (isFail(res)) return mailFail(res);
      return isObject(res) && Array.isArray((res as { mails?: unknown }).mails) ? res : { ok: false, code: "failed", message: HELPER_DOWN };
    },
    modify: async (id, change) => {
      const res = await call<{ ok: true } | GoogleFail>("unimail.modify", id, change);
      return isFail(res) ? mailFail(res) : res;
    },
    send: async (mail) => {
      const res = await call<{ ok: true; id: string } | GoogleFail>("unimail.send", mail);
      return isFail(res) ? mailFail(res) : res;
    },
  };
}

// ------------------------------------------------------------------ Abgleich, sicherer Speicher, Study

/**
 * window.studi.sync (Vertrag docs/sync.md) über appapi/syncfiles.py. Nach einem patch() lädt die Oberfläche
 * Fristen bzw. Dateien neu, wie Electron es mit deadlinesChanged/filesChanged tut („effects“ der Python-Seite).
 */
function createSync(): SyncBackendApi {
  return {
    stamps: async () => {
      const res = await call<Record<SyncFile, string>>("sync.stamps");
      // Nie leere Marken melden: Das sähe aus, als wären alle Dateien gelöscht
      if (isFail(res) || !isObject(res)) throw new Error(isFail(res) ? res.message : HELPER_DOWN);
      return res;
    },
    read: (file) => call("sync.read", file) as ReturnType<SyncBackendApi["read"]>,
    patch: async (file, ops) => {
      const res = (await call("sync.patch", file, ops)) as Awaited<ReturnType<SyncBackendApi["patch"]>> & { effects?: string[] };
      if (!isFail(res) && Array.isArray(res.effects)) {
        if (res.effects.includes("deadlines")) for (const l of deadlineListeners) l();
        if (res.effects.includes("files")) for (const l of fileListeners) l();
      }
      return res;
    },
    blobInfo: (ref) => call("sync.blobInfo", ref) as ReturnType<SyncBackendApi["blobInfo"]>,
    blobUpload: (ref, signedUrl) => call("sync.blobUpload", ref, signedUrl) as ReturnType<SyncBackendApi["blobUpload"]>,
    blobDownload: (ref, signedUrl, sha) => call("sync.blobDownload", ref, signedUrl, sha) as ReturnType<SyncBackendApi["blobDownload"]>,
  };
}

/** window.studi.secure: Anmeldung beim Ordo-Konto im iOS-Schlüsselbund (OrdoCorePlugin.swift). */
function createSecure(): SecureStoreApi {
  return {
    get: async (key) => {
      const plugin = core();
      if (!plugin) return null;
      try {
        const res = await plugin.secureGet({ key });
        return typeof res?.value === "string" ? res.value : null;
      } catch (e) {
        console.error("[ordo] secureGet", e);
        return null;
      }
    },
    set: async (key, value) => {
      const plugin = core();
      if (!plugin) throw new Error(HELPER_DOWN);
      const res = await plugin.secureSet({ key, value });
      if (isFail(res)) throw new Error(res.message);
    },
    remove: async (key) => {
      const plugin = core();
      if (!plugin) throw new Error(HELPER_DOWN);
      const res = await plugin.secureRemove({ key });
      if (isFail(res)) throw new Error(res.message);
    },
  };
}

/** window.studi.graph: wie desktop/lib/graph.js; Zwischenstände per Abfrage (die Brücke kennt keine Ereignisse). */
function createGraph(): GraphBackendApi {
  const progressListeners = new Set<(p: { done: number; total: number } | null) => void>();
  const changedListeners = new Set<() => void>();
  return {
    topics: () =>
      callOr<{ built: number | null; files: Record<string, GraphTopicFile> }>("graph.topics", { built: null, files: {} }, isObject),
    index: () => callOr<{ built: number | null; files: Record<string, string> }>("graph.index", { built: null, files: {} }, isObject),
    build: async () => {
      // Während des Baus alle 500 ms nach dem Stand fragen
      const timer = setInterval(async () => {
        const p = await call<{ done: number; total: number } | null>("graph.progress");
        if (!isFail(p)) for (const cb of progressListeners) cb(p);
      }, 500);
      try {
        const res = (await call<Ok<{ count: number; read: number }>>("graph.build")) as Ok<{ count: number; read: number }> | Fail;
        if (!isFail(res) && res.read > 0) for (const cb of changedListeners) cb();
        return res;
      } finally {
        clearInterval(timer);
        for (const cb of progressListeners) cb(null);
      }
    },
    progress: async () => {
      const p = await call<{ done: number; total: number } | null>("graph.progress");
      return isFail(p) ? null : p;
    },
    onProgress: (cb) => listen(progressListeners, cb),
    onChanged: (cb) => listen(changedListeners, cb),
  };
}

/**
 * Sign in with Apple über das native Plugin. nonce = Rohwert: Apple bekommt dessen SHA-256 (macht das Plugin),
 * Supabase signInWithIdToken den Rohwert. Fehler: "cancelled" (abgebrochen), "unsupported" (Fähigkeit fehlt, kommt
 * mit dem Apple-Konto, siehe mobile/APPSTORE.md), sonst "internal".
 */
export async function iosAppleSignIn(nonce: string): Promise<AppleSignInResult | Fail> {
  const plugin = core();
  if (!plugin) return fail();
  try {
    const res = await plugin.appleSignIn({ nonce });
    return isObject(res) ? res : fail();
  } catch (e) {
    return fail(errorText(e));
  }
}

const MAC_ONLY = "Create this on your Mac.";
const localDay = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const NO_STATS: StudyStats = { today: 0, streak: 0, newToday: 0, week: [0, 0, 0, 0, 0, 0, 0] };

/** window.studi.study ohne KI (appapi/study.py): Karten lernen, Lernzettel öffnen, Glossar. Erstellen geht auf dem Mac. */
function createStudy(): StudyApi {
  const emptyGet = (): Awaited<ReturnType<StudyApi["get"]>> => ({
    files: {},
    cards: {},
    today: localDay(),
    state: { running: false, total: 0, done: 0, current: [], failed: [], etaSeconds: null },
    stats: NO_STATS,
    sheet: { running: false },
    unreadable: {},
    weekTitles: {},
  });
  return {
    status: () => callOr("study.status", { available: false, provider: "none", model: "" }, isObject),
    get: (paths) => callOr("study.get", emptyGet(), isObject, paths),
    weekTitles: (moduleId, moduleName, weeks) => call("study.weekTitles", moduleId, moduleName, weeks) as ReturnType<StudyApi["weekTitles"]>,
    glossary: (moduleId) => callOr<GlossaryData>("study.glossary", { custom: [], edits: {} }, isObject, moduleId),
    saveGlossary: (moduleId, data) => call<Ok>("study.saveGlossary", moduleId, data) as Promise<Ok | Fail>,
    analyze: async () => fail(MAC_ONLY, "unsupported"),
    cancel: async () => ({ ok: true }),
    review: (cardId, knew, practice) => call("study.review", cardId, knew, practice) as ReturnType<StudyApi["review"]>,
    suspend: (cardId, on) => call("study.suspend", cardId, on) as ReturnType<StudyApi["suspend"]>,
    resetCards: async (ids) => {
      await call("study.resetCards", ids);
      return { ok: true };
    },
    sheets: (moduleId) => callOr<Sheet[]>("study.sheets", [], isArray, moduleId),
    createSheet: async () => fail(MAC_ONLY, "unsupported"),
    // Python kennt den Pfad, öffnen (Vorschau) bzw. zeigen (Dateien-App) macht das Plugin.
    // Fehlt die PDF: code "not_downloaded", dann lädt der Abgleich sie (sync.fetchSheet).
    openSheet: async (id, reveal) => {
      const res = await call<Ok<{ path: string }>>("study.openSheet", id, reveal);
      if (isFail(res)) return res;
      const shown = await native((p) => (reveal ? p.revealFile({ path: res.path }) : p.openFile({ path: res.path })));
      return shown.ok ? res : shown;
    },
    deleteSheet: async (id) => {
      await call("study.deleteSheet", id);
      return { ok: true };
    },
    sheetState: () => callOr<SheetRun>("study.sheetState", { running: false }, isObject),
    exportAnki: async () => fail("Export for Anki on your Mac.", "unsupported"),
    onState: () => () => {}, // keine Auswertungen auf dem iPad, also kein Fortschritt
  };
}

// ------------------------------------------------------------------ window.studi

function createIosBackend(): IosDesktop {
  return {
    isDesktop: true,
    platform: "ios",
    getStatus: () => callOr<DesktopStatus>("getStatus", NO_STATUS, isObject),
    login: (username, password) => call<Ok<{ username: string }>>("login", username, password) as Promise<Ok<{ username: string }> | Fail>,
    logout: async () => {
      const res = await call<Ok>("logout");
      return isFail(res) ? { ok: true } : res; // Abmelden darf in der Oberfläche nie hängen bleiben
    },
    listCourses: () => call<Ok<{ courses: IliasCourse[]; modules: SetupModule[] }>>("listCourses") as Promise<Ok<{ courses: IliasCourse[]; modules: SetupModule[] }> | Fail>,
    saveSetup: (setup) => call<Ok>("saveSetup", setup) as Promise<Ok | Fail>,
    // Moodle hinter dem Schalter (appapi/session.py, appapi/files.py; mit Schalter aus antworten sie „invalid“)
    moodleCheck: (url) =>
      call<Ok<{ url: string; login: "password" | "sso"; siteName: string; providers: string[] }>>("moodleCheck", url) as Promise<
        Ok<{ url: string; login: "password" | "sso"; siteName: string; providers: string[] }> | Fail
      >,
    moodleLogin: (url, username, password) =>
      call<Ok<{ url: string; username: string; cleared: boolean }>>("moodleLogin", url, username, password) as Promise<
        Ok<{ url: string; username: string; cleared: boolean }> | Fail
      >,
    moodleCourses: () =>
      call<Ok<{ courses: IliasCourse[]; modules: SetupModule[] }>>("moodleCourses") as Promise<Ok<{ courses: IliasCourse[]; modules: SetupModule[] }> | Fail>,
    moodleLogout: () => call<Ok>("moodleLogout") as Promise<Ok | Fail>,
    chooseFolder: async () => null, // Zielordner ist fest (Documents/Uni der App)
    startSync: async () => {
      fastUntil = Date.now() + 15_000;
      const res = (await call<Ok>("startSync")) as Ok | Fail;
      schedulePoll(300);
      return res;
    },
    cancelSync: async () => {
      fastUntil = Date.now() + 10_000;
      const res = (await call<Ok>("cancelSync")) as Ok | Fail;
      schedulePoll(300);
      return res;
    },
    getSyncState: () => callOr<SyncState>("getSyncState", { running: false }, isObject),
    onSyncState: (cb) => listen(syncListeners, cb),
    onFilesChanged: (cb) => listen(fileListeners, cb),
    onDeadlinesChanged: (cb) => listen(deadlineListeners, cb),
    getRuns: (limit) => callOr<SyncRun[]>("getRuns", [], isArray, limit),
    getFiles: () => callOr<DesktopCourse[]>("getFiles", [], isArray),
    openFile: (path) => native((p) => p.openFile({ path })),
    revealFile: (path) => native((p) => p.revealFile({ path })),
    shareFile: (path) => native((p) => p.shareFile({ path })),
    setSchedule: (schedule) => call("setSchedule", schedule) as ReturnType<StudiDesktop["setSchedule"]>,
    getDeadlines: () =>
      callOr<{ updatedAt: number | null; deadlines: DesktopDeadline[] }>("getDeadlines", { updatedAt: null, deadlines: [] }, (v) =>
        isObject(v) && Array.isArray((v as { deadlines?: unknown }).deadlines),
      ),
    refreshDeadlines: () => call("refreshDeadlines") as ReturnType<StudiDesktop["refreshDeadlines"]>,
    // KI-Fristen gibt es auf dem iPad nicht (kein Schlüssel in der App)
    refreshAiDeadlines: async () => ({ ok: false, code: "no_key", message: "AI deadlines are not available on this device.", analyzed: 0, found: 0 }),
    renameModule: (id, name) => call("renameModule", id, name) as ReturnType<StudiDesktop["renameModule"]>,
    setModuleColor: (id, color) => call<Ok>("setModuleColor", id, color) as Promise<Ok | Fail>,
    setSlotChoice: (moduleId, key, on) => call<Ok>("setSlotChoice", moduleId, key, on) as Promise<Ok | Fail>,
    getCustomEvents: () =>
      callOr<{ events: CustomEvent[]; hidden: string[] }>("getCustomEvents", { events: [], hidden: [] }, (v) =>
        isObject(v) && Array.isArray((v as { events?: unknown }).events) && Array.isArray((v as { hidden?: unknown }).hidden),
      ),
    saveCustomEvent: (event) => call("saveCustomEvent", event) as ReturnType<StudiDesktop["saveCustomEvent"]>,
    deleteCustomEvent: (id) => call<Ok>("deleteCustomEvent", id) as Promise<Ok | Fail>,
    setEventHidden: (key, hidden) => call<Ok>("setEventHidden", key, hidden) as Promise<Ok | Fail>,
    mensaThumb: async (url, size) => {
      const plugin = core();
      if (!plugin) return null;
      try {
        const res = await plugin.thumb({ url, size: size ?? "small" });
        return typeof res?.dataUrl === "string" ? res.dataUrl : null;
      } catch {
        return null;
      }
    },
    markSeen: async (fileIds) => {
      const res = await call<Ok>("markSeen", fileIds);
      return isFail(res) ? { ok: true } : res;
    },
    setNotifications: async (on) => {
      const res = await call<Ok>("setNotifications", on);
      return isFail(res) ? { ok: true } : res;
    },
    setLaunchAtLogin: async () => ({ ok: true }), // gibt es auf iOS nicht
    getCalendars: () => callOr("getCalendars", [], isArray),
    // Wie main.js: nach Kalender-Abo hinzufügen/entfernen gleich Fristen neu laden
    addCalendar: async (url, name) => {
      const res = (await call("addCalendar", url, name)) as Awaited<ReturnType<StudiDesktop["addCalendar"]>>;
      if (!isFail(res)) fireDataChanged();
      return res;
    },
    removeCalendar: async (id) => {
      const res = await call<Ok>("removeCalendar", id);
      fireDataChanged();
      return isFail(res) ? { ok: true } : res;
    },
    openIlias: async (url) => ({ ok: (await native((p) => p.openUrl({ url }))).ok }),
    // Kein App-Menü auf iOS. Befehle kommen nur vom Tipp auf eine Erinnerung (emitCommand).
    onCommand: (cb) => {
      commandListeners.add(cb);
      return () => {
        commandListeners.delete(cb);
      };
    },
    getDoneDeadlines: () => callOr<string[]>("getDoneDeadlines", [], isArray),
    setDeadlineDone: (id, done) => call<Ok>("setDeadlineDone", id, done) as Promise<Ok | Fail>,
    deviceInfo: async () => {
      const plugin = core();
      if (!plugin) return null;
      try {
        return await plugin.info();
      } catch {
        return null;
      }
    },
    // Optionale Bereiche: Uni-Postfach, Study ohne KI, Abgleich, sicherer Speicher. google, vpn, updates, places, mailtools fehlen bewusst.
    unimail: createUniMail(),
    study: createStudy(),
    sync: createSync(),
    secure: createSecure(),
    graph: createGraph(),
  };
}

/**
 * Demo-Modus für Apples App-Prüfung: Steht in localStorage „ordo.demo“ = "1", setzt installIosBackend()
 * kein window.studi. getDesktop() liefert dann null und die Oberfläche zeigt die Beispieldaten (mock-data.ts),
 * genau wie im Browser. Hier ist die einzige Stelle, die das entscheidet.
 */
export function iosDemoMode(): boolean {
  try {
    return window.localStorage.getItem("ordo.demo") === "1";
  } catch {
    return false;
  }
}

/** Ob gerade der Demo-Modus auf iPad/iPhone läuft (Beispieldaten statt echter Daten). */
export function inIosDemo(): boolean {
  return typeof window !== "undefined" && isIos() && iosDemoMode();
}

/** Demo-Modus starten oder beenden; die Oberfläche lädt neu und startet mit den passenden Daten. */
export function setIosDemo(on: boolean): void {
  try {
    if (on) window.localStorage.setItem("ordo.demo", "1");
    else window.localStorage.removeItem("ordo.demo");
  } catch {
    return;
  }
  window.location.reload();
}

let installed = false;

/**
 * Auf iPad/iPhone window.studi setzen (einmal). Ruft getDesktop() in desktop.ts beim ersten Zugriff auf,
 * also bevor app-store.ts oder sonst jemand die Daten liest. Auf dem Mac und im Browser tut es nichts.
 */
export function installIosBackend(): void {
  if (installed || typeof window === "undefined" || window.studi || !isIos()) return;
  installed = true;
  const backend = createIosBackend();
  // iPad oder iPhone genau wissen (für Texte wie „on this iPad“), auch im Demo-Modus
  void backend.deviceInfo().then((info) => setDeviceIdiom(info?.idiom));
  if (iosDemoMode()) return; // Demo für die App-Prüfung: Beispieldaten statt echter Daten (siehe oben)
  window.studi = backend;
  // Tipp auf eine Erinnerung öffnet „Today“ (wie die Mac-Mitteilung mit dem Befehl „week“)
  onReminderTap(() => emitCommand("week"));
  // Zurück in der App (z. B. nach einem Abruf im Hintergrund): gleich nachsehen statt bis zu 15 s warten
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && hasListeners()) schedulePoll(0);
  });
}

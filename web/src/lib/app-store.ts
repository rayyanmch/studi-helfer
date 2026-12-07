"use client";

// Eine Datenquelle für die ganze Oberfläche.
//
//   Im Browser (npm run dev ohne Electron): Beispieldaten aus mock-data.ts, wie bisher.
//   In der Mac-App (Electron):             echte Daten über window.studi (desktop.ts).
//   In der iPad-/iPhone-App (Capacitor):   ebenso über window.studi, das dort ios-backend.ts anlegt.
//
// Komponenten lesen mit useApp() und rufen die Aktionen unten auf. Sie müssen nicht wissen, woher
// die Daten kommen. Formen sind die aus mock-data.ts (Course, Deadline, …).
//
// In der Mac-App ist ein „Course“ hier ein **Modul**: Vorlesung + Übung + Übungsgruppe(n) zusammengefasst
// (desktop/lib/modules.js), mit Kurznamen („Mathe I“) und Dateien nach Art sortiert (Lecture slides …).

import { useEffect, useSyncExternalStore } from "react";
import * as mock from "./mock-data";
import type { ClassSlot, Course, CourseColor, CourseFile, CustomEvent, Deadline } from "./mock-data";
import { composeDeadlines, parseIso } from "./recurrence";
import {
  getDesktop,
  type DesktopCourse,
  type DesktopDeadline,
  type Fail,
  type IliasCourse,
  type MoodleStatus,
  type Ok,
  type SetupModule,
  type StudiDesktop,
  type SyncEvery,
  type SyncRunStatus,
  type SyncState,
} from "./desktop";
import { displayName } from "./names";
import { isIos } from "./platform";
import { inIosDemo } from "./ios-backend";
import { reminderItems, scheduleIosReminders } from "./reminders";
import { sync } from "./sync";
import { noteManualSync, noteRunSeen, startTelemetry, track, trackSyncRun } from "./telemetry";

export type Mode = "loading" | "demo" | "desktop";
export type Problem = "none" | "offline" | "loginExpired" | "courseFailed";
export type LoginOutcome = { ok: true } | { ok: false; reason: "wrong" | "offline" | "error"; message: string };

export type JobRowStatus = "waiting" | "running" | "done" | "failed";
export interface StoreJob {
  kind: "import" | "sync";
  running: boolean;
  stopped: boolean;
  etaSeconds: number | null; // Restzeit zum Zeitpunkt etaAt (ms)
  etaAt: number;
  rows: { id: string; moduleId: string | null; name: string; count: number; total: number; status: JobRowStatus }[];
}

export interface CalendarInfo {
  id: string;
  name: string;
  url: string;
  ok: boolean | null;
  error: string | null;
  count: number;
}

/** Woher die Kurse kommen: ILIAS (Uni Köln) und/oder Moodle (andere Hochschulen, docs/moodle/). */
export type CourseSource = "ilias" | "moodle";

export interface AppState {
  mode: Mode;
  user: string | null; // ILIAS-Kennung (null ohne ILIAS-Konto)
  loggedIn: boolean; // bei ILIAS angemeldet; für „überhaupt angemeldet“ signedIn() nehmen (auch nur Moodle)
  moodle: MoodleStatus | null; // nur wenn Moodle eingeschaltet ist (Anmeldeseite „Sign in with Moodle“)
  setupSources: CourseSource[]; // Quellen der gerade geladenen Kursliste (Einrichtung)
  configured: boolean;
  targetDir: string; // Anzeige, z. B. "~/Uni"
  targetPath: string | null; // absoluter Pfad
  courses: Course[]; // Module mit Dateien (Übersicht)
  setupCourses: Course[]; // Module zur Auswahl (Einrichtung)
  setupSelected: string[];
  setupStatus: "idle" | "loading" | "ready" | "error";
  setupError: string | null;
  deadlines: Deadline[]; // alles für Kalender und Listen: erkannte (ohne ausgeblendete) + eigene Termine
  autoDeadlines: Deadline[]; // erkannte Termine (ILIAS, Übungsblätter, Orga-Folien, Kalender-Abos)
  customEvents: CustomEvent[]; // selbst eingetragene Termine (mit Wiederholung)
  hiddenEvents: string[]; // ausgeblendete erkannte Termine (Id oder Serie)
  done: string[];
  digests: Record<string, string>;
  lastSync: string; // fertiger Text, z. B. "today, 9:41 AM"
  lastSyncAt: number | null;
  lastStatus: SyncRunStatus | null;
  failedCourseIds: string[]; // Modul-Ids, bei denen der letzte Sync scheiterte
  problem: Problem;
  iliasDown: boolean; // bei problem "offline": Internet ging, nur ILIAS antwortete nicht
  job: StoreJob | null;
  today: string; // "2026-11-20"
  schedule: { enabled: boolean; time: string; every: SyncEvery };
  notifications: boolean;
  launchAtLogin: boolean;
  calendars: CalendarInfo[];
}

const DEMO: AppState = {
  mode: "demo",
  user: "mmuster1",
  loggedIn: false,
  moodle: null,
  setupSources: ["ilias"],
  configured: false,
  targetDir: mock.TARGET_FOLDER,
  targetPath: null,
  courses: mock.courses,
  setupCourses: mock.courses,
  setupSelected: mock.courses.filter((c) => c.semester !== "past").map((c) => c.id),
  setupStatus: "ready",
  setupError: null,
  deadlines: mock.deadlines,
  autoDeadlines: mock.deadlines,
  customEvents: [],
  hiddenEvents: [],
  done: [],
  digests: mock.digests,
  lastSync: `today, ${mock.LAST_SYNC}`,
  lastSyncAt: null,
  lastStatus: "ok",
  failedCourseIds: [],
  problem: "none",
  iliasDown: false,
  job: null,
  today: mock.TODAY,
  schedule: { enabled: true, time: "07:00", every: "daily" },
  notifications: true,
  launchAtLogin: false,
  calendars: [],
};

/**
 * Demo-Modus auf dem iPad (App-Prüfung, „Look around with sample data“): Die Beispieldaten hängen an
 * mock.TODAY. Hier rücken alle Daten um ganze Wochen an die aktuelle Woche heran, damit die App heute
 * echt aussieht und Termine auf denselben Wochentagen bleiben (keine Vorlesung am Sonntag).
 */
function currentDemo(): AppState {
  const day = (iso: string) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
  const today = localIso();
  const weeks = Math.round((day(today) - day(mock.TODAY)) / (7 * 86_400_000));
  const shift = (iso: string) => new Date(day(iso) + weeks * 7 * 86_400_000).toISOString().slice(0, 10);
  const deadlines = mock.deadlines.map((d) => ({ ...d, date: shift(d.date) }));
  return { ...DEMO, deadlines, autoDeadlines: deadlines, today };
}

const INITIAL: AppState = { ...DEMO, mode: "loading" };

let state: AppState = INITIAL;

// Mitternacht: „today“ und „today, 23:54“ → „yesterday, 23:54“ weiterschalten, auch wenn die App die ganze Nacht offen ist
if (typeof window !== "undefined") {
  window.setInterval(() => {
    if (state.mode !== "desktop") return;
    const now = localIso();
    if (now !== state.today) set({ today: now, lastSync: lastSyncLabel(state.lastSyncAt ?? null) });
  }, 60_000);
}
const listeners = new Set<() => void>();

function set(patch: Partial<AppState>) {
  state = { ...state, ...patch };
  for (const l of listeners) l();
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

/** Aktueller Stand, neu gerendert bei jeder Änderung. */
export function useApp(): AppState {
  return useSyncExternalStore(subscribe, () => state, () => INITIAL);
}

/** Für Hilfsfunktionen außerhalb von Komponenten (z. B. Farben, „heute“). */
export const appStore = { get: () => state };

// ------------------------------------------------------------------ Menübefehle (⌘R, ⌘, …)

const commandListeners = new Set<(cmd: string) => void>();

/** Auf Befehle aus dem App-Menü reagieren („sync“, „settings“, „search“, „week“, „new“, „courses“). */
export function useCommand(handler: (cmd: string) => void) {
  useEffect(() => {
    commandListeners.add(handler);
    return () => {
      commandListeners.delete(handler);
    };
  }, [handler]);
}

// ------------------------------------------------------------------ Farben

const ORDER: CourseColor[] = ["blue", "orange", "green", "plum", "ochre", "teal", "rose", "indigo"];
let colorOrder: string[] = [];

/** Farbe eines Moduls: feste Reihenfolge nach den ausgewählten Modulen, damit Farben überall gleich bleiben. */
export function colorFor(id: string): CourseColor {
  if (state.mode !== "desktop") {
    const i = mock.courses.findIndex((c) => c.id === id);
    return ORDER[(i < 0 ? 0 : i) % ORDER.length];
  }
  let i = colorOrder.indexOf(id);
  if (i < 0) {
    colorOrder = [...colorOrder, id];
    i = colorOrder.length - 1;
  }
  return ORDER[i % ORDER.length];
}

export const COURSE_COLORS = ORDER;

// ------------------------------------------------------------------ Hilfen

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function localIso(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function tildePath(p: string | null): string {
  if (!p) return "~/Uni";
  // iPad/iPhone: …/Documents/Uni heißt in der Dateien-App „Ordo › Uni“
  if (isIos()) return p.replace(/^.*\/Documents(?=\/|$)/, "Ordo");
  return p.replace(/^\/Users\/[^/]+/, "~");
}

function lastSyncLabel(at: number | null): string {
  if (!at) return "not yet";
  const d = new Date(at);
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false }); // 24 Stunden wie überall in der App
  const days = Math.round((new Date(localIso()).getTime() - new Date(localIso(d)).getTime()) / 86_400_000);
  if (days === 0) return `today, ${time}`;
  if (days === 1) return `yesterday, ${time}`;
  return `${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time}`;
}

/** „about 3 min left“ – Restzeit lesbar, mit Rundung, damit die Zahl nicht zappelt. */
export function etaLabel(job: StoreJob | null, now = Date.now()): string | null {
  if (!job || !job.running) return null;
  if (job.etaSeconds == null) return "Estimating time…";
  const left = Math.max(0, job.etaSeconds - (now - job.etaAt) / 1000);
  if (left < 20) return "Almost done";
  if (left < 60) return "Less than a minute left";
  const min = Math.round(left / 60);
  if (min < 60) return `About ${min} min left`;
  const h = Math.floor(min / 60);
  return `About ${h} h ${min % 60} min left`;
}

// Kurzform nur für enge Stellen (Wochenstreifen, 4 Wochen). Der Name selbst (und damit der Ordner in ~/Uni) bleibt.
const ABBREVIATIONS: [RegExp, string][] = [
  [/\bSoftwaretechnik\b/i, "SE"],
  [/\bSoftware Engineering\b/i, "SE"],
];
function abbreviate(name: string): string {
  let n = name;
  for (const [re, short] of ABBREVIATIONS) n = n.replace(re, short);
  return n;
}

function toCourse(c: DesktopCourse): Course {
  return {
    id: c.id,
    name: c.name,
    short: c.renamed ? c.name : abbreviate(c.name), // selbst gewählter Name gilt überall
    fullName: c.fullName,
    renamed: c.renamed,
    lecturer: "",
    total: c.total,
    folder: c.folder,
    iliasUrl: c.iliasUrl,
    color: c.color ?? undefined,
    semester: c.semester === "past" ? "past" : "current",
    parts: c.parts.map((p) => ({ id: p.courseId, label: p.label })),
    slots: c.slots ?? [],
    credits: c.credits ?? null,
    folders: c.folders.map((f) => ({
      id: f.id,
      name: f.name,
      category: f.category,
      files: f.files.map(
        (x): CourseFile => ({
          id: x.id,
          name: x.name,
          kind: x.kind,
          size: x.size,
          updated: x.updated,
          isNew: x.isNew,
          path: x.path,
          part: x.part,
          where: x.where,
          modifiedAt: x.modifiedAt,
          shape: x.shape,
          changeNote: x.isChanged ? "Updated on ILIAS. Your old copy was kept." : undefined,
        }),
      ),
    })),
  };
}

function toSetupModule(m: SetupModule): Course {
  return {
    id: m.id,
    name: m.name,
    short: m.name,
    fullName: m.fullName,
    lecturer: "",
    total: 0,
    folders: [],
    semester: m.semester === "current" || m.selected ? "current" : "past",
    parts: m.parts.map((p) => ({ id: p.courseId, label: p.label })),
    note:
      m.parts.length > 1
        ? m.parts.map((p) => p.label).join(" · ")
        : m.fullName.replace(/[\s-]+/g, "").toLowerCase() !== m.name.replace(/[\s-]+/g, "").toLowerCase()
          ? m.fullName
          : m.parts[0]?.courseId.startsWith("grp-")
            ? "Group"
            : "Course",
  };
}

const OTHER_ID = "other";
const UNI_ID = "uni"; // Uni-Termine für alle (Semesterbeitrag, KLIPS-Belegung …, desktop/lib/uni-dates.js)

function toDeadline(d: DesktopDeadline): Deadline {
  // In der Oberfläche heißt source „wo“: Raum bei Terminen/Klausuren, Datei bei Fristen aus Übungsblättern.
  const fromFile = d.file ? `Found in “${displayName(d.file.split("/").pop() ?? "")}”` : undefined; // „Found in “0 Folien”“: klar eine Datei
  const source =
    d.location ??
    (d.category === "uni" ? "Found in “University dates”" : d.category === "sheet" || d.category === "ai" || d.category === "schedule" ? fromFile : undefined);
  // ILIAS-Sitzungen einer Reihe („ISM - Vorlesung“, jeden Donnerstag 10:00) lassen sich zusammen ausblenden
  const seriesId =
    d.category === "session" ? `sess|${d.moduleId ?? OTHER_ID}|${d.title.toLowerCase()}|${new Date(`${d.date}T12:00:00`).getDay()}|${d.time.match(/\d{1,2}:\d{2}/)?.[0] ?? d.time}` : undefined;
  const title = d.kind === "klausur" ? examTitle(d.title) : tidyTitle(d.title); // nur Anzeige, die Id bleibt
  return {
    id: d.id,
    courseId: d.category === "uni" ? UNI_ID : d.moduleId ?? OTHER_ID,
    title,
    date: d.date,
    time: d.time,
    kind: d.kind,
    source,
    seriesId,
    location: d.location ?? undefined,
    file: d.file,
    url: d.url,
  };
}

/** „!!! Virtuell!!! ISM - Übung“ → „ISM - Übung (online)“: Ausrufezeichen-Hinweise aus ILIAS lesbar machen. */
function tidyTitle(title: string): string {
  const online = /!{2,}\s*(?:virtuell|virtual|online)\s*!*/i.test(title);
  const clean = title.replace(/!{2,}\s*(?:virtuell|virtual|online|hybrid)?\s*!*/gi, " ").replace(/\s{2,}/g, " ").trim();
  return clean ? (online ? `${clean} (online)` : clean) : title;
}

const ORDINAL: Record<string, string> = { first: "1st", second: "2nd", third: "3rd" };
/** „1st date“, „First exam“, „Exam (2nd date)“ → „Exam · 1st date“; allein sagten sie nicht, dass es um die Klausur geht. */
function examTitle(title: string): string {
  const m = title.trim().match(/^(?:exam\s*\(\s*)?(first|second|third|\d+(?:st|nd|rd|th))\s+(?:date|exam|attempt)\s*\)?$/i);
  if (!m) return title;
  return `Exam · ${ORDINAL[m[1].toLowerCase()] ?? m[1].toLowerCase()} date`;
}

/** Kalender neu zusammensetzen (erkannte − ausgeblendete + eigene Termine), Sammelmodul „Other“ und Digest anpassen. */
function applyCalendar(patch: Partial<Pick<AppState, "autoDeadlines" | "customEvents" | "hiddenEvents" | "done">> = {}) {
  const next = { ...state, ...patch };
  const list = composeDeadlines(next.autoDeadlines, next.customEvents, next.hiddenEvents, parseIso(next.today || localIso()));
  // Termine ohne passendes Modul (Kalender-Abo, eigene ohne Kurs) landen unter „Other“
  const hasOther = list.some((x) => x.courseId === OTHER_ID);
  const hasUni = list.some((x) => x.courseId === UNI_ID);
  const courses = next.courses.filter((c) => c.id !== OTHER_ID && c.id !== UNI_ID);
  if (hasOther) courses.push({ id: OTHER_ID, name: "Other", short: "Other", lecturer: "", total: 0, folders: [], color: "indigo", semester: "current" });
  if (hasUni) courses.push({ id: UNI_ID, name: "University", short: "Uni", lecturer: "", total: 0, folders: [], color: "indigo", semester: "current" });
  set({ ...patch, courses, deadlines: list, digests: buildDigests(courses, list, next.done, next.today || localIso()) });
}

/** Kurze Zusammenfassung pro Modul ohne KI: neue/geänderte Dateien und die nächste Frist. */
function buildDigests(courses: Course[], deadlines: Deadline[], done: string[], today: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const c of courses) {
    const files = c.folders.flatMap((f) => f.files);
    const fresh = files.filter((f) => f.isNew).length;
    const changed = files.filter((f) => f.changeNote).length;
    const next = deadlines
      .filter((d) => d.courseId === c.id && d.kind !== "termin" && d.date >= today && !done.includes(d.id))
      .sort((a, b) => a.date.localeCompare(b.date))[0];
    const parts: string[] = [];
    if (fresh) parts.push(`${fresh} new ${fresh === 1 ? "file" : "files"}`);
    if (changed) parts.push(`${changed} updated`);
    let text = parts.length ? `${parts.join(", ")}.` : "";
    if (next) {
      const d = new Date(`${next.date}T12:00:00`);
      const days = Math.round((d.getTime() - new Date(`${today}T12:00:00`).getTime()) / 86_400_000);
      const when =
        days === 0 ? "today" : days === 1 ? "tomorrow" : days < 7 ? WEEKDAYS[d.getDay()] : d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
      const time = next.time === "all day" ? "" : ` ${next.time}`;
      const label = next.kind === "klausur" ? (/^exam\b/i.test(next.title) ? next.title : `Exam: ${next.title}`) : `Next up: ${next.title}`;
      text += `${text ? " " : ""}${label}, ${when}${time}.`;
    }
    if (text) out[c.id] = text;
  }
  return out;
}

function api(): StudiDesktop {
  const d = getDesktop();
  if (!d) throw new Error("Not running in the desktop app");
  return d;
}

// ------------------------------------------------------------------ Laden

let started = false;
let courseToModule = new Map<string, { moduleId: string; label: string; name: string }>();

/** Einmal beim Start aufrufen (AppShell). Erkennt Browser oder Mac-App und lädt die Daten. */
export async function initApp() {
  if (started) return;
  started = true;
  const desktop = getDesktop();
  if (!desktop) {
    set(inIosDemo() ? currentDemo() : { ...DEMO });
    return;
  }
  // Beispieldaten verwerfen, bevor echte Daten kommen (sonst zeigt die Einrichtung Beispielkurse).
  set({
    user: null,
    courses: [],
    setupCourses: [],
    setupSelected: [],
    setupStatus: "idle",
    deadlines: [],
    autoDeadlines: [],
    customEvents: [],
    hiddenEvents: [],
    digests: {},
    done: [],
    job: null,
  });
  desktop.onSyncState(onSyncState);
  desktop.onDeadlinesChanged(() => void refreshDeadlines());
  desktop.onFilesChanged?.(() => void refresh());
  desktop.onCommand((cmd) => {
    for (const l of commandListeners) l(cmd);
  });
  // Abgleich hat Daten von einem anderen Gerät geschrieben (lib/sync): betroffene Daten neu laden
  window.addEventListener("studi:synced", (e) => {
    const changed = new Set((e as Event & { detail?: { collections?: string[] } }).detail?.collections ?? []);
    if (["slot", "module", "calendar", "seen"].some((c) => changed.has(c))) void refresh();
    else if (["done", "event", "hidden"].some((c) => changed.has(c))) void refreshDeadlines();
  });
  await refresh();
  const sync = await desktop.getSyncState();
  onSyncState(sync);
  set({ mode: "desktop" });
  startTelemetry(); // Nutzungsstatistik: tut ohne Einwilligung nichts
}

/** Alles neu laden (Status, Dateien, Fristen, Einstellungen). */
export async function refresh() {
  const d = api();
  const [status, files, runs, calendars] = await Promise.all([d.getStatus(), d.getFiles(), d.getRuns(1), d.getCalendars()]);
  const courses = files.map(toCourse);
  colorOrder = courses.map((c) => c.id);
  courseToModule = new Map(
    files.flatMap((m) => m.parts.map((p) => [p.courseId, { moduleId: m.id, label: p.label, name: m.name }] as const)),
  );
  const last = runs[runs.length - 1];
  trackSyncRun(last); // Statistik (nur mit Einwilligung, je Abruf einmal)
  const failed = last
    ? [
        ...new Set(
          Object.entries(last.courses ?? {})
            .filter(([, c]) => c.status === "error")
            .map(([id]) => courseToModule.get(id)?.moduleId ?? id),
        ),
      ]
    : [];
  const lastStatus = status.lastSync?.status ?? null;
  // Nur Moodle: Fehler eines Laufs von vor der neuen Anmeldung zählen nicht mehr
  if (!status.loggedIn && last && last.start * 1000 < moodleSignedInAt()) failed.length = 0;
  // Nur Moodle (ohne ILIAS-Konto): Moodle-Anmeldung abgelaufen = „Signed out“ wie bei ILIAS, Knopf führt zur
  // Moodle-Anmeldung. Mit ILIAS-Konto bleibt es „course not updated“, damit ILIAS weiter abgerufen werden kann.
  // Läufe von vor einer neuen Anmeldung zählen nicht (ein kurzer Abruf danach kann fertig sein, bevor die Oberfläche
  // ihn als laufend sieht; dann käme kein refresh und „Signed out“ bliebe stehen).
  const moodleExpired =
    !status.loggedIn && Boolean(status.moodle?.signedIn) && Boolean(last?.moodleLogin) && (last?.start ?? 0) * 1000 >= moodleSignedInAt();
  const problem: Problem =
    lastStatus === "offline"
      ? "offline"
      : lastStatus === "login" || moodleExpired
        ? "loginExpired"
        : failed.length
          ? "courseFailed"
          : "none";
  set({
    user: status.username,
    loggedIn: status.loggedIn,
    moodle: status.moodle ?? null,
    configured: status.configured,
    targetPath: status.targetDir ?? status.defaultTargetDir,
    targetDir: tildePath(status.targetDir ?? status.defaultTargetDir),
    courses,
    lastSync: lastSyncLabel(status.lastSync?.at ?? null),
    lastSyncAt: status.lastSync?.at ?? null,
    lastStatus,
    failedCourseIds: failed,
    problem,
    iliasDown: problem === "offline" && Boolean(status.lastSync?.iliasDown),
    today: localIso(),
    schedule: { enabled: status.schedule.enabled, time: status.schedule.time, every: status.schedule.every ?? "daily" },
    notifications: status.notifications,
    launchAtLogin: status.launchAtLogin,
    calendars,
  });
  try {
    await refreshDeadlines();
  } catch (e) {
    // Fristen kaputt? Die App öffnet trotzdem (mit Dateien), statt leer zu bleiben.
    console.error("[deadlines]", e);
    track("error", { area: "deadlines", code: "refresh" });
  }
}

export async function refreshDeadlines() {
  const d = api();
  const [{ deadlines }, done, custom] = await Promise.all([
    d.getDeadlines(),
    d.getDoneDeadlines(),
    d.getCustomEvents ? d.getCustomEvents() : Promise.resolve({ events: [], hidden: [] }),
  ]);
  rawDeadlines = deadlines;
  // in Moodle Abgegebenes zählt als erledigt (getDeadlines setzt `done` dafür; die Haken kommen sonst nur aus der Liste)
  const submitted = deadlines.filter((x) => x.submitted === true).map((x) => x.id);
  const allDone = submitted.length ? [...new Set([...done, ...submitted])] : done;
  applyCalendar({ autoDeadlines: deadlines.map(toDeadline), done: allDone, customEvents: custom.events, hiddenEvents: custom.hidden });
  planReminders();
}

// ------------------------------------------------------------------ Erinnerungen (nur iPad/iPhone)
// Auf dem Mac prüft Electron jede Minute selbst (desktop/lib/reminders.js). Auf iOS plant die App sie nach
// jeder Änderung an Fristen, Haken, eigenen Terminen oder dem Schalter „Notifications“ bei iOS vor.

let rawDeadlines: DesktopDeadline[] = []; // so, wie getDeadlines() sie liefert (Titel unverändert wie auf dem Mac)
let reminderTimer: ReturnType<typeof setTimeout> | null = null;

function planReminders() {
  if (!isIos()) return;
  if (reminderTimer) clearTimeout(reminderTimer);
  reminderTimer = setTimeout(() => {
    reminderTimer = null;
    const items = reminderItems({
      deadlines: rawDeadlines,
      done: state.done,
      events: state.customEvents,
      hidden: state.hiddenEvents,
      moduleName: (id) => state.courses.find((c) => c.id === id)?.name,
    });
    void scheduleIosReminders(items, state.loggedIn && state.notifications);
  }, 400);
}

// ------------------------------------------------------------------ Eigene Termine, Kalender bearbeiten

/** Eigenen Termin anlegen oder ändern. Im Browser nur im Speicher. */
export async function saveEvent(ev: CustomEvent): Promise<{ ok: boolean; message?: string }> {
  const before = state.customEvents;
  const exists = before.some((e) => e.id === ev.id);
  applyCalendar({ customEvents: exists ? before.map((e) => (e.id === ev.id ? ev : e)) : [...before, ev] });
  if (state.mode !== "desktop") return { ok: true };
  const res = await api().saveCustomEvent(ev);
  if (!res.ok) {
    applyCalendar({ customEvents: before });
    return { ok: false, message: res.message };
  }
  applyCalendar({ customEvents: state.customEvents.map((e) => (e.id === ev.id ? res.event : e)) });
  planReminders();
  sync.kick();
  return { ok: true };
}

export async function deleteEvent(id: string) {
  applyCalendar({ customEvents: state.customEvents.filter((e) => e.id !== id) });
  planReminders();
  if (state.mode === "desktop") await api().deleteCustomEvent(id);
  sync.kick();
}

/** Nur einen Tag eines wiederkehrenden eigenen Termins auslassen. */
export async function skipOccurrence(id: string, day: string) {
  const ev = state.customEvents.find((e) => e.id === id);
  if (ev) await saveEvent({ ...ev, exceptions: [...new Set([...ev.exceptions, day])] });
}

/** Erkannten Termin (Id) oder ganze Serie ausblenden bzw. wieder zeigen; "*" zeigt alle wieder. */
export async function hideEvent(key: string, hidden = true) {
  const set0 = new Set(state.hiddenEvents);
  if (key === "*") set0.clear();
  else if (hidden) set0.add(key);
  else set0.delete(key);
  applyCalendar({ hiddenEvents: [...set0] });
  planReminders();
  if (state.mode === "desktop") await api().setEventHidden(key, hidden);
  sync.kick();
}

/** Module, die in der Kursübersicht erscheinen (ohne Sammelmodul „Other“). */
export function realCourses(courses: Course[]) {
  return courses.filter((c) => c.id !== OTHER_ID && c.id !== UNI_ID);
}

// ------------------------------------------------------------------ Sync-Fortschritt

let importing = false;

function rowName(courseId: string, title: string) {
  const m = courseToModule.get(courseId);
  if (m) return m.label && m.label !== "Course" ? `${m.name} · ${m.label}` : m.name;
  return title.replace(/^\s*\[[^\]]*\]\s*/, "");
}

let doneCount = 0;
let refreshTimer: ReturnType<typeof setTimeout> | null = null;

let lastEndSeen: number | null = null; // Ende des letzten bekannten Laufs (Sekunden), siehe onSyncState

function onSyncState(s: SyncState) {
  const prev = state.job;
  if (s.running) {
    noteRunSeen(s.startedAt); // Statistik: „auto“ statt „background“
    // Sobald ein Kurs fertig ist, seine Dateien schon zeigen (nicht erst am Ende)
    const finished = Object.values(s.courses ?? {}).filter((c) => c.status === "done").length;
    if (finished > doneCount && !refreshTimer) {
      refreshTimer = setTimeout(() => {
        refreshTimer = null;
        void refresh();
      }, 800);
    }
    doneCount = finished;
    const rows = (s.order ?? []).map((id) => {
      const c = s.courses?.[id];
      const status: JobRowStatus =
        c?.status === "running" ? "running" : c?.status === "done" ? "done" : c?.status === "error" ? "failed" : "waiting";
      return {
        id,
        moduleId: courseToModule.get(id)?.moduleId ?? null,
        name: rowName(id, c?.title ?? id),
        count: c?.added ?? 0,
        total: 0,
        status,
      };
    });
    // Erster Import: alle Kurse werden zum ersten Mal geladen
    const first = importing || (s.initialCourses?.length ?? 0) >= Math.max(1, (s.order?.length ?? 0) / 2);
    set({
      job: {
        kind: first ? "import" : "sync",
        running: true,
        stopped: false,
        etaSeconds: s.etaSeconds ?? null,
        etaAt: (s.etaAt ?? Date.now() / 1000) * 1000,
        rows,
      },
    });
    return;
  }
  // Ein sehr kurzer Lauf (z. B. Moodle-Anmeldung abgelaufen, nichts zu laden) kann vorbei sein, bevor die Oberfläche
  // ihn als laufend sieht: dann trotzdem neu laden, sobald ein neues Ende gemeldet wird.
  const ended = s.lastEnd ?? 0;
  const newEnd = lastEndSeen !== null && ended > lastEndSeen;
  if (lastEndSeen === null || ended > lastEndSeen) lastEndSeen = ended;
  if (!prev?.running && newEnd) {
    void refresh();
    return;
  }
  if (prev?.running) {
    // Gerade fertig geworden: letzten Stand behalten, Daten neu laden.
    const stopped = s.lastStatus === "cancelled";
    const rows = prev.rows.map((r) => ({
      ...r,
      status: (r.status === "running" || r.status === "waiting" ? (stopped ? "waiting" : "done") : r.status) as JobRowStatus,
    }));
    importing = false;
    doneCount = 0;
    set({ job: { ...prev, running: false, stopped, etaSeconds: 0, rows } });
    void refresh();
  }
}

// ------------------------------------------------------------------ Aktionen

/** Nach einer Anmeldung (auch anderes Konto) die Kursliste der Einrichtung neu holen statt eine alte zu zeigen. */
function resetSetup() {
  setupLists = {};
  setupModules = [];
  set({ setupStatus: "idle", setupCourses: [], setupSelected: [], setupError: null });
}

export async function login(username: string, password: string): Promise<LoginOutcome> {
  const res = await api().login(username, password);
  if (res.ok) {
    resetSetup();
    await refresh();
    return { ok: true };
  }
  const reason = res.code === "wrong_password" ? "wrong" : res.code === "unreachable" ? "offline" : "error";
  return { ok: false, reason, message: res.message };
}

// ------------------------------------------------------------------ Nur Moodle (andere Hochschulen, docs/moodle/)

/** Überhaupt angemeldet: bei ILIAS oder, ohne ILIAS-Konto, bei Moodle. */
export function signedIn(s: AppState): boolean {
  return s.loggedIn || Boolean(s.moodle?.signedIn);
}

/** Nur Moodle, kein ILIAS-Konto (z. B. TH Köln): Texte sagen dann „Moodle“ statt „ILIAS“. */
export function moodleOnly(s: AppState): boolean {
  return !s.loggedIn && Boolean(s.moodle?.signedIn);
}

/** Name der Lernplattform für Texte: „Moodle“ bei reinen Moodle-Nutzern, sonst „ILIAS“. */
export function lmsName(s: AppState = state): "ILIAS" | "Moodle" {
  return moodleOnly(s) ? "Moodle" : "ILIAS";
}

/** Die Anmeldeseite bietet Moodle an: nur in der Mac-App ab dieser Fassung (iPad: M7, docs/moodle/STATUS.md). */
export function moodleAvailable(): boolean {
  return !isIos() && typeof getDesktop()?.moodleEnable === "function";
}

export interface MoodleSite {
  url: string;
  login: "password" | "sso";
  siteName: string;
  providers: string[];
}

const SITE_KEY = "studi.moodleSite"; // Name der Seite für Anzeigen (nur dieses Gerät, keine Nutzerentscheidung)

/** Host der Moodle-Adresse ohne „www.“, z. B. „moodle.uni-example.de“. */
export function moodleHost(url: string | null | undefined): string {
  try {
    return url ? new URL(url).host.replace(/^www\./, "") : "";
  } catch {
    return "";
  }
}

/** Name der Moodle-Seite (gemerkt bei der Anmeldung), sonst der Host. */
export function moodleSiteName(url: string | null | undefined): string {
  try {
    const saved = JSON.parse(localStorage.getItem(SITE_KEY) ?? "null") as { url?: unknown; name?: unknown } | null;
    if (saved && saved.url === url && typeof saved.name === "string" && saved.name.trim()) return saved.name.trim();
  } catch {
    // kein localStorage: Host
  }
  return moodleHost(url);
}

const SIGNED_IN_KEY = "studi.moodleSignedInAt"; // Zeitpunkt der letzten Moodle-Anmeldung (ms), nur dieses Gerät

function moodleSignedInAt(): number {
  try {
    return Number(localStorage.getItem(SIGNED_IN_KEY)) || 0;
  } catch {
    return 0;
  }
}

const UNSUPPORTED: Fail = { ok: false, code: "unsupported", message: "Moodle isn't available in this version of Ordo." };

/** Schritt 1 der Moodle-Anmeldung: Moodle einschalten und die Adresse prüfen (öffentliche Abfrage, ohne Konto). */
export async function moodleCheckSite(url: string): Promise<({ ok: true } & MoodleSite) | Fail> {
  const d = api();
  if (!d.moodleEnable || !d.moodleCheck) return UNSUPPORTED;
  const on = await d.moodleEnable();
  if (!on.ok) return on;
  const res = await d.moodleCheck(url.trim());
  if (!res.ok) return res;
  try {
    localStorage.setItem(SITE_KEY, JSON.stringify({ url: res.url, name: res.siteName }));
  } catch {
    // nur Anzeige
  }
  return res;
}

/**
 * Schritt 2: mit Passwort oder über die Seite der Hochschule (SSO-Fenster) anmelden. Passwort und Token gehen nur an
 * den Hintergrundteil (Schlüsselbund „Ordo Moodle“). War Ordo schon eingerichtet (wieder anmelden nach Ablauf), gleich
 * abrufen, sonst bliebe „Signed out“ bis zum nächsten Abruf stehen.
 */
export async function moodleSignIn(site: MoodleSite, how: { username: string; password: string } | "sso"): Promise<Ok | Fail> {
  const d = api();
  const res = how === "sso" ? await d.moodleSsoLogin?.(site.url) : await d.moodleLogin?.(site.url, how.username, how.password);
  if (!res) return UNSUPPORTED;
  if (!res.ok) {
    if (res.code !== "cancelled") track("error", { area: "moodle", code: res.code });
    return res;
  }
  try {
    localStorage.setItem(SIGNED_IN_KEY, String(Date.now()));
  } catch {
    // ohne localStorage bleibt „Signed out“ bis zum Ende des nächsten Abrufs
  }
  const wasConfigured = state.configured;
  resetSetup();
  await refresh();
  if (wasConfigured && state.configured) {
    noteManualSync();
    await d.startSync();
  }
  return { ok: true };
}

export async function logout(): Promise<{ ok: boolean }> {
  if (state.mode !== "desktop") return { ok: true };
  const d = api();
  await d.logout();
  // Moodle mit abmelden (Schlüssel weg, Kurse und Dateien bleiben). Während eines Abrufs geht das nicht (dessen stille
  // Neuanmeldung legte den Schlüssel gleich wieder an): erst stoppen, kurz warten, dann noch einmal.
  let moodleOut = true;
  if (state.moodle?.signedIn && d.moodleLogout) {
    let res = await d.moodleLogout();
    if (!res.ok && res.code === "busy") {
      await d.cancelSync();
      for (let i = 0; i < 120 && (await d.getSyncState()).running; i++) await new Promise((r) => setTimeout(r, 250));
      res = await d.moodleLogout();
    }
    if (!res.ok) console.error("[moodle] logout", res.code);
    moodleOut = res.ok;
  }
  setupLists = {};
  setupModules = [];
  set({
    loggedIn: false,
    user: null,
    // Moodle nur als abgemeldet zeigen, wenn es geklappt hat (sonst wäre man nach dem Neustart still wieder angemeldet)
    moodle: state.moodle && moodleOut ? { ...state.moodle, signedIn: false, login: null } : state.moodle,
    configured: false,
    setupStatus: "idle",
    setupCourses: [],
    setupSelected: [],
  });
  planReminders(); // iPad/iPhone: abgemeldet = keine Erinnerungen mehr
  return { ok: moodleOut };
}

let setupModules: SetupModule[] = [];
let setupLists: Partial<Record<CourseSource, IliasCourse[]>> = {}; // Kurse je Quelle, wie sie listCourses/moodleCourses lieferten

/** Kurse für die Einrichtung live holen: von ILIAS (mit ILIAS-Konto) und/oder Moodle (mit Moodle-Konto). */
export async function loadSetupCourses() {
  if (getDesktop() === null || state.setupStatus === "loading") return;
  const d = api();
  // Ohne Moodle-Konto genau wie bisher: nur ILIAS
  const wanted: CourseSource[] = [];
  if (state.loggedIn || !state.moodle?.signedIn) wanted.push("ilias");
  if (state.moodle?.signedIn && d.moodleCourses) wanted.push("moodle");
  set({ setupStatus: "loading", setupError: null, setupSources: wanted });
  const results = await Promise.all(wanted.map((s) => (s === "moodle" && d.moodleCourses ? d.moodleCourses() : d.listCourses())));
  const failed = results.filter((r): r is Fail => !r.ok);
  for (const f of failed) track("error", { area: "setup", code: f.code });
  if (failed.length === results.length) {
    set({ setupStatus: "error", setupError: failed[0]?.message ?? "Could not load your courses." });
    return;
  }
  // Eine Quelle gescheitert (z. B. Moodle-Anmeldung abgelaufen), die andere geladen: die geladene einrichten,
  // die andere bleibt beim Speichern unberührt (saveSetup je Quelle); Hinweis über der Liste.
  setupLists = {};
  const modules: SetupModule[] = [];
  const loaded: CourseSource[] = [];
  results.forEach((r, i) => {
    if (!r.ok) return;
    setupLists[wanted[i]] = r.courses;
    loaded.push(wanted[i]);
    modules.push(...r.modules);
  });
  setupModules = modules;
  const miss = results.findIndex((r) => !r.ok);
  set({
    setupSources: loaded,
    setupError: miss >= 0 ? `${wanted[miss] === "moodle" ? "Moodle" : "ILIAS"}: ${(results[miss] as Fail).message}` : null,
    setupStatus: "ready",
    setupCourses: modules.map(toSetupModule),
    setupSelected: modules.filter((m) => m.selected || (state.courses.length === 0 && m.suggested)).map((m) => m.id),
  });
}

export function setSetupSelected(ids: string[]) {
  set({ setupSelected: ids });
}

export async function chooseFolder() {
  if (state.mode !== "desktop") return;
  const dir = await api().chooseFolder();
  if (dir) set({ targetPath: dir, targetDir: tildePath(dir) });
}

/** Auswahl speichern und den ersten Import (bzw. nach Kursänderung einen Sync) starten. */
export async function startImport(videos: boolean): Promise<{ ok: boolean; message?: string }> {
  if (state.mode !== "desktop") return { ok: true };
  // Sicherung: ohne frisch geladene Kurse jeder Quelle nie speichern (würde die Auswahl leeren).
  const sources = state.setupSources.filter((s) => setupLists[s]);
  if (sources.length === 0 || sources.length !== state.setupSources.length || setupModules.length === 0) {
    return { ok: false, message: "Courses are still loading. Please wait a moment." };
  }
  const d = api();
  const chosen = new Set(state.setupSelected);
  const selectedCourses = new Set(setupModules.filter((m) => chosen.has(m.id)).flatMap((m) => m.parts.map((p) => p.courseId)));
  // Jede Quelle für sich speichern; die Kurse der anderen bleiben dabei stehen (desktop/lib/setup.js saveSetup).
  for (const source of sources) {
    const saved = await d.saveSetup({
      targetDir: state.targetPath ?? undefined,
      ...(source === "moodle" ? { source } : {}), // ILIAS wie bisher ohne „source“
      courses: (setupLists[source] ?? []).map((c) => ({
        id: c.id,
        kind: c.kind,
        refId: c.refId,
        title: c.title,
        semester: c.semester,
        parent: c.parent,
        selected: selectedCourses.has(c.id),
        videos: source === "ilias" && selectedCourses.has(c.id) && videos, // Videos gibt es nur bei ILIAS als eigene Wahl
      })),
    });
    if (!saved.ok) return { ok: false, message: saved.message };
  }
  sync.kick();
  importing = state.courses.filter((c) => c.id !== OTHER_ID && c.id !== UNI_ID).length === 0;
  await refresh();
  noteManualSync();
  const started = await d.startSync();
  return started.ok || started.code === "busy" ? { ok: true } : { ok: false, message: started.message };
}

export async function syncNow() {
  if (state.mode !== "desktop") return;
  noteManualSync();
  await api().startSync();
}

export async function cancelSync() {
  if (state.mode !== "desktop") return;
  await api().cancelSync();
}

export function dismissJob() {
  set({ job: null });
}

export async function toggleDone(id: string) {
  if (state.mode !== "desktop") return;
  if (rawDeadlines.some((x) => x.id === id && x.submitted === true)) return; // in Moodle abgegeben: bleibt erledigt
  const isDone = state.done.includes(id);
  const done = isDone ? state.done.filter((x) => x !== id) : [...state.done, id];
  set({ done, digests: buildDigests(state.courses, state.deadlines, done, state.today) });
  planReminders();
  const res = await api().setDeadlineDone(id, !isDone);
  if (!res.ok) await refreshDeadlines();
  sync.kick();
}

/** Dateien als gesehen markieren (sofort in der Oberfläche, dann gespeichert). */
export async function markSeen(ids: string[]) {
  if (state.mode !== "desktop" || ids.length === 0) return;
  const set_ = new Set(ids);
  const courses = state.courses.map((c) => ({
    ...c,
    folders: c.folders.map((f) => ({
      ...f,
      files: f.files.map((x) => (set_.has(x.id) ? { ...x, isNew: false, changeNote: undefined } : x)),
    })),
  }));
  set({ courses, digests: buildDigests(courses, state.deadlines, state.done, state.today) });
  await api().markSeen(ids);
  sync.kick();
}

export function openFile(path?: string, id?: string) {
  if (state.mode !== "desktop" || !path) return;
  void api().openFile(path);
  if (id) void markSeen([id]);
}

export function revealFile(path?: string) {
  if (state.mode === "desktop" && path) void api().revealFile(path);
}

export function openIlias(url?: string | null) {
  if (state.mode === "desktop" && url) void api().openIlias(url);
}

export async function renameModule(id: string, name: string): Promise<{ ok: boolean; message?: string }> {
  if (state.mode !== "desktop") return { ok: true };
  // Sofort anzeigen, dann speichern (Ordner wird im Hintergrund mit umbenannt)
  const clean = name.replace(/\s+/g, " ").trim();
  set({ courses: state.courses.map((c) => (c.id === id ? { ...c, name: clean || c.name, short: clean || c.short, renamed: Boolean(clean) } : c)) });
  const res = await api().renameModule(id, clean);
  sync.kick();
  await refresh();
  return res.ok ? { ok: true } : { ok: false, message: res.message };
}

export async function setModuleColor(id: string, color: CourseColor | null) {
  if (state.mode !== "desktop") return;
  set({ courses: state.courses.map((c) => (c.id === id ? { ...c, color: color ?? undefined } : c)) });
  await api().setModuleColor(id, color);
  sync.kick();
}

/** Wahltermin als eigenen markieren: erscheint dann jede Woche im Kalender. */
export async function chooseSlot(moduleId: string, key: string, on: boolean) {
  const picked: ClassSlot["state"] = on ? "chosen" : "option";
  set({
    courses: state.courses.map((c) => (c.id === moduleId ? { ...c, slots: (c.slots ?? []).map((s) => (s.key === key ? { ...s, state: picked } : s)) } : c)),
  });
  if (state.mode !== "desktop") return;
  await api().setSlotChoice(moduleId, key, on);
  sync.kick();
  await Promise.all([refresh(), refreshDeadlines()]);
}

export async function setSchedule(enabled: boolean, time: string, every: SyncEvery = state.schedule.every) {
  if (state.mode !== "desktop") return { ok: true };
  set({ schedule: { enabled, time, every } });
  const res = await api().setSchedule({ enabled, time, every });
  if (!res.ok) await refresh();
  return res;
}

export async function setNotifications(on: boolean) {
  if (state.mode !== "desktop") return;
  set({ notifications: on });
  planReminders();
  await api().setNotifications(on);
}

export async function setLaunchAtLogin(on: boolean) {
  if (state.mode !== "desktop") return;
  set({ launchAtLogin: on });
  await api().setLaunchAtLogin(on);
}

export async function addCalendar(url: string, name: string): Promise<{ ok: boolean; message?: string; count?: number }> {
  if (state.mode !== "desktop") return { ok: false, message: "Only in the Mac app." };
  const res = await api().addCalendar(url, name);
  sync.kick();
  set({ calendars: await api().getCalendars() });
  await refreshDeadlines();
  return res.ok ? { ok: true, count: res.count } : { ok: false, message: res.message };
}

export async function removeCalendar(id: string) {
  if (state.mode !== "desktop") return;
  set({ calendars: state.calendars.filter((c) => c.id !== id) });
  await api().removeCalendar(id);
  sync.kick();
  await refreshDeadlines();
}

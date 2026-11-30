// Erinnerungen an Abgaben und Klausuren: dieselben Regeln wie auf dem Mac (desktop/lib/reminders.js,
// Quelle der Wahrheit; Gleichheit prüft web/scripts/reminders-parity.mjs).
//   Abgabe:  am Vortag 18:00 („Due tomorrow“) und 3 Stunden vorher („Due in 3 hours“, nur mit Uhrzeit),
//            Uni-Termine wie der Semesterbeitrag zusätzlich eine Woche vorher 09:00.
//   Klausur: 7 Tage vorher 09:00 und am Vortag 18:00.
//
// Mac: Electron prüft jede Minute, was fällig ist, und zeigt es (nur solange die App läuft).
// iPad/iPhone: Es gibt keinen Hintergrund-Takt. Stattdessen plant die App nach jedem Laden der Fristen alle
// Erinnerungen der nächsten 14 Tage bei iOS ein (LocalNotifications); iOS zeigt sie auch, wenn die App zu ist.
// Was zur selben Zeit fällig ist, kommt wie auf dem Mac höchstens zu zweit einzeln, sonst als Sammelmeldung.

import { capPlugin, isIos } from "./platform";

const HOUR = 3600_000;
const DAY = 24 * HOUR;
const GRACE = 6 * HOUR;

/** Eine Frist für die Erinnerungen (Form wie reminderItems() in desktop/main.js). */
export interface ReminderItem {
  id: string;
  kind: string; // "abgabe" | "klausur" (andere werden übergangen)
  title: string;
  date: string; // "2026-11-23"
  time?: string; // "by 23:55", "12:00–13:30", "all day" …
  course?: string; // Modulname
  early?: boolean; // Uni-Termin: zusätzlich eine Woche vorher
}

export interface Reminder {
  key: string; // "<Frist-Id>|1d" usw.
  fireAt: number; // ms
  until: number; // Frist bzw. Klausurbeginn (ms): danach nie mehr erinnern
  title: string;
  body: string;
}

/** Datum (YYYY-MM-DD) + Uhrzeit (HH:MM, auch 24:00) in Ortszeit als Millisekunden. */
function at(date: string, hhmm: string): number {
  const [y, m, d] = date.split("-").map(Number);
  const [h, min] = hhmm.split(":").map(Number);
  return new Date(y, m - 1, d, h, min).getTime();
}

/** Uhrzeit der Frist aus „by 23:55“, „12:00–13:30“, „all day“ … (null = ganztägig). */
export function timeOf(text: unknown): string | null {
  const m = /(\d{1,2}):(\d{2})/.exec(String(text || ""));
  return m ? `${m[1].padStart(2, "0")}:${m[2]}` : null;
}

function dayBefore(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  const t = new Date(y, m - 1, d - 1);
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
}

function daysBefore(date: string, n: number): string {
  let x = date;
  for (let i = 0; i < n; i++) x = dayBefore(x);
  return x;
}

/** Alle Erinnerungen zu einer Liste von Fristen (wie remindersFor() in desktop/lib/reminders.js). */
export function remindersFor(items: ReminderItem[]): Reminder[] {
  const out: Reminder[] = [];
  for (const d of items) {
    if (!d || typeof d.date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(d.date)) continue;
    const t = timeOf(d.time);
    const course = d.course ? ` · ${d.course}` : "";
    if (d.kind === "abgabe") {
      const due = at(d.date, t ?? "23:59");
      const by = t ? `, by ${t}` : "";
      // Frühe Erinnerung eine Woche vorher, wo man Vorlauf braucht (Semesterbeitrag: Überweisung dauert)
      if (d.early) out.push({ key: `${d.id}|7d`, fireAt: at(daysBefore(d.date, 7), "09:00"), until: due, title: "Due in one week", body: `${d.title}${course}${by}` });
      out.push({ key: `${d.id}|1d`, fireAt: at(dayBefore(d.date), "18:00"), until: due, title: "Due tomorrow", body: `${d.title}${course}${by}` });
      // „In 3 Stunden“ nur mit echter Uhrzeit (bei ganztägigen wie dem Semesterbeitrag hilft es abends nicht mehr)
      if (t) out.push({ key: `${d.id}|3h`, fireAt: due - 3 * HOUR, until: due, title: "Due in 3 hours", body: `${d.title}${course}${by}` });
    } else if (d.kind === "klausur") {
      const start = at(d.date, t ?? "09:00");
      const when = t ? ` at ${t}` : "";
      // Klausurtitel aus den Regeln sind oft nur „1st date“, deshalb Kurs zuerst: „BWL – 1st date at 12:00“
      const what = d.course ? `${d.course} – ${d.title}` : d.title;
      out.push({ key: `${d.id}|7d`, fireAt: at(daysBefore(d.date, 7), "09:00"), until: start, title: "Exam in one week", body: `${what}${when}` });
      out.push({ key: `${d.id}|1d`, fireAt: at(dayBefore(d.date), "18:00"), until: start, title: "Exam tomorrow", body: `${what}${when}` });
    }
  }
  return out;
}

/** Erinnerungen, die jetzt fällig sind und noch nicht gezeigt wurden (wie dueNow() auf dem Mac). */
export function dueNow(items: ReminderItem[], now: number, sent: Set<string>): Reminder[] {
  return remindersFor(items).filter((r) => now >= r.fireAt && now < Math.min(r.fireAt + GRACE, r.until) && !sent.has(r.key));
}

/** Offene Abgaben/Klausuren mit Datum heute, deren Uhrzeit noch nicht vorbei ist (wie todayCount() auf dem Mac). */
export function todayCount(items: { date: string; time?: string }[], now = Date.now()): number {
  const t = new Date(now);
  const today = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
  return items.filter((d) => {
    if (d.date !== today) return false;
    const hhmm = timeOf(d.time);
    return !hhmm || at(d.date, hhmm) > now;
  }).length;
}

/** Erkannte Frist, wie getDeadlines() sie liefert (Ausschnitt aus DesktopDeadline). */
export interface ReminderDeadline {
  id: string;
  kind: string;
  title: string;
  date: string;
  time: string;
  moduleId: string | null;
  category?: string;
  done?: boolean;
  seriesId?: string;
}

/** Eigener Termin (Ausschnitt aus CustomEvent). */
export interface ReminderEvent {
  id: string;
  kind: string;
  title: string;
  date: string;
  start: string | null;
  moduleId: string | null;
  repeat?: string;
}

/**
 * Offene Abgaben und Klausuren für die Erinnerungen, ohne erledigte und ausgeblendete
 * (wie reminderItems() in desktop/main.js). Eigene Termine nur ohne Wiederholung, wie auf dem Mac.
 */
export function reminderItems(input: {
  deadlines: ReminderDeadline[];
  done: string[];
  events: ReminderEvent[];
  hidden: string[];
  moduleName: (id: string | null) => string | undefined;
}): ReminderItem[] {
  const hidden = new Set(input.hidden);
  const done = new Set(input.done);
  const wanted = (d: { kind: string }) => d.kind === "abgabe" || d.kind === "klausur";
  const list: ReminderItem[] = input.deadlines
    .filter((d) => wanted(d) && !d.done && !done.has(d.id) && !hidden.has(d.id) && !(d.seriesId && hidden.has(d.seriesId)))
    .map((d) => ({ id: d.id, kind: d.kind, title: d.title, date: d.date, time: d.time, course: input.moduleName(d.moduleId), early: d.category === "uni" }));
  for (const ev of input.events) {
    if (!ev || !wanted(ev) || (ev.repeat && ev.repeat !== "none")) continue;
    const id = `custom|${ev.id}|${ev.date}`;
    if (done.has(id)) continue;
    list.push({ id, kind: ev.kind, title: ev.title, date: ev.date, time: ev.start || "", course: input.moduleName(ev.moduleId) });
  }
  return list;
}

// ------------------------------------------------------------------ Vorausplanen (iPad/iPhone)

export interface PlannedReminder {
  id: number; // stabile Zahl für iOS (gleiche Erinnerung = gleiche Id)
  at: number; // ms
  title: string;
  body: string;
  keys: string[]; // Erinnerungen darin (mehrere bei einer Sammelmeldung)
}

/** Stabile positive Zahl (passt in Int32) aus dem Schlüssel einer Erinnerung (FNV-1a). */
export function reminderId(key: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < key.length; i++) {
    h ^= key.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return ((h >>> 0) % 2_000_000_000) + 1;
}

/**
 * Was iOS ab jetzt zeigen soll: alle künftigen Erinnerungen der nächsten `days` Tage, die früheste zuerst,
 * höchstens `max` (iOS behält nur 64 geplante). Gleichzeitige: bis zu zwei einzeln, sonst eine Sammelmeldung
 * mit demselben Text wie auf dem Mac.
 */
export function planReminders(items: ReminderItem[], now: number, { days = 14, max = 64 }: { days?: number; max?: number } = {}): PlannedReminder[] {
  const horizon = now + days * DAY;
  const future = remindersFor(items).filter((r) => r.fireAt > now && r.fireAt < r.until && r.fireAt <= horizon);
  const groups = new Map<number, Reminder[]>();
  for (const r of future) groups.set(r.fireAt, [...(groups.get(r.fireAt) ?? []), r]);
  const used = new Set<number>();
  const idFor = (key: string) => {
    let id = reminderId(key);
    while (used.has(id)) id = (id % 2_000_000_000) + 1; // sehr selten: gleiche Zahl für zwei Schlüssel
    used.add(id);
    return id;
  };
  const out: PlannedReminder[] = [];
  for (const fireAt of [...groups.keys()].sort((a, b) => a - b)) {
    const due = groups.get(fireAt)!;
    if (due.length <= 2) {
      for (const r of due) out.push({ id: idFor(r.key), at: fireAt, title: r.title, body: r.body, keys: [r.key] });
    } else {
      const keys = due.map((r) => r.key);
      out.push({
        id: idFor([...keys].sort().join("\n")),
        at: fireAt,
        title: `${due.length} reminders`,
        body: due.map((r) => r.body.split(" · ")[0]).slice(0, 3).join(", ") + (due.length > 3 ? " …" : ""),
        keys,
      });
    }
  }
  return out.slice(0, Math.max(0, max));
}

/** Ausschnitt aus @capacitor/local-notifications 8 (ohne das Paket zu laden). */
interface LocalNotificationsPlugin {
  checkPermissions(): Promise<{ display: string }>;
  requestPermissions(): Promise<{ display: string }>;
  schedule(options: { notifications: unknown[] }): Promise<unknown>;
  cancel(options: { notifications: { id: number }[] }): Promise<unknown>;
  getPending(): Promise<{ notifications?: { id: number | string; extra?: Record<string, unknown> | null }[] }>;
  addListener(
    event: "localNotificationActionPerformed",
    callback: (ev: { actionId?: string; notification?: { id?: number; extra?: Record<string, unknown> | null } }) => void,
  ): unknown;
}

const IDS_KEY = "studi.reminderIds"; // Ids der geplanten Ordo-Erinnerungen (zum Löschen vor dem Neuplanen)
const MAX_PENDING = 64;

function readIds(): number[] {
  try {
    const v = JSON.parse(localStorage.getItem(IDS_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => Number.isInteger(x)) : [];
  } catch {
    return [];
  }
}

function writeIds(ids: number[]) {
  try {
    localStorage.setItem(IDS_KEY, JSON.stringify(ids));
  } catch {
    // ohne Speicher: beim nächsten Mal helfen die Markierungen (extra.ordo) beim Aufräumen
  }
}

let queue: Promise<void> = Promise.resolve();
let lastSig = "";

/**
 * iPad/iPhone: Ordo-Erinnerungen bei iOS neu planen (alte vorher löschen). `enabled` = Schalter
 * „Notifications“ in der App und angemeldet. Fragt beim ersten Mal, sobald es etwas zu planen gibt, nach der
 * Erlaubnis. Auf dem Mac und im Browser tut es nichts.
 */
export function scheduleIosReminders(items: ReminderItem[], enabled: boolean): Promise<void> {
  if (!isIos()) return Promise.resolve();
  queue = queue.then(() => apply(items, enabled)).catch((e) => console.error("[reminders]", e));
  return queue;
}

async function apply(items: ReminderItem[], enabled: boolean) {
  const ln = capPlugin<LocalNotificationsPlugin>("LocalNotifications");
  if (!ln) return;
  const pending = (await ln.getPending().catch(() => ({ notifications: [] })))?.notifications ?? [];
  const known = new Set(readIds());
  const ours = pending.filter((n) => n.extra?.ordo === true || known.has(Number(n.id)));
  const others = pending.length - ours.length;
  const plan = enabled ? planReminders(items, Date.now(), { days: 14, max: MAX_PENDING - others }) : [];
  // Nichts geändert (z. B. Fristen nach dem Abruf zweimal geladen): iOS nicht unnötig umplanen
  const sig = JSON.stringify(plan.map((p) => [p.id, p.at, p.title, p.body]));
  const pendingIds = new Set(ours.map((n) => Number(n.id)));
  if (sig === lastSig && plan.every((p) => pendingIds.has(p.id)) && ours.length === plan.length) return;

  const stale = [...new Set([...pendingIds, ...known])];
  if (stale.length) await ln.cancel({ notifications: stale.map((id) => ({ id })) });
  writeIds([]);
  lastSig = "";
  if (plan.length === 0) {
    lastSig = sig;
    // Erlaubnis trotzdem einholen: Auch die Mitteilung über neue Dateien (Abruf im Hintergrund) braucht sie
    if (enabled) {
      const perm = await ln.checkPermissions();
      if (perm.display === "prompt" || perm.display === "prompt-with-rationale") await ln.requestPermissions();
    }
    return;
  }
  let perm = await ln.checkPermissions();
  if (perm.display === "prompt" || perm.display === "prompt-with-rationale") perm = await ln.requestPermissions();
  if (perm.display !== "granted") return;
  await ln.schedule({
    notifications: plan.map((p) => ({ id: p.id, title: p.title, body: p.body, schedule: { at: new Date(p.at) }, extra: { ordo: true, open: "week" } })),
  });
  writeIds(plan.map((p) => p.id));
  lastSig = sig;
}

let tapHooked = false;

/** Tipp auf eine Ordo-Erinnerung → `onTap` (öffnet „Today“). Einmal beim Start aufrufen. */
export function onReminderTap(onTap: () => void) {
  if (tapHooked || !isIos()) return;
  const ln = capPlugin<LocalNotificationsPlugin>("LocalNotifications");
  if (!ln) return;
  tapHooked = true;
  try {
    void Promise.resolve(
      ln.addListener("localNotificationActionPerformed", (ev) => {
        if (ev?.notification?.extra?.ordo) onTap();
      }),
    ).catch(() => {});
  } catch {
    // Plugin fehlt in dieser Fassung: dann öffnet ein Tipp nur die App
  }
}

// Themenwochen: ordnet die Dateien eines Moduls den Wochen der Vorlesungszeit zu, so wie die Uni es tut
// („Woche 3: Absatzmärkte gestalten“ = Vorlesung + Übung + Lösung + Begleittext).
//
// Ohne KI, in dieser Reihenfolge (die erste Regel, die greift, gewinnt):
//   1. „Woche 3“ / „Week 3“ / „KW 45“ im ILIAS-Ordner oder im Dateinamen
//   2. Übungen, Lösungen, Begleittexte … mit denselben Themenwörtern wie eine Vorlesung → Woche dieser Vorlesung
//      (bei mehreren: die letzte Vorlesung vor der Datei; „Homework 2 – Requirements“ → Woche der Requirements-Vorlesung)
//   3. Datum der ILIAS-Sitzung („2026-10-15, 10:00 – 11:30: Vorlesung“), sonst Datum der Datei → Vorlesungswoche
// Organisatorisches und Modulinfos kommen in „Course info“, Altklausuren in „Exam prep“.
// Titel: ILIAS-Wochentitel > aufgeräumte Dateinamen der Vorlesungen > Themen aus den KI-Zusammenfassungen > KI-Titel.
// Bewusst ohne Abhängigkeiten, damit es auch in Node getestet werden kann.

import type { ClassSlot, Course, CourseFile, Deadline, Folder } from "./mock-data";
import { type DocType, docTypeOf } from "./doctype";

export type Role = "lecture" | "exercise" | "solution" | "reading" | "selfstudy" | "recording" | "info" | "exam" | "other";

export interface WeekFile {
  file: CourseFile;
  folder: Folder;
  role: Role;
  type: DocType; // Art für den Tag (Lecture, Exercise sheet …), vom Nutzer änderbar
  how: "ilias" | "name" | "topic" | "session" | "date" | "group";
}

export interface Week {
  key: string; // "w3", "info", "exam"
  kind: "week" | "info" | "exam";
  n: number | null; // Vorlesungswoche (1 = erste Woche)
  title: string; // "Absatzmärkte gestalten" oder "" (dann nur „Week 3“)
  titleFrom: "ilias" | "names" | "topics" | "ai" | "none";
  hints: string[]; // Stichwörter für einen KI-Titel (Dateinamen, Themen)
  range: string | null; // "Oct 19 – 23"
  from?: number; // Montag dieser Vorlesungswoche (ms); bei „Course info“/„Exam prep“ Beginn der Vorlesungszeit
  current: boolean; // diese Woche
  files: WeekFile[];
}

export interface WeekOptions {
  today: string; // YYYY-MM-DD
  topicsOf?: (f: CourseFile) => string[]; // Themen aus den Zusammenfassungen (KI)
  aiTitles?: Record<string, string>; // key → Titel (z. B. von Haiku)
}

const DAY = 86_400_000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// ------------------------------------------------------------------ Kalender

const parse = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d, 12);
};
const isoOf = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const monday = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7), 12);

function nthMonday(year: number, month: number, n: number) {
  const first = new Date(year, month, 1, 12);
  const offset = (8 - first.getDay()) % 7; // erster Montag
  return new Date(year, month, 1 + offset + (n - 1) * 7, 12);
}

/** Beginn der Vorlesungszeit (gleiche Faustregel wie lecturePeriod in recurrence.ts: WiSe 2. Mo Okt, SoSe 2. Mo Apr). */
export function semesterStart(today: string): Date {
  const t = parse(today);
  const m = t.getMonth();
  if (m >= 7 || m <= 1) return nthMonday(m >= 7 ? t.getFullYear() : t.getFullYear() - 1, 9, 2);
  return nthMonday(t.getFullYear(), 3, 2);
}

/** Weihnachtspause (24.12.–06.01.) zählt nicht als Vorlesungswoche. */
function breakOf(start: Date) {
  if (start.getMonth() !== 9) return null;
  return { from: monday(new Date(start.getFullYear(), 11, 24, 12)), to: new Date(start.getFullYear() + 1, 0, 6, 12), weeks: 2 };
}

/** Datum → Vorlesungswoche (1, 2, …). Vor Semesterbeginn = 1. */
export function lectureWeek(date: Date, start: Date): number {
  const brk = breakOf(start);
  let d = date;
  if (brk && d >= brk.from && d <= brk.to) d = new Date(brk.from.getTime() - DAY);
  let n = Math.floor((monday(d).getTime() - monday(start).getTime()) / (7 * DAY)) + 1;
  if (brk && d > brk.to) n -= brk.weeks;
  return Math.max(1, n);
}

/** Vorlesungswoche → Montag (mit Weihnachtspause wie weekRange). */
export function weekMonday(n: number, start: Date): Date {
  const brk = breakOf(start);
  const mon = new Date(monday(start).getTime() + (n - 1) * 7 * DAY);
  return brk && mon >= brk.from ? new Date(mon.getTime() + brk.weeks * 7 * DAY) : mon;
}

/** Vorlesungswoche → „Oct 19 – 23“. */
export function weekRange(n: number, start: Date): string {
  const brk = breakOf(start);
  let mon = new Date(monday(start).getTime() + (n - 1) * 7 * DAY);
  if (brk && mon >= brk.from) mon = new Date(mon.getTime() + brk.weeks * 7 * DAY);
  const fri = new Date(mon.getTime() + 4 * DAY);
  const a = `${MONTHS[mon.getMonth()]} ${mon.getDate()}`;
  return fri.getMonth() === mon.getMonth() ? `${a} – ${fri.getDate()}` : `${a} – ${MONTHS[fri.getMonth()]} ${fri.getDate()}`;
}

/** Kalenderwoche (ISO) → Montag. */
function isoWeekMonday(year: number, kw: number) {
  const jan4 = new Date(year, 0, 4, 12);
  return new Date(monday(jan4).getTime() + (kw - 1) * 7 * DAY);
}

// ------------------------------------------------------------------ Art der Datei

const WEEK_RE = /\b(woche|week|wk)\s*[-_ ]?\s*(\d{1,2})\b/i;

const ROLE_OF: Record<DocType, Role> = {
  lecture: "lecture",
  notes: "lecture",
  sheet: "exercise",
  exslides: "exercise",
  tutorial: "exercise",
  solution: "solution",
  reading: "reading",
  selfstudy: "selfstudy",
  exam: "exam",
  info: "info",
  video: "recording",
  data: "other",
  other: "other",
};

// ------------------------------------------------------------------ Hinweise aus Namen und ILIAS-Ordnern

const KW_RE = /\bkw\s*[-_ ]?\s*(\d{1,2})\b/i;
const SESSION_RE = /^(\d{4}-\d{2}-\d{2}),/; // ILIAS-Sitzung: „2026-10-15, 10:00 - 11:30: …“

/** „Woche 3 - Absatzmärkte gestalten/Vorlesung“ → { n: 3, title: "Absatzmärkte gestalten" } */
function explicitWeek(file: CourseFile, start: Date): { n: number; title: string | null; from: "ilias" | "name" } | null {
  const where = file.where ?? "";
  for (const [text, from] of [
    [where, "ilias"],
    [file.name.replace(/_/g, " "), "name"],
  ] as const) {
    const m = text.match(WEEK_RE);
    if (m) {
      const after = from === "ilias" ? text.slice((m.index ?? 0) + m[0].length).split("/")[0] : "";
      const title = after.replace(/^\s*[-–:·]\s*/, "").trim() || null;
      return { n: Number(m[2]), title, from };
    }
    const kw = text.match(KW_RE);
    if (kw) return { n: lectureWeek(isoWeekMonday(start.getFullYear() + (Number(kw[1]) < 30 && start.getMonth() === 9 ? 1 : 0), Number(kw[1])), start), title: null, from };
  }
  return null;
}

function dateOf(file: CourseFile): Date | null {
  const s = (file.where ?? "").match(SESSION_RE);
  if (s) return parse(s[1]);
  return file.modifiedAt ? new Date(file.modifiedAt) : null;
}

// Wörter, die nichts über das Thema sagen (deutsch und englisch, Dateinamen-Floskeln)
const STOP = new Set(
  (
    "folien slides slide vorlesung vorlesungen lecture lectures uebung übung uebungen übungen exercise exercises homework hausaufgabe " +
    "blatt sheet sheets teil part wise sose wintersemester sommersemester woche week loesung lösung loesungen lösungen solution solutions " +
    "musterlösung information informationen info material materialien kapitel chapter version final deutsch english tutorial tutorium " +
    "aufgaben aufgabe daten data notes mitschrift mitschriften skript script präsentation presentation gruppe group einheit unit " +
    "allgemeines allgemein introduction einführung einfuehrung overview übersicht uebersicht begleittext literatur selbststudium " +
    "fall fallstudie case study studie umfassende lehramtsstudierenden"
  ).split(" "),
);

/** Themenwörter eines Dateinamens: „SSE_Homework 2 -Requirements“ → ["requir"]. Wortstamm = erste 6 Buchstaben. */
function topicWords(name: string, courseWords: Set<string>): string[] {
  const base = name
    .replace(/\.[a-z0-9]{1,5}$/i, "")
    .replace(/([a-zäöü])([A-ZÄÖÜ])/g, "$1 $2") // CamelCase trennen
    .replace(/([a-zäöü])(\d)/gi, "$1 $2")
    .toLowerCase();
  const words = base.split(/[^a-zäöüß]+/).filter((w) => w.length >= 5 && !STOP.has(w) && !courseWords.has(w));
  return [...new Set(words.map((w) => w.slice(0, 6)))];
}

// Für Titel nur Floskeln weglassen („Introduction“ oder „Version Control“ sind gute Titel)
const TITLE_STOP = new Set(
  "folien slides slide vorlesung vorlesungen lecture lectures mitschrift mitschriften notes skript script wise sose final deutsch english teil part uebung übung exercise homework blatt sheet".split(
    " ",
  ),
);

/** Aufgeräumter Titel aus einem Dateinamen: „ISM_WS26_27_VL03_IS_Strategie_und_Organisation“ → „IS Strategie und Organisation“. */
export function cleanTitle(name: string, courseWords: Set<string>): string {
  let s = name.replace(/\.[a-z0-9]{1,5}$/i, "");
  s = s.replace(/([a-zäöü])([A-ZÄÖÜ])/g, "$1 $2").replace(/([a-zäöü])(\d)/gi, "$1 $2").replace(/[_+]+/g, " ").replace(/\s*-\s*/g, " ");
  s = s
    .replace(/\b(WS|SS|WiSe|SoSe|W|S)\s?\d{2,4}(\s?\d{2})?\b/gi, " ") // Semester
    .replace(/\b\d{4}\b/g, " ") // Jahre
    .replace(/\b[A-Za-z]{0,3}\d{1,4}[a-z]?(\.\d+)?\b/g, " "); // VL03, V05, 01, 0103, 06a, V01.2
  const words = s.split(/\s+/).filter((w) => w && !TITLE_STOP.has(w.toLowerCase()) && !courseWords.has(w.toLowerCase()));
  // Teil-Nummern (Requirements I/II) weglassen, die Woche fasst die Teile zusammen; kurze Reste weg
  const out = words.filter((w) => w.length > 1 && !/^(I|II|III|IV|V|VI)$/.test(w)).join(" ");
  return /[a-zäöü]{4}/i.test(out) ? out.trim() : "";
}

/** Kurs-eigene Wörter (Kürzel, Name), die in fast jedem Dateinamen stehen: ISM, BWL, Vis, SSE … */
function courseWordsOf(course: Course, files: CourseFile[]): Set<string> {
  const set = new Set<string>();
  for (const w of [course.name, course.short ?? "", course.fullName ?? ""].join(" ").toLowerCase().split(/[^a-zäöüß]+/)) if (w.length >= 2) set.add(w);
  // Wörter, die in mehr als der Hälfte der Dateinamen vorkommen, sagen nichts über das Thema
  const counts = new Map<string, number>();
  for (const f of files)
    for (const w of new Set(f.name.toLowerCase().split(/[^a-zäöüß]+/).filter((x) => x.length >= 2))) counts.set(w, (counts.get(w) ?? 0) + 1);
  const nameWords = [...set].filter((w) => w.length >= 5);
  for (const [w, n] of counts) {
    if (files.length >= 6 && n > files.length / 2) set.add(w);
    // kurze Kürzel in mehreren Dateinamen (ISM, SSE, Vis, BWL) oder Anfang des Kursnamens („vis“ → „visualisierung“)
    else if (w.length <= 4 && (n >= 3 || nameWords.some((x) => x.startsWith(w)))) set.add(w);
  }
  return set;
}

// ------------------------------------------------------------------ Zuordnung

export function weeksOf(course: Course, opts: WeekOptions): Week[] {
  const all = course.folders.flatMap((folder) =>
    folder.files.map((file) => {
      const type = docTypeOf(file, folder);
      return { file, folder, type, role: ROLE_OF[type] };
    }),
  );
  // Semester aus den Dateien selbst (Kurse aus dem letzten Semester), sonst aus „heute“
  const dates = all.map((x) => x.file.modifiedAt).filter((t): t is number => Boolean(t)).sort((a, b) => a - b);
  const median = dates.length ? new Date(dates[Math.floor(dates.length / 2)]) : null;
  const start = median ? semesterStart(isoOf(median)) : semesterStart(opts.today);
  const sameSemester = semesterStart(opts.today).getTime() === start.getTime();
  const todayWeek = sameSemester ? lectureWeek(parse(opts.today), start) : -1;
  const courseWords = courseWordsOf(course, all.map((x) => x.file));
  // Für Titel nur Kürzel weglassen, lange Wörter aus dem Kursnamen bleiben („Deskriptive Statistik“)
  const titleWords = new Set([...courseWords].filter((w) => w.length <= 4 || !`${course.name} ${course.fullName ?? ""}`.toLowerCase().includes(w)));

  const placed = new Map<string, { n: number | "info" | "exam"; how: WeekFile["how"]; title?: string | null }>();
  const fallbackWeek = (f: CourseFile) => {
    const d = dateOf(f);
    return { n: d ? lectureWeek(d, start) : 1, how: ((f.where ?? "").match(SESSION_RE) ? "session" : "date") as WeekFile["how"] };
  };

  // 1. Feste Gruppen und ausdrückliche Wochen
  for (const x of all) {
    const ex = explicitWeek(x.file, start);
    if (ex && ex.n === 0 && x.role !== "exam") placed.set(x.file.id, { n: "info", how: "group" });
    else if (ex && x.role !== "exam") placed.set(x.file.id, { n: ex.n, how: ex.from, title: ex.title });
    else if (x.role === "info" && !ex) placed.set(x.file.id, { n: "info", how: "group" });
    else if (x.role === "exam") placed.set(x.file.id, { n: "exam", how: "group" });
  }

  // 2. Vorlesungen: ausdrücklich oder nach Datum (sie sind die Anker der Wochen)
  const lectures: { file: CourseFile; n: number; words: string[] }[] = [];
  for (const x of all.filter((y) => y.role === "lecture")) {
    if (!placed.has(x.file.id)) placed.set(x.file.id, fallbackWeek(x.file));
    const p = placed.get(x.file.id)!;
    if (typeof p.n === "number") lectures.push({ file: x.file, n: p.n, words: topicWords(x.file.name, courseWords) });
  }

  // 2b. Alles auf einmal hochgeladen (fast alle Vorlesungen in derselben Woche): Nummern im Namen sind die Wochen
  const byDate = lectures.filter((l) => placed.get(l.file.id)!.how === "date" || placed.get(l.file.id)!.how === "session");
  const numbered = byDate.map((l) => ({ l, num: lectureNumber(l.file.name) })).filter((x): x is { l: (typeof lectures)[number]; num: number } => x.num != null);
  const spread = new Set(byDate.map((l) => l.n)).size;
  const degenerate = byDate.length >= 4 && spread <= Math.max(1, Math.floor(byDate.length / 4)) && new Set(numbered.map((x) => x.num)).size >= byDate.length * 0.6;
  if (degenerate) {
    const min = Math.min(...numbered.map((x) => x.num));
    for (const { l, num } of numbered) {
      l.n = num - min + 1;
      placed.set(l.file.id, { n: l.n, how: "name" });
    }
  }

  // 3. Alles andere: gleiche Themenwörter wie eine Vorlesung, sonst Datum (bzw. Blattnummer, wenn alles auf einmal kam)
  for (const x of all) {
    if (placed.has(x.file.id)) continue;
    const own = fallbackWeek(x.file);
    const words = x.role === "recording" ? [] : topicWords(x.file.name, courseWords);
    const matches = words.length ? lectures.filter((l) => l.words.some((w) => words.includes(w))) : [];
    if (matches.length) {
      // die letzte passende Vorlesung, die nicht nach der Datei liegt (Übung folgt der Vorlesung)
      const before = matches.filter((l) => l.n <= own.n).sort((a, b) => b.n - a.n)[0];
      const pick = before ?? matches.sort((a, b) => a.n - b.n)[0];
      placed.set(x.file.id, { n: pick.n, how: "topic" });
    } else if (degenerate && sheetNumber(x.file.name) != null) placed.set(x.file.id, { n: Math.max(1, sheetNumber(x.file.name)!), how: "name" });
    else placed.set(x.file.id, own);
  }

  // 3b. Abgaben/Übungen mit Blattnummer, die nur nach Datum liegen (z. B. eigene Abgabe, später hochgeladen):
  //     gleiche Nummer wie ein sicher zugeordnetes Blatt → dessen Woche („uebung_1_rayyan“ → Woche von „0101_Beweise“)
  const sure = all.filter((x) => (x.role === "exercise" || x.role === "solution") && ["topic", "ilias", "name"].includes(placed.get(x.file.id)!.how));
  for (const x of all) {
    const p = placed.get(x.file.id)!;
    if ((x.role !== "exercise" && x.role !== "solution") || (p.how !== "date" && p.how !== "session")) continue;
    const num = sheetNumber(x.file.name);
    if (num == null) continue;
    const partner = sure.find((y) => y.file.id !== x.file.id && sheetNumber(y.file.name) === num);
    if (partner) placed.set(x.file.id, { n: placed.get(partner.file.id)!.n, how: "topic" });
  }

  // 4. Wochen bauen
  const groups = new Map<string, Week>();
  const get = (n: number | "info" | "exam") => {
    const key = typeof n === "number" ? `w${n}` : n;
    let w = groups.get(key);
    if (!w) {
      w = {
        key,
        kind: typeof n === "number" ? "week" : n,
        n: typeof n === "number" ? n : null,
        title: "",
        titleFrom: "none",
        hints: [],
        range: typeof n === "number" ? weekRange(n, start) : null,
        from: (typeof n === "number" ? weekMonday(n, start) : monday(start)).getTime(),
        current: n === todayWeek,
        files: [],
      };
      groups.set(key, w);
    }
    return w;
  };
  const iliasTitles = new Map<string, Map<string, number>>();
  for (const x of all) {
    const p = placed.get(x.file.id)!;
    const w = get(p.n);
    w.files.push({ file: x.file, folder: x.folder, role: x.role, type: x.type, how: p.how });
    if (p.title) {
      const m = iliasTitles.get(w.key) ?? new Map<string, number>();
      m.set(p.title, (m.get(p.title) ?? 0) + 1);
      iliasTitles.set(w.key, m);
    }
  }

  // 5. Titel
  const ORDER: Role[] = ["lecture", "selfstudy", "reading", "exercise", "solution", "recording", "other", "info", "exam"];
  for (const w of groups.values()) {
    w.files.sort((a, b) => ORDER.indexOf(a.role) - ORDER.indexOf(b.role) || a.file.name.localeCompare(b.file.name, "de", { numeric: true }));
    if (w.kind !== "week") continue;
    const ilias = iliasTitles.get(w.key);
    const lecturesHere = w.files.filter((f) => f.role === "lecture");
    const doc = (f: WeekFile) => f.file.kind === "pdf" || f.file.kind === "doc";
    const source = lecturesHere.some(doc) ? lecturesHere.filter(doc) : w.files.filter((f) => doc(f) && f.role !== "solution");
    const fromNames = uniqueTitles(source.map((f) => cleanTitle(f.file.name, titleWords)).filter(Boolean));
    const fromTopics = uniqueTitles(source.flatMap((f) => opts.topicsOf?.(f.file).slice(0, 1) ?? []));
    w.hints = [...fromNames, ...source.flatMap((f) => opts.topicsOf?.(f.file).slice(0, 2) ?? [])].slice(0, 8);
    if (ilias?.size) {
      w.title = [...ilias.entries()].sort((a, b) => b[1] - a[1])[0][0];
      w.titleFrom = "ilias";
    } else if (opts.aiTitles?.[w.key]) {
      w.title = opts.aiTitles[w.key];
      w.titleFrom = "ai";
    } else if (fromNames.length) {
      w.title = fromNames.slice(0, 2).join(" · ");
      w.titleFrom = "names";
    } else if (fromTopics.length) {
      w.title = fromTopics.slice(0, 2).join(" · ");
      w.titleFrom = "topics";
    }
  }

  const weeks = [...groups.values()].filter((w) => w.kind === "week").sort((a, b) => (a.n ?? 0) - (b.n ?? 0));
  // keine Woche genau heute (z. B. noch nichts hochgeladen): die neueste vergangene markieren
  if (!weeks.some((w) => w.current)) {
    const latest = [...weeks].reverse().find((w) => (w.n ?? 0) <= todayWeek);
    if (latest) latest.current = true;
  }
  return [...weeks, ...["info", "exam"].map((k) => groups.get(k)).filter((w): w is Week => Boolean(w))];
}

/** Nummer einer Vorlesung: „VL03_…“, „03_…“, „Kapitel 4“, „Lecture 5“, „V-07“ → 3, 3, 4, 5, 7 (Jahre und Semester zählen nicht). */
function lectureNumber(name: string): number | null {
  const base = name.replace(/\.[a-z0-9]{1,5}$/i, "").replace(/\b(WS|SS|WiSe|SoSe|W|S)\s?\d{2,4}([_ /-]?\d{2})?\b/gi, " ").replace(/\b(19|20)\d{2}\b/g, " ");
  const m =
    base.match(/(?:kapitel|chapter|lecture|vorlesung|einheit|unit|lektion|session|teil|part)\s*[-_ ]?\s*0*(\d{1,2})(?!\d)/i) ??
    base.match(/(?:^|[^a-z0-9])(?:vl|v|l)[-_ ]?0*(\d{1,2})(?!\d)/i) ??
    base.match(/(?:^|[^0-9])0*(\d{1,2})(?=[_\s.-]|$)/);
  return m ? Number(m[1]) : null;
}

/** Blattnummer: „Übung 3“, „Homework_2“, „Blatt 04“, „0103_…“ (Reihe 01, Blatt 03) → 3, 2, 4, 3. */
function sheetNumber(name: string): number | null {
  const m = name.match(/(?:blatt|sheet|übung|uebung|ubung|exercise|homework|hausaufgabe|aufgabenblatt|assignment)\s*[-_ ]?\s*0*(\d{1,2})(?!\d)/i);
  if (m) return Number(m[1]);
  const four = name.match(/^(\d{2})(\d{2})[_\s-]/);
  return four ? Number(four[2]) : null;
}

/** Doppelte Titel weg (gleicher Wortstamm), „Abbildungen“ und „Abbildungen Gleichungen“ → beide nur einmal. */
function uniqueTitles(list: string[]): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const t of list) {
    const stems = t.toLowerCase().split(/\s+/).filter((w) => w.length >= 4).map((w) => w.slice(0, 6));
    const fresh = stems.filter((s) => !seen.has(s));
    if (!fresh.length) continue;
    stems.forEach((s) => seen.add(s));
    out.push(t);
  }
  return out;
}

/** Anzeigename einer Woche: „Week 3 · Absatzmärkte gestalten“, „Course info“, „Exam prep“. */
export function weekLabel(w: Pick<Week, "kind" | "n" | "title">, withTitle = true) {
  if (w.kind === "info") return "Course info";
  if (w.kind === "exam") return "Exam prep";
  return withTitle && w.title ? `Week ${w.n} · ${w.title}` : `Week ${w.n}`;
}

export const ROLE_LABEL: Record<Role, string> = {
  lecture: "Lecture",
  exercise: "Exercise",
  solution: "Solution",
  reading: "Reading",
  selfstudy: "Self-study",
  recording: "Video",
  info: "Info",
  exam: "Exam",
  other: "File",
};

// ------------------------------------------------------------------ Wann ist die Übung?

/**
 * Themenwochen zeigen Übungen beim Thema, nicht beim Termin (Rayyan, 25.11.). Damit man trotzdem sieht, wann die
 * Übung ist, bekommt jede Übungsdatei einen Hinweis, aber nur aus sicheren Quellen:
 *   1. Datei liegt in einer ILIAS-Sitzung („2026-10-28, 17:45 - 19:15: ISM - Übung“) → genau dieser Termin
 *   2. Übungsblatt mit erkannter Abgabe (Frist mit `file`) → „Due …“
 *   3. Übungsfolien/Tutorium: eigener Übungs- bzw. Tutoriumstermin aus dem Stundenplan (`Course.slots`), der dem
 *      Hochladen am nächsten liegt (höchstens 4 Tage). Folien werden kurz vor oder nach der Übung hochgeladen.
 *      Landen Dateien verschiedener Wochen beim selben Termin, gibt es dort keinen Hinweis (kein Wochenrhythmus).
 * Blätter ohne Frist bekommen keinen Termin aus dem Stundenplan: wann ein Blatt besprochen wird, ist nicht sicher.
 */
export interface SessionHint {
  kind: "exercise" | "tutorial" | "due";
  date: string; // YYYY-MM-DD
  time: string | null; // "17:45"
  from: "ilias" | "schedule" | "deadline";
}

const TUTORIAL_WORDS = /(tutorium|tutorien|tutorial|\btut\b)/i;
// Nummer der Übung im Namen („Uebung03“, „Exercise 2“, „Tutorium_5“, „UB04“); „Tutorial_D3“ (Bibliothek) zählt nicht
const UNIT_NO = /(?:übung|uebung|exercise|tutorium|tutorial|session|ub|tut)[\s_-]*0*(\d{1,2})(?!\d)/i;
const SLOT_NEAR_MS = 4 * DAY;

export function sessionHints(
  course: Pick<Course, "slots">,
  weeks: Week[],
  deadlines: Pick<Deadline, "date" | "time" | "kind" | "file">[],
  today: string,
): Map<string, SessionHint> {
  const out = new Map<string, SessionHint>();
  const dueOf = new Map<string, Pick<Deadline, "date" | "time">>();
  for (const d of deadlines) if (d.kind === "abgabe" && d.file && (!dueOf.has(d.file) || d.date < dueOf.get(d.file)!.date)) dueOf.set(d.file, d);

  // Eigene Termine je Art: Gruppe/Auswahl vor festen Terminen, Wahltermine nie
  const slots = (course.slots ?? []).filter((s) => s.state !== "option");
  const own = (type: ClassSlot["type"]) => {
    const all = slots.filter((s) => s.type === type);
    const mine = all.filter((s) => s.state === "mine" || s.state === "chosen");
    return mine.length ? mine : all;
  };
  const exerciseSlots = own("exercise");
  const tutorialSlots = own("tutorial");
  const lectureStart = semesterStart(today).getTime();

  const fromSchedule: { id: string; week: string; unit: string | null; hint: SessionHint }[] = [];
  for (const w of weeks) {
    for (const x of w.files) {
      if (x.role !== "exercise") continue;
      const f = x.file;
      const tutorial = x.type === "tutorial" || TUTORIAL_WORDS.test(`${f.where ?? ""} ${f.name}`);
      const s = (f.where ?? "").match(/^(\d{4}-\d{2}-\d{2}),\s*(\d{1,2}:\d{2})?/);
      if (s) {
        out.set(f.id, { kind: tutorial ? "tutorial" : "exercise", date: s[1], time: s[2] ?? null, from: "ilias" });
        continue;
      }
      const due = f.path ? dueOf.get(f.path) : undefined;
      if (due) {
        out.set(f.id, { kind: "due", date: due.date, time: due.time.match(/\d{1,2}:\d{2}/)?.[0] ?? null, from: "deadline" });
        continue;
      }
      if (x.type === "sheet" || !f.modifiedAt) continue;
      const pool = tutorial ? (tutorialSlots.length ? tutorialSlots : exerciseSlots) : exerciseSlots.length ? exerciseSlots : tutorialSlots;
      let best: { at: number; slot: ClassSlot } | null = null;
      for (const slot of pool) {
        const [h, m] = slot.start.split(":").map(Number);
        const mon = monday(new Date(f.modifiedAt));
        for (const shift of [-7, 0, 7]) {
          const at = new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + slot.weekday + shift, h, m).getTime();
          if (at < lectureStart || Math.abs(at - f.modifiedAt) > SLOT_NEAR_MS) continue;
          if (!best || Math.abs(at - f.modifiedAt) < Math.abs(best.at - f.modifiedAt)) best = { at, slot };
        }
      }
      if (!best) continue;
      const d = new Date(best.at);
      fromSchedule.push({
        id: f.id,
        week: w.key,
        unit: f.name.match(UNIT_NO)?.[1] ?? null,
        hint: { kind: best.slot.type === "tutorial" ? "tutorial" : "exercise", date: isoOf(d), time: best.slot.start, from: "schedule" },
      });
    }
  }
  // Derselbe Termin für Dateien aus verschiedenen Wochen oder für verschiedene Übungsnummern → wohl alles auf
  // einmal hochgeladen, dann lieber nichts sagen
  const at = new Map<string, { weeks: Set<string>; units: Set<string> }>();
  for (const x of fromSchedule) {
    const k = `${x.hint.date} ${x.hint.time}`;
    if (!at.has(k)) at.set(k, { weeks: new Set(), units: new Set() });
    at.get(k)!.weeks.add(x.week);
    if (x.unit) at.get(k)!.units.add(x.unit);
  }
  for (const x of fromSchedule) {
    const g = at.get(`${x.hint.date} ${x.hint.time}`)!;
    if (g.weeks.size <= 1 && g.units.size <= 1) out.set(x.id, x.hint);
  }
  return out;
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** „Exercise session · Wed, Oct 28, 17:45“, „Tutorial · Thu, Nov 5, 14:00“, „Due Mon, Nov 16, 10:00“ */
export function sessionHintText(h: SessionHint): string {
  const d = parse(h.date);
  const day = `${WEEKDAYS[d.getDay()]}, ${MONTHS[d.getMonth()]} ${d.getDate()}${h.time ? `, ${h.time}` : ""}`;
  if (h.kind === "due") return `Due ${day}`;
  return `${h.kind === "tutorial" ? "Tutorial" : "Exercise session"} · ${day}`;
}

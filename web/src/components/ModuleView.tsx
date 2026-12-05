"use client";

// Modulseite: alles zu einem Modul (Vorlesung + Übung + Übungsgruppe) auf einen Blick.
// Oben: Name (umbenennbar), Farbe, Teile, Aktionen. Dann „Coming up“ (Fristen + Wochenplan).
// Dann Dateien nach Art („Lecture slides“, „Exercises“ …) mit Filter, Suche und Sortierung.

import { useEffect, useMemo, useRef, useState } from "react";
import { CalendarPlus, Check, GraduationCap, ChevronDown, ChevronLeft, ChevronRight, ExternalLink, FolderOpen, Pencil, RotateCcw, Search, Waypoints, X } from "lucide-react";
import { Button, Swatch, colorOf, examPart, tone } from "./ui";
import { CheckButton, DocTile, FileRow, FolderBadge, displayName } from "./files";
import { linkSolutions } from "@/lib/solutions";
import { openEvent, openNewEvent } from "./EventDialog";
import { openStudy, setWeekReviewed, studyAvailable, useReviewedWeeks, useWeeks } from "@/lib/study";
import { deviceWord, isIos } from "@/lib/platform";
import { type Role, type Week, sessionHintText, sessionHints, weekLabel } from "@/lib/weeks";
import { shortWhere } from "@/lib/names";
import type { ClassSlot, Course, CourseColor, CourseFile, Deadline } from "@/lib/mock-data";
import * as store from "@/lib/app-store";
import { COURSE_COLORS, useApp } from "@/lib/app-store";

const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WD_MON = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]; // ClassSlot.weekday: 0 = Montag
const RECENT_DAYS = 14;

function parseDay(iso: string) {
  return Date.parse(`${iso}T12:00:00`);
}

export function ModuleView({
  course,
  deadlines,
  done,
  onToggle,
  onBack,
}: {
  course: Course;
  deadlines: Deadline[];
  done: string[];
  onToggle: (id: string) => void;
  onBack: () => void;
}) {
  const app = useApp();
  const desktop = app.mode === "desktop";
  const color = colorOf(course);
  const files = course.folders.flatMap((f) => f.files);
  const fresh = files.filter((f) => f.isNew || f.changeNote);

  // Esc führt zurück zur Kursübersicht (außer beim Tippen in einem Feld oder bei offenem Dialog)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target instanceof Element ? e.target : null; // kann auch document sein
      if (e.key !== "Escape" || t?.closest("input, textarea, select, [role=dialog]")) return;
      onBack();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onBack]);

  return (
    <>
      <button onClick={onBack} className="-ml-2 mb-3 flex items-center gap-0.5 rounded-md px-2 py-1 text-[13px] font-semibold text-muted hover:bg-hover hover:text-text">
        <ChevronLeft size={15} aria-hidden /> Courses
      </button>

      <header className="flex flex-wrap items-start gap-4">
        <ColorPicker course={course} color={color} disabled={!desktop} />
        <div className="min-w-[min(100%,420px)] flex-1">
          <Title course={course} editable={desktop} />
          <p className="mt-1 text-muted">
            {[course.fullName && course.fullName !== course.name ? course.fullName : null, `${files.length} ${files.length === 1 ? "file" : "files"}`]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {course.parts && course.parts.length > 1 && (
            <p className="mt-2 flex flex-wrap gap-1.5">
              {course.parts.map((p) => (
                <span key={p.id} className="rounded-full px-2.5 py-0.5 text-[12px] font-medium" style={{ background: tone(color, "soft"), color: tone(color, "ink") }}>
                  {p.label}
                </span>
              ))}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {course.id !== "other" && studyAvailable() && (
            <Button variant="primary" onClick={() => openStudy({ screen: "deck", moduleId: course.id })} title="Flashcards, summaries and study sheets for this course">
              <GraduationCap size={14} aria-hidden /> Study
            </Button>
          )}
          <Button onClick={() => openNewEvent({ moduleId: course.id === "other" ? null : course.id })}>
            <CalendarPlus size={14} aria-hidden /> Add event
          </Button>
          {course.iliasUrl && (
            <Button onClick={() => store.openIlias(course.iliasUrl)}>
              <ExternalLink size={14} aria-hidden /> Open in ILIAS
            </Button>
          )}
          <Button onClick={() => store.revealFile(course.folder)}>
            <FolderOpen size={14} aria-hidden /> {isIos() ? "Show in Files" : "Show in Finder"}
          </Button>
          {files.length > 0 && (
            <Button onClick={() => window.dispatchEvent(new CustomEvent("studi:open-graph", { detail: course.id }))} title="This course’s files as a graph">
              <Waypoints size={14} aria-hidden /> Graph
            </Button>
          )}
        </div>
      </header>

      <ComingUp course={course} deadlines={deadlines} done={done} onToggle={onToggle} today={app.today} />

      <Files course={course} files={files} freshIds={fresh.map((f) => f.id)} deadlines={deadlines} />
    </>
  );
}

// --- Name und Farbe ---------------------------------------------------------

function Title({ course, editable }: { course: Course; editable: boolean }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(course.name);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) {
      input.current?.focus();
      input.current?.select();
    }
  }, [editing]);

  const save = async (name: string) => {
    setEditing(false);
    if (name.trim() === course.name) return;
    const res = await store.renameModule(course.id, name);
    if (!res.ok) setError(res.message ?? "Could not rename.");
  };

  if (editing) {
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save(value);
        }}
        className="flex items-center gap-2"
      >
        <input
          ref={input}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
          onBlur={() => void save(value)}
          maxLength={40}
          aria-label="Course name"
          placeholder={course.fullName ?? "Course name"}
          className="min-w-0 flex-1 rounded-[8px] bg-surface px-2 py-0.5 text-[30px] font-bold leading-tight tracking-[-0.02em] outline-none shadow-[inset_0_0_0_2px_var(--focus)]"
        />
        <button type="submit" aria-label="Save name" className="flex size-8 items-center justify-center rounded-md bg-accent text-on-accent">
          <Check size={16} aria-hidden />
        </button>
      </form>
    );
  }
  return (
    <div className="group flex items-center gap-2">
      <h1 className="min-w-0 truncate text-[30px] font-bold leading-tight tracking-[-0.02em]" onDoubleClick={() => editable && setEditing(true)}>
        {course.name}
      </h1>
      {editable && (
        <>
          <button
            onClick={() => {
              setValue(course.name);
              setEditing(true);
            }}
            aria-label="Rename course"
            title={`Rename (the folder on your ${deviceWord()} is renamed too)`}
            className="flex size-7 shrink-0 items-center justify-center rounded-md text-muted opacity-50 transition-opacity hover:bg-hover group-hover:opacity-100 focus-visible:opacity-100"
          >
            <Pencil size={14} aria-hidden />
          </button>
          {course.renamed && (
            <button
              onClick={() => void save("")}
              title="Use the automatic name"
              className="flex h-7 shrink-0 items-center gap-1 rounded-md px-2 text-[12px] text-muted opacity-0 transition-opacity hover:bg-hover group-hover:opacity-100"
            >
              <RotateCcw size={12} aria-hidden /> Reset
            </button>
          )}
        </>
      )}
      {error && <span className="text-[12px] text-danger">{error}</span>}
    </div>
  );
}

function ColorPicker({ course, color, disabled }: { course: Course; color: CourseColor; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", esc);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", esc);
    };
  }, [open]);
  return (
    <div ref={ref} className="relative mt-2">
      <button
        onClick={() => !disabled && setOpen((o) => !o)}
        aria-label="Course color"
        title={disabled ? undefined : "Change color"}
        className="flex size-6 items-center justify-center rounded-md hover:bg-hover"
      >
        <Swatch color={color} size={16} />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-20 mt-1 rounded-[10px] bg-surface p-2 shadow-[0_0_0_1px_var(--line),0_10px_28px_rgba(0,0,0,0.14)]">
          <div className="grid grid-cols-4 gap-1.5">
            {COURSE_COLORS.map((c) => (
              <button
                key={c}
                onClick={() => {
                  void store.setModuleColor(course.id, c);
                  setOpen(false);
                }}
                aria-label={c}
                className="flex size-7 items-center justify-center rounded-md hover:bg-hover"
              >
                <span className="flex size-5 items-center justify-center rounded-full" style={{ background: tone(c) }}>
                  {c === color && <Check size={11} strokeWidth={3.4} className="text-[var(--on-solid)]" aria-hidden />}
                </span>
              </button>
            ))}
          </div>
          {course.color && (
            <button
              onClick={() => {
                void store.setModuleColor(course.id, null);
                setOpen(false);
              }}
              className="mt-1.5 w-full rounded-md px-2 py-1 text-left text-[12px] text-muted hover:bg-hover"
            >
              Automatic color
            </button>
          )}
        </div>
      )}
    </div>
  );
}

// --- Coming up: Fristen und Wochenplan --------------------------------------

function ComingUp({
  course,
  deadlines,
  done,
  onToggle,
  today,
}: {
  course: Course;
  deadlines: Deadline[];
  done: string[];
  onToggle: (id: string) => void;
  today: string;
}) {
  const [all, setAll] = useState(false);
  const color = colorOf(course);
  const future = deadlines.filter((d) => d.date >= today);
  const due = future.filter((d) => d.kind !== "termin").sort((a, b) => a.date.localeCompare(b.date) || a.time.localeCompare(b.time));
  const events = future.filter((d) => d.kind === "termin");

  // Wiederkehrende Termine (Vorlesung jeden Donnerstag …) zu einer Zeile zusammenfassen
  const schedule = (() => {
    const groups = new Map<string, Deadline[]>();
    for (const e of events) {
      const wd = new Date(parseDay(e.date)).getDay();
      const key = `${wd}|${e.time}|${e.title}`;
      groups.set(key, [...(groups.get(key) ?? []), e]);
    }
    const weekly = [...groups.values()].filter((g) => g.length >= 2);
    const single = [...groups.values()].filter((g) => g.length < 2).flat();
    weekly.sort((a, b) => ((new Date(parseDay(a[0].date)).getDay() + 6) % 7) - ((new Date(parseDay(b[0].date)).getDay() + 6) % 7) || a[0].time.localeCompare(b[0].time));
    return { weekly, single: single.sort((a, b) => a.date.localeCompare(b.date)) };
  })();

  // Wahltermine aus den Orga-Folien („Exercise: Mon 12:00 or Wed 17:45“). Hat man schon eine eigene Gruppe
  // dieser Art (ILIAS-Gruppe), bleiben die anderen Gruppen weg.
  const slots = course.slots ?? [];
  const pickable = slots.filter((s) => (s.state === "option" || s.state === "chosen") && !slots.some((m) => m.type === s.type && m.state === "mine"));
  const pickTypes = [...new Set(pickable.map((s) => s.type))];
  const hasClasses = events.length > 0 || pickTypes.length > 0;

  if (due.length === 0 && !hasClasses) return null;
  const both = due.length > 0 && hasClasses;
  // Nur Fristen (keine Termine): volle Breite in zwei Spalten statt einer halben Seite
  const limit = both ? 4 : 6;
  const shown = all ? due : due.slice(0, limit);

  return (
    <section className={`mt-7 grid grid-cols-1 gap-x-6 gap-y-3 ${both ? "lg:grid-cols-2" : ""}`} aria-label="Coming up">
      {due.length > 0 && (
        <div>
          <h2 className="mb-2 text-[15px] font-bold">Deadlines & exams</h2>
          <ul className={`grid grid-cols-1 gap-1.5 ${both ? "" : "lg:grid-cols-2"}`}>
            {shown.map((d) => {
              const isDone = done.includes(d.id);
              const c = d.color ?? color;
              const days = Math.round((parseDay(d.date) - parseDay(today)) / 86_400_000);
              const urgent = d.kind === "abgabe" && days <= 3 && !isDone;
              const exam = d.kind === "klausur";
              const style = isDone
                ? { background: "var(--sunken)", color: "var(--muted)" }
                : exam
                  ? { background: "var(--surface)", boxShadow: `inset 0 0 0 2.5px ${tone(c)}` }
                  : urgent
                    ? { background: tone(c), color: "var(--on-solid)" }
                    : { background: tone(c, "soft") };
              return (
                <li key={d.id} className="flex items-center gap-3 rounded-[10px] px-3.5 py-2.5" style={style}>
                  <span className="w-9 shrink-0 text-center">
                    <span className="block text-[11px] font-semibold opacity-80">{MON[Number(d.date.slice(5, 7)) - 1]}</span>
                    <span className="block text-[17px] font-bold leading-none">{Number(d.date.slice(8))}</span>
                  </span>
                  <button type="button" onClick={() => openEvent(d)} className="min-w-0 flex-1 text-left">
                    <span className={`block truncate font-semibold ${isDone ? "line-through" : ""}`}>
                      {exam && <span className="mr-1.5 rounded-full px-1.5 text-[11px] font-bold" style={{ background: tone(c), color: "var(--on-solid)" }}>Exam</span>}
                      {/* „Exam · 1st date“: das Schild sagt schon „Exam“ */}
                      {(exam && examPart(d.title)?.rest) || d.title}
                    </span>
                    <span className="block truncate text-[12px] opacity-80">
                      {isDone ? "done" : [WD[new Date(parseDay(d.date)).getDay()], days === 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`, d.time, d.source].filter(Boolean).join(" · ")}
                    </span>
                  </button>
                  {d.kind === "abgabe" && (
                    <span style={isDone || urgent ? undefined : { color: tone(c) }}>
                      <CheckButton done={isDone} onClick={() => onToggle(d.id)} label={d.title} onSolid={urgent} />
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
          {due.length > limit && (
            <button onClick={() => setAll((v) => !v)} className="mt-1.5 rounded px-1 text-[13px] font-semibold text-[var(--focus)] hover:underline">
              {all ? "Show fewer" : `Show all ${due.length}`}
            </button>
          )}
        </div>
      )}
      {hasClasses && (
        <div>
          <h2 className="mb-2 text-[15px] font-bold">Classes & events</h2>
          {pickTypes.map((t) => (
            <SlotPicker key={t} course={course} slots={pickable.filter((s) => s.type === t)} />
          ))}
          <ul className={`grid grid-cols-1 gap-1.5 ${both ? "" : "lg:grid-cols-2"}`}>
            {schedule.weekly.map((g) => {
              const first = g[0];
              const last = g[g.length - 1];
              return (
                <li key={`${first.date}${first.time}${first.title}`}>
                  <button
                    type="button"
                    onClick={() => openEvent(first)}
                    className="flex w-full items-center gap-3 rounded-[10px] bg-surface px-3.5 py-2.5 text-left hover:bg-hover"
                    style={first.color ? { boxShadow: `inset 3px 0 0 ${tone(first.color)}` } : undefined}
                  >
                    <span className="w-9 shrink-0 text-center text-[13px] font-bold">{WD[new Date(parseDay(first.date)).getDay()]}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold">{first.title}</span>
                      <span className="block truncate text-[12px] text-muted">
                        {[first.time, "weekly", `next ${new Date(parseDay(first.date)).toLocaleDateString("en-US", { month: "short", day: "numeric" })}`, `until ${new Date(parseDay(last.date)).toLocaleDateString("en-US", { month: "short", day: "numeric" })}`, first.source]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
            {schedule.single.slice(0, 4).map((e) => (
              <li key={e.id}>
                <button
                  onClick={() => openEvent(e)}
                  className="flex w-full cursor-default items-center gap-3 rounded-[10px] bg-surface px-3.5 py-2.5 text-left hover:bg-hover"
                >
                <span className="w-9 shrink-0 text-center">
                  <span className="block text-[11px] font-semibold text-muted">{WD[new Date(parseDay(e.date)).getDay()]}</span>
                  <span className="block text-[17px] font-bold leading-none">{Number(e.date.slice(8))}</span>
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-semibold">{e.title}</span>
                  <span className="block truncate text-[12px] text-muted">{[e.time, e.source].filter(Boolean).join(" · ")}</span>
                </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** Wahltermine einer Art als Chips: Klick = „das ist meiner“ → steht jede Woche im Kalender. */
function SlotPicker({ course, slots }: { course: Course; slots: ClassSlot[] }) {
  const color = colorOf(course);
  const chosen = slots.filter((s) => s.state === "chosen");
  const kind = slots[0].label.split(" · ")[0];
  return (
    <div className="mb-1.5 rounded-[10px] bg-surface px-3.5 py-2.5">
      <p className="text-[13px] font-semibold">
        {chosen.length ? `Your ${kind.toLowerCase()}` : `${kind}: pick your slot`}
        <span className="ml-1.5 font-normal text-muted">{chosen.length ? `· shown in your calendar. ${isIos() ? "Tap" : "Click"} a time to change it.` : `· ${isIos() ? "tap" : "click"} the time you go to, it then shows up in your calendar.`}</span>
      </p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {slots.map((s) => {
          const on = s.state === "chosen";
          return (
            <button
              key={s.key}
              onClick={() => void store.chooseSlot(course.id, s.key, !on)}
              aria-pressed={on}
              title={[s.room, s.source].filter(Boolean).join(" · ")}
              className="flex h-7 items-center gap-1 rounded-full px-2.5 text-[12.5px] font-semibold transition-colors"
              style={on ? { background: tone(color), color: "var(--on-solid)" } : { boxShadow: `inset 0 0 0 1.5px ${tone(color)}`, color: "var(--text)" }}
            >
              {on && <Check size={12} strokeWidth={3} aria-hidden />}
              {s.group != null && <span className="opacity-75">G{s.group}</span>}
              {WD_MON[s.weekday]} {s.start}–{s.end}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// --- Dateien ------------------------------------------------------------------

type Sort = "name" | "newest";

function Files({ course, files, freshIds, deadlines }: { course: Course; files: CourseFile[]; freshIds: string[]; deadlines: Deadline[] }) {
  const app = useApp();
  const color = colorOf(course);
  const [filter, setFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("newest"); // Neues zuerst (Rayyan)
  const [group, setGroupState] = useState<"week" | "type">(() => {
    try {
      return localStorage.getItem("studi.filesGroup") === "type" ? "type" : "week";
    } catch {
      return "week";
    }
  });
  const setGroup = (g: "week" | "type") => {
    setGroupState(g);
    try {
      localStorage.setItem("studi.filesGroup", g);
    } catch {
      // egal
    }
  };
  const [closed, setClosed] = useState<string[]>([]);
  const q = query.trim().toLowerCase();

  // „heute“ aus dem Store statt Date.now(): Rendern bleibt rein
  const since = Date.parse(`${app.today}T00:00:00`) - RECENT_DAYS * 86_400_000;
  const recent = files
    // Beispieldaten haben keine Zeit: dort zählen neue und geänderte Dateien
    .filter((f) => (f.modifiedAt ? f.modifiedAt >= since : f.isNew || Boolean(f.changeNote)))
    .sort((a, b) => (b.modifiedAt ?? 0) - (a.modifiedAt ?? 0))
    .slice(0, 6);

  // Lösung neben dem Blatt: „Solution“-Chip am Blatt, „Solution to …“ an der Lösung
  const links = linkSolutions(files);

  const sortFiles = (list: CourseFile[]) =>
    sort === "newest" ? [...list].sort((a, b) => (b.modifiedAt ?? 0) - (a.modifiedAt ?? 0)) : list;

  if (files.length === 0) {
    return (
      <p className="mt-8 rounded-[10px] bg-surface px-4 py-5 text-muted">
        {app.job?.running ? "Files are on their way…" : "No files yet. New files from ILIAS appear here by themselves."}
      </p>
    );
  }

  const matches = q
    ? files.filter(
        (f) =>
          f.name.toLowerCase().includes(q) ||
          displayName(f.name).toLowerCase().includes(q) ||
          (f.where ?? "").toLowerCase().includes(q) ||
          (f.part ?? "").toLowerCase().includes(q),
      )
    : [];
  const folders = course.folders.filter((f) => filter === "all" || f.id === filter);

  return (
    <section className="mt-8" aria-label="Files">
      <div className="flex flex-wrap items-center gap-2">
        <div role="radiogroup" aria-label="Group files" className="inline-flex gap-1 rounded-[10px] bg-sunken p-1">
          {(["week", "type"] as const).map((g) => (
            <button
              key={g}
              role="radio"
              aria-checked={group === g}
              onClick={() => setGroup(g)}
              className={`h-7 rounded-[7px] px-3 text-[13px] font-medium transition-colors ${group === g ? "bg-surface shadow-[0_1px_2px_rgba(0,0,0,0.08)]" : "text-muted hover:text-text"}`}
            >
              {g === "week" ? "By week" : "By type"}
            </button>
          ))}
        </div>
        <div role="group" aria-label="Show files" className={`min-w-0 flex-1 flex-wrap gap-1.5 ${group === "type" ? "flex" : "hidden"}`}>
          <Chip color={color} active={filter === "all"} onClick={() => setFilter("all")}>
            All <span className="opacity-70">{files.length}</span>
          </Chip>
          {course.folders.map((f) => (
            <Chip key={f.id} color={color} active={filter === f.id} onClick={() => setFilter(f.id)}>
              <FolderBadge name={f.name} category={f.category} color={color} size={18} />
              {f.name} <span className="opacity-70">{f.files.length}</span>
            </Chip>
          ))}
        </div>
        <label className="flex h-8 w-[200px] items-center gap-2 rounded-lg bg-surface px-2.5 shadow-[inset_0_0_0_1px_var(--line)] focus-within:shadow-[inset_0_0_0_2px_var(--focus)]">
          <Search size={13} className="shrink-0 text-muted" aria-hidden />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQuery("")}
            placeholder={`Search in ${course.name}`}
            aria-label={`Search files in ${course.name}`}
            className="min-w-0 flex-1 bg-transparent text-[13px] outline-none placeholder:text-muted"
          />
          {query && (
            <button onClick={() => setQuery("")} aria-label="Clear" className="text-muted">
              <X size={12} aria-hidden />
            </button>
          )}
        </label>
        {group === "week" && <span className="flex-1" />}
        <select
          hidden={group === "week"}
          value={sort}
          onChange={(e) => setSort(e.target.value as Sort)}
          aria-label="Sort files"
          className="h-8 rounded-lg bg-surface px-2 text-[13px] shadow-[inset_0_0_0_1px_var(--line)] outline-none"
        >
          <option value="name">By number</option>
          <option value="newest">Newest first</option>
        </select>
      </div>

      {q ? (
        <div className="mt-4">
          {matches.length === 0 ? (
            <p className="rounded-[10px] bg-surface px-4 py-5 text-muted">No file in {course.name} matches “{query}”.</p>
          ) : (
            <ul className="rounded-[10px] bg-surface px-1.5 py-1">
              {sortFiles(matches).map((f) => (
                <FileRow key={f.id} file={f} color={color} highlight={q} solutions={links.solutionsOf.get(f.id)} sheet={links.sheetOf.get(f.id)} />
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="mt-5 flex flex-col gap-5">
          {filter === "all" && freshIds.length > 0 && app.mode === "desktop" && (
            <div className="flex items-center justify-between rounded-[10px] bg-[var(--c-green-soft)] px-4 py-2.5 text-[13px]">
              <span>
                <strong className="font-semibold">{freshIds.length} new {freshIds.length === 1 ? "file" : "files"}</strong> since you last looked.
              </span>
              <button onClick={() => void store.markSeen(freshIds)} className="rounded font-semibold text-[var(--focus)] hover:underline">
                Mark all as seen
              </button>
            </div>
          )}
          {group === "week" && <WeekFiles course={course} links={links} deadlines={deadlines} />}
          {group === "type" && filter === "all" && recent.length > 0 && (
            <section>
              <h3 className="mb-2 text-[15px] font-bold">Recently added</h3>
              <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                {recent.map((f) => (
                  <RecentCard key={`r-${f.id}`} file={f} color={color} folder={course.folders.find((x) => x.files.includes(f))?.name} />
                ))}
              </ul>
            </section>
          )}
          {group === "type" && folders.map((f) => {
            const isOpen = !closed.includes(f.id);
            return (
              <section key={f.id}>
                <button
                  onClick={() => setClosed((c) => (c.includes(f.id) ? c.filter((x) => x !== f.id) : [...c, f.id]))}
                  aria-expanded={isOpen}
                  className="group/h -ml-1.5 mb-2 flex items-center gap-2 rounded-md px-1.5 py-1 text-[15px] font-bold hover:bg-hover"
                >
                  <FolderBadge name={f.name} category={f.category} color={color} />
                  {f.name}
                  <span className="rounded-full px-2 py-px text-[12px] font-semibold" style={{ background: tone(color, "soft"), color: tone(color, "ink") }}>
                    {f.files.length}
                  </span>
                  {isOpen ? (
                    <ChevronDown size={15} className="text-muted opacity-0 transition-opacity group-hover/h:opacity-100" aria-hidden />
                  ) : (
                    <ChevronRight size={15} className="text-muted" aria-hidden />
                  )}
                </button>
                {isOpen && (
                  <ul className="rounded-[10px] bg-surface px-1.5 py-1">
                    {sortFiles(f.files).map((x) => (
                      <FileRow key={x.id} file={x} color={color} solutions={links.solutionsOf.get(x.id)} sheet={links.sheetOf.get(x.id)} />
                    ))}
                  </ul>
                )}
              </section>
            );
          })}
        </div>
      )}
    </section>
  );
}

// Dateien nach Themenwochen (lib/weeks.ts): neueste Woche oben, diese und letzte Woche offen; die Art steht als Tag an jeder Datei.
// Übungen stehen beim Thema; wann die Übung ist (oder die Abgabe), steht in der Unterzeile der Datei.
function WeekFiles({ course, links, deadlines }: { course: Course; links: ReturnType<typeof linkSolutions>; deadlines: Deadline[] }) {
  const color = colorOf(course);
  const weeks = useWeeks(course);
  const today = useApp().today;
  const hints = useMemo(() => sessionHints(course, weeks, deadlines, today || new Date().toISOString().slice(0, 10)), [course, weeks, deadlines, today]);
  const subOf = (f: CourseFile) => {
    const h = hints.get(f.id);
    if (!h) return undefined;
    // Ordner einer ILIAS-Sitzung („Session Oct 28“) sagt dasselbe wie der Hinweis
    return [sessionHintText(h), f.part, h.from === "ilias" ? null : shortWhere(f.where)].filter(Boolean).join(" · ");
  };
  const reviewedWeeks = useReviewedWeeks(course.id);
  const ordered: Week[] = [...weeks.filter((w) => w.kind === "week").reverse(), ...weeks.filter((w) => w.kind !== "week")];
  const cur = Math.max(0, ordered.findIndex((w) => w.current));
  const [toggled, setToggled] = useState<string[]>([]);
  const defaultOpen = (w: Week, i: number) => w.kind === "week" && i <= cur + 1;
  const isOpen = (w: Week, i: number) => defaultOpen(w, i) !== toggled.includes(w.key);
  const toggle = (k: string) => setToggled((t) => (t.includes(k) ? t.filter((x) => x !== k) : [...t, k]));

  return (
    <div className="flex flex-col gap-3">
      {ordered.map((w, i) => {
        const open = isOpen(w, i);
        return (
          <section key={w.key} className="relative rounded-[12px] bg-surface" style={w.current ? { boxShadow: `inset 3px 0 0 ${tone(color)}` } : undefined}>
            <button onClick={() => toggle(w.key)} aria-expanded={open} className="flex w-full items-center gap-3 px-4 py-3 pr-40 text-left">
              <span className="min-w-0 flex-1">
                <span className="flex flex-wrap items-baseline gap-x-2">
                  <span className="text-[15px] font-bold">{w.kind === "week" ? `Week ${w.n}` : weekLabel(w)}</span>
                  {w.kind === "week" && w.title && <span className="min-w-0 truncate text-[15px] font-semibold" style={{ color: tone(color, "ink") }}>{w.title}</span>}
                  {w.current && (
                    <span className="rounded-full px-2 py-px text-[11px] font-bold" style={{ background: tone(color), color: "var(--on-solid)" }}>
                      This week
                    </span>
                  )}
                </span>
                <span className="block text-[12px] text-muted">
                  {[w.range, `${w.files.length} ${w.files.length === 1 ? "file" : "files"}`, summaryOf(w)].filter(Boolean).join(" · ")}
                </span>
              </span>
              {open ? <ChevronDown size={16} className="shrink-0 text-muted" aria-hidden /> : <ChevronRight size={16} className="shrink-0 text-muted" aria-hidden />}
            </button>
            {w.kind === "week" && (
              <label
                className="absolute right-12 top-3.5 flex cursor-default items-center gap-1.5 rounded-md px-1.5 py-0.5 text-[12px] font-medium text-muted hover:bg-hover"
                title="Mark this week as worked through (lecture read, sheet done)"
              >
                <input
                  type="checkbox"
                  checked={reviewedWeeks.includes(w.key)}
                  onChange={(e) => setWeekReviewed(course.id, w.key, e.target.checked)}
                  className="size-3.5"
                  style={{ accentColor: tone(color) }}
                />
                {reviewedWeeks.includes(w.key) ? "Reviewed" : "Mark reviewed"}
              </label>
            )}
            {open && (
              <ul className="px-1.5 pb-2">
                {w.files.map((x) => (
                  <FileRow
                    key={x.file.id}
                    file={x.file}
                    folder={x.folder}
                    color={color}
                    sub={subOf(x.file)}
                    solutions={links.solutionsOf.get(x.file.id)}
                    sheet={links.sheetOf.get(x.file.id)}
                  />
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}

/** „Lecture, exercise, solution“ als kurze Übersicht im Kopf einer Woche. */
function summaryOf(w: Week) {
  const has = (r: Role) => w.files.some((x) => x.role === r);
  const parts = [has("lecture") && "lecture", has("exercise") && "exercise", has("solution") && "solution", (has("reading") || has("selfstudy")) && "reading"].filter(Boolean);
  return parts.length ? parts.join(", ") : null;
}

function Chip({ active, color, onClick, children }: { active: boolean; color: CourseColor; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex h-8 items-center gap-1.5 rounded-full pl-2 pr-3.5 text-[13px] font-medium transition-colors first:pl-3.5 ${active ? "" : "bg-surface hover:bg-hover"}`}
      style={active ? { background: tone(color, "soft"), color: tone(color, "ink"), boxShadow: `inset 0 0 0 1.5px ${tone(color)}` } : undefined}
    >
      {children}
    </button>
  );
}

// Karte für „Recently added“: zarte Kursfläche, großes Datei-Symbol, Klick öffnet die Datei.
function RecentCard({ file, color, folder }: { file: CourseFile; color: CourseColor; folder?: string }) {
  const desktop = useApp().mode === "desktop";
  const changed = Boolean(file.changeNote);
  return (
    <li>
      <button
        onClick={() => store.openFile(file.path, file.id)}
        title={desktop ? `Open ${file.name}` : file.name}
        className="group flex w-full items-center gap-3 rounded-[10px] px-3 py-2.5 text-left transition-[box-shadow,transform] hover:shadow-[inset_0_0_0_1.5px_var(--ring)] active:scale-[0.99]"
        style={{ background: tone(color, "soft"), "--ring": tone(color) } as React.CSSProperties}
      >
        <DocTile name={file.name} kind={file.kind} color={color} solid size={38} />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold" style={{ color: tone(color, "ink") }}>
            {displayName(file.name)}
          </span>
          <span className="mt-0.5 flex items-center gap-1.5 truncate text-[12px] text-muted">
            {changed ? (
              <span className="rounded-full bg-warn-soft px-1.5 font-semibold text-warn">updated</span>
            ) : (
              file.isNew && <span className="rounded-full bg-surface px-1.5 font-semibold text-[var(--c-green-ink)]">new</span>
            )}
            <span className="truncate">{[file.updated, folder].filter(Boolean).join(" · ")}</span>
          </span>
        </span>
      </button>
    </li>
  );
}

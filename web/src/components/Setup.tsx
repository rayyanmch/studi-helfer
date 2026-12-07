"use client";

import { useEffect, useRef, useState } from "react";
import { AlertCircle, Check, ExternalLink, RotateCw, X } from "lucide-react";
import { Button, Notice, Spinner, Stage, colorOf, folderPlace, nameOf, tone } from "./ui";
import type { Course } from "@/lib/mock-data";
import * as store from "@/lib/app-store";
import { useApp } from "@/lib/app-store";
import { deviceWord, isIos } from "@/lib/platform";
import { sync, useSync } from "@/lib/sync";
import { markConsentAsked, setConsent, useTelemetryConsent } from "@/lib/telemetry";

type Tab = "current" | "past";

// ILIAS-Magazin (Kurssuche). ILIAS listet in „Meine Kurse“ nur Kurse, denen man beigetreten ist.
const ILIAS_COURSES = "https://www.ilias.uni-koeln.de/ilias/goto.php?target=root_1&client_id=uk";

export function Setup({
  selected,
  onChange,
  onStart,
  onCancel,
}: {
  selected: string[];
  onChange: (ids: string[]) => void;
  onStart: (videos: boolean) => Promise<string | null>;
  onCancel?: () => void; // „Back“, wenn schon eingerichtet (Kurse ändern)
}) {
  const app = useApp();
  const [tab, setTab] = useState<Tab>("current");
  const [videos, setVideos] = useState(false);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  // In der Mac-App: Kurse live von ILIAS holen
  useEffect(() => {
    if (app.mode === "desktop" && app.setupStatus === "idle") void store.loadSetupCourses();
  }, [app.mode, app.setupStatus]);

  // Neues Gerät mit Ordo-Konto: Kurse vorauswählen wie auf dem anderen Gerät (Records „course“, docs/sync.md).
  // Nur bei der ersten Einrichtung und nur, solange man selbst noch nichts angetippt hat.
  const account = useSync();
  const touched = useRef(false);
  const [likeOther, setLikeOther] = useState(false);
  const firstSetup = !onCancel;
  const setupCourses = app.setupCourses;
  useEffect(() => {
    if (!firstSetup || !account.signedIn || app.setupStatus !== "ready" || !setupCourses.length || touched.current) return;
    let live = true;
    void sync
      .remoteCourses()
      .then((remote) => {
        if (!live || touched.current) return;
        const chosen = Object.entries(remote).filter(([, c]) => c.selected);
        const on = new Set(chosen.map(([id]) => id));
        const ids = setupCourses.filter((m) => (m.parts ?? [{ id: m.id }]).some((p) => on.has(p.id))).map((m) => m.id);
        if (!ids.length) return;
        touched.current = true; // nur einmal übernehmen
        onChange(ids);
        if (chosen.some(([, c]) => c.videos)) setVideos(true);
        setLikeOther(true);
      })
      .catch(() => {
        // ohne Netz: Vorauswahl wie bisher
      });
    return () => {
      live = false;
    };
  }, [firstSetup, account.signedIn, app.setupStatus, setupCourses, onChange]);

  // Nutzungsstatistik: Frage am Ende der ersten Einrichtung (docs/telemetry.md). Standard aus, nichts vorausgewählt.
  const stats = useTelemetryConsent();
  const statsOpen = firstSetup && stats.available && !stats.asked;
  const [statsSeen, setStatsSeen] = useState(false); // nach der Antwort bleibt eine kurze Bestätigung stehen
  if (statsOpen && !statsSeen) setStatsSeen(true);
  const statsShown = statsOpen || (statsSeen && stats.available);

  const start = async () => {
    // Frage gesehen und ohne Antwort weiter: bleibt aus, die Startseite fragt nicht noch einmal
    if (statsOpen) markConsentAsked();
    setStarting(true);
    setStartError(null);
    const err = await onStart(videos);
    setStarting(false);
    if (err) setStartError(err);
  };

  const courses = app.setupCourses;
  const loading = app.mode === "desktop" && (app.setupStatus === "loading" || app.setupStatus === "idle");
  // Quellen der Kursliste: ILIAS (Uni Köln) und/oder Moodle (andere Hochschulen); nur Moodle → Texte und Links zu Moodle
  const sources = app.mode === "desktop" ? app.setupSources : ["ilias"];
  const withIlias = sources.includes("ilias");
  const lms = withIlias && sources.includes("moodle") ? "ILIAS and Moodle" : withIlias ? "ILIAS" : "Moodle";
  const moodleCourses = !withIlias && app.moodle?.url ? `${app.moodle.url}/course/index.php` : null;
  const current = courses.filter((c) => c.semester !== "past");
  const past = courses.filter((c) => c.semester === "past");
  const list = tab === "current" ? current : past;
  const n = selected.length;

  const toggle = (id: string) => {
    touched.current = true;
    setLikeOther(false);
    onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
  };
  const allOn = list.every((c) => selected.includes(c.id));
  const toggleAll = () => {
    touched.current = true;
    setLikeOther(false);
    onChange(allOn ? selected.filter((id) => !list.some((c) => c.id === id)) : [...new Set([...selected, ...list.map((c) => c.id)])]);
  };

  return (
    <Stage width={680}>
      <h1 className="text-[28px] font-bold leading-tight tracking-[-0.02em]">What should go on your {deviceWord()}?</h1>
      <p className="mt-1.5 text-muted">Pick the courses you need. You can change this later.</p>
      {likeOther && !loading && app.setupStatus === "ready" && (
        <p className="mt-2 text-[13px] text-muted" role="status">
          Selected like on your other device.
        </p>
      )}

      {loading && (
        <p className="mt-8 flex items-center gap-2.5 rounded-[12px] bg-surface px-4 py-5 text-muted" aria-live="polite">
          <Spinner /> Looking up your courses on {lms}… <span className="text-[12px]">(up to a minute the first time)</span>
        </p>
      )}
      {app.setupStatus === "error" && (
        <div className="mt-8">
          <Notice tone="danger" icon={<AlertCircle size={16} aria-hidden />} action={<Button onClick={() => void store.loadSetupCourses()}>Try again</Button>}>
            {app.setupError ?? "Could not load your courses."}
          </Notice>
        </div>
      )}
      {!loading && app.setupStatus !== "error" && (
      <>
      {/* Eine Quelle ließ sich nicht laden (z. B. Moodle-Anmeldung abgelaufen): die andere geht trotzdem */}
      {app.setupError && (
        <p role="status" className="mt-6 flex items-start gap-1.5 text-[13px] font-medium text-warn">
          <AlertCircle size={14} className="mt-[3px] shrink-0" aria-hidden /> {app.setupError}
        </p>
      )}

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label="Semester" className="inline-flex rounded-[9px] bg-sunken p-[3px]">
          <TabButton active={tab === "current"} onClick={() => setTab("current")}>
            This semester
          </TabButton>
          <TabButton active={tab === "past"} onClick={() => setTab("past")}>
            Earlier <span className="opacity-60">{past.length}</span>
          </TabButton>
        </div>
        {list.length > 0 && (
          <button onClick={toggleAll} className="rounded-md px-2 py-1 font-semibold text-[var(--focus)] hover:bg-hover">
            {allOn ? "Deselect all" : "Select all"}
          </button>
        )}
      </div>

      {list.length === 0 ? (
        <NoCourses
          past={tab === "past"}
          hasPast={past.length > 0}
          onShowPast={() => setTab("past")}
          desktop={app.mode === "desktop"}
          moodleCourses={moodleCourses}
        />
      ) : (
        <>
          <ul className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2" aria-label="Courses">
            {list.map((c) => (
              <li key={c.id}>
                <CourseTile course={c} on={selected.includes(c.id)} onToggle={() => toggle(c.id)} />
              </li>
            ))}
          </ul>
          {tab === "current" && (
            <p className="mt-2.5 text-[12px] text-muted">
              {moodleCourses ? "Missing a course? Moodle only lists courses you’re enrolled in." : "Missing a course? ILIAS only lists courses you have joined."}{" "}
              <a
                href={moodleCourses ?? ILIAS_COURSES}
                target="_blank"
                rel="noreferrer"
                className="rounded font-semibold text-[var(--focus)] hover:underline"
              >
                {moodleCourses ? "Find it in Moodle" : "Join it in ILIAS"}
              </a>
              {app.mode === "desktop" && (
                <>
                  , then{" "}
                  <button onClick={() => void store.loadSetupCourses()} className="rounded font-semibold text-[var(--focus)] hover:underline">
                    look again
                  </button>
                </>
              )}
              .
            </p>
          )}
        </>
      )}

      {/* Videos sind nur bei ILIAS eine eigene Wahl (Moodle lädt, was im Kurs liegt) */}
      {withIlias && (
      <label className="mt-5 flex cursor-default items-center gap-3 rounded-[12px] bg-surface px-4 py-3">
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">Include videos</span>
          <span className="block text-[12px] text-muted">Lecture recordings take up a lot of space.</span>
        </span>
        <input type="checkbox" role="switch" checked={videos} onChange={(e) => setVideos(e.target.checked)} className="peer sr-only" />
        <span
          aria-hidden
          className={`relative h-[22px] w-[38px] shrink-0 rounded-full transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--focus)] ${
            videos ? "bg-accent" : "bg-line"
          }`}
        >
          <span
            className={`absolute top-[2px] size-[18px] rounded-full bg-white shadow-sm transition-[left] duration-200 ${videos ? "left-[18px]" : "left-[2px]"}`}
          />
        </span>
      </label>
      )}

      {statsShown && (
        <div className="mt-3">
          {stats.asked ? (
            <p className="rounded-[12px] bg-surface px-4 py-3 text-[13px] text-muted" role="status">
              {stats.consent ? "Thanks. Usage stats are on." : "Usage stats stay off."} You can change this anytime in Settings.
            </p>
          ) : (
            <StatsConsent />
          )}
        </div>
      )}

      {startError && (
        <p role="alert" className="mt-5 flex items-center gap-1.5 text-[13px] font-medium text-danger">
          <AlertCircle size={14} aria-hidden /> {startError}
        </p>
      )}

      <div className="mt-6 flex flex-wrap items-center gap-4">
        {/* iPad: Zielordner ist fest (Ordo in der Dateien-App), nichts zu wählen */}
        {isIos() ? (
          <span className="flex-1" />
        ) : (
          <span className="flex-1 text-[12px] text-muted">
            <span title={app.targetDir}>Saving to {folderPlace(app.targetDir)}</span>{" "}
            <button onClick={() => void store.chooseFolder()} className="rounded font-semibold text-[var(--focus)] hover:underline">
              change
            </button>
          </span>
        )}
        {onCancel && (
          <button onClick={onCancel} className="h-10 rounded-[10px] px-4 font-semibold hover:bg-hover">
            Back
          </button>
        )}
        <button
          onClick={() => void start()}
          disabled={n === 0 || starting}
          className="no-drag flex h-10 items-center gap-2 rounded-[10px] bg-accent px-5 text-[14px] font-semibold text-on-accent transition-opacity hover:opacity-90 disabled:opacity-35"
        >
          {starting ? (
            <>
              <Spinner /> Saving…
            </>
          ) : n === 0 ? (
            "Pick at least one course"
          ) : onCancel ? (
            `Save, ${n} ${n === 1 ? "course" : "courses"}`
          ) : (
            `Get ${n} ${n === 1 ? "course" : "courses"}`
          )}
        </button>
      </div>
      </>
      )}
    </Stage>
  );
}

/**
 * Frage nach der Nutzungsstatistik (Einrichtung und einmal auf der Startseite). Text aus docs/telemetry.md.
 * Beide Knöpfe gleich groß und gleich aussehend, keiner vorausgewählt; das Kreuz (closable) heißt „No thanks“.
 */
export function StatsConsent({ closable = false }: { closable?: boolean }) {
  const lms = store.moodleOnly(useApp()) ? "Moodle" : "ILIAS"; // nur Moodle (andere Hochschulen): „Moodle“
  return (
    <section aria-labelledby="stats-consent-title" className="relative rounded-[12px] bg-surface px-4 py-3.5">
      <h2 id="stats-consent-title" className={`font-semibold ${closable ? "pr-8" : ""}`}>
        Help improve Ordo
      </h2>
      <p className="mt-1 max-w-[560px] text-[13px] leading-snug text-muted">
        Share anonymous usage stats: which parts of Ordo you open and whether fetching from {lms} works. Never your files, courses, mails or
        searches. You can turn it off anytime in Settings.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={() => setConsent(true)} className="min-w-[120px]">
          Share stats
        </Button>
        <Button onClick={() => setConsent(false)} className="min-w-[120px]">
          No thanks
        </Button>
      </div>
      {closable && (
        <button
          onClick={() => setConsent(false)}
          aria-label="No thanks"
          className="absolute right-2.5 top-2.5 flex size-7 items-center justify-center rounded-md text-muted hover:bg-hover"
        >
          <X size={14} aria-hidden />
        </button>
      )}
    </section>
  );
}

// Leere Liste: Erstis sind in den ersten Tagen oft noch keinem ILIAS-Kurs beigetreten. Statt einer leeren
// Seite mit grauem Knopf sagen, was zu tun ist, und erneut nachsehen lassen.
function NoCourses({
  past,
  hasPast,
  onShowPast,
  desktop,
  moodleCourses,
}: {
  past: boolean;
  hasPast: boolean;
  onShowPast: () => void;
  desktop: boolean;
  moodleCourses: string | null; // nur Moodle: Kursübersicht der Moodle-Seite
}) {
  if (past) {
    return <p className="mt-3 rounded-[12px] bg-surface px-4 py-5 text-muted">No courses from earlier semesters.</p>;
  }
  return (
    <div className="mt-3 rounded-[12px] bg-surface px-5 py-5">
      <p className="font-semibold">No courses for this semester yet</p>
      <p className="mt-1 text-[13px] text-muted">
        {moodleCourses
          ? "Moodle only lists courses you’re enrolled in. Find your courses in Moodle and enroll, or ask your lecturer to add you. Then come back here and look again."
          : "ILIAS only lists courses you have joined. Find each of your courses in ILIAS and click “Join”. Then come back here and look again."}
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <a
          href={moodleCourses ?? ILIAS_COURSES}
          target="_blank"
          rel="noreferrer"
          className="no-drag inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 text-[13px] font-semibold text-on-accent hover:opacity-90"
        >
          <ExternalLink size={14} aria-hidden /> {moodleCourses ? "Find courses in Moodle" : "Find courses in ILIAS"}
        </a>
        {desktop && (
          <Button onClick={() => void store.loadSetupCourses()}>
            <RotateCw size={13} aria-hidden /> Look again
          </Button>
        )}
        {hasPast && (
          <button onClick={onShowPast} className="rounded-md px-2 py-1 text-[13px] font-semibold text-[var(--focus)] hover:bg-hover">
            Show earlier courses
          </button>
        )}
      </div>
    </div>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`h-7 rounded-[7px] px-3.5 transition-colors ${active ? "bg-surface font-semibold shadow-sm" : "text-muted hover:text-text"}`}
    >
      {children}
    </button>
  );
}

// Variante K2: ausgewählte Kachel ist zart in der Kursfarbe gefärbt, Haken im Kreis.
function CourseTile({ course, on, onToggle }: { course: Course; on: boolean; onToggle: () => void }) {
  const c = colorOf(course);
  return (
    <button
      onClick={onToggle}
      aria-pressed={on}
      className="relative flex min-h-[88px] w-full flex-col justify-center rounded-[12px] py-3.5 pl-4 pr-11 text-left transition-colors duration-150 hover:brightness-[0.985]"
      style={{ background: on ? tone(c, "soft") : "var(--surface)" }}
    >
      <span className="block font-semibold leading-snug">{nameOf(course)}</span>
      <span className="mt-1 block text-[12px]" style={{ color: on ? tone(c, "ink") : "var(--muted)" }}>
        {course.note ?? `${course.lecturer}, ${course.total} files`}
      </span>
      <span
        aria-hidden
        className="absolute right-3.5 top-3.5 flex size-5 items-center justify-center rounded-full transition-colors"
        style={on ? { background: tone(c), color: "var(--on-solid)" } : { boxShadow: `inset 0 0 0 2px ${tone(c)}` }}
      >
        {on && <Check size={11} strokeWidth={3.4} />}
      </span>
    </button>
  );
}

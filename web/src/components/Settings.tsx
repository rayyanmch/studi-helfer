"use client";

// Einstellungen (⌘, oder Profilmenü): Ordo-Konto (Abgleich zwischen Geräten), Sync-Zeitplan, Kalender (KLIPS-Stundenplan), Mac, Uni-Konto.
// iPad/iPhone: kein Zeitplan (iOS entscheidet, wann die App im Hintergrund holen darf), kein Start beim Login.

import { useEffect, useRef, useState } from "react";
import { AlertCircle, CalendarPlus, Check, ExternalLink, FolderOpen, Trash2, X } from "lucide-react";
import { Button, Spinner, folderPlace } from "./ui";
import { AccountSection } from "./AccountSection";
import * as store from "@/lib/app-store";
import { useApp } from "@/lib/app-store";
import type { SyncEvery } from "@/lib/desktop";
import { mailAvailable } from "@/lib/google";
import { deviceWord, isIos } from "@/lib/platform";
import { studyAvailable } from "@/lib/study";
import { PRIVACY_URL } from "@/lib/links";
import { setConsent, telemetrySupported, useTelemetryConsent } from "@/lib/telemetry";
import { getUpdater, useUpdate, type UpdateChannel } from "@/lib/updates";

const EVERY: [SyncEvery, string][] = [
  ["30m", "Every 30 minutes"],
  ["1h", "Every hour"],
  ["3h", "Every 3 hours"],
  ["daily", "Once a day"],
];

const UNI_LINKS: [string, string, string][] = [
  ["KLIPS", "Timetable, exam registration, semester fee, student ID", "https://klips2.uni-koeln.de"],
  ["ILIAS", "Course pages, forums, submissions", "https://www.ilias.uni-koeln.de/ilias/"],
  ["Uni mail on the web", "Your @smail.uni-koeln.de mailbox", "https://sogo.uni-koeln.de"],
  ["First steps", "Checklist for new students", "https://studierende.uni-koeln.de/erstsemester/erste_schritte/index_ger.html"],
  ["Student advice (ZSB)", "Questions about your studies, uni glossary", "https://zsb.uni-koeln.de"],
  ["Psychological counselling", "Free first appointments (Studierendenwerk)", "https://www.kstw.de/en/beratung/psychological-counseling"],
];

export function Settings({ onClose, onEditCourses, onLogout }: { onClose: () => void; onEditCourses: () => void; onLogout: () => void }) {
  const app = useApp();
  const desktop = app.mode === "desktop";
  const ios = isIos();
  const device = deviceWord();
  const dialog = useRef<HTMLDivElement>(null);
  const stats = useTelemetryConsent();

  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    dialog.current?.focus({ preventScroll: true });
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  return (
    <div className="no-drag fixed inset-0 z-50 flex items-start justify-center bg-black/25 p-6 pt-[8vh]" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={dialog}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label="Settings"
        className="scroll max-h-[84vh] w-[560px] max-w-full rounded-[14px] bg-bg shadow-[0_0_0_1px_var(--line),0_24px_60px_rgba(0,0,0,0.25)] outline-none focus:outline-none focus-visible:shadow-[0_0_0_1px_var(--line),0_24px_60px_rgba(0,0,0,0.25)]"
      >
        <header className="sticky top-0 z-10 flex items-center justify-between bg-bg px-6 pb-3 pt-5">
          <h2 className="text-[20px] font-bold">Settings</h2>
          <button onClick={onClose} aria-label="Close" className="flex size-8 items-center justify-center rounded-md text-muted hover:bg-hover">
            <X size={16} aria-hidden />
          </button>
        </header>
        <div className="flex flex-col gap-6 px-6 pb-6">
          {/* Ordo-Konto: nur wenn der Abgleich beim Bauen eingerichtet wurde (sonst unsichtbar) */}
          <AccountSection />

          <Section title="New files">
            {ios ? (
              <Row label="Check for new files in the background" hint={`Your ${device} decides when, usually a few times a day.`}>
                <Toggle on={app.schedule.enabled} onChange={(on) => void store.setSchedule(on, app.schedule.time)} disabled={!desktop} />
              </Row>
            ) : (
              <Row label="Get new files automatically" hint="Runs in the background, even when the app is closed.">
                <Toggle on={app.schedule.enabled} onChange={(on) => void store.setSchedule(on, app.schedule.time)} disabled={!desktop} />
              </Row>
            )}
            {!ios && app.schedule.enabled && (
              <Row label="How often">
                <select
                  value={app.schedule.every}
                  onChange={(e) => void store.setSchedule(true, app.schedule.time, e.target.value as SyncEvery)}
                  disabled={!desktop}
                  aria-label="How often to get new files"
                  className="h-8 rounded-lg bg-surface px-2 shadow-[inset_0_0_0_1px_var(--line)] outline-none"
                >
                  {EVERY.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Row>
            )}
            {!ios && app.schedule.enabled && app.schedule.every === "daily" && (
              <Row label="Time">
                <input
                  type="time"
                  value={app.schedule.time}
                  onChange={(e) => e.target.value && void store.setSchedule(true, e.target.value)}
                  disabled={!desktop}
                  className="h-8 rounded-lg bg-surface px-2 shadow-[inset_0_0_0_1px_var(--line)] outline-none"
                />
              </Row>
            )}
            <Row label="Last checked" hint={app.lastSync}>
              <Button onClick={() => void store.syncNow()} disabled={!desktop || Boolean(app.job?.running)}>
                {app.job?.running ? "Updating…" : "Get new files now"}
              </Button>
            </Row>
          </Section>

          <Calendars />

          <Section title={device}>
            <Row label="Notifications" hint={ios ? "Reminders before deadlines and exams." : "New files, and reminders before deadlines and exams."}>
              <Toggle on={app.notifications} onChange={(on) => void store.setNotifications(on)} disabled={!desktop} />
            </Row>
            {!ios && (
              <Row label="Open at login" hint="Starts quietly in the background.">
                <Toggle on={app.launchAtLogin} onChange={(on) => void store.setLaunchAtLogin(on)} disabled={!desktop} />
              </Row>
            )}
            {!ios && <UpdateChannelRow />}
            <Row label="Folder" hint={`Your files are in ${folderPlace(app.targetDir)}.`}>
              <Button onClick={() => store.revealFile(app.targetPath ?? undefined)} disabled={!desktop}>
                <FolderOpen size={14} aria-hidden /> {ios ? "Show in Files" : "Show in Finder"}
              </Button>
            </Row>
          </Section>

          <Section title="University">
            <Row
              label={
                store.moodleOnly(app) ? `Signed in as ${app.moodle?.username ?? ""}` : app.user ? `Signed in as ${app.user}` : "Not signed in"
              }
              hint={store.moodleOnly(app) ? `Moodle · ${store.moodleSiteName(app.moodle?.url)}` : "University of Cologne"}
            >
              <div className="flex gap-2">
                <Button
                  onClick={() => {
                    onClose();
                    onEditCourses();
                  }}
                >
                  Change courses
                </Button>
                <Button
                  onClick={() => {
                    onClose();
                    onLogout();
                  }}
                  className="text-danger"
                >
                  Sign out
                </Button>
              </div>
            </Row>
            {/* Mit ILIAS und Moodle: Moodle-Konto als eigene Zeile; nur Moodle: die Zeile oben zeigt das Moodle-Konto */}
            {app.loggedIn && app.moodle?.signedIn && (
              <Row label={`Moodle: ${app.moodle.username ?? ""}`} hint={store.moodleSiteName(app.moodle.url)} />
            )}
          </Section>

          {/* Erstis kennen die vielen Portale noch nicht: die wichtigsten an einer Stelle (Quellen: Uni-Seiten, geprüft 2026-11-21) */}
          <Section title="Uni links">
            {UNI_LINKS.map(([label, hint, href]) => (
              <Row key={href} label={label} hint={hint}>
                <a
                  href={href}
                  target="_blank"
                  rel="noreferrer"
                  aria-label={`Open ${label}`}
                  className="no-drag inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-[13px] font-semibold hover:bg-hover"
                >
                  <ExternalLink size={13} aria-hidden /> Open
                </a>
              </Row>
            ))}
          </Section>

          {/* Was wo bleibt, in einfachen Worten (Vertrauen für alle, nicht nur für Technikinteressierte) */}
          <Section title="Privacy">
            {/* Nutzungsstatistik (docs/telemetry.md): Standard aus, Ausschalten löscht die Kennung hier und auf dem Server */}
            {telemetrySupported && (
              <Row label="Share anonymous usage stats" hint="Which parts of Ordo you open and whether fetching works.">
                <Toggle on={stats.consent} onChange={setConsent} disabled={!stats.available} />
              </Row>
            )}
            {telemetrySupported && (
              <Row
                label="What usage stats include"
                hint={`A random ID (not linked to your account), the app version and which features you use. Never your files, courses, mails, searches or uni username. Turning it off deletes the ID on this ${device} and its data on our server.`}
              />
            )}
            <Row
              label="Your password"
              hint={`Saved only on this ${device}. Used only to sign in to ILIAS${mailAvailable() ? " (and your uni mail, if you connect it)" : ""}.`}
            />
            <Row label="Your files" hint={`Saved in your Uni folder on this ${device}. Nothing is uploaded${studyAvailable() && !ios ? " unless you use Study" : ""}.`} />
            <Row label="Deadlines" hint={`Found with simple rules on your ${device}. Nothing is sent to an AI.`} />
            {/* iPad: Study nur zum Lernen, dort geht nichts an Claude */}
            {studyAvailable() && !ios && (
              <Row
                label="Study"
                hint={`Only when you ask for a summary, study sheet or flashcards, the text of those files goes to Claude (Anthropic) through Claude Code on this ${device}. Your password never does.`}
              />
            )}
            {!ios && telemetrySupported && (
              <Row label="Update checks" hint="Once an hour Ordo checks for a new version, through our server or GitHub. Our server only counts how many apps ask, without any ID." />
            )}
            {telemetrySupported && (
              <Row label="Ordo account" hint="If you use one, we count how many devices were active each day. Only totals, no history per device." />
            )}
            <Row label="Mensa" hint="The menu is public. The app sends nothing about you." />
            <Row label="Weather" hint="Comes from the German Weather Service (DWD) through Bright Sky, for your university’s location. Nothing about you is sent." />
            <Row label="Map" hint="The campus map and the places are built into Ordo and work offline. Nothing is loaded from a map server." />
            {mailAvailable() && (
              <Row label="Mail and classes" hint={`To spot cancelled or moved classes, your mails are checked with simple rules on this ${device}. Nothing is sent to an AI.`} />
            )}
            {PRIVACY_URL && (
              <Row label="Privacy policy" hint="The full version, with your rights and who to contact.">
                <a href={PRIVACY_URL} target="_blank" rel="noopener noreferrer" className="shrink-0 rounded font-semibold text-[var(--focus)] hover:underline">
                  Open
                </a>
              </Row>
            )}
          </Section>

          {/* Pflicht-Quellenangaben (OpenStreetMap: ODbL, Deutscher Wetterdienst: CC BY 4.0) und Open-Source-Bausteine */}
          <Section title="Acknowledgements">
            <Row
              label="Data"
              hint="Map data © OpenStreetMap contributors (ODbL), map tiles by Protomaps. Weather data: Deutscher Wetterdienst (CC BY 4.0), via Bright Sky, simplified by Ordo. Mensa menus from the Kölner Studierendenwerk."
            />
            <Row
              label="Open-source software"
              hint={`Ordo is built with ${isIos() ? "Capacitor, Python (PSF License), PFERD, aiohttp, requests, urllib3, Beautiful Soup, pypdf, rich, Pygments, keyring, certifi" : "Electron, Python (PSF License), PFERD, requests, Beautiful Soup, pypdf, Mermaid, pdf.js"}, React, Next.js, MapLibre, PMTiles, Lucide, KaTeX and the fonts Instrument Sans and Noto Sans. Thanks to everyone who makes them.`}
            />
          </Section>
        </div>
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-2 text-[13px] font-semibold text-muted">{title}</h3>
      <div className="flex flex-col divide-y divide-[var(--line)] rounded-[12px] bg-surface">{children}</div>
    </section>
  );
}

function Row({ label, hint, children }: { label: string; hint?: string; children?: React.ReactNode }) {
  return (
    <div className="flex items-center gap-4 px-4 py-3">
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{label}</span>
        {hint && <span className={`block text-[12px] text-muted ${children ? "truncate" : ""}`}>{hint}</span>}
      </span>
      {children}
    </div>
  );
}

/** Update-Kanal (nur fertige Mac-App): Stable = freigegebene Fassungen, Beta = jeder Push auf main. */
function UpdateChannelRow() {
  const update = useUpdate();
  const updater = getUpdater();
  if (!update || update.status === "dev" || !updater?.setChannel) return null;
  const channel: UpdateChannel = update.channel ?? "beta";
  const busy = update.status === "downloading" || update.status === "installing";
  const hint =
    channel === "beta"
      ? "Every change right away. Can have bugs."
      : update.ahead
        ? "You’re on a newer test version until the next release."
        : "Only versions we’ve released.";
  return (
    <Row label="Updates" hint={hint}>
      <select
        value={channel}
        onChange={(e) => void updater.setChannel?.(e.target.value as UpdateChannel)}
        disabled={busy}
        aria-label="Update channel"
        className="h-8 rounded-lg bg-surface px-2 shadow-[inset_0_0_0_1px_var(--line)] outline-none"
      >
        <option value="stable">Stable</option>
        <option value="beta">Beta</option>
      </select>
    </Row>
  );
}

function Toggle({ on, onChange, disabled }: { on: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  return (
    <label className="relative inline-flex cursor-default items-center">
      <input type="checkbox" role="switch" checked={on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
      <span
        aria-hidden
        className={`relative h-[22px] w-[38px] shrink-0 rounded-full transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--focus)] peer-disabled:opacity-45 ${
          on ? "bg-accent" : "bg-line"
        }`}
      >
        <span className={`absolute top-[2px] size-[18px] rounded-full bg-white shadow-sm transition-[left] duration-200 ${on ? "left-[18px]" : "left-[2px]"}`} />
      </span>
    </label>
  );
}

function Calendars() {
  const app = useApp();
  const desktop = app.mode === "desktop";
  const [adding, setAdding] = useState(false);
  const [url, setUrl] = useState("");
  const [name, setName] = useState("KLIPS timetable");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const add = async () => {
    setBusy(true);
    setMsg(null);
    const res = await store.addCalendar(url, name);
    setBusy(false);
    if (res.ok) {
      setMsg({ ok: true, text: `Added. ${res.count} ${res.count === 1 ? "event" : "events"} found and sorted into your courses.` });
      setUrl("");
      setAdding(false);
    } else {
      setMsg({ ok: false, text: res.message ?? "That did not work." });
    }
  };

  return (
    <section>
      <h3 className="mb-2 text-[13px] font-semibold text-muted">Calendars</h3>
      <div className="rounded-[12px] bg-surface">
        <p className="px-4 pb-1 pt-3 text-[13px] text-muted">
          Lectures or tutorials missing from your week? Add your timetable from KLIPS, or a Google or Apple calendar, and they show up by themselves.
        </p>
        <ul className="divide-y divide-[var(--line)]">
          {app.calendars.map((c) => (
            <li key={c.id} className="flex items-center gap-3 px-4 py-2.5">
              {c.ok === false ? <AlertCircle size={15} className="text-danger" aria-hidden /> : <Check size={15} className="text-ok" aria-hidden />}
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">{c.name}</span>
                <span className="block truncate text-[12px] text-muted">{c.ok === false ? c.error : `${c.count} events`}</span>
              </span>
              <button onClick={() => void store.removeCalendar(c.id)} aria-label={`Remove ${c.name}`} className="flex size-7 items-center justify-center rounded-md text-muted hover:bg-hover hover:text-danger">
                <Trash2 size={14} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
        {adding ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (url.trim()) void add();
            }}
            className="flex flex-col gap-2 border-t border-line px-4 py-3"
          >
            <ol className="mb-1 list-decimal pl-5 text-[13px] text-muted">
              <li>Open KLIPS and go to your timetable.</li>
              <li>Click “Export / Subscribe” and copy the link.</li>
              <li>Paste it below.</li>
            </ol>
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="Paste the calendar link here"
              aria-label="Calendar link"
              autoFocus
              className="h-9 rounded-lg bg-bg px-3 outline-none focus:shadow-[inset_0_0_0_2px_var(--focus)]"
            />
            <div className="flex gap-2">
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                aria-label="Name"
                placeholder="Name, e.g. KLIPS timetable"
                className="h-9 min-w-0 flex-1 rounded-lg bg-bg px-3 outline-none focus:shadow-[inset_0_0_0_2px_var(--focus)]"
              />
              <Button type="button" onClick={() => setAdding(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={!url.trim() || busy}>
                {busy ? (
                  <>
                    <Spinner size={12} /> Checking…
                  </>
                ) : (
                  "Add"
                )}
              </Button>
            </div>
          </form>
        ) : (
          <div className="border-t border-line px-4 py-2.5">
            <Button onClick={() => setAdding(true)} disabled={!desktop}>
              <CalendarPlus size={14} aria-hidden /> Add calendar
            </Button>
          </div>
        )}
        {msg && (
          <p role="status" className={`px-4 pb-3 text-[13px] ${msg.ok ? "text-ok" : "text-danger"}`}>
            {msg.text}
          </p>
        )}
        {app.hiddenEvents.length > 0 && (
          <div className="flex items-center gap-3 border-t border-line px-4 py-2.5">
            <span className="min-w-0 flex-1 text-[13px] text-muted">
              {app.hiddenEvents.length} {app.hiddenEvents.length === 1 ? "event" : "events"} you hid
            </span>
            <Button onClick={() => void store.hideEvent("*", false)}>Show all again</Button>
          </div>
        )}
      </div>
    </section>
  );
}

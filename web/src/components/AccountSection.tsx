"use client";

// Ordo-Konto in den Einstellungen (Abgleich zwischen Mac und iPad, Vertrag: docs/sync.md).
// Abgemeldet: E-Mail → 6-stelliger Code (kein Link, Links landen im falschen Browser), Apple nur wenn eingerichtet.
// Angemeldet: Stand, Geräte, Sync now, Abmelden (Daten bleiben), Konto löschen (App-Store-Pflicht).
// Dazu SyncProblemLine für die Seitenleiste: erscheint nur, wenn der Abgleich hakt.

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, AlertTriangle, Check, CloudOff, Laptop, Monitor, Smartphone, Tablet } from "lucide-react";
import { Button, Spinner } from "./ui";
import { getTheme } from "./theme";
import { deviceWord } from "@/lib/platform";
import { sync, useSync } from "@/lib/sync";

type Status = ReturnType<typeof useSync>;
type Device = Status["devices"][number];

/** Einstellungen öffnen (Overview hört darauf); das Konto steht dort ganz oben. */
export function openAccountSettings() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("studi:open-settings"));
}

// Tippflächen auf dem iPad mindestens 44 pt
const TOUCH = "pointer-coarse:h-11";
const INPUT =
  "h-10 min-w-0 rounded-lg bg-bg px-3 outline-none focus:shadow-[inset_0_0_0_2px_var(--focus)] disabled:opacity-60 pointer-coarse:h-11";

export function AccountSection() {
  const s = useSync();
  const [deleted, setDeleted] = useState(false);
  if (!s.configured) return null;
  return (
    <section aria-label="Account">
      <h3 className="mb-2 text-[13px] font-semibold text-muted">Account</h3>
      {s.signedIn ? (
        <SignedIn s={s} onDeleted={() => setDeleted(true)} />
      ) : (
        <SignIn apple={s.appleAvailable} notice={deleted ? `Your account is deleted. Everything on this ${deviceWord()} stays.` : null} />
      )}
      <p className="mt-2 px-1 text-[12px] text-muted">
        Syncs flashcards, study sheets, ticked-off deadlines, your own events and choices. Never your uni password, course files or mails. Stored in the EU.
      </p>
    </section>
  );
}

// ------------------------------------------------------------------ Abgemeldet

function SignIn({ apple, notice }: { apple: boolean; notice: string | null }) {
  const [step, setStep] = useState<"email" | "code">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<"send" | "verify" | "apple" | null>(null);
  const [error, setError] = useState("");
  const [resent, setResent] = useState(false);
  const codeRef = useRef<HTMLInputElement>(null);
  const valid = /^\S+@\S+\.\S{2,}$/.test(email.trim());

  const send = async (again = false) => {
    if (!valid || busy) return;
    setBusy("send");
    setError("");
    const res = await sync.requestCode(email.trim());
    setBusy(null);
    if (!res.ok) return setError(res.message || "Couldn’t send the code. Try again.");
    setResent(again);
    setCode("");
    setStep("code");
  };

  const verify = async (value: string) => {
    if (busy) return;
    setBusy("verify");
    setError("");
    const res = await sync.verifyCode(email.trim(), value);
    setBusy(null);
    if (res.ok) return; // useSync() meldet die Anmeldung, die Ansicht wechselt von selbst
    setError(res.message || "That code didn’t work.");
    setCode("");
    requestAnimationFrame(() => codeRef.current?.focus());
  };

  const withApple = async () => {
    if (busy) return;
    setBusy("apple");
    setError("");
    const res = await sync.signInWithApple();
    setBusy(null);
    if (!res.ok && res.code !== "cancelled") setError(res.message || "Sign in with Apple didn’t work.");
  };

  // Code-Feld fokussieren, sobald es erscheint (auch für die automatische Eingabe aus Mail/Nachrichten)
  useEffect(() => {
    if (step === "code") codeRef.current?.focus();
  }, [step]);

  return (
    <div className="rounded-[12px] bg-surface px-4 py-4">
      {step === "email" ? (
        <>
          {notice && (
            <p role="status" className="mb-2 flex items-center gap-1.5 text-[13px] font-medium">
              <Check size={14} className="shrink-0 text-ok" aria-hidden /> {notice}
            </p>
          )}
          <p className="text-[13px] text-muted">Keep your flashcards, study sheets and choices in sync on your Mac and iPad.</p>
          {apple && (
            <>
              <AppleButton onClick={() => void withApple()} busy={busy === "apple"} disabled={Boolean(busy)} />
              <p className="mt-3 text-center text-[12px] text-muted">or with your email</p>
            </>
          )}
          <form
            className="mt-3 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void send();
            }}
          >
            <input
              type="email"
              inputMode="email"
              autoComplete="email"
              autoCapitalize="off"
              spellCheck={false}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setError("");
              }}
              placeholder="Your email"
              aria-label="Email"
              aria-invalid={Boolean(error) || undefined}
              aria-describedby={error ? "account-error" : undefined}
              disabled={busy === "send"}
              className={`${INPUT} flex-1 placeholder:text-muted`}
            />
            <Button type="submit" variant="primary" disabled={!valid || Boolean(busy)} className={`h-10 px-4 ${TOUCH}`}>
              {busy === "send" ? (
                <>
                  <Spinner size={12} /> Sending…
                </>
              ) : (
                "Send code"
              )}
            </Button>
          </form>
        </>
      ) : (
        <>
          <p className="text-[13px] text-muted">
            {resent ? "We sent a new code to " : "Enter the 6-digit code we sent to "}
            <strong className="font-semibold text-text">{email.trim()}</strong>.
          </p>
          <div className="mt-3 flex items-center gap-3">
            <input
              ref={codeRef}
              value={code}
              onChange={(e) => {
                // Einfügen mit Leerzeichen oder Strich („123 456“) und automatische Eingabe: nur Ziffern zählen
                const v = e.target.value.replace(/\D/g, "").slice(0, 6);
                setCode(v);
                setError("");
                if (v.length === 6) void verify(v);
              }}
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]*"
              placeholder="000000"
              aria-label="6-digit code"
              aria-invalid={Boolean(error) || undefined}
              aria-describedby={error ? "account-error" : undefined}
              disabled={busy === "verify"}
              className={`${INPUT} w-[9.5rem] text-center text-[20px] font-semibold tracking-[0.3em] tabular-nums placeholder:tracking-[0.3em] placeholder:text-line`}
            />
            {busy === "verify" && (
              <span className="flex items-center gap-1.5 text-[13px] text-muted" aria-live="polite">
                <Spinner size={12} /> Checking…
              </span>
            )}
          </div>
          <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
            <button
              type="button"
              onClick={() => {
                setStep("email");
                setCode("");
                setError("");
              }}
              className={`rounded font-semibold text-[var(--focus)] hover:underline ${TOUCH}`}
            >
              Use a different email
            </button>
            <button type="button" onClick={() => void send(true)} disabled={Boolean(busy)} className={`rounded text-muted hover:text-text hover:underline disabled:opacity-45 ${TOUCH}`}>
              Send a new code
            </button>
          </p>
        </>
      )}
      {error && (
        <p id="account-error" role="alert" className="mt-2 flex items-center gap-1.5 text-[13px] font-medium text-danger">
          <AlertCircle size={14} className="shrink-0" aria-hidden /> {error}
        </p>
      )}
    </div>
  );
}

/**
 * Knopf nach Apples Vorgaben: Apple-Logo + „Sign in with Apple“, schwarz auf hellem, weiß auf dunklem Grund,
 * Systemschrift, mindestens so groß wie die anderen Wege.
 */
function AppleButton({ onClick, busy, disabled }: { onClick: () => void; busy: boolean; disabled: boolean }) {
  const dark = isDark();
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="press mt-3 flex h-11 w-full items-center justify-center gap-2 rounded-[10px] text-[16px] font-medium disabled:opacity-60"
      style={{
        background: dark ? "#fff" : "#000",
        color: dark ? "#000" : "#fff",
        fontFamily: "-apple-system, BlinkMacSystemFont, system-ui, sans-serif",
      }}
    >
      {busy ? (
        <Spinner size={15} />
      ) : (
        <svg viewBox="0 0 814 1000" width="15" height="18" fill="currentColor" aria-hidden>
          <path d="M788.1 340.9c-5.8 4.5-108.2 62.2-108.2 190.5 0 148.4 130.3 200.9 134.2 202.2-.6 3.2-20.7 71.9-68.7 141.9-42.8 61.6-87.5 123.1-155.5 123.1s-85.5-39.5-164-39.5c-76.5 0-103.7 40.8-165.9 40.8s-105.6-57-155.5-127C46.7 790.7 0 663 0 541.8c0-194.4 126.4-297.5 250.8-297.5 66.1 0 121.2 43.4 162.7 43.4 39.5 0 101.1-46 176.3-46 28.5 0 130.9 2.6 198.3 99.2zm-234-181.5c31.1-36.9 53.1-88.1 53.1-139.3 0-7.1-.6-14.3-1.9-20.1-50.6 1.9-110.8 33.7-147.1 75.8-28.5 32.4-55.1 83.6-55.1 135.5 0 7.8 1.3 15.6 1.9 18.1 3.2.6 8.4 1.3 13.6 1.3 45.4 0 102.5-30.4 135.5-71.3z" />
        </svg>
      )}
      Sign in with Apple
    </button>
  );
}

/** Dunkles Erscheinungsbild? (Wahl in der App, sonst das System.) */
function isDark() {
  if (typeof window === "undefined") return false;
  const t = getTheme();
  if (t !== "system") return t === "dark";
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
}

// ------------------------------------------------------------------ Angemeldet

function SignedIn({ s, onDeleted }: { s: Status; onDeleted: () => void }) {
  const now = useNow(30_000);
  const device = deviceWord();
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState<"sync" | "signout" | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);

  const devices = [...s.devices].sort((a, b) => Number(b.current) - Number(a.current) || ms(b.lastSeen) - ms(a.lastSeen));
  const line = statusLine(s, now);

  const syncNow = async () => {
    setBusy("sync");
    await sync.syncNow();
    setBusy(null);
  };

  return (
    <>
      <div className="flex flex-col divide-y divide-[var(--line)] rounded-[12px] bg-surface">
        <div className="flex items-center gap-4 px-4 py-3">
          <span className="min-w-0 flex-1">
            <span className="block truncate font-semibold">{s.email ?? "Signed in"}</span>
            <span className="block text-[12px] text-muted">{s.plan === "plus" ? "Plus plan" : "Free plan"}</span>
          </span>
        </div>

        <div className="flex items-center gap-3 px-4 py-3">
          <span className="flex w-4 shrink-0 justify-center">{line.icon}</span>
          <span className={`min-w-0 flex-1 text-[13px] ${line.danger ? "font-medium text-danger" : ""}`} aria-live="polite">
            {line.text}
          </span>
          <Button onClick={() => void syncNow()} disabled={s.state === "syncing" || busy === "sync"} className={TOUCH}>
            {s.state === "error" ? "Try again" : "Sync now"}
          </Button>
        </div>

        {devices.length > 0 && (
          <div className="px-4 pb-1.5 pt-3">
            <h4 className="text-[12px] font-semibold text-muted">Devices</h4>
            <ul className="mt-1">
              {devices.map((d) => (
                <li key={d.id} className="flex items-center gap-3 py-1.5">
                  <PlatformIcon platform={d.platform} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-semibold">{d.name || platformName(d.platform)}</span>
                    <span className="block text-[12px] text-muted">{d.current ? "This device" : lastActive(d.lastSeen, now)}</span>
                  </span>
                  {!d.current && (
                    <Button
                      variant="plain"
                      onClick={async () => {
                        setRemoving(d.id);
                        await sync.forgetDevice(d.id);
                        setRemoving(null);
                      }}
                      disabled={removing === d.id}
                      aria-label={`Remove ${d.name || platformName(d.platform)}`}
                      className={`text-muted ${TOUCH}`}
                    >
                      {removing === d.id ? <Spinner size={12} /> : "Remove"}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex items-center gap-4 px-4 py-3">
          <span className="min-w-0 flex-1">
            <span className="block font-semibold">Sign out</span>
            <span className="block text-[12px] text-muted">Everything stays on this {device}.</span>
          </span>
          <Button
            onClick={async () => {
              setBusy("signout");
              await sync.signOut();
              setBusy(null);
            }}
            disabled={busy === "signout"}
            className={TOUCH}
          >
            Sign out
          </Button>
        </div>

        <div className="flex items-center gap-4 px-4 py-3">
          <span className="min-w-0 flex-1">
            <span className="block font-semibold">Delete account</span>
            <span className="block text-[12px] text-muted">Removes everything from the server.</span>
          </span>
          <Button onClick={() => setDeleting(true)} className={`text-danger ${TOUCH}`}>
            Delete…
          </Button>
        </div>
      </div>
      {deleting && <DeleteDialog email={s.email} onClose={() => setDeleting(false)} onDeleted={onDeleted} />}
    </>
  );
}

/** Bestätigung vor dem Löschen. Eigene Ebene über den Einstellungen (Portal), Esc schließt nur diesen Dialog. */
function DeleteDialog({ email, onClose, onDeleted }: { email?: string; onClose: () => void; onDeleted: () => void }) {
  const device = deviceWord();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    box.current?.focus({ preventScroll: true });
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopImmediatePropagation(); // nicht auch die Einstellungen schließen
      onClose();
    };
    window.addEventListener("keydown", esc, true);
    return () => {
      window.removeEventListener("keydown", esc, true);
      before?.focus?.({ preventScroll: true });
    };
  }, [onClose]);

  const remove = async () => {
    setBusy(true);
    setError("");
    const res = await sync.deleteAccount();
    setBusy(false);
    if (res.ok) {
      onDeleted();
      onClose();
    } else setError(res.message || "Couldn’t delete your account. Try again.");
  };

  return createPortal(
    <div className="no-drag fixed inset-0 z-[60] flex items-start justify-center bg-black/25 p-6 pt-[18vh]" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div
        ref={box}
        tabIndex={-1}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="delete-account-title"
        aria-describedby="delete-account-text"
        className="w-[420px] max-w-full rounded-[14px] bg-bg p-5 shadow-[0_0_0_1px_var(--line),0_24px_60px_rgba(0,0,0,0.25)] outline-none"
      >
        <h2 id="delete-account-title" className="text-[17px] font-bold">
          Delete your account?
        </h2>
        <div id="delete-account-text" className="mt-2 flex flex-col gap-2 text-[13px] text-muted">
          <p>
            This deletes {email ? <strong className="font-semibold text-text">{email}</strong> : "your account"} and everything synced to the server: card progress, study
            sheets, your choices and the device list. It can’t be undone.
          </p>
          <p>Everything on this {device} stays. Your other devices keep their data but stop syncing.</p>
        </div>
        {error && (
          <p role="alert" className="mt-3 flex items-center gap-1.5 text-[13px] font-medium text-danger">
            <AlertCircle size={14} className="shrink-0" aria-hidden /> {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button onClick={onClose} disabled={busy} className={TOUCH}>
            Cancel
          </Button>
          <Button variant="plain" onClick={() => void remove()} disabled={busy} className={`hover:opacity-90 ${TOUCH}`} style={{ background: "var(--danger)", color: "var(--on-accent)" }}>
            {busy ? (
              <>
                <Spinner size={12} /> Deleting…
              </>
            ) : (
              "Delete account"
            )}
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

function PlatformIcon({ platform }: { platform: Device["platform"] }) {
  const props = { size: 16, strokeWidth: 1.75, className: "shrink-0 text-muted", "aria-hidden": true };
  if (platform === "ipad") return <Tablet {...props} />;
  if (platform === "iphone") return <Smartphone {...props} />;
  if (platform === "web") return <Monitor {...props} />;
  return <Laptop {...props} />;
}

function platformName(p: Device["platform"]) {
  return p === "ipad" ? "iPad" : p === "iphone" ? "iPhone" : p === "web" ? "Browser" : "Mac";
}

// ------------------------------------------------------------------ Seitenleiste: nur wenn etwas nicht stimmt

const OFFLINE_GRACE = 10 * 60_000;

/** Leise Zeile über dem Status unten links. Normal unsichtbar; bei Fehler oder > 10 min offline mit wartenden Änderungen. */
export function SyncProblemLine({ onOpen }: { onOpen: () => void }) {
  const s = useSync();
  const [late, setLate] = useState(false); // seit über 10 min offline
  useEffect(() => {
    if (s.state !== "offline") return;
    const t = window.setTimeout(() => setLate(true), OFFLINE_GRACE);
    return () => {
      window.clearTimeout(t);
      setLate(false);
    };
  }, [s.state]);

  if (!s.configured || !s.signedIn) return null;
  const error = s.state === "error";
  const offline = s.state === "offline" && late && s.pending > 0;
  if (!error && !offline) return null;
  return (
    <button
      onClick={onOpen}
      className="no-drag mx-3 mb-2 flex items-center gap-2 rounded-lg px-3 py-1.5 text-left text-[12px] text-muted transition-colors hover:bg-hover pointer-coarse:min-h-11"
      title={error ? "Sync between your devices stopped" : "Changes on this device haven’t synced yet"}
    >
      {error ? <AlertTriangle size={13} className="shrink-0 text-warn" aria-hidden /> : <CloudOff size={13} className="shrink-0" aria-hidden />}
      <span className="min-w-0 flex-1 truncate">{error ? "Sync stopped" : "Not synced yet"}</span>
      <span className="underline underline-offset-2">Details</span>
    </button>
  );
}

// ------------------------------------------------------------------ Hilfen

function statusLine(s: Status, now: number): { icon: React.ReactNode; text: string; danger?: boolean } {
  if (s.state === "syncing") return { icon: <Spinner size={13} />, text: "Syncing…" };
  if (s.state === "offline") return { icon: <CloudOff size={14} className="text-muted" aria-hidden />, text: "Offline – changes will sync later" };
  if (s.state === "error") return { icon: <AlertCircle size={14} className="text-danger" aria-hidden />, text: errorText(s.error), danger: true };
  if (!s.lastSyncAt) return { icon: <span className="size-2 rounded-full bg-line" aria-hidden />, text: "Not synced yet" };
  return { icon: <Check size={14} className="text-ok" aria-hidden />, text: `Synced ${ago(ms(s.lastSyncAt), now)}` };
}

function errorText(e?: string) {
  if (!e) return "Couldn’t sync.";
  if (e === "clock_skew") return "Check the date and time on this device.";
  if (e === "quota" || e === "too_large") return "Your account is full. Delete some study sheets and try again.";
  if (e === "signed_out" || e === "not_signed_in") return "Your sign-in expired. Sign in again.";
  // Fertige Sätze vom Abgleich so zeigen, Codes ohne Leerzeichen nicht
  return /\s/.test(e) ? e : "Couldn’t sync.";
}

/** Zeitpunkte können in Sekunden oder Millisekunden kommen. */
function ms(t: number) {
  return t > 0 && t < 1e12 ? t * 1000 : t;
}

function ago(t: number, now: number) {
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  return `on ${new Date(t).toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
}

function lastActive(t: number, now: number) {
  const at = ms(t);
  if (!at) return "Not seen yet";
  return now - at < 5 * 60_000 ? "Active now" : `Active ${ago(at, now)}`;
}

/** Uhr, die alle paar Sekunden weiterläuft (für „Synced 3 min ago“). */
function useNow(every: number) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), every);
    return () => window.clearInterval(t);
  }, [every]);
  return now;
}

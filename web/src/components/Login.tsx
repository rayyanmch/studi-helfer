"use client";

import { useEffect, useRef, useState } from "react";
import { AlertCircle, ArrowLeft, Lock, WifiOff } from "lucide-react";
import { Spinner } from "./ui";
import type { LoginResult } from "./AppShell";
import * as store from "@/lib/app-store";
import { useApp } from "@/lib/app-store";
import { deviceWord, isIos } from "@/lib/platform";
import { setIosDemo } from "@/lib/ios-backend";

type Status = "idle" | "loading" | "wrong" | "offline" | "error";

// Seite, auf der ILIAS selbst „Passwort vergessen“ anbietet.
const ILIAS_LOGIN = "https://www.ilias.uni-koeln.de/ilias/login.php";
const FIRST_STEPS = "https://studierende.uni-koeln.de/erstsemester/erste_schritte/index_ger.html";

const field =
  "h-11 w-full rounded-[10px] bg-bg px-3.5 outline-none placeholder:text-muted focus:shadow-[inset_0_0_0_2px_var(--focus)] disabled:opacity-60";

export function Login({ result, onSuccess }: { result: LoginResult; onSuccess: (user: string) => void }) {
  const app = useApp();
  // Nur Moodle (andere Hochschulen): bekanntes Moodle-Konto ohne ILIAS → gleich die Moodle-Anmeldung (wieder anmelden)
  const [moodle, setMoodle] = useState(() => store.moodleAvailable() && !app.loggedIn && Boolean(app.moodle?.url));
  if (moodle) return <MoodleLogin onSuccess={onSuccess} onBack={() => setMoodle(false)} />;
  return <IliasLogin result={result} onSuccess={onSuccess} onMoodle={store.moodleAvailable() ? () => setMoodle(true) : undefined} />;
}

function IliasLogin({ result, onSuccess, onMoodle }: { result: LoginResult; onSuccess: (user: string) => void; onMoodle?: () => void }) {
  const app = useApp();
  const [user, setUser] = useState(app.mode === "desktop" ? (app.user ?? "") : "");
  const [pass, setPass] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [errorText, setErrorText] = useState("");
  const timer = useRef<number | undefined>(undefined);
  const passRef = useRef<HTMLInputElement>(null);

  const loading = status === "loading";
  const ready = user.trim().length > 0 && pass.length > 0 && !loading;

  const wrongPassword = () => {
    // Falsches Passwort: Feld leeren und direkt wieder hineinspringen
    setStatus("wrong");
    setPass("");
    window.setTimeout(() => passRef.current?.focus(), 0);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    setStatus("loading");
    if (app.mode === "desktop") {
      // Echte Anmeldung: Passwort geht nur an den Hintergrundteil und landet im Schlüsselbund.
      const res = await store.login(user.trim(), pass);
      if (res.ok) return onSuccess(user.trim());
      if (res.reason === "wrong") return wrongPassword();
      setErrorText(res.message);
      setStatus(res.reason === "offline" ? "offline" : "error");
      return;
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      if (result === "ok") return onSuccess(user.trim());
      if (result === "wrong") return wrongPassword();
      setStatus("offline");
    }, 1100);
  };

  return (
    <Frame>
      <h1 className="mt-5 text-[26px] font-bold leading-tight tracking-[-0.02em]">Sign in with your uni login</h1>
      <p className="mt-1.5 text-balance text-muted">Ordo gets your course files and deadlines from ILIAS for you.</p>

      <form onSubmit={submit} className="mt-7 flex flex-col gap-2.5 text-left" noValidate>
        <label className="sr-only" htmlFor="kennung">
          University ID
        </label>
        <input
          id="kennung"
          value={user}
          onChange={(e) => setUser(e.target.value)}
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          placeholder="University ID, e.g. mmuster1"
          disabled={loading}
          className={field}
        />
        <label className="sr-only" htmlFor="passwort">
          Password
        </label>
        <input
          id="passwort"
          ref={passRef}
          type="password"
          value={pass}
          onChange={(e) => {
            setPass(e.target.value);
            if (status === "wrong") setStatus("idle");
          }}
          autoComplete="current-password"
          placeholder="Password"
          disabled={loading}
          aria-invalid={status === "wrong"}
          aria-describedby={status === "wrong" || status === "offline" || status === "error" ? "login-fehler" : undefined}
          className={`${field} ${status === "wrong" ? "shadow-[inset_0_0_0_2px_var(--danger)]" : ""}`}
        />

        {status === "wrong" && (
          <p id="login-fehler" role="alert" className="flex items-start gap-1.5 px-1 text-[13px] font-medium text-danger">
            <AlertCircle size={14} className="mt-[3px] shrink-0" aria-hidden /> Wrong ID or password. Use the same login as for ILIAS.
          </p>
        )}
        {status === "offline" && (
          <p id="login-fehler" role="alert" className="flex items-center gap-1.5 px-1 text-[13px] font-medium text-warn">
            <WifiOff size={14} aria-hidden /> ILIAS is not responding. Try again in a moment.
          </p>
        )}
        {status === "error" && (
          <p id="login-fehler" role="alert" className="flex items-start gap-1.5 px-1 text-[13px] font-medium text-danger">
            <AlertCircle size={14} className="mt-[3px] shrink-0" aria-hidden /> {errorText}
          </p>
        )}

        <button
          type="submit"
          disabled={!ready}
          className="no-drag mt-1 flex h-11 items-center justify-center gap-2 rounded-[10px] bg-accent text-[14px] font-semibold text-on-accent transition-opacity hover:opacity-90 disabled:opacity-35"
        >
          {loading ? (
            <>
              <Spinner /> Connecting to ILIAS…
            </>
          ) : (
            "Sign in"
          )}
        </button>
      </form>

      <a
        href={ILIAS_LOGIN}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-4 inline-block rounded font-semibold text-[var(--focus)] hover:underline"
      >
        Forgot password?
      </a>
      {/* Erstis müssen ihren Uni-Account erst in KLIPS freischalten (Link in der Einschreibungs-Mail), sonst klappt kein Login */}
      <p className="mt-2 text-[13px] text-muted">
        New student?{" "}
        <a href={FIRST_STEPS} target="_blank" rel="noopener noreferrer" className="rounded font-semibold text-[var(--focus)] hover:underline">
          Activate your uni account first
        </a>
      </p>

      {/* Andere Hochschulen mit Moodle (z. B. TH Köln): eigene Anmeldung, docs/moodle/ */}
      {onMoodle && (
        <p className="mt-2 text-[13px] text-muted">
          Your university uses Moodle?{" "}
          <button type="button" onClick={onMoodle} className="rounded font-semibold text-[var(--focus)] hover:underline">
            Sign in with Moodle
          </button>
        </p>
      )}

      {/* iPad: ohne Anmeldung umsehen (auch für Apples App-Prüfung, Prüfer haben keine Uni-Kennung) */}
      {isIos() && (
        <p className="mt-2 text-[13px] text-muted">
          Not ready yet?{" "}
          <button type="button" onClick={() => setIosDemo(true)} className="rounded font-semibold text-[var(--focus)] hover:underline">
            Look around with sample data
          </button>
        </p>
      )}

      <p className="mt-10 flex items-center justify-center gap-1.5 text-[12px] text-muted">
        <Lock size={12} className="shrink-0" aria-hidden /> Your password stays on this {deviceWord()} and only goes to ILIAS.
      </p>
    </Frame>
  );
}

/** Gemeinsamer Rahmen der Anmeldeseiten: Leiste zum Ziehen (Mac), Logo, schmale Spalte. */
function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-full flex-col bg-surface">
      {/* Mac: Leiste zum Ziehen des Fensters; iPad: keine */}
      {!isIos() && <div className="drag h-[52px] shrink-0" />}
      <div className="scroll flex flex-1 justify-center px-6 pb-10">
        <div className="mt-[9vh] w-[340px] max-w-full text-center">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/logo-256.png" alt="" width={72} height={72} className="mx-auto size-[72px]" draggable={false} />
          {children}
        </div>
      </div>
    </div>
  );
}

const primary =
  "no-drag flex h-11 items-center justify-center gap-2 rounded-[10px] bg-accent text-[14px] font-semibold text-on-accent transition-opacity hover:opacity-90 disabled:opacity-35";
const link = "rounded font-semibold text-[var(--focus)] hover:underline";

type MoodleStep = "address" | "password" | "sso";

/**
 * Anmeldung bei Moodle (nur Mac, docs/moodle/README.md „In der App“): erst die Adresse (öffentliche Abfrage), dann je
 * nach Seite Kennung + Passwort oder die Anmeldeseite der Hochschule in einem eigenen Fenster (SSO). Passwort und
 * Token gehen nur an den Hintergrundteil und liegen nur im Schlüsselbund.
 */
function MoodleLogin({ onSuccess, onBack }: { onSuccess: (user: string) => void; onBack: () => void }) {
  const app = useApp();
  const [step, setStep] = useState<MoodleStep>("address");
  const [address, setAddress] = useState(app.moodle?.url ?? "");
  const [site, setSite] = useState<store.MoodleSite | null>(null);
  const [user, setUser] = useState(app.moodle?.username ?? "");
  const [pass, setPass] = useState("");
  const [busy, setBusy] = useState<false | "check" | "password" | "sso">(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null); // ruhiger Hinweis, z. B. nach Abbruch im Fenster
  const passRef = useRef<HTMLInputElement>(null);
  const addressRef = useRef<HTMLInputElement>(null);
  // Nach einem Fehler ins passende Feld springen, aber erst, wenn es nicht mehr gesperrt ist (busy aus)
  const focusNext = useRef<"address" | "pass" | null>(null);
  useEffect(() => {
    if (busy || !focusNext.current) return;
    const el = focusNext.current === "pass" ? passRef.current : addressRef.current;
    focusNext.current = null;
    el?.focus();
    el?.select();
  }, [busy, step]);

  const reset = () => {
    setError(null);
    setNote(null);
  };

  const checkAddress = async (value: string) => {
    if (!value.trim() || busy) return;
    reset();
    setBusy("check");
    const res = await store.moodleCheckSite(value);
    setBusy(false);
    if (!res.ok) {
      setError(res.message);
      focusNext.current = "address";
      return;
    }
    setSite(res);
    setStep(res.login === "sso" ? "sso" : "password");
  };
  const check = (e: React.FormEvent) => {
    e.preventDefault();
    void checkAddress(address);
  };

  // Wieder anmelden (Adresse bekannt): gleich prüfen, statt sie noch einmal bestätigen zu lassen
  const autoChecked = useRef(false);
  useEffect(() => {
    if (autoChecked.current || !app.moodle?.url) return;
    autoChecked.current = true;
    void checkAddress(app.moodle.url);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const signIn = async (how: { username: string; password: string } | "sso") => {
    if (!site || busy) return;
    reset();
    setBusy(how === "sso" ? "sso" : "password");
    const res = await store.moodleSignIn(site, how);
    setBusy(false);
    if (res.ok) return onSuccess(how === "sso" ? (store.appStore.get().moodle?.username ?? "") : how.username.trim());
    if (res.code === "cancelled") return setNote(res.message);
    if (res.code === "wrong_password") {
      setPass("");
      focusNext.current = "pass";
    }
    setError(res.message);
  };

  const changeSite = () => {
    reset();
    setPass("");
    setSite(null);
    focusNext.current = "address";
    setStep("address");
  };

  const host = store.moodleHost(site?.url);
  const errorLine = error && (
    <p id="moodle-fehler" role="alert" className="flex items-start gap-1.5 px-1 text-left text-[13px] font-medium text-danger">
      <AlertCircle size={14} className="mt-[3px] shrink-0" aria-hidden /> {error}
    </p>
  );

  return (
    <Frame>
      <h1 className="mt-5 text-[26px] font-bold leading-tight tracking-[-0.02em]">Sign in with Moodle</h1>
      {step === "address" ? (
        <p className="mt-1.5 text-balance text-muted">Ordo gets your course files and deadlines from your university’s Moodle.</p>
      ) : (
        <div className="mt-1.5 text-balance text-muted">
          <p className="font-semibold text-text">{site?.siteName || host}</p>
          <p className="text-[13px]">
            {site?.siteName && host && site.siteName !== host ? `${host} · ` : ""}
            <button type="button" onClick={changeSite} disabled={Boolean(busy)} className={link}>
              Change
            </button>
          </p>
        </div>
      )}

      {step === "address" && (
        <form onSubmit={check} className="mt-7 flex flex-col gap-2.5 text-left" noValidate>
          <label className="sr-only" htmlFor="moodle-url">
            Moodle address
          </label>
          <input
            id="moodle-url"
            ref={addressRef}
            value={address}
            onChange={(e) => {
              setAddress(e.target.value);
              if (error) setError(null);
            }}
            inputMode="url"
            autoComplete="url"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            autoFocus
            placeholder="Moodle address, e.g. moodle.uni-example.de"
            disabled={Boolean(busy)}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "moodle-fehler" : undefined}
            className={`${field} ${error ? "shadow-[inset_0_0_0_2px_var(--danger)]" : ""}`}
          />
          {errorLine}
          <button type="submit" disabled={!address.trim() || Boolean(busy)} className={`${primary} mt-1`}>
            {busy === "check" ? (
              <>
                <Spinner /> Checking…
              </>
            ) : (
              "Continue"
            )}
          </button>
        </form>
      )}

      {step === "password" && site && (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (user.trim() && pass) void signIn({ username: user.trim(), password: pass });
            }}
            className="mt-7 flex flex-col gap-2.5 text-left"
            noValidate
          >
            <label className="sr-only" htmlFor="moodle-user">
              Username
            </label>
            <input
              id="moodle-user"
              value={user}
              onChange={(e) => setUser(e.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              autoFocus={!user}
              placeholder="Username"
              disabled={Boolean(busy)}
              className={field}
            />
            <label className="sr-only" htmlFor="moodle-pass">
              Password
            </label>
            <input
              id="moodle-pass"
              ref={passRef}
              type="password"
              value={pass}
              onChange={(e) => {
                setPass(e.target.value);
                if (error) setError(null);
              }}
              autoComplete="current-password"
              autoFocus={Boolean(user)}
              placeholder="Password"
              disabled={Boolean(busy)}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "moodle-fehler" : undefined}
              className={`${field} ${error ? "shadow-[inset_0_0_0_2px_var(--danger)]" : ""}`}
            />
            {errorLine}
            <button type="submit" disabled={!user.trim() || !pass || Boolean(busy)} className={`${primary} mt-1`}>
              {busy === "password" ? (
                <>
                  <Spinner /> Signing in…
                </>
              ) : (
                "Sign in"
              )}
            </button>
          </form>
          <a href={`${site.url}/login/forgot_password.php`} target="_blank" rel="noopener noreferrer" className={`${link} mt-4 inline-block`}>
            Forgot password?
          </a>
          {/* Seiten mit Passwort und zusätzlich Anmeldung über die Hochschule (OAuth2) */}
          {site.providers.length > 0 && (
            <p className="mt-2 text-[13px] text-muted">
              {busy === "sso" ? (
                <span className="inline-flex items-center gap-1.5">
                  <Spinner size={12} /> Continue in the window that opened…
                </span>
              ) : (
                <button type="button" onClick={() => void signIn("sso")} disabled={Boolean(busy)} className={link}>
                  Sign in through your university instead
                </button>
              )}
            </p>
          )}
          {note && (
            <p role="status" className="mt-2 text-[13px] text-muted">
              {note}
            </p>
          )}
        </>
      )}

      {step === "sso" && site && (
        <div className="mt-7 flex flex-col gap-2.5 text-left">
          <p className="text-balance px-1 text-center text-[13px] text-muted">Your university’s sign-in page opens in a new window. Sign in there as usual.</p>
          {errorLine}
          {note && (
            <p role="status" className="px-1 text-center text-[13px] text-muted">
              {note}
            </p>
          )}
          <button type="button" onClick={() => void signIn("sso")} disabled={Boolean(busy)} className={`${primary} mt-1`}>
            {busy ? (
              <>
                <Spinner /> Continue in the window that opened…
              </>
            ) : (
              "Sign in"
            )}
          </button>
        </div>
      )}

      <p className="mt-6 text-[13px] text-muted">
        <button type="button" onClick={onBack} disabled={Boolean(busy)} className={`${link} inline-flex items-center gap-1`}>
          <ArrowLeft size={13} aria-hidden /> University of Cologne (ILIAS)
        </button>
      </p>

      {/* Schloss im Textfluss, damit es bei zwei Zeilen am Text bleibt */}
      <p className="mt-10 text-balance text-[12px] text-muted">
        <Lock size={12} className="mr-1.5 inline-block align-[-1px]" aria-hidden />
        {step === "sso"
          ? `You sign in on your university’s page. Ordo keeps only a sign-in key on this ${deviceWord()}.`
          : `Your password stays on this ${deviceWord()} and only goes to ${host || "your university’s Moodle"}.`}
      </p>
    </Frame>
  );
}

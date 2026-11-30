"use client";

import { useEffect, useState } from "react";
import * as store from "@/lib/app-store";
import { useApp } from "@/lib/app-store";
import { Login } from "./Login";
import { Setup } from "./Setup";
import { Overview } from "./Overview";
import { DemoPanel } from "./DemoPanel";
import { UpdateNotice } from "./UpdateNotice";
import { EventDialogHost } from "./EventDialog";
import { inIosDemo, setIosDemo } from "@/lib/ios-backend";
import { sync } from "@/lib/sync";

export type Screen = "login" | "setup" | "import" | "overview";
export type Problem = store.Problem;
export type LoginResult = "ok" | "wrong" | "offline";

let syncStarted = false;

export function AppShell() {
  const app = useApp();
  // Auch nach einem Neuladen des Stores (Entwicklung) wieder starten
  useEffect(() => {
    if (app.mode === "loading") void store.initApp();
  }, [app.mode]);
  // Abgleich zwischen Geräten (docs/sync.md): einmal, sobald echte Daten da sind. Nie mit Beispieldaten
  // (Browser-Vorschau und iPad-Demo laufen im Modus "demo", weil es dort kein window.studi gibt).
  useEffect(() => {
    if (app.mode !== "desktop" || syncStarted || inIosDemo()) return;
    syncStarted = true;
    sync.start();
  }, [app.mode]);

  // Bis klar ist, ob Browser (Beispieldaten) oder Mac-App (echte Daten): leere Fläche statt Aufblitzen.
  if (app.mode === "loading") return <div className="h-full bg-bg" />;
  // iPad-Demo (App-Prüfung, „Look around with sample data“): gleich die Übersicht mit Beispieldaten
  const first: Screen = app.mode === "desktop" ? (!app.loggedIn ? "login" : !app.configured ? "setup" : "overview") : inIosDemo() ? "overview" : "login";
  return <Shell first={first} />;
}

function Shell({ first }: { first: Screen }) {
  const app = useApp();
  const desktop = app.mode === "desktop";
  const iosDemo = !desktop && inIosDemo();
  const [screen, setScreen] = useState<Screen>(first);
  // Nur für das Demo-Fenster im Browser
  const [demoProblem, setDemoProblem] = useState<Problem>("none");
  const [loginResult, setLoginResult] = useState<LoginResult>("ok");
  const [failImport, setFailImport] = useState(false);
  const [importRun, setImportRun] = useState(0);

  const problem = desktop ? app.problem : demoProblem;
  const user = app.user ?? "";

  // Erster Import läuft im Hintergrund, die Übersicht ist sofort da (Variante A2)
  const startImport = async (videos = false) => {
    if (desktop) {
      const res = await store.startImport(videos);
      if (!res.ok) return res.message ?? "Could not start.";
    }
    setImportRun((n) => n + 1);
    setScreen("overview");
    return null;
  };
  const goTo = (s: Screen) => (s === "import" ? void startImport() : setScreen(s));

  return (
    <>
      {screen === "login" && <Login result={loginResult} onSuccess={() => setScreen(desktop && app.configured ? "overview" : "setup")} />}
      {screen === "setup" && (
        <Setup
          selected={app.setupSelected}
          onChange={store.setSetupSelected}
          onStart={startImport}
          onCancel={desktop && app.configured ? () => setScreen("overview") : undefined}
        />
      )}
      {screen === "overview" && (
        <Overview
          courseIds={desktop ? app.courses.map((c) => c.id) : app.setupSelected}
          problem={problem}
          onProblem={desktop ? () => {} : setDemoProblem}
          user={user}
          onEditCourses={() => setScreen("setup")}
          importRun={importRun}
          failImport={failImport}
          onRelogin={() => {
            if (iosDemo) return setIosDemo(false);
            setDemoProblem("none");
            setScreen("login");
          }}
          onLogout={async () => {
            if (iosDemo) return setIosDemo(false);
            await store.logout();
            setDemoProblem("none");
            setScreen("login");
          }}
        />
      )}
      {screen === "overview" && <EventDialogHost />}
      {desktop && <UpdateNotice />}
      {iosDemo && <DemoBar />}
      {!desktop && !iosDemo && (
        <DemoPanel
          screen={screen}
          onScreen={goTo}
          problem={demoProblem}
          onProblem={setDemoProblem}
          loginResult={loginResult}
          onLoginResult={setLoginResult}
          failImport={failImport}
          onFailImport={setFailImport}
        />
      )}
    </>
  );
}

/** iPad-Demo: leise Leiste unten mittig, damit klar ist, dass es Beispieldaten sind, und der Weg zurück zum Login. */
function DemoBar() {
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-[max(16px,env(safe-area-inset-bottom))] z-40 flex justify-center px-4">
      <div className="pointer-events-auto flex items-center gap-3 rounded-full border border-line bg-surface py-1.5 pl-4 pr-1.5 text-[13px] text-muted shadow-[0_6px_24px_rgba(16,24,40,0.10)]">
        <span>You’re looking at sample data.</span>
        <button
          type="button"
          onClick={() => setIosDemo(false)}
          className="press rounded-full bg-accent px-3.5 py-1.5 text-[13px] font-semibold text-on-accent"
        >
          Sign in
        </button>
      </div>
    </div>
  );
}

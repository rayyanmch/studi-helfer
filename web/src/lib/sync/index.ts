"use client";

// Ordo-Konto und Abgleich zwischen Geräten, öffentliche Schnittstelle (docs/sync.md „Öffentliche API“).
//
//   import { sync, useSync } from "@/lib/sync";
//   sync.start();                     // einmal in AppShell (nicht im Demo-Modus)
//   const s = useSync();              // { signedIn, state, devices, … }
//   sync.kick();                      // nach jeder Nutzeraktion, die Daten ändert
//
// Ohne NEXT_PUBLIC_SUPABASE_* beim Bauen ist alles still aus (state "off"), nichts bricht.
// Im Browser ohne App und im Demo-Modus des iPads gleicht der Abgleich nur Einstellungen (localStorage) ab.

import { useSyncExternalStore } from "react";
import { getDesktop, type Fail, type Ok } from "../desktop";
import { inIosDemo } from "../ios-backend";
import { deviceWord, isIos } from "../platform";
import { createAppClient, supabaseConfigured } from "../supabase/client";
import { createAuth, type Auth } from "./auth";
import { Runner, SyncEngine, browserEnv, type ResumeOffer } from "./engine";
import { indexedDbMeta, memoryMeta } from "./meta";
import { supabaseRemote, type Platform } from "./remote";
import { track } from "../telemetry";

export type SyncState = "off" | "idle" | "syncing" | "offline" | "error";

export interface SyncDevice {
  id: string;
  name: string;
  platform: Platform;
  lastSeen: number;
  current: boolean;
}

export interface SyncStatus {
  configured: boolean; // Supabase-Adresse/Schlüssel beim Bauen gesetzt
  signedIn: boolean;
  email?: string;
  userId?: string;
  state: SyncState;
  error?: string;
  lastSyncAt?: number;
  pending: number;
  plan: "free" | "plus";
  devices: SyncDevice[];
  appleAvailable: boolean; // Sign in with Apple eingerichtet (NEXT_PUBLIC_APPLE_SIGNIN=1)
}

const appleAvailable = process.env.NEXT_PUBLIC_APPLE_SIGNIN === "1";
const OFF: SyncStatus = { configured: supabaseConfigured, signedIn: false, state: "off", pending: 0, plan: "free", devices: [], appleAvailable };

let status: SyncStatus = OFF;
let engine: SyncEngine | null = null;
let runner: Runner | null = null;
let auth: Auth | null = null;
let starting: Promise<void> | null = null;
const listeners = new Set<() => void>();

function publish() {
  const s = engine?.status;
  status = s
    ? {
        configured: supabaseConfigured,
        signedIn: s.signedIn,
        email: s.email,
        userId: s.userId,
        state: s.state,
        error: s.error,
        lastSyncAt: s.lastSyncAt,
        pending: s.pending,
        plan: s.plan,
        devices: s.devices.map((d) => ({ id: d.id, name: d.name, platform: d.platform, lastSeen: d.lastSeen, current: d.current })),
        appleAvailable,
      }
    : OFF;
  for (const l of listeners) l();
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

const notConfigured = (): Fail => ({ ok: false, code: "unsupported", message: "Ordo accounts aren't available in this version." });

function platform(): Platform {
  if (isIos()) return deviceWord() === "iPhone" ? "iphone" : "ipad";
  return getDesktop() ? "mac" : "web";
}

async function appVersion(): Promise<string> {
  try {
    const s = await getDesktop()?.updates?.getState();
    return s?.current?.sha?.slice(0, 7) ?? "dev";
  } catch {
    return "dev";
  }
}

/** Geräte-Id zusätzlich im sicheren Speicher: übersteht eine geleerte IndexedDB (sonst zählte die Lernstatistik doppelt). */
function deviceIdStore() {
  const secure = getDesktop()?.secure;
  if (secure) return { get: () => secure.get("ordo.device"), set: (id: string) => secure.set("ordo.device", id) };
  return {
    get: async () => {
      try {
        return localStorage.getItem("ordo.device");
      } catch {
        return null;
      }
    },
    set: async (id: string) => {
      try {
        localStorage.setItem("ordo.device", id);
      } catch {
        // egal
      }
    },
  };
}

async function boot() {
  const desktop = getDesktop(); // legt auf dem iPad window.studi an (vor createAppClient, wegen secure)
  const client = createAppClient();
  if (!client) return;
  const plat = platform();
  const backend = inIosDemo() ? null : (desktop?.sync ?? null);
  let storage: Storage | null = null;
  try {
    storage = window.localStorage;
  } catch {
    // ohne localStorage keine Einstellungen
  }
  auth = createAuth(client, appleAvailable);
  engine = new SyncEngine({
    store: (await indexedDbMeta()) ?? memoryMeta(),
    remote: supabaseRemote(client),
    backend,
    storage,
    device: { name: plat === "mac" ? "Mac" : plat === "ipad" ? "iPad" : plat === "iphone" ? "iPhone" : "Web browser", platform: plat, version: await appVersion() },
    emit: (type, detail) => window.dispatchEvent(new CustomEvent(type, { detail })),
    prefetchSheets: plat === "ipad" || plat === "iphone",
    deviceIdStore: deviceIdStore(),
  });
  engine.subscribe(publish);
  await engine.open();
  const r = new Runner(engine, browserEnv());
  runner = r;
  const e = engine;
  const a = auth;
  e.onAuthLost = () => void a.signOut();
  await a.ready;
  await e.setUser(a.user());
  a.onChange(async (u) => {
    await e.setUser(u);
    r.userChanged();
  });
  r.start();
}

async function signedInStep(fn: (a: Auth) => Promise<Ok | Fail>): Promise<Ok | Fail> {
  await sync.start();
  return auth ? fn(auth) : notConfigured();
}

/** Nutzungsstatistik (nur mit Einwilligung, getrennt vom Konto): erfolgreiche Anmeldung zählen. */
const countSignIn = (method: "email" | "apple") => (res: Ok | Fail) => {
  if (res.ok) track("account", { action: "sign_in", method });
  return res;
};

export const sync = {
  /** Einmal in AppShell aufrufen (nicht im Demo-Modus). Mehrfach aufrufen schadet nicht. */
  start(): Promise<void> {
    if (!supabaseConfigured || typeof window === "undefined") return Promise.resolve();
    starting ??= boot().catch((e) => console.error("[sync] start", e));
    return starting;
  },
  requestCode: (email: string) => signedInStep((a) => a.requestCode(email)),
  verifyCode: (email: string, code: string) => signedInStep((a) => a.verifyCode(email, code)).then(countSignIn("email")),
  signInWithApple: () => signedInStep((a) => a.signInWithApple()).then(countSignIn("apple")),
  /** Abmelden: wartende Änderungen noch senden, lokale Daten bleiben. */
  async signOut(): Promise<void> {
    if (!auth) return;
    track("account", { action: "sign_out" });
    if (runner) await Promise.race([runner.flush(), new Promise((r) => setTimeout(r, 3000))]);
    await auth.signOut();
  },
  /** Konto und alle Daten auf dem Server löschen. Auf diesem Gerät bleibt alles. */
  async deleteAccount(): Promise<Ok | Fail> {
    if (!auth || !engine) return notConfigured();
    const res = await auth.deleteAccount();
    if (!res.ok) return res;
    track("account", { action: "delete" });
    await engine.wipe();
    await auth.signOut();
    return { ok: true };
  },
  async syncNow(): Promise<void> {
    await runner?.syncNow();
  },
  kick(): void {
    runner?.kick();
  },
  async forgetDevice(id: string): Promise<void> {
    await engine?.forgetDevice(id);
  },
  async fetchSheet(id: string): Promise<Ok<{ path: string }> | Fail> {
    return engine ? engine.fetchSheet(id) : notConfigured();
  },
  setResume(screen: unknown): void {
    engine?.setResume(screen);
  },
  useResume,
  async remoteCourses(): Promise<Record<string, { selected: boolean; videos: boolean; title: string }>> {
    await sync.start();
    return engine?.remoteCourses() ?? {};
  },
};

export function useSync(): SyncStatus {
  return useSyncExternalStore(subscribe, () => status, () => OFF);
}

/** „Weiter, wo du warst“: letzter Bildschirm eines anderen Geräts, bis man hier selbst etwas öffnet. */
export function useResume(): ResumeOffer | null {
  return useSyncExternalStore(
    subscribe,
    () => engine?.resumeOffer() ?? null,
    () => null,
  );
}

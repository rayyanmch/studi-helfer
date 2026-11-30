// Anmeldung beim Ordo-Konto (docs/sync.md „Anmeldung“): E-Mail-Code mit 6 Ziffern (kein Link), Sign in with Apple
// auf dem iPad (nativ über OrdoCore.appleSignIn), Konto löschen über die Funktion account-delete.

import type { Session, SupabaseClient } from "@supabase/supabase-js";
import type { Fail, Ok } from "../desktop";
import { capPlugin } from "../platform";

export interface AuthUser {
  id: string;
  email?: string;
}

export interface Auth {
  ready: Promise<void>;
  user(): AuthUser | null;
  onChange(cb: (user: AuthUser | null) => void): () => void;
  requestCode(email: string): Promise<Ok | Fail>;
  verifyCode(email: string, code: string): Promise<Ok | Fail>;
  signInWithApple(): Promise<Ok | Fail>;
  signOut(): Promise<void>;
  deleteAccount(): Promise<Ok | Fail>;
}

const fail = (code: Fail["code"], message: string): Fail => ({ ok: false, code, message });
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Fehler von Supabase Auth in kurze englische Texte mit nächstem Schritt. */
function authFail(e: unknown, kind: "send" | "verify" | "other", fallback: string): Fail {
  const err = (e ?? {}) as { message?: string; status?: number; code?: string; name?: string };
  const msg = String(err.message ?? "");
  if (err.name === "AuthRetryableFetchError" || /fetch|network|load failed/i.test(msg))
    return fail("unreachable", "No connection. Check your internet and try again.");
  if (err.status === 429 || /rate limit|too many/i.test(msg)) return fail("rate_limited", "Too many attempts. Wait a minute, then try again.");
  if (kind === "send" && /invalid/i.test(msg)) return fail("invalid", "Enter a valid email address.");
  if (kind === "send" && /sending|smtp/i.test(msg)) return fail("internal", "Couldn't send the email. Try again in a few minutes.");
  // Supabase meldet falsche und abgelaufene Codes gleich (otp_expired „Token has expired or is invalid“)
  if (kind === "verify" && (err.code === "otp_expired" || /expired|invalid|token/i.test(msg)))
    return fail("invalid", "That code didn't work or has expired. Check it or request a new one.");
  return fail("internal", fallback);
}

const toUser = (s: Session | null): AuthUser | null => (s?.user ? { id: s.user.id, email: s.user.email ?? undefined } : null);

// Swift (OrdoCorePlugin.appleSignIn) bekommt die rohe Nonce, schickt Apple deren SHA-256 und gibt das ID-Token zurück;
// Supabase prüft das Token gegen die rohe Nonce.
type AppleResult = { ok?: boolean; code?: string; message?: string; idToken?: string };
type ApplePlugin = { appleSignIn?: (options: { nonce: string }) => Promise<AppleResult> };

function rawNonce(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function createAuth(client: SupabaseClient, appleAvailable: boolean): Auth {
  let current: AuthUser | null = null;
  const listeners = new Set<(u: AuthUser | null) => void>();
  const update = (u: AuthUser | null) => {
    const changed = u?.id !== current?.id || u?.email !== current?.email;
    current = u;
    if (changed) for (const l of listeners) l(u);
  };
  const ready = client.auth
    .getSession()
    .then(({ data }) => {
      current = toUser(data.session);
    })
    .catch(() => undefined);
  client.auth.onAuthStateChange((_event, session) => {
    // Nicht in diesem Rückruf auf Supabase warten (sonst hängt die Sitzung), deshalb nur merken und melden
    void ready.then(() => update(toUser(session)));
  });

  return {
    ready,
    user: () => current,
    onChange(cb) {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    async requestCode(email) {
      const e = email.trim().toLowerCase();
      if (!EMAIL.test(e)) return fail("invalid", "Enter a valid email address.");
      try {
        const { error } = await client.auth.signInWithOtp({ email: e, options: { shouldCreateUser: true } });
        return error ? authFail(error, "send", "Couldn't send the code. Try again in a moment.") : { ok: true };
      } catch (err) {
        return authFail(err, "send", "Couldn't send the code. Try again in a moment.");
      }
    },
    async verifyCode(email, code) {
      const token = code.replace(/\D/g, "");
      if (token.length < 6) return fail("invalid", "Enter the 6-digit code from the email.");
      try {
        const { data, error } = await client.auth.verifyOtp({ email: email.trim().toLowerCase(), token, type: "email" });
        if (error) return authFail(error, "verify", "That code didn't work. Check it or request a new one.");
        update(toUser(data.session));
        return { ok: true };
      } catch (err) {
        return authFail(err, "verify", "That code didn't work. Check it or request a new one.");
      }
    },
    async signInWithApple() {
      const plugin = capPlugin<ApplePlugin>("OrdoCore");
      if (!appleAvailable || !plugin?.appleSignIn) return fail("unsupported", "Sign in with Apple isn't available here yet. Use your email instead.");
      try {
        const nonce = rawNonce();
        const r = await plugin.appleSignIn({ nonce });
        if (r.ok === false) {
          const code = r.code === "cancelled" || r.code === "unsupported" ? r.code : "internal";
          return fail(code, r.message || "Sign in with Apple didn't work. Try again or use your email.");
        }
        if (!r.idToken) return fail("internal", "Apple didn't send a sign-in token. Please try again.");
        const { data, error } = await client.auth.signInWithIdToken({ provider: "apple", token: r.idToken, nonce });
        if (error) return authFail(error, "other", "Sign in with Apple didn't work. Try again or use your email.");
        update(toUser(data.session));
        return { ok: true };
      } catch (err) {
        if (/cancel/i.test(String((err as Error)?.message ?? ""))) return fail("cancelled", "Sign in with Apple was cancelled.");
        return authFail(err, "other", "Sign in with Apple didn't work. Try again or use your email.");
      }
    },
    async signOut() {
      try {
        await client.auth.signOut({ scope: "local" });
      } catch {
        // abgelaufene Sitzung: lokal trotzdem abmelden
      }
      update(null);
    },
    async deleteAccount() {
      if (!current) return fail("not_logged_in", "Sign in first.");
      try {
        const { error } = await client.functions.invoke("account-delete", { method: "POST" });
        if (error) {
          const status = (error as { context?: { status?: number } }).context?.status;
          if (status === 401) return fail("not_logged_in", "Your session has ended. Sign in again, then delete your account.");
          return authFail(error, "other", "Couldn't delete your account. Try again in a moment.");
        }
        return { ok: true };
      } catch (err) {
        return authFail(err, "other", "Couldn't delete your account. Try again in a moment.");
      }
    },
  };
}

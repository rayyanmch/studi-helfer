import { createBrowserClient } from "@supabase/ssr";
import { createClient as createSupabaseClient, type SupabaseClient, type SupportedStorage } from "@supabase/supabase-js";

/** Supabase-Client für Client Components (läuft im Browser). */
export function createClient() {
  return createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
  );
}

const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL;
const SUPABASE_KEY = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

/** Supabase-Adresse und -Schlüssel beim Bauen gesetzt? Sonst ist das Ordo-Konto still aus. */
export const supabaseConfigured = Boolean(SUPABASE_URL && SUPABASE_KEY);

/**
 * Client für das Ordo-Konto in der App (Mac, iPad, Browser). Die Sitzung liegt im sicheren Speicher der App
 * (window.studi.secure: Mac safeStorage, iPad Schlüsselbund), nur im Browser zum Entwickeln im localStorage.
 * null, wenn Supabase nicht eingerichtet ist.
 */
export function createAppClient(): SupabaseClient | null {
  if (!SUPABASE_URL || !SUPABASE_KEY) return null;
  const secure = typeof window !== "undefined" ? window.studi?.secure : undefined;
  const storage: SupportedStorage | undefined = secure
    ? { getItem: (k) => secure.get(k), setItem: (k, v) => secure.set(k, v), removeItem: (k) => secure.remove(k) }
    : typeof window !== "undefined"
      ? window.localStorage
      : undefined;
  return createSupabaseClient(SUPABASE_URL, SUPABASE_KEY, {
    auth: { storage, storageKey: "ordo.auth", persistSession: true, autoRefreshToken: true, detectSessionInUrl: false, flowType: "pkce" },
  });
}

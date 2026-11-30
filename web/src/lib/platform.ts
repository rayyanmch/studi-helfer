// Auf welchem Gerät läuft die Oberfläche?
//
//   Mac-App (Electron):   window.studi aus desktop/preload.js, kein window.Capacitor
//   iPad/iPhone (mobile/): Capacitor-Hülle, window.Capacitor mit Plattform "ios"
//   Browser (npm run dev): weder noch → Beispieldaten
//
// Kein Import von @capacitor/core (ist nicht in web/package.json): Die native Schicht legt window.Capacitor
// selbst an, bevor die Seite lädt. Alles hier ist beim Server-Rendering und im statischen Export sicher
// (ohne window → false).

/** Was wir von window.Capacitor brauchen (Ausschnitt, ohne @capacitor/core). */
export interface CapacitorGlobal {
  isNativePlatform?: () => boolean;
  getPlatform?: () => string;
  Plugins?: Record<string, unknown>;
  registerPlugin?: (name: string) => unknown;
  nativePromise?: (plugin: string, method: string, options?: unknown) => Promise<unknown>;
  addListener?: (plugin: string, event: string, callback: (data: unknown) => void) => unknown;
}

declare global {
  interface Window {
    Capacitor?: CapacitorGlobal;
  }
}

function capacitor(): CapacitorGlobal | null {
  if (typeof window === "undefined") return null;
  return window.Capacitor ?? null;
}

/** Läuft die Oberfläche in der iPad-/iPhone-App? */
export function isIos(): boolean {
  const c = capacitor();
  if (!c) return false;
  try {
    return Boolean(c.isNativePlatform?.()) && c.getPlatform?.() === "ios";
  } catch {
    return false;
  }
}

let idiom: "pad" | "phone" | null = null;

/** Setzt die native Schicht (ios-backend.ts nach info()): iPad oder iPhone. */
export function setDeviceIdiom(value: string | null | undefined) {
  idiom = value === "pad" || value === "phone" ? value : idiom;
}

/** iPad (nicht iPhone). Vor der Antwort der nativen Schicht geschätzt. */
export function isIpad(): boolean {
  if (!isIos()) return false;
  if (idiom) return idiom === "pad";
  // iPhones nennen sich im User-Agent immer „iPhone“; iPadOS meldet sich oft wie ein Mac („Macintosh“).
  // Deshalb: iPad, außer der User-Agent sagt iPhone/iPod (die App ist zuerst fürs iPad gebaut).
  const ua = typeof navigator === "undefined" ? "" : navigator.userAgent;
  return !/iPhone|iPod/.test(ua);
}

/** „iPad“, „iPhone“ oder „Mac“ für Texte wie „Your password stays on this …“ (Browser-Vorschau: „Mac“). */
export function deviceWord(): "iPad" | "iPhone" | "Mac" {
  return isIos() ? (isIpad() ? "iPad" : "iPhone") : "Mac";
}

/**
 * Natives Capacitor-Plugin ohne @capacitor/core. Reihenfolge: window.Capacitor.Plugins[name] (so legt es
 * die native Schicht an), sonst registerPlugin(name), sonst ein kleiner Ersatz über nativePromise.
 */
export function capPlugin<T>(name: string): T | null {
  const c = capacitor();
  if (!c) return null;
  const direct = c.Plugins?.[name];
  if (direct) return direct as T;
  try {
    const reg = c.registerPlugin?.(name);
    if (reg) return reg as T;
  } catch {
    // weiter mit nativePromise
  }
  if (!c.nativePromise) return null;
  const call = c.nativePromise.bind(c);
  return new Proxy(
    {},
    {
      get(_t, prop) {
        if (typeof prop !== "string" || prop === "then") return undefined; // nicht wie ein Promise aussehen
        if (prop === "addListener") return (event: string, cb: (data: unknown) => void) => c.addListener?.(name, event, cb);
        return (options?: unknown) => call(name, prop, options ?? {});
      },
    },
  ) as T;
}

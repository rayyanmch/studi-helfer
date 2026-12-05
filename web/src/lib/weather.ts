"use client";

// Wetter für die Stadt der Uni (Startseite „Today“): Daten des Deutschen Wetterdienstes (CC BY 4.0, Quelle in Settings →
// Acknowledgements) über Bright Sky (brightsky.dev, „free-to-use for all purposes“, ohne Schlüssel). Open-Meteo ist nur
// für nicht-kommerzielle Nutzung kostenlos, deshalb nicht mehr. Abruf direkt aus der Oberfläche, geschickt werden nur die
// Koordinaten der Uni, nichts über die Person. Zwischengespeichert im Browser-Speicher; neu nach 30 Minuten. Ohne Netz
// bleibt der letzte Stand (oder nichts).

import { useSyncExternalStore } from "react";
import { UNI } from "./places";

export const CITY = UNI.id === "koeln" ? "Cologne" : UNI.name;

export interface WeatherHour {
  time: string; // "2026-11-21T14:00" (Ortszeit der Uni)
  temp: number;
  code: number; // WMO-artiger Code (aus dem Bright-Sky-Symbol, siehe codeOf)
  rain: number; // Regenwahrscheinlichkeit in %
  mm: number; // Niederschlag in mm
  day: boolean;
}

export interface WeatherDay {
  date: string;
  code: number;
  max: number;
  min: number;
  rain: number; // höchste Regenwahrscheinlichkeit in %
  sunrise: string; // "07:58"
  sunset: string;
}

export interface Weather {
  fetchedAt: number;
  now: { temp: number; feels: number; code: number; wind: number; day: boolean };
  hours: WeatherHour[];
  days: WeatherDay[];
}

type State = { status: "idle" | "loading" | "ready" | "error"; data: Weather | null };

const KEY = "studi.weather";
const FRESH = 30 * 60_000;
let state: State = { status: "idle", data: null };
const listeners = new Set<() => void>();
const SERVER: State = { status: "idle", data: null };

function set(patch: Partial<State>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}

export function useWeather(): State {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
    () => SERVER,
  );
}

let inflight: Promise<void> | null = null;

export function loadWeather(force = false): Promise<void> {
  if (!state.data) {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY) || "null") as Weather | null;
      if (saved?.now && Array.isArray(saved.hours)) set({ data: saved, status: "ready" });
    } catch {
      // kein Speicher
    }
  }
  if (!force && state.data && Date.now() - state.data.fetchedAt < FRESH) return Promise.resolve();
  if (inflight) return inflight;
  set({ status: state.data ? "ready" : "loading" });
  const today = berlinDate(Date.now());
  // Bright Sky: Messwerte für die vergangenen Stunden, danach DWD-Vorhersage (MOSMIX), Stunde für Stunde.
  // last_date zählt mit (00:00 des Tages), also heute + 6 für sechs volle Tage.
  const url =
    `https://api.brightsky.dev/weather?lat=${UNI.lat}&lon=${UNI.lon}` +
    `&date=${today}&last_date=${addDays(today, 6)}&tz=Europe%2FBerlin`;
  inflight = fetch(url, { signal: AbortSignal.timeout(10_000) })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((j: { weather?: BrightSkyHour[] }) => {
      const data = fromBrightSky(j.weather ?? [], today, Date.now());
      if (!data) throw new Error("empty");
      try {
        localStorage.setItem(KEY, JSON.stringify(data));
      } catch {
        // egal
      }
      set({ data, status: "ready" });
    })
    .catch(() => set({ status: state.data ? "ready" : "error" }))
    .finally(() => {
      inflight = null;
    });
  return inflight;
}

// ------------------------------------------------------------------ Bright Sky → eigenes Format
/** Eine Stunde aus Bright Sky (nur die Felder, die wir lesen). */
export interface BrightSkyHour {
  timestamp: string; // "2026-12-05T14:00:00+01:00" (mit tz=Europe/Berlin in Ortszeit)
  temperature: number | null;
  precipitation: number | null; // mm in der Stunde
  precipitation_probability: number | null; // nur in der Vorhersage
  wind_speed: number | null; // km/h
  cloud_cover: number | null;
  condition: string | null; // dry, fog, rain, sleet, snow, hail, thunderstorm
  icon: string | null; // clear-day, partly-cloudy-night, cloudy, fog, wind, rain, sleet, snow, hail, thunderstorm
}


/** Kalendertag in Köln (Uni-Ortszeit), unabhängig von der Zeitzone des Geräts. */
function berlinDate(ms: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Berlin", year: "numeric", month: "2-digit", day: "2-digit" }).format(ms);
}

function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** Sonnenauf- und -untergang (NOAA-Näherung, auf etwa eine Minute genau) als Ortszeit in Köln. */
export function sunTimes(iso: string, lat: number, lon: number): { sunrise: string; sunset: string; rise: number; set: number } | null {
  const rad = Math.PI / 180;
  const noon = Date.parse(`${iso}T12:00:00Z`);
  const n = Math.round(noon / 86_400_000 + 2440587.5 - 2451545.0); // Tage seit J2000
  const meanAnomaly = (357.5291 + 0.98560028 * n) % 360;
  const center = 1.9148 * Math.sin(meanAnomaly * rad) + 0.02 * Math.sin(2 * meanAnomaly * rad) + 0.0003 * Math.sin(3 * meanAnomaly * rad);
  const eclLon = (meanAnomaly + center + 180 + 102.9372) % 360;
  const transit = 2451545.0 + n - lon / 360 + 0.0053 * Math.sin(meanAnomaly * rad) - 0.0069 * Math.sin(2 * eclLon * rad);
  const decl = Math.asin(Math.sin(eclLon * rad) * Math.sin(23.4397 * rad));
  const cosH = (Math.sin(-0.833 * rad) - Math.sin(lat * rad) * Math.sin(decl)) / (Math.cos(lat * rad) * Math.cos(decl));
  if (cosH < -1 || cosH > 1) return null; // Polartag/-nacht
  const h = Math.acos(cosH) / rad / 360;
  const toMs = (jd: number) => (jd - 2440587.5) * 86_400_000;
  const rise = toMs(transit - h);
  const set = toMs(transit + h);
  const fmt = (ms: number) => new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(ms);
  return { sunrise: fmt(rise), sunset: fmt(set), rise, set };
}

/** Bright-Sky-Symbol (und Menge) → WMO-artiger Code, damit `sky()` und die Symbole gleich bleiben. */
function codeOf(h: BrightSkyHour): number {
  const mm = h.precipitation ?? 0;
  const icon = (h.icon ?? "").replace(/-(day|night)$/, "");
  // Das Symbol von Bright Sky bleibt in der Vorhersage oft „cloudy“, auch bei 60 % Regen. Deshalb zählt der Niederschlag
  // selbst: gemessen (ohne Wahrscheinlichkeit) mit Menge, vorhergesagt ab 50 % Wahrscheinlichkeit.
  const p = h.precipitation_probability;
  const wet = ["rain", "sleet", "snow", "hail", "thunderstorm"].includes(h.condition ?? "") && (p === null || p === undefined ? mm > 0 : p >= 50);
  const kind = wet ? h.condition! : icon || h.condition || "";
  switch (kind) {
    case "clear":
      return 0;
    case "partly-cloudy":
      return 2;
    case "fog":
      return 45;
    case "rain":
      return mm < 0.3 ? 51 : mm < 4 ? 61 : 65;
    case "sleet":
      return 66;
    case "snow":
      return 71;
    case "hail":
      return 96;
    case "thunderstorm":
      return 95;
    case "dry":
    case "wind":
      return (h.cloud_cover ?? 100) >= 70 ? 3 : (h.cloud_cover ?? 100) >= 25 ? 2 : 0;
    default:
      return 3;
  }
}

/** Gefühlte Temperatur: Windchill bei Kälte und Wind, sonst die gemessene. */
function feelsLike(t: number, wind: number): number {
  if (t > 10 || wind < 5) return t;
  const v = wind ** 0.16;
  return 13.12 + 0.6215 * t - 11.37 * v + 0.3965 * t * v;
}

// Schwere für den Tagescode: Gewitter > Schnee > Schneeregen > starker Regen > Regen > Niesel
const SEVERITY = (code: number) => (code >= 95 ? 6 : code >= 71 && code <= 77 ? 5 : code === 66 || code === 67 ? 4 : code >= 65 ? 3 : code >= 61 ? 2 : code >= 51 ? 1 : 0);

/** Tageswetter: nasser Code, wenn es tagsüber mindestens zwei Stunden (oder einmal kräftig) regnet, sonst das häufigste Himmelsbild. */
function dayCode(hours: { code: number; mm: number }[]): number {
  const wetHours = hours.filter((h) => SEVERITY(h.code) > 0);
  if (wetHours.length >= 2 || wetHours.some((h) => h.mm >= 1)) {
    return wetHours.reduce((a, b) => (SEVERITY(b.code) > SEVERITY(a.code) ? b : a)).code;
  }
  const counts = new Map<number, number>();
  for (const h of hours) if (SEVERITY(h.code) === 0) counts.set(h.code, (counts.get(h.code) ?? 0) + 1);
  let best = 3;
  let most = -1;
  for (const [code, c] of counts) if (c > most || (c === most && code > best)) [best, most] = [code, c];
  return best;
}

/** Rechnet die Antwort von Bright Sky in unser Format um (ohne Netz testbar). */
export function fromBrightSky(raw: BrightSkyHour[], today: string, nowMs: number): Weather | null {
  const rows = raw.filter((r) => typeof r.timestamp === "string" && typeof r.temperature === "number");
  if (!rows.length) return null;
  const sun = new Map<string, NonNullable<ReturnType<typeof sunTimes>>>();
  const sunOf = (date: string) => {
    if (!sun.has(date)) {
      const s = sunTimes(date, UNI.lat, UNI.lon);
      if (s) sun.set(date, s);
    }
    return sun.get(date);
  };
  const hours: WeatherHour[] = rows.map((r) => {
    const time = r.timestamp.slice(0, 16);
    const at = Date.parse(r.timestamp);
    const s = sunOf(time.slice(0, 10));
    const day = r.icon?.endsWith("-night") ? false : r.icon?.endsWith("-day") ? true : s ? at >= s.rise && at < s.set : true;
    const mm = r.precipitation ?? 0;
    const forecast = r.precipitation_probability;
    return {
      time,
      temp: Math.round(r.temperature!),
      code: codeOf(r),
      // Gemessene Stunden haben keine Wahrscheinlichkeit: Regen ist dann sicher oder gar nicht gefallen
      rain: typeof forecast === "number" ? forecast : mm >= 0.3 ? 100 : 0,
      mm,
      day,
    };
  });

  // Jetzt: die Stunde, die am nächsten liegt
  let nearest = 0;
  rows.forEach((r, i) => {
    if (Math.abs(Date.parse(r.timestamp) - nowMs) < Math.abs(Date.parse(rows[nearest].timestamp) - nowMs)) nearest = i;
  });
  const n = rows[nearest];
  const wind = Math.round(n.wind_speed ?? 0);

  const days: WeatherDay[] = [];
  for (let i = 0; i < 6; i++) {
    const date = addDays(today, i);
    const all = hours.filter((h) => h.time.startsWith(date));
    if (!all.length) continue;
    const daytime = all.filter((h) => h.time.slice(11, 13) >= "07" && h.time.slice(11, 13) <= "20");
    const s = sunOf(date);
    days.push({
      date,
      code: dayCode(daytime.length ? daytime : all),
      max: Math.max(...all.map((h) => h.temp)),
      min: Math.min(...all.map((h) => h.temp)),
      rain: Math.max(...all.map((h) => h.rain)),
      sunrise: s?.sunrise ?? "",
      sunset: s?.sunset ?? "",
    });
  }

  return {
    fetchedAt: nowMs,
    now: { temp: hours[nearest].temp, feels: Math.round(feelsLike(n.temperature!, wind)), code: hours[nearest].code, wind, day: hours[nearest].day },
    hours,
    days,
  };
}

export type Sky = "clear" | "partly" | "cloudy" | "fog" | "drizzle" | "rain" | "showers" | "snow" | "storm";

/** WMO-artiger Wettercode → einfache Art und englischer Text. */
export function sky(code: number): { sky: Sky; label: string } {
  if (code === 0) return { sky: "clear", label: "Clear" };
  if (code <= 2) return { sky: "partly", label: code === 1 ? "Mostly clear" : "Partly cloudy" };
  if (code === 3) return { sky: "cloudy", label: "Cloudy" };
  if (code === 45 || code === 48) return { sky: "fog", label: "Fog" };
  if (code >= 51 && code <= 57) return { sky: "drizzle", label: "Drizzle" };
  if (code === 66 || code === 67) return { sky: "rain", label: "Sleet" };
  if ((code >= 61 && code <= 65) || code === 80) return { sky: code === 80 ? "showers" : "rain", label: code === 80 ? "Showers" : code >= 65 ? "Heavy rain" : "Rain" };
  if (code === 81 || code === 82) return { sky: "showers", label: "Heavy showers" };
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return { sky: "snow", label: "Snow" };
  if (code >= 95) return { sky: "storm", label: "Thunderstorm" };
  return { sky: "cloudy", label: "Cloudy" };
}

export const wet = (code: number) => ["drizzle", "rain", "showers", "storm"].includes(sky(code).sky);

/** Erste Stunde mit wahrscheinlichem Regen (≥ 50 %; gemessene Stunden mit Regen zählen als 100 %) in einem Zeitraum,
 *  z. B. „heute bis 20 Uhr“. Die Menge allein reicht nicht: Der DWD sagt oft 0,3 mm bei nur 30 % voraus. */
export function firstRain(hours: WeatherHour[], from: string, to: string): WeatherHour | null {
  return hours.find((h) => h.time >= from && h.time <= to && h.rain >= 50) ?? null;
}

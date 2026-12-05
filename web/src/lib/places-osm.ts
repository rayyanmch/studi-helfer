// Orte aus OpenStreetMap-Daten (Overpass-Antwort → Place). Ohne Importe, damit scripts/refresh-places.mjs die Datei
// mit Node direkt laden kann (gleiche Regeln in App und Skript).

import type { Place, PlaceKind, UniSpot } from "./places";

export const RADIUS = 1500;

/** Overpass-Abfrage für Bibliotheken und Mensen um die Uni. */
export function osmQuery(uni: UniSpot): string {
  const around = `around:${RADIUS},${uni.lat},${uni.lon}`;
  return `[out:json][timeout:25];(nwr(${around})[amenity=library];nwr(${around})[amenity=canteen];nwr(${around})[amenity=restaurant][name~"Mensa",i];);out center tags 400;`;
}

export function haversine(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const R = 6371000;
  const rad = (d: number) => (d * Math.PI) / 180;
  const dLat = rad(bLat - aLat);
  const dLon = rad(bLon - aLon);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(aLat)) * Math.cos(rad(bLat)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

export interface OsmElement {
  type: string;
  id: number;
  lat?: number;
  lon?: number;
  center?: { lat: number; lon: number };
  tags?: Record<string, string>;
}

export function toPlace(e: OsmElement, uni: UniSpot): Place | null {
  const t = e.tags ?? {};
  const lat = e.lat ?? e.center?.lat;
  const lon = e.lon ?? e.center?.lon;
  const name = t.name?.trim();
  if (!name || lat === undefined || lon === undefined) return null;
  const isMensa = t.amenity === "canteen" || (t.amenity === "restaurant" && /mensa/i.test(name));
  const kind: PlaceKind | null = t.amenity === "library" ? "library" : isMensa ? "canteen" : null;
  if (!kind) return null;
  const meters = Math.round(haversine(uni.lat, uni.lon, lat, lon));
  const street = [t["addr:street"], t["addr:housenumber"]].filter(Boolean).join(" ");
  return {
    id: `${e.type}/${e.id}`,
    kind,
    name,
    lat,
    lon,
    hours: t.opening_hours ?? null,
    wifi: t.internet_access === "wlan" || t.internet_access === "yes" ? true : t.internet_access === "no" ? false : null,
    outlets: t.power_supply === "yes" || t.power_supply === "outlets" ? true : t.power_supply === "no" ? false : null,
    website: t.website ?? t["contact:website"] ?? null,
    address: street || null,
    meters,
    walkMin: Math.max(1, Math.round(meters / 80)),
  };
}

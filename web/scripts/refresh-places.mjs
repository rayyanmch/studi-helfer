// Aktualisiert die mitgelieferten Lernorte (Bibliotheken, Mensen) aus OpenStreetMap über Overpass.
// Die App fragt Overpass nicht selbst (öffentlicher Dienst, nicht für kommerzielle Apps mit vielen Nutzern); dieses Skript
// stellt eine einzige Anfrage von deinem Rechner. Vor einem Release oder einmal im Semester laufen lassen:
//
//   node web/scripts/refresh-places.mjs            # Köln
//
// Gleiche Regeln wie früher in der App (src/lib/places-osm.ts). Daten © OpenStreetMap contributors (ODbL).
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { osmQuery, toPlace } from "../src/lib/places-osm.ts";

const UNIS = {
  koeln: { id: "koeln", name: "University of Cologne", lat: 50.9283, lon: 6.9285, out: "../src/lib/places-koeln.json" },
};
const uni = UNIS[process.argv[2] ?? "koeln"];
if (!uni) throw new Error(`Unbekannte Uni: ${process.argv[2]}`);

const ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"];
let data = null;
for (const url of ENDPOINTS) {
  try {
    const res = await fetch(`${url}?data=${encodeURIComponent(osmQuery(uni))}`, {
      headers: { "User-Agent": "Ordo-refresh-places/1.0 (github.com/rayyanmch/studi-helfer)", Accept: "application/json" },
      signal: AbortSignal.timeout(60_000),
    });
    if (res.ok) {
      data = await res.json();
      break;
    }
    console.warn(`${url}: HTTP ${res.status}`);
  } catch (e) {
    console.warn(`${url}: ${e.message}`);
  }
}
if (!data) throw new Error("Overpass nicht erreichbar");

const round = (n) => Math.round(n * 1e6) / 1e6; // ~10 cm, hält die Datei klein und Unterschiede lesbar
const places = (data.elements ?? [])
  .map((e) => toPlace(e, uni))
  .filter(Boolean)
  .map((p) => ({ ...p, lat: round(p.lat), lon: round(p.lon) }));
if (places.length < 5) throw new Error(`Nur ${places.length} Orte gefunden, Datei bleibt unverändert`);
const out = fileURLToPath(new URL(uni.out, import.meta.url));
writeFileSync(out, JSON.stringify(places));
console.log(`${places.length} Orte → ${out}`);

// Aktualisiert die mitgelieferten Lernorte (Bibliotheken, Mensen) aus OpenStreetMap über Overpass.
// Die App fragt Overpass nicht selbst (öffentlicher Dienst, nicht für kommerzielle Apps mit vielen Nutzern); dieses Skript
// stellt eine einzige Anfrage von deinem Rechner. Vor einem Release oder einmal im Semester laufen lassen:
//
//   npm run refresh-places --prefix web            # Köln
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
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Eine Anfrage; bei Überlastung (429/502/503/504) wie vom Server erbeten mit wachsender Pause neu versuchen. */
async function ask(url) {
  let wait = 15_000;
  for (let attempt = 1; attempt <= 4; attempt++) {
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "User-Agent": "Ordo-refresh-places/1.0 (github.com/rayyanmch/studi-helfer)", Accept: "application/json" },
        body: new URLSearchParams({ data: osmQuery(uni) }),
        signal: AbortSignal.timeout(60_000),
      });
      const text = await res.text();
      if (res.ok && text.trimStart().startsWith("{")) return JSON.parse(text);
      // Fehler kommen als Text oder HTML („Error: runtime error …“), nicht als JSON
      const reason = (/Error<\/strong>:\s*([^<]+)/.exec(text)?.[1] ?? text.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim()).slice(0, 160);
      console.warn(`${url}: HTTP ${res.status} – ${reason}`);
      if (![429, 502, 503, 504].includes(res.status) || attempt === 4) return null;
    } catch (e) {
      console.warn(`${url}: ${e.message}`);
      if (attempt === 4) return null;
    }
    console.warn(`  neuer Versuch in ${wait / 1000} s …`);
    await sleep(wait);
    wait *= 2;
  }
  return null;
}

let data = null;
for (const url of ENDPOINTS) {
  data = await ask(url);
  if (data) break;
}
if (!data) {
  console.error("Overpass gerade nicht erreichbar oder überlastet. Die mitgelieferte Liste bleibt unverändert, später noch einmal versuchen.");
  process.exit(1);
}

const round = (n) => Math.round(n * 1e6) / 1e6; // ~10 cm, hält die Datei klein und Unterschiede lesbar
const places = (data.elements ?? [])
  .map((e) => toPlace(e, uni))
  .filter(Boolean)
  .map((p) => ({ ...p, lat: round(p.lat), lon: round(p.lon) }));
if (places.length < 5) throw new Error(`Nur ${places.length} Orte gefunden, Datei bleibt unverändert`);
const out = fileURLToPath(new URL(uni.out, import.meta.url));
writeFileSync(out, JSON.stringify(places));
console.log(`${places.length} Orte → ${out}`);

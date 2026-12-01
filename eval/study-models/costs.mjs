#!/usr/bin/env node
// Monatskosten der KI je Studi aus den gemessenen Token der Blindtests (docs/ki-konzept.md).
//   node eval/study-models/costs.mjs [--files-haiku v4] [--sheet-haiku v1] [--english-share 0.22]
// Rechenweg: Token je Aufgabe = Mittelwert der Testläufe (Claude Code legt ~2 500 Token eigene Anweisung dazu,
// die bei direkten API-Aufrufen wegfallen → abgezogen). Preise Anthropic 01.12.2026, Batch = halber Preis.
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const argv = process.argv.slice(2);
const opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : d; };
const FILES = '.claude/hillclimb/study-models', SHEETS = '.claude/hillclimb/sheet-models';
const filesHaiku = opt('--files-haiku', 'v4');
const sheetHaiku = opt('--sheet-haiku', 'v1');
const englishShare = +opt('--english-share', '0.22'); // Anteil englischer Unterlagen (bei Rayyan: Softwaretechnik)
const CC_OVERHEAD = 2500;
const USD_PER_EUR = 1.0894;
const PRICE = { sonnet: [2, 10], haiku: [0.1, 0.5] }; // $ je 1 M Token (Haiku bis 100k Eingabe)

const rows = (p) => (existsSync(p) ? readFileSync(p, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)) : []);
const avg = (a) => a.reduce((x, y) => x + y, 0) / (a.length || 1);
const inTok = (u) => u.input_tokens + u.cache_creation_input_tokens + u.cache_read_input_tokens - CC_OVERHEAD;

function measured(path, filter = () => true) {
  const rs = rows(path).filter((r) => (r.status ? r.status === 'ok' : true)).filter(filter);
  if (!rs.length) return null;
  return { n: rs.length, in: avg(rs.map((r) => inTok(r.usage))), out: avg(rs.map((r) => r.usage.output_tokens)), s: avg(rs.map((r) => r.latency_s)) };
}
const ct = (m, model, batch) => { if (!m) return NaN; const [i, o] = PRICE[model]; return ((m.in * i + m.out * o) / 1e6) * 100 * (batch ? 0.5 : 1); };

const M = {
  sonnetSummary: measured(join(FILES, 'baseline/results.jsonl'), (r) => !r.tags[0].startsWith('help')),
  sonnetHelp: measured(join(FILES, 'baseline/results.jsonl'), (r) => r.tags[0].startsWith('help')),
  haikuSummary: measured(join(FILES, filesHaiku, 'results.jsonl'), (r) => !r.tags[0].startsWith('help')),
  haikuHelp: measured(join(FILES, filesHaiku, 'results.jsonl'), (r) => r.tags[0].startsWith('help')),
  sonnetSheet: measured(join(SHEETS, 'baseline/results.jsonl')),
  haikuSheet: measured(join(SHEETS, sheetHaiku, 'results.jsonl')),
};
// Auf Klick, immer Sonnet sofort (gemessen 01.12. an Rayyans echten Lernzetteln, docs/ki-kosten.md)
const LIVE = { lernzettel: 21, spickzettel: 34 };

console.log('Gemessen je Aufgabe (API-Token ohne Claude-Code-Anteil):');
for (const [k, m] of Object.entries(M)) if (m) console.log(`  ${k.padEnd(14)} ${m.n} Läufe, Ø ${Math.round(m.in)} rein, ${Math.round(m.out)} raus, Ø ${Math.round(m.s)} s`);

// Profile je Monat (4,33 Wochen). Dateien: Rayyans 5 Module, nur Lernstoff (docs/ki-konzept.md Abschnitt 3):
// 72 Lernstoff-Dateien ohne Blätter + 34 Blätter in 7 Wochen → ~45 Auswertungen + ~21 Lernhilfen im Monat.
const PROFILES = {
  'mäßig (2 Einseiter/Woche, 1 Lernzettel, 1 Spickzettel)': { summary: 45, help: 21, sheets: 8.7, lernzettel: 1, spickzettel: 1 },
  'fleißig (5 Einseiter/Woche, 2 Lernzettel, 2 Spickzettel)': { summary: 45, help: 21, sheets: 21.7, lernzettel: 2, spickzettel: 2 },
  'Klausurmonat fleißig (+3 Spickzettel, +2 Lernzettel)': { summary: 45, help: 21, sheets: 21.7, lernzettel: 4, spickzettel: 5 },
};
const files = (model, m, batch) => ({ summary: ct(model === 'sonnet' ? M.sonnetSummary : M.haikuSummary, model, batch), help: ct(model === 'sonnet' ? M.sonnetHelp : M.haikuHelp, model, batch) });
const S_SON = files('sonnet', null, true), S_SON_LIVE = files('sonnet', null, false), S_HAI = files('haiku', null, true);
const mix = (a, b, share) => ({ summary: a.summary * (1 - share) + b.summary * share, help: a.help * (1 - share) + b.help * share });
const SCEN = {
  'A heute: alles Sonnet sofort': { f: S_SON_LIVE, sheet: ct(M.sonnetSheet, 'sonnet', false) },
  'B Sonnet, Hintergrund per Batch': { f: S_SON, sheet: ct(M.sonnetSheet, 'sonnet', true) },
  'C Dateien Haiku-max-Batch, Einseiter Sonnet-Batch': { f: S_HAI, sheet: ct(M.sonnetSheet, 'sonnet', true) },
  'D wie C, englische Unterlagen mit Sonnet': { f: mix(S_HAI, S_SON, englishShare), sheet: ct(M.sonnetSheet, 'sonnet', true) },
  'E Dateien und Einseiter Haiku-max-Batch': { f: S_HAI, sheet: ct(M.haikuSheet, 'haiku', true) },
  'F wie E, englische Unterlagen mit Sonnet': { f: mix(S_HAI, S_SON, englishShare), sheet: ct(M.haikuSheet, 'haiku', true) * (1 - englishShare) + ct(M.sonnetSheet, 'sonnet', true) * englishShare },
};
console.log('\nJe Aufgabe in ct$:');
for (const [name, s] of Object.entries(SCEN)) console.log(`  ${name.padEnd(52)} Datei ${s.f.summary.toFixed(2)}, Lernhilfe ${s.f.help.toFixed(2)}, Einseiter ${s.sheet.toFixed(2)}`);
console.log(`  auf Klick (immer Sonnet sofort): Lernzettel ${LIVE.lernzettel}, Klausur-Spickzettel ${LIVE.spickzettel}`);

console.log('\nMonat in € (nur KI):');
for (const [pname, p] of Object.entries(PROFILES)) {
  console.log(`  ${pname}`);
  for (const [name, s] of Object.entries(SCEN)) {
    const centsUsd = p.summary * s.f.summary + p.help * s.f.help + p.sheets * s.sheet + p.lernzettel * LIVE.lernzettel + p.spickzettel * LIVE.spickzettel;
    const eur = centsUsd / 100 / USD_PER_EUR;
    const auto = (p.summary * s.f.summary + p.help * s.f.help + p.sheets * s.sheet) / 100 / USD_PER_EUR;
    console.log(`    ${name.padEnd(52)} ${eur.toFixed(2).padStart(5)} €  (davon automatisch ${auto.toFixed(2)} €)`);
  }
}

#!/usr/bin/env node
// Monatskosten der KI je Studi aus den gemessenen Token der Blindtests (docs/ki-konzept.md).
//   node eval/study-models/costs.mjs [--english-share 0.22]
// Rechenweg: Token je Aufgabe = Mittelwert der Testläufe über Claude Code. Claude Code legt ~2 700 Token eigene
// Anweisung dazu und liest lange Eingaben für das Antwortformat ein zweites Mal aus dem Cache; beides fällt bei
// direkten API-Aufrufen weg und wird abgezogen. Preise Anthropic 01.12.2026, Batch = halber Preis.
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const argv = process.argv.slice(2);
const opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : d; };
const englishShare = +opt('--english-share', '0.22'); // Anteil englischer Unterlagen (bei Rayyan: Softwaretechnik)
const CC_OVERHEAD = 2700;
const USD_PER_EUR = 1.0894;
const PRICE = { sonnet: [2, 10], haiku: [0.1, 0.5] }; // $ je 1 M Token (Haiku bis 100k Eingabe, darüber 5×)
const H = '.claude/hillclimb/';

const rows = (p) => (existsSync(p) ? readFileSync(p, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)) : []);
const avg = (a) => a.reduce((x, y) => x + y, 0) / (a.length || 1);
const inTok = (u) => {
  const secondPass = u.cache_creation_input_tokens > 10_000 && u.cache_read_input_tokens > 0.6 * u.cache_creation_input_tokens;
  return Math.max(0, (secondPass ? u.input_tokens + u.cache_creation_input_tokens : u.input_tokens + u.cache_creation_input_tokens + u.cache_read_input_tokens) - CC_OVERHEAD);
};
function measured(path, filter = () => true) {
  const rs = rows(path).filter((r) => (r.status ? r.status === 'ok' : true)).filter(filter);
  if (!rs.length) return null;
  return { n: rs.length, in: avg(rs.map((r) => inTok(r.usage))), out: avg(rs.map((r) => r.usage.output_tokens)), s: avg(rs.map((r) => r.latency_s)) };
}
const isHelp = (r) => r.tags[0].startsWith('help');
const notSE = (r) => r.tags[1] !== 'Softwaretechnik';

// Gemessene Optionen je Aufgabe: [Modell, Messung]
const OPT = {
  'summary sonnet': ['sonnet', measured(H + 'study-models/baseline/results.jsonl', (r) => !isHelp(r))],
  'summary haiku-max': ['haiku', measured(H + 'study-models/v4/results.jsonl', (r) => !isHelp(r) && notSE(r))],
  'help sonnet': ['sonnet', measured(H + 'study-models/baseline/results.jsonl', isHelp)],
  'help haiku-high': ['haiku', measured(H + 'study-models/v5/results.jsonl', (r) => isHelp(r) && notSE(r))],
  'help haiku-max': ['haiku', measured(H + 'study-models/v4/results.jsonl', (r) => isHelp(r) && notSE(r))],
  'week sonnet': ['sonnet', measured(H + 'sheet-models/baseline/results.jsonl')],
  'week haiku-high': ['haiku', measured(H + 'sheet-models/v2/results.jsonl')],
  'week haiku-max': ['haiku', measured(H + 'sheet-models/v1/results.jsonl')],
  'exam sonnet (Auswertungen)': ['sonnet', measured(H + 'exam-models/baseline/results.jsonl')],
  'exam haiku-max (Auswertungen)': ['haiku', measured(H + 'exam-models/v1/results.jsonl')],
};
const ct = (key, batch) => { const [model, m] = OPT[key]; if (!m) return NaN; const [i, o] = PRICE[model]; return ((m.in * i + m.out * o) / 1e6) * 100 * (batch ? 0.5 : 1); };
const LERNZETTEL = 21; // Sonnet sofort, gemessen 01.12. an Rayyans Lernzetteln (docs/ki-kosten.md)

console.log('Gemessen je Aufgabe (direkte API, ohne Claude-Code-Anteil):');
for (const [k, [model, m]] of Object.entries(OPT)) if (m) console.log(`  ${k.padEnd(30)} ${String(m.n).padStart(2)} Läufe  Ø ${String(Math.round(m.in)).padStart(6)} rein ${String(Math.round(m.out)).padStart(7)} raus  Ø ${String(Math.round(m.s)).padStart(4)} s  ${ct(k, false).toFixed(2).padStart(6)} ct$ sofort  ${ct(k, true).toFixed(2).padStart(6)} ct$ Batch`);

// Profile je Monat (4,33 Wochen). Dateien: Rayyans 5 Module, nur Lernstoff (docs/ki-konzept.md Abschnitt 3):
// 72 Lernstoff-Dateien ohne Blätter + 34 Blätter in 7 Wochen → ~45 Auswertungen + ~21 Lernhilfen im Monat.
const PROFILES = {
  'mäßig (2 Einseiter/Woche, 1 Lernzettel, 1 Spickzettel)': { summary: 45, help: 21, week: 8.7, lernzettel: 1, exam: 1 },
  'fleißig (5 Einseiter/Woche, 2 Lernzettel, 2 Spickzettel)': { summary: 45, help: 21, week: 21.7, lernzettel: 2, exam: 2 },
  'Klausurmonat fleißig (4 Lernzettel, 5 Spickzettel)': { summary: 45, help: 21, week: 21.7, lernzettel: 4, exam: 5 },
};
const e = englishShare;
const blend = (a, b) => a * (1 - e) + b * e; // englische Unterlagen nach Regel mit Sonnet
const SCEN = {
  'A heute: alles Sonnet sofort': { summary: ct('summary sonnet'), help: ct('help sonnet'), week: ct('week sonnet'), exam: 34 },
  'B Sonnet, Hintergrund per Batch': { summary: ct('summary sonnet', 1), help: ct('help sonnet', 1), week: ct('week sonnet', 1), exam: ct('exam sonnet (Auswertungen)') },
  'C nur Haiku max (Batch), Rest Sonnet': { summary: ct('summary haiku-max', 1), help: ct('help haiku-max', 1), week: ct('week sonnet', 1), exam: ct('exam sonnet (Auswertungen)') },
  'R Regelwerk (Blatt Haiku high, Rest Haiku max, Englisch Sonnet)': {
    summary: blend(ct('summary haiku-max', 1), ct('summary sonnet', 1)), help: blend(ct('help haiku-high', 1), ct('help sonnet', 1)),
    week: ct('week sonnet', 1), exam: ct('exam sonnet (Auswertungen)'),
  },
  'R+ Regelwerk, Einseiter Haiku high': {
    summary: blend(ct('summary haiku-max', 1), ct('summary sonnet', 1)), help: blend(ct('help haiku-high', 1), ct('help sonnet', 1)),
    week: blend(ct('week haiku-high', 1), ct('week sonnet', 1)), exam: ct('exam sonnet (Auswertungen)'),
  },
};
console.log(`\nJe Aufgabe in ct$ (Englisch-Anteil ${Math.round(e * 100)} %; Lernzettel immer Sonnet sofort ${LERNZETTEL} ct$):`);
for (const [name, s] of Object.entries(SCEN)) console.log(`  ${name.padEnd(64)} Datei ${s.summary.toFixed(2)}  Blatt ${s.help.toFixed(2)}  Einseiter ${s.week.toFixed(2)}  Spickzettel ${s.exam.toFixed(1)}`);

console.log('\nMonat in € (nur KI):');
for (const [pname, p] of Object.entries(PROFILES)) {
  console.log(`  ${pname}`);
  for (const [name, s] of Object.entries(SCEN)) {
    const auto = p.summary * s.summary + p.help * s.help + p.week * s.week;
    const total = auto + p.lernzettel * LERNZETTEL + p.exam * s.exam;
    console.log(`    ${name.padEnd(64)} ${(total / 100 / USD_PER_EUR).toFixed(2).padStart(5)} €  (automatisch ${(auto / 100 / USD_PER_EUR).toFixed(2)} €)`);
  }
}

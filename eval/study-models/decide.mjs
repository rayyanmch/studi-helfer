#!/usr/bin/env node
// Urteil zum Modellvergleich (Regel von Rayyan, 01.12.): Haiku übernimmt die Datei-Auswertung, wenn es in
// mindestens 70 % der Fälle gleich gut oder besser ist und nicht mehr inhaltliche Fehler macht als Sonnet.
// Zeigt außerdem den gemessenen Token-Verbrauch je Aufruf (zum Nachschärfen von docs/ki-kosten.md).
//   node eval/study-models/decide.mjs [.claude/hillclimb/study-models]
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const flow = process.argv[2] || '.claude/hillclimb/study-models';
const rows = (v) => {
  const p = join(flow, v, 'results.jsonl');
  return existsSync(p) ? readFileSync(p, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((r) => r.status === 'ok') : [];
};
const base = rows('baseline');
const haiku = rows('v1');
const PRICE = { 'claude-sonnet-5-5': [2, 10], 'claude-haiku-5-5': [0.1, 0.5], 'claude-opus-5-5': [4, 20] };
const usd = (m, u) => { const [i, o] = PRICE[m] || [0, 0]; return ((u.input_tokens + u.cache_creation_input_tokens * 1.25 + u.cache_read_input_tokens * 0.05) * i + u.output_tokens * o) / 1e6; };
const stats = (rs, label) => {
  if (!rs.length) return console.log(`${label}: noch keine Ergebnisse`);
  const inT = rs.map((r) => r.usage.input_tokens + r.usage.cache_read_input_tokens + r.usage.cache_creation_input_tokens);
  const outT = rs.map((r) => r.usage.output_tokens);
  const cost = rs.map((r) => usd(r.model, r.usage));
  const avg = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  console.log(`${label} (${rs[0].model}, ${rs.length} Fälle): Ø ${Math.round(avg(inT))} Token rein, ${Math.round(avg(outT))} raus, Ø ${(avg(cost) * 100).toFixed(2)} ct$ je Aufruf (Listenpreis, ohne Batch), Format ok ${rs.filter((r) => r.grade.valid === 1).length}/${rs.length}`);
};
stats(base, 'Sonnet 5.5');
stats(haiku, 'Haiku 5.5 ');
if (!haiku.length) process.exit(0);
const n = haiku.length;
const notWorse = haiku.filter((r) => r.grade.not_worse === 1).length;
const wins = haiku.filter((r) => r.grade.win === 1).length;
const losses = haiku.filter((r) => r.grade.win === 0).length;
const hErr = haiku.reduce((s, r) => s + r.grade.haiku_errors, 0);
const sErr = haiku.reduce((s, r) => s + r.grade.sonnet_errors, 0);
const share = notWorse / n;
const se = Math.sqrt((share * (1 - share)) / n);
console.log(`\nHaiku gleich gut oder besser: ${notWorse}/${n} = ${(share * 100).toFixed(0)} % (±${(1.96 * se * 100).toFixed(0)} Punkte), besser ${wins}, schlechter ${losses}`);
console.log(`Inhaltliche Fehler laut Richter: Haiku ${hErr}, Sonnet ${sErr}`);
const pass = share >= 0.7 && hErr <= sErr;
console.log(pass ? '\nURTEIL: Haiku übernimmt die Datei-Auswertung.' : '\nURTEIL: Bei Sonnet bleiben (Haiku erfüllt die Regel nicht).');
for (const r of haiku.filter((r) => r.grade.win === 0)) console.log(`  schlechter: Fall ${r.prompt_id} (${r.tags.join(', ')}): ${String(r.explanation?.not_worse || '').slice(0, 220)}`);

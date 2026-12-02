#!/usr/bin/env node
// Urteil zum Modellvergleich (Regel von Rayyan, 01.12.): Haiku übernimmt die Datei-Auswertung, wenn es in
// mindestens 70 % der Fälle gleich gut oder besser ist und nicht mehr inhaltliche Fehler macht als Sonnet.
// Zeigt außerdem den gemessenen Token-Verbrauch je Aufruf (zum Nachschärfen von docs/ki-kosten.md).
//   node eval/study-models/decide.mjs [variante, Standard v1] [flow-ordner]
//   v1 = Haiku 5.5 (Standard-Aufwand), v2 = Mistral, v3 = Qwen3.5-397B (OVHcloud), v4 = Haiku 5.5 mit Aufwand max
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const variant = process.argv[2] || 'v1';
const flow = process.argv[3] || '.claude/hillclimb/study-models';
const rows = (v) => {
  const p = join(flow, v, 'results.jsonl');
  return existsSync(p) ? readFileSync(p, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((r) => r.status === 'ok') : [];
};
const base = rows('baseline');
const haiku = rows(variant); // Kandidat (Name aus Gewohnheit)
const PRICE = { 'claude-sonnet-5-5': [2, 10], 'claude-haiku-5-5': [0.1, 0.5], 'claude-opus-5-5': [4, 20], 'mistral:mistral-large-4-0': [0.7, 2.1], 'mistral:mistral-medium-2604': [1.5, 7.5], 'mistral:mistral-medium-3-5': [1.5, 7.5], 'ovh:Qwen3.5-397B-A17B': [0.71, 4.25], 'anthropic:claude-haiku-5-5': [0.1, 0.5], 'openai:gpt-6.1-terra': [1, 5], 'openai:gpt-6-luna': [0.1, 0.5] };
const priceOf = (m) => PRICE[m] || PRICE[Object.keys(PRICE).find((k) => String(m).startsWith(k))] || [0, 0];
const usd = (m, u) => { const [i, o] = priceOf(m); return ((u.input_tokens + u.cache_creation_input_tokens * 1.25 + u.cache_read_input_tokens * 0.05) * i + u.output_tokens * o) / 1e6; };
const stats = (rs, label) => {
  if (!rs.length) return console.log(`${label}: noch keine Ergebnisse`);
  const inT = rs.map((r) => r.usage.input_tokens + r.usage.cache_read_input_tokens + r.usage.cache_creation_input_tokens);
  const outT = rs.map((r) => r.usage.output_tokens);
  const cost = rs.map((r) => usd(r.model, r.usage));
  const avg = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  const secs = rs.map((r) => r.latency_s || 0).sort((a, b) => a - b);
  const med = secs[Math.floor(secs.length / 2)];
  console.log(`${label} (${rs[0].model}, Aufwand ${rs[0].effort || 'default'}, ${rs.length} Fälle): Ø ${Math.round(avg(inT))} Token rein, ${Math.round(avg(outT))} raus, Ø ${(avg(cost) * 100).toFixed(2)} ct$ je Aufruf (Listenpreis; Batch die Hälfte), Format ok ${rs.filter((r) => r.grade.valid === 1).length}/${rs.length}`);
  console.log(`  Zeit je Datei: Ø ${avg(secs).toFixed(0)} s, Median ${med.toFixed(0)} s, längste ${secs[secs.length - 1].toFixed(0)} s; Kosten alle ${rs.length} Dateien ${(cost.reduce((x, y) => x + y, 0) * 100).toFixed(1)} ct$`);
};
stats(base, 'Sonnet 5.5');
stats(haiku, `Kandidat ${variant}`);
if (!haiku.length) process.exit(0);
const n = haiku.length;
const notWorse = haiku.filter((r) => r.grade.not_worse === 1).length;
const wins = haiku.filter((r) => r.grade.win === 1).length;
const losses = haiku.filter((r) => r.grade.win === 0).length;
const hErr = haiku.reduce((s, r) => s + r.grade.haiku_errors, 0);
const sErr = haiku.reduce((s, r) => s + r.grade.sonnet_errors, 0);
const share = notWorse / n;
const se = Math.sqrt((share * (1 - share)) / n);
console.log(`\nKandidat gleich gut oder besser: ${notWorse}/${n} = ${(share * 100).toFixed(0)} % (±${(1.96 * se * 100).toFixed(0)} Punkte), besser ${wins}, schlechter ${losses}`);
console.log(`Inhaltliche Fehler laut Richter: Kandidat ${hErr}, Sonnet ${sErr}`);
const pass = share >= 0.7 && hErr <= sErr;
console.log(pass ? `\nURTEIL: ${haiku[0].model} übernimmt die Datei-Auswertung.` : `\nURTEIL: Bei Sonnet bleiben (${haiku[0].model} erfüllt die Regel nicht).`);
for (const r of haiku.filter((r) => r.grade.win === 0)) console.log(`  schlechter: Fall ${r.prompt_id} (${r.tags.join(', ')}): ${String(r.explanation?.not_worse || '').slice(0, 220)}`);

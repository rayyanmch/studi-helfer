#!/usr/bin/env node
// Faire Lesart der Blindtests: Der Richter sagt selten „gleich“, zwei gleich gute Fassungen landen bei ~50 % „gleich gut
// oder besser“. Deshalb hier: Anteil der Siege unter den entschiedenen Urteilen (Siege / (Siege + Niederlagen)) mit
// 95-%-Bereich (Wilson) und Fehlerverhältnis. „Gleichwertig“ = Siegquote ≥ 50 % oder Bereich enthält 50 %, und Fehler ≤ 1,15 × Sonnet.
//   node eval/study-models/fairness.mjs
import { readFileSync, existsSync } from 'node:fs';
const H = '.claude/hillclimb/';
const rd = (p) => (existsSync(p) ? readFileSync(p, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)) : []);
function wilson(k, n) { if (!n) return [0, 0]; const z = 1.96, p = k / n, d = 1 + z * z / n, c = p + z * z / (2 * n), m = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)); return [(c - m) / d, (c + m) / d]; }
function fileVerdicts(flows, v, filter) {
  const out = [];
  for (const f of flows) {
    for (const r of rd(`${H}${f}/${v}/results.jsonl`).filter((r) => r.status === 'ok' && filter(r))) out.push({ win: r.grade.win, ce: r.grade.haiku_errors, se: r.grade.sonnet_errors });
    for (const r of rd(`${H}${f}/${v}/rejudge-swap.jsonl`).filter((r) => filter(r))) out.push({ win: r.now.win, ce: r.now.haiku_errors, se: r.now.sonnet_errors });
  }
  return out;
}
function sheetVerdicts(flow, v) {
  return [...rd(`${H}${flow}/${v}/judge-same.jsonl`), ...rd(`${H}${flow}/${v}/judge-swap.jsonl`)].map((r) => ({ win: r.win, ce: r.variant_errors, se: r.sonnet_errors }));
}
function line(label, xs) {
  if (!xs.length) return console.log(`${label.padEnd(52)} noch keine Urteile`);
  const w = xs.filter((x) => x.win === 1).length, l = xs.filter((x) => x.win === 0).length, t = xs.length - w - l;
  const [lo, hi] = wilson(w, w + l); const ce = xs.reduce((s, x) => s + x.ce, 0), se = xs.reduce((s, x) => s + x.se, 0);
  const share = w / Math.max(1, w + l); const errOk = ce <= 1.15 * se + 1;
  const verdict = share >= 0.5 && errOk ? 'gleichwertig oder besser' : hi >= 0.5 && errOk ? 'nicht unterscheidbar' : 'schlechter';
  console.log(`${label.padEnd(52)} Siege ${String(w).padStart(2)} : Niederlagen ${String(l).padStart(2)} (gleich ${t}) → Siegquote ${Math.round(share * 100)} % [${Math.round(lo * 100)}–${Math.round(hi * 100)} %], Fehler ${ce}:${se} → ${verdict}`);
}
const both = ['study-models', 'study-models-holdout'];
const help = (r) => r.tags[0].startsWith('help'), lect = (r) => !r.tags[0].startsWith('help');
console.log('Datei-Auswertungen (beide Dateisätze, beide Reihenfolgen) gegen Sonnet 5.5:');
for (const [v, name] of [['v1', 'Haiku medium'], ['v5', 'Haiku high'], ['v6', 'Haiku xhigh'], ['v4', 'Haiku max']]) {
  line(`  ${name} – Vorlesung u. a.`, fileVerdicts(both, v, lect));
  line(`  ${name} – Übungsblätter`, fileVerdicts(both, v, help));
}
// Denkbudget (Task budget) über die API, 02.12.: zum Vergleich Haiku max auf denselben Dateien
for (const [v, name] of [['v4', 'Haiku max (gleiche Dateien)'], ['v12', 'Haiku max, Budget 45k'], ['v10', 'Haiku max, Budget 30k'], ['v11', 'Haiku max, Budget 20k']]) {
  line(`  ${name} – Vorlesung u. a.`, fileVerdicts(['study-models'], v, lect));
  line(`  ${name} – Übungsblätter`, fileVerdicts(['study-models'], v, help));
}
line('  Mistral Medium 3.5 – alle', fileVerdicts(['study-models'], 'v2', () => true));
line('  Mistral Large 4 – alle', fileVerdicts(['study-models'], 'v7', () => true));
line('  OpenAI gpt-6-luna – Vorlesung u. a.', fileVerdicts(['study-models'], 'v8', lect));
line('  OpenAI gpt-6-luna – Übungsblätter', fileVerdicts(['study-models'], 'v8', help));
line('  OpenAI gpt-6.1-terra – Vorlesung u. a.', fileVerdicts(['study-models'], 'v9', lect));
line('  OpenAI gpt-6.1-terra – Übungsblätter', fileVerdicts(['study-models'], 'v9', help));
console.log('\nWochen-Einseiter gegen Sonnet 5.5 (high):');
for (const [v, name] of [['v2', 'Haiku high'], ['v4', 'Haiku xhigh'], ['v3', 'Sonnet aus Auswertungen'], ['v5', 'Sonnet medium'], ['v6', 'Sonnet low'], ['v7', 'OpenAI gpt-6.1-terra']]) line(`  ${name}`, sheetVerdicts('sheet-models', v));
console.log('\nKlausur-Spickzettel gegen Sonnet 5.5 (high, voller Text):');
for (const [v, name] of [['v2', 'Sonnet aus Auswertungen'], ['v3', 'Sonnet medium'], ['v4', 'Sonnet low'], ['v5', 'Haiku xhigh'], ['v6', 'OpenAI gpt-6.1-terra'], ['v7', 'OpenAI terra, Denken xhigh']]) line(`  ${name}`, sheetVerdicts('exam-full', v));
console.log('\nLernzettel gegen Sonnet 5.5 (high):');
for (const [v, name] of [['v1', 'Sonnet medium'], ['v2', 'Sonnet low'], ['v3', 'Haiku xhigh'], ['v4', 'OpenAI gpt-6.1-terra'], ['v5', 'OpenAI terra, Denken xhigh']]) line(`  ${name}`, sheetVerdicts('study-sheets', v));
console.log('\nLernzettel über 3–5 Wochen (12–16 Seiten) gegen Sonnet 5.5, voller Text:');
for (const [v, name] of [['v1', 'OpenAI gpt-6.1-terra'], ['v2', 'Haiku xhigh (nachts)']]) line(`  ${name}`, sheetVerdicts('multi-sheets', v));
console.log('\nLernzettel über das ganze Semester (über 220 000 Zeichen) gegen Sonnet 5.5 mit vollem Text:');
for (const [v, name] of [['v1', 'Sonnet aus Auswertungen (App heute)'], ['v2', 'OpenAI gpt-6.1-terra, voller Text']]) line(`  ${name}`, sheetVerdicts('semester-sheets', v));

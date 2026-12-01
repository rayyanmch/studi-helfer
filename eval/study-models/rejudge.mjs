#!/usr/bin/env node
// Zweiter Richter-Durchgang ohne neue Kandidaten: misst, wie stabil das Urteil des Richters ist.
//   node eval/study-models/rejudge.mjs <variante> [--swap] [--tag name] [--concurrency 3] [--flow dir]
// Liest den Kandidaten aus <variante>/traces/<id>_rep0.json und die Sonnet-Referenz aus baseline/ref/<id>,
// bewertet neu (mit --swap in umgekehrter A/B-Reihenfolge) und schreibt <variante>/rejudge-<tag>.jsonl.
// Der Richter (Anweisung, Schema, Reihenfolge-Regel) wird wörtlich aus run.mjs übernommen; run.mjs bleibt
// unverändert (seine Prüfsumme gehört zur Freigabe des Testaufbaus).
import { readFileSync, writeFileSync, appendFileSync, existsSync, unlinkSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const argv = process.argv.slice(2);
const variant = argv[0];
const opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : d; };
const swap = argv.includes('--swap');
const tag = opt('--tag', swap ? 'swap' : 'same');
const conc = +opt('--concurrency', 3);
const flow = opt('--flow', '.claude/hillclimb/study-models');
if (!variant || !/^v\d+$/.test(variant)) { console.error('usage: rejudge.mjs v<N> [--swap] [--tag name] [--concurrency N]'); process.exit(2); }

// Richter-Code aus run.mjs laden, ohne main() zu starten
let src = readFileSync(join(HERE, 'run.mjs'), 'utf8');
const cut = src.indexOf('let workersStarted = false;');
if (cut < 0) throw new Error('run.mjs: Ende nicht gefunden');
src = src.slice(0, cut);
const ORDER = 'const aIsVariant = variantIsA(input.id);';
if (!src.includes(ORDER)) throw new Error('run.mjs: Reihenfolge-Regel nicht gefunden');
if (swap) src = src.replace(ORDER, 'const aIsVariant = !variantIsA(input.id);');
src += '\nexport { gradeCase, sourceText, loadCases };\nexport function setFlow(f) { FLOW_DIR = f; }\n';
const tmp = join(HERE, `.rejudge-${process.pid}.mjs`);
writeFileSync(tmp, src);
const cleanup = () => { try { unlinkSync(tmp); } catch {} };
process.on('exit', cleanup);
process.on('SIGINT', () => { cleanup(); process.exit(130); });
const H = await import(pathToFileURL(tmp).href);
cleanup();
H.setFlow(flow);

const cases = await H.loadCases();
const orig = new Map(readFileSync(join(flow, variant, 'results.jsonl'), 'utf8').trim().split('\n').filter(Boolean)
  .map((l) => JSON.parse(l)).filter((r) => r.status === 'ok').map((r) => [r.prompt_id, r]));
const out = join(flow, variant, `rejudge-${tag}.jsonl`);
const done = new Set(existsSync(out) ? readFileSync(out, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l).id) : []);

async function one(c) {
  const tr = JSON.parse(readFileSync(join(flow, variant, 'traces', `${c.id}_rep0.json`), 'utf8'));
  const data = JSON.parse(tr[tr.length - 1].content);
  const ref = readFileSync(join(flow, 'baseline', 'ref', c.id), 'utf8');
  const run = { output: JSON.stringify(data), data, source: await H.sourceText(c) };
  let last;
  for (let i = 0; i < 4; i++) {
    try {
      const g = await H.gradeCase(c, run, ref, { variant });
      const o = orig.get(c.id);
      const row = { id: c.id, tags: c.tags, swap, orig: o?.grade, now: g.grade, why: g.explanation?.not_worse };
      appendFileSync(out, JSON.stringify(row) + '\n');
      return row;
    } catch (e) { last = e; await new Promise((r) => setTimeout(r, 15_000 * (i + 1))); }
  }
  console.error(`Fall ${c.id}: ${last?.message}`);
}

const todo = cases.filter((c) => orig.has(c.id) && !done.has(c.id));
let next = 0;
await Promise.all(Array.from({ length: Math.min(conc, todo.length) }, async () => {
  while (next < todo.length) { const c = todo[next++]; await one(c); process.stderr.write('.'); }
}));

const rows = readFileSync(out, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l));
const dir = (g) => (g.win === 1 ? 'variant' : g.win === 0 ? 'sonnet' : 'tie');
const same = rows.filter((r) => r.orig && dir(r.orig) === dir(r.now)).length;
const nwSame = rows.filter((r) => r.orig && r.orig.not_worse === r.now.not_worse).length;
const sum = (k, w) => rows.reduce((s, r) => s + (r[w]?.[k] || 0), 0);
console.log(`\n${variant} ${tag}: ${rows.length} Fälle neu bewertet${swap ? ' (A/B getauscht)' : ''}`);
console.log(`  gleiches Gesamturteil wie im Lauf: ${same}/${rows.length}; gleiches „nicht schlechter“: ${nwSame}/${rows.length}`);
console.log(`  nicht schlechter: vorher ${rows.filter((r) => r.orig?.not_worse === 1).length}, jetzt ${rows.filter((r) => r.now.not_worse === 1).length}`);
console.log(`  Fehler Kandidat/Sonnet: vorher ${sum('haiku_errors', 'orig')}/${sum('sonnet_errors', 'orig')}, jetzt ${sum('haiku_errors', 'now')}/${sum('sonnet_errors', 'now')}`);
for (const r of rows.filter((r) => r.orig && dir(r.orig) !== dir(r.now))) console.log(`  anders: Fall ${r.id} (${r.tags.join(', ')}): vorher ${dir(r.orig)}, jetzt ${dir(r.now)}`);

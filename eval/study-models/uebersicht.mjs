#!/usr/bin/env node
// Ausführlicher Kostenüberblick mit den Modellen, die wir nutzen (Stand 02.12.2026) → docs/ki-kosten.md
//   node eval/study-models/uebersicht.mjs
// Kosten je Aktion: gemessen in den Blindtests (costs.mjs, sheet-eval.mjs), direkte API ohne Claude-Code-Anteil.
// Nutzerprofile sind ANNAHMEN (unten beschrieben); nach der Beta durch echte Werte aus ai_jobs ersetzen.

const USD_PER_EUR = 1.0894; // EZB 01.12.2026
const EUR = (ct) => ct / 100 / USD_PER_EUR;
const net = (p) => (p / 1.19) * 0.85; // −19 % USt, −15 % Apple (Small Business)
const WEEKS = 4.33;
const f = (x, d = 2) => x.toFixed(d).replace('.', ',');
const e = (x) => `${f(x)} €`;

// ct$ je Stück, Credits (sofort/nachts) wie in docs/abo-modelle.md
const A = {
  lecture: { ct: 1.62, name: 'Vorlesung u. a. auswerten', model: 'Haiku 5.5 „max“, Batch', auto: true },
  sheet: { ct: 0.81, name: 'Übungsblatt-Hilfe', model: 'Haiku 5.5 „xhigh“, Batch', auto: true },
  week: { ct: 1.45, name: 'Wochen-Einseiter', model: 'Haiku 5.5 „xhigh“, Batch', auto: true },
  lz1: { ct: 17, cr: 9, name: 'Lernzettel 1 Woche, sofort', model: 'Sonnet 5.5' },
  lz1n: { ct: 1.9, cr: 1, name: 'Lernzettel 1 Woche, bis morgen früh', model: 'Haiku 5.5 „xhigh“, Batch' },
  lzM: { ct: 45, cr: 23, name: 'Lernzettel 3–5 Wochen, sofort', model: 'Sonnet 5.5' },
  lzMn: { ct: 22.5, cr: 12, name: 'Lernzettel 3–5 Wochen, bis morgen früh', model: 'Sonnet 5.5, Batch' },
  lzS: { ct: 76, cr: 38, name: 'Lernzettel ganzes Semester, sofort', model: 'Sonnet 5.5' },
  lzSn: { ct: 38, cr: 19, name: 'Lernzettel ganzes Semester, bis morgen früh', model: 'Sonnet 5.5, Batch' },
  sz: { ct: 9.55, cr: 5, name: 'Klausur-Spickzettel, sofort', model: 'OpenAI gpt-6.1-terra „xhigh“' },
  szn: { ct: 3.5, cr: 2, name: 'Spickzettel bis morgen früh (normaler Kurs)', model: 'Haiku 5.5 „xhigh“, Batch' },
  sznB: { ct: 4.8, cr: 3, name: 'Spickzettel bis morgen früh (großer Kurs)', model: 'terra, Batch' },
  ex: { ct: 2.4, cr: 2, name: 'Einseiter extra, sofort', model: 'terra' },
  exn: { ct: 1.45, cr: 1, name: 'Einseiter extra, bis morgen früh', model: 'Haiku 5.5 „xhigh“, Batch' },
  now: { ct: 5.57, cr: 3, name: '„Jetzt auswerten“ (25 s)', model: 'Sonnet 5.5' },
  pull: { ct: 3.25, cr: 2, name: '„Vorziehen“ (4–8 min)', model: 'Haiku 5.5 „max“ einzeln' },
};

console.log('## Kosten je Aktion\n');
console.log('| Aktion | Modell | Kosten | Credits | ct$ je Credit |');
console.log('|---|---|---|---|---|');
for (const a of Object.values(A)) console.log(`| ${a.name} | ${a.model} | ${f(a.ct, a.ct < 10 ? 2 : 1)} ct$ (${f(EUR(a.ct) * 100, 1)} ct) | ${a.cr ?? 'frei'} | ${a.cr ? f(a.ct / a.cr) : '–'} |`);

// Ein Monat eines Profils: Anzahl je Aktion
function month(use) {
  let auto = 0, click = 0, credits = 0;
  const parts = [];
  for (const [k, n] of Object.entries(use)) {
    const a = A[k]; if (!n) continue;
    const c = n * a.ct;
    if (a.auto) auto += c; else { click += c; credits += n * a.cr; }
    parts.push({ k, n, c });
  }
  return { auto: EUR(auto), click: EUR(click), total: EUR(auto + click), credits, perWeek: credits / WEEKS, parts };
}

// Profile (Annahmen). Dateien je Monat aus Rayyans echtem Semester (5 Module): 72 Lernstoff-Dateien + 34 Blätter in 7 Wochen
// → ~45 Lernstoff + ~21 Blätter im Vorlesungsmonat. Klausurmonat (Feb.): Vorlesungen enden in der 1. Woche → wenig Neues.
const P = {
  gelegenheit: {
    name: 'Gelegenheitsnutzer', who: 'öffnet 3 von 5 Modulen regelmäßig, liest 2 Einseiter, ab und zu ein Lernzettel über Nacht',
    lecture: { lecture: 27, sheet: 13, week: 8.7, lz1n: 1 },
    exam: { lecture: 6, sheet: 3, week: 2, lz1: 1, sz: 2 },
  },
  durchschnitt: {
    name: 'Durchschnitt', who: '5 Module, liest 2 Einseiter je Woche, 1 Lernzettel + 1 Spickzettel sofort im Monat',
    lecture: { lecture: 45, sheet: 21, week: 8.7, lz1: 1, sz: 1 },
    exam: { lecture: 10, sheet: 5, week: 2, lz1: 2, sz: 2 },
  },
  fleissig: {
    name: 'Fleißig', who: '5 Module, liest alle 5 Einseiter jede Woche, 2 Lernzettel + 2 Spickzettel sofort, 1× „Jetzt“ im Monat',
    lecture: { lecture: 45, sheet: 21, week: 21.7, lz1: 2, sz: 2, now: 1 },
    exam: { lecture: 10, sheet: 5, week: 5, lz1: 3, lzM: 1, lz1n: 2, sz: 5 },
  },
  power: {
    name: 'Sehr fleißig', who: '6 Module, alle Einseiter, 4 Lernzettel sofort + 2 über Nacht, 3 Spickzettel, 4× „Jetzt“',
    lecture: { lecture: 60, sheet: 25, week: 26, lz1: 4, lz1n: 2, sz: 3, now: 4 },
    exam: { lecture: 15, sheet: 5, week: 6, lz1: 4, lzM: 2, lz1n: 4, sz: 8, szn: 2 },
  },
};
const PLUS = net(8.99), BASIS = net(2.99);
console.log(`\nNetto: Plus ${e(PLUS)}, Basis ${e(BASIS)}, Credit-Paket ${e(net(1.99))}\n`);

console.log('## Profile im Plus-Abo (je Monat)\n');
console.log('| Profil | Monat | automatisch | auf Klick | KI gesamt | Credits/Woche | Rest |');
console.log('|---|---|---|---|---|---|---|');
const res = {};
for (const [key, p] of Object.entries(P)) {
  for (const kind of ['lecture', 'exam']) {
    const m = month(p[kind]); res[`${key}.${kind}`] = m;
    console.log(`| ${p.name} | ${kind === 'lecture' ? 'Vorlesung' : 'Klausur'} | ${e(m.auto)} | ${e(m.click)} | **${e(m.total)}** | ${f(m.perWeek, 0)} | **${e(PLUS - m.total)}** |`);
  }
}

console.log('\n## Fleißig im Detail\n');
for (const kind of ['lecture', 'exam']) {
  const m = res[`fleissig.${kind}`];
  console.log(`${kind === 'lecture' ? 'Vorlesungsmonat' : 'Klausurmonat'}:`);
  for (const { k, n, c } of m.parts) console.log(`  ${f(n, n % 1 ? 1 : 0)} × ${A[k].name} (${A[k].model}) = ${e(EUR(c))}${A[k].cr ? ` · ${n * A[k].cr} Credits` : ''}`);
  console.log(`  Summe ${e(m.total)}, ${m.credits} Credits (${f(m.perWeek, 1)}/Woche), Rest ${e(PLUS - m.total)}`);
}

// Semester des fleißigen Studis: Okt–Jan Plus, Feb Plus (Klausuren), März Basis (Zweittermine, keine neuen Dateien)
const L = res['fleissig.lecture'].total, X = res['fleissig.exam'].total;
const marchCost = EUR(1 * A.lecture.ct); // kaum Neues
const semRev = 5 * PLUS + BASIS, semCost = 4 * L + X + marchCost;
console.log(`\n## Semester fleißig (Okt–Feb Plus, März Basis)\n  Einnahmen ${e(semRev)}, KI ${e(semCost)}, Rest ${e(semRev - semCost)} (${e((semRev - semCost) / 6)} im Monat)`);
const semRevP = 6 * PLUS, semCostP = 4 * L + X + EUR(A.lecture.ct + A.lz1.ct);
console.log(`  Variante: alle 6 Monate Plus (März 1 Lernzettel für den Zweittermin): Einnahmen ${e(semRevP)}, KI ${e(semCostP)}, Rest ${e(semRevP - semCostP)}`);

// Höchstwerte
console.log('\n## Höchstwerte je Plus-Abo\n');
const autoMax = (files, modules) => EUR(files * A.lecture.ct + modules * WEEKS * A.week.ct);
const worst = (credits, ctPerCredit, files, modules) => autoMax(files, modules) + EUR(credits * ctPerCredit);
const realCt = Math.max(...Object.values(A).filter((a) => a.cr).map((a) => a.ct / a.cr)); // teuerste Aktion je Credit
const rows = [
  ['Vorlesungsmonat: 40/Woche verbraucht, 100 Dateien, 6 Module', 40 * WEEKS, 100, 6],
  ['Klausurmonat in der Vorlesungszeit, Klausurmodus 60/Woche + Reserve 80, 100 Dateien, 6 Module', 80 + 60 * (WEEKS - 1), 100, 6],
  ['Klausurmonat nach den Vorlesungen (20 Dateien, Einseiter 1 Woche), 60/Woche + Reserve', 80 + 60 * (WEEKS - 1), 20, 6 / WEEKS],
  ['wie Zeile 2, aber Klausurmodus 50/Woche', 80 + 50 * (WEEKS - 1), 100, 6],
];
console.log('| Fall | Credits | KI (Credit = 2 ct$) | KI (teuerste echte Aktion) | Rest |');
console.log('|---|---|---|---|---|');
for (const [name, cr, files, mods] of rows) {
  const w2 = worst(cr, 2, files, mods), wr = worst(cr, realCt, files, mods);
  console.log(`| ${name} | ${Math.round(cr)} | ${e(w2)} | ${e(wr)} | ${e(PLUS - w2)} bis ${e(PLUS - wr)} |`);
}
console.log(`  teuerste Aktion je Credit: ${f(realCt)} ct$`);

// Basis
console.log('\n## Basis (2,99 €)\n');
const bTyp = EUR(45 * A.lecture.ct + 21 * A.sheet.ct), bMax = EUR(80 * A.lecture.ct), bCr = EUR(5 * WEEKS * 2);
console.log(`  typisch (45 + 21 Dateien): KI ${e(bTyp)}, Rest ${e(BASIS - bTyp)}`);
console.log(`  höchstens (80 Dateien): KI ${e(bMax)}, Rest ${e(BASIS - bMax)}; mit optional 5 Credits/Woche ${e(bMax + bCr)}, Rest ${e(BASIS - bMax - bCr)}`);
console.log(`  Credit-Paket 50 für 1,99 €: netto ${e(net(1.99))}, Kosten höchstens ${e(EUR(100))}, Rest mindestens ${e(net(1.99) - EUR(100))}`);

// Einmalig: Einstieg mitten im Semester, Testphase
console.log('\n## Einmalige Kosten je neuem Nutzer\n');
const backlog = EUR(72 * A.lecture.ct + 34 * A.sheet.ct);
console.log(`  Einstieg in Woche 7, alle alten Wochen später geöffnet: ${e(backlog)} (verteilt, „ältere Wochen erst beim ersten Öffnen“)`);
const trialAuto = EUR(10 * A.lecture.ct + 5 * A.sheet.ct + 5 * A.week.ct + 10 * A.lecture.ct + 5 * A.sheet.ct); // 1 Woche + aktuelle/letzte Woche nachholen
console.log(`  Testwoche Plus: automatisch ${e(trialAuto)}; mit 40 Test-Credits voll genutzt ${e(trialAuto + EUR(40 * realCt))}; mit 15 Test-Credits ${e(trialAuto + EUR(15 * realCt))}`);
for (const conv of [0.2, 0.3, 0.5]) console.log(`    bei ${conv * 100} % Umwandlung kostet ein neuer Abonnent ${e((trialAuto + EUR(20 * realCt)) / conv)} an Testkosten (Ø 20 Credits genutzt)`);

// Bevölkerung (pricing.mjs, zwei Abos, --terra --haiku-night): je Abonnent und Semester 18,95 € netto, 3,89 € KI
const REV = 18.95 / 6, AI = 3.89 / 6;
console.log(`\n## Alle Abonnenten (Simulation pricing.mjs): je Abonnent und Monat netto ${e(REV)}, KI ${e(AI)}, Rest ${e(REV - AI)}`);
const grossPerSub = (18.95 / 6 / 0.85) * 1.19; // Brutto-Umsatz je Abonnent (für RevenueCat)
console.log('\n| Abonnenten | Einnahmen netto | KI | Fixkosten (Spanne) | Rest vor Steuern |');
console.log('|---|---|---|---|---|');
for (const [n, fixLo, fixHi] of [[50, 35, 95], [100, 35, 95], [500, 45, 110], [1000, 50, 120], [5000, 110, 260], [10000, 160, 380]]) {
  const mtrUsd = n * grossPerSub * USD_PER_EUR;
  const rc = mtrUsd >= 2500 ? (0.01 * mtrUsd) / USD_PER_EUR : 0; // RevenueCat 1 % des ganzen Umsatzes ab 2 500 $
  const lo = fixLo + rc, hi = fixHi + rc;
  console.log(`| ${n.toLocaleString('de-DE')} | ${Math.round(n * REV).toLocaleString('de-DE')} € | ${Math.round(n * AI).toLocaleString('de-DE')} € | ${Math.round(lo)}–${Math.round(hi)} € (RevenueCat ${Math.round(rc)} €) | ${Math.round(n * (REV - AI) - hi).toLocaleString('de-DE')}–${Math.round(n * (REV - AI) - lo).toLocaleString('de-DE')} € |`);
}
console.log(`  Gewinnschwelle: Fixkosten 35 € → ${Math.ceil(35 / (REV - AI))} Abonnenten, 95 € → ${Math.ceil(95 / (REV - AI))}, 175 € (mit Steuerberatung) → ${Math.ceil(175 / (REV - AI))}`);

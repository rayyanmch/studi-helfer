#!/usr/bin/env node
// Preismodelle für Ordo über ein Semester simulieren (docs/abo-modelle.md).
//   node eval/study-models/pricing.mjs [--mix 25,45,22,8] [--lazy] [--pause 0.5] [--hopper 0.15]
//   --pause: Anteil der Monatsabonnenten, die in der Semesterpause kündigen (Semester-/Jahrespass: niemand)
//   --hopper: zusätzliche „Klausur-Hopper“ je Abonnent (nehmen ein Monatsabo nur im Klausurmonat, nutzen wie „fleißig“)
// Kosten je Aktion: gemessen (eval/study-models/costs.mjs, Stand 02.12.2026), ct$ → € mit 1 € = 1,0894 $.
// Netto aus einem App-Store-Preis: Preis / 1,19 (USt) × 0,85 (Apple Small Business 15 %).
// Nutzertypen und ihr Verbrauch sind ANNAHMEN (siehe Doku); --mix ändert die Anteile.

const argv = process.argv.slice(2);
const opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : d; };
const LAZY = argv.includes('--lazy'); // automatische Auswertung nur für Module, die man nutzt
const PAUSE = +opt('--pause', '0.5');
const HOPPER = +opt('--hopper', '0.15');
const EUR = (ctUsd) => ctUsd / 100 / 1.0894;
const net = (priceEur) => (priceEur / 1.19) * 0.85;

// Kosten je Aktion in ct$ (gemessen)
const C = { lecture: 1.62, sheet: 0.81, week: 1.45, lzNow: 21, lzNight: 10.5, szNow: 40, szNight: 20 }; // Einseiter: Haiku xhigh im Batch (vorher Sonnet 4,52)
if (argv.includes('--haiku-night')) { C.lzNight = 1.9; C.szNight = 5; }
if (argv.includes('--terra')) { C.szNow = 9.55; C.szNight = 4.15; } // Spickzettel sofort mit OpenAI terra (xhigh); nachts Haiku (<100k) bzw. terra-Batch (>100k) // „bis morgen früh“ mit Haiku xhigh im Batch (Spickzettel: Mittel aus <100k und >100k Token)

// Semester: 4 Vorlesungsmonate, 1 Klausurmonat, 1 Pause
const MONTHS = ['lecture', 'lecture', 'lecture', 'lecture', 'exam', 'break'];
// Nutzertypen (Annahmen). files = automatische Auswertungen je Monat (Lernstoff/Blätter), weeks = Einseiter-Module,
// lz/sz = Lernzettel/Spickzettel, die der Nutzer haben MÖCHTE (das Modell entscheidet, ob sofort, nachts oder gar nicht).
const TYPES = {
  kaum: { label: 'kaum aktiv (zahlt, nutzt KI selten)', use: { lecture: { lec: 45, sh: 21, weeks: 5, open: 0.2, lz: 0, sz: 0 }, exam: { lec: 8, sh: 4, weeks: 0, open: 0, lz: 0, sz: 1 }, break: { lec: 0, sh: 0, weeks: 0, open: 0, lz: 0, sz: 0 } } },
  maessig: { label: 'mäßig', use: { lecture: { lec: 45, sh: 21, weeks: 5, open: 0.5, lz: 1, sz: 0.5 }, exam: { lec: 10, sh: 5, weeks: 0, open: 0, lz: 2, sz: 2 }, break: { lec: 0, sh: 0, weeks: 0, open: 0, lz: 0, sz: 0 } } },
  fleissig: { label: 'fleißig', use: { lecture: { lec: 45, sh: 21, weeks: 5, open: 1, lz: 2, sz: 1 }, exam: { lec: 10, sh: 5, weeks: 0, open: 0, lz: 4, sz: 5 }, break: { lec: 0, sh: 0, weeks: 0, open: 0, lz: 0, sz: 0 } } },
  extrem: { label: 'extrem (Top-Nutzer)', use: { lecture: { lec: 60, sh: 25, weeks: 6, open: 1, lz: 6, sz: 3 }, exam: { lec: 15, sh: 5, weeks: 0, open: 0, lz: 10, sz: 10 }, break: { lec: 0, sh: 0, weeks: 0, open: 0, lz: 1, sz: 1 } } },
};
const mix = (opt('--mix', '25,45,22,8')).split(',').map(Number);
const SHARE = Object.fromEntries(Object.keys(TYPES).map((k, i) => [k, mix[i] / 100]));

// Automatische Kosten eines Monats. Einseiter: weeks Module × 4,33 Wochen; „open“ = Anteil, der wirklich gelesen wird.
// --lazy: Auswertungen/Einseiter nur für genutzte Module → skaliert mit der Aktivität (kaum 25 %, mäßig 60 %, sonst 100 %).
function autoCost(u, typeKey, rules) {
  const lazyFactor = LAZY || rules.lazy ? { kaum: 0.25, maessig: 0.6, fleissig: 1, extrem: 1 }[typeKey] : 1;
  const lec = Math.min(u.lec, rules.fileCap ?? Infinity) * lazyFactor;
  const sh = Math.min(u.sh, Math.max(0, (rules.fileCap ?? Infinity) - u.lec)) * lazyFactor;
  const weeks = Math.min(u.weeks, rules.weekModules ?? Infinity) * 4.33 * (rules.weekOnlyIfOpened ? Math.max(u.open, 0.2) : 1) * lazyFactor;
  return lec * C.lecture + sh * C.sheet + weeks * C.week;
}

// Blätter auf Klick nach den Regeln eines Modells verteilen: sofort / nachts / abgelehnt
function sheetCost(u, rules, extra = 0) {
  const lz = u.lz, sz = u.sz;
  const total = lz + sz;
  const nowCap = (rules.nowPerMonth ?? Infinity) + extra;
  const allCap = (rules.allPerMonth ?? Infinity) + extra;
  const served = Math.min(total, allCap);
  const now = Math.min(served, nowCap);
  const night = served - now;
  // Anteile LZ/SZ gleich verteilen
  const fLz = total ? lz / total : 0, fSz = total ? sz / total : 0;
  const cost = now * (fLz * C.lzNow + fSz * C.szNow) + night * (fLz * C.lzNight + fSz * C.szNight);
  return { cost, now, night, refused: total - served };
}

// Preismodelle
const MODELS = {
  'A Credits (bisher: +1/Tag, max. 30)': {
    price: { month: 4.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 4, allPerMonth: 6 }, // ~30 Credits ≈ 4 sofort + 2 nachts
    note: 'sichtbarer Zähler',
  },
  'B Flatrate, Fair Use: 8 sofort, danach nachts, max. 20': {
    price: { month: 4.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20 },
    note: 'kein Zähler; ab dem 9. Blatt „bis morgen früh“',
  },
  'B2 wie B + smarte Automatik': {
    price: { month: 4.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20, lazy: true, weekOnlyIfOpened: true },
    note: 'kleinste Änderung am jetzigen Konzept',
  },
  'C Semesterpass 29,99 € (6 Monate), Fair Use wie B': {
    price: { semester: 29.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20 },
    note: 'kein Monatsabo nur für die Klausurphase',
  },
  'C2 Semesterpass 24,99 €, Fair Use wie B': {
    price: { semester: 24.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20 },
    note: '≈ 4,17 €/Monat',
  },
  'C3 Jahrespass 39,99 € (2 Semester), Fair Use wie B': {
    price: { year: 39.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20 },
    note: '≈ 3,33 €/Monat, beide Semester',
  },
  'S Semesterpass 29,99 € + smarte Automatik (nur genutzte Module, Einseiter nur wenn gelesen)': {
    price: { semester: 29.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20, lazy: true, weekOnlyIfOpened: true },
    note: 'Empfehlungskandidat',
  },
  'M Monat 5,99 € + smarte Automatik, Fair Use wie B': {
    price: { month: 5.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20, lazy: true, weekOnlyIfOpened: true },
    note: 'Monatsoption neben dem Semesterpass',
  },
  'K Semesterpass 29,99 € + smarte Automatik + Klausurmodus (Klausurmonat: 16 sofort, max. 30)': {
    price: { semester: 29.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20, lazy: true, weekOnlyIfOpened: true, exam: { nowPerMonth: 16, allPerMonth: 30 } },
    note: 'Ordo kennt die Klausurtermine',
  },
  'U Semesterpass 24,99 € (4 Blätter/Monat) + Klausur-Upgrade 4,99 € (4 Wochen, 20 sofort)': {
    price: { semester: 24.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 4, allPerMonth: 8, lazy: true, weekOnlyIfOpened: true },
    upgrade: { price: 4.99, rules: { nowPerMonth: 20, allPerMonth: 30 }, buys: { kaum: 0, maessig: 0.3, fleissig: 0.8, extrem: 1 } },
    note: 'AMBOSS-Muster',
  },
  'D Plus 3,99 € / Pro 7,99 € (Pro: Fair Use 20 sofort)': {
    tiers: { kaum: 'plus', maessig: 'plus', fleissig: 'pro', extrem: 'pro' },
    plus: { price: { month: 3.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 2, allPerMonth: 4 } },
    pro: { price: { month: 7.99 }, rules: { fileCap: 120, weekModules: 8, nowPerMonth: 20, allPerMonth: 30 } },
    note: 'Nutzer wählen selbst',
  },
  'E Basis 3,99 € + Klausur-Paket 2,99 €/Modul': {
    price: { month: 3.99 }, rules: { fileCap: 80, weekModules: 5, nowPerMonth: 2, allPerMonth: 4 },
    booster: { price: 2.99, perPack: 6, packs: { kaum: 0, maessig: 1, fleissig: 3, extrem: 5 } }, // im Klausurmonat
    note: 'mehr Blätter nur über ein Paket je Klausur',
  },
};

function simulate(model, typeKey) {
  const t = TYPES[typeKey];
  let cost = 0, revenue = 0, refused = 0, night = 0;
  const m = model.tiers ? model[model.tiers[typeKey]] : model;
  const monthly = Boolean(m.price.month);
  for (const month of MONTHS) {
    const u = t.use[month];
    const active = monthly && month === 'break' ? 1 - PAUSE : 1; // Anteil, der in diesem Monat zahlt und nutzt
    let extra = 0;
    if (model.booster && month === 'exam') {
      const packs = model.booster.packs[typeKey];
      revenue += packs * net(model.booster.price);
      extra = packs * model.booster.perPack;
    }
    let rules = month === 'exam' && m.rules.exam ? { ...m.rules, ...m.rules.exam } : m.rules;
    if (model.upgrade && month === 'exam' && model.upgrade.buys[typeKey]) {
      const b = model.upgrade.buys[typeKey]; // Anteil dieses Typs, der das Klausur-Upgrade kauft
      revenue += b * net(model.upgrade.price);
      const up = { ...rules, ...model.upgrade.rules };
      const su = sheetCost(u, up), sn = sheetCost(u, rules);
      cost += active * (autoCost(u, typeKey, rules) + b * su.cost + (1 - b) * sn.cost);
      refused += (1 - b) * sn.refused; night += b * su.night + (1 - b) * sn.night;
      if (monthly) revenue += active * net(m.price.month);
      continue;
    }
    cost += active * autoCost(u, typeKey, rules);
    const s = sheetCost(u, rules, extra);
    cost += active * s.cost; refused += s.refused; night += s.night;
    if (monthly) revenue += active * net(m.price.month);
  }
  if (m.price.semester) revenue += net(m.price.semester);
  if (m.price.year) revenue += net(m.price.year) / 2; // je Semester die Hälfte
  return { cost: EUR(cost), revenue, margin: revenue - EUR(cost), refused, night };
}

console.log(`Mischung: ${Object.entries(SHARE).map(([k, v]) => `${TYPES[k].label} ${Math.round(v * 100)} %`).join(', ')}${LAZY ? ' | automatische KI nur für genutzte Module' : ''}`);
console.log('Je Abonnent und Semester (6 Monate) in €: Einnahmen netto − KI-Kosten = Rest\n');
for (const [name, model] of Object.entries(MODELS)) {
  let avgRev = 0, avgCost = 0;
  const parts = [];
  for (const k of Object.keys(TYPES)) {
    const r = simulate(model, k);
    avgRev += SHARE[k] * r.revenue; avgCost += SHARE[k] * r.cost;
    parts.push(`${k} ${r.margin >= 0 ? '+' : ''}${r.margin.toFixed(2)}${r.refused ? ` (${r.refused.toFixed(0)} abgelehnt)` : ''}${r.night ? ` (${r.night.toFixed(0)} nachts)` : ''}`);
  }
  console.log(`${name}  [${model.note}]`);
  let hop = '';
  const mm = model.tiers ? model[model.tiers.fleissig] : model;
  if (mm.price.month && HOPPER) {
    const u = TYPES.fleissig.use.exam;
    const hc = EUR(autoCost(u, 'fleissig', mm.rules) + sheetCost(u, mm.rules, model.booster ? model.booster.packs.fleissig * model.booster.perPack : 0).cost);
    const hr = net(mm.price.month) + (model.booster ? model.booster.packs.fleissig * net(model.booster.price) : 0);
    avgRev += HOPPER * hr; avgCost += HOPPER * hc;
    hop = ` (inkl. ${Math.round(HOPPER * 100)} % Klausur-Hopper: je ${(hr - hc).toFixed(2)} €)`;
  }
  console.log(`  Schnitt: ${avgRev.toFixed(2)} − ${avgCost.toFixed(2)} = ${(avgRev - avgCost).toFixed(2)} € je Semester${hop}`);
  console.log(`  je Typ: ${parts.join(' | ')}`);
}
// Wer nur im Klausurmonat ein Monatsabo nimmt
console.log('\nNur im Klausurmonat abonniert (Monatsabo B, fleißig/extrem):');
for (const k of ['fleissig', 'extrem']) {
  const u = TYPES[k].use.exam; const r = MODELS['B Flatrate, Fair Use: 8 sofort, danach nachts, max. 20'].rules;
  const c = EUR(autoCost(u, k, r) + sheetCost(u, r).cost);
  console.log(`  ${k}: Einnahme ${net(4.99).toFixed(2)} €, Kosten ${c.toFixed(2)} €, Rest ${(net(4.99) - c).toFixed(2)} €`);
}

// ---------------------------------------------------------------- grundlegend andere Modelle
// P: App gratis (ohne KI). KI pro Modul und Semester kaufen („Ordo für Mathe I“). Kosten je Modul = Fünftel des Nutzers.
console.log('\nP „Pro Modul“: App gratis, KI je Modul und Semester (Käufer wählen ihre schweren Module)');
for (const price of [4.99, 6.99]) {
  const rules = { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20, lazy: false };
  const buys = { kaum: 1, maessig: 2, fleissig: 3, extrem: 5 }; // gekaufte Module je Typ (Annahme)
  let avg = 0; const parts = [];
  for (const k of Object.keys(TYPES)) {
    let cost = 0;
    for (const month of MONTHS) { const u = TYPES[k].use[month]; cost += autoCost(u, k, rules) + sheetCost(u, rules).cost; }
    const perModule = EUR(cost) / 5; // Kosten verteilen sich etwa gleich auf 5 Module
    const margin = buys[k] * (net(price) - perModule * (k === 'kaum' ? 1 : 1.3)); // gekaufte Module sind die schweren: +30 % Nutzung
    avg += SHARE[k] * margin; parts.push(`${k} ${buys[k]}× ${margin >= 0 ? '+' : ''}${margin.toFixed(2)}`);
  }
  console.log(`  ${price.toFixed(2)} € je Modul: Schnitt ${avg.toFixed(2)} € je Käufer und Semester | ${parts.join(' | ')}`);
}
// G: Lerngruppen-Abo. Gruppe aus n Leuten mit denselben Kursen; Auswertungen und Einseiter je Datei/Woche nur einmal
// erzeugt und in der Gruppe geteilt (rechtlich prüfen!), Lernzettel/Spickzettel weiter je Person.
console.log('\nG Lerngruppe (Ergebnisse je Datei einmal, in der Gruppe geteilt; Fair Use wie B):');
for (const [n, price] of [[3, 59.99], [4, 69.99]]) {
  const rules = { fileCap: 80, weekModules: 5, nowPerMonth: 8, allPerMonth: 20 };
  const members = ['fleissig', 'maessig', 'maessig', 'kaum'].slice(0, n);
  let auto = 0, sheets = 0;
  for (const month of MONTHS) {
    auto += Math.max(...members.map((k) => autoCost(TYPES[k].use[month], k, rules)));
    for (const k of members) sheets += sheetCost(TYPES[k].use[month], rules).cost;
  }
  const cost = EUR(auto + sheets), rev = net(price);
  console.log(`  ${n} Personen, ${price.toFixed(2)} € je Semester (${(price / n).toFixed(2)} € pro Kopf): Einnahme ${rev.toFixed(2)} €, Kosten ${cost.toFixed(2)} €, Rest ${(rev - cost).toFixed(2)} € (${((rev - cost) / n).toFixed(2)} € pro Kopf)`);
}

// ---------------------------------------------------------------- Zwei Abos (Basis / Plus), Monat für Monat mit Wechseln
// Basis: Karteikarten, Zusammenfassungen, Übungsblatt-Hilfen (nur Batch, smarte Automatik). Keine Einseiter/Blätter.
// Plus: alles aus Basis + Wochen-Einseiter + Lernzettel/Spickzettel (8 sofort, dann nachts, max. 20; Klausurmodus 16/30) + „Jetzt“.
// Wahl je Typ und Monatsart: Anteile {basis, plus} (Rest = kein Abo in diesem Monat). Apple: Upgrade sofort, Downgrade zur Verlängerung.
const CHOICE = {
  kaum: { lecture: { basis: 1 }, exam: { basis: 1 }, break: { basis: 0.5 } },
  maessig: { lecture: { basis: 0.85, plus: 0.15 }, exam: { basis: 0.5, plus: 0.5 }, break: { basis: 0.6 } },
  fleissig: { lecture: { basis: 0.4, plus: 0.6 }, exam: { plus: 1 }, break: { basis: 0.5 } },
  extrem: { lecture: { plus: 1 }, exam: { plus: 1 }, break: { basis: 0.3, plus: 0.2 } },
};
const BASIS_RULES = { fileCap: 80, weekModules: 0, nowPerMonth: 0, allPerMonth: 0, lazy: true };
const PLUS_RULES = { fileCap: 100, weekModules: 6, nowPerMonth: 8, allPerMonth: 20, lazy: true, weekOnlyIfOpened: true, exam: { nowPerMonth: 16, allPerMonth: 30 } };
function twoTier(pBasis, pPlus) {
  let avgRev = 0, avgCost = 0;
  const per = {};
  for (const k of Object.keys(TYPES)) {
    let rev = 0, cost = 0;
    for (const month of MONTHS) {
      const u = TYPES[k].use[month], c = CHOICE[k][month];
      if (c.basis) { rev += c.basis * net(pBasis); cost += c.basis * autoCost(u, k, BASIS_RULES); }
      if (c.plus) {
        const r = month === 'exam' ? { ...PLUS_RULES, ...PLUS_RULES.exam } : PLUS_RULES;
        rev += c.plus * net(pPlus); cost += c.plus * (autoCost(u, k, r) + sheetCost(u, r).cost);
      }
    }
    per[k] = rev - EUR(cost); avgRev += SHARE[k] * rev; avgCost += SHARE[k] * EUR(cost);
  }
  // schlimmster Monat: extremer Nutzer im Klausurmonat mit Plus
  const ue = TYPES.extrem.use.exam, re = { ...PLUS_RULES, ...PLUS_RULES.exam };
  const worst = net(pPlus) - EUR(autoCost(ue, 'extrem', re) + sheetCost(ue, re).cost);
  const ul = TYPES.extrem.use.lecture;
  const worstLecture = net(pPlus) - EUR(autoCost(ul, 'extrem', PLUS_RULES) + sheetCost(ul, PLUS_RULES).cost);
  // Basis im teuersten Fall (extrem, alles automatisch, ohne smarte Automatik)
  const basisWorst = net(pBasis) - EUR(autoCost(ul, 'extrem', { ...BASIS_RULES, lazy: false }));
  return { avg: avgRev - avgCost, avgRev, avgCost, per, worst, worstLecture, basisWorst };
}
console.log('\nZwei Abos (Basis / Plus), Rest je Abonnent und Semester; Wechsel nach CHOICE:');
for (const [b, p] of [[2.99, 6.99], [2.99, 7.99], [2.99, 8.99], [3.99, 7.99], [3.49, 7.49]]) {
  const r = twoTier(b, p);
  console.log(`  Basis ${b.toFixed(2)} € / Plus ${p.toFixed(2)} €: Schnitt ${r.avgRev.toFixed(2)} − ${r.avgCost.toFixed(2)} = ${r.avg.toFixed(2)} € | ${Object.entries(r.per).map(([k, v]) => `${k} ${v >= 0 ? '+' : ''}${v.toFixed(2)}`).join(' | ')} | schlimmster Monat Plus ${r.worst.toFixed(2)} € (Vorlesung ${r.worstLecture.toFixed(2)} €), Basis schlimmstens ${r.basisWorst.toFixed(2)} €`);
}

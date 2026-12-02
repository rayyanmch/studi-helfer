#!/usr/bin/env node
// Was je Abo bei uns hängen bleibt: Apple (iPad, Mac App Store), Paddle (Website, Händler), Stripe (Website, wir verkaufen selbst),
// jeweils mit normaler Umsatzsteuer und mit Kleinunternehmerregelung (§ 19 UStG). Keine Steuerberatung, nur Faustrechnung.
//   node eval/study-models/bezahlwege.mjs
// Annahmen (Stand 02.12.2026, vor dem Start prüfen):
//   - Kunde in Deutschland, 19 % USt, monatliche Zahlung.
//   - Apple: 15 % (Small Business Program) vom Nettopreis, Apple führt die USt ab (Händler).
//   - Paddle: 5 % + 0,50 $ vom Bruttopreis, Paddle führt die USt ab (Händler).
//   - Stripe: Karte im EWR 1,5 % + 0,25 €, Abo-Verwaltung (Stripe Billing) ~0,7 % (nicht offiziell bestätigt); wir führen die USt ab.
//   - Kleinunternehmer: keine USt auf unsere eigenen Verkäufe (nur Stripe-Weg betroffen, Apple und Paddle verkaufen selbst),
//     aber 19 % auf ausländische Leistungen (Anthropic, OpenAI, Supabase, § 13b) und auf inländische Rechnungen ohne Vorsteuerabzug.
//   - KI je Monat (docs/ki-kosten.md): Plus fleißig 1,65 €, Plus Durchschnitt 1,18 €, Basis typisch 0,83 €.
const USD = 1 / 1.0894; // 1 $ in €
const VAT = 0.19;
const ways = {
  apple: (p) => ({ fee: (p / (1 + VAT)) * 0.15, vat: p - p / (1 + VAT) }),
  paddle: (p) => ({ fee: p * 0.05 + 0.5 * USD, vat: p - p / (1 + VAT) }),
  stripe: (p) => ({ fee: p * (0.015 + 0.007) + 0.25, vat: p - p / (1 + VAT) }),
  stripeKlein: (p) => ({ fee: p * (0.015 + 0.007) + 0.25, vat: 0 }),
};
const names = { apple: 'Apple (iPad / Mac App Store)', paddle: 'Paddle (Website)', stripe: 'Stripe (Website), normale USt', stripeKlein: 'Stripe (Website), Kleinunternehmer' };
const e = (x) => `${x.toFixed(2).replace('.', ',')} €`;
const net = (way, price) => { const { fee, vat } = ways[way](price); return { fee, vat, net: price - fee - vat }; };

console.log('## Je Abo und Monat: Preis → Gebühr, Steuer → bleibt vor KI');
for (const [label, price] of [['Plus', 8.99], ['Basis', 2.99]]) {
  console.log(`\n${label} ${e(price)}`);
  for (const w of Object.keys(ways)) { const r = net(w, price); console.log(`  ${names[w].padEnd(40)} Gebühr ${e(r.fee)}, USt ${e(r.vat)} → ${e(r.net)}`); }
}

const AI = { 'Plus fleißig': [8.99, 1.65], 'Plus Durchschnitt': [8.99, 1.18], 'Basis typisch': [2.99, 0.83] };
console.log('\n## Bleibt nach KI (Kleinunternehmer: KI 19 % teurer, gilt für die ganze GbR, also auch für Apple- und Paddle-Kunden)');
console.log('| | Apple | Paddle | Stripe |\n|---|---|---|---|');
for (const klein of [false, true]) {
  for (const [who, [price, ai]] of Object.entries(AI)) {
    const k = klein ? 1 + VAT : 1;
    const cell = (w) => e(net(w, price).net - ai * k);
    console.log(`| ${who}, ${klein ? 'Kleinunternehmer' : 'normale USt'} | ${cell('apple')} | ${cell('paddle')} | ${cell(klein ? 'stripeKlein' : 'stripe')} |`);
  }
}

// Ganze GbR: Mischung wie in pricing.mjs (je Abonnent und Monat 3,16 € netto über Apple → ~24 % Plus, 76 % Basis; KI 0,65 €).
// iPad-Käufer zahlen immer über Apple; Anteil Mac-Käufer variabel.
const plusShare = (18.95 / 6 - 2.14) / (6.42 - 2.14), aiAvg = 3.89 / 6;
const fixed = [35 + 40, 95 + 125]; // Fixkosten + Steuerberatung, € im Monat (docs/ki-kosten.md Abschnitt 8)
console.log(`\n## Ganze GbR, ${Math.round(plusShare * 100)} % Plus / ${Math.round((1 - plusShare) * 100)} % Basis, KI im Schnitt ${e(aiAvg)}, je 100 Abonnenten und Monat`);
for (const mac of [0.5, 0.8]) {
  for (const [label, macWay, klein] of [['Mac über Paddle, normale USt', 'paddle', false], ['Mac über Stripe, normale USt', 'stripe', false], ['Mac über Paddle, Kleinunternehmer', 'paddle', true], ['Mac über Stripe, Kleinunternehmer', 'stripeKlein', true]]) {
    const rev = (w) => plusShare * net(w, 8.99).net + (1 - plusShare) * net(w, 2.99).net;
    const k = klein ? 1 + VAT : 1;
    const perSub = mac * rev(macWay) + (1 - mac) * rev('apple') - aiAvg * k;
    const fix = fixed.map((f) => f * k);
    console.log(`  ${Math.round(mac * 100)} % kaufen auf dem Mac, ${label.padEnd(34)} → ${e(perSub)} je Abonnent, 100 Abonnenten: ${Math.round(100 * perSub - fix[1])}–${Math.round(100 * perSub - fix[0])} € nach Fixkosten`);
  }
}
// Kleinunternehmer-Grenze: 25 000 € Umsatz im Vorjahr (laufendes Jahr höchstens 100 000 €). Umsatz ≈ Bruttopreis bei Stripe,
// Auszahlung bei Apple/Paddle (vereinfachend: Durchschnittspreis der Mischung).
const avgPrice = plusShare * 8.99 + (1 - plusShare) * 2.99;
console.log(`\n## Kleinunternehmer-Grenze 25 000 €/Jahr ≈ ${Math.round(25000 / 12 / avgPrice)} Abonnenten im Jahresschnitt (Mischung, Ø ${e(avgPrice)}), nur Plus ≈ ${Math.round(25000 / 12 / 8.99)}`);

// PayPal über Stripe (docs.stripe.com/payments/paypal, stripe.com/de/pricing/local-payment-methods, 02.12.2026):
// Stripe 0,2 % + 0,10 € zusätzlich zur PayPal-Gebühr; PayPal Händler 2,99 % + 0,39 € oder Kleinbetrag-Tarif 4,99 % + 0,09 € (auf Antrag);
// Abo-Verwaltung wie bei Karte ~0,7 %. Geht auch für Abos (wiederkehrende PayPal-Zahlungen im Dashboard aktivieren, PayPal prüft bis 5 Werktage).
console.log('\n## PayPal über Stripe: Gebühr je Zahlung und was vor KI bleibt (Kleinunternehmer / normale USt)');
for (const [tarif, pct, fix] of [['PayPal Standard', 0.0299, 0.39], ['PayPal Kleinbetrag', 0.0499, 0.09]]) {
  for (const price of [8.99, 2.99]) {
    const fee = price * (pct + 0.002 + 0.007) + fix + 0.10;
    const card = price * 0.022 + 0.25;
    console.log(`  ${tarif.padEnd(19)} ${e(price)}: Gebühr ${e(fee)} (Karte ${e(card)}) → bleibt ${e(price - fee)} als Kleinunternehmer, ${e(price / (1 + VAT) - fee)} mit USt`);
  }
}

# KI in Ordo – alles Wichtige auf einen Blick

Stand 2026-12-02. Details und Belege: `docs/ki-konzept.md` (Technik, Modelle, Tests) und `docs/abo-modelle.md` (Abos, Credits, Messplan). Beträge in ct$ = US-Cent (so rechnet Anthropic), Monatswerte in €. Noch nichts davon ist gebaut außer der Grenze für Lernzettel.

## 1. Was die KI macht

**Automatisch (keine Credits):**
- Jede neue Vorlesungsdatei, Selbstlerneinheit, jeder Begleittext → Zusammenfassung, Kernpunkte, Begriffe, Formeln, Karteikarten.
- Jedes neue Übungsblatt → Lernhilfe (je Aufgabe Thema, Methode, Hinweis ohne Lösung, wo nachlesen).
- Jede Woche je Modul ein Einseiter (nur Plus).

**Auf Klick (kostet Credits, nur Plus):** Lernzettel (1 Woche bis ganzes Semester), Klausur-Spickzettel, zusätzlicher Einseiter, „Jetzt auswerten“.

## 2. Wie es abläuft

1. Ordo holt neue Dateien aus ILIAS und liest den Text **auf dem Gerät** (Passwort und Dateien verlassen es nie, nur Text).
2. Die App legt beim Ordo-Server (Supabase) einen **Auftrag** an.
3. Der Server wählt nach festen Regeln das Modell und schickt den Auftrag
   - **im Batch** (halber Preis, meist < 1 h fertig, spätestens 24 h), wenn niemand wartet,
   - **sofort**, wenn der Studi wartet.
4. Ergebnis kommt ins Konto und per Abgleich auf Mac und iPad.

Aufträge statt direkter Anfragen, weil Supabase Anfragen nach 150 s (bezahlt: 400 s) abbricht und Haiku auf höchstem Aufwand 4–8 min braucht.

## 3. Welches Modell macht was (alles in Blindtests gemessen)

| Aufgabe | Modell | Kosten je Stück | Warum |
|---|---|---|---|
| Vorlesung u. a. auswerten | **Haiku 5.5 „max“**, Batch | ~1,6 ct$ | besser als Sonnet (86 % Siege, ein Viertel der Fehler), 40 % billiger |
| Übungsblatt-Hilfe | **Haiku 5.5 „xhigh“**, Batch | ~0,8 ct$ | gleichwertig (75 % Siege, weniger Fehler) |
| Wochen-Einseiter (nachts) | **Haiku 5.5 „xhigh“**, Batch | ~1,5 ct$ | gleichwertig (26:13), ein Drittel von Sonnet |
| „Jetzt auswerten“ | Sonnet 5.5 sofort (25 s) | ~5,6 ct$ | schnell; billiger: „Vorziehen“ mit Haiku (4–8 min, ~3,3 ct$) |
| Lernzettel sofort | **Sonnet 5.5**, voller Text | 1 Woche ~17 · 3–5 Wochen ~45 · Semester ~76 ct$ | einzige Wahl mit genug Tiefe |
| Lernzettel bis morgen früh | 1 Woche: Haiku „xhigh“; größer: Sonnet im Batch | ~2 ct$ bzw. halber Sonnet-Preis | Haiku über 100 000 Token fünffach teuer |
| Spickzettel sofort | **OpenAI gpt-6.1-terra**, Denken „xhigh“ (entschieden 02.12.) | ~9,6 ct$ (~2 min) | gleichwertig zu Sonnet (6:4, weniger Fehler), ein Viertel der Kosten |
| Spickzettel bis morgen früh | Haiku „xhigh“ (kleinere Kurse), sonst terra-Batch | ~3,5 ct$ bzw. ~4,8 ct$ | Haiku 10:0 gegen Sonnet |
| Einseiter extra sofort | terra | ~2,4 ct$ | gleichwertig (20:19), viel weniger Fehler |

**Verworfen (getestet):** Mistral (Medium und Large 4), OpenAI für Datei-Auswertungen (zu dünn), Blätter aus den gespeicherten Auswertungen (deutlich schlechter), weniger Aufwand bei Sonnet (spart nichts), Haiku auf kleinen Stufen für Vorlesungen, Denkbudget für Haiku (spart ~⅔, aber Vorlesungen gewinnen nur noch 35–40 % statt 80 %; Reserve-Hebel, falls Kosten steigen).

**Bewertungsregel:** Ein Kandidat ist gleichwertig, wenn er mindestens die Hälfte der entschiedenen Urteile gegen Sonnet gewinnt und höchstens ~15 % mehr Fehler macht. Richter: Opus 5.5, blind, in beiden Reihenfolgen, echte Dateien aus 5 Modulen.

## 4. Die Abos

| | **Basis 2,99 €/Monat** | **Plus 8,99 €/Monat** |
|---|---|---|
| Karteikarten, Zusammenfassungen, Glossar, Übungsblatt-Hilfen | ✓ automatisch, bis 80 Dateien/Monat | ✓ bis 100 |
| Wochen-Einseiter | – | ✓ bis 6 Module (solange gelesen) |
| Credits für Lernzettel, Spickzettel, „Jetzt“ | – (optional 5/Woche) | **40 pro Woche**, Reserve bis 80; Klausurmodus **60 pro Woche** |
| Netto für uns (nach 19 % USt und 15 % Apple) | 2,14 € | 6,42 € |

Dazu: Credit-Paket 50 für 1,99 €; gekaufte Credits verfallen nie. Was ohne Abo kostenlos ist (ILIAS-Abruf, Fristen, Kalender, Mail, Mensa …), klären wir noch.

**Credits:** 1 Credit = höchstens 2 ct$ Kosten. Preis steht immer **vorher** an der Aktion; „bis morgen früh“ daneben ist viel billiger; Fehlschläge kosten nichts.

| Aktion | Credits sofort / bis morgen früh |
|---|---|
| Lernzettel 1 Woche | 9 / 1 |
| Lernzettel 3–5 Wochen | ~23 / ~12 |
| Lernzettel ganzes Semester | ~38 / ~19 |
| Klausur-Spickzettel | **5** / 2 (großer Kurs 3) |
| Einseiter extra | 2 / 1 |
| „Jetzt auswerten“ / „Vorziehen“ | 3 / 2 |

40 Credits/Woche ≈ 8 Spickzettel oder 4 Wochen-Lernzettel sofort oder 20 Spickzettel „bis morgen früh“. Ein fleißiger Studi braucht ~7/Woche, im Klausurmonat ~18.

## 5. Was es kostet und was bleibt (je Plus-Nutzer und Monat)

Ausführlich mit allen Profilen, Semester, Fixkosten und Hochrechnung: **`docs/ki-kosten.md`**.

| | KI | bleibt (von 6,42 €) |
|---|---|---|
| Durchschnitt (1 Lernzettel + 1 Spickzettel sofort) | ~1,18 € | ~5,24 € |
| fleißig (2 + 2 sofort, 1× „Jetzt“, alle 5 Einseiter) | ~1,65 € | ~4,77 € |
| fleißig im Klausurmonat (kaum neue Dateien, 4 Lernzettel, 5 Spickzettel) | ~1,61 € | ~4,81 € |
| sehr fleißig (6 Module, viel auf Klick) | ~2,55–2,63 € | ~3,80–3,87 € |
| Maximum Vorlesungsmonat (alle Credits, 100 Dateien, 6 Module) | ~5,01 € | ~1,41 € |
| Maximum Klausurmonat in der Vorlesungszeit (theoretisch) | ~6,97 € | ~−0,55 € (mit Klausurmodus 50/Woche: +0,06 €) |

Basis: typisch ~0,83 € KI (bleibt ~1,31 €), höchstens ~1,19 € (bleibt ~0,95 €). Über alle Abonnenten bleiben im Schnitt **~2,50 € je Abonnent und Monat** (~15 € je Semester), ein fleißiger Studi bringt ~26 € je Semester. Fixkosten ~35–95 € im Monat (plus Steuerberatung), gedeckt ab ~15–40 Abonnenten.

**Woher die Kosten kommen:** Teuer ist das **Schreiben** (Ausgabe kostet 5× so viel wie Eingabe), vor allem das „Nachdenken“ der Modelle. Deshalb sparen Batch (−50 %) und das richtige Modell je Aufgabe viel, kürzere Eingaben dagegen wenig.

## 6. Deckel und Sparregeln

- Automatisch höchstens 80 (Basis) bzw. 100 (Plus) Dateien im Monat; darüber auf Tippen, höchstens 50 mehr.
- Automatisch nur Lernstoff (keine Orga, Literaturlisten, Lösungen, Mitschriften ohne Text).
- **Ältere Wochen erst beim ersten Öffnen**, Module ohne Nutzung pausieren (smarte Automatik).
- Credits deckeln alles auf Klick. Jeder Monat bleibt im Plus, außer ein theoretischer Extremmonat (Klausurmodus noch in der Vorlesungszeit, alles ausgereizt: −0,55 €); mit Klausurmodus 50 statt 60 pro Woche auch der.

## 7. Datenschutz (kurz, keine Rechtsberatung)

- Nur der Text der Datei geht raus, nie Passwort, Datei oder Mails.
- Anthropic: kein Training mit Kundendaten, Löschung nach spätestens 30 Tagen, Auftragsverarbeitungsvertrag mit EU-Standardvertragsklauseln, Verarbeitung „global“ (nicht nur EU) → Datenschutzerklärung.
- OpenAI (terra, nur für Spickzettel/Einseiter „sofort“) ist zweiter Auftragsverarbeiter: eigener Auftragsverarbeitungsvertrag, in die Datenschutzerklärung; API-Daten werden nicht zum Training genutzt; EU-Verarbeitung nur über den OpenAI-Vertrieb (+10 %).

## 8. Messen und nachsteuern (ab der Beta)

Je KI-Auftrag eine Zeile (Art, Modell, Token, Kosten, Credits, Dauer – kein Inhalt) und je Konto ein Credit-Konto. Jeden Montag im Dashboard: verbrauchte Credits je Woche (Median, oberste 10 %), Anteil, der vor Sonntag bei 0 ist, Kosten je Credit und Aktion, Rest je Plus-Nutzer, Anteil „sofort“ vs. „bis morgen früh“, Paketkäufe, Daumen runter. Danach Budget und Preise nachstellen, Änderungen vorher ankündigen.

## 9. Offen

1. **OpenAI einbinden:** Auftragsverarbeitungsvertrag abschließen, Datenschutzerklärung ergänzen, eigenen Server-Schlüssel anlegen (der Test-Schlüssel stand im Chat und wird gelöscht).
2. **Was kostenlos ist, was Basis** (später).
3. **Bauen:** Auftrags-Server mit Batch und Credit-Konto, App von Claude Code (nur Demo) auf den Server umstellen, Credits und „bis morgen früh“ in der Oberfläche, Messansichten. Dann 2–4 Wochen Beta.

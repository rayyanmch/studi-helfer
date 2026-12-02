# KI-Kosten und was übrig bleibt (ausführlich)

Stand 2026-12-02. Gerechnet mit den Modellen, die wir einsetzen wollen: **Haiku 5.5** für alles Automatische, **Sonnet 5.5** für Lernzettel, **OpenAI gpt-6.1-terra** für Spickzettel „sofort“. Kosten je Aktion sind in unseren Blindtests gemessen, die Nutzerprofile sind Annahmen. Nachrechnen: `node eval/study-models/uebersicht.mjs`. Kurzfassung: `docs/ki-ueberblick.md`, Abos und Credits: `docs/abo-modelle.md`. Keine Steuer- oder Rechtsberatung. Die alte Hochrechnung vom 01.12. (Sonnet für alles) steht in der Git-Historie.

Beträge in ct$ sind US-Cent, so rechnen Anthropic und OpenAI ab. Umgerechnet ist mit 1 € = 1,0894 $.

## Das Wichtigste zuerst

- Ein **Plus-Abo (8,99 €)** bringt uns **6,42 € netto**. Ein fleißiger Studi verbraucht davon **~1,65 € KI** im Monat. Uns bleiben **~4,77 €**.
- Über **alle Abonnenten** (viele nehmen nur Basis) bleiben im Schnitt **~2,50 € je Abonnent und Monat**, also ~15 € je Semester. Das ist der Betrag vor Fixkosten und Steuern.
- **Teuer sind nur die Blätter auf Klick** (Lernzettel, Spickzettel). Das Automatische kostet einen fleißigen Studi ~1,10 € im Monat, obwohl es ~90 Auswertungen und Einseiter sind.
- **Die Credits sind der Deckel.** Wer im Vorlesungsmonat alles ausreizt, kostet höchstens ~5,01 €. Es bleiben also immer noch +1,41 €. Nur ein theoretischer Extremmonat liegt knapp im Minus (−0,55 €): Klausurmodus noch in der Vorlesungszeit, und jede Grenze ist voll ausgereizt. Mit **Klausurmodus 50 statt 60 Credits pro Woche** liegt auch dieser Monat bei ±0.
- **Fixkosten** sind klein: ~35–95 € im Monat (Apple, Supabase, Domain, eventuell Wetter und Karte), dazu die Steuerberatung. Gedeckt ist das ab ~15–40 Abonnenten.

## 1. Wohin das Geld eines Abos geht

| | Plus 8,99 € (fleißiger Studi) | Basis 2,99 € (typisch) |
|---|---|---|
| Umsatzsteuer (19 %) | 1,44 € | 0,48 € |
| Apple (15 %, Small Business Program) | 1,13 € | 0,38 € |
| KI | 1,65 € | 0,83 € |
| **bleibt uns** | **4,77 €** | **1,31 €** |

Die Umsatzsteuer führt Apple ab. Die Kleinunternehmerregelung ändert daran bei App-Store-Verkäufen nichts.

**Mac-Verkauf über die eigene Website** (Paddle oder Stripe statt Apple): siehe Abschnitt 12.

## 2. Was jede Aktion kostet

| Aktion | Modell | Kosten | Credits |
|---|---|---|---|
| Vorlesung, Selbstlerneinheit, Begleittext auswerten | Haiku 5.5 „max“, Batch | 1,6 ct$ | frei |
| Übungsblatt-Hilfe | Haiku 5.5 „xhigh“, Batch | 0,8 ct$ | frei |
| Wochen-Einseiter | Haiku 5.5 „xhigh“, Batch | 1,5 ct$ | frei |
| Lernzettel 1 Woche, sofort | Sonnet 5.5 | 17 ct$ | 9 |
| Lernzettel 1 Woche, bis morgen früh | Haiku 5.5 „xhigh“, Batch | 1,9 ct$ | 1 |
| Lernzettel 3–5 Wochen, sofort / bis morgen früh | Sonnet 5.5 / Sonnet-Batch | 45 / 22,5 ct$ | 23 / 12 |
| Lernzettel ganzes Semester, sofort / bis morgen früh | Sonnet 5.5 / Sonnet-Batch | 76 / 38 ct$ | 38 / 19 |
| Klausur-Spickzettel, sofort | terra „xhigh“ | 9,6 ct$ | 5 |
| Spickzettel bis morgen früh (normaler / großer Kurs) | Haiku-Batch / terra-Batch | 3,5 / 4,8 ct$ | 2 / 3 |
| Einseiter extra, sofort / bis morgen früh | terra / Haiku-Batch | 2,4 / 1,5 ct$ | 2 / 1 |
| „Jetzt auswerten“ (fertig in 25 s) | Sonnet 5.5 | 5,6 ct$ | 3 |
| „Vorziehen“ (fertig in 4–8 min) | Haiku 5.5 „max“ einzeln | 3,3 ct$ | 2 |

Die Credits sind so gewählt, dass ein Credit uns höchstens 2 ct$ kostet. Im Schnitt sind es 1,6–1,9 ct$.

**Warum es so billig ist:** Teuer ist bei allen Modellen das Schreiben, vor allem das „Nachdenken“. Ausgabe kostet fünfmal so viel wie Eingabe. Batch halbiert den Preis, und Haiku kostet ein Zwanzigstel von Sonnet. Deshalb läuft alles, worauf niemand wartet, mit Haiku im Batch. Das richtige Modell je Aufgabe spart viel, kürzere Eingaben sparen dagegen wenig.

## 3. Der fleißige Studi im Detail

**Annahmen:** 1. oder 3. Semester, 5 Module (30 ECTS). Die Dateimengen stammen aus Rayyans echtem Semester: jede Woche ~10 neue Folien oder Texte und ~5 Übungsblätter. Liest jede Woche alle 5 Einseiter. Macht im Monat 2 Lernzettel und 2 Spickzettel sofort und nutzt einmal „Jetzt auswerten“. (Gegenüber den 1,60 € von vorhin ist nur dieses eine „Jetzt“ dazugekommen.)

**Vorlesungsmonat** (Oktober bis Januar):

| Anzahl | Was | Modell | Kosten | Credits |
|---|---|---|---|---|
| 45 | Folien, Skripte, Texte auswerten (Karten, Zusammenfassung, Begriffe) | Haiku-Batch | 0,67 € | – |
| 21 | Übungsblatt-Hilfen | Haiku-Batch | 0,16 € | – |
| 22 | Wochen-Einseiter (5 Module × 4,3 Wochen) | Haiku-Batch | 0,29 € | – |
| 2 | Lernzettel sofort (je 1 Woche) | Sonnet | 0,31 € | 18 |
| 2 | Klausur-Spickzettel sofort | terra | 0,18 € | 10 |
| 1 | „Jetzt auswerten“ | Sonnet | 0,05 € | 3 |
| | **Summe** | | **1,65 €** | **31 (≈ 7 pro Woche)** |

Von 40 Credits pro Woche braucht dieser Studi also nur ~7. Platz ist reichlich da.

**Klausurmonat** (Februar): Die Vorlesungen enden in der ersten Woche, es kommt also kaum noch etwas Neues. Dafür entstehen mehr und größere Blätter.

| Anzahl | Was | Modell | Kosten | Credits |
|---|---|---|---|---|
| 10 + 5 | letzte Vorlesungsdateien und Blätter | Haiku-Batch | 0,19 € | – |
| 5 | Einseiter der letzten Woche | Haiku-Batch | 0,07 € | – |
| 3 | Lernzettel sofort (je 1 Woche) | Sonnet | 0,47 € | 27 |
| 1 | großer Lernzettel über 3–5 Wochen, sofort | Sonnet | 0,41 € | 23 |
| 2 | Lernzettel bis morgen früh | Haiku-Batch | 0,03 € | 2 |
| 5 | Klausur-Spickzettel sofort | terra | 0,44 € | 25 |
| | **Summe** | | **1,61 €** | **77 (≈ 18 pro Woche)** |

Der Klausurmonat ist kaum teurer als ein normaler Monat. Das Automatische fällt fast weg, dafür kommen die Blätter dazu. Die frühere Rechnung (2,18 €) hatte vorsichtig den vollen Dateistrom auch im Februar angesetzt.

**Ein ganzes Semester** (Oktober bis Februar Plus, im März Basis für die Zweittermine):

| | Einnahmen netto | KI | bleibt |
|---|---|---|---|
| Okt.–Jan. (4 × Plus) | 25,68 € | 6,61 € | 19,07 € |
| Feb. (Plus) | 6,42 € | 1,61 € | 4,81 € |
| März (Basis, kaum Neues) | 2,14 € | 0,01 € | 2,13 € |
| **Semester** | **34,24 €** | **8,23 €** | **26,01 €** (≈ 4,34 € im Monat) |

Behält der Studi auch im März Plus und macht einen Lernzettel für den Zweittermin, bleiben 30,14 €.

## 4. Alle Profile im Vergleich (Plus, je Monat)

| Profil | Was im Monat passiert (Vorlesungsmonat) | KI Vorlesungsmonat | KI Klausurmonat | Credits/Woche | bleibt |
|---|---|---|---|---|---|
| Gelegenheitsnutzer | öffnet 3 von 5 Modulen, liest 2 Einseiter, 1 Lernzettel über Nacht (Klausur: 1 Lernzettel + 2 Spickzettel sofort) | 0,63 € | 0,47 € | 0–4 | 5,79–5,95 € |
| Durchschnitt | 5 Module, liest 2 Einseiter, 1 Lernzettel + 1 Spickzettel sofort (Klausur: je 2) | 1,18 € | 0,70 € | 3–6 | 5,24–5,72 € |
| **Fleißig** | wie oben in Abschnitt 3 | **1,65 €** | **1,61 €** | 7–18 | **4,77–4,81 €** |
| Sehr fleißig | 6 Module, alle Einseiter, 4 Lernzettel sofort + 2 über Nacht, 3 Spickzettel, 4× „Jetzt“ (Klausur: 6 Lernzettel sofort, 2 davon groß, 4 über Nacht, 10 Spickzettel) | 2,55 € | 2,63 € | 15–30 | 3,80–3,87 € |

Der Gelegenheitsnutzer ist so billig wegen der **smarten Automatik**: Module, die man nicht öffnet, werden nicht ausgewertet, und ungelesene Einseiter pausieren.

## 5. Basis (2,99 €, 2,14 € netto)

- **Typisch** (5 Module, 45 Dateien + 21 Blätter, keine Einseiter, keine Blätter auf Klick): KI 0,83 €, es bleiben **1,31 €**.
- **Höchstens** (Grenze 80 Dateien): KI 1,19 €, es bleiben 0,95 €. Mit den optionalen 5 Credits pro Woche bleiben 0,55 €.
- **Credit-Paket** (50 Credits für 1,99 €): 1,42 € netto, kostet uns höchstens 0,92 €, bleibt also mindestens 0,50 € je Paket. Gekaufte Credits verfallen nie.

## 6. Was kann ein einzelnes Plus-Abo höchstens kosten?

„Alles ausgereizt“ heißt: jede Woche alle Credits verbraucht, die Dateigrenze (100) voll, Einseiter für 6 Module. Jeder Credit ist zum Höchstwert von 2 ct$ gerechnet.

| Fall | Credits im Monat | KI | bleibt |
|---|---|---|---|
| Vorlesungsmonat | 173 | 5,01 € | +1,41 € |
| Klausurmonat nach Vorlesungsende, Klausurmodus voll (60/Woche + Reserve 80) | 280 | 5,51 € | +0,91 € |
| Klausurmonat **noch in der Vorlesungszeit**, alles voll | 280 | 6,97 € | **−0,55 €** |
| derselbe Monat mit Klausurmodus **50/Woche** | 247 | 6,36 € | +0,06 € |

- Den Minus-Fall gibt es nur, wenn jemand im selben Monat die volle Dateigrenze, Einseiter für 6 Module und jedes Credit verbraucht. Das ist unwahrscheinlich, aber möglich: Bei Klausuren Mitte Februar beginnt der Klausurmodus schon Mitte Januar.
- Auch dieser Extremnutzer bleibt **über das Semester im Plus**, mit ~+6 €. Das sind drei volle Vorlesungsmonate à +1,41 €, Januar −0,55 €, Februar +0,91 € und März +1,41 €.
- **Empfehlung:** Klausurmodus mit 50 statt 60 Credits pro Woche. Dann liegt kein einziger Monat unter null. Für den fleißigen Studi (18 pro Woche im Klausurmonat) ändert das nichts.

## 7. Einmalige Kosten je neuem Nutzer

- **Einstieg mitten im Semester** (zum Beispiel in Woche 7): Es liegen schon ~70 Vorlesungsdateien und ~35 Blätter da. Ausgewertet werden zuerst nur die aktuelle und die letzte Woche, ältere erst beim ersten Öffnen. Öffnet jemand nach und nach alles, kostet das einmalig **~1,32 €**, verteilt über die Zeit.
- **Testwoche Plus** (falls wir eine anbieten): Das Automatische kostet ~0,44 €. Mit **15 Test-Credits** sind es höchstens ~0,71 € je Tester, mit vollen 40 Credits ~1,17 €. Wird jeder Dritte zum Abonnenten, kostet ein neuer Abonnent ~2 € an Testkosten. Das holt der erste Monat wieder rein.

## 8. Fixkosten (unabhängig von der Nutzerzahl)

| Posten | im Monat | Anmerkung |
|---|---|---|
| Apple Developer Program | 8,25 € (99 € im Jahr) | Pflicht für App Store, Signierung und Notarisierung (auch Mac) |
| Supabase Pro | ~23 € (25 $) | Konto, Abgleich, KI-Aufträge. Ein kleiner Server ist enthalten. Gemessen: ~0,5 MB Datenbank + 3 MB PDFs je Nutzer und Semester, Speicher und Traffic sind also lange egal. Ab einigen tausend Nutzern braucht es einen größeren Server (+15–60 $). |
| Domain + Mail-Postfach | ~2–6 € | |
| Anmelde-Mails (Resend) | 0 € bis 3 000 Mails/Monat (höchstens 100/Tag), danach ~18 € (20 $) | Ein Code kommt nur bei der Anmeldung eines neuen Geräts |
| Wetter | 0 € oder ~27 € (29 $) | Open-Meteo ist nur nicht-kommerziell kostenlos. Daten des Deutschen Wetterdienstes sind nach unserem Kenntnisstand auch kommerziell frei, das prüfen wir. Das Köln-Wetter einmal am Server holen statt auf jedem Gerät. |
| Karte (Places) | 0 € oder ~25–30 € | OpenStreetMap-Kacheln sind nur für leichte Nutzung erlaubt. Entweder einen Köln-Ausschnitt selbst bereitstellen oder einen Kachel-Dienst bezahlen. |
| Abo-Verwaltung (RevenueCat, falls genutzt) | 0 € bis 2 500 $ Umsatz im Monat, danach 1 % vom ganzen Umsatz | Das gilt ab ~520 Abonnenten (≈ 0,04 € je Abonnent). Alternative: selbst über Apples Server-Nachrichten. |
| Website | 0 € | statisch |
| **Summe** | **~35–95 €** | |
| Steuerberatung | grob 40–125 € (500–1 500 € im Jahr, Schätzung) | ab dem Start sinnvoll |

**Einmalig:** Marke „Ordo“ beim DPMA 290 € (bis 3 Klassen), Gewerbeanmeldung (kleine Gebühr), Erstberatung im IT-Recht (einige hundert €), eventuell UG-Gründung (einige hundert €). Siehe `docs/launch-formalitaeten.md`.

**Geld vorstrecken:** KI bezahlen wir vorab als Guthaben bei Anthropic und OpenAI. Apple zahlt erst ~1–1,5 Monate nach Monatsende aus. Zum Start müssen wir also etwa zwei Monate KI vorstrecken: bei 1 000 Abonnenten ~1 300 €, bei 100 ~130 €.

## 9. Hochrechnung nach Nutzerzahl

Grundlage ist die Semester-Simulation (`pricing.mjs`, zwei Abos mit terra). Angenommen sind 25 % kaum aktiv, 45 % mäßig, 22 % fleißig und 8 % sehr fleißig. Wer nicht viel macht, nimmt Basis, und in der Klausurzeit wechseln viele zu Plus. Je Abonnent und Monat: **3,16 € netto, 0,65 € KI, 2,51 € bleiben.**

| Abonnenten | Einnahmen netto | KI | Fixkosten | bleibt vor Steuern |
|---|---|---|---|---|
| 50 | 158 € | 32 € | 35–95 € | 30–90 € |
| 100 | 316 € | 65 € | 35–95 € | 156–216 € |
| 500 | 1 579 € | 324 € | 45–110 € | 1 145–1 210 € |
| 1 000 | 3 158 € | 648 € | 94–164 € (inkl. RevenueCat 44 €) | 2 346–2 416 € |
| 5 000 | 15 792 € | 3 242 € | 331–481 € | 12 069–12 219 € |
| 10 000 | 31 583 € | 6 483 € | 602–822 € | 24 278–24 498 € |

- **Gewinnschwelle:** 14 Abonnenten bei 35 € Fixkosten, 38 bei 95 €, ~70 mit Steuerberatung.
- „Bleibt vor Steuern“ geht noch an Einkommensteuer, eventuell Gewerbesteuer (bei GbR und Einzelperson erst ab 24 500 € Gewinn im Jahr) und wird zwischen Mika und Rayyan geteilt. Gewinn zählt bei Krankenkasse und BAföG als Einkommen.
- Selbst bei 10 000 Abonnenten (~530 000 € Umsatz im Jahr) bleiben wir unter der Grenze von 1 Mio. $, ab der Apple 30 % statt 15 % nimmt.

## 10. Was die Zahlen verschieben kann

- **Echtes Nutzungsverhalten:** Die Profile sind Annahmen. Echte Nutzer sind meist weniger aktiv als Rayyan. Wir messen in der Beta über `ai_jobs` und das Credit-Konto (`docs/abo-modelle.md`, „Messen und nachsteuern“).
- **Wechselkurs:** KI zahlen wir in Dollar. Fällt der Euro auf 1 € = 1 $, steigen die KI-Kosten um ~9 %. Beim fleißigen Studi sind das +0,15 € im Monat.
- **Preise der Anbieter:** Die Anbieter können ihre Preise ändern. Google verdoppelt zum Beispiel am 1.1.2027 den Preis von Gemini Flash. Deshalb stellen wir Credits und Grenzen am Server ein, nicht in der App.
- **Haiku über 100 000 Token:** Darüber kostet Haiku das Fünffache. Sehr große Wochen und Spickzettel schicken wir deshalb an terra oder Sonnet im Batch. In den Tests kam das einmal vor: ein Einseiter für 32 statt ~4 ct$.
- **Fehlschläge:** Fehlgeschlagene Aufträge erstatten wir in Credits, bezahlen sie aber trotzdem. Rechne mit ~5–10 % Aufschlag auf die KI-Kosten.
- **Kostenlose Stufe:** Was ohne Abo geht, ist noch offen. Ohne KI kostet ein Gratisnutzer fast nichts. Gibt es dort etwas KI, kostet das extra.

## 11. Noch nicht eingerechnet (würde billiger)

- **Denkbudget für Haiku:** Könnte das Automatische um ~⅓ senken. Der Test braucht einen Anthropic-API-Schlüssel (~1 $).
- **Prompt-Caching:** Anweisungen und Antwortformat wiederholen sich bei jedem Auftrag. Gespeichert kosten sie ein Zehntel. Bei uns machen sie nur einen kleinen Teil der Kosten aus.
- **Ältere Wochen erst beim ersten Öffnen** und **smarte Automatik** wirken stark bei wenig aktiven Nutzern. Sie stecken nur im Gelegenheitsnutzer und in der Simulation.

## 12. Bezahlwege: was bei Apple, Paddle und Stripe bleibt

Rechnung: `node eval/study-models/bezahlwege.mjs`. Faustrechnung, keine Steuerberatung. Kunde in Deutschland, monatliche Zahlung.

**Die drei Wege:**
- **Apple:** Pflicht in der iPad-App, auch im Mac App Store. Apple verkauft selbst, führt die Umsatzsteuer ab und nimmt 15 %.
- **Paddle:** Kasse auf unserer Website für die Mac-App. Paddle verkauft selbst („Merchant of Record“), führt die Umsatzsteuer ab und nimmt 5 % + 0,50 $. PayPal, Karte und Apple Pay sind enthalten.
- **Stripe:** Kasse auf unserer Website. Wir verkaufen selbst und kümmern uns um Umsatzsteuer, Rechnungen, Kündigungsknopf, Widerruf und Rückbuchungen (~20 € je Fall). Stripe nimmt 1,5 % + 0,25 € (Karte im EWR) und ~0,7 % für die Abo-Verwaltung (nicht offiziell bestätigt). Karte, Link, Apple Pay, SEPA und PayPal sind enthalten (PayPal siehe unten).

**PayPal über Stripe (geprüft 02.12.):** Geht für Firmen in Deutschland, auch für Abos, mit Bezahlseite und Kundenseite zum Kündigen. Dafür verbinden wir ein PayPal-Geschäftskonto mit Stripe und schalten im Stripe-Dashboard „wiederkehrende PayPal-Zahlungen“ ein. PayPal prüft das (bis zu 5 Werktage, eventuell mit Fragen zur Firma). Das Geld landet auf Wunsch direkt im Stripe-Guthaben. Kosten: PayPals eigene Gebühr (2,99 % + 0,39 €, oder auf Antrag der Kleinbetrag-Tarif 4,99 % + 0,09 €, der unter ~15 € günstiger ist) plus 0,2 % + 0,10 € für Stripe und ~0,7 % Abo-Verwaltung. Eine PayPal-Zahlung kostet bei Plus also ~0,72–0,84 € statt 0,45 € mit Karte, bei Basis ~0,37–0,61 € statt 0,32 €. Als Kleinunternehmer bleiben bei PayPal vom Plus-Abo ~8,15–8,27 € vor KI, immer noch weit mehr als bei Paddle (6,65 €). Kündigt ein Kunde die Abbuchungserlaubnis direkt bei PayPal, schlagen weitere Zahlungen fehl, bis er eine andere Zahlart wählt. Ob der Kleinbetrag-Tarif auch für Zahlungen über Stripe gilt, steht nicht in Stripes Doku, das fragen wir bei PayPal nach.

**Bleibt je Abo vor KI:**

| | Apple | Paddle | Stripe | Stripe als Kleinunternehmer |
|---|---|---|---|---|
| Plus 8,99 € | 6,42 € | 6,65 € | 7,11 € | 8,54 € |
| Basis 2,99 € | 2,14 € | 1,90 € | 2,20 € | 2,67 € |

Paddle ist bei Basis schlechter als Apple, weil die festen 50 Cent bei 2,99 € schwer wiegen. Stripe ist auf beiden Stufen am günstigsten.

**Kleinunternehmerregelung (§ 19 UStG):** Sie gilt für die ganze GbR, nicht nur für einen Bezahlweg.
- **Nur beim Direktverkauf ein Gewinn:** Bei Stripe berechnen wir dann keine Umsatzsteuer. Bei Apple und Paddle ändert sich nichts, weil dort der Händler verkauft und die Steuer immer draufschlägt.
- **Laufende Kosten werden teurer:** Auf ausländische Leistungen (Anthropic, OpenAI, Supabase) müssen wir 19 % selbst abführen (§ 13b UStG) und bekommen sie nicht zurück. Inländische Rechnungen (z. B. Steuerberatung) zahlen wir ohne Vorsteuerabzug. KI und Fixkosten werden so ~19 % teurer, auch für iPad- und Paddle-Kunden.
- **Umsatzgrenze:** 25 000 € Umsatz im Vorjahr, im laufenden Jahr höchstens 100 000 €. Bei unserer Mischung aus Plus und Basis sind das grob 470 Abonnenten im Jahresschnitt, bei nur Plus ~230.
- **Fazit:** Kleinunternehmer lohnt sich nur zusammen mit Stripe. Mit Paddle oder nur Apple wäre sie ein Verlust.

**Bleibt nach KI:**

| | Apple | Paddle | Stripe |
|---|---|---|---|
| Plus fleißig, normale USt | 4,77 € | 5,00 € | 5,46 € |
| Plus fleißig, Kleinunternehmer | 4,46 € | 4,68 € | 6,58 € |
| Basis typisch, normale USt | 1,31 € | 1,07 € | 1,37 € |
| Basis typisch, Kleinunternehmer | 1,15 € | 0,92 € | 1,69 € |

**Ganze GbR** (Mischung wie in Abschnitt 9: ~24 % Plus, 76 % Basis, KI im Schnitt 0,65 €; iPad-Käufer zahlen immer über Apple). Je Abonnent und Monat, wenn die Hälfte auf dem Mac kauft:
- **nur Apple:** 2,51 €
- **Mac über Paddle:** 2,45 €
- **Mac über Stripe:** 2,61 €
- **Mac über Stripe als Kleinunternehmer:** 2,84 €

Kaufen 80 % auf dem Mac, steigt der letzte Wert auf 3,12 €. Mac über Paddle als Kleinunternehmer wäre mit 2,32 € der schlechteste Weg.

**Was das für uns heißt:**
- **Paddle bringt kaum mehr als Apple,** weil die meisten Abonnenten Basis haben. Paddle lohnt sich nur wegen der einfachen Abwicklung oder bei Semester- und Jahrespreisen, bei denen die 50 Cent nur einmal anfallen. PayPal ist kein Grund mehr für Paddle, das geht auch über Stripe.
- **Stripe bringt je Abonnent ~0,10–0,25 € mehr,** kostet aber Arbeit: Rechnungen, Kündigungsknopf, Widerruf, Rückbuchungen.
- **Kleinunternehmer + Stripe bringt am meisten,** ~0,30–0,60 € je Abonnent gegenüber nur Apple, solange wir unter der Umsatzgrenze bleiben. Davon gehen die ~19 % höheren Fixkosten ab: bei 100 Abonnenten ~0,15–0,40 € je Abonnent, bei 400 nur noch ~0,04–0,10 €. Ganz am Anfang mit wenigen Abonnenten ist der Vorteil also klein. Ob das für uns gilt (auch Kunden im EU-Ausland, Auszahlungen von Apple als Umsatz), muss die Steuerberatung prüfen.

## Quellen für Fixkosten (Stand Dezember 2026, vor dem Start auf den Seiten selbst prüfen)

- Supabase: [supabase.com/pricing](https://supabase.com/pricing), [Egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress)
- Open-Meteo kommerziell: [open-meteo.com/en/pricing](https://open-meteo.com/en/pricing), [Ankündigung der Abos](https://openmeteo.substack.com/p/api-subscriptions-for-commercial)
- RevenueCat: [revenuecat.com/pricing](https://revenuecat.com/pricing)
- Paddle: [paddle.com/pricing](https://paddle.com/pricing)
- Resend: [resend.com/pricing](https://resend.com/pricing)
- MapTiler (Beispiel für einen Kachel-Dienst): [maptiler.com/cloud/pricing](https://www.maptiler.com/cloud/pricing/)
- Stripe: [stripe.com/de/pricing](https://stripe.com/de/pricing), Kartenpreis bestätigt über [Sellfy-Gebührenrechner](https://sellfy.com/de/tools/stripe-gebuehrenrechner/); Gebühr für Stripe Billing nicht offiziell gefunden
- PayPal (falls direkt): [paypal.com/de/webapps/mpp/merchant-fees](https://www.paypal.com/de/webapps/mpp/merchant-fees), laut [finanz.de](https://www.finanz.de/konto/paypal-gebuehren/) 2,99 % + 0,39 € (Kleinbetrag-Tarif 4,99 % + 0,09 €)
- PayPal über Stripe: [docs.stripe.com/payments/paypal](https://docs.stripe.com/payments/paypal), [Abos mit PayPal](https://docs.stripe.com/billing/subscriptions/paypal), [Gebühren](https://stripe.com/de/pricing/local-payment-methods)

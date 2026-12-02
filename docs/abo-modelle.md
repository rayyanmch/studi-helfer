# Abo-Modelle für Ordo

Stand 2026-12-02. Ersetzt den Credits-Vorschlag in `docs/ki-konzept.md` Abschnitt 5. Grundlage: KI-Kosten aus unseren Blindtests (`eval/study-models/costs.mjs`), eine Semester-Simulation (`node eval/study-models/pricing.mjs`), Recherche zu ~20 Lern- und KI-Apps und zur Forschung über Preismodelle (Quellen unten). Netto = Preis / 1,19 × 0,85 (USt, Apple Small Business 15 %). Keine Rechts- oder Steuerberatung.

## Kurzfassung

- **Rayyans Richtung (02.12.): zwei Abos statt Semesterpass** – Basis 2,99 € (Karteikarten, Zusammenfassungen, Übungsblatt-Hilfen) und Plus 8,99 € (dazu Einseiter, Lernzettel, Spickzettel, „Jetzt“, Klausurmodus). ~14 € Rest je Abonnent und Semester, alle Nutzertypen im Plus, auch der teuerste Einzelmonat (Einseiter seit 02.12. mit Haiku „xhigh“). Details im nächsten Abschnitt.
- **Tägliche Credits fliegen raus.** Sichtbare Zähler sind das meistgehasste Muster (Duolingo „Energy“), abstrakte Einheiten frustrieren (Goodnotes, Gamma), und wer seine Nutzung vorgeführt bekommt, kündigt eher (Feldversuch mit 65 000 Kunden: 6 % → 10 %).
- **Stattdessen: Flatrate mit unsichtbarer, fairer Grenze und weichem Übergang.** Alles Automatische ist einfach drin. Lernzettel und Spickzettel auf Klick: die ersten 8 im Monat sofort, danach „bis morgen früh fertig“ (nachts zum halben Preis), höchstens 20. Kein Zähler in der App; nur wer will, sieht es in den Einstellungen.
- **Bester Kandidat: Semesterpass 29,99 € (6 Monate) mit „Klausurmodus“** (Ordo kennt die Klausurtermine und gibt in den 4 Wochen davor doppelt so viel sofort), daneben ein Monatsabo für 5,99 €. Im Schnitt bleiben **~14 € je Abonnent und Semester** (~2,30 €/Monat), auch der extremste Nutzer kostet kaum mehr, als er zahlt.
- **„Smarte Automatik“ ist der größte stille Hebel:** Auswertungen und Einseiter nur für Module, die man wirklich nutzt. Spart ~3 € je Abonnent und Semester, ohne dass jemand etwas vermisst.
- Für Wachstum zusätzlich: **Ordo kostenlos ohne KI** (ILIAS, Fristen, Kalender, Mail, Mensa kosten uns fast nichts), KI als Plus.

## Entwurf: zwei Abos (Rayyans Wunsch, 02.12.)

Kein großer Betrag auf einmal; billige KI im kleinen, teure im großen Abo. Durchgerechnet mit `pricing.mjs` (Abschnitt „Zwei Abos“), Nutzer wechseln Monat für Monat.

| | **Ordo Basis** | **Ordo Plus** |
|---|---|---|
| Preis | **2,99 € / Monat** | **8,99 € / Monat** |
| Karteikarten, Zusammenfassungen, Glossar/Formeln | ✓ automatisch, bis 80 Dateien/Monat | ✓ bis 100 |
| Übungsblatt-Hilfen | ✓ | ✓ |
| Wann fertig | im Hintergrund (meist < 1 h) | dazu „Jetzt auswerten“ sofort |
| Wochen-Einseiter je Modul | – | ✓ automatisch (bis 6 Module, solange gelesen) |
| Lernzettel, Klausur-Spickzettel | – | ✓ 8 sofort (Sonnet) im Monat, dazu „bis morgen früh“ (Haiku, ein Fünftel der Kosten), höchstens 30 |
| Klausurmodus (4 Wochen vor den Klausuren) | – | mehr „bis morgen früh“ (z. B. 40); sofort bleibt bei 8–12 |
| KI-Kosten für uns (fleißig / schlimmster Fall) | ~0,8 € / ~1,1 € im Monat | ~1,9 € / ~5,3 € im Monat |
| Netto für uns | 2,14 € | 6,43 € |

ILIAS-Abruf, Fristen, Kalender, Stundenplan, Mail, Mensa, Places und Abgleich kosten uns fast nichts: entweder in beiden Abos oder (besser fürs Wachstum) kostenlos ohne Abo.

**Warum es sich lohnt:**
- Im Schnitt bleiben **~13,96 € je Abonnent und Semester** (~2,30 €/Monat), bei allen Nutzertypen im Plus, auch beim extremsten (+14,39 € je Semester). Selbst der teuerste Einzelmonat (extremer Nutzer, Klausurmonat, Plus) bleibt im Plus (+1,12 €).
- **Apple hilft:** Upgrade gilt sofort (anteilige Erstattung), Downgrade erst zur Verlängerung. Wer im Semester Basis hat und vor der Klausur auf Plus geht, zahlt in der teuersten Zeit den vollen Plus-Preis – das AMBOSS-Muster ohne eigenes Upgrade-Produkt. Klausur-Hopper sind hier kein Verlust: Plus für einen Klausurmonat bringt +3,60 €.
- In der Semesterpause behalten viele das billige Basis-Abo (kaum Kosten, weil keine neuen Dateien) statt zu kündigen.
- Kein Zähler in Basis (es gibt nichts zu zählen). In Plus erst kurz vor der Grenze ein ruhiger Hinweis.

**Andere Preise** (Rest je Semester): 2,99/6,99 € → 10,98 € (teuerster Klausurmonat −0,31 €); 2,99/7,99 € → 12,17 € (+0,41 €); 3,99/7,99 € → 14,94 €. 2,99 € hält die Einstiegshürde niedrig; 8,99 € liegt unter Quizlet Plus (9,99 €) und StudySmarter Premium.

**Woher der schlimmste Fall von ~5,30 € im Monat kommt:** ein extremer Nutzer im Klausurmonat, der 10 Lernzettel und 10 Klausur-Spickzettel macht (16 sofort, 4 nachts). Davon Spickzettel 3,30 €, Lernzettel 1,73 €, neue Dateien nur 0,26 €. Ein Klausur-Spickzettel liest das ganze Material aller Wochen (~75 000 Token) und Sonnet schreibt ~25 000 Token → ~40 ct$ (≈ 0,37 €) je Stück; er ist die teuerste Einzelaktion. Früher lag der Höchstwert niedriger (~3,50 €), weil die Credits Blätter auf ~1,40 € im Monat deckelten; Plus erlaubt ohne Zähler mehr. Ein normaler Plus-Monat kostet ~1,90 € (Klausurmonat ~2,80 €). **Neu (02.12.):** „Bis morgen früh“ läuft mit Haiku „xhigh“ (Spickzettel 10:0 gegen Sonnet, ein Fünftel bis Zehntel der Kosten). Gibt der Klausurmodus 8 sofort und den Rest „bis morgen früh“, kostet der extremste Klausurmonat ~2,90 € statt ~5,30 € (Rest bei 8,99 €: +3,50 €).

**Optional:** Testphase Plus 1 Woche gratis (Apple-Einführungsangebot, kostet je Tester ~0,60 €); Jahresabo mit monatlicher Zahlung (Apple, seit 2026) mit kleinem Rabatt, damit niemand in der Pause kündigt.

**Wahl-Annahmen der Simulation:** kaum Aktive nehmen Basis (Pause: 50 % behalten); Mäßige Basis, im Klausurmonat zur Hälfte Plus; Fleißige 60 % Plus im Semester, im Klausurmonat alle Plus; Extreme immer Plus. Änderbar in `CHOICE` in `pricing.mjs`.

## Konzept: Wochen-Credits nur für aktive Aktionen (Rayyans Idee, 02.12.)

Alles Automatische (Karteikarten, Zusammenfassungen, Übungsblatt-Hilfen, Wochen-Einseiter) kostet **nie** Credits. Credits gibt es nur für Dinge, die man selbst anstößt. Das Budget erneuert sich **jede Woche** (wie Claudes Wochenlimit), passend zum Rhythmus der Vorlesungswochen.

**Wert:** 1 Credit = höchstens 2 ct$ API-Kosten. Jede Aktion zeigt **vorher** ihren Preis, geschätzt aus Art, Materialmenge und „sofort / bis morgen früh“; bezahlt wird der angezeigte Preis (aufgerundet, mindestens 1).

| Aktion | Kosten für uns | Credits |
|---|---|---|
| Lernzettel sofort (Sonnet, ~5 Seiten, 1 Woche) | ~17 ct$ | **9** |
| Lernzettel sofort über 3–5 Wochen / ganzes Semester | ~45 / ~76 ct$ | **23 / 38** (nachts mit Sonnet-Batch: 12 / 19) |
| Lernzettel bis morgen früh (Haiku) | ~1,9 ct$ | **1** |
| Klausur-Spickzettel sofort (OpenAI terra, entschieden 02.12.) | ~9,6 ct$ | **5** (mit Sonnet wären es 19) |
| Klausur-Spickzettel bis morgen früh (Haiku, kleinerer Kurs) | ~3,5 ct$ | **2** (großer Kurs 9, mit terra 3) |
| Einseiter extra sofort | ~9 ct$ (terra 2,4) | **5** (terra 2) |
| Einseiter extra bis morgen früh | ~1,5 ct$ | **1** |
| „Jetzt auswerten“ (Sonnet, 25 s) | ~5,6 ct$ | **3** |
| „Vorziehen“ (Haiku einzeln, 4–8 min) | ~3,3 ct$ | **2** |

**Budget je Woche:**
- **Plus: 40 Credits pro Woche**, neu jeden Montag. Nicht verbrauchte Credits bleiben bis zu einer Woche liegen (höchstens 80 auf dem Konto).
- **Klausurmodus:** in den 4 Wochen vor den eigenen Klausuren **60 pro Woche**.
- **Basis (optional): 5 pro Woche**, reicht für „bis morgen früh“-Blätter zum Ausprobieren (kostet uns höchstens 0,40 €/Monat).
- **Credit-Paket:** 50 Credits für 1,99 € (Kosten höchstens 0,92 €, netto 1,42 €). Gekaufte Credits verfallen nie (Apple-Regel 3.1.1) und werden nach den Wochen-Credits verbraucht.

**Was 40 Credits pro Woche sind:** 8 Spickzettel sofort, oder 4 Lernzettel sofort, oder 20 Spickzettel „bis morgen früh“, oder gemischt (1 Lernzettel + 1 Spickzettel sofort + 6 „bis morgen früh“). Mit terra: 8 Spickzettel sofort. Ein fleißiger Studi braucht ~7 Credits pro Woche, im Klausurmonat ~18 – beides deutlich darunter (Rechnung: `docs/ki-kosten.md`).

**Höchstkosten je Plus-Abo** (alles ausgereizt, 6,42 € netto): Vorlesungsmonat ~5,01 € (Rest +1,41 €), Klausurmonat nach Vorlesungsende mit voller Reserve ~5,51 € (+0,91 €). Nur ein Klausurmonat noch in der Vorlesungszeit, in dem jemand zusätzlich die volle Dateigrenze und Einseiter für 6 Module ausreizt, liegt theoretisch bei ~6,97 € (−0,55 €); über das Semester bleibt auch dieser Nutzer bei ~+6 €. **Empfehlung: Klausurmodus 50 statt 60 pro Woche**, dann ist jeder einzelne Monat ≥ 0 (Rechnung: `docs/ki-kosten.md` Abschnitt 6).

**Damit es sich gut anfühlt (aus der Recherche):**
- Preis immer **vor** der Aktion zeigen, in Credits und als Vergleich („= 1 Lernzettel“). Nie nachträglich abbuchen.
- „Bis morgen früh“ als günstige Alternative direkt daneben (1–2 statt 9–19 Credits). So gehen Credits selten aus.
- Fehlgeschlagene oder abgebrochene Blätter kosten nichts (Credits zurück).
- Wochenbalken nur im Lernbereich („Diese Woche noch 28 Credits · neu am Montag“), kein Zähler auf jeder Seite; Hinweis erst bei unter 20 %.
- Werte nie still ändern; Änderungen ankündigen.

**Mit terra + 40 Credits pro Woche (höchstens 80) – was uns bleibt** (Plus 6,42 € netto; ein Credit kostet uns tatsächlich 1,2–1,9 ct$, gerechnet ist vorsichtig mit bis zu 2 ct$):

| | KI-Kosten | Rest für uns |
|---|---|---|
| Durchschnitt (mäßig: 1 Lernzettel + 1 Spickzettel sofort) | ~1,18 € | ~5,24 € |
| fleißig (2 + 2 sofort, 1× „Jetzt“) | ~1,65 € | ~4,77 € |
| fleißig im Klausurmonat (4 Lernzettel, davon 1 groß, + 5 Spickzettel; kaum neue Dateien) | ~1,61 € | ~4,81 € |
| Maximum Vorlesungsmonat (alle Credits, 100 Dateien, 6 Module) | ~4,85–5,01 € | ~1,41–1,57 € |
| Maximum Klausurmonat nach Vorlesungsende (60/Woche + Reserve 80) | ~5,51 € | ~0,91 € |
| Maximum Klausurmonat noch in der Vorlesungszeit (alles voll) | ~6,97 € | ~−0,55 € (mit Klausurmodus 50/Woche: +0,06 €) |

Der Deckel ist das Wochenbudget, nicht das Modell: terra macht Aktionen für den Nutzer billiger (mehr pro Credit), am Höchstwert ändert es wenig.

### Messen und nachsteuern (ab der Beta)

Daten, die für die Abrechnung ohnehin nötig sind (kein Inhalt, keine Datei, nur Zahlen je Konto), in zwei Server-Tabellen:
- `ai_jobs` (siehe `docs/ki-konzept.md` Abschnitt 8): je KI-Auftrag Art, Weg (sofort/nachts), Modell, Token, Kosten, **berechnete Credits**, Dauer, Status.
- `credit_ledger`: je Konto und Woche gutgeschrieben, verbraucht, Reserve, gekauft.

Wöchentliche Ansichten im Supabase-Dashboard (wie bei der Statistik, `docs/telemetry.md`), nur Summen und Verteilungen:

| Kennzahl | Wozu | Stellschraube |
|---|---|---|
| Verbrauchte Credits je Woche: Median, 90. und 99. Perzentil | Ist das Budget zu knapp oder zu großzügig? | 90. Perzentil < 20 → Budget reicht dicke (bleibt als Werbeargument); > 35 → erhöhen |
| Anteil Plus-Nutzer, die vor Sonntag bei 0 sind | Frustgefahr | > 10 % → mehr Credits oder Nacht-Variante billiger |
| Tatsächliche Kosten je Credit, je Aktion | Stimmen die Credit-Preise? | weit unter 2 ct$ → Aktion billiger machen oder Budget erhöhen; darüber → teurer |
| Rest je Plus-Nutzer im Monat (Kosten aus `ai_jobs`, Einnahmen aus App-Store-Benachrichtigungen) | Lohnt es sich? | Schnitt < 2 € oder Höchstwert < 0 → Budget/Preise anpassen |
| Anteil „sofort“ vs. „bis morgen früh“ und Wartezeit der Nacht-Variante (p50/p90) | Wird die billige Variante angenommen und kommt sie rechtzeitig? | p90 > 2 h → Batch öfter abschicken |
| Credit-Pakete: Käufe je 100 Plus-Nutzer | Zahlungsbereitschaft für mehr | viele Käufe → größeres Paket oder Pro-Stufe |
| Daumen runter und „gleiches Material neu erzeugt“ je Aktion und Modell | Qualität | steigt bei einem Modell → Regel ändern |
| Klausurmodus: Verbrauch in den 4 Wochen vor Klausuren | Reichen 60? | wie oben |

Ablauf: 2–4 Wochen Beta mit echten Nutzern, jeden Montag die Ansichten ansehen, erst danach Budget und Credit-Preise festlegen. Änderungen immer vorher ankündigen, nie still. Für Funktionsnutzung ohne Abrechnungsbezug gilt weiter die freiwillige Statistik (Opt-in, `docs/telemetry.md`). Aufbewahrung von `ai_jobs`/`credit_ledger` vor dem Start rechtlich klären (Abrechnung vs. Datensparsamkeit).

**Gegenüber der unsichtbaren Grenze (Fair Use):** Credits deckeln exakt und lassen jeden selbst mischen (viele billige Nacht-Blätter oder wenige teure sofort). Dafür sieht man eine Zahl, und die Forschung zeigt, dass sichtbare Zähler die Nutzung etwas bremsen. Die wöchentliche Erneuerung, der Preis vorab und die billige Nacht-Variante dämpfen das.

## Was die Recherche zeigt (kurz)

1. **Flatrates werden bevorzugt, selbst wenn sie teurer sind,** und erhöhen die Kündigungen nicht (Lambrecht & Skiera, deutsche Internettarife). Ein laufender Zähler verdirbt die Freude („Taxameter-Effekt“).
2. **Weicher Übergang statt harter Stopp wird akzeptiert:** langsamere Warteschlange (Midjourney „Relax“), kurze Pausen (Canva), kleineres Modell (ChatGPT). Das Wegnehmen eines weichen Übergangs löste die größten Proteste aus (Cursor 2025).
3. **Billige Automatik unbegrenzt, teure Aktionen mit Kontingent** – so trennen es Canva, Gamma, Notion, Goodnotes. Gezählt wird in Einheiten, die man versteht („Lernzettel“), nicht in Credits.
4. **Kontingente, die man nirgends nachsehen kann, ärgern auch** (Perplexity-Petition). Mittelweg: unsichtbar im Alltag, in den Einstellungen nachsehbar, Hinweis erst kurz vor der Grenze, Grenzen nie still ändern.
5. **Längere Laufzeiten halten:** Bei Lern-Apps sind nach einem Jahr 28 % der Jahresabos, aber nur 8 % der Monatsabos noch aktiv (RevenueCat 2026). Semesterpläne gibt es kaum (Brainscape 6 Monate) → Unterscheidungsmerkmal.
6. **Klausurphase ist der Moment mit der höchsten Zahlungsbereitschaft:** AMBOSS (Medizin) verkauft ein „Unbegrenzt“-Upgrade auf das Abo für 1–12 Monate; ~90 % der deutschen Unis haben dort Campus-Lizenzen.
7. **Wenige Nutzer verursachen den Großteil der Kosten** (Cursor: Top 10 % ≈ zwei Drittel der Token). Eine Obergrenze ist Pflicht, sie muss nur freundlich sein.
8. **Apple:** 6-Monats-Abos gibt es, Verlängerung am Kauftag (nicht an Semesterdaten gebunden). Alternativ ein Semesterpass ohne Verlängerung mit festem Enddatum. Seit 2026: Jahresabo mit monatlicher Zahlung. Abos dürfen Kontingente enthalten; gekaufte Credits dürfen nie verfallen.

## Die Konzepte (von nah am jetzigen bis ganz anders)

Zahlen: Rest je Abonnent und Semester (Einnahmen netto − KI-Kosten) im Schnitt, und für den teuersten Nutzertyp. Annahmen unten.

| # | Konzept | Rest im Schnitt / Semester | teuerster Nutzer | Aufwand |
|---|---|---|---|---|
| 1 | Flatrate statt Credits (Monat 4,99 €) | 12,36 € | −1,14 € | klein |
| 2 | **Semesterpass 29,99 € + Klausurmodus** (+ Monat 5,99 €) | **13,90 €** (Monat 16,39 €) | −0,73 € | klein |
| 3 | Ordo kostenlos + KI-Plus (wie 2) | wie 2 je Zahler, Gratisnutzer ~0 € | – | mittel |
| 4 | Semesterpass 24,99 € + Klausur-Upgrade 4,99 € | 11,91 € | +1,22 € | mittel |
| 5 | Zwei Stufen: Plus 3,99 € / Pro 7,99 € | 10,04 € | +7,59 € | mittel |
| 6 | Klausur-Paket je Modul, kein Abo (6,99 €) | 4,05 € je Käufer | −2,37 € | mittel |
| 7 | Lerngruppen-Abo (4 Personen, 69,99 €/Semester) | ~8 € pro Kopf | – | groß + rechtlich prüfen |
| 8 | Uni-/Fachschaftslizenz | Verhandlungssache | – | groß, später |

### 1. Flatrate statt Credits (kleinste Änderung)

- **Idee:** Preis bleibt 4,99 € im Monat. Credits weg. Alles Automatische drin (Auswertungen, Übungsblatt-Hilfen, Wochen-Einseiter). Lernzettel und Spickzettel: 8 im Monat sofort, danach „bis morgen früh“, höchstens 20. Dazu die smarte Automatik.
- **Was der Studi sieht:** keinen Zähler. Beim 9. Blatt: „Dein Spickzettel ist morgen um 7 Uhr fertig – wir sagen Bescheid.“ In Einstellungen → Nutzung: „Diesen Monat 9 von 20 Lernzetteln/Spickzetteln, 8 davon sofort“.
- **Zahlen:** 12,36 € Rest je Semester. Schwäche: Wer nur im Klausurmonat abonniert, bringt nur ~0,90 €, und Monatsabos kündigen in der Pause.
- **Passt, wenn** ihr beim Monatsabo bleiben wollt und schnell starten wollt.

### 2. Semesterpass mit Klausurmodus (Empfehlung)

- **Idee:** Hauptangebot **„Ordo Plus – Semester“ 29,99 €** (6 Monate, verlängert sich), daneben **Monatsabo 5,99 €** (macht den Semesterpass sichtbar günstiger: 5 € statt 6 € im Monat). Inhalt wie Konzept 1, plus **Klausurmodus**: In den 4 Wochen vor den eigenen Klausuren (Ordo kennt die Termine) gibt es 16 statt 8 Blätter sofort, höchstens 30.
- **Was der Studi sieht:** „Klausurphase: Lernzettel und Spickzettel jetzt unbegrenzt sofort“ (für fast alle stimmt das). Kein Zähler.
- **Warum es funktioniert:** passt zum Semester-Denken; verhindert das Abo nur für den Klausurmonat; Geld kommt vorab; in der Pause kostet ein Abonnent fast nichts (keine neuen Dateien), zahlt aber; der Klausurmodus fühlt sich großzügig an, kostet im Schnitt nur ~0,12 € je Semester.
- **Zahlen:** Semesterpass 13,90 € Rest je Semester, Monatsabo 16,39 € (inkl. Klausur-Hopper). Teuerster Nutzer −0,73 € je Semester (8 % der Nutzer).
- **Optional:** Jahresabo 49,99 € (≈ 10,45 € Rest je Semester, hält am längsten) oder Apples „Jahresabo, monatlich bezahlt“.

### 3. Ordo kostenlos, KI als Plus (Freemium, kombinierbar mit 2)

- **Idee:** ILIAS-Abruf, Fristen, Kalender, Stundenplan, Mail, Mensa, Places und Abgleich sind kostenlos – sie kosten uns fast nichts (laufen auf dem Gerät; Supabase < 1 ct je Nutzer). KI (Karteikarten, Zusammenfassungen, Übungshilfe, Einseiter, Lernzettel) ist „Ordo Plus“ nach Konzept 2. Testphase über Apple (z. B. 2 Wochen gratis) statt dauerhaft kostenloser KI, weil jede Gratis-KI echte Kosten hat.
- **Warum es funktioniert:** Studo zeigt, dass Studis eine kostenlose Uni-App breit nutzen; die Gratis-Funktionen sind die Werbung für Plus. Wichtig nach der Recherche: Gratis-Funktionen später nie wegnehmen (Quizlet-Backlash).
- **Zahlen:** je zahlendem Nutzer wie Konzept 2; Gratisnutzer kosten ~0 €. Eine 2-Wochen-Testphase kostet je Tester ~0,50–1,40 € KI.

### 4. Semesterpass + Klausur-Upgrade (AMBOSS-Muster)

- **Idee:** Semesterpass 24,99 € mit 4 Blättern sofort im Monat; vor Klausuren ein **Klausur-Upgrade für 4,99 €** (4 Wochen, 20 sofort, alle Module).
- **Warum:** zahlt dort, wo die Zahlungsbereitschaft am höchsten ist; Grundpreis niedriger (Einstieg leichter).
- **Zahlen:** 11,91 € Rest je Semester; selbst der teuerste Nutzer bleibt im Plus.
- **Risiko:** fühlt sich für manche wie „Grundpreis plus Pflichtaufschlag“ an; nur sinnvoll, wenn das Upgrade klar als Bonus verkauft wird.

### 5. Zwei Stufen: Plus und Pro

- **Idee:** Plus 3,99 € (Automatik + 2 Blätter sofort im Monat), Pro 7,99 € (20 sofort). Wer viel braucht, wählt selbst mehr.
- **Zahlen:** 10,04 € Rest; Vielnutzer bringen am meisten (+18 € je Semester).
- **Risiko:** Viele nehmen die kleine Stufe; Studis sind preisbewusst; eine weitere Entscheidung beim Kauf.

### 6. Klausur-Paket je Modul, ohne Abo

- **Idee:** App kostenlos. Für ein schweres Modul kauft man „Ordo für Mathe I“ (6,99 € je Semester): alle Auswertungen, Einseiter und Lernzettel für dieses Modul, rückwirkend für alle Wochen.
- **Warum:** kein Abo, sehr fair („ich zahle nur für das, was mir schwerfällt“), niedrige Einstiegshürde.
- **Zahlen:** im Schnitt ~4 € Rest je Käufer und Semester (bei 4,99 € je Modul praktisch nichts). Gut als Einstieg neben Konzept 3, schwach als einziges Modell.

### 7. Lerngruppen-Abo (ganz anders)

- **Idee:** Eine Lerngruppe (3–4 Leute, gleiche Kurse) zahlt zusammen, z. B. 69,99 € je Semester (17,50 € pro Kopf). Jede Datei und jeder Einseiter wird **einmal** für die Gruppe erzeugt und geteilt; Lernzettel/Spickzettel weiter je Person.
- **Warum:** Kosten pro Kopf fallen stark, Preis pro Kopf ist niedriger als beim Einzelabo, und jede Gruppe bringt mehrere Nutzer (Wachstum).
- **Zahlen:** ~8 € Rest pro Kopf und Semester.
- **Risiko:** Das Teilen von KI-Ergebnissen aus Kursmaterial ist rechtlich nicht geklärt (siehe NOTIZEN, Vorbehalt vom 01.12.). Nur nach Prüfung; ohne Teilen bleibt es ein normales Gruppen-Rabattmodell ohne Kostenvorteil.

### 8. Uni- oder Fachschaftslizenz (später)

- **Idee:** Eine Fakultät, Fachschaft oder der AStA zahlt pro Studi und Semester; Studis nutzen Plus kostenlos.
- **Warum:** AMBOSS (90 % der Unis) und Studo (manche Unis zahlen Pro) zeigen, dass es in Deutschland vorkommt.
- **Risiko:** lange Verhandlungen, Uni verlangt oft EU-Verarbeitung (Claude über Google EU, +10 %, Batch dort unklar), Ausschreibungen. Erst mit Nutzerzahlen als Argument.

## Aussortiert

- **Tägliche Credits (bisheriges Konzept):** sichtbarer Zähler, abstrakte Einheit, nervt (siehe oben). Rechnerisch nicht besser als die Flatrate (9,96 € vs. 12,36 € mit smarter Automatik).
- **Jahrespass 39,99 €:** zu billig (3,62 € Rest je Semester). Ab ~49,99 € tragbar.
- **Semesterpass 24,99 € ohne smarte Automatik:** extremer Nutzer −3,18 €; mit smarter Automatik okay.
- **Wochenpässe für die Klausurphase:** laden zum Hopping ein, dünne Marge.
- **Bezahlen pro Lernzettel:** maximaler Taxameter-Effekt.
- **Werbung, eigener API-Schlüssel der Nutzer:** passt nicht zu Erstis bzw. zum Datenschutz.
- **Komplett unbegrenzt ohne Grenze:** die teuersten 10 % würden die Rechnung kippen.

## Wie die Grenzen sich anfühlen sollen (für alle Konzepte)

- Keine Zahlen in der App, solange man weit von der Grenze weg ist. Einstellungen → „Nutzung“ zeigt es auf Wunsch, in Lernzetteln gezählt.
- Erst kurz davor ein ruhiger Hinweis: „Noch 2 sofort diesen Monat, danach sind neue morgen früh fertig.“
- Über der Grenze kein Fehler, sondern der langsamere Weg (Batch nachts). Erst bei der harten Grenze (20 bzw. 30) „Ab dem 1. wieder“.
- Grenzen nie still ändern; Änderungen vorher ankündigen, bestehende Abos behalten ihre Bedingungen bis zur Verlängerung.

## Smarte Automatik (gilt für alle Konzepte)

- Auswertungen automatisch nur für Module, in denen man in den letzten 3 Wochen etwas geöffnet oder gelernt hat; neue Nutzer die ersten 2 Wochen für alle Module.
- Wochen-Einseiter automatisch nur, wenn der letzte des Moduls geöffnet wurde; sonst „Einseiter für Mathe pausiert – antippen, um weiterzumachen“.
- Öffnet man ein noch nicht ausgewertetes Modul, kommt die Auswertung im Batch (meist < 1 h) oder auf „Jetzt“ sofort.
- Wirkung in der Simulation: ~3 € weniger KI-Kosten je Abonnent und Semester, vor allem bei wenig aktiven Nutzern.

## Annahmen der Simulation

- Semester = 4 Vorlesungsmonate, 1 Klausurmonat, 1 Monat Pause. Kosten je Aktion gemessen: Vorlesungsdatei 1,62 ct$ (Haiku max, Batch), Übungsblatt 0,81 ct$, Einseiter 4,52 ct$, Lernzettel 21/10,5 ct$ (sofort/nachts), Spickzettel 40/20 ct$.
- Nutzer (Annahme, ändern mit `--mix`): 25 % kaum aktiv, 45 % mäßig, 22 % fleißig, 8 % extrem; Verbrauch je Typ in `pricing.mjs`. Monatsabos: 50 % kündigen in der Pause (`--pause`), dazu 15 % „Klausur-Hopper“ (`--hopper`).
- Mehr kaum Aktive (30/45/18/7) verbessern alle Modelle leicht. Echte Werte nach 2–4 Wochen Beta aus der Auftragstabelle (`docs/ki-konzept.md` Abschnitt 8) einsetzen.

## Quellen (Auswahl)

Lambrecht & Skiera 2006 ([PDF](https://www.anderson.ucla.edu/documents/areas/fac/marketing/paying_too_much.pdf)); Ascarza, Iyengar & Schleicher 2016 ([JMR](https://business.columbia.edu/faculty/research/perils-proactive-churn-prevention-using-plan-recommendations-evidence-field)); Prelec & Loewenstein 1998 ([Marketing Science](https://ideas.repec.org/a/inm/ormksc/v17y1998i1p4-28.html)); RevenueCat 2026 ([Education](https://www.revenuecat.com/state-of-subscription-apps-2026-education)); Apple ([Abo-Laufzeiten](https://developer.apple.com/help/app-store-connect/reference/auto-renewable-subscription-information), [Review Guidelines](https://developer.apple.com/app-store/review/guidelines/), [Small Business](https://developer.apple.com/app-store/small-business-program/)); Duolingo Energy ([Android Authority](https://www.androidauthority.com/quitting-duolingo-energy-system-3599842/)); Midjourney ([Fast/Relax](https://docs.midjourney.com/docs/fast-relax)); Cursor ([TechCrunch](https://techcrunch.com/2025/07/07/cursor-apologizes-for-unclear-pricing-changes-that-upset-users/)); Canva ([AI-Zugang](https://www.canva.com/help/ai-access/)); Notion ([Preise](https://www.notion.com/pricing)); Goodnotes ([Preise](https://goodnotes.com/pricing)); Quizlet ([Zemith](https://www.zemith.com/en/learn/quizlet-pricing)); Brainscape ([Preise](https://brainscape.com/pricing)); Studo ([Pro-FAQ](https://faq.studo.com/en/articles/3759095-benefits-of-the-pro-version)); AMBOSS ([Preise](https://www.amboss.com/de/preise-old)); Cursor Token-Verteilung ([Insights](https://cursor.com/insights/the-asymmetry-of-token-consumption)).

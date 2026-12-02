# KI in Ordo: Konzept

Stand 2026-12-02. Grundlage: Blindtests mit echten Dateien aus Rayyans Semester (`eval/study-models/`, Ergebnisse nur lokal), Preise von Anthropic vom 01.12., Grenzen von Supabase. Kosten in ct$ (US-Cent) wie bei Anthropic, Monatswerte in € (1 € = 1,0894 $), nachrechenbar mit `node eval/study-models/costs.mjs`. Keine Rechts- oder Steuerberatung.

## Kurzfassung

1. **Niemand wartet auf das meiste.** Neue Dateien und Wochen-Einseiter laufen als Batch-Auftrag (halber Preis, laut Anthropic meist unter 1 h). Nur „Jetzt auswerten“, Lernzettel und Spickzettel laufen sofort mit Sonnet (25 s bis gut 2 min). Aufträge statt direkter Anfragen sind ohnehin nötig, weil Supabase nach 150/400 s abbricht.
2. **Feste Regeln statt 20/80-Mischung.** Übungsblätter → Haiku 5.5 „xhigh“ (~0,8 ct$), sonstiger Lernstoff → Haiku 5.5 „max“ (~1,6 ct$), Wochen-Einseiter → Haiku 5.5 „xhigh“ (~1,5 ct$). Lernzettel und Spickzettel auf zwei Wegen: **„sofort“** mit Sonnet 5.5 (1–2 min) oder **„bis morgen früh“** mit Haiku 5.5 „xhigh“ im Batch (ein Fünftel bis Zehntel der Kosten). Jede Regel steht beim Auftrag (`route`), also so leicht nachzuverfolgen wie ein einziges Modell.
3. **Belege.** Haiku „max“ ist über 40 echte Dateien (2 Sätze) und beide Richter-Reihenfolgen in **85 %** gleich gut oder besser als Sonnet, ohne Softwaretechnik in **95 %**, mit weniger Fehlern. Am zweiten Satz (20 neue Dateien) 38 von 40 Urteilen. Übungsblätter mit „xhigh“: 18/20, halb so viele Fehler wie Sonnet. Einseiter mit Haiku „xhigh“: 26 Siege zu 13 Niederlagen bei gleich vielen Fehlern (faire Regel, Abschnitt 4).
4. **Kosten (KI je Studi und Monat):** fleißig heute 6,27 € → mit Batch 3,66 € → **mit den Regeln 2,17 €**; mäßig 1,47 €.
5. **Preis:** siehe `docs/abo-modelle.md` (Entwurf: Basis 2,99 €, Plus 8,99 €; ~14 € Rest je Abonnent und Semester).
6. **Verworfen:** OpenAI luna und terra für Datei-Auswertungen (2 bzw. 4 Siege von 40: weniger Fehler, aber deutlich dünner), Mistral Medium 3.5 (0 von 40, 83:24 Fehler) und Mistral Large 4 (7 von 40, mehr Fehler), Haiku für Klausur-Spickzettel (über 25 min je Stück), Haiku „high“ für Übungsblätter (am zweiten Satz 5/10), Haiku „max“ für Einseiter (15 min, teurer als Sonnet), weniger Aufwand bei Sonnet für Blätter („medium“ gleich gut, aber nicht billiger; „low“ schlechter, nur 8 % billiger), Einseiter und Spickzettel aus den Datei-Auswertungen statt aus dem vollen Text (3/12 bzw. 1/6, viel mehr Fehler), eine Sonderregel für englische Unterlagen (am zweiten Satz unnötig).

## 1. Was die KI macht

| Aufgabe | Wann | Wartet jemand? |
|---|---|---|
| Datei auswerten (Zusammenfassung, Kernpunkte, Begriffe, Karteikarten) | sobald neue Vorlesungsfolien, Selbststudium, Begleittexte da sind | nein |
| Lernhilfe zu einem Übungsblatt (Aufgaben, Methode, Hinweis ohne Lösung) | sobald ein neues Blatt da ist | nein |
| Wochen-Einseiter je Modul | nach der letzten Veranstaltung der Woche bzw. Sonntagnacht | nein |
| „Jetzt auswerten“ (Auswertung noch nicht fertig) | auf Klick | ja, ~25 s |
| Lernzettel aus mehreren Dateien | auf Klick | ja, 1–1,5 min |
| Klausur-Spickzettel (Woche 1 bis jetzt) | auf Klick | ja, 1,5–4 min |
| Kleinkram (Wochentitel, Dokument-Art) | nebenbei | nein |

## 2. Ablauf: Aufträge statt Wartezeit

```
Mac/iPad  ──Text der Datei──▶  Ordo-Server (Supabase)  ──Batch──▶  Anthropic
   ▲                              │  Auftrag + Kosten                │
   └──── Ergebnis per Abgleich ◀──┴──────── Ergebnis abholen ◀──────┘
```

1. Die App liest den Text der PDF auf dem Gerät (wie heute). Uni-Passwort und Dateien verlassen das Gerät nie, nur der Text.
2. Sie legt beim Server einen **Auftrag** an (Art, Datei-Hash, Text, gewünschte Eile).
3. Der Server wählt nach festen Regeln Modell und Aufwand (Abschnitt 4) und schickt den Auftrag
   - **im Batch** (halber Preis, meist Minuten bis eine Stunde, spätestens 24 h), wenn niemand wartet,
   - **sofort** (Sonnet, gestreamt, voller Preis), wenn der Studi auf „Jetzt“ drückt oder einen Lernzettel/Spickzettel bestellt.
4. Ein Zeitplan (pg_cron, jede Minute) holt fertige Batch-Ergebnisse ab, speichert sie im Konto (Auswertungen je Datei-Hash, wie der Abgleich sie schon kennt) und stößt den Abgleich an. Mac und iPad haben das Ergebnis in ~1 s.

**Warum Aufträge:** Supabase bricht eine Anfrage nach 150 s ohne Antwort ab, die ganze Funktion nach 150 s (kostenlos) bzw. 400 s (bezahlt) ([Supabase](https://supabase.com/docs/guides/functions/limits)). Haiku „max“ braucht 4–8 min je Datei, ein Mathe-Spickzettel mit Sonnet ~4 min. Mit Aufträgen ist die Dauer egal, jeder Aufruf hat Modell, Aufwand, Token und Kosten an einer Stelle (Abschnitt 8), und Abbrüche werden wiederholt. Die heutige Funktion `supabase/functions/ai` (wartet auf die ganze Antwort) reicht dafür nicht.

## 3. Was automatisch ausgewertet wird

Von 178 Dateien in 7 Wochen (Rayyans 5 Module) sind nur ~60 % echter Lernstoff:

| Art | Dateien | automatisch? |
|---|---|---|
| Vorlesungsfolien | 43 | ja |
| Übungsblätter / Fälle | 34 | ja (Lernhilfe) |
| Selbststudium (ILIAS-Lerneinheiten) | 15 | ja |
| Übungsfolien | 8 | ja |
| Begleittexte | 6 | ja |
| Orga, Infos, Literaturlisten | 44 | nein |
| handschriftliche Mitschriften (kein Text) | 12 | nein (bräuchten Bilder, teuer) |
| Lösungen | 7 | nein (gehören zum Blatt) |
| Altklausuren | 5 | auf Wunsch (Klausurvorbereitung) |
| eigene Abgaben | 4 | nie |

Regel: automatisch nur die Arten mit „ja“ (Dokument-Art gibt es schon ohne KI, `web/src/lib/doctype.ts`), höchstens 100 Dateien im Monat. Alles andere auf Klick. Spart ~40 % gegenüber „alles auswerten“. Zweite Bremse (Vorschlag): automatisch nur für Module, in denen der Studi in den letzten 3 Wochen gelernt hat; für neue Nutzer die ersten 2 Wochen alle Module.

**Ältere Wochen erst beim ersten Öffnen** (02.12., kostet keine Qualität): Automatisch ausgewertet wird nur, was in der laufenden und der letzten Vorlesungswoche neu dazukommt. Alles Ältere (z. B. beim ersten Einrichten mitten im Semester, oder Wochen, die man nie anschaut) wird erst ausgewertet, wenn man die Woche oder Datei öffnet bzw. eine Woche zum Lernen auswählt – im Batch (meist < 1 h) oder mit „Vorziehen“. Spart vor allem bei wenig aktiven Nutzern und beim Start mitten im Semester (dort sonst 50–100 Dateien auf einmal).

## 4. Modellwahl: feste Regeln statt Zufallsmischung

Eine zufällige Aufteilung (z. B. 20 % Sonnet, 80 % Haiku) mischt nur die Qualität. Was wirkt, ist eine **feste Regel je Aufgabe und Dateiart**. Jede Regel ist eine Zeile in der Server-Konfiguration und steht bei jedem Auftrag im Feld `route` (Abschnitt 8).

| Aufgabe | Regel | Warum (Messung, beide Richter-Reihenfolgen) | ct$ je Stück |
|---|---|---|---|
| Vorlesung, Selbststudium, Begleittext, Übungsfolien | **Haiku 5.5 „max“, Batch** | 2 Sätze: 39/40 gleich gut oder besser (ohne Softwaretechnik), Fehler 5:16; darunter reicht es nicht (xhigh 11/20, high 11/20) | ~1,6 |
| Übungsblatt → Lernhilfe | **Haiku 5.5 „xhigh“, Batch** | 2 Sätze: 18/20, Fehler 14:27 (so gut wie „max“ mit 18/20, 13:28, ~1,9 ct$); „high“ nur 15/20 mit mehr Fehlern (31:29) | ~0,8 |
| Ergebnis fällt durch die Formprüfung / Zeitüberschreitung | einmal mit **Sonnet** wiederholen | Sicherheitsnetz | ~2,8 |
| „Jetzt auswerten“ | **Sonnet 5.5 sofort** | ~25 s statt 4–8 min | ~5,6 |
| Wochen-Einseiter | **Haiku 5.5 „xhigh“, voller Text, Batch** (~3 min, nachts egal) | an 20 Wochen 26 Siege : 13 Niederlagen, Fehler 12:10 → gleichwertig oder besser (Mathe 9/10, Softwaretechnik 3/8); Haiku „max“ 15 min und teurer; Sonnet „medium“ gleich gut, nicht billiger; aus Auswertungen 3/12 | ~1,5 (Sonnet 4,5) |
| Lernzettel | **sofort:** Sonnet 5.5; **bis morgen früh:** Haiku 5.5 „xhigh“, Batch | Haiku: 5 Siege : 7 Niederlagen, aber ein Drittel der Fehler (6:19), deckt etwas weniger ab (6 Fälle, noch nicht unterscheidbar) | ~17–21 sofort / ~1,9 nachts |
| Klausur-Spickzettel | **sofort:** OpenAI gpt-6.1-terra, Denken „xhigh“ (seit 02.12., ~9,6 ct$; vorher Sonnet ~37 ct$); **bis morgen früh:** Haiku 5.5 „xhigh“, wenn das Material unter ~95 000 Token liegt (sonst Sonnet im Batch) | Haiku „xhigh“: 10 Siege : 0 Niederlagen, Fehler 2:5, aber ~13 min; über 100 000 Token kostet Haiku das Fünffache (dann so teuer wie Sonnet); Haiku „max“ über 25 min; aus Auswertungen 1/6 | ~37 sofort / ~3,5 nachts (Sonnet nachts ~18) |

Softwaretechnik (englische Folien) war im ersten Satz schwach für Haiku (3/10), im zweiten stark (8/10); zusammen 11/20 bei gleich vielen Fehlern (13:15). **Mistral** (EU) fällt durch: Medium 3.5 verlor alle 40 Urteile (83:24 Fehler), Large 4 (nach Freischaltung getestet, denkt vor der Antwort) war in 7 von 40 Urteilen gleich gut (Fehler 21:14 in der ersten Reihenfolge). Ein EU-Anbieter bringt also keine brauchbare Alternative. Ein Teil der Niederlagen kommt von einer Lücke des Richters (unten). Keine Sonderregel, aber im Betrieb beobachten.

**Aufwand ist der eigentliche Regler.** Haiku 5.5 auf seinem Standard „medium“ ist nur in 25 % der Fälle gleich gut, „high“ ~50 %, „xhigh“ ~65 %, „max“ 85 %. Der Preis ist Nachdenken: Bei „max“ sind 92 % der Ausgabe Denk-Token (~63 000 je Datei, sichtbar ~5 000). Deshalb ist Haiku „max“ bei Vorlesungen nur ~40 % billiger als Sonnet, bei Übungsblättern („xhigh“) ~70 %.

**Denkbudget (Task budget) getestet (02.12., über die API, nicht übernommen).** Haiku „max“ mit Budget 20 000 / 30 000 / 45 000 Token an denselben 20 Dateien, beide Reihenfolgen. Das Budget spart viel: Haiku schreibt nur noch ~12 000–26 000 statt ~60 000 Token, Vorlesung im Batch ~0,3–0,6 statt ~1,7 ct$, fertig in ~1 statt ~3 min. Die Qualität fällt aber deutlich: Vorlesungen gewinnen gegen Sonnet nur noch 35–40 % (20 000: 13 %) statt 80 % ohne Budget, Übungsblätter 43 % statt 64–75 % („xhigh“). Fehler machen die Budget-Fassungen weniger (30 000: 1 gegen 11 bei Sonnet), sie sind dünner, aber sauber. Haiku nutzt das Budget nicht aus (bei 45 000 im Mittel ~23 000) und kürzt dann ab. **Entscheidung:** ohne Budget bleiben; der Vorsprung vor Sonnet ist mehr wert als ~0,50 € im Monat beim fleißigen Studi. Reserve-Hebel, falls die Kosten steigen (z. B. Basis oder ein Notfall-Deckel): Budget 30 000 bleibt „nicht unterscheidbar“ von Sonnet bei einem Viertel der Kosten. Das Budget geht auch im Batch (getestet).

**Wie gemessen:** 20 echte Dateien aus 5 Modulen plus 20 weitere zur Bestätigung, Einseiter an 10 (bzw. 20) echten Wochen, Spickzettel an 3 Kursen; App-Anweisungen unverändert; Richter Opus 5.5 blind, paarweise gegen Sonnet, beide Reihenfolgen (stimmt in 85–100 % mit sich selbst überein). Werkzeuge in `eval/study-models/` (README), faire Auswertung `fairness.mjs`.

**Bewertungsregel (faire Regel, seit 02.12.):** Der Richter sagt fast nie „gleich gut“; zwei gleich gute Fassungen landen deshalb bei ~50 % „gleich gut oder besser“ (Probe: Sonnet „medium“ gegen Sonnet „high“ = 20:20). Die frühere Regel „mindestens 70 %“ verlangte damit „deutlich besser“. Jetzt gilt: **Ein Kandidat ist gleichwertig, wenn er mindestens die Hälfte der entschiedenen Urteile gewinnt und höchstens ~15 % mehr Fehler macht** (mit 95-%-Bereich der Siegquote).

**Bekannte Lücke des Richters:** Bei Übungsblättern bekommt das Modell die Vorlesungsliste des Kurses („Read up in …“), der Richter nicht; er wertet solche Verweise als erfunden (bei beiden Modellen). Vor dem nächsten Test den Kurs-Kontext in die Richter-Eingabe von `run.mjs` aufnehmen.

## 5. Kosten je Studi, Credits, Preis

> **Preis- und Grenzenmodell neu: `docs/abo-modelle.md`** (Flatrate mit unsichtbarer Grenze statt täglicher Credits, Semesterpass mit Klausurmodus, smarte Automatik). Die Credits unten sind überholt; die Kosten je Studi gelten weiter.

Profile je Monat (5 Module, ~45 Lernstoff-Dateien + ~21 Übungsblätter automatisch):

| | heute (alles Sonnet sofort) | Sonnet + Batch | **Regeln** (Einseiter Haiku) | Regeln, Einseiter Sonnet |
|---|---|---|---|---|
| mäßig (2 Einseiter/Woche, 1 Lernzettel, 1 Spickzettel) | 4,66 € | 2,59 € | **1,47 €** | 1,72 € |
| fleißig (5 Einseiter/Woche, 2 Lernzettel, 2 Spickzettel) | 6,27 € | 3,66 € | **2,17 €** | 2,79 € |
| Klausurmonat fleißig (4 Lernzettel, 5 Spickzettel) | 7,66 € | 5,06 € | **3,57 €** | 4,18 € |

Davon automatisch (Dateien + Einseiter) bei „Regeln“: 0,94 € / 1,12 € / 1,12 €; der Rest sind Lernzettel und Spickzettel auf Klick.

**Credits (nur für Dinge auf Klick):** 1 Credit ≈ höchstens 5 ct$ Kosten. **+1 Credit pro Tag, höchstens 30 aufsparen.**

| Aktion | Credits |
|---|---|
| Datei- und Übungsblatt-Auswertungen | frei, bis 80 Dateien im Monat (5 Module erzeugen ~65) |
| Wochen-Einseiter | frei für bis zu 5 Module, weitere 2 Credits |
| „Jetzt auswerten“ | 1 |
| zusätzlicher Einseiter sofort | 2 |
| Lernzettel | 4 (viel Material 6; wird im Baukasten vorher angezeigt) |
| Klausur-Spickzettel | 8 sofort, **4 „bis morgen früh“** (Batch); viel Material (z. B. Mathe) bis 12 |

Credits je Aktion richten sich nach der Materialmenge (vorher angezeigt), damit ein Credit nie mehr als ~5 ct$ kostet.

- Fleißiger Normalmonat: 2 Lernzettel + 2 Spickzettel = 24 Credits, passt.
- Klausurmonat: 4 Lernzettel + 5 Spickzettel = 56 sofort bzw. 36 mit „bis morgen früh“ → **Credit-Paket** 20 Credits für 1,99 € (Kosten höchstens 0,92 €, netto 1,42 €).
- **Höchstkosten je Abo (alles ausgereizt):** 80 Dateien (1,19 €) + Einseiter für 5 Module (0,90 €) + 31 Credits (1,42 €) = **~3,51 €** bei 3,56 € netto, also ±0. Mit Einseitern für 6 Module wären es 3,69 € (−0,13 €), deshalb die Grenze 5. Wer gesparte Credits im Klausurmonat auf einmal ausgibt, kostet in dem Monat bis ~4,90 €, im Mittel über zwei Monate bleibt es bei ~3,5 €.
- **4,99 € im App Store** = 3,56 € netto (−19 % USt, −15 % Apple). Übrig bleiben beim mäßigen Nutzer ~1,90 €, beim fleißigen ~0,75 €, beim Höchstfall ~0 €. Das alte Ziel „5 € Abo, höchstens 2 € KI“ erreicht der Durchschnitt; Vielnutzer zahlen über Pakete. Die frühere Empfehlung 7,99 € (docs/ki-kosten.md) galt für Sonnet bei allen Dateien und ist damit überholt.

### Blätter auf Klick: „sofort“ oder „bis morgen früh“

Seit dem 02.12. gemessen: Haiku 5.5 „xhigh“ schreibt Klausur-Spickzettel besser als Sonnet (10:0) und Lernzettel mit viel weniger Fehlern, braucht dafür aber 4–13 Minuten. Deshalb zwei Wege in der App:

- **Sofort** (Sonnet, 1–2 min): für den Moment, in dem man jetzt lernen will. Im Plus-Abo 8 im Monat.
- **Bis morgen früh** (Haiku im Batch, meist schon nach 15–60 min fertig, Mitteilung): ein Fünftel bis Zehntel der Kosten, deshalb großzügig (z. B. bis 30 im Monat).
- **Klausurmodus** gibt vor allem mehr „bis morgen früh“ statt mehr „sofort“: Der extremste Klausurmonat kostet dann ~2,90 € statt ~5,30 € (`pricing.mjs --haiku-night`).
- Spickzettel über ~95 000 Token Material (große Kurse) laufen nachts mit Sonnet im Batch, weil Haiku über 100 000 Token das Fünffache kostet; alternativ das Material auf die prüfungsrelevanten Wochen kürzen.

### Große Lernzettel: mehrere Wochen und ganzes Semester (Test 02.12.)

| Material | getestet | Ergebnis | Kosten sofort / bis morgen früh |
|---|---|---|---|
| 1 Woche (~30 000 Zeichen, 5 S.) | 6 Fälle | Sonnet; Haiku „xhigh“ nachts nicht unterscheidbar (5:7) bei einem Drittel der Fehler | ~17 ct$ / Haiku ~2 ct$ |
| 3–5 Wochen (83 000–156 000 Zeichen, 12–16 S.) | 6 Fälle | **nur Sonnet mit vollem Text**: terra zu dünn (2:10); Haiku nicht unterscheidbar (5:7), aber über 100 000 Token Eingabe → fünffacher Preis, ~56 ct$ und 12 min | ~45 ct$ / Sonnet-Batch ~23 ct$ |
| ganzes Semester (über 230 000 Zeichen, 16 S.) | 2 Fälle | **nur Sonnet mit vollem Text**: aus den Auswertungen (heutiger App-Weg) 0:4, terra 0:4 | ~76 ct$ / Sonnet-Batch ~38 ct$ |

**Folgerungen:** Lernzettel über mehrere Wochen und das ganze Semester funktionieren und müssen nicht auf eine Woche begrenzt werden. **Umgesetzt (02.12., `desktop/lib/study.js`):** Grenze von 220 000 auf 350 000 Zeichen angehoben (≈ 190 000 Token, passt auch über Claude Code), Weg über die Auswertungen gestrichen; darüber sagt die App „That's too much material for one sheet … Choose fewer weeks or files.“ Der spätere Server mit Sonnet (bis 1 Mio. Token zum gleichen Preis) kann die Grenze auf ~600 000 Zeichen heben. „Bis morgen früh“ nimmt Haiku nur, wenn die Eingabe unter ~95 000 Token liegt, sonst Sonnet im Batch. Die Credits zeigen die Größe ehrlich an (Lernzettel 1 Woche 9, 3–5 Wochen ~23, Semester ~38; nachts jeweils die Hälfte bzw. 1 bei Haiku).

### OpenAI gpt-6.1-terra für „sofort“ (Test 02.12., über die API, ~2,50 $)

terra zählt deutsches Material mit ~45 % weniger Token als Claude und denkt standardmäßig kaum. Gegen Sonnet 5.5 (high), faire Regel:

| Blatt | terra Standard | terra Denken „xhigh“ | Kosten sofort (Sonnet → terra) |
|---|---|---|---|
| Einseiter | 20:19, Fehler **2:12** → gleichwertig | – | 9 → **2,4 ct$**, 32 s |
| Klausur-Spickzettel | 4:6, Fehler 0:5 → offen | **6:4, Fehler 1:4 → gleichwertig** | 37 → **9,6 ct$**, ~2 min |
| Lernzettel | 3:9, Fehler 0:20 → dünner | 3:9, Fehler 3:18 → dünner | 17 → 3,7–6 ct$ |

- terra macht kaum Fehler, schreibt bei mehrseitigen Lernzetteln aber weniger tief als Sonnet; dort bleibt Sonnet.
- **Entschieden (02.12., Rayyan): terra kommt rein** für Spickzettel „sofort“, zusätzliche Einseiter „sofort“ und große Spickzettel „bis morgen früh“ (terra-Batch). Spickzettel „sofort“ mit terra (Denken xhigh): fleißiger Studi 1,68 € statt 2,17 € im Monat, Klausurmonat 2,33 € statt 3,57 € (`costs.mjs`, Szenario R3). Ein zusätzlicher Einseiter „sofort“ mit terra: 2,4 ct$.
- **Preis dafür:** zweiter Anbieter (Auftragsverarbeitungsvertrag, Datenschutzerklärung, EU-Verarbeitung nur über OpenAI-Vertrieb +10 %, eigene Überwachung). Ohne terra bleibt der günstige Weg „bis morgen früh“ mit Haiku (Spickzettel 10:0, ~3,5 ct$).
- Vorbehalt: 5 Spickzettel-Kurse sind wenig; vor dem Einsatz an mehr Kursen bestätigen.

**Mit oder ohne terra – KI-Kosten je Studi und Monat** (Plus-Regeln: 8 sofort, Rest „bis morgen früh“; Plus 8,99 € = 6,42 € netto):

| | ohne terra | mit terra |
|---|---|---|
| Durchschnitt (mäßig) | 1,47 € | 1,22 € |
| fleißig | 2,17 € | 1,68 € |
| fleißig im Klausurmonat | 3,33 € | 2,28 € |
| Maximum (100 Dateien, 6 Module, 8 Spickzettel sofort + 22 nachts) | 6,72 € (−0,30 €) | 3,37 € (+3,05 €) |
| Rest je Abonnent und Semester (Basis 2,99 / Plus 8,99, Simulation) | 14,02 € | 15,04 € |

Nachts laufen große Spickzettel (> 100 000 Token) ohne terra mit Sonnet im Batch (18 ct$), mit terra im terra-Batch (4,8 ct$); kleine immer mit Haiku (3,5 ct$).

## 6. Wartezeiten

| Was | Wie lange | Wartet der Studi? |
|---|---|---|
| Neue Folien/Blätter auswerten (Batch) | Rechenzeit 1–8 min, dazu Batch-Warteschlange: laut Anthropic meist unter 1 h, höchstens 24 h | nein, es ist da, wenn er lernen will |
| Wochen-Einseiter | nachts erzeugt | nein, morgens fertig |
| „Jetzt auswerten“ | ~25 s (Sonnet) | ja, mit Fortschritt |
| Lernzettel | 1–1,5 min (Sonnet) | ja, App bleibt bedienbar |
| Klausur-Spickzettel / Lernzettel | sofort 1–4 min (Sonnet) oder „bis morgen früh“ (Haiku, meist 15–60 min) | ja / nein |

Wer Folien am Vormittag bekommt und abends lernt, wartet nie. Wer direkt nach dem Hochladen lernen will, drückt „Jetzt“ (1 Credit).

## 7. Datenschutz

Stand der offiziellen Seiten am 01.12.2026. Keine Rechtsberatung, vor dem Start prüfen lassen.

- **Was rausgeht:** nur der Text der Datei und unsere Anweisung. Kein Uni-Passwort, keine Datei selbst, keine Mails. Eigene Abgaben werden nie ausgewertet (Abschnitt 3).
- **Anthropic direkt (unser Plan):** Anthropic trainiert nicht mit Kundendaten ([Commercial Terms](https://www.anthropic.com/legal/commercial-terms)); Ein- und Ausgaben werden spätestens nach 30 Tagen gelöscht ([Privacy Center](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)), Batch-Daten bis 29 Tage ([Batch](https://platform.claude.com/docs/en/build-with-claude/batch-processing)); Auftragsverarbeitung über das [DPA](https://www.anthropic.com/legal/data-processing-addendum) mit EU-Standardvertragsklauseln. **Verarbeitung nicht nur in der EU**: Es gibt nur „global“ und „us“ ([Data residency](https://platform.claude.com/docs/en/manage-claude/data-residency)). Muss in die Datenschutzerklärung (Empfänger Anthropic, Drittland USA, Standardvertragsklauseln).
- **Falls EU-Verarbeitung Pflicht wird** (z. B. eine Uni als Kunde): Claude über Google Cloud Vertex AI, Region „eu“, +10 % ([Preise](https://cloud.google.com/model-garden/partner-models/pricing)); Batch-Preise sind dort gelistet, ob Batch in „eu“ läuft, ist nicht bestätigt. Amazon Bedrock hat EU-Routing, aber **keinen Batch** für Haiku 5.5 / Sonnet 5.5 ([Modellkarte](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html)) → doppelter Preis. Beides ist ein anderer Auftragsverarbeiter.
- **Haiku-Falle:** Ab 100 000 Token Eingabe kostet Haiku 5.5 das Fünffache auf alles ([Preise](https://platform.claude.com/docs/en/about-claude/pricing)). Einzelne Dateien und Einseiter liegen darunter; Spickzettel bleiben deshalb bei Sonnet (kein Aufschlag).
- **Kennzeichnung:** Bei jedem KI-Ergebnis „Made with AI, check against your slides“; Settings → Privacy nennt Anthropic (gibt es schon). Ob der AI Act für Lernzettel mehr verlangt, prüfen lassen.

## 8. Qualität und Kosten im Betrieb verfolgen

Die Sorge „Mischbetrieb ist schwer nachzuverfolgen“ löst die Auftragstabelle: Jeder KI-Aufruf ist eine Zeile.

- **Tabelle `ai_jobs`** (Server, nur service_role): `id, user_id, kind` (file/help/week/sheet/exam), `file_sha, route` (welche Regel hat entschieden, z. B. `lecture→haiku-max`, `sheet→haiku-high`, `user-now→sonnet`, `retry→sonnet`), `model, effort, batch_id, status` (queued/sent/done/failed/retried), `input_tokens, output_tokens, cost_usd, seconds, created_at, done_at`. Kein Dateitext, kein Ergebnis (das liegt im Abgleich wie heute).
- **Auswertung im Supabase-Dashboard** (Ansichten wie bei der Statistik, `docs/telemetry.md`): Kosten je Tag × Modell × Art, Kosten je Nutzer im Monat (Ausreißer über 2 €), Anteil Wiederholungen, Wartezeit Batch (p50/p90). Nach 2–4 Wochen Beta echte Zahlen statt Schätzungen.
- **Qualität ohne Inhalte zu lesen:**
  1. Formprüfung bei jedem Ergebnis (Pflichtfelder, Seitenzahlen im Bereich, Kartenzahl): fällt sie durch, einmal automatisch mit Sonnet wiederholen.
  2. Daumen runter an Karte, Zusammenfassung und Lernzettel (Telemetrie-Ereignis `study.feedback` mit `kind` und `model`, nie Inhalt; nur mit Einwilligung). Steigt die Quote bei einer Regel, Regel ändern.
  3. Jede neue Modell- oder Anweisungsfassung läuft erst durch die Blindtests (`eval/study-models/`), beide Reihenfolgen, und erst dann in die App.
- **Schalter auf dem Server:** Modell und Aufwand je Art stehen in einer Konfigurationstabelle, nicht in der App. Neue Preise oder ein besseres Modell = eine Zeile ändern, kein App-Update.

## 9. Nächste Schritte

1. **Tests:** abgeschlossen. Vor dem nächsten Test die Richter-Lücke schließen.
2. **Server bauen:** Tabelle `ai_jobs` + Konfigurationstabelle, Funktion „Auftrag anlegen“ (prüft Plan, Credits, Fair Use), Batch abschicken/abholen per pg_cron, sofortige Aufrufe gestreamt, Ergebnisse in den Abgleich. Ersetzt `supabase/functions/ai`.
3. **App:** `askClaude` (Claude Code, nur Demo) durch Aufträge an den Server ersetzen; gleiche Anweisungen und Schemas (`buildFileRequest`, `study-sheet.js`); Credits und „bis morgen früh“ in der Oberfläche; Daumen runter.
4. **Beta 2–4 Wochen:** echte Kosten je Nutzer aus `ai_jobs`, dann Credits und Preis endgültig festlegen.
5. **Später testen:** Prompt-Caching bei mehreren Blättern zum selben Material. (Erledigt: Denkbudget für Haiku, 02.12. nicht übernommen; OpenAI terra für Spickzettel, übernommen.)

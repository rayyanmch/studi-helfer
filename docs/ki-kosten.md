# KI-Kosten für den bezahlten Plan (Hochrechnung)

> **Neuer Stand 02.12.: `docs/ki-konzept.md`** (Regeln je Dateiart mit Haiku 5.5 „high“/„max“ im Batch, gemessen an 40 Dateien; fleißig ~2,79 €/Monat, 4,99 € mit Credits). Die Zahlen unten (Sonnet für alle Dateien, Empfehlung 7,99 €) sind damit überholt.

Stand 2026-12-01. Grundlage: echte Größen aus Rayyans Semester (60 Datei-Zusammenfassungen, 30 Lernhilfen zu Übungsblättern, 15 Lernzettel), Preise von platform.claude.com (01.12.), EZB-Kurs 1 € = 1,0894 $. Keine Rechtsberatung, keine Steuerberatung.

## Annahmen

- Token: 2,6 Zeichen je Token (deutscher Text, neuer Tokenizer erzeugt ~30 % mehr Token als früher). Unsicherheit ±20 %; mit API-Schlüssel per `count_tokens` (kostenlos) nachmessen.
- Je Aufruf zusätzlich Anweisung + Schema: 2 000 Token (Datei), +6 000 Zeichen Kurs-Kontext (Lernhilfe), 6 000 Token (Lernzettel). 10 % Zuschlag für Wiederholungen.
- Datei-Auswertungen ohne Denk-Token; Lernzettel mit ~25 % Denk-Anteil (als Ausgabe berechnet).
- Preise je Million Token: Sonnet 5.5 2 $ / 10 $ (Batch 1 $ / 5 $), Haiku 5.5 0,10 $ / 0,50 $ (Batch 0,05 $ / 0,25 $, bis 100 000 Token Eingabe), Cache-Treffer 5 % des Eingabepreises.

## Kosten je Aktion (gemessen, Ø / Höchstwert)

| Aktion | Sonnet 5.5 sofort | Sonnet 5.5 Batch | Haiku 5.5 Batch |
|---|---|---|---|
| Zusammenfassung + Karten einer Datei | 4,2 / 7,6 ct$ | 2,1 / 3,8 ct$ | 0,10 / 0,19 ct$ |
| Lernhilfe zu einem Übungsblatt | 5,4 / 11,0 ct$ | 2,7 / 5,5 ct$ | 0,13 / 0,27 ct$ |
| Lernzettel (Sonnet, sofort) | 18,6 / 30,4 ct$ | | |
| Einseiter (Sonnet, sofort) | 8,4 / 8,8 ct$ | 4,2 (Batch) | |
| Klausur-Spickzettel (Sonnet, sofort) | 25,9 ct$ | | |

Lernzettel an der Obergrenze (220 000 Zeichen Material, 16 Seiten): ~41 ct$. Bei Lernzetteln macht die **Ausgabe** (Länge) den Großteil aus, nicht das Material.

## Monat eines Erstsemesters (5–6 Module)

„Durchschnitt“ = so aktiv wie Rayyan: 8 Vorlesungsdateien + 4 Übungsblätter pro Woche auswerten, 1 Lernzettel + 1 Einseiter pro Woche, 1 Klausur-Spickzettel pro Monat.

| | alles Sonnet sofort (heute) | Auswertung Sonnet-Batch | **Empfehlung** |
|---|---|---|---|
| Durchschnitt | 3,49 € | 2,40 € | **1,20 €** |
| ohne Grenzen (alles täglich) | 13,72 € | 11,53 € | durch Credits ≤ ~2 € |

**Empfehlung:** Datei-Zusammenfassungen, Karten und Lernhilfen mit **Haiku 5.5 per Batch** (über Nacht bzw. innerhalb einiger Stunden nach dem Abruf), Lernzettel und Spickzettel mit **Sonnet 5.5** (Qualität sichtbar), Wochen-Einseiter nachts per Batch. Haiku vorher an 15–20 echten Dateien gegen Sonnet blind vergleichen; reicht Haiku nicht, kostet der Durchschnitt mit Sonnet-Batch 2,23 € und Auswertungen brauchen dann ebenfalls Credits.

## Credits (Vorschlag)

- 1 Credit ≈ höchstens 5 ct$ API-Kosten. **+1 Credit pro Tag**, höchstens 7–14 aufsparen (Lernen kommt in Schüben: Wochenende, Klausurphase).
- Lernzettel 4–6 Credits je nach Materialmenge (wird im Baukasten vorher angezeigt), Klausur-Spickzettel 6–8, zusätzlicher Einseiter 2. Datei-Zusammenfassungen und Lernhilfen frei bis 150 Dateien/Monat (Fair Use). Ein Wochen-Einseiter frei.
- Höchstfall: 30 Credits (1,50 $) + Wochen-Einseiter (0,19 $) + 150 Dateien Haiku (0,41 $) = 2,10 $ ≈ **1,93 €** pro Monat. Wer Credits aufspart, kann in einem einzelnen Monat etwas mehr verbrauchen, über zwei Monate gemittelt bleibt es darunter.
- Durchschnitt braucht ~21 Credits im Monat (bequem unter 30).

## Einnahmen und Rest

- 5 € im App Store: −19 % USt → 4,20 €, −15 % Apple (Small Business) → **3,57 € netto**. Mac-Verkauf direkt (z. B. Paddle) ähnlich. Bei 1,20 € KI im Schnitt bleiben ~2,37 € (Supabase < 1 ct je Nutzer); im Höchstfall ~1,60 €. Steuern, Rückerstattungen und Testphase davon abziehen.

## Andere Anbieter (Preisvergleich 01.12.)

Frage: Wären andere Modelle billiger? Preise von den offiziellen Seiten (Anthropic, Google AI Studio, OpenAI, Mistral) am 01.12.; Lernzettel gemessen an Rayyans 4 echten Lernzetteln (Ø 28 400 Token rein, 11 700 raus inkl. Denken).

- **Über 95 % der 1,20 € sind Sonnet-Blätter** (Lernzettel, Einseiter, Spickzettel). Datei-Auswertungen mit Haiku kosten ~5 ct im Monat; dort ist nichts mehr zu holen.
- **Haiku 5.5 (0,10 $ / 0,50 $) ist schon das untere Ende des Marktes.** Gleich teuer: OpenAI gpt-6-luna. Billiger je Token nur ältere Modelle (gpt-5-nano, Gemini 2.5 Flash-Lite), Ersparnis Bruchteile eines Cents. Googles aktuelles Flash-Lite (3.5) kostet 3×/5× so viel wie Haiku.
- **Ein Lernzettel kostet:** Sonnet 5.5 19 ct$ (OpenAI gpt-6.2-sol gleich), Gemini 3.8 Flash 7 ct$ (bis 31.12., ab 2027 14 ct$), Gemini 3.5 Flash-Lite 4 ct$, Mistral Large 3,5 ct$, **Haiku 5.5 1 ct$**. Andere Tokenizer zählen deutschen Text evtl. bis ~25 % sparsamer, an der Reihenfolge ändert das nichts.
- **Monat, wenn die Blätter wechseln** (Dateien bleiben Haiku): Haiku 5.5 **0,11 €**, Mistral Large 0,26 €, Gemini Flash 0,48 € (ab 2027 0,91 €), heute 1,19 €.
- **Folge:** Der größte Hebel ist nicht der Anbieter, sondern ob Haiku 5.5 auch gute Lernzettel schreibt. Billigster Weg ohne zweiten Anbieter. Erst wenn Haiku bei Diagrammen/Mathe/Verbindungen zu schwach ist, lohnt ein Blindtest mit Mistral Large oder Gemini Flash als Mittelweg.
- **Nicht in Frage:** DeepSeek (Daten in China), Gemini-Gratisstufe (Google nutzt die Daten), eigene GPU-Server (Fixkosten erst bei Tausenden aktiven Nutzern günstiger). Ein zweiter Anbieter heißt zweiter Auftragsverarbeitungsvertrag, eigene Prompts und Schema-Tests.

## Was die Zahlen verschieben kann

- Echte Nutzer sind meist weniger aktiv als Rayyan → Durchschnitt eher niedriger.
- Token-Verhältnis ±20 % → Durchschnitt 0,96–1,44 €.
- Preisänderungen bei Anthropic; deshalb Limits serverseitig einstellbar halten und echten Verbrauch je Nutzer aus `ai_usage` nach 2–4 Wochen Beta nachrechnen.
- Logo auf den PDFs kostet **keine** KI-Kosten (wird lokal beim Drucken eingesetzt).

Rechenweg: Messskript und Rechner lagen im Scratchpad der Sitzung vom 01.12.; Messung = Textlänge der ausgewerteten Dateien (Eingabe) und Länge der gespeicherten Ergebnisse (Ausgabe).

## Messung 01.12. nachts: Haiku gegen Sonnet (eval/study-models)

20 echte Dateien, App-Anweisungen, blinder Richter Opus 5.5 (Bericht: `.claude/hillclimb/study-models/report.html`, nur lokal).

- **Haiku 5.5 fällt durch:** gleich gut oder besser nur in 5 von 20 Fällen (25 %, ±19 Punkte), schlechter in 15; inhaltliche Fehler Haiku 19, Sonnet 16. Zusammenfassungen 1/10, Mathe-Zusammenfassungen 0/3, Lernhilfen 4/7. Typische Haiku-Fehler: falsche Zuordnungen (BusyIcons, Radiant-Formel), weniger Prüfungsstoff, wirre Karten. **Entscheidung: Datei-Auswertung bleibt bei Sonnet 5.5.**
- **Gemessener Verbrauch (über Claude Code):** Sonnet je Datei Ø 10 400 Token rein, 4 000 raus → 6,7 ct$ sofort, **3,4 ct$ per Batch** (Schätzung oben: 2,1 ct$; die Ausgabe hat ~1,8 Zeichen je Token, vermutlich inkl. Denk-Token). Haiku 0,5 ct$, aber zu schlecht.
- **Neu gerechnet (Sonnet überall, Dateien per Batch):** aktiver Nutzer wie Rayyan (52 Dateien, 4,3 Lernzettel, 4,3 Einseiter, 1 Spickzettel im Monat) **≈ 2,98 €**, halb so aktiv ≈ 1,56 €. Das Ziel „5 € Abo, höchstens 2 € KI“ hält also für mäßige Nutzer, nicht für sehr aktive.
- **Möglichkeiten:** (a) 4,99 € mit Credits, die bei 2 € deckeln → sehr Aktive bekommen ~⅔ ihrer heutigen Nutzung; (b) 5,99–6,99 € (netto 4,28–4,99 €), Deckel bei ~3 €; (c) erst messen, ob Sonnet **ohne Denken** und mit etwas kürzerer Ausgabe gleich gut bleibt (Datei-Kosten vermutlich −30 % → aktiver Nutzer ~2,50 €). Empfehlung: (c) zuerst, dann zwischen (a) und (b) mit echten Zahlen entscheiden.

## Probe „ohne Denken“ und aktualisierte Empfehlung (01.12. nachts)

- **Denken abschalten bringt kaum etwas:** Probe an einer Datei (Standard / Denken aus / Aufwand niedrig: 2 637 / 2 884 / 2 466 Ausgabe-Token) und Schätzung über alle 20 Fälle: Sonnet denkt bei Zusammenfassungen wenig, ohne Denken sparen wir nur **~6 % je Datei**. Großer Durchlauf deshalb nicht gemacht. Kostentreiber ist der Inhalt selbst (Karten, Begriffe, Kernpunkte).
- **Gemessene Verhältnisse:** Eingabe 1,82 Zeichen je Token (PDF-Text mit Seitenmarken) plus ~2 500 Token fester Anteil über Claude Code, Ausgabe ~2,0 Zeichen je Token (deutsches JSON; Mathe mit LaTeX ~1,7).
- **Kosten je Aktion (Sonnet 5.5, gemessen bzw. damit kalibriert):** Datei 3,4 ct$ (Batch), Lernzettel ~21 ct$, Einseiter ~11 ct$ (Batch ~5 ct$), Klausur-Spickzettel ~34 ct$.

**Credits (ersetzt den Vorschlag oben):**
- **2 Credits pro Tag**, aufsparen bis 30. 1 Credit ≈ eine Datei-Auswertung (3,4 ct$).
- Datei-Zusammenfassung oder Lernhilfe 1 Credit (nachts per Batch; sofort 2), Lernzettel 6 (viel Material 8), Einseiter 3 (automatischer Wochen-Einseiter nachts 2), Klausur-Spickzettel 10.
- **Höchstkosten je Abo: 60 Credits ≈ 1,87 € im Monat** (Ziel ≤ 2 € erfüllt). Ein mäßiger Nutzer braucht ~52–56 Credits und kommt aus. Ein sehr aktiver wie Rayyan bräuchte ~100.
- **Credit-Paket** für Klausurphasen: 30 Credits für 1,99 € (Kosten höchstens 0,94 €, netto nach USt/Apple 1,42 €). So zahlen die Vielnutzer mehr, der Grundpreis bleibt 4,99 €.

## Der fleißige Studi (01.12.)

Rayyan nutzt die App selbst nicht regelmäßig; die Zahlen oben „wie Rayyan“ sind Testverbrauch. Maßstab ist deshalb dieses Profil: **5 Module, je Modul und Woche ein Merkzettel, Karteikarten zu allen Folien und Übungsblättern (~54 Dateien im Monat), 2 Klausur-Spickzettel im Monat (Klausurmonat 5).**

| Merkzettel ist … | KI im Monat (Klausurmonat) | Ø Semester | Preis bei KI ≤ 65 % / ≤ 50 % des Nettoerlöses |
|---|---|---|---|
| Einseiter, nachts fertig (Batch) | 3,36 € (4,28 €) | 3,67 € | 7,90 € / 10,27 € |
| Einseiter, sofort | 4,43 € (5,36 €) | 4,74 € | 10,22 € / 13,28 € |
| mehrseitiger Lernzettel, nachts | 4,41 € (5,34 €) | 4,72 € | 10,17 € / 13,22 € |
| mehrseitiger Lernzettel, sofort | 6,50 € (7,42 €) | 6,81 € | 14,67 € / 19,07 € |

- Netto aus dem App Store = Preis / 1,19 × 0,85. Mit 4,99 € macht der fleißige Studi (Einseiter nachts) **Verlust** (−0,10 €), mit 7,99 € bleiben 2,04 € (KI 64 %), mit 9,99 € 3,47 € (KI 51 %). Semester 49,99 € ≈ 62 %, Jahr 79,99 € ≈ 77 % (Jahresrabatte vertragen sich schlecht mit Kosten pro Nutzung).
- **Die Produktentscheidung wiegt mehr als der Preis:** Der wöchentliche Merkzettel als Einseiter, der nachts entsteht, kostet halb so viel wie ein mehrseitiger Lernzettel auf Knopfdruck. Mehrseitige Lernzettel deshalb über Credits.
- Weitere Hebel (noch messen): Merkzettel aus den gespeicherten Auswertungen statt aus dem ganzen Dateitext (Eingabe ~−65 %, Einseiter ~3 statt 5 ct$), Lösungen/Begleittexte nicht automatisch auswerten (~−0,30 €).
- Vergleich: StudySmarter/Vaia Premium 9,99 € im Monat (DE-App-Store, Stand 2025), Studo Pro 4,99 € (ohne KI-Erzeugung).
- **Empfehlung:** 7,99 € im Monat oder 49,99 € pro Semester; automatisch Karteikarten zu allen Dateien und je Modul ein Einseiter pro Woche (nachts), Spickzettel und mehrseitige Lernzettel über Credits, Credit-Pakete für Klausurphasen. Weniger fleißige Nutzer bringen deutlich mehr Rest.

## Andere Anbieter (Preise von den offiziellen Seiten, 01.12.2026)

Gerechnet mit unserem gemessenen Verbrauch (Datei 10 400 Token rein / 4 000 raus; Einseiter 33 500 / 3 000; Spickzettel 120 000 / 6 500), Dateien und Wochen-Einseiter per Batch. Andere Tokenizer zählen deutschen Text eher mit weniger Token als Claude → ihre Kosten eher etwas niedriger.

| Modell | Preis je 1 M Token (rein/raus) | je Datei (Batch) | fleißiger Studi/Monat | Einordnung |
|---|---|---|---|---|
| Claude Sonnet 5.5 (heute) | 2,00 / 10,00 $ | 3,4 ct$ | 3,34 € | Qualität bekannt gut |
| Claude Haiku 5.5 | 0,10 / 0,50 $ | 0,2 ct$ | 0,17 € | im Blindtest durchgefallen |
| **Mistral Large 4** (Frankreich, EU) | 0,70 / 2,10 $ | 0,9 ct$ | **0,95 €** | großes Modell, EU-Anbieter, Batch −50 % |
| Mistral Small 4 (EU) | 0,15 / 0,60 $ | 0,2 ct$ | 0,23 € | kleines Modell (Haiku-Klasse) |
| Gemini 3.8 Flash | 0,75 / 3,75 $, **ab 1.1.2027 1,50 / 7,50 $** | 1,3 → 2,5 ct$ | 1,25 → 2,50 € | Preis verdoppelt sich im Januar |
| Gemini 3.5 Flash-Lite | 0,30 / 2,50 $ | 0,7 ct$ | 0,66 € | Lite-Klasse |
| OpenAI gpt-6.2-sol | 2,00 / 10,00 $ | 3,4 ct$ | 3,34 € | kein Preisvorteil |
| OpenAI gpt-5.6-luna / gpt-6-luna | 0,20 / 1,20 $ bzw. 0,10 / 0,50 $ | 0,2–0,4 ct$ | 0,17–0,36 € | kleine Modelle |
| DeepSeek V4 Pro (nachts) | 0,66 / 1,98 $ (tagsüber doppelt) | 1,6 ct$ | 1,61 € | Anbieter in China → Datenschutz (s. u.) |

- **Datenschutz:** Mistral ist EU-Anbieter (Daten in der EU, AV-Vertrag) und passt am besten zur Datenschutzerklärung. Google: bezahlter Tarif nutzt Inhalte nicht zum Training (kostenloser schon! → für Kursmaterial nur bezahlt); EU-Verarbeitung über Vertex AI. OpenAI: regionale Verarbeitung +10 %. DeepSeek: Server und Firma in China, kein Angemessenheitsbeschluss, mehrere EU-Datenschutzbehörden sind dagegen vorgegangen → nicht nutzen (höchstens offene Gewichte bei einem EU-Hoster).
- **Qualität:** Die kleinen Modelle (Haiku-, Small-, Lite-, Luna-Klasse) sind sehr billig, Haiku hat aber gezeigt, dass diese Klasse bei Zusammenfassungen und Mathe zu viele Fehler macht. Realistische Kandidaten sind große Modelle zu Mittelklassepreisen: **Mistral Large 4** (3,5× billiger als Sonnet) und Gemini 3.8 Flash (ab Januar nur noch 25 % billiger).
- **Nächster Schritt:** derselbe Blindtest (20 Dateien, gleiche Anweisungen, Opus-Richter über das Claude-Abo) mit Mistral Large 4, optional Gemini 3.8 Flash. Braucht API-Schlüssel bei Mistral (und Google, bezahlter Tarif); Kosten des Tests unter 1 $.

### Qwen (Alibaba, offene Gewichte)

Preise aus Vergleichsseiten (Alibaba-Seite nicht direkt gelesen), Stand Nov./Dez. 2026:

| Variante | Preis je 1 M Token | je Datei | fleißiger Studi/Monat |
|---|---|---|---|
| Qwen3.8-Max über Alibaba (Singapur) | 2,00 / 6,00 $ | 4,9 ct$ | 4,87 € (ohne Batch teurer als Sonnet) |
| Qwen3.7-Plus über Alibaba (Singapur) | 0,40 / 1,60 $ | 1,2 ct$ | 1,09 € |
| Qwen3.8-Flash über Alibaba (Singapur) | 0,15 / 0,47 $ | 0,4 ct$ | 0,37 € (kleine Klasse) |
| **Qwen3.5-397B bei OVHcloud (Frankreich)** | 0,60 / 3,60 €, Batch −50 % | 1,2 ct$ | **1,19 €** |
| Qwen 3.8 27B bei IONOS (Deutschland) | 0,40 / 2,70 € | 1,8 ct$ | 1,55 € (mittlere Größe) |

- **Vorteil offener Gewichte:** Qwen läuft auch bei EU-Hostern (IONOS in Deutschland, OVHcloud/Scaleway in Frankreich). Dann bleiben die Daten in der EU, und wir sind nicht an Alibaba gebunden. Alibabas eigene API läuft für Europa über Singapur (kein Angemessenheitsbeschluss, chinesischer Konzern) → für Ordo lieber EU-Hoster.
- **Qualität:** Das große Qwen (397B, Mixture-of-Experts) gehört in die Klasse von Mistral Large 4; Deutsch ist bei Qwen erfahrungsgemäß etwas schwächer als bei europäischen Modellen. 27B ist eine mittlere Größe, bei Haiku-ähnlichem Risiko.
- **Blindtest-Kandidaten danach:** Mistral Large 4 (EU, ~0,95 €) und Qwen3.5-397B bei OVHcloud (EU, ~1,19 €).

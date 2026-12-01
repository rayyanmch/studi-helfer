# KI-Kosten für den bezahlten Plan (Hochrechnung)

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

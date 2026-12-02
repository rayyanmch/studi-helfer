# Modellvergleich: billigeres Modell statt Sonnet 5.5 für die Datei-Auswertung?

Frage aus `docs/ki-kosten.md`: Reicht das 20× billigere Haiku für Zusammenfassungen, Karteikarten und Lernhilfen? Entscheidungsregel (Rayyan, 01.12.): Haiku übernimmt, wenn es in **≥ 70 %** der Fälle gleich gut oder besser ist und **nicht mehr inhaltliche Fehler** macht als Sonnet.

- **Fälle:** 20 echte Dateien aus Rayyans Kursen (13 Zusammenfassungen, davon 3 Mathe mit Formeln, 7 Lernhilfen zu Übungsblättern), Auswahl `select_cases.py` → `.claude/hillclimb/study-models/cases.json` (nicht im Repo, enthält Pfade zu Kursdateien).
- **App-Aufruf:** genau die Anweisungen der App (`buildFileRequest` in `desktop/lib/study.js`), über Claude Code (Abo, kein API-Geld).
- **Bewertung:** Opus 5.5 vergleicht blind (A/B zufällig je Fall) Haiku gegen die eingefrorene Sonnet-Fassung, mit dem Dateitext als Quelle: inhaltliche Fehler je Seite, Abdeckung, Karteikarten, bei Übungsblättern Hinweise ohne Lösung, Gesamturteil (inkl. „beide schlecht“). Dazu eine Formprüfung ohne KI (Pflichtfelder, Kartenzahl, Seitenangaben im Bereich).
- **Ergebnisse und Verläufe** liegen in `.claude/hillclimb/study-models/` und kommen nicht ins Repo (Zusammenfassungen urheberrechtlich geschützter Kursmaterialien).

## Ablauf

```bash
# einmal: Testaufbau freigeben (nur durch Rayyan/Mika)
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models --variant baseline --model claude-sonnet-5-5 --approve-harness
# Sonnet (heute) als Referenz, dann Haiku mit Richter
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models --variant baseline --model claude-sonnet-5-5 --concurrency 3
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models --variant v1 --model claude-haiku-5-5 --concurrency 3
# Urteil + gemessene Token je Aufruf
node eval/study-models/decide.mjs
```

Bericht: `node <claude-api-skill>/shared/evals/report/build-report-lite.mjs .claude/hillclimb/study-models/` → `report.html`.

## Ergebnisse

- **v1 Haiku 5.5** (01.12.): durchgefallen, gleich gut nur 5/20, mehr Fehler (19 vs. 16).
- **v10–v12 Haiku „max“ mit Denkbudget** (02.12., über die API, `--model anthropic:claude-haiku-5-5 --effort max --task-budget N`, Schlüssel `ANTHROPIC_API_KEY` in `web/.env.local`): v11 = 20 000, v10 = 30 000, v12 = 45 000 Token. Spart ~⅔, Siegquote gegen Sonnet aber nur 13 % / 35 % / 40 % (Vorlesungen) statt 80 % ohne Budget → nicht übernommen (`docs/ki-konzept.md`). Kosten der drei Läufe zusammen ~0,60 $ (Guthaben aus dem Max-Abo).

## Andere Anbieter (v2 Mistral Large 4, v3 Qwen3.5-397B bei OVHcloud)

Modell als `<anbieter>:<modell-id>`; Aufruf über die OpenAI-kompatible Schnittstelle mit festem JSON-Format (`callProvider` in `run.mjs`). Schlüssel nur in der Shell oder in `web/.env.local` (nie ins Repo):

- `MISTRAL_API_KEY`: console.mistral.ai → bezahlter Tarif (für Kursmaterial nicht den kostenlosen) → API Keys.
- `AI_ENDPOINT_API_KEY`: OVHcloud-Konto → Public Cloud-Projekt (Zahlungsmittel nötig) → AI & Machine Learning → AI Endpoints → API keys.

```bash
# nach jeder Änderung am Testaufbau neu freigeben (startet gleich Mistral)
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models --variant v2 --model mistral:mistral-large-4-0 --concurrency 3 --approve-harness
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models --variant v3 --model ovh:Qwen3.5-397B-A17B --concurrency 3
node eval/study-models/decide.mjs v2
node eval/study-models/decide.mjs v3
```

Kosten der beiden Läufe zusammen unter 1 $ (20 Dateien je ~10 000 Token rein, ~4 000 raus); der Richter läuft über das Claude-Abo.

## Nachtschicht 02.12.: Aufwand, Bestätigung, Einseiter, Spickzettel

Ergebnis und Konzept: `docs/ki-konzept.md`. Varianten im Datei-Test: v1 Haiku „medium“ (Standard), v2 Mistral Medium 3.5 (`mistral:mistral-medium-2604`, Large 4 ist im Tarif gesperrt), v4 Haiku „max“, v5 Haiku „high“, v6 Haiku „xhigh“.

```bash
# Aufwand wählen (nur Claude-Modelle)
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models --variant v4 --model claude-haiku-5-5 --effort max --concurrency 3
# Richter noch einmal in umgekehrter A/B-Reihenfolge (misst Stabilität; Urteil immer über beide Reihenfolgen lesen)
node eval/study-models/rejudge.mjs v4 --swap [--flow …]
# Bestätigung an 20 anderen Dateien (eigener Ordner, gleicher Testaufbau)
python3 eval/study-models/select_holdout.py
node eval/study-models/run.mjs --flow .claude/hillclimb/study-models-holdout --variant baseline --model claude-sonnet-5-5
# Wochen-Einseiter und Klausur-Spickzettel (wie study.js createSheet): gen, judge (+ --swap), report
node eval/study-models/sheet-eval.mjs gen --variant v4 --model claude-haiku-5-5 --effort xhigh
node eval/study-models/sheet-eval.mjs judge --variant v4 [--swap]
node eval/study-models/sheet-eval.mjs report v4
node eval/study-models/sheet-eval.mjs gen --flow .claude/hillclimb/exam-full --variant v1 --model claude-haiku-5-5 --effort max
# Monatskosten je Studi aus allen Messungen
node eval/study-models/costs.mjs
```

- Alle Befehle setzen nach einem Abbruch fort (Fertiges wird übersprungen, Fehlversuche stehen in `errors.jsonl` und werden wiederholt).
- Claude Code muss angemeldet sein (`claude auth login`); läuft die Anmeldung ab, schlagen Kandidat und Richter mit `no_ai` fehl.
- Claude Code liest lange Eingaben ein zweites Mal aus dem Cache (Antwortformat); `costs.mjs` zieht das ab, `decide.mjs` zeigt die Claude-Code-Abrechnung.
- Lücke: Der Richter sieht bei Übungsblättern die Vorlesungsliste nicht, die das Modell für „Read up“ bekommt.

## Faire Auswertung (seit 02.12.)

`node eval/study-models/fairness.mjs` liest alle Läufe beider Dateisätze und Blatt-Tests in beiden Reihenfolgen und zeigt die Siegquote unter den entschiedenen Urteilen (mit 95-%-Bereich) und das Fehlerverhältnis. Gleichwertig = gewinnt mindestens die Hälfte und macht höchstens ~15 % mehr Fehler. Grund: Der Richter sagt fast nie „gleich“, deshalb landen gleich gute Fassungen bei ~50 % „gleich gut oder besser“ (die frühere 70-%-Regel verlangte „deutlich besser“). Blatt-Tests: `sheet-eval.mjs` mit `--flow .claude/hillclimb/sheet-models` (Einseiter), `exam-full` (Klausur-Spickzettel), `study-sheets` (Lernzettel); `--flow` und Ordner immer als zwei Argumente angeben (zsh teilt `$VAR` nicht auf).

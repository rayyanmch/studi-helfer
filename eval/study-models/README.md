# Modellvergleich: Haiku 5.5 statt Sonnet 5.5 für die Datei-Auswertung?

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

# Paritätstest Node ↔ Python

Auf dem iPad gibt es kein Node. Dort beantwortet `services/ilias-sync/studi_sync/appapi` (Python) die Aufrufe von `window.studi`, die auf dem Mac Electron (`desktop/main.js`, `desktop/lib/*.js`) beantwortet. **Node ist die Quelle der Wahrheit.** Dieser Test ruft beide auf denselben Daten auf und vergleicht das JSON.

```bash
bash mobile/parity/run.sh                  # alles außer ILIAS (ca. 5 s)
PARITY_LIVE=1 bash mobile/parity/run.sh    # zusätzlich listCourses einmal echt bei ILIAS (Passwort aus dem Schlüsselbund)
PARITY_PY=/usr/local/bin/python3.14 bash mobile/parity/run.sh   # Python-Seite mit 3.14 wie auf dem iPad (ohne requests scheitert nur „kalender“)
```

`PARITY_KEEP=1` lässt die Kopien liegen, `PARITY_VERBOSE=1` zeigt stderr, `PARITY_DATA=<Ordner>` nimmt einen anderen Datenordner als Vorlage.

**Nur Kopien:** Der Datenordner wird per rsync in einen Temp-Ordner kopiert, `~/Uni` für die schreibenden Tests als APFS-Klon (`cp -c`, kostet keinen Platz). Das echte `~/Uni` wird nur gelesen, der echte Datenordner nie verändert.

## Was verglichen wird

- **lesen:** getFiles, getDeadlines, getCustomEvents, getDoneDeadlines, getCalendars, Module, auf vier Datenständen (echte Kopie; „reich“ mit ausgedachten KI-Fristen, Kalender-Terminen, Erledigt, Doppelten; leer; Kurs ohne Ordner).
- **rein:** `modules.js` (Titel zerlegen, Kurznamen, Module bilden, Art und Nummer jeder Datei, Termine zuordnen), `schedule.js` (Stundenplan an 8 Stichtagen, echte und ausgedachte Orga-Daten, Vorlesungszeit, Feiertage), `uni-dates.js` und das Sortieren wie `localeCompare` (echte Dateinamen und Pfade, ausgedachte Sonderfälle).
- **einrichten:** listCourses mit einer Kursliste wie vom Helfer, mit und ohne gespeicherte Auswahl.
- **schreiben:** je Szenario zwei Klone, Node-Funktionen auf dem einen, Python auf dem anderen; danach Rückgaben, `config.json`, `custom-events.json`, `deadlines-done.json`, `seen.json`, `calendar-events.json`, `schedule-set` und der Ordnerbaum im Ziel. Szenarien: gesehen, erledigt, Wahltermine, eigene Termine/Ausblenden, Farbe, Umbenennen (mit Ordner-Umzug und Kollision), Umbenennen während eines Abrufs, Einrichtung (auch das erste Mal), Kalender-Abo (über einen lokalen Webserver mit erzeugter .ics), Testdateien für Datum, Größe, Rundung, versteckte Dateien, Links und Doppelte.

Zeitstempel aus `Date.now()` werden vor dem Vergleich zu `<NOW_MS>` / `<NOW_S>`, die Pfade der Klone zu `<ROOT>`. Sonst muss alles exakt gleich sein, auch Reihenfolge der Schlüssel und int/float.

- **Abgleich + Study** (`sync_parity.py`, läuft danach automatisch): `window.studi.sync` (desktop/lib/sync-files.js ↔ appapi/syncfiles.py) und Study ohne KI (desktop/lib/study.js ↔ appapi/study.py) auf **ausgedachten** Daten in einem Temp-Ordner: Marken, Lesen, `patch` auf allen Wegen (Säubern, abgelehnte Wege, Aufräumen, Folgen wie Ordner-Umzug und Kalender holen), Lernzettel-PDFs hoch-/herunterladen über einen lokalen Webserver, Karten lernen, Statistik mit anderen Geräten, Glossar, Lernzettel. Verglichen werden Rückgaben, alle Abgleich-Dateien (über die Marke auch bytegleich), `study/hashes.json` und der Uni-Ordner. Kalender holen ist im Test ersetzt, nichts geht ins Netz.

## Dateien

- `run.sh` startet `parity.py` mit der venv aus `services/ilias-sync`.
- `parity.py`: Kopien anlegen, Eingaben und Szenarien bauen, vergleichen, Zusammenfassung.
- `node_dump.js` / `py_dump.py`: die beiden Seiten. Was in `main.js` steht (listCourses, saveSetup, addCalendar), ist in `node_dump.js` nachgebaut, weil `main.js` Electron braucht. `py_dump.py` geht über `appapi.call()` wie die native Schicht.
- `sync_parity.py` / `sync_node.js` / `sync_py.py`: Abgleich + Study wie oben (gleicher Aufbau: Schritte als `[Methode, Argumente]`).
- `gen_collation.js` erzeugt die Sortiertabellen in `appapi/jscompat.py` aus ICU. Nur nötig, wenn „rein/collation“ nach einem Node-Update abweicht.
- `session_test.py` gehört zu `appapi/session.py` (Anmeldung, Abruf), eigener Aufruf siehe dort.

## Wenn etwas abweicht

Erst prüfen, ob sich `desktop/` geändert hat: Dann den Python-Port in `appapi/` nachziehen, nicht den Test. Bei neuen Feldern in den Daten neue Fälle in `parity.py` ergänzen.

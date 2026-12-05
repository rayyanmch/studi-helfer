# Moodle für Ordo: Stand

Gedächtnis des Loops „Moodle“ (Anweisung: `docs/moodle/LOOP.md`). Der Loop liest diese Datei zu Beginn jeder Runde und aktualisiert sie am Ende. Haken nur mit Beleg (Befehl + Ausgabe-Auszug im Rundenprotokoll).

## Ergebnis

Noch nicht fertig. Hier steht am Ende die Zusammenfassung für Rayyan und Mika.

## Aktuelle Runde

- Letzte Runde: 2026-12-05 19:06 (Start)
- Runde: 0 (Ausgangslage)
- Ziel: Einrichtung im Klon, Momentaufnahmen, volle Regression als Ausgangslage, Eintrag „In Arbeit“.
- Abnahme: Ausgangslage unten eingetragen (je Prüfung Ergebnis), Eintrag in NOTIZEN.md gepusht.
- Testbefehl: volle Regression aus LOOP.md („Werkzeuge und Befehle“).

## Ausgangslage (Runde 0)

Ergebnis der vollen Regression vor der ersten Änderung. „Grün“ heißt später: keine neuen Rückschritte gegenüber dieser Liste.

- (wird in Runde 0 eingetragen)

## Meilensteine

### M0 Grundlagen und Test-Moodle

- [ ] Runde 0 erledigt: Einrichtung im Klon, Momentaufnahmen (`uni-snapshot`, `data-snapshot`), Ausgangslage oben eingetragen, Eintrag unter „In Arbeit“ in NOTIZEN.md gepusht.
- [ ] `docs/moodle/README.md`: Architektur (Zielbild aus LOOP.md, ausgearbeitet), Test-Moodle aufsetzen, Schalter, Abschnitt „Quellen“.
- [ ] Test-Moodle 4.5 LTS läuft reproduzierbar per Skript im Repo (`COMPOSE_PROJECT_NAME=ordo-moodle`), Web-Services und Mobile-Dienst an, Zeitzone Europe/Berlin, deutsches Sprachpaket; Testnutzer `student1` holt per `login/token.php` ein Token. Beleg: Aufruf mit gekürztem Token.
- [ ] Testdaten per eigenem Skript (nur ausgedacht), dazu `manifest.json` mit erwarteten Pfaden, Größen und Fristen:
  - mindestens 3 Kurse: aktuelles Semester im Wochenformat, aktuelles Semester im Themenformat mit „Woche 1 …“, altes Semester;
  - Abschnitte mit Folien-PDFs, Ordner mit Unterordnern, gleiche Dateinamen in zwei Abschnitten, Umlaute und Sonderzeichen in Namen, ein Name mit `..` oder `/`, eine große Datei;
  - Aufgaben mit Blatt als Anhang und Abgabefrist: eine davon von `student1` abgegeben, eine mit Abgabe bis Mitternacht, eine mit persönlicher Verlängerung;
  - Test mit Schließdatum, Buch, Textseite, Link, versteckter Abschnitt, Aktivität mit Voraussetzung, Kurs-Termin „Klausur“, mehrsprachiger Name (`multilang`), Ankündigung im Nachrichtenforum, Orga-Folie mit Wochenterminen.
- [ ] Aufnahme-Skript für Fixtures (Token entfernt) und Testgerüst: `tests/__init__.py` mit Datenordner-Schutz, Schlüsselbund im Speicher, Netzsperre; Tests schlagen fehl, wenn `MOODLE_TEST_URL` gesetzt und nicht erreichbar ist.

### M1 Python-Client (noch nicht eingebunden)

- [ ] Verbindung: öffentliche Konfiguration, Token per Passwort, `core_webservice_get_site_info`, alle Aufrufe mit `moodlewssettingfilter=true` und `moodlewssettingfileurl=true`. Fehler als `AppError` mit festen Codes (mindestens `wrong_password`, `unreachable`, `mobile_disabled`, `maintenance`, `token_invalid`) und kurzen englischen Texten im Stil von `common.py`.
- [ ] Kursliste in der Form von `list_courses()` (`id` = `mdl-<id>`, `kind`, `refId`, `title`, `semester` current/past/unknown, `suggested`, `parent`), Semester aus Moodles Einteilung (laufend/vergangen) statt nur aus dem Titel.
- [ ] Abruf je Kurs nach `<targetDir>/<Kursordner>/<Abschnitt>/[Ordner/]Datei`:
  - neu/geändert über `timemodified` + Größe (eigener Stand je Kurs im Datenordner);
  - alte Fassung vor dem Überschreiben nach `versions/`;
  - Aufgaben-Anhänge mit; gelöschte Dateien bleiben lokal;
  - Abbrechen per Flag (auch im selben Prozess), Fortschritt je Kurs, 2 Downloads parallel, Daten für die Restzeit wie bei ILIAS.
- [ ] Ergebnis eines Laufs im selben Format wie ein `runs.jsonl`-Eintrag (`record` in `sync.py`), `added[].path` relativ zum Kursordner in der Unicode-Form der Platte.
- [ ] Tests gegen das Test-Moodle und `manifest.json`: erster Lauf = Manifest; zweiter Lauf lädt nichts neu; geänderte Datei → `changed` + Sicherung; Pfad-Ausbruch-Fälle; Token taucht in keinem Log auf; `skipped=0`.

### M2 Fristen

- [ ] Abgaben, Tests und Kurs-Termine → Einträge in der Form von `deadlines.py`: `date`, `time` (`"by HH:MM"`, `"HH:MM"`, `"all day"`, `"by midnight"` am Vortag), `kind` abgabe/klausur/termin, `category`, `url`, Id per `deadline_id`. Klausur-Erkennung mit derselben Regel wie bei ILIAS. Eigene Datei (Vorschlag `moodle-deadlines.json`), ILIAS-Fristen bleiben unberührt.
- [ ] Abgegeben → erledigt (Weg festlegen und begründen, ohne Handgesetztes in `deadlines-done.json` zu überschreiben).
- [ ] `getDeadlines()` in `backend.js` und der Python-Port lesen die Moodle-Datei als weitere Quelle; Parität grün; Fristen = Manifest.

### M3 Einbindung hinter Schalter

- [ ] **Zuerst:** Golden-Test für den ILIAS-Abruf auf dem Mac-Weg (siehe LOOP.md, Werkzeuge), Aufnahme vor jeder Änderung an `sync.py`.
- [ ] Schalter festgelegt und dokumentiert (Vorschlag: `ORDO_MOODLE=1` für die Entwicklung, später ein Feld in `config.json`), standardmäßig aus.
- [ ] Konfiguration für Quellen, rückwärtskompatibel (ohne neue Felder = ILIAS Uni Köln wie heute), mehrere Quellen vorgesehen.
- [ ] Alle Punkte unter „Bekannte ILIAS-Annahmen“ in LOOP.md erledigt oder bewusst begründet offen (je Punkt eine Zeile hier).
- [ ] Weiche in `sync.py` (Moodle statt PFERD; ILIAS-Anmeldung, ILIAS-Kalender und Lernmodule nur bei ILIAS-Kursen; Blätter, Orga, Kalender-Abos, Seitenformat für alle), Befehle in `__main__.py` mit Imports nur im Befehl, eigener Schlüsselbund-Dienst. Test: bei Quelle Moodle wird `ilias.login` nie aufgerufen.
- [ ] Electron: `backend.js`, IPC, `preload.js`, `desktop.ts` (nur optionale Erweiterungen), `lmsUrl` neben `iliasUrl`; Python-Port in `appapi/`, `node_dump.js` mitgezogen, Parität grün.
- [ ] Volle Regression ohne neue Rückschritte, Golden-Test gleich, Helfer-Build antwortet, App startet mit Schalter aus unverändert (Beleg).

### M4 SSO

- [ ] `desktop/lib/moodle-sso.js`: Fenster mit eigener Sitzung, `launch.php`, `moodlemobile://` über `will-redirect` und `will-navigate` abfangen, `siteid` prüfen, Abbrechen und Fehler sauber; Token per stdin an den Helfer → Schlüsselbund. Getestet gegen das Test-Moodle mit `typeoflogin=2`, frische und schon angemeldete Sitzung.
- [ ] Abgelaufenes oder widerrufenes Token: bei Passwort still neu holen, bei SSO Status `login` → „Sign in again“.
- [ ] (Stretch) echter SAML-IdP im Test-Moodle.

### M5 Oberfläche (schlicht, hinter Schalter)

- [ ] Login: Moodle-Adresse eingeben → Anmeldeart automatisch: Passwortfeld oder „Sign in with <Uni>“. Fehlerzustände: Mobile-Dienst aus, Wartung, falsches Passwort, offline.
- [ ] Einrichtung mit Moodle-Kursen, Texte ohne „ILIAS“, wo Moodle aktiv ist.
- [ ] Ende-zu-Ende in Electron belegt (Manifest-Abgleich, Bildschirmfotos im Scratchpad, Pfade hier).

### M6 Extras (höchstens 3 mit Nutzen „hoch“, ab Runde 30 keine neuen)

- [ ] Umfrage unter deutschen Hochschul-Moodles → `docs/moodle/unis.json` (nur erlaubte Felder, siehe LOOP.md) + Zusammenfassung; danach Uni-Auswahl im Login.
- [ ] (weitere aus dem Backlog)

### M7 iPad

- [ ] Moodle-Abruf im selben Prozess (`ORDO_INPROCESS=1` auf dem Mac als Probe), Abbrechen per Flag.
- [ ] Parität Node ↔ Python für alle neuen Aufrufe.
- [ ] (wenn möglich) Simulator-Test; SSO über `ASWebAuthenticationSession`.

### M8 Übergabe

- [ ] README vollständig (Aufbau, Test-Moodle, Schalter, was geprüft ist und was nicht), Ergebnis oben, Fragen an Rayyan, NOTIZEN.md, Vault.

## Rundenprotokoll

Neueste unten. Je Runde ein Eintrag: Datum · Aufgabe · Beleg (Befehl → Ergebnis) · Prüfer-Befunde · nächster Schritt.

## Entscheidungen

Vom Loop selbst getroffen, mit Grund. Rayyan kann jede davon kippen.

## Fragen an Rayyan

Nur, was wirklich Menschen klären müssen (echte Konten, Erlaubnis der Uni, Design, Speicher der colima-VM). Je Frage ein Vorschlag.

## Ideen-Backlog

Bewertet nach Nutzen für Erstis (hoch/mittel/niedrig) und Aufwand (S/M/L). Startliste in LOOP.md unter „Kreative Optionen“.

## Abgelehnte Prüfer-Befunde

Befund → warum nicht übernommen.

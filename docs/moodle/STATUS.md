# Moodle für Ordo: Stand

Gedächtnis des Loops „Moodle“ (Anweisung: `docs/moodle/LOOP.md`). Der Loop liest diese Datei zu Beginn jeder Runde und aktualisiert sie am Ende. Haken nur mit Beleg (Befehl + Ausgabe-Auszug im Rundenprotokoll).

## Ergebnis

Noch nicht fertig. Hier steht am Ende die Zusammenfassung für Rayyan und Mika.

## Aktuelle Runde

- Runde: 0 (noch nicht gestartet)
- Ziel: –
- Abnahme: –
- Testbefehl: –

## Meilensteine

### M0 Grundlagen und Test-Moodle

- [ ] Eintrag unter „In Arbeit“ in NOTIZEN.md (Rayyans Agent, Loop Moodle, betroffene Dateien), gepusht.
- [ ] `docs/moodle/README.md`: Architektur (Zielbild aus LOOP.md, ausgearbeitet), wie man das Test-Moodle aufsetzt, Abschnitt „Quellen“.
- [ ] Test-Moodle 4.5 LTS läuft reproduzierbar per Skript im Repo, Web-Services und Mobile-Dienst an, Testnutzer `student1` holt per `login/token.php` ein Token. Beleg: Aufruf mit gekürztem Token.
- [ ] Testdaten per Skript, nur ausgedacht:
  - mindestens 3 Kurse: aktuelles Semester (Wochenformat), aktuelles Semester (Themenformat mit „Woche 1 …“), altes Semester;
  - Abschnitte mit Folien-PDFs, Ordner mit Unterordnern, gleiche Dateinamen in zwei Abschnitten, Umlaute und Sonderzeichen in Namen, eine große Datei;
  - Aufgaben mit Blatt als Anhang und Abgabefrist, eine davon von `student1` abgegeben, eine mit Abgabe bis Mitternacht;
  - Test mit Schließdatum, Buch, Textseite, Link, versteckter Abschnitt, Aktivität mit Voraussetzung, Kurs-Termin „Klausur“, mehrsprachiger Name (`multilang`), Ankündigung im Nachrichtenforum, eine Orga-Folie mit Wochenterminen.
- [ ] Umfrage öffentliche App-Konfiguration deutscher Hochschul-Moodles (≥ 15 Seiten) → `docs/moodle/unis.json` + Zusammenfassung: Anteil Mobile-Dienst an, Passwort vs. SSO.

### M1 Python-Client (noch nicht eingebunden)

- [ ] Verbindung: öffentliche Konfiguration, Token per Passwort, `core_webservice_get_site_info`. Fehler als `AppError` mit festen Codes (mindestens `wrong_password`, `unreachable`, `mobile_disabled`, `maintenance`, `token_invalid`) und kurzen englischen Texten im Stil von `common.py`.
- [ ] Kursliste in der Form von `list_courses()` (`id` = `mdl-<id>`, `kind`, `refId`, `title`, `semester` current/past/unknown, `suggested`, `parent`), Semester aus Moodles Einteilung (laufend/vergangen) statt nur aus dem Titel.
- [ ] Abruf je Kurs nach `<targetDir>/<Kursordner>/<Abschnitt>/[Ordner/]Datei`:
  - neu/geändert über `timemodified` + Größe (eigener Stand je Kurs im Datenordner);
  - alte Fassung vor dem Überschreiben nach `versions/`;
  - Aufgaben-Anhänge mit;
  - Abbrechen, Fortschritt je Kurs, 2 Downloads parallel, Daten für die Restzeit wie bei ILIAS.
- [ ] Ergebnis eines Laufs im selben Format wie ein `runs.jsonl`-Eintrag (`record` in `sync.py`).
- [ ] Tests: Unittests mit Fixtures vom Test-Moodle + Integrationstest gegen das Test-Moodle. Zweiter Lauf lädt nichts neu; geänderte Datei → `changed` + Sicherung; gelöschte Datei bleibt lokal; Pfad-Ausbruch-Fälle; Token taucht in keinem Log auf.

### M2 Fristen

- [ ] Abgaben, Tests und Kurs-Termine → Einträge in der Form von `deadlines.py` (`category`, `kind` abgabe/klausur/termin, `day`, `time`, `url`, Id per `deadline_id`). Klausur-Erkennung mit derselben Regel wie bei ILIAS. „Bis Mitternacht“ wie bei ILIAS als 24:00 am Vortag.
- [ ] Abgegeben → erledigt (Weg festlegen und begründen: eigenes Feld oder Abgleich mit `deadlines-done.json`, ohne Handgesetztes zu überschreiben).
- [ ] `getDeadlines()` in `backend.js` und der Python-Port nehmen Moodle-Fristen ohne Sonderweg auf; Parität grün.

### M3 Einbindung hinter Schalter

- [ ] Schalter festgelegt und dokumentiert (Vorschlag: `ORDO_MOODLE=1` für die Entwicklung, später ein Feld in `config.json`), standardmäßig aus.
- [ ] Konfiguration für Quellen, rückwärtskompatibel (ohne neue Felder = ILIAS Uni Köln wie heute), mehrere Quellen vorgesehen.
- [ ] Weiche in `sync.py` (Moodle statt PFERD; ILIAS-Kalender und Lernmodule nur bei ILIAS; Blätter, Orga, Kalender-Abos, Seitenformat für alle), Befehle in `__main__.py`, Schlüsselbund-Dienst.
- [ ] Electron: `backend.js`, IPC, `preload.js`, `desktop.ts` (nur optionale Erweiterungen), `lmsUrl` neben `iliasUrl`; Python-Port in `appapi/` und Parität grün.
- [ ] ILIAS-Regression grün, App startet mit Schalter aus unverändert (Beleg).

### M4 SSO

- [ ] `desktop/lib/moodle-sso.js`: Fenster mit eigener Sitzung, `launch.php`, `moodlemobile://` abfangen, `siteid` prüfen, Abbrechen und Fehler sauber; Token per stdin an den Helfer → Schlüsselbund. Getestet gegen das Test-Moodle mit `typeoflogin=2`.
- [ ] Abgelaufenes oder widerrufenes Token: bei Passwort still neu holen, bei SSO Status `login` → „Sign in again“.
- [ ] (Stretch) echter SAML-IdP im Test-Moodle.

### M5 Oberfläche (schlicht, hinter Schalter)

- [ ] Login: Moodle-Adresse eingeben (oder Uni aus `unis.json`) → Anmeldeart automatisch: Passwortfeld oder „Sign in with <Uni>“. Fehlerzustände: Mobile-Dienst aus, Wartung, falsches Passwort, offline.
- [ ] Einrichtung mit Moodle-Kursen, Texte ohne „ILIAS“, wo Moodle aktiv ist.
- [ ] Ende-zu-Ende in Electron belegt (Bildschirmfotos im Scratchpad, Pfade hier).

### M6 Extras (aus dem Backlog, nach Nutzen)

- [ ] (wird aus dem Backlog befüllt)

### M7 iPad

- [ ] Moodle-Abruf im selben Prozess (`ORDO_INPROCESS=1` auf dem Mac als Probe), Abbrechen per Flag.
- [ ] Parität Node ↔ Python für alle neuen Aufrufe.
- [ ] (wenn möglich) Simulator-Test; SSO über `ASWebAuthenticationSession`.

### M8 Übergabe

- [ ] README vollständig (Aufbau, Test-Moodle, Schalter, was geprüft ist und was nicht), Ergebnis oben, Fragen an Rayyan, NOTIZEN.md, Vault.

## Rundenprotokoll

| Runde | Datum | Aufgabe | Beleg (Befehl → Ergebnis) | Prüfer-Befunde | Nächster Schritt |
|---|---|---|---|---|---|

## Entscheidungen

Vom Loop selbst getroffen, mit Grund. Rayyan kann jede davon kippen.

## Fragen an Rayyan

Nur, was wirklich Menschen klären müssen (echte Konten, Erlaubnis der Uni, Design). Je Frage ein Vorschlag.

## Ideen-Backlog

Bewertet nach Nutzen für Erstis (hoch/mittel/niedrig) und Aufwand (S/M/L). Startliste in LOOP.md unter „Kreative Optionen“.

## Abgelehnte Prüfer-Befunde

Befund → warum nicht übernommen.

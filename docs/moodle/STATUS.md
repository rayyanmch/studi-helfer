# Moodle für Ordo: Stand

Gedächtnis des Loops „Moodle“ (Anweisung: `docs/moodle/LOOP.md`). Der Loop liest diese Datei zu Beginn jeder Runde und aktualisiert sie am Ende. Haken nur mit Beleg (Befehl + Ausgabe-Auszug im Rundenprotokoll).

## Ergebnis

Noch nicht fertig. Hier steht am Ende die Zusammenfassung für Rayyan und Mika.

## Aktuelle Runde

- Letzte Runde: 2026-12-05 19:20 (Runde 0 fertig)
- Runde: 0 (Ausgangslage) → als Nächstes Runde 1
- Nächster Schritt (Runde 1): `docs/moodle/README.md` (Architektur, Schalter, Quellen). Parallel im Hintergrund: Docker Compose v2 per Homebrew einrichten, `moodle-docker` und Moodle 4.5 nach `~/ordo-moodle-dev/` klonen, Images laden (dauert, deshalb früh anstoßen). Runde 2 ist danach das Test-Moodle-Skript, Runde 3 die erste Prüfrunde.

## Ausgangslage (Runde 0)

Ergebnis der vollen Regression vor der ersten Änderung. „Grün“ heißt später: keine neuen Rückschritte gegenüber dieser Liste.

Gemessen am 2026-12-05 im Klon auf `ea56afc` (= `e473f8d` + Notizen), Python 3.15.2 (wie Rayyans venv), Node 24.18.0. Logs im Scratchpad der Sitzung (`regress0/`).

| Prüfung | Ergebnis |
|---|---|
| `unittest discover -s tests` | rot, erwartet: `ImportError: Start directory is not importable: 'tests'` (Ordner gibt es noch nicht, kommt mit dem Testgerüst in M0) |
| `eval/run.py --no-save` (uni-snapshot) | grün: „0 Fehler · 146/146 Fälle bestanden“, 22,4 s |
| `eval/run-web.mjs --no-save` (uni-snapshot) | grün: „0 Fehler · 42/42 Fälle bestanden“ |
| `mobile/parity/run.sh` (data-snapshot) | grün: „Paritätstest: 206/206 gleich“, „Abgleich + Study: 257/257 gleich“ |
| `mobile/parity/session_test.py` | grün: „53/53 bestanden“ |
| `npm run lint` (web) | grün, keine Warnungen |
| `npm run build` (web) | grün |

Hinweise: Laufzeit-Warnungen „über 0,5 s“ in `eval/run.py` (orga 0,52 s, sheets 0,86 s) gab es schon vorher, sie zählen nicht als Fehler. Golden-Test für den ILIAS-Abruf gibt es noch nicht (erste Aufgabe in M3).

## Meilensteine

### M0 Grundlagen und Test-Moodle

- [x] Runde 0 erledigt: Einrichtung im Klon, Momentaufnahmen (`uni-snapshot`, `data-snapshot`), Ausgangslage oben eingetragen, Eintrag unter „In Arbeit“ in NOTIZEN.md gepusht. (Beleg: Rundenprotokoll Runde 0)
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

- **Runde 0** · 2026-12-05 19:06–19:20 · Ausgangslage.
  - Sperre `~/ordo-moodle-dev/loop.lock` geschrieben (keine fremde vorhanden). `git status --porcelain` im Klon leer, `git pull` holte `e473f8d` (Graph-Ansicht).
  - launchd-Prüfsumme Start: `a3461230cfb65eeeb933739fffa1b8563406a8c5`.
  - Einrichtung: `services/ilias-sync/setup.sh` → „Python-Umgebung bereit (PFERD 3.10.1)“; `npm ci` in `web/` und `desktop/` → exit 0.
  - Momentaufnahmen: `cp -cR ~/Uni ~/ordo-moodle-dev/uni-snapshot` (469 MB als APFS-Klon); Datenordner per `rsync` nach `~/ordo-moodle-dev/data-snapshot` (42 MB), in `config.json` `targetDir` → uni-snapshot, `schedule.enabled = false`, `notifications = false`; absolute `~/Uni`-Pfade in `orga-events.json`, `pdf-shapes.json`, `sheet-deadlines.json`, `pferd.cfg` auf die Momentaufnahme umgeschrieben (danach `grep -c /Users/rayyan/Uni` → 0 Treffer).
  - Volle Regression → Tabelle unter „Ausgangslage“.
  - Eintrag „In Arbeit“: Commit `ea56afc`, gepusht.
  - `caffeinate -is` gestartet, PID im Scratchpad (`caffeinate.pid`).
  - Docker: colima läuft (4 CPU, 8 GiB, ~5,6 GB frei, Disk 40 GiB, ~8 GB belegt), dort nur Supabase (`*_studi-helfer`, Ports 54321/54322). `docker compose` fehlt („unknown command“), `docker-compose` auch.
  - Kein Code geändert, deshalb kein Prüfer. Nächster Schritt: siehe „Aktuelle Runde“.

## Entscheidungen

Vom Loop selbst getroffen, mit Grund. Rayyan kann jede davon kippen.

- 2026-12-05 (R0): **Sitzung lief in Rayyans Ordner an, gearbeitet wird trotzdem nur im Klon.** Die Loop-Sitzung wurde in `~/Desktop/Projekt/studi-helfer` gestartet statt in `~/ordo-moodle-loop`. Alle Befehle laufen mit absoluten Pfaden im Klon; in Rayyans Ordner ändert der Loop nichts (der Sync-Hook dort holt nur die gepushten Commits). Grund: Regel 1 schützt Rayyans Ordner, nicht den Startort der Sitzung.
- 2026-12-05 (R0): **Datenkopie strenger als vorgeschrieben.** Zusätzlich zu den Ausschlüssen aus LOOP.md fehlen in `data-snapshot` auch `account.bin` (Ordo-Konto), `google-client.json` (Google-Zugang), `DevToolsActivePort`, `app.pid`, GPU-Caches, `Local State`, `debug/`. Grund: Geheimnisse bzw. Zustand der laufenden App, der Paritätstest braucht sie nicht (206/206 grün ohne sie).
- 2026-12-05 (R0): **Python 3.15 für die venv** (wie Rayyans venv und `setup.sh`), obwohl Actions mit 3.13 baut. Ein 3.13 gibt es auf dem Mac nicht. Vorschlag für das Testgerüst: ein Test prüft die Moodle-Module mit `ast.parse(..., feature_version=(3, 13))` (nur Syntax, keine Garantie für Bibliotheksfunktionen).

## Fragen an Rayyan

Nur, was wirklich Menschen klären müssen (echte Konten, Erlaubnis der Uni, Design, Speicher der colima-VM). Je Frage ein Vorschlag.

## Ideen-Backlog

Bewertet nach Nutzen für Erstis (hoch/mittel/niedrig) und Aufwand (S/M/L). Startliste in LOOP.md unter „Kreative Optionen“.

Erste Einschätzung (R0, noch ohne Prüfung an Doku/Code):

- Abgegeben → erledigt, „Feedback available“ · Nutzen hoch · S (Teil von M2)
- Wochenformat-Abschnitte als sichere Themenwochen für `weeks.ts` · hoch · M
- Umfrage Hochschul-Moodles → `unis.json` + Uni-Auswahl im Login · hoch · M (steht schon in M6)
- Ankündigungen im Nachrichtenforum mit den Regeln aus `event-mail.ts` · mittel · M
- Schnellerer Abruf über `core_course_get_updates_since` / `check_updates` · mittel · M
- Bücher/Textseiten als PDF über den Lernmodul-Druck · mittel · M
- Moodle-Kalender-Export für `calendars.py` · niedrig (Fristen kommen schon aus M2) · S
- Abschluss-Status für den Progress-Tab · niedrig · M
- Moodle-DL als Vergleich in eigener venv · mittel (findet Lücken im Abruf) · S
- Zweite Moodle-Version im Test (4.1 LTS oder 5.x) · mittel · M
- Echter SAML-Login im Test (SimpleSAMLphp + `auth_saml2`) · mittel · L

## Abgelehnte Prüfer-Befunde

Befund → warum nicht übernommen.

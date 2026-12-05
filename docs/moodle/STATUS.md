# Moodle für Ordo: Stand

Gedächtnis des Loops „Moodle“ (Anweisung: `docs/moodle/LOOP.md`). Der Loop liest diese Datei zu Beginn jeder Runde und aktualisiert sie am Ende. Haken nur mit Beleg (Befehl + Ausgabe-Auszug im Rundenprotokoll).

## Ergebnis

Noch nicht fertig. Hier steht am Ende die Zusammenfassung für Rayyan und Mika.

## Aktuelle Runde

- Letzte Runde: 2026-12-05 23:01 (Runde 9 fertig, Prüfrunde; Zeit per `date`)
- Runde: 9 → als Nächstes Runde 10
- Nächster Schritt (Runde 10, M1 Kursliste): Entscheidung Kursliste/Titel/Semester festhalten (Vorschlag README „Offen für M1“), dann `studi_sync/moodle/courses.py` in der Form von `list_courses()` mit Tests gegen Fixtures und Test-Moodle. Namen kommen mit Filter **einfach** HTML-maskiert (`&amp;` → einmal `html.unescape`); die R8-Notiz „doppelt maskiert“ ließ sich nicht nachstellen (Skeptiker R9: `fullname`, `displayname` in Fixtures und live nur einfach). **Manifest gilt bis 10.12. 18:00**, danach `moodle.sh testdata` (sonst `test_testmoodle` und `regress.sh` rot); die Fixtures sind ein fester Stand und bleiben gültig. Nächste Prüfrunde: 12 (mit „Frische Augen“).
- Zeiten im Protokoll nur aus `date` oder Commit-Zeiten.

## Ausgangslage (Runde 0)

Ergebnis der vollen Regression vor der ersten Änderung. „Grün“ heißt später: keine neuen Rückschritte gegenüber dieser Liste.

Gemessen am 2026-12-05 im Klon, Code-Stand `e473f8d` (die Logs entstanden 19:07:10–19:08:02, also während des Commits `ea56afc` um 19:07:42, der nur Notizen ändert; korrigiert in R3 und R6), Python 3.15.2 (wie Rayyans venv), Node 24.18.0. Logs im Scratchpad der Sitzung (`regress0/`). **Nicht belegt:** dass R0 mit `EVAL_UNI_DIR`/`PARITY_DATA` auf die Momentaufnahmen lief (der Befehl steht nur im Gesprächsverlauf, weder im Protokoll noch in den Logs; ohne `PARITY_DATA` läse `parity.py` den echten Datenordner, nur lesend). Indiz: R3 und R6 liefen belegt gegen die Momentaufnahmen und ergaben dieselben Zahlen. Seit R3 läuft die Regression über `services/ilias-sync/dev/moodle/regress.sh`, das die Datenquelle in `summary.txt` mitschreibt.

| Prüfung | Ergebnis |
|---|---|
| `unittest discover -s tests` | rot, erwartet: `ImportError: Start directory is not importable: 'tests'` (Ordner gibt es noch nicht, kommt mit dem Testgerüst in M0). Seit R7 grün (R7: 17 Tests, R8: 43, R9: 59), mit `MOODLE_TEST_URL` `skipped=0`. |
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
- [x] `docs/moodle/README.md`: Architektur (Zielbild aus LOOP.md, ausgearbeitet), Schalter (als Plan), Abschnitt „Quellen“. (Beleg: Runde 1)
- [x] `docs/moodle/README.md`: Abschnitt „Test-Moodle aufsetzen“ fertig. Aufgeteilt in R1, weil das Test-Moodle erst in Runde 2 entsteht. (Beleg: Runde 2)
- [x] Test-Moodle 4.5 LTS läuft reproduzierbar per Skript im Repo (`COMPOSE_PROJECT_NAME=ordo-moodle`), Web-Services und Mobile-Dienst an, Zeitzone Europe/Berlin, deutsches Sprachpaket; Testnutzer `student1` holt per `login/token.php` ein Token. Beleg: Aufruf mit gekürztem Token. (Beleg: Runde 2; Skript `services/ilias-sync/dev/moodle/moodle.sh`. Genauer, R3: Projektname per `-p ordo-moodle` und `name:` statt Umgebungsvariable, gleiche Wirkung; Moodle-Tag und Images fest, das deutsche Sprachpaket ist die jeweils neueste 4.5-Fassung, fehlt es, bricht `setup` seit R3 ab.)
- [x] Testdaten Teil 1 (Kurse, Abschnitte, Dateien, Pfad-Regel): `moodle.sh testdata` + `manifest.json` + strenger Abgleich `check_manifest.py`. (Beleg: Runde 4.) Aufgeteilt in R4, weil Teil 1 und 2 zusammen nicht in eine Runde passen.
- [x] Testdaten Teil 2 (Aufgaben, Tests, Termine, Forum, versteckte Inhalte, Fristen im Manifest), siehe Liste. (Beleg: Runde 5; offene Fristen-Fälle für M2 im README unter „Noch nicht abgedeckt“)
  - mindestens 3 Kurse: aktuelles Semester im Wochenformat, aktuelles Semester im Themenformat mit „Woche 1 …“, altes Semester;
  - Abschnitte mit Folien-PDFs, Ordner mit Unterordnern, gleiche Dateinamen in zwei Abschnitten, Umlaute und Sonderzeichen in Namen, ein Name mit `..` oder `/`, eine große Datei;
  - Aufgaben mit Blatt als Anhang und Abgabefrist: eine davon von `student1` abgegeben, eine mit Abgabe bis Mitternacht, eine mit persönlicher Verlängerung;
  - Test mit Schließdatum, Buch, Textseite, Link, versteckter Abschnitt, Aktivität mit Voraussetzung, Kurs-Termin „Klausur“, mehrsprachiger Name (`multilang`), Ankündigung im Nachrichtenforum, Orga-Folie mit Wochenterminen.
- [x] Aufnahme-Skript für Fixtures (Token entfernt) und Testgerüst: `tests/__init__.py` mit Datenordner-Schutz, Schlüsselbund im Speicher, Netzsperre; Tests schlagen fehl, wenn `MOODLE_TEST_URL` gesetzt und nicht erreichbar ist. (Beleg: Runde 7)

### M1 Python-Client (noch nicht eingebunden)

- [x] Verbindung: öffentliche Konfiguration, Token per Passwort, `core_webservice_get_site_info`, alle Aufrufe mit `moodlewssettingfilter=true` und `moodlewssettingfileurl=true`. Fehler als `AppError` mit festen Codes (mindestens `wrong_password`, `unreachable`, `mobile_disabled`, `maintenance`, `token_invalid`) und kurzen englischen Texten im Stil von `common.py`. (Beleg: Runde 8; `studi_sync/moodle/client.py`, `credentials.py`; R8: 25 Client-Tests in einer Suite von 43, R9: Client-Tests ergänzt, Suite 59)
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

- **Runde 0** · 2026-12-05 19:06–19:09 (Ende = Commit `ffb980c`; vorher stand hier geschätzt „19:20“, korrigiert in R3) · Ausgangslage.
  - Sperre `~/ordo-moodle-dev/loop.lock` geschrieben (keine fremde vorhanden). `git status --porcelain` im Klon leer, `git pull` holte `e473f8d` (Graph-Ansicht).
  - launchd-Prüfsumme Start: `a3461230cfb65eeeb933739fffa1b8563406a8c5`.
  - Einrichtung: `services/ilias-sync/setup.sh` → „Python-Umgebung bereit (PFERD 3.10.1)“; `npm ci` in `web/` und `desktop/` → exit 0.
  - Momentaufnahmen: `cp -cR ~/Uni ~/ordo-moodle-dev/uni-snapshot` (469 MB als APFS-Klon); Datenordner per `rsync` nach `~/ordo-moodle-dev/data-snapshot` (42 MB), in `config.json` `targetDir` → uni-snapshot, `schedule.enabled = false`, `notifications = false`; absolute `~/Uni`-Pfade in `orga-events.json`, `pdf-shapes.json`, `sheet-deadlines.json`, `pferd.cfg` auf die Momentaufnahme umgeschrieben (danach `grep -c /Users/rayyan/Uni` → 0 Treffer). Übersehen und in R3 nachgeholt: `study/sheets.json`, `study/hashes.json`, `runs.jsonl` (auch Pfade in den echten Datenordner).
  - Volle Regression → Tabelle unter „Ausgangslage“.
  - Eintrag „In Arbeit“: Commit `ea56afc`, gepusht.
  - `caffeinate -is` gestartet, PID im Scratchpad (`caffeinate.pid`).
  - Docker: colima läuft (4 CPU, 8 GiB, ~5,6 GB frei, Disk 40 GiB, ~8 GB belegt), dort nur Supabase (`*_studi-helfer`, Ports 54321/54322). `docker compose` fehlt („unknown command“), `docker-compose` auch.
  - Kein Code geändert, deshalb kein Prüfer. Nächster Schritt: siehe „Aktuelle Runde“.
- **Runde 1** · 2026-12-05 19:11–19:28 (Ende = Commit `8db655b`; vorher geschätzt „19:50“, korrigiert in R3) · README mit Architektur, Docker-Vorbereitung.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, NOTIZEN „In Arbeit“ ohne Überschneidung.
  - Docker Compose: `brew install docker-compose`, Link `~/.docker/cli-plugins/docker-compose` → `docker compose version` → „Docker Compose version 5.8.1“. (`~/.docker/config.json` nicht geändert.)
  - Klone in `~/ordo-moodle-dev/`: `moodle-docker` `f0583ec`; `moodle` Zweig `MOODLE_405_STABLE` `9bf85a81` → `$release = '4.5.17 (Build: 20261207)'`.
  - Images: `docker pull moodlehq/moodle-php-apache:8.3` (1,29 GB, Manifest hat arm64) und `postgres:17` (696 MB) → exit 0.
  - `docs/moodle/README.md` neu: Grundidee, Andockpunkte (runs.jsonl, state.json, Kursliste, Fristen, was mitläuft), ILIAS-Annahmen, Moodle-Funktionen mit Fundstelle in 4.5.17 (alle 16 im Dienst `moodle_mobile_app`, per `grep` in den `services.php` geprüft), Anmeldung (Passwort, SSO aus `launch.php`), Token, Datei-Abruf, Schalter/Weiche, Sicherheit, Test-Moodle-Gerüst, Moodle-DL, Quellen.
  - Prüfer (unabhängiger Agent, README + Code + Moodle-Quellcode): 1 falsch, 8 ungenau, 7 fehlend. Selbst nachgeprüft (u. a. `webservice/lib.php` Z. 1160–1168, `launch.php` Z. 101–104, `course/externallib.php` Z. 332, `api.php` Z. 185, PFERD `output_dir.py`, `sync.py` `wait_for_network`, `modules.js` Z. 178–196): alle bestätigt, alle eingearbeitet. Wichtigste: abgelaufenes Token liefert `accessexception`/`invalidtoken`, nicht „token expired“ (auch in LOOP.md korrigiert); `privatetoken` fehlt bei schon angemeldeter Sitzung; `siteid` mit Moodles `wwwroot`; Moodle-Fristen vor die Blätter; „geändert“ nur bei anderem Inhalt. 7 neue ILIAS-Annahmen in LOOP.md ergänzt (Netz-Prüfung, wartende Kurse → error, Abbrechen, Morgen-Mitteilung, iPad-Kursliste, gleichnamige Kurse, Ordner ohne `folder`).
  - Keine Code-Änderung, deshalb keine Regression nötig.
- **Runde 2** · 2026-12-05 19:31–19:48 (Ende = Commit `38947bc`; vorher geschätzt „20:10“, korrigiert in R3) · Test-Moodle per Skript.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, keine Überschneidung in NOTIZEN.
  - Neu: `services/ilias-sync/dev/moodle/compose.yml` (eigene Datei, Projekt `ordo-moodle`, Images per Digest, Quellcode `:ro`, Port 127.0.0.1:8360), `moodle.sh` (setup/up/check/status/down/reset/php), `php/configure.php` (Mobile-Dienst über `admin_setting_enablemobileservice`, `typeoflogin` 1, Europe/Berlin, Sprachpaket de, Debug aus, multilang für Namen, `student1`).
  - Erster `setup` (leer) → rc 0 in 45 s: `"enablemobilewebservice": 1`, `"mobileservice_enabled": 1`, `"webserviceprotocols": "rest"`, `"lang": "de"`, `"timezone": "Europe/Berlin"`; `public_config: {… 'enablemobilewebservice': 1, 'typeoflogin': 1}`; `token.php: token d7c4…25 (Länge 32) privatetoken: nein`.
  - Produktionsnah belegt: falsches Token → `{'errorcode': 'invalidtoken', 'message': 'Ungültiges Token - Token wurde nicht gefunden', 'debuginfo': None}`; falsches Passwort → `invalidlogin`, kein `debuginfo`.
  - Prüfer (unabhängiger Agent, hat selbst `check`, `status`, `setup`, `reset`, abgebrochene Installation und Neuaufbau ausgeführt): Abnahme erfüllt; 1 Fehler (abgebrochene Installation galt als fertig → `configure.php` scheiterte dauerhaft), kleine Fehler (`status` ohne Quellcode rc 1, `php` ohne Datei, Hilfetext), Risiken (jede 4.5.x akzeptiert, wandernde Image-Tags, fremde `config.php` überschrieben, Quellcode beschreibbar, Nutzer ohne Ereignis), Lücken (`check` ohne echten REST-Aufruf und ohne Prüfung von `typeoflogin`; Unterschiede zu echten Unis nicht dokumentiert). Alle übernommen.
  - Nach den Korrekturen selbst geprüft: `reset` + `setup` → rc 0, `"multilang_strings": true`, `"filterall": 1`, `REST core_webservice_get_site_info: {'username': 'student1', 'release': '4.5.17 (Build: 20261207)', 'functions': 437, 'userprivateaccesskey': 'ja'}`; zweiter `setup` → „Moodle ist schon installiert.“, rc 0; `rolesactive` auf 0 gesetzt → setup rc 1 „Eine frühere Installation wurde abgebrochen …“, zurückgesetzt → `check` rc 0; `php` ohne Datei → Hinweis, rc 1; `status` mit `MOODLE_DIR=/nonexistent` → „Kein Moodle-Quellcode …“, rc 0; fremde `config.php` → verweigert, rc 2, Datei unverändert; `supabase_*`-Container vorher/nachher 12/12; `grep -E '[0-9a-f]{32}'` in allen Logs der Runde → 0 Treffer.
  - Nur Entwickler-Skripte außerhalb von `studi_sync/` (nicht in PyInstaller-Build oder iPad-Paket), deshalb keine Regression nötig.
- **Runde 3** · 2026-12-05 19:51–20:04 (Ende = Commit `a33c249`; vorher „20:05“, korrigiert in R5) · Prüfrunde.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, fremde Commits nur Graph-Ansicht (`web/src/components/GraphView.tsx`, `graph-data.ts`, `globals.css`) und eine Notiz, keine Paketänderung seit R0.
  - Volle Regression (`regress3.sh` im Scratchpad, mit `EVAL_UNI_DIR`/`PARITY_DATA` auf die Momentaufnahmen): `unittest rc=1` (wie Ausgangslage, Ordner `tests` fehlt), `eval-py rc=0` „0 Fehler · 146/146“, `eval-web rc=0` „0 Fehler · 42/42“, `parity rc=0` „206/206 gleich“ + „257/257 gleich“, `session rc=0` „53/53“, `web-lint rc=0` (0 Warnungen), `web-build rc=0` → **keine Rückschritte**.
  - Helfer: `services/ilias-sync/build.sh` → „Fertig: 31M in dist/studi-sync“; mit leerem Datenordner (`schedule-set`, `notifications: false`) `studi-sync has-credentials --username x` → `{"type": "result", "ok": false}`, kein Import-Fehler. (Der Befehl fragt den Schlüsselbund-Dienst `Studi-Helfer ILIAS` nach dem nicht vorhandenen Konto `x` ab, ohne Treffer; so verlangte es LOOP.md für die Prüfrunde, im Widerspruch zu Regel 7. Seit R6 nimmt die Prüfrunde `pdf-shapes`.)
  - Skeptiker (unabhängiger Agent, eigene Befehle gegen Test-Moodle, Datenbank, Moodle-Quellcode und R0-Logs): fast alles bestätigt. **Falsch:** die Zeiten im Protokoll (geschätzt, R2-Ende lag in der Zukunft) → korrigiert auf Commit-Zeiten. **Übertrieben:** Ausgangslage auf `ea56afc` statt `e473f8d` → korrigiert; Datenquelle der R0-Regression nicht in den Logs belegt → Regressionsskript ins Repo (`regress.sh` schreibt Quelle mit); „reproduzierbar“ verschwieg das wandernde Sprachpaket und lief bei fehlendem Paket still auf Englisch weiter → `configure.php` bricht jetzt ab, Haken-Text genauer; Restpfade auf echte Daten in `data-snapshot` (`study/*.json`, `runs.jsonl`) → umgeschrieben. **Hinweis:** Python 3.14 ist vorhanden → Entscheidung ergänzt.
  - Nach den Korrekturen: `grep -rlE '/Users/rayyan/Uni([/"]|$)|Application Support/Studi-Helfer'` in `data-snapshot` → keine Treffer; Parität erneut → „206/206 gleich“, „257/257 gleich“; `moodle.sh setup` → „schon installiert“, `"langpack_de": true`, REST-Aufruf ok, rc 0; `regress.sh` einmal gelaufen → „6 grün, 1 rot“ (rot = `unittest`, wie Ausgangslage).
  - Entfällt mit Grund: Ende-zu-Ende (M3 fehlt), Test der Tests (keine Moodle-Tests), Fixtures (kein Aufnahme-Skript), Kreativ-Agent (11 Ideen im Backlog), Frische Augen (Runde 6).
- **Runde 4** · 2026-12-05 20:07–20:29 (Ende = Commit `a9e65d2`; vorher „20:30“, korrigiert in R5) · Testdaten Teil 1 und Pfad-Regel.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, keine Überschneidung.
  - Neu: `services/ilias-sync/dev/moodle/php/testdata.php` (Daten-Generator wie `admin/tool/generator`, PDFs mit Moodles TCPDF, Folien quer/Blätter hoch, Daten relativ zum Lauftag, löscht nur Kurse `ordo-…`), `check_manifest.py`, Befehl `moodle.sh testdata`; README „Pfade auf dem Mac“.
  - Beim Bauen gefunden (beide ins README): Moodle entfernt `&` u. a. aus Dateinamen (`clean_param_value_file`, `lib/classes/param.php:979`); das Wochenformat setzt das Kursende selbst auf Start + Abschnitte (`automaticenddate`), ein Wochenkurs mit 4 Abschnitten galt deshalb als `past`.
  - Erster Abgleich: 3 Fehler (Einteilung `past`, `&` im Dateinamen) → behoben (18 Abschnitte; Manifest liest die tatsächlich gespeicherten Dateien).
  - Prüfer (unabhängiger Agent, eigene REST-Abfragen mit Filter an/aus und Sprache de/en, PHP-Tests der Regel, APFS-Tests im Scratchpad): Abnahme lief, aber: Abgleich als Menge (doppelter Eintrag unbemerkt), Pfade ungeprüft (`../../../etc/passwd` bestand), gewollte Fälle ungeprüft; README falsch zu Abschnittsnamen (immer formatiert) und Multilang (nur mit `filterall`); Lücken der Regel: gleiche Ziel-Pfade (unbenannte Abschnitte „Neuer Abschnitt“, gleiche Dateinamen im Abschnitt, Groß/Klein und NFC/NFD auf APFS → Datei überschrieben und nie „New“), Kürzen schnitt die Endung ab, U+202E/U+200B blieben stehen, HTML-Dekodierung und Längeneinheit unklar; Pfade hängen an Sprache/Zeitzone/Startdatum; Unterabschnitte flach; Gesamtlänge. Selbst nachgeprüft (u. a. `course/externallib.php:198–204`, `format_topics/lib.php:64–90`, U+202E übersteht `PARAM_FILE`: `426c617474e280ae6664702e706466`). Alle übernommen: Regel verschärft (Cc/Cf weg, Z → Leerzeichen, Endung bleibt, Eindeutigkeit nach casefold mit „ (<cmid>)“ / „ (2)“, Reihenfolge nach Aktivitäts-Id), Testdaten um 8 Grenzfälle erweitert, Abgleich mit eigener Python-Umsetzung der Regel, Sicherheits-, Eindeutigkeits- und Grenzfall-Prüfungen; Sprach-/Zeitzonen-Abhängigkeit, Unterabschnitte und Gesamtlänge als „Offen für M1“ im README.
  - Belege nach den Korrekturen: `moodle.sh testdata` → „ads (8 Dateien), bwl (13 Dateien), mathe0 (1 Dateien), vorkurs (1 Dateien)“; `check_manifest.py` → „100 Prüfungen ok, 0 Fehler (4 Kurse, 23 Dateien, 15 Grenzfälle)“, rc 0; zweiter `testdata`-Lauf → wieder 0 Fehler. Gegentest mit fünf verfälschten Manifesten im Scratchpad (doppelter Eintrag, `../../../etc/passwd`, falscher Pfad, entfernte Kollision, falsche Einteilung) → alle rc 1 mit passender Meldung.
  - Nur Entwickler-Skripte außerhalb von `studi_sync/`, deshalb keine Regression nötig.
- **Runde 5** · 2026-12-05 20:31–20:57 · Testdaten Teil 2 (Fristen, Sichtbarkeit, andere Aktivitäten).
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, keine Überschneidung.
  - Vor dem Bauen im Quellcode geprüft: `mod_assign_get_assignments` rechnet Überschreibungen ein (`update_effective_access`, `mod/assign/externallib.php:390`), Verlängerungen nicht (nur `mod_assign_get_submission_status` → `extensionduedate`, `externallib.php:2579`) → LOOP.md korrigiert.
  - `testdata.php`: Aufgaben (Blatt als Anhang, Abgabeschluss, abgegeben, Gruppenabgabe, Entwurf, 00:00, Verlängerung, Überschreibung, ohne Datum), Tests (Schließdatum, Prüfungswort), Buch, Seite, Link, versteckter Abschnitt (nachträglich versteckt wie eine Lehrkraft), Datei mit Voraussetzung, Kurs-Termin „Klausur“ mit Ort, Ankündigung; Manifest mit `deadlines` (Rohwerte + erwartete Ordo-Form), `hiddenFiles`, `events`, `announcements`, `validUntil`. `moodle.sh` schreibt `$CFG->noemailever`.
  - Beim Bauen gefunden: Moodle wollte beim Abgeben eine Mail schicken (`noreply@localhost` ungültig) → Mails aus; nach Generator-Aufrufen als `student1` galt die Admin-Sprache (Titel englisch) → Sprache nach jedem Nutzerwechsel neu gesetzt; verwaiste Verlängerungs-Termine gelöschter Kurse lassen `core_calendar_get_calendar_events` mit Nutzer-Terminen scheitern (`invalidrecord`) → Testdaten räumen Waisen auf, Abgleich fragt ohne Nutzer-Termine; in der Zeitleiste ist `instance` die cmid.
  - Prüfer (unabhängiger Agent; 10 Stichtage PHP gegen Python inkl. Zeitumstellung und Monatserstem: alle gleich; 12 verfälschte Manifeste, 3 unerkannt): **falsch** im README: „Zeitleiste braucht Abgabeart“ (meine Fehldiagnose, Ursache war der `instance`-Fehler), „Überschreibung bleibt als Waise“ (nur Verlängerung), „Kurs-Termine ohne Ort“ (nur `get_calendar_events` liefert ihn nicht, `get_calendar_event_by_id` schon), „über die Oberfläche passiert das nicht“ (`allowstealth`), „HH:MM–HH:MM wie deadlines.py“ (Abweichung, nicht gleich), Erledigt-Regel ohne Gruppenabgabe; **Risiko**: Abgleich nur in eine Richtung, Rohwerte ungeprüft, Blatt 4 nennt anderes Datum als Moodle, alte Mitteilungen wachsen, Manifest veraltet, Datum 0; **fehlt**: Gruppenabgabe, Entwurf, Test mit Prüfungswort, Ort, eventtype-Filter, Blatt nicht immer sichtbar u. a. Übernommen: README-Fristen neu, LOOP.md, Testdaten (+ Gruppenabgabe mit `student2`, Entwurf, ohne Datum, Zwischentest, Ort, Blatt 4 mit 23:59, Mitteilungen aufräumen, `validUntil`), Abgleich (beide Richtungen, Rohwerte, Team-Regel, `none` für Tests, Ort über `get_calendar_event_by_id`, nur `eventtype course`). Rest als „Noch nicht abgedeckt“ im README. Ein Befund abgelehnt (siehe unten).
  - Belege: `moodle.sh testdata` → „ads (10 Dateien), bwl (13 Dateien), mathe0 (1 Dateien), vorkurs (1 Dateien)“; `check_manifest.py` → „165 Prüfungen ok, 0 Fehler (4 Kurse, 25 Dateien, 30 Grenzfälle)“, zweiter Lauf gleich; Mitteilungen danach 2 (vorher wachsend). Gegentest mit 12 verfälschten Manifesten in zwei Sätzen (u. a. falsches Mitternachts-Datum, erledigt falsch, Verlängerung weg, versteckte Frist, sichtbare Datei, Termin ohne Ende, fehlende Frist, falsche Rohwerte von Aufgabe und Termin, falscher Ort, veraltet, Team nicht erledigt) → alle rc 1 mit passender Meldung.
  - Nur Entwickler-Skripte und Doku, deshalb keine Regression nötig.
- **Runde 6** · 2026-12-05 21:00–21:25 · Prüfrunde mit „Frische Augen“.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich; fremde Commits ergänzten Pakete in `web/` (Karte) → `npm ci` vor der Regression (rc 0).
  - Volle Regression (`regress.sh … --build`, Stand `e91bd5b`, Datenquelle Momentaufnahmen): „8 grün, 1 rot“ (rot = `unittest`, wie Ausgangslage); 146/146, 42/42, 206/206 + 257/257, 53/53, lint 0 Warnungen, build ok, Helfer „31M“, `has-credentials` → `{"type": "result", "ok": false}` → keine Rückschritte.
  - „Frische Augen“ (Agent ohne Vorwissen, nur README): `reset` → `setup` (47 s, grün) → `testdata` → Abgleich „165 Prüfungen ok, 0 Fehler“; kam ohne Hilfe durch. Aber: mit dem README allein ließe sich M1 nicht bauen (15 Befunde): Verweise auf M1/M2/STATUS ohne Erklärung, keine Konfiguration/Testweg für Moodle, „geladene Dateien behalten ihren Namen“ ohne gemerkte Pfade falsch, Fristen-Form unvollständig (title/category/done), `accessexception` mehrdeutig, Semester/Kursliste/Titel offen, Blatt einer Aufgabe ohne Abschnitt, Download-Weg offen, Traceback nach `reset`, `validUntil`, `mkdir` fehlt, 18 vs. 19 Abschnitte, `deadlineId`-Unterschiede, `moodlewssettinglang`. Stichproben (5) alle bestätigt.
  - Selbst nachgeprüft und belegt: Download per POST mit `token` im Körper an `webservice/pluginfile.php` → 145 745 Bytes = Moodle; ohne Token Status 200 mit JSON-Fehler („Notwendiger Parameter "token" fehlt“). Übernommen: README (Etappen, Download-Weg, Fehler mit HTTP 200, gemerkte Pfade, Aufgabe ohne Abschnitt, `accessexception`-Regel, „Offen für M1“ mit Vorschlägen, „Für M2 noch festzulegen“, Test-Moodle-Voraussetzungen, leerer Datenordner, `validUntil`, 18+1 Abschnitte); `check_manifest.py` meldet nicht passendes Manifest verständlich.
  - Skeptiker (unabhängiger Agent, 18 eigene verfälschte Manifeste alle erkannt): **falsch** zwei Aussagen zur Ausgangslage (Logs liefen während `ea56afc`; R0-Befehl mit Datenquelle nicht im Protokoll) → korrigiert, Datenquelle von R0 als „nicht belegt“ markiert; **übertrieben**: M0-Teil-2 (abgegebene Aufgabe und die mit Verlängerung ohne Blatt) → beide haben jetzt ein Blatt; R4-Entscheidung „nie umbenannt“ → korrigiert; README ohne `mkdir` → behoben; Abgleich verglich `submissionstatus`/`teamsubmission` nicht und Ankündigungen nur in eine Richtung → behoben; R3 „gelesen wird nichts“ ungenau und Widerspruch LOOP.md ↔ Regel 7 → Prüfrunde nutzt jetzt `pdf-shapes`.
  - Belege nach den Korrekturen: `moodle.sh testdata` → „ads (12 Dateien), bwl (13 Dateien), mathe0 (1 Dateien), vorkurs (1 Dateien)“; `check_manifest.py` → „180 Prüfungen ok, 0 Fehler (4 Kurse, 27 Dateien, 30 Grenzfälle)“; Gegentests (Abgabestand falsch, Ankündigung fehlt, Manifest nach Reset) → rc 1 mit passender Meldung; `studi-sync pdf-shapes` mit leerem Datenordner → rc 0.
  - Entfällt mit Grund: Ende-zu-Ende (M3 fehlt), Test der Tests (keine Moodle-Unit-Tests), Fixtures (kein Aufnahme-Skript), Kreativ (Backlog ≥ 5).
- **Runde 7** · 2026-12-05 21:27–21:58 · Testgerüst und Fixtures (letzter M0-Punkt).
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, keine Überschneidung (eine andere Sitzung arbeitet in Rayyans Ordner an der Graph-Ansicht, u. a. `desktop/main.js`, `appapi/graph.py`; für M3 merken).
  - Neu: `services/ilias-sync/tests/__init__.py` (Gerüst), `test_harness.py`, `test_fixtures.py`, `test_testmoodle.py`, `tests/fixtures/moodle/` (32 Antworten + Manifest + `CHECKSUMS.json`), `dev/moodle/record_fixtures.py`; `regress.sh` lässt die Moodle-Tests immer mitlaufen (`-t .`, `MOODLE_TEST_URL`); `check_manifest.py` liest `ORDO_MOODLE_MANIFEST`; `testdata.php`: `validUntil` = Schluss von „Online-Quiz 3“.
  - Unterwegs gefunden und belegt: (1) Der erste `mod_assign_get_submission_status` legt einen leeren Abgabe-Eintrag an (`mdl_assign_submission` 3 → 4, erster Aufruf ohne `submission`, zweiter `new`) → README „Lesen verändert“, Aufnahme fragt vorab ab. (2) Moodle liefert Aufgaben nicht immer in derselben Reihenfolge → Formvergleich ohne Reihenfolge. (3) Datei-Fixtures nach Ids benannt → wackelten nach jedem `testdata` → stabile Namen.
  - Prüfer (unabhängiger Agent, Gegenproben in einer Kopie): Abnahme stimmte, aber das Gerüst ließ sich umgehen: Testmodul ohne `import tests` lief vor den anderen ungeschützt (echter `DATA_DIR`, macOS-Schlüsselbund); `ast`-Syntaxprüfung ließ `lazy import` (3.15) durch und deckte `studi_sync` nicht ab; `sesskey=…` stand 8-mal in `timeline.json`; Unterprozesse ohne Schutz; ein lokaler Proxy umging die Netzsperre; UDP, `gethostbyname`, AF_UNIX (Docker-Socket) offen; `except Exception` verschluckte die Sperre (`calendars.refresh` blieb grün); `~/Uni` als `DEFAULT_TARGET`; Fixtures von Hand änderbar; `--check` wäre nach dem Schluss des Quiz rot; `fileurl` ohne Host-Prüfung; Namenskollision; Temp-Ordner blieben liegen (45). Alle übernommen (siehe Gerüst-Beschreibung im README „Tests“).
  - Belege: `MOODLE_TEST_URL=http://localhost:8360 .venv/bin/python -m unittest discover -s tests -t . -v` → „Ran 17 tests … OK“ (zweimal, und direkt nach `moodle.sh testdata`), ohne `-t` → OK, ohne `MOODLE_TEST_URL` → „OK (skipped=2)“, `MOODLE_TEST_URL=http://localhost:8399` → failures=2 „nicht erreichbar“, fremder Host → failures „muss localhost sein“, `TZ=UTC` → OK. `record_fixtures.py` → „32 Antworten + manifest.json“, 8× `sesskey=<redacted>`, Abbruch bei fremder Adresse ließ die alten Fixtures unverändert. Test der Tests in einer Kopie (`studi_sync` nachweislich aus dem Scratchpad): Testmodul ohne `import tests` → FAIL, eingeschleuster `sesskey` → 2× FAIL (Geheimnis, Prüfsumme), geänderte Manifest-Pfade → FAIL, verschluckter Netzzugriff → unittest „OK“, aber Exit 1 mit „1 unerwartete gesperrte Netzzugriffe“. Temp-Ordner nach Läufen: 0.
  - Nur Tests und Entwickler-Skripte (außerhalb von `studi_sync/`), deshalb keine volle Regression; der Syntax-Test übersetzt aber alle 32+ Dateien unter `studi_sync/` mit Python 3.13 → grün.
- **Runde 8** · 2026-12-05 22:01–22:36 · M1: Verbindung zu Moodle.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich, keine Überschneidung.
  - Entscheidungen festgehalten (siehe „Entscheidungen“ R8): Verbindung, Schlüsselbund, Konfiguration/Befehle für M3.
  - Fehlerfälle als Fixtures: `record_fixtures.py` schaltet das Test-Moodle kurz um (neu `php/setting.php`, `moodle.sh cli`) und nimmt öffentliche Konfiguration, Anmeldung und einen Aufruf auf. Ergebnisse (belegt): App-Dienst aus → `servicenotavailable` bei der Anmeldung, `accessexception` mit vorhandenem Token; Wartung (Oberfläche) → `sitemaintenance`; Wartung (Kommandozeile) → HTML mit 503; nur SSO → Passwort geht im Test trotzdem (Konto manuell). Danach `moodle.sh check` → Normalzustand.
  - Neu: `studi_sync/moodle/__init__.py`, `client.py`, `credentials.py` (nirgends importiert), `tests/test_moodle_client.py`.
  - Volle Regression (`regress.sh … --build`, Stand `c84d553` + neue Dateien): „9 grün, 0 rot“ (unittest 34 OK, 146/146, 42/42, 206/206 + 257/257, 53/53, lint, build, Helfer).
  - Prüfer (unabhängiger Agent, Gegenproben in einer Kopie, Live-Aufrufe): **falsch**: Backslash-Trick (`http://evil.example\@localhost` → `urlsplit` sieht localhost, `requests` verbindet zu evil.example; auch über ein `wwwroot`, Passwort ginge per http dorthin; selbst nachgeprüft), localhost-Ausnahme galt für fremde Seiten, `accessexception` immer „Sign-in expired“ (auch bei verbotener Funktion/Dienst aus bei SSO), Serverfehler als „keine Moodle-Seite“, unbehandelte Ausnahmen bei kaputten Eingaben, Schlüsselbund-Konto ohne Port/Pfad und mit Groß/Klein; **Risiko**: POST folgte Weiterleitungen mit Passwort/Token im Körper, Neuanmeldung je Aufruf statt je Client (Kontosperre), Zurückstellen der Fixture-Szenarien bei Abbruch/SIGTERM unsicher, normale Testläufe schalteten das gemeinsame Test-Moodle um, Benutzer/Passwort in der Adresse; **fehlt**: Codes für Fälle mit Handlung des Nutzers, Tests zu nachsichtig (Mutanten „ohne Filter“ und „User-Agent MoodleMobile“ blieben grün, Leck-Test lief ins Leere), `showloginform`. Alle übernommen (README „Härtung nach der Prüfung in R8“). Hinweis für die Kursliste notiert.
  - Test der Tests (Kopie, `studi_sync` nachweislich aus dem Scratchpad): Erst blieben „ohne Filter-Einstellung“ (der Test las die Erwartung aus dem Client selbst) grün, und „Neuanmeldung je Aufruf“ hing endlos (Schleife ohne Obergrenze) → Test mit festen Werten, Schleife mit `range(2)`. Danach: ohne Filter → FAILED (7), Weiterleitungen folgen → FAILED (24), wwwroot fremder Host → FAILED (2), Neuanmeldung je Aufruf → FAILED (3), `accessexception` = `token_invalid` → FAILED (1). Backslash-Sperren: zwei ausgeschaltet → weiter OK, weil eine dritte (Benutzer in der Adresse) greift; Ergebnis bleibt `not_moodle`.
  - Belege nach den Korrekturen: volle Regression erneut (`regress.sh`) → „7 grün, 0 rot“; `MOODLE_TEST_URL=http://localhost:8360 .venv/bin/python -W error::ResourceWarning -m unittest discover -s tests -t .` → „Ran 43 tests … OK“ (zweimal), ohne Test-Moodle → „OK (skipped=5)“; `moodle.sh check` danach → Normalzustand; Syntax mit Python 3.13 für alle Dateien unter `studi_sync/` grün (im Testlauf enthalten).
- **Runde 9** · 2026-12-05 22:41–23:01 · Prüfrunde.
  - Orientierung: Sperre eigene, `git status` leer, launchd-Prüfsumme gleich; fremde Sitzung arbeitet in Rayyans Ordner an einer PDF-Vorschau (u. a. `desktop/main.js`, `desktop.ts`; für M3 merken).
  - Fixtures samt Fehlerszenarien: `record_fixtures.py --check --scenarios` → „44 aufgenommen, 0 Abweichungen“, danach Normalzustand.
  - Volle Regression (`regress.sh … --build`, Stand `2f13e3d`): „9 grün, 0 rot“ (43 Tests, 146/146, 42/42, 206/206 + 257/257, 53/53, lint, build, Helfer).
  - **Test der Tests** (Agent, Kopie im Scratchpad, `studi_sync` nachweislich aus der Kopie): 46 einzeln eingebaute Fehler, 28 rot, 8 unbemerkt wegen zweiter Sicherung (z. B. drei Adress-Sperren), **10 unbemerkt ohne Test**: Gruppenabgabe-Zweig, Datei gleich Ordner, Leerzeichen-Arten, Token im Log bei Netzfehler, `MoodleClient` über http, kaputter Schlüsselbund-Eintrag im Log, `url_ok` prüfte sich selbst, Abbruch bei verschluckter Sperre, nur 8/17 Fehlercodes, Verlängerung/Entwurf nur live (eigene Regel-Kopie in `test_fixtures.py`), Ersetzen von Geheimnissen nur live. Nebenbefunde: kein Zeitlimit (Endlosschleife hängt), `test_localhost_erlaubt` wackelte (`listen(1)`, 3/200).
  - **Skeptiker** (Agent; hat den Test der Tests aus R8 nachgestellt, gleiche Ergebnisse; 20 000 zufällige Adressen ohne unbehandelte Ausnahme): **falsch**: „doppelt maskierter“ Kursname (nur einfach) → korrigiert; **übertrieben**: `accessexception` bei SSO und verbotener Funktion weiter „Sign in again“ (endlos) → Code behoben; Entscheidungen R8 (Schlüsselbund-Format, Fehlercodes, HTTP-Status) veraltet → aktualisiert; M1-Haken „43 Tests“ (25 Client) → präzisiert; Temp-Ordner blieben bei Abbruch wegen gesperrtem Zugriff → behoben; `sendmsg` offen → gesperrt; README-Zahlen (17 Tests, `validUntil` 8–14 Tage) → korrigiert (59 Tests, 4–10 Tage); R4/R0-Entscheidungen veraltet → ergänzt; „Web-Services aus“ nicht als Fixture belegt → Szenario aufgenommen; SIGTERM-Zurückstellen nicht ausgeführt → selbst belegt (unten). Ergänzung zu R7: Unterprozesse erben die Umgebung (Datenordner, HOME, toter Proxy, leerer Schlüsselbund), nicht die Socket-Sperre.
  - Behoben: `client.py` (Klärung von `accessexception` mit Probe `core_webservice_get_site_info`); `tests/__init__.py` (Zeitgrenze 300 s, `sendmsg` gesperrt, Temp-Ordner auch bei Abbruch gelöscht); `check_manifest.py` (`submission_done`, `effective_due` als gemeinsame Funktionen, auch in `test_fixtures.py`); `record_fixtures.py` (`redact`, `leftover` als Funktionen; Szenario `scenario_webservices_off`); `php/setting.php` (`webservices`); neue Tests `test_rules.py` und Ergänzungen in `test_moodle_client.py`/`test_harness.py`.
  - Neue Moodle-Erkenntnis (belegt, Fixture `scenario_webservices_off_*`): Bei `enablewebservices=0` meldet die öffentliche Konfiguration den App-Dienst trotzdem als an; `token.php` → `enablewsdescription`, `server.php` → 403 ohne Inhalt.
  - Belege: Tests dreimal → „Ran 59 tests … OK“ (mit `MOODLE_TEST_URL`, `-W error::ResourceWarning`), ohne Test-Moodle „OK (skipped=5)“, danach 0 Temp-Ordner. Die 14 vorher unbemerkten Fehler erneut in einer Kopie eingebaut → alle 14 rot, und zwar schon ohne Test-Moodle. SIGTERM mitten im Szenario „App-Dienst aus“ (öffentliche Konfiguration `0 1 0`) → Exit 130, danach `1 1 0`, `moodle.sh check` ok. Regression nach den Korrekturen (`regress.sh`) → „7 grün, 0 rot“, darin „Ran 59 tests … OK“.

## Entscheidungen

Vom Loop selbst getroffen, mit Grund. Rayyan kann jede davon kippen.

- 2026-12-05 (R0): **Sitzung lief in Rayyans Ordner an, gearbeitet wird trotzdem nur im Klon.** Die Loop-Sitzung wurde in `~/Desktop/Projekt/studi-helfer` gestartet statt in `~/ordo-moodle-loop`. Alle Befehle laufen mit absoluten Pfaden im Klon; in Rayyans Ordner ändert der Loop nichts (der Sync-Hook dort holt nur die gepushten Commits). Grund: Regel 1 schützt Rayyans Ordner, nicht den Startort der Sitzung.
- 2026-12-05 (R0): **Datenkopie strenger als vorgeschrieben.** Zusätzlich zu den Ausschlüssen aus LOOP.md fehlen in `data-snapshot` auch `account.bin` (Ordo-Konto), `google-client.json` (Google-Zugang), `DevToolsActivePort`, `app.pid`, GPU-Caches, `Local State`, `debug/`. Grund: Geheimnisse bzw. Zustand der laufenden App, der Paritätstest braucht sie nicht (206/206 grün ohne sie).
- 2026-12-05 (R8, ergänzt R9): **Verbindung zu Moodle** (`studi_sync/moodle/client.py`): Basis ist das `wwwroot` aus der öffentlichen Konfiguration, nur auf demselben Host wie eingetippt; nur https außer localhost; strenge Adressprüfung; keine Weiterleitungen; Adresse aus dem Browser wird bereinigt („…/login/index.php“, „…/my/“). Anmeldeart nach `typeoflogin` und `showloginform`. Fehlercodes (vollständig im README): `unreachable`, `not_moodle`, `insecure`, `wrong_address`, `mobile_disabled`, `maintenance`, `moodle_down`, `wrong_password`, `sso_required`, `token_invalid`, `access_denied`, `password_expired`, `account_unconfirmed`, `password_reset_needed`, `account_suspended`, `policy_not_accepted`, `guest_not_allowed`, `moodle_error`; englische Texte im Stil von `common.py`. Erkannt am `errorcode`, ohne JSON am HTTP-Status (503 → Wartung, 403 → Dienst aus, 5xx → `moodle_down`). Neuanmeldung höchstens einmal je Client; `accessexception` ohne weitere Neuanmeldung über öffentliche Konfiguration und eine Probe mit `core_webservice_get_site_info` geklärt (R9).
- 2026-12-05 (R8, ergänzt R8-Härtung): **Schlüsselbund für Moodle** (`studi_sync/moodle/credentials.py`): Dienst „Ordo Moodle“, Konto „<benutzer klein>@<host>[:port][/pfad]“, Wert JSON mit `token`, ggf. `privatetoken`, bei Passwort-Anmeldung auch `password` (damit ein abgelaufenes Token still neu geholt werden kann), bei SSO nie. `MoodleToken` zeigt das Token nie in `repr`/`str`.
- 2026-12-05 (R8): **Konfiguration und Befehle (für M3 vorgemerkt, noch nicht gebaut):** `config.json` bekommt `"moodle": {"url": <wwwroot>, "username": …, "login": "password"|"sso"}` (eine Moodle-Seite je Konto), Moodle-Kurse zusätzlich `"source": "moodle"` neben dem Präfix `mdl-`; Helfer-Befehle `moodle-login`, `moodle-courses`, `moodle-sync` mit JSON über stdin. Kursliste, Titel und Semester entscheidet Runde 10 (nächster M1-Punkt).
- 2026-12-05 (R7): **Python 3.13 per Homebrew** (`brew install python@3.13`; legt nur `python3.13` an, `python3` bleibt 3.15.2). Grund: Actions baut mit 3.13, und nur ein echtes 3.13 prüft die Syntax zuverlässig (`ast.parse(feature_version=(3, 13))` ließ 3.15-Syntax durch). Rückgängig mit `brew uninstall python@3.13`.
- 2026-12-05 (R7): **Testlauf mit `-t .`** und Pflicht-`import tests` in jedem Testmodul (beides geprüft), weil `discover -s tests` ohne `-t` das Paket nicht zuerst lädt.
- 2026-12-05 (R7): **Fixtures mit Prüfsummen** (`CHECKSUMS.json`): Änderungen von Hand fallen auf; nur `record_fixtures.py` schreibt sie.
- 2026-12-05 (R6): **Prüfrunde startet den Helfer mit `pdf-shapes`** statt `has-credentials --username x`: Letzteres fragt den Dienst `Studi-Helfer ILIAS` ab, Regel 7 verbietet das. `pdf-shapes` lädt Module ohne Schlüsselbund (geprüft: `{"type": "result", "count": 0, …}`, rc 0); LOOP.md und `regress.sh` angepasst.
- 2026-12-05 (R6): **Datei-Download per POST mit Token im Körper** (belegt am Test-Moodle), Antworten mit HTTP 200 auf Fehler-JSON prüfen; **gemerkte Pfade je Datei** statt nur gerechneter (README).
- 2026-12-05 (R5): **Kurs-Termine mit Zeitspanne** (`"09:30–11:30"`) statt nur Beginn wie ILIAS-Sitzungen in `deadlines.py`. Grund: Moodle kennt die Dauer; `backend.js` zeigt Spannen mit „–“ schon für Kalender-Abos. Im README als bewusste Abweichung markiert, endgültig in M2.
- 2026-12-05 (R5): **Zweiter Testnutzer `student2`** (Dummy, meldet sich nie an), nur als Teammitglied für die Gruppenabgabe.
- 2026-12-05 (R4): **Pfad-Regel für Moodle-Dateien** (README „Pfade auf dem Mac“): Abschnitt/[Verzeichnis/]filepath/filename, ohne Nummern, Dateiname wie hochgeladen (nicht der Aktivitätsname), eindeutig nach casefold mit Zusatz „ (<Aktivitäts-Id>)“. Grund: echte Dateinamen tragen die Nummern, die Ordos Regeln (Wochen, Dokument-Art, Blätter) brauchen. (Korrigiert R6: „geladene Dateien werden nie umbenannt“ gilt nur, wenn der Abruf die vergebenen Pfade je Datei merkt; die Regel allein rechnet bei Löschen, Verschieben oder neuen Groß/Klein-Varianten anders. Gemerkte Pfade sind jetzt Teil des Plans für M1.)
- 2026-12-05 (R4): **Manifest liegt außerhalb des Repos** (`~/ordo-moodle-dev/testdata/manifest.json`): Ids und Datumsangaben hängen am Lauf; im Repo liegen nur Skript und Regel. (Seit R7 liegt zusätzlich eine Kopie als fester Stand bei den Fixtures, `tests/fixtures/moodle/manifest.json`, gleiche Ids wie die Fixtures.)
- 2026-12-05 (R2): **Eigene Compose-Datei statt `moodle-docker`.** `moodle-docker` startet Moodle mit `DEBUG_DEVELOPER`, `debugdisplay` und ohne Passwortregeln; Fehler enthalten dann `debuginfo`, das es an Unis nicht gibt (siehe R1: „token expired“ nur im Debug). Außerdem zieht es Selenium und exttests mit. Eigene Compose-Datei mit denselben offiziellen Images, produktionsnaher `config.php`, nichts aus `moodle-docker` übernommen. Der Klon `~/ordo-moodle-dev/moodle-docker` wird nicht mehr gebraucht (bleibt liegen, löscht niemand automatisch).
- 2026-12-05 (R2): **Filter „Mehrsprachiger Inhalt“ im Test-Moodle an** (auch für Namen). Grund: Viele Unis nutzen ihn, und nur so prüft `moodlewssettingfilter=true` wirklich etwas.
- 2026-12-05 (R1): **Fakt in LOOP.md korrigiert** (abgelaufenes Token, siehe README „Token“) und 7 ILIAS-Annahmen dort angehängt (markiert „ergänzt R1“). Grund: LOOP.md wird jede Runde gelesen und steuert M3; nichts an den Regeln geändert.
- 2026-12-05 (R1): **Docker Compose als CLI-Plugin per Symlink** in `~/.docker/cli-plugins/` statt `cliPluginsExtraDirs` in `~/.docker/config.json`. Grund: berührt Rayyans Docker-Konfiguration nicht; rückgängig mit `rm ~/.docker/cli-plugins/docker-compose`.
- 2026-12-05 (R0): **Python 3.15 für die venv** (wie Rayyans venv und `setup.sh`), obwohl Actions mit 3.13 baut. Ein 3.13 gab es auf dem Mac nicht (seit R7 per Homebrew da), wohl aber 3.14 (`/Library/Frameworks/Python.framework/Versions/3.14`, wie auf dem iPad; ergänzt R3). Vorschlag für das Testgerüst: ein Test prüft die Moodle-Module mit `ast.parse(..., feature_version=(3, 13))` (nur Syntax), und die Moodle-Tests laufen zusätzlich einmal mit 3.14.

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

- R5: „Bei Gruppenabgabe fehlt `lastattempt.submission` bei student1 oder steht auf ‚new‘“ → im Test-Moodle 4.5.17 nicht so: nach der Abgabe durch `student2` steht bei `student1` `submission: submitted` und `teamsubmission: submitted` (REST und `mdl_assign_submission`). Die vorgeschlagene Regel (eigene **oder** Team-Abgabe) ist trotzdem übernommen, weil sie in beiden Fällen stimmt.

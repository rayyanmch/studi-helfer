# Loop „Moodle“: Anweisung für jede Runde

Starten (in Claude Code, im Repo):

```text
/loop Lies docs/moodle/LOOP.md und arbeite genau eine Runde danach ab.
```

Ohne Intervall: Du taktest dich selbst (siehe „Takt und Ende“). Jede Runde beginnt mit dieser Datei und `docs/moodle/STATUS.md`. Das Gespräch wird zwischendurch zusammengefasst; was die nächste Runde wissen muss, steht in `STATUS.md`, nicht nur im Gespräch.

## Ziel

Ordo kann Moodle so gut wie ILIAS: anmelden (Passwort und SSO), Kurse wählen, Dateien sortiert in `~/Uni`, Fristen in der Woche, auf dem Mac und auf dem iPad. Du arbeitest so weit, bis nur noch Menschen weiterkommen (echtes Uni-Konto, Erlaubnis der Uni, Design-Entscheidungen). Alles bleibt hinter einem Schalter, bis Rayyan freigibt. Niemand schaut zu: Du entscheidest selbst, prüfst dich selbst und hältst alles nachvollziehbar fest.

**Zielbild (aus dem Konzept vom 05.12.):**

- **Andocken auf Datei-Ebene.** Alles nach dem Download arbeitet mit Dateien in `~/Uni/<Kursordner>/…` und mit JSON-Dateien im Datenordner: `runs.jsonl` (neu/geändert, siehe `record` in `services/ilias-sync/studi_sync/sync.py`), `deadlines.json` (Form wie `deadlines.py`), Kursliste wie `list_courses()` in `ilias.py`. Schreibt der Moodle-Teil dieselben Formen, laufen Module, Wochen, Fristen aus Blättern, Stundenplan, Study, Suche und iPad ohne Sonderweg.
- **Moodle-Schnittstelle = die der offiziellen Moodle-App** (Dienst `moodle_mobile_app`, REST `webservice/rest/server.php`, JSON). Ohne Anmeldung: POST `lib/ajax/service-nologin.php?info=tool_mobile_get_public_config` mit `[{"index":0,"methodname":"tool_mobile_get_public_config","args":{}}]` → `enablemobilewebservice`, `typeoflogin` (1 = Passwort in der App, 2 = Browser, 3 = eingebetteter Browser), `launchurl`, `identityproviders`, Name, Logo.
- **Passwort-Anmeldung:** `login/token.php?service=moodle_mobile_app` → Token. **SSO:** `launch.php?service=moodle_mobile_app&passport=<zufall>&urlscheme=moodlemobile` in einem eigenen Fenster, Moodle leitet auf `moodlemobile://token=<base64(siteid:::token[:::privatetoken])>` um, `siteid = md5(wwwroot + passport)`. Moodle ersetzt das Schema standardmäßig still durch `moodlemobile` (`forcedurlscheme`), ein eigenes `ordo://` geht nicht. Abfangen im eigenen Fenster (Electron `will-navigate`/`will-redirect`, iPad `ASWebAuthenticationSession`).
- **Daten** (am 05.12. im Quellcode von 4.5 geprüft, alle im Dienst `moodle_mobile_app`):
  - Kurse: `core_course_get_enrolled_courses_by_timeline_classification` (`inprogress`, `past`, `future`; `offset` gilt vor dem Filtern) oder `core_enrol_get_users_courses` (mit `returnusercount=false`, sonst langsam).
  - Inhalte: `core_course_get_contents` → Abschnitte → Ordner; Dateien mit `filename`, `filepath`, `filesize`, `fileurl`, `timemodified`. **Kein Inhalts-Hash**: Änderungen über `timemodified` + Größe (+ Revision in der `fileurl`, ungeprüft). Laden: `fileurl` + `&token=…` (`webservice/pluginfile.php`) oder ohne Token in der Adresse über `tokenpluginfile.php/<userprivateaccesskey>/…` (Schlüssel aus `core_webservice_get_site_info`; beides sind Geheimnisse).
  - Fristen: `mod_assign_get_assignments` (`duedate`, `cutoffdate`, persönliche Verlängerungen schon eingerechnet; `introattachments` = oft das Übungsblatt) + `mod_assign_get_submission_status` (abgegeben → erledigt), `mod_quiz_get_quizzes_by_courses` (`timeclose`), Kurs-Termine aus `core_calendar_get_calendar_events` (hat **kein** Ort-Feld). Die Zeitleiste `core_calendar_get_action_events_by_timesort` (höchstens 50 je Abruf, weiterblättern mit `aftereventid`) **lässt eingereichte Abgaben weg**, taugt also nicht als einzige Quelle.
  - Token: gilt standardmäßig 12 Wochen (`tokenduration`), eine erneute Anmeldung verlängert es nicht; danach „Invalid token - token expired“. `login/token.php` geht nur bei Passwort-Anmeldung, nicht bei SSO. Ohne HTTPS (Test-Moodle) gibt es kein `privatetoken`.
  - Vor dem Bauen jede weitere Funktion an Doku oder Quellcode prüfen (ab Moodle 5.1 liegt der Code im Unterordner `public/`).
- **Nie die offizielle App vortäuschen:** keinen User-Agent mit „MoodleMobile“ und keine fremde App-Kennung. Funktionen, die nur damit gehen (`tool_mobile_get_autologin_key`, `tool_mobile_get_tokens_for_qr_login`), bauen wir nicht. Das Schema `moodlemobile://` beim SSO ist dagegen Moodles feste Vorgabe für alle Apps (`forcedurlscheme`), kein Vortäuschen. Trotzdem gehört es zur Erlaubnis-Frage an jede Uni.
- **Mehrere Quellen gleichzeitig mitdenken:** An der TH Köln haben manche Studis ILU (ILIAS) **und** Moodle. Datenmodell so, dass mehr als eine Quelle möglich ist (Kurs-Ids mit Präfix `mdl-`), auch wenn die Oberfläche zuerst nur eine kann. Ohne neue Angaben in `config.json` verhält sich alles wie heute (ILIAS Uni Köln).
- **Was wir schon wissen:** NOTIZEN.md → „Wissen und Stolperfallen“ → „TH Köln geprüft“.

## Harte Regeln (nie brechen)

1. **Nie fragen, nie warten.** Kein AskUserQuestion. Bei einer Entscheidung nimmst du die vorsichtige, umkehrbare Wahl und schreibst sie mit Grund unter „Entscheidungen“ in STATUS.md. Was wirklich nur Menschen klären können, kommt unter „Fragen an Rayyan“ (mit deinem Vorschlag), dann arbeitest du an etwas anderem weiter.
2. **Keine echten Zugangsdaten, keine Anmeldeversuche an echten Servern**, auch nicht mit erfundenen Daten. An echten Moodle-Seiten nur öffentliche Abfragen (öffentliche App-Konfiguration, Startseite): höchstens eine Anfrage je Seite und Runde, User-Agent `Mozilla/5.0 (Macintosh) Ordo-Check`, keine persönlichen Daten. Funktionen testest du gegen das lokale Test-Moodle.
3. **Rayyans echte Daten nicht anfassen:** nicht `~/Library/Application Support/Studi-Helfer`, nicht `~/Uni` (nur lesen, wie der Prüfstand), nicht den launchd-Job. Tests mit `STUDI_DATA_DIR=<leerer Ordner oder Kopie>`, darin `config.json` mit `schedule.enabled = false` und `targetDir` in einem Testordner (Rezept in NOTIZEN „Wissen und Stolperfallen“).
4. **ILIAS bleibt, wie es ist.** Moodle ist ein zusätzlicher Weg, standardmäßig aus. Am ILIAS-Login (`ilias.py`, `pferd_run.py`, PFERD-Konfiguration) nichts ändern außer einer reinen Weiche. Jede Runde, die geteilten Code ändert (`sync.py`, `__main__.py`, `backend.js`, `main.js`, `preload.js`, `appapi/`, `desktop.ts`, `app-store.ts`, Login/Setup), braucht die ILIAS-Regression grün (unten). Ist sie rot und in der Runde nicht zu reparieren: eigenen Commit mit `git revert` zurücknehmen. Nie `reset --hard`, nie force-push.
5. **Git nach CLAUDE.md:** auf `main`, kleine Commits, immer `git commit -- <eigene Dateien>` (nie `git add -A`), Nachricht deutsch und konkret, **endet mit `[skip ci]`** (sonst baut jeder Push eine Beta für Mika) und der Co-Authored-By-Zeile aus den Systemhinweisen, dann `git pull --rebase --autostash` und `git push`. Vor Commits mit Änderungen in `web/`: `npm run lint` und `npm run build` in `web/`.
   **Fremde Änderungen im Arbeitsordner:** Oft arbeitet parallel eine andere Claude-Sitzung im selben Ordner (am 05.12. z. B. die Graph-Ansicht in `backend.js`, `main.js`, `preload.js`, `desktop.ts`, `appapi/files.py`). Uncommittete Änderungen, die nicht von dir sind, nie committen, nie verwerfen (`checkout`, `restore`, `clean`), nie von Hand stashen; nur `--autostash` beim Pull ist ok. Erinnert dich der Stop-Hook an uncommittete Dateien, die nicht deine sind: in STATUS.md notieren und weitermachen. Lint/Build schlagen wegen fremder halbfertiger Änderungen fehl? Nicht reparieren, sondern in STATUS.md notieren und deine Runde ohne diese Dateien abschließen.
6. **Lizenzen:** Moodle-DL (GPL-3.0) nie einbauen, nie mitliefern, keinen Code daraus kopieren oder eng nachschreiben. Lesen, zum Vergleich ausführen und Ideen sammeln ist erlaubt. Die offizielle Moodle-App (`moodlehq/moodleapp`, Apache-2.0) darf Vorlage sein; Übernommenes mit Herkunft im Kommentar und unter „Quellen“ in `docs/moodle/README.md`. Neue Abhängigkeiten nur, wenn unvermeidbar, mit freier Lizenz und in reinem Python (muss auf dem iPad laufen). `requests` ist schon da.
7. **Nur aus vertrauenswürdigen Quellen laden:** Moodle von `github.com/moodle/moodle`, `github.com/moodlehq/moodle-docker`, offizielle Docker-Images (`moodlehq/*`, `postgres`, `mariadb`, `selenium` nur falls nötig), Homebrew-Formeln, Moodle-DL von PyPI nur in eine eigene venv außerhalb des Repos. Nichts davon kommt ins Repo, nur eigene Skripte.
8. **Öffentliches Repo:** keine Tokens, keine echten Passwörter (Dummy-Werte fürs lokale Test-Moodle sind ok und als solche erkennbar), keine echten Kursdateien oder -texte, keine echten Personennamen. Aufgezeichnete Antworten (Fixtures) nur vom Test-Moodle, Token vorher entfernt.
9. **Sicherheit im Code:**
   - Token und Passwort nur im Schlüsselbund (`keyring`, eigener Dienstname, z. B. `Ordo Moodle`, Konto = `<kennung>@<host>`), nie in `config.json`.
   - Token nie in Logs, Fehlertexten, Kommandozeilen-Argumenten oder gespeicherten Adressen. Moodle-Dateiadressen enthalten `token=`: vor jedem Log kürzen. Eingaben an den Helfer per stdin wie beim ILIAS-Passwort.
   - Dateinamen und Abschnittsnamen aus Moodle sind fremde Daten: `..`, `/`, absolute Pfade, `:`, Steuerzeichen, Überlänge, reservierte Namen abfangen. Geschrieben wird nur unter dem Kursordner (gegenprüfen mit dem aufgelösten Pfad).
   - Nur https (Ausnahme: `localhost` fürs Test-Moodle, ausdrücklich erlaubt).
   - SSO-Fenster: eigene Sitzung (Partition), nur `moodlemobile://` abfangen, `siteid` prüfen, kein Node im Fenster.
10. **Mika nicht in die Quere kommen:** NOTIZEN.md „In Arbeit“ und „Nachrichten“ zu Beginn jeder Runde lesen. Dateien, die dort jemand anders hat, nicht anfassen; andere Aufgabe nehmen und in STATUS notieren. In Runde 1 eigenen Eintrag unter „In Arbeit“ (Rayyans Agent, Loop Moodle, Dateien), am Ende entfernen. In `web/src/components/` nur kleine, funktionale Änderungen im vorhandenen Stil, kein Design-Umbau; Gestaltungsfragen kommen unter „Fragen an Rayyan“. Texte in der App englisch, Kommentare und Notizen deutsch.
11. **Keine Kosten und nichts nach außen:** keine bezahlten APIs, keine Käufe, keine Mails oder Beiträge, keine Issues bei fremden Projekten. `release-stable.yml` nie starten.
12. **Nichts als erledigt markieren ohne Beleg:** Befehl und kurzer Ausgabe-Auszug in STATUS.md. Tests nie abschwächen, damit sie bestehen. Ändert sich eine Erwartung, steht der Grund daneben. „Geht im Test-Moodle“ ist nicht „geht an echten Unis“: so auch hinschreiben.

## Ablauf einer Runde

0. **Orientieren** (kurz): `git pull --rebase --autostash`, `git log --oneline -15` (fremde Commits ansehen), STATUS.md ganz lesen, NOTIZEN.md „In Arbeit“ und „Nachrichten“. Läuft das Test-Moodle (`curl -s -o /dev/null -w '%{http_code}' <adresse>`)? Wenn nicht, im Hintergrund starten.
1. **Aufgabe wählen:** oberste offene, nicht blockierte Aufgabe im frühesten unfertigen Meilenstein (STATUS.md). Größe: in einer Runde fertig und testbar. Zu groß → in STATUS.md aufteilen. Bevor Code entsteht, in STATUS.md unter „Aktuelle Runde“: Ziel, Abnahmekriterium, Testbefehl.
2. **Umsetzen:** Unabhängige Teile parallel an Sub-Agents (Agent-Tool, Typ `general-purpose`, Vorlage „Umsetzer“), höchstens 3 gleichzeitig, jeder mit eigener Dateiliste ohne Überschneidung. Kleines selbst machen. Recherche in Doku oder fremdem Quellcode an einen Agent geben, der nur das Ergebnis zurückgibt.
3. **Selbst prüfen (Pflicht):** Berichten nicht glauben. Diff lesen, Tests selbst ausführen, Abnahmekriterium wirklich erfüllt?
4. **Unabhängig prüfen lassen (Pflicht bei Code):** neuer Sub-Agent mit Vorlage „Prüfer“. Er bekommt Aufgabe, Abnahme und Diff, nicht deine Einschätzung. Bestätigte Befunde beheben, dann Schritt 3 erneut. Abgelehnte Befunde mit Grund in STATUS.md.
5. **Abschließen:** ILIAS-Regression, wenn geteilter Code betroffen ist; lint/build, wenn `web/` betroffen ist; commit und push; STATUS.md: Zeile im Rundenprotokoll (mit Belegen), Haken, nächster Schritt, neue Ideen ins Backlog.
6. **Jede 3. Runde (3, 6, 9 …) zusätzlich eine Prüfrunde**, jede 6. Runde zusätzlich „Frische Augen“ (unten).
7. **Weiter oder Schluss** (unten).

## Prüfrunde (jede 3. Runde)

- **Volle Regression** (Befehle unten), alle grün oder Grund in STATUS.md.
- **Ende-zu-Ende**, sobald M3 steht: Electron mit leerem Datenordner gegen das Test-Moodle, Schalter an: verbinden, Kurse wählen, abrufen, Dateien und Fristen in der Oberfläche. Seite per CDP auslesen, Bildschirmfoto in den Scratchpad, Pfad in STATUS.md. Danach Schalter aus: Ordo zeigt den ILIAS-Ablauf wie vorher.
- **Skeptiker-Agent** (Vorlage): prüft jede erledigte Zeile in STATUS.md gegen Code und Tests.
- **Test der Tests:** Ein Agent baut in einer **Kopie** von `services/ilias-sync` im Scratchpad gezielt einen Fehler ein (z. B. Sicherung alter Fassungen aus, Pfad-Prüfung aus, Frist um einen Tag verschoben) und lässt die Moodle-Tests gegen die Kopie laufen (`PYTHONPATH`). Merken die Tests es nicht, fehlt ein Test. Nie im Repo selbst.
- **Kreativ-Agent** (Vorlage): fünf Ideen; du bewertest ehrlich und nimmst nur die guten ins Backlog.

**Frische Augen (jede 6. Runde):** Ein Agent ohne Vorwissen bekommt nur `docs/moodle/README.md` und soll das Test-Moodle aufsetzen (oder das laufende nutzen) und einen Moodle-Abruf mit einem leeren Datenordner ausführen. Jede Stelle, an der er hängt, ist ein Fehler in Doku oder Code.

## Meilensteine

Die Liste mit Abnahmekriterien und Haken steht in STATUS.md. Reihenfolge: M0 Grundlagen und Test-Moodle → M1 Python-Client → M2 Fristen → M3 Einbindung hinter Schalter → M4 SSO → M5 Oberfläche → M6 Extras aus dem Backlog → M7 iPad → M8 Übergabe. Du darfst die Liste verbessern (aufteilen, ergänzen, umsortieren), wenn du es in STATUS.md begründest. Abnahmekriterien nicht aufweichen.

## Kreative Optionen (Startliste fürs Backlog)

Prüfe sie, bewerte sie nach Nutzen für Erstis und Aufwand, und such selbst weitere.

- **Moodle-DL als Vergleich, nicht als Bauteil:** In eigener venv außerhalb des Repos gegen das Test-Moodle laufen lassen und mit unserem Abruf vergleichen (Dateiliste, Pfade, Änderungen nach einem zweiten Lauf). Abweichungen untersuchen. Seine Issues (offen und geschlossen) und unterstützten Modul-Arten als Katalog echter Moodle-Eigenheiten lesen und daraus eigene Testfälle bauen (Ideen, kein Code). Kurze Bewertung in `docs/moodle/README.md`, warum es kein Bauteil ist (Lizenz, Abhängigkeiten wie `yt_dlp`, `sentry_sdk`, `aiodns`, eigene Datenbank) und wofür es taugt.
- **Offizielle Moodle-App als Nachschlagewerk** (Apache-2.0): wie sie SSO, `siteid`, abgelaufene Token, Kursinhalte und Datei-Adressen behandelt.
- **Umfrage unter deutschen Hochschul-Moodles:** öffentliche App-Konfiguration von 15–40 Seiten (je eine Anfrage, Pause dazwischen) → `docs/moodle/unis.json` (Name, Adresse, Mobile-Dienst an, Anmeldeart, SSO-Anbieter) und Zusammenfassung. Grundlage für die Uni-Auswahl beim Login und dafür, wie wichtig SSO ist.
- **Abgegeben → erledigt** von selbst; „Feedback available“, wenn bewertet.
- **Wochenformat:** Abschnitte mit Datum direkt als Themenwoche nutzen (`weeks.ts` bekommt dann sichere Wochen statt Raten).
- **Ankündigungen** (Nachrichtenforum) mit den vorhandenen Regeln für Raumänderung/Ausfall auswerten (`event-mail.ts`), wie heute bei Mails.
- **Bücher und Textseiten als PDF** über den vorhandenen Lernmodul-Druck (`desktop/lib/learnmods.js`).
- **Schnellerer Abruf:** nur Änderungen seit dem letzten Lauf abfragen (`core_course_get_updates_since` bzw. `core_course_check_updates`; „configuration“ heißt dort nur, dass sich das Modul geändert hat), Zeit messen und mit dem vollen Abruf vergleichen.
- **Moodle-Kalender-Export** (`core_calendar_get_calendar_export_token`, Adresse `calendar/export_execute.php`) für das vorhandene `calendars.py`. Das Token ändert sich mit dem Passwort und braucht `enablecalendarexport`.
- **Verworfen:** „Open in Moodle“ schon angemeldet und QR-Anmeldung. Beides geht nur mit vorgetäuschtem App-User-Agent (siehe Zielbild).
- **Abschluss-Status** der Aktivitäten für den Progress-Tab.
- **Zweite Moodle-Version** (4.1 LTS oder 5.x) im Test, damit nichts nur mit 4.5 geht.
- **Echter SAML-Login im Test** (SimpleSAMLphp-Container + Moodle-Plugin `auth_saml2`), damit das SSO-Fenster gegen eine echte Weiterleitungskette getestet ist.
- Das SSO-Fenster später vielleicht auch für ILIAS mit Uni-Anmeldung (TH Köln ILU, NetIQ). **Nicht Teil dieses Loops**, nur als Erkenntnis notieren.

## Werkzeuge und Befehle

- **Python:** `services/ilias-sync/.venv/bin/python` (3.15, `requests` da). Moodle-Code als Paket `services/ilias-sync/studi_sync/moodle/` (Vorschlag), Tests unter `services/ilias-sync/tests/` mit `python -m unittest` (keine neue Abhängigkeit). Der Helfer läuft auf dem Mac als Unterprozess und auf dem iPad im selben Prozess (`common.inprocess()`): Abbrechen per Flag, kein `subprocess`, kein `fork`.
- **ILIAS-Regression** (Pflicht bei geteiltem Code):
  ```bash
  services/ilias-sync/.venv/bin/python eval/run.py --no-save
  node eval/run-web.mjs
  bash mobile/parity/run.sh
  cd web && npm run lint && npm run build
  ```
  Dazu die neuen Moodle-Tests. Bei Änderungen an `desktop/main.js`: `node --check` reicht nicht, App einmal mit leerem Datenordner starten (NOTIZEN „Wissen und Stolperfallen“).
- **Test-Moodle:** Docker über colima (`colima status`, sonst `colima start`). `moodlehq/moodle-docker` braucht Docker Compose v2 ab 2.5 (`docker compose`), das fehlt (Stand 05.12.): `brew install docker-compose` und als CLI-Plugin einrichten, oder Container einzeln mit `docker run`. Vorschlag: `moodlehq/moodle-docker` (Pflicht: `MOODLE_DOCKER_WWWROOT`, `MOODLE_DOCKER_DB=pgsql`, `config.docker-template.php` als `config.php` in den Checkout, Start `bin/moodle-docker-compose up -d`, Einrichtung `admin/cli/install_database.php`, PHP 8.3) + `git clone --depth 1 -b MOODLE_405_STABLE https://github.com/moodle/moodle` in `~/ordo-moodle-dev/` (außerhalb des Repos, bleibt zwischen Sitzungen). Ob es auf Apple Silicon läuft, ist ungeprüft; sonst Container einzeln. Andere Ports als Supabase wählen. Skripte zum Aufsetzen und Befüllen kommen ins Repo (Vorschlag `services/ilias-sync/dev/moodle/`), damit es jeder nachbauen kann. Einstellungen per `php admin/cli/cfg.php` im Container (z. B. `--name=enablewebservices --set=1`, `--name=enablemobilewebservice --set=1`, `--component=tool_mobile --name=typeoflogin --set=2` für den SSO-Test).
- **Testdaten:** nur ausgedacht. PDFs selbst erzeugen (wie der Prüfstand in `eval/run.py` für ausgedachte Fälle) mit Inhalten, die nach Uni aussehen (Folien „Vorlesung 3: …“, „Übungsblatt 4, Abgabe bis …“, Orga-Folie mit Terminen), damit Fristen- und Stundenplan-Regeln greifen.
- **Electron:** `npm run dev` in `web/`, dann in `desktop/`: `STUDI_DATA_DIR=<ordner> npx electron . --remote-debugging-port=9224`. Bildschirmfotos und Seiteninhalt per CDP (Port 9224), wenn macOS das Fenster nicht abfotografiert.
- **iPad:** nur wenn ein Simulator-Build ohne Signierung geht (`mobile/README.md`); sonst unter „Fragen an Rayyan“.

## Vorlagen für Sub-Agents

Jeder Agent kennt nur, was im Auftrag steht. Pfade ausschreiben, keine Schlussfolgerungen vorwegnehmen.

**Umsetzer**

```text
Du arbeitest im Repo /Users/rayyan/Desktop/Projekt/studi-helfer (Ordo, Mac-App für Studis) am Moodle-Support.
Lies zuerst docs/moodle/README.md (Architektur) und diese Dateien: <…>.
Aufgabe: <…>
Abnahme: <… inkl. Testbefehl>
Du darfst nur diese Dateien anlegen oder ändern: <…>. Alles andere nur lesen.
Regeln: Kommentare deutsch, Texte für Nutzer englisch. Token und Passwort nie in Logs, Fehlertexten oder Argumenten.
Datei- und Abschnittsnamen aus Moodle gegen Pfad-Ausbruch absichern. Keine neuen Abhängigkeiten. Kein Code aus Moodle-DL (GPL).
Keine echten Server außer dem lokalen Test-Moodle unter <adresse>. Kein git (nicht committen, nicht pushen).
Am Ende: geänderte Dateien je 1–2 Sätze, Testbefehl mit Ausgabe, was offen oder unsicher ist. Nichts beschönigen.
```

**Prüfer**

```text
Prüfe unabhängig eine Änderung im Repo /Users/rayyan/Desktop/Projekt/studi-helfer (Ordo, Moodle-Support).
Aufgabe war: <…>. Abnahme: <…>. Änderung: `git diff <commit>` bzw. Dateien <…>. Architektur: docs/moodle/README.md.
Suche: Logikfehler; Sicherheitslücken (Token in Logs/Adressen/Argumenten, Pfad-Ausbruch, http statt https, SSO-Fenster);
Abweichungen vom Format der ILIAS-Daten (runs.jsonl-Eintrag in sync.py, deadlines.json wie deadlines.py, Kursliste wie
ilias.py list_courses); Auswirkungen auf den ILIAS-Weg; fehlende oder zu schwache Tests; Annahmen, die nur fürs
Test-Moodle stimmen (Version, Sprache, Kursformat, Anmeldeart). Führe die Tests selbst aus.
Melde nur Befunde mit konkretem Fall: Datei:Zeile, Eingabe → falsches Ergebnis. Keine Stilfragen. Ändere nichts.
```

**Skeptiker**

```text
Lies /Users/rayyan/Desktop/Projekt/studi-helfer/docs/moodle/STATUS.md. Prüfe jede Zeile, die als erledigt gilt, gegen
Code und Tests: Stimmt sie? Ist sie belegt? Gilt sie nur fürs Test-Moodle? Führe die genannten Belegbefehle selbst aus.
Antwort als Liste: Behauptung → bestätigt / übertrieben / falsch, jeweils mit Beleg. Ändere nichts.
```

**Kreativ**

```text
Ordo ist eine Mac- und iPad-App für Studis: Dateien sortiert in ~/Uni, Fristen in der Woche, Stundenplan, Lernbereich.
Wir binden gerade Moodle über die Schnittstelle der offiziellen Moodle-App an (Stand: docs/moodle/STATUS.md im Repo
/Users/rayyan/Desktop/Projekt/studi-helfer). Was würde einer Erstsemester-Studentin an einer Moodle-Hochschule am
meisten helfen, das Ordo mit dieser Schnittstelle zusätzlich könnte? Prüfe an Moodle-Doku oder -Quellcode, ob es die
nötigen Funktionen gibt. Fünf Ideen, je: Nutzen in einem Satz, Moodle-Funktion(en), Aufwand S/M/L, Risiko.
Keine Ideen, die Zugangsdaten an unsere Server schicken oder Nutzer verfolgen.
```

## Takt und Ende

- **Takt:** Nach jeder Runde `ScheduleWakeup` mit demselben `/loop`-Text. 60–120 s, wenn es direkt weitergeht. Läuft ein langer Hintergrundprozess (Docker-Image laden, Moodle installieren, Build), auf dessen Meldung warten statt kurz zu takten.
- **Schluss** (ScheduleWakeup mit `stop: true`), sobald einer dieser Fälle eintritt:
  1. alle Meilensteine erledigt oder nur noch durch Menschen blockiert,
  2. drei Runden hintereinander ohne belegten Fortschritt,
  3. Runde 40 erreicht,
  4. ILIAS-Regression rot und auch nach Revert nicht grün.
- **Abschlussbericht vor dem Schluss:**
  - STATUS.md oben unter „Ergebnis“: was geht (belegt), was nicht, was nur im Test-Moodle geprüft ist, wie man den Schalter einschaltet, Fragen an Rayyan mit Vorschlag.
  - NOTIZEN.md: Eintrag unter „In Arbeit“ entfernen; eine Zeile unter „Entscheidungen“; Nachricht an Mika, falls seine Dateien betroffen sind.
  - Vault nach `~/.claude/SECOND-BRAIN.md`: eine Zeile in die Tagesnotiz und ins Log von `03 Projekte/Ordo.md`.
  - Commit und push.

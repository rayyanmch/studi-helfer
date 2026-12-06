# Moodle für Ordo

Ordo holt heute alles aus dem ILIAS der Uni Köln (PFERD + eigene Abrufe). Dieser Ordner beschreibt, wie Moodle als zweite Quelle dazukommt: anmelden (Passwort oder SSO), Kurse wählen, Dateien sortiert in `~/Uni`, Fristen in der Woche, auf dem Mac und auf dem iPad.

- **Stand:** in Arbeit, siehe `STATUS.md`. Der Moodle-Code (Verbindung, Kursliste, Datei-Abruf) ist gebaut, aber noch nicht in die App eingebunden (M3); ausprobieren siehe „Abruf von Hand (M1)“. Alles kommt hinter einen Schalter, der standardmäßig aus ist.
- **Etappen** (Haken und Belege in `STATUS.md`): M0 Grundlagen und Test-Moodle · M1 Python-Client im Helfer (Anmeldung per Passwort, Kursliste, Dateien laden; noch nicht in der App) · M2 Fristen · M3 Einbindung in Helfer und App hinter dem Schalter · M4 Anmeldung per SSO · M5 Oberfläche · M6 Extras · M7 iPad · M8 Übergabe. „Runde“ meint einen Durchgang des Loops, „Prüfer“ einen unabhängigen Agenten, der jede Änderung gegenliest.
- **Wer baut:** der autonome Loop nach `LOOP.md` (eigener Klon `~/ordo-moodle-loop`).
- **Was gilt für echte Unis:** Geprüft wird gegen ein lokales Test-Moodle. „Geht im Test-Moodle“ heißt nicht „geht an jeder Uni“. Was an echten Seiten öffentlich geprüft wurde, steht unter „Quellen“.

## Architektur

### Grundidee: gleiche Dateien, gleiche JSON-Formen

Alles, was Ordo nach dem Download macht (Module, Themenwochen, Fristen aus Blättern, Stundenplan aus Orga-Folien, Seitenformat, Volltextsuche, Study, iPad), liest nur zwei Dinge:

1. die Dateien unter `<targetDir>/<Kursordner>/…`,
2. JSON-Dateien im Datenordner (`~/Library/Application Support/Studi-Helfer`, im Test `STUDI_DATA_DIR`).

Der Moodle-Teil ersetzt deshalb nur das, was heute PFERD und die ILIAS-Abrufe tun. Er schreibt dieselben Dateien in denselben Formen. Dann laufen alle Schritte danach ohne Sonderweg.

```text
Electron (desktop/)          Python-Helfer (services/ilias-sync/studi_sync)       Quelle
  main.js, lib/backend.js ──▶  __main__.py ── sync.py ──┬─ PFERD (ILIAS) ───────▶ ILIAS Uni Köln
  (iPad: appapi/, gleich)                               └─ moodle/ (neu) ───────▶ Moodle REST (Dienst moodle_mobile_app)
            ▲                                │
            └──── liest ──── Dateien in <targetDir>/<Kursordner>/ + JSON im Datenordner
```

### Andockpunkte im heutigen Code

Diese Formen muss der Moodle-Teil genau treffen. Stand: `main` am 2026-12-05.

**1. Ergebnis eines Abrufs: Eintrag in `runs.jsonl`**

- Geschrieben am Ende von `_sync_logged()` in `services/ilias-sync/studi_sync/sync.py` (Variable `record`).
- Felder: `id` (Startzeit in Sekunden als Text), `start`, `end`, `duration`, `trigger` (`auto`/`manual`), `status` (`ok`, `error`, `offline`, `login`, `cancelled`), `attempts`, `exit`, `iliasDown`, `courses`, `initialCourses`, `added`, `changed`, `deleted`, `problems`.
- `courses` hat je Kurs-Id `{title, status, added, changed, problems, duration?}`. `status` ist `waiting`, `running`, `done`, `error` oder `cancelled` (Klasse `Run` und `_after_pferd()`).
- `added`, `changed`, `deleted` sind Listen von `{course, path}`. Bei `changed` kommt `previous` dazu: der absolute Pfad der gesicherten alten Fassung.
- **`path` ist relativ zum Kursordner**, nicht zu `targetDir`. Grund: `recentChanges()` in `desktop/lib/backend.js` baut den Schlüssel `` `${course}\u0000${path}` `` und vergleicht ihn mit `` `${courseId}\u0000${f.rel}` `` aus `listFiles()`. Dort ist `f.rel = path.relative(<Kursordner>, Datei)`, so wie `readdir` den Namen von der Platte liest. Die Unicode-Form (NFC/NFD) muss also gleich sein wie auf der Platte, sonst wird eine neue Datei nie „New“.
- Kurse in `initialCourses` (und jeder Kurs in seinem ersten Lauf) zählen in `recentChanges()` nicht als neu. Der erste Import füllt also nicht „New“.
- Kursordner = `<targetDir>/<c.folder>`. `folder` vergibt `saveSetup()` in `desktop/main.js` einmal (Vorschlag aus `folderName(title)`). `applyLayout()` in `backend.js` verschiebt die Ordner danach ins Modul-Layout (`<Modul>/<Teil>`). Fehlt `folder`, rechnen `sync.py`, `listFiles()` und `appapi/files.py` mit `folder_name(title)`, `sheets.py`, `orga.py`, `pdfshape.py` und `textindex.py` dagegen mit dem rohen Titel. Moodle-Kurse brauchen deshalb immer ein `folder`.

- **Moodle (gebaut R14, `studi_sync/moodle/run.py`):** `sync_courses(run, client, courses, target)` trägt die Moodle-Kurse in einen `sync.Run` ein wie der PFERD-Weg (`start_course`/`finish_course`, Kursstatus done/error/cancelled, `added`/`changed` als `{course, path}` mit `previous`, `problems` als `{course, message}`, Zwischenstand über `run.state(moodleProgress=…)`); `run_once(...)` schreibt einen eigenständigen Moodle-Lauf mit genau den Feldern von `record` nach `runs.jsonl` und `state.json`. Status wie sync.py: `offline`, wenn alle Probleme Netzfehler sind; `login` nur, wenn eine neue Anmeldung hilft (`token_invalid`, `wrong_password`, `sso_required`), sonst `error` mit Text (Richtlinie, abgelaufenes Passwort, gesperrtes Konto löst der Studi auf der Moodle-Seite). Ein Kurs mit unerwartetem Fehler (volle Platte, Kursordner ist eine Datei) wird `error`, der Lauf läuft weiter. Pfade in der Form, die `readdir` liefert (`files.disk_form`; HFS+ speichert NFD). Geprüft mit `recent_changes()` aus dem Python-Port der App (gleiche Regel wie `recentChanges()` in backend.js; beide filtern nicht nach Kurs-Ids): neue und geänderte Moodle-Dateien werden „New“, auch mit NFD-Namen, der erste Import nicht.
- **Für M3 aus der Prüfung R14:** `sync.py` darf `moodle.run` nur in einer Funktion importieren (`moodle/run.py` importiert `sync` beim Laden, oben in sync.py gäbe es einen Kreisimport); `sync_courses` füllt bewusst nicht `run.live` (`_after_pferd` übernähme es ein zweites Mal); `iliasDown` gibt es für Moodle nicht (Text „Moodle isn't responding“ fehlt, `internet_ok()` wie in sync.py nutzen); Mitteilungen und Texte nennen ILIAS; ein dauerhaftes Problem („couldn't read the assignments …“) macht den Kurs bei jedem Lauf `error` (keine Dauer für die Restzeit, auf dem Mac jedes Mal eine Mitteilung) – als Hinweis statt Problem führen?; ein späterer Befehl `moodle-sync` braucht die Sperre `_exclusive`, den SIGTERM-Handler (nur Flag) und ein Log wie `sync()`.

**2. Fortschritt: `state.json`**

- `Run.state()` in `sync.py` schreibt laufend `{running, pid, trigger, startedAt, currentCourse, order, courses, initialCourses, etaSeconds, etaAt, …}`. Am Ende schreibt `_sync_logged()` `{running: false, lastEnd, lastStatus}`.
- Electron beobachtet die Datei, egal wer den Lauf gestartet hat. Die Restzeit (`eta()`) rechnet mit den Kursdauern früherer Läufe (`course_history()` aus `runs.jsonl`). Der Moodle-Abruf setzt deshalb `start_course()`/`finish_course()` wie der PFERD-Weg. Moodle nennt die Dateigrößen vorab: `sync_course` meldet über `progress` Dateien und Bytes, damit ließe sich die Restzeit beim ersten Import genauer rechnen als nur aus Kursdauern (Entscheidung in M3).

**3. Kursliste: `list_courses()` in `ilias.py`**

- Je Kurs `{id, kind, refId, title, semester, parent, suggested}`. `semester` ist `current`, `past` oder `unknown`; `suggested` nur für Kurse (`kind == "crs"`) im aktuellen Semester, und wenn es keinen aktuellen Kurs gibt, auch für `unknown`; `parent` nur bei Gruppen. Sortierung: aktuell, unbekannt, vergangen, dann Titel.
- `listCourses()` in `main.js` reicht die Liste durch und baut daraus Module für die Einrichtung (`buildModules`).
- **Moodle (gebaut R10, `studi_sync/moodle/courses.py`):** `id = "mdl-<Moodle-Kurs-Id>"`, `refId = "<Moodle-Kurs-Id>"`, `kind = "crs"`, `parent = null`, dazu `source = "moodle"`. Quelle `core_enrol_get_users_courses` (eine Abfrage, alle eingeschriebenen Kurse mit Start- und Enddatum, Format und `hidden`). Titel = `fullname`, einmal HTML-entschlüsselt (Moodle liefert „&amp;“ einfach maskiert; mehrsprachig aufgelöst, wenn die Seite den Filter für Namen an hat). **Semester nur nach Moodles Daten** (Europe/Berlin), nie nach dem Titel: Titel wie „Die Waffen-SS 1939–1945“ oder „Workshop WS 12“ sähen sonst wie Semester aus, und ungültige Daten im Titel („31.04.2027“) lassen `ilias._semester_of` abstürzen (siehe Fragen an Rayyan in STATUS.md). Regeln der Reihe nach: (1) Beginn mehr als 30 Tage in der Zukunft → `unknown`, in den nächsten 30 Tagen → `current` (Erstis richten Ordo oft in der Woche vor Vorlesungsbeginn ein); (2) ohne Ende: Beginn im laufenden Semester → `current`, sonst Dauerkurs (Fachschaft, Studienberatung) → `unknown`; (3) länger als 400 Tage (Sammlungen wie „Studiengang Informatik“) → `unknown`; (4) Ende nicht vorbei → `current`, außer der Kurs begann vor dem laufenden Semester und dauert länger als 200 Tage → `unknown` (Moodle setzt das Ende neuer Kurse standardmäßig auf Beginn + 1 Jahr, `courseduration`; ein Kurs aus dem Sommersemester liefe sonst bis ins nächste Frühjahr als laufend; ergänzt R12); (5) Ende vorbei, aber Wochenformat und Beginn im laufenden Semester → `current` (das Wochenformat setzt das Ende mit `automaticenddate` oft zu früh: ein neuer Kurs hat 4 Abschnitte, also 4 Wochen), sonst `past`. Folge: Vorkurs und O-Woche gelten nur im Themenformat als vergangen; ein kurzer Vorkurs im Wochenformat bleibt im laufenden Semester `current` und wird vorgeschlagen (lieber einen Kurs zu viel als einen echten vergessen; besser ginge es mit `courseformatoptions.automaticenddate` aus `core_course_get_courses_by_field`, siehe Backlog). Die Regeln 4 und 5 sind nur mit ausgedachten Daten getestet, im Test-Moodle sind alle Enddaten von Hand gesetzt. „Laufendes Semester“ beginnt mit Vorlauf am 1. September bzw. 1. März. Kaputte Zeitstempel (Millisekunden, Überlauf, `true`, negativ) zählen als fehlend. Moodles eigene Einteilung (`core_course_get_enrolled_courses_by_timeline_classification`) nehmen wir nicht: sie stuft Wochenkurse mit wenigen Abschnitten zu früh als vergangen ein (R4). Vorschlag wie bei ILIAS (laufende; gibt es keine, die unbekannten), aber nie Kurse, die der Student in Moodle selbst ausgeblendet hat (`hidden`). Sortierung: laufend, unbekannt, vergangen, dann Titel ohne Groß/Klein, dann Id. Offen: Bei mehreren Moodle-Seiten gleichzeitig reicht `mdl-<Id>` nicht (gleiche Ids auf zwei Seiten). Das wird in M3 entschieden, bevor die Konfiguration mehrere Quellen bekommt.
- **Für M3 aus der Prüfung R10:** (a) `main.js` baut aus der Liste Module (`buildModules`) und wählt nach dem `suggested` des Moduls vor; ein ausgeblendeter Moodle-Kurs darf dabei nicht über einen Nachbarn gleichen Namens doch vorgewählt werden. (b) `buildModules` fasst gleichnamige Kurse zusammen; zwei Moodle-Kurse gleichen Namens aus verschiedenen Semestern (ohne Semester im Titel) dürfen nicht zu einem Modul werden. (c) Titel hängen von der Moodle-Sprache des Studis ab (mehrsprachige Namen); der Ordnername muss also gemerkt werden, nicht jedes Mal aus dem Titel entstehen. (d) `core_enrol_get_users_courses` liefert nur aktive Einschreibungen; läuft eine Einschreibung ab, darf `saveSetup` den Kurs nicht stillschweigend aus `config.json` werfen (Dateien bleiben, Abruf meldet den Kurs als nicht mehr erreichbar).

**4. Fristen: `deadlines.json` und Geschwister**

- Form (`refresh()` in `deadlines.py`): `{id, courseId, title, date, time, kind, category, source, start, url, location}`.
  - `date`: Tag als `YYYY-MM-DD` in Europe/Berlin.
  - `time`: `"by HH:MM"` bei Abgaben, `"HH:MM"` bei Sitzungen, `"all day"`. „Bis Mitternacht“ (00:00 am Folgetag) wird `"by midnight"` am Vortag (`classify()`).
  - `kind`: `abgabe`, `klausur` oder `termin`. Klausur-Erkennung mit der Regel `EXAM` in `deadlines.py`.
  - `id`: `deadline_id(courseId, title, date)`; dieselbe Regel hat `deadlineId()` in `web/src/lib/desktop.ts`.
- Datei: `{updatedAt, deadlines: [...]}`.
- **Vorschlag Moodle:** eigene Datei `moodle-deadlines.json` in derselben Form. `refresh()` in `deadlines.py` überschreibt `deadlines.json` komplett, eine gemeinsame Datei würde sich gegenseitig löschen.
- Zusammengeführt wird in `getDeadlines()` in `backend.js` (Liste `sources`: ILIAS-Kalender, Blätter, weitere Kalender, KI, Uni-Termine; danach Stundenplan), im Python-Port genauso in `get_deadlines()` in `studi_sync/appapi/deadlines.py`. Die erste Quelle gewinnt. Ein späterer Eintrag fällt weg bei gleicher Id, bei gleichem Titel im selben Modul am selben Tag, oder bei gleicher Art (nicht `termin`) im selben Modul am selben Tag, **außer** er hat `category: "exercise"`.
- **Vorschlag Moodle:** Die Moodle-Datei kommt direkt hinter den ILIAS-Kalender, vor die Blätter, Abgaben mit `category: "exercise"`. Dann verdrängt die Moodle-Abgabe die Frist, die `sheets.py` aus dem geladenen Blatt liest, und bekommt deren `file` („Open the sheet“, nur bei passender Nummer). Hinter den Blättern stünde sie doppelt da.
- Damit die Oberfläche neu lädt, gehört die Datei auch in die beobachteten Listen: `stamp` in `desktop/main.js` (um Z. 482) und `_DEADLINE_FILES` in `studi_sync/appapi/__init__.py`.
- Abgehakt: `deadlines-done.json` (Ids, von Hand gesetzt). „Abgegeben in Moodle → erledigt“ darf diese Liste nicht überschreiben (Weg wird in M2 festgelegt).

**5. Was ohne Zutun mitläuft, sobald die Dateien da sind**

`sheets.py` (Fristen aus Blättern), `orga.py` (Stundenplan, Klausurtermine, ECTS), `pdfshape.py`, `textindex.py`, Module (`desktop/lib/modules.js`), Wochen (`web/src/lib/weeks.ts`), Study. Sie lesen `config.json` (`courses`, `targetDir`) und die Dateien. Voraussetzung: Der Moodle-Kurs steht in `config.json` unter `courses` mit `selected: true` und `folder`. (`calendars.py` gehört nicht dazu: Es liest nur `cfg.calendars` und lädt die Kalender-Abos aus dem Netz, läuft aber unabhängig von der Quelle weiter.)

### Was heute ILIAS voraussetzt

Die Liste steht in `LOOP.md` unter „Bekannte ILIAS-Annahmen“ und wird in M3 abgearbeitet. Am wichtigsten:

- `saveSetup()` in `main.js` und `save_setup()` in `appapi/files.py` verwerfen jede Id außer `^(crs|grp)-\d+$`. Ein `mdl-`-Kurs verschwindet beim Speichern der Einrichtung.
- `write_pferd_config()` schreibt jeden Kurs, den `sync()` übergibt, als PFERD-Crawler (ILIAS-Adresse fest in `common.py`: `BASE_URL`, `CLIENT_ID`, Schlüsselbund-Dienst `KEYCHAIN_SERVICE = "Studi-Helfer ILIAS"`); seit R23 übergibt `sync()` nur noch `ilias_pferd_courses(cfg)`, also nie Moodle-Einträge.
- `_sync_logged()` meldet sich bei Status ok/error immer bei ILIAS an (Kalender, Lernmodule), beim ersten Import schon vorab. Fehler dabei verschluckt `except Exception`.
- `listFiles()` in `backend.js` baut für jedes Modul `iliasUrl` auf `www.ilias.uni-koeln.de`.
- Texte: „from ILIAS“, „Your ILIAS sign-in expired“, Fehlertexte in `common.py`.

Bei der Prüfung von Runde 1 zusätzlich gefunden (auch in `LOOP.md` ergänzt):

- **Netz-Prüfung nur gegen ILIAS:** `wait_for_network()` in `sync.py` prüft `ILIAS_HOST:443`. Ist ILIAS nicht erreichbar, endet der Lauf als `offline` („Can't reach ILIAS“) und lädt nichts, auch für reine Moodle-Nutzer.
- **Wartende Kurse werden Fehler:** `_after_pferd()` setzt jeden Kurs, der noch `waiting` ist, auf `error`. `Run` enthält alle ausgewählten Kurse. Läuft PFERD vor dem Moodle-Teil, stünden die Moodle-Kurse danach als fehlgeschlagen da.
- **Abbrechen auf dem Mac:** `on_term` in `_sync()` wirft `Cancelled`, wenn gerade kein PFERD-Prozess läuft. Gefangen wird das nur in der Abruf-Schleife und in der Zufallsverzögerung. Ein Moodle-Download außerhalb davon hinterließe keinen `runs.jsonl`-Eintrag und `state.json` bliebe auf `running: true`.
- **Morgen-Mitteilung:** `deadline_digest()` in `sync.py` (bei geschlossener App) liest nur `deadlines.json` und `sheet-deadlines.json`.
- **iPad:** Die Kursliste holt `fetch_ilias_courses()` in `appapi/files.py` mit eigener ILIAS-Anmeldung; `iliasUrl` steht dort ebenfalls fest (`appapi/files.py`, Modul-Liste).
- **Gleichnamige Kurse:** `buildModules()` in `desktop/lib/modules.js` trennt gleichnamige Kurse nur nach dem Semester im Titel. Zwei Moodle-Kurse „Mathematik I“ (vergangen und laufend, ohne Semester im Titel) würden ein Modul und bekämen denselben Ordner `<Modul>/Lecture` (`desiredFolders`/`applyLayout` in `backend.js`).

### Moodle-Schnittstelle

Ordo spricht die Schnittstelle der offiziellen Moodle-App: Dienst `moodle_mobile_app` (`MOODLE_OFFICIAL_MOBILE_SERVICE`), REST über `webservice/rest/server.php`. Alle Funktionen unten sind in Moodle 4.5 diesem Dienst zugeordnet (Fundstelle: `services.php` der Komponente).

Jeder Aufruf schickt `moodlewsrestformat=json` (sonst XML, `webservice/rest/locallib.php`), `moodlewssettingfilter=true` (Standard ist `false`, dann kommen `multilang`-Namen roh) und `moodlewssettingfileurl=true` (Standard ist schon `true`, wir schicken es trotzdem ausdrücklich). `fileurl` schreibt nur `@@PLUGINFILE@@`-Links in formatierten Texten um (`lib/external/classes/util.php`); die `fileurl` der Dateien in `core_course_get_contents` zeigt immer auf `webservice/pluginfile.php` (`course/externallib.php`). Standardwerte: `webservice/lib.php` (`$externalsettings`).

| Zweck | Funktion | Fundstelle (Moodle 4.5) |
|---|---|---|
| Öffentliche Konfiguration, ohne Anmeldung | `tool_mobile_get_public_config` | `admin/tool/mobile/db/services.php` (`ajax`, `loginrequired => false`) |
| Konto, Version, privater Zugangsschlüssel | `core_webservice_get_site_info` | `lib/db/services.php` |
| Kurse (laufend/vergangen/künftig) | `core_course_get_enrolled_courses_by_timeline_classification` | `lib/db/services.php` |
| Kurse (alle eingeschriebenen) | `core_enrol_get_users_courses` | `lib/db/services.php` |
| Inhalte eines Kurses | `core_course_get_contents` | `lib/db/services.php` |
| Aufgaben mit Fristen | `mod_assign_get_assignments` | `mod/assign/db/services.php` |
| Abgabestand | `mod_assign_get_submission_status` | `mod/assign/db/services.php` |
| Tests mit Schließdatum | `mod_quiz_get_quizzes_by_courses` | `mod/quiz/db/services.php` |
| Kurs-Termine | `core_calendar_get_calendar_events` | `lib/db/services.php` |
| Zeitleiste (lässt Eingereichtes weg) | `core_calendar_get_action_events_by_timesort` | `lib/db/services.php` |
| Nur Änderungen (Backlog) | `core_course_get_updates_since`, `core_course_check_updates` | `lib/db/services.php` |
| Ankündigungen (Backlog) | `mod_forum_get_forums_by_courses`, `mod_forum_get_forum_discussions` | `mod/forum/db/services.php` |

Öffentliche Konfiguration: POST `lib/ajax/service-nologin.php?info=tool_mobile_get_public_config` mit `[{"index":0,"methodname":"tool_mobile_get_public_config","args":{}}]`. Wichtig sind `enablemobilewebservice`, `typeoflogin` (Konstanten in `admin/tool/mobile/classes/api.php`: 1 = in der App, 2 = Browser, 3 = eingebetteter Browser; ohne Einstellung 1), `launchurl`, `identityproviders`, Seitenname.

### Anmeldung

**Passwort** (`typeoflogin = 1`): `login/token.php?service=moodle_mobile_app` mit Benutzername und Passwort im POST-Körper. Geht nur, wenn die Seite Passwort-Anmeldung erlaubt, nicht bei reinem SSO.

**Gebaut (R8):** `studi_sync/moodle/client.py` (`MoodleSite`: öffentliche Konfiguration, `check_ready`, `login_kind`, `login_password`; `MoodleClient`: `call`, `site_info`) und `studi_sync/moodle/credentials.py` (Schlüsselbund „Ordo Moodle“). Noch nirgends eingebunden. Fehlercodes und was das Test-Moodle dafür liefert (Fixtures `scenario_*`, aufgenommen von `record_fixtures.py`, das die Einstellung kurz umschaltet und zurückstellt):

| Lage | öffentliche Konfiguration | `login/token.php` | Aufruf mit vorhandenem Token | Code in Ordo |
|---|---|---|---|---|
| App-Dienst aus | `enablemobilewebservice: 0` | `servicenotavailable` | `accessexception` | `mobile_disabled` |
| Wartung (Oberfläche) | `maintenanceenabled: 1` | `sitemaintenance` | `sitemaintenance` | `maintenance` |
| Wartung (Kommandozeile) | HTML, Status 503 | HTML, 503 | HTML, 503 | `maintenance` |
| nur SSO (`typeoflogin: 2`) | `typeoflogin: 2` | im Test geht es trotzdem (Konto manuell); an SSO-Unis `invalidlogin` | ok | `sso_required` (Ordo fragt dann nicht nach dem Passwort) |
| Web-Services ganz aus (`enablewebservices: 0`, R9) | **meldet den App-Dienst trotzdem als an** | `enablewsdescription` | 403 ohne Inhalt | `mobile_disabled` (erst bei Anmeldung/Aufruf erkennbar) |
| falsches Passwort | – | `invalidlogin` | – | `wrong_password` |
| falsches/abgelaufenes Token | – | – | `invalidtoken` (abgelaufen erst `accessexception`) | einmal neu anmelden, sonst `token_invalid` |

Weitere Codes: `unreachable` (keine Verbindung), `not_moodle` (keine Moodle-Antwort, auch Weiterleitungen), `insecure` (kein https), `wrong_address` (das `wwwroot` liegt auf einem anderen Host als eingetippt; der Text nennt ihn), `moodle_down` (HTTP 5xx oder leere/HTML-Antwort), `access_denied` (`accessexception` bleibt nach der Neuanmeldung), `password_expired`, `account_unconfirmed`, `password_reset_needed`, `account_suspended`, `policy_not_accepted`, `guest_not_allowed` (Fälle, in denen der Nutzer etwas tun muss), `moodle_error` (anderer `errorcode`, nur der Code kommt ins Log).

Härtung nach der Prüfung in R8:
- **Adressen streng:** nur http(s), Host aus Buchstaben/Ziffern/Punkt/Bindestrich (Umlaut-Domains als Punycode) oder IP; kein Benutzer/Passwort in der Adresse, kein `\`; `urllib` und `urllib3` (das `requests` benutzt) müssen denselben Host sehen. Grund: `http://evil.example\@localhost` las `urlsplit` als localhost, `requests` verband zu evil.example.
- **`wwwroot` nur auf demselben Host** wie eingetippt und nie von https auf http; ein anderer Pfad ist erlaubt. Sonst ginge das Passwort an einen anderen Rechner.
- **Keine Weiterleitungen** bei POST (`allow_redirects=False`): `requests` schickt bei 307/308 den Körper mit Passwort/Token mit, auch an andere Hosts.
- **Neuanmeldung höchstens einmal je Client** (auch eine fehlgeschlagene zählt), Schleife mit fester Obergrenze. Ohne (weitere) Neuanmeldung wird `accessexception` geklärt (R9): Dienst aus oder Wartung laut öffentlicher Konfiguration → `mobile_disabled`/`maintenance`; sonst eine Probe mit `core_webservice_get_site_info` (im Dienst immer erlaubt): geht sie, ist nur diese Funktion verboten → `access_denied`, sonst ist das Token abgelaufen → `token_invalid`. So heißt es bei SSO nicht bei jeder verbotenen Funktion endlos „Sign in again“.
- **Anmeldeart:** `typeoflogin` 2/3 oder `showloginform: 0` (nur Anbieter-Knöpfe) → SSO.

**SSO** (`typeoflogin = 2/3`), Ablauf aus `admin/tool/mobile/launch.php`:

1. Ordo öffnet `admin/tool/mobile/launch.php?service=moodle_mobile_app&passport=<zufall>&urlscheme=moodlemobile` in einem eigenen Fenster. Wer nicht angemeldet ist, landet erst auf der Anmeldeseite der Uni und kommt danach zurück.
2. Moodle rechnet `siteid = md5(wwwroot + passport)` und schickt `moodlemobile://token=<base64(siteid:::token[:::privatetoken])>`.
3. `privatetoken` kommt nur bei HTTPS und nur für Nicht-Admins dazu (`is_https() and !$siteadmin`), und nur wenn der Nutzer gerade angemeldet wurde oder das Token neu ist (`$SESSION->justloggedin`, `timecreated`). Mit schon angemeldeter Sitzung und altem Token fehlt es also auch an echten Seiten. Im Test-Moodle ohne HTTPS fehlt es immer: „nicht geprüft“.
4. Das Schema ersetzt Moodle durch `forcedurlscheme`, wenn gesetzt. Standardwert ist `moodlemobile` (`admin/tool/mobile/settings.php`).
5. Umleitung: per `Location`-Header, außer nach der Bestätigungsseite (`confirmed`) oder bei iOS-User-Agent. Dann klickt JavaScript einen Link. Electron muss also `will-redirect` **und** `will-navigate` abfangen. Auf dem iPad: `ASWebAuthenticationSession`.
6. Ordo prüft `siteid` gegen den eigenen `passport`, gibt das Token per stdin an den Helfer, der es in den Schlüsselbund legt. Gerechnet wird mit Moodles `$CFG->wwwroot`, nicht mit der eingetippten Adresse: Ordo nimmt `wwwroot` aus der öffentlichen Konfiguration (`admin/tool/mobile/classes/api.php`), sonst scheitert die Prüfung schon an einem Schrägstrich am Ende.

Das Schema `moodlemobile://` ist Moodles Vorgabe für alle Apps. Ob eine Uni damit einverstanden ist, dass Ordo es nutzt, gehört zur Erlaubnis-Frage an jede Uni.

**Token:** gilt standardmäßig 12 Wochen (`tokenduration` in `admin/settings/security.php`: `12 * WEEKSECS`). Abgelaufen: Der erste Aufruf liefert `errorcode: "accessexception"` („Access control exception“), Moodle löscht dabei das Token; jeder weitere liefert `errorcode: "invalidtoken"` (`webservice/lib.php`, `webservice_access_exception`). Der Text „token expired“ steht nur in `debuginfo` und kommt nur bei eingeschaltetem Debug. **`accessexception` ist mehrdeutig:** Moodle wirft sie an rund 15 Stellen (Dienst aus, Protokoll nicht erlaubt, fehlende Berechtigung, IP-Sperre …). Regel für Ordo: bei `invalidtoken` oder `accessexception` **einmal** neu anmelden (Passwort) und den Aufruf wiederholen; scheitert er wieder, ist es kein Ablauf → Fehler mit Text, keine Schleife. Bei SSO statt Neuanmeldung Status `login` → „Sign in again“.

**Nie die offizielle App vortäuschen.** Kein User-Agent mit „MoodleMobile“. `tool_mobile_get_autologin_key` und `tool_mobile_get_tokens_for_qr_login` prüfen genau das (`core_useragent::is_moodle_app()` in `admin/tool/mobile/classes/external.php`) und werden deshalb nicht gebaut.

### Datei-Abruf (gebaut in R11 und R13: `studi_sync/moodle/files.py`, `sync_course`)

**Gebaut:** R11 Liste, Pfade mit Gedächtnis, Laden, neu/geändert mit Sicherung; R13 zwei Downloads gleichzeitig, Abbrechen, Fortschritt, `on_applied`. `state.json`/`runs.jsonl` schreibt der Lauf über alle Kurse (`run.py`, R14, siehe Andockpunkte 1). Einzelheiten, die beim Bauen und Prüfen festgelegt wurden:

- **Zwei Downloads gleichzeitig** (wie PFERD `downloads = 2`): Threads laden nur in Temp-Dateien; Vergleichen, Sichern, Ersetzen und `save_state` laufen im aufrufenden Thread. Eingereicht werden nur so viele Downloads, wie Threads laufen. Ob eine Datei schon da ist, zählt erst beim Übernehmen (legt jemand sie während des Laufs zurück, wird sie gesichert statt überschrieben).
- **Abbrechen nur über `cancelled()`** (für M3: `lambda: control.cancelled` mit `SyncControl`; auf dem Mac muss `on_term` in der Moodle-Phase **nur das Flag setzen** und darf kein `Cancelled` werfen: ein Signal-Handler, der mitten in `concurrent.futures.wait` wirft, kann dort Sperren halten und einen Download-Thread für immer blockieren, Prüfer R13). Geprüft vor jedem Start, zwischen zwei Blöcken und am Ende eines Downloads; stockt ein Download, nachdem der Server schon geantwortet hat, schließt der Abbruch seinen Socket (Keep-alive: an der Verbindung, sonst an der Antwort). **Grenze (Skeptiker R15):** Hängt der Server schon vor dem Antwortkopf oder bei einer Listen-Abfrage (`core_course_get_contents`), endet der Abbruch erst mit dem Lese-Timeout (30 s); `sync_course` kehrt bei Downloads nach höchstens 5 s zurück, der Thread räumt danach selbst auf. Abbrechbare Sockets schon vor der Antwort stehen im Backlog. Danach höchstens 5 s Warten auf die Threads, alle Temp-Dateien des Laufs weg; beim Start werden alte `.<16 hex>.ordo-part` abgebrochener Läufe gelöscht.
- **Fortschritt:** `progress({"files", "total", "bytes", "totalBytes"})` nur aus dem aufrufenden Thread, höchstens alle 0,25 s und am Anfang und Ende; `bytes` je Datei höchstens bis zu ihrer Größe (ohne Größe wächst `totalBytes` mit). Ergebnis zusätzlich `bytes` und `seconds` (Kursdauer für `course_history()`/`Run.eta()`).
- **`on_applied(kind, path, previous)`** (`"added"`/`"changed"`) kommt sofort nach jedem Übernehmen aus dem aufrufenden Thread. So geht nach einem Fehler mitten im Kurs (z. B. `token_invalid`) nichts verloren (wie `run.live` bei ILIAS).

- Stand je Kurs in `<Datenordner>/moodle-state/mdl-<Kurs-Id>.json`: je Datei (Aktivitäts-Id, `filepath`, `filename`) der vergebene Pfad, `timemodified`, `filesize`; je Abschnitt (`sections`, Abschnitts-Id → Ordner) und je Verzeichnis bzw. Aufgabe ohne Abschnitt (`modules`, Aktivitäts-Id → Ordner) der Ordnername. Kaputte oder unsichere Einträge (auch einzelne Ersatzzeichen, ergänzt R12) werden beim Lesen verworfen.
- Nur Aktivitäten, die der Studi sieht (`uservisible`); Anhänge einer Aufgabe, die auf der Kursseite gesperrt ist, nicht. Lehnt Moodle `mod_assign_get_assignments` ab (`access_denied`), laufen die übrigen Dateien weiter, mit einem Eintrag in `problems`.
- Jede geladene Datei bekommt das Änderungsdatum aus Moodle (`timemodified`, wie PFERD mit dem Datum aus ILIAS; Ordos Wochen und Semester in `weeks.ts` rechnen damit) und die üblichen Rechte (Temp-Datei mit „xb“ wie PFERD, nicht `mkstemp` mit 0600).
- Temp-Dateien heißen `.<zufall>.ordo-part` neben dem Ziel (`listFiles` überspringt Namen mit Punkt vorn); passt die Größe nicht zu `filesize` (nur geprüft, wenn Moodle eine Größe über 0 meldet), wird die Datei verworfen und beim nächsten Lauf neu geholt. Ziel und Temp-Datei müssen nach dem Auflösen von Symlinks in 1023 Byte passen (macOS zählt aufgelöst, `/var` → `/private/var`), sonst „skipped … (too long path)“ (ergänzt R12).
- `fileurl` wird nur angenommen, wenn Schema, Host und Port (fehlender Port = 443/80) zur gemerkten Moodle-Adresse passen und der Pfad `webservice/pluginfile.php` darunter ist; `pluginfile.php` wird zu `webservice/pluginfile.php` (wie in der Moodle-App), die Form ohne „slash arguments“ (`…/pluginfile.php?file=/…`) geht auch, ein `token` in der Adresse fliegt raus. Sonst: Problem für diese Datei, kein Token geht raus.
- Netzfehler beim Laden kommen nur mit ihrer Art ins Log (die Meldung von requests enthielte die Datei-Adresse).
- Abgelaufenes Token beim Laden (`invalidtoken` als JSON mit HTTP 200, live geprüft) bricht den Kurs mit `token_invalid` ab; andere Fehler einer Datei landen in `problems`, der Rest läuft weiter.

Plan (Stand R6, gilt weiter):

- `core_course_get_contents` liefert Abschnitte → Module → `contents` (Dateien mit `filename`, `filepath`, `filesize`, `fileurl`, `timemodified`). Abschnitt = Ordner, Moodle-Ordner (`filepath`) = Unterordner.
- **Kein Inhalts-Hash:** neu oder geändert über `timemodified` + `filesize`, gemerkt je Kurs in einer eigenen Datei im Datenordner (Vorschlag `moodle-state/<Kurs-Id>.json`: je Datei Aktivitäts-Id, `filepath`, `filename`, `timemodified`, `filesize`, vergebener Pfad).
- Vor dem Überschreiben kommt die alte Fassung nach `versions/`, `changed[].previous` zeigt darauf (wie `pferd_run.py`).
- Verhalten wie PFERD mit `on_conflict = no-delete`: In Moodle entfernte Dateien bleiben lokal liegen. Lokal gelöschte Dateien lädt PFERD beim nächsten Lauf neu und meldet sie als `Added` (`PFERD/output_dir.py`); der Moodle-Teil macht es genauso.
- „Geändert“ meldet PFERD nur bei anderem Inhalt (Bytevergleich mit `filecmp`). Ändern sich `timemodified` oder `filesize`, lädt der Moodle-Teil deshalb in eine Temp-Datei und vergleicht die Bytes: gleich → nur den gemerkten Stand aktualisieren, kein `changed`, keine Sicherung.
- Laden: `fileurl` (zeigt auf `webservice/pluginfile.php`, ohne Token) per **POST mit `token` im Körper**; `webservice/pluginfile.php` liest es per `required_param`, also aus GET oder POST (in R6 am Test-Moodle belegt: 145 745 Bytes, gleiche Größe wie in Moodle). So steht das Token in keiner Adresse und in keinem Log. (Andere Wege: `fileurl?token=…` oder `tokenpluginfile.php/<userprivateaccesskey>/…`; beide legen ein Geheimnis in die Adresse.)
- **Fehler kommen mit HTTP 200:** Ohne oder mit falschem Token antwortet `webservice/pluginfile.php` mit Status 200 und JSON (`{"error": …, "errorcode": …}`, `Content-Type: application/json`; in R6 gesehen). Ordo muss jede Antwort darauf prüfen, sonst speichert es die Fehlermeldung als PDF.
- ~~Abbrechen per Flag, 2 Downloads gleichzeitig~~ → gebaut R13 (oben). Auf dem Mac setzt SIGTERM in der Moodle-Phase nur das Flag (M3).

### Pfade auf dem Mac

Festgelegt in Runde 4 (nach Prüfung verschärft). `services/ilias-sync/dev/moodle/php/testdata.php` rechnet danach die erwarteten Pfade ins Manifest, `check_manifest.py` rechnet sie unabhängig in Python aus den Daten der Schnittstelle nach. Der Moodle-Abruf in Ordo (M1) muss genau diese Pfade erzeugen.

**Aufbau** (relativ zum Kursordner `<targetDir>/<folder>`, getrennt mit `/`):

- Datei aus einer „Datei“-Aktivität (`resource`): `<Abschnitt>/<filepath>/<filename>`.
- Datei aus einem „Verzeichnis“ (`folder`): `<Abschnitt>/<Name der Aktivität>/<filepath>/<filename>`.
- Anhang einer Aufgabe (`assign`, `introattachments` aus `mod_assign_get_assignments`, meist das Übungsblatt): wie eine „Datei“-Aktivität, `<Abschnitt>/<filepath>/<filename>`; der Abschnitt kommt aus `core_course_get_contents` (gleiche Aktivitäts-Id). So landet das Blatt neben den Folien der Woche und `sheets.py` findet es.
- Buch, Textseite und Link liefern in `core_course_get_contents` auch Einträge (`index.html`, Links); Ordo lädt sie vorerst nicht (später als PDF, siehe Backlog).
- `filepath` („/Lösungen/Alt/“) wird an `/` in einzelne Ordner geteilt.
- Abschnitt = `name` aus `core_course_get_contents`. Moodle formatiert ihn immer mit `format_string` (über `get_section_name`, `course/externallib.php`), unabhängig von `moodlewssettingfilter`; Aktivitätsnamen nur mit `moodlewssettingfilter=true`. Mehrsprachige Namen sind nur aufgelöst, wenn die Seite den Filter „Mehrsprachiger Inhalt“ auch für Namen eingeschaltet hat (`filterall`, in Moodle standardmäßig aus). Im Wochenformat ist der Name ein Datumsbereich in Sprache und Zeitzone des Kontos („12. Oktober - 18. Oktober“), unbenannte Abschnitte im Themenformat heißen alle „Neuer Abschnitt“ (`format_topics`). Keine Nummer davor.

**Jeder Teil** geht durch dieselbe Regel:

1. Nur Abschnitts- und Aktivitätsnamen: HTML-Entities **genau einmal** auflösen wie Pythons `html.unescape` (HTML5; Moodle liefert „Märkte &amp; Preise“; ein Name, der wirklich „&lt;“ enthält, kommt als „&amp;lt;“ und wird zu „&lt;“, nicht zu „<“). `filepath` und `filename` kommen roh. Maßgeblich ist Python: PHPs `html_entity_decode` in `testdata.php` weicht bei Randfällen ab (Entity ohne Semikolon wie „&amp Preise“, „&#128;“, „&#0;“, „&notit;“; Skeptiker R12); die Testdaten enthalten solche Namen nicht.
2. Unicode NFC (Moodle speichert Dateinamen so, wie sie hochgeladen wurden, also auch zerlegt als NFD; `backend.js` vergleicht Pfade als Text).
3. Alle Zeichen der Unicode-Kategorien Cc, Cf und Cs (einzelne Ersatzzeichen, ergänzt R11; Moodle liefert keine, ein fremder Server vielleicht) entfernen: Steuerzeichen, unsichtbare Zeichen (U+200B), Richtungszeichen (U+202E lässt Moodle in Dateinamen durch; „Blatt‮fdp.command“ sähe sonst im Finder wie eine PDF aus).
4. Jede Folge aus `/`, `\`, `:` durch „ - “ ersetzen.
5. Folgen von Zeichen der Kategorie Z (Leerzeichen aller Art, Zeilen-/Absatztrenner) durch ein Leerzeichen ersetzen.
6. Leerzeichen und Punkte am Anfang und Ende entfernen (damit gibt es kein `.`, `..` und keine versteckten Dateien).
7. Höchstens 120 Unicode-Codepunkte. Beim Dateinamen (letzter Teil) bleibt die Endung erhalten (Punkt + 1–16 ASCII-Buchstaben/-Ziffern), gekürzt wird der Rest und danach wieder wie in Schritt 6 gesäubert.
8. Leer → „Untitled“.
9. Am Ende noch einmal NFC (ergänzt R11): Schritt 3 kann sonst zerlegte Zeichen zurücklassen („e“ + U+200B + U+0301 → „é“). In `testdata.php`, `check_manifest.py` und `files.py` gleich.

**Eindeutig** (APFS unterscheidet weder Groß/Klein noch NFC/NFD; ohne diese Regel überschriebe „notizen.pdf“ die „Notizen.pdf“ und würde nie „New“):

- Verglichen wird nach voller Unicode-Faltung (`str.casefold`, PHP `MB_CASE_FOLD`).
- Pfade werden je Kurs in der Reihenfolge (Aktivitäts-Id, `filepath`, `filename`; Byte-Vergleich) vergeben, die erste Datei behält ihren Namen.
- Kollidiert ein Pfad (gleich wie eine schon vergebene Datei oder ein schon benutzter Ordner, oder ein Ordner im Pfad ist schon eine Datei), bekommt der **erste** kollidierende Teil einen Zusatz und es wird neu geprüft: „ (<Aktivitäts-Id>)“, bei Dateinamen vor der Endung; kommt die Kollision aus derselben Aktivität (z. B. „Notizen.pdf“ und „notizen.pdf“ im selben Verzeichnis), „ (2)“, „ (3)“ ….
- Gleichnamige Abschnitte teilen sich einen Ordner; nur gleiche Dateien darin bekommen einen Zusatz.
- **Vergebene Pfade bleiben (Gedächtnis, nicht Rechnung):** Die Regel allein rechnet bei jedem Lauf neu; kommt später eine Datei dazu, die in der Reihenfolge vor einer schon geladenen steht („Notizen.pdf“ neben vorhandener „notizen.pdf“, oder eine Aktivität mit kleinerer Id wird in den Abschnitt verschoben), würden Namen wechseln oder auf APFS überschrieben. Deshalb merkt sich der Abruf je Kurs, welcher Datei (Aktivitäts-Id, `filepath`, `filename`) welcher Pfad gehört, und vergibt nur für **neue** Dateien einen Pfad nach der Regel, wobei die gemerkten Pfade als belegt zählen. Das Manifest beschreibt den ersten Abruf in einen leeren Ordner.
- **Aufgabe ohne Abschnitt:** Liefert `mod_assign_get_assignments` eine Aufgabe, die `core_course_get_contents` nicht zeigt (`allowstealth`), kommt ihr Blatt nach `<Name der Aufgabe>/<filepath>/<filename>` direkt in den Kursordner (gebaut R11, der Ordnername wird je Aktivität gemerkt; nur mit ausgedachten Daten getestet, das Test-Moodle hat keinen solchen Fall).

Beispiele aus den Testdaten: „Woche 3: Kosten / Leistung“ → `Woche 3 - Kosten - Leistung`; Abschnitt „../../Ausbruch“ mit Verzeichnis „../Ordner“ → `- .. - Ausbruch/- Ordner/Datei.pdf`; zweite `Folien.pdf` in einem weiteren „Neuer Abschnitt“ → `Neuer Abschnitt/Folien (<Id>).pdf`.

**Offen für M1** (aus den Prüfungen in R4 und R6):

- ~~Welche Kursliste, Titel, Semester~~ → entschieden in R10 (siehe „Kursliste“ unter den Andockpunkten).
- Konfiguration (M3, aber für Tests in M1 nötig): wo Moodle-Adresse, Benutzername und Anmeldeart stehen, wie ein Moodle-Kurs in `config.json` aussieht (Vorschlag: Feld `source: "moodle"` zusätzlich zum Präfix `mdl-`), Kontoname im Schlüsselbund-Dienst `Ordo Moodle` (Vorschlag `<Benutzer>@<Host>`).
- Testweg: Befehle im Helfer (Vorschlag `moodle-login`, `moodle-courses`, `moodle-sync`, Eingaben als JSON über stdin wie bei `login`), ein Test, der nach dem Abruf die Dateien auf der Platte mit `files[].path` im Manifest vergleicht. Kurs- und Aktivitäts-Ids ändern sich bei jedem `testdata`, die Test-Konfiguration entsteht also jedes Mal aus dem Manifest.
- `moodlewssettinglang`/`moodlewssettingtimezone` gibt es auch; damit ließen sich Abschnittsnamen im Wochenformat festhalten, sie wichen dann aber von der Ansicht der Studis ab. Vorschlag: nicht nutzen, stattdessen Ordnernamen je Abschnitt merken (unten).

- ~~Ordnernamen je Abschnitt merken~~ → gebaut R11, dazu je Verzeichnis und je Aufgabe ohne Abschnitt (Prüfer R11: sonst wird ein umbenanntes Verzeichnis lokal zu zwei Ordnern). Ursprünglicher Grund: Sonst bekommt ein Kurs neue Ordner und lädt alles neu, sobald sich Sprache oder Zeitzone des Kontos, das Startdatum (Wochenformat), das Sprachpaket oder der Name eines Abschnitts ändern; die alten Ordner blieben liegen.
- Unterabschnitte (`mod_subsection`, in 4.5 standardmäßig aus) kommen in `core_course_get_contents` flach als eigene Abschnitte.
- ~~Gesamtlänge~~ → gebaut R11/R12 (aufgelöster Pfad samt Temp-Datei ≤ 1023 Byte, sonst übersprungen). Ursprünglich: macOS erlaubt 1024 Byte für den ganzen Pfad. Drei Teile aus je 120 CJK-Zeichen reichen dafür schon (vom Prüfer auf APFS gemessen).

Moodle-Eigenheiten, die beim Bauen der Testdaten auffielen:

- Moodle entfernt `&`, `<`, `>`, `"`, `` ` ``, `|`, `'`, `:`, `\`, `/` und Steuerzeichen aus Dateinamen (`PARAM_FILE`, `clean_param_value_file()` in `lib/classes/param.php`); „Angebot & Nachfrage.pdf“ heißt danach „Angebot  Nachfrage.pdf“. In Abschnitts- und Aktivitätsnamen bleiben sie erhalten.
- Im Wochenformat setzt Moodle das Kursende standardmäßig selbst auf Start + Anzahl der Abschnitte (`automaticenddate`). Ein Wochenkurs mit wenigen Abschnitten gilt deshalb früh als „vergangen“ (`past`), obwohl das Semester läuft. Für Ordos Semester-Einteilung heißt das: `past` aus Moodle allein ist kein sicherer Beleg.

### Fristen (gebaut in R17: `studi_sync/moodle/deadlines.py` → `moodle-deadlines.json`; Plan aus R5)

**Quellen:**

- **Aufgaben:** `mod_assign_get_assignments` liefert `duedate` und `cutoffdate`. Persönliche **Überschreibungen** sind eingerechnet (`update_effective_access`), persönliche **Verlängerungen nicht**: Die stehen nur in `mod_assign_get_submission_status` → `lastattempt.extensionduedate`.
- **Lesen verändert:** Der erste `mod_assign_get_submission_status` eines Nutzers zu einer Aufgabe liefert noch keinen `lastattempt.submission`, legt dabei aber einen leeren Abgabe-Eintrag (`new`) an; ab dem zweiten Aufruf steht er da (in R7 am Test-Moodle belegt: `mdl_assign_submission` vorher 3, danach 4 Einträge). Harmlos für die Erledigt-Regel, aber der Abruf hinterlässt so Spuren in Moodle wie die offizielle App.
- **Erledigt:** `lastattempt.submission.status == "submitted"` **oder** `lastattempt.teamsubmission.status == "submitted"` (Gruppenabgabe; im Test steht der Stand nach der Abgabe eines Teammitglieds bei beiden, die Regel deckt auch den Fall ab, dass der eigene fehlt). Entwurf (`draft`) ist nicht erledigt.
- **Tests:** `mod_quiz_get_quizzes_by_courses` → `timeclose` (Überschreibungen eingerechnet).
- **Kurs-Termine** (z. B. „Klausur“): `core_calendar_get_calendar_events` mit `events[courseids][0]`, `options[userevents]=0`, `options[siteevents]=0`, danach nur `eventtype == "course"`. Gründe: Ohne den Filter kommen auch die Termine von Aufgaben und Tests (due/open/close), bei Überschreibungen mit dem falschen Datum. Und löscht man Kurse, bleiben die persönlichen Termine von Verlängerungen (`courseid` 0) gelöschter Aufgaben liegen; dann scheitert der Aufruf mit Nutzer-Terminen ganz mit `invalidrecord`. Den Ort liefert nur `core_calendar_get_calendar_event_by_id` (Feld `location`), nicht `core_calendar_get_calendar_events`.
- **Zeitleiste** (`core_calendar_get_action_events_by_timesort`): lässt Abgegebenes weg, auch Gruppenabgaben (`mod/assign/lib.php`, `mod_assign_core_calendar_provide_event_action`). Ihr Feld `instance` ist die Aktivitäts-Id (cmid). Taugt deshalb nicht als einzige Quelle.
- **Sichtbarkeit:** `mod_assign_get_assignments` liefert, was der Nutzer öffnen darf (`validate_context`). Versteckt eine Lehrkraft einen Abschnitt, kommen dessen Aufgaben nicht. Mit der Einstellung `allowstealth` können Aktivitäten in einem versteckten Abschnitt trotzdem verfügbar sein (per Link erreichbar); die liefert `mod_assign_get_assignments`, `core_course_get_contents` ohne `includestealthmodules` aber nicht. Ordo übernimmt deshalb die Fristen aus `mod_assign_get_assignments` so, wie sie kommen, und filtert nicht zusätzlich über `core_course_get_contents`.
- **Aufgaben-Blatt:** `introattachments` gibt es nur, wenn die Beschreibung angezeigt wird, und bei „Anhänge nur während der Abgabe anzeigen“ nur, solange die Abgabe offen ist (`mod/assign/externallib.php`, `locallib.php`). Ein Blatt kann also fehlen, obwohl die Aufgabe da ist.

**Ordo-Form** (Vorschlag aus R5, **überholt** durch „Entschieden und gebaut (R17)“ weiter unten, vor allem bei Tests mit Prüfungswort; hier nur zur Geschichte):

- Abgaben und Tests: `"by HH:MM"`, 00:00 → `"by midnight"` am Vortag (wie `classify()` für ILIAS-Übungen), Europe/Berlin. `kind` `abgabe`, Tests mit Prüfungswort (`EXAM` aus `deadlines.py`) `klausur`.
- Kein Datum (`duedate` bzw. `timeclose` 0) → keine Frist.
- Kurs-Termine: `"HH:MM–HH:MM"`, wenn Moodle eine Dauer kennt, sonst `"HH:MM"`; `kind` `klausur` nach `EXAM`, sonst `termin`. **Bewusste Abweichung** von `deadlines.py` (ILIAS-Sitzungen haben nur einen Beginn): `backend.js` zeigt Zeitspannen mit „–“ schon heute für Kalender-Abos an.

**Entschieden und gebaut (R17, nach Prüfung; Einzelheiten im Modul-Text von `deadlines.py`):** `title` einmal HTML-entschlüsselt und bereinigt (ohne Cc/Cf/Cs, Leerraum als ein Leerzeichen: so rechnen `deadline_id` und `deadlineId()` in JS gleich, mit Node gegen die echte Zeile aus `desktop.ts` geprüft); `category` „exercise“ für Aufgaben und Tests, „session“ für Kurs-Termine; `source` „Moodle“; `url` Seite der Aktivität bzw. des Kurses; `start` ISO mit Zeitzone; `location` nur Kurs-Termine (einmal je Serie); `submitted` (eigene oder Gruppenabgabe) statt Eintrag in `deadlines-done.json`; `PAST_DAYS` 14 am angezeigten Tag. Test mit Prüfungswort und Öffnen/Schluss am selben Tag = Klausur „HH:MM–HH:MM“ ab Öffnen, sonst Abgabe; Kurs-Termine über Mitternacht oder mehrere Tage nur mit Beginn, „all day“ für 00:00–00:00 (auch bei Zeitumstellung); Verlängerung nur, wenn später; gleiche Id: erster bleibt; je Tag Kurs-Termine vor Aufgaben/Tests; verbotene Quelle nur einmal gefragt; Termine im Zeitraum [heute − 14, heute + 400 Tage].

**Eingebunden (R19):** `getDeadlines()` in `desktop/lib/backend.js` und `get_deadlines()` im Python-Port lesen `moodle-deadlines.json` direkt nach `deadlines.json` (vor den Übungsblättern, damit die Moodle-Frist gegen die Kopie aus dem Blatt gewinnt); `done` = abgehakt **oder** `submitted`, `updatedAt` = der jüngere Stand. Moodle-Kurse ohne Modul (bis sie in M3 in der Konfiguration stehen) bilden je Kurs einen eigenen Bereich für die Doppel-Regel, statt mit den Uni-Terminen in „none“ zu landen (Prüfer R19: sonst verschwanden gleiche Titel verschiedener Kurse und der Semesterbeitrag). In der Oberfläche (`web/src/lib/app-store.ts`) zählen abgegebene Moodle-Fristen als abgehakt, ein Klick öffnet sie nicht wieder (`DesktopDeadline.submitted`); ein eigener Hinweis „abgegeben in Moodle“ fehlt noch (M5). Ohne Datei ist alles wie vorher (Parität mit Datenkopie, Fälle `moodle-fristen`, `moodle-zwei-kurse`, `moodle-kaputt`, `moodle-kaputt-2`).

**Für M3 (aus den Prüfungen R17 und R19):** Datei beobachten (`watchDeadlineFiles` in `main.js`, `deadline_stamp` in `appapi/__init__.py`), `deadline_digest` (`sync.py`) kennt die Datei nicht; Blatt-Fristen aus Dateien einer Moodle-Aufgabe unterdrücken, auch mit anderem Datum (bei Verlängerung stünde sonst die alte Frist aus dem PDF daneben, sobald `sheets.py` Moodle-Ordner liest); Moodle-Kurse als Module, dann entfällt der eigene Bereich je Kurs und die Mitteilungen bekommen den Kursnamen; Serien-Id `sess|other|…` in `toDeadline` würde gleichnamige Termin-Serien aller Moodle-Kurse zusammen ausblenden; Texte „ILIAS“ in `EventDialog.tsx`; `problems` der Datei anzeigen. Ältere Port-Grenzen (nicht neu): `store.read_json` nimmt `NaN`/`Infinity` an, Node nicht; `jscompat.json_num` schreibt ganze floats erst unter 2^53 als int (JS bis 1e21; für den Moodle-Stand lokal angeglichen).

**Ursprünglich für die Einbindung notiert (R17):** `done` in `getDeadlines()` = abgehakt **oder** `submitted` (eine abgegebene Frist lässt sich dann nicht wieder öffnen); `moodle-deadlines.json` vor `sheet-deadlines.json` lesen, Blatt-Fristen aus Dateien einer Moodle-Aufgabe unterdrücken (sonst bleibt bei Verlängerung ein Doppel mit dem alten Datum aus dem PDF); `updatedAt` nicht nur aus `deadlines.json`; `deadline_digest` (`sync.py`), `appapi/deadlines.py`, `deadline_stamp`/`watchDeadlineFiles` kennen die Datei noch nicht; `toDeadline`/`EventDialog.tsx` sagen fest „ILIAS“ („Open in ILIAS“, „Hand in on ILIAS“); `problems` der Datei werden noch nirgends angezeigt; die Doppel-Regel verwirft auch einen zweiten Kurs-Termin mit Prüfungswort am selben Tag („Klausur“ und „Klausureinsicht“, Skeptiker R18).

**Ursprünglich für M2 festzulegen** (aus „Frische Augen“, R6): `title` (Namen mit `html.unescape`?), `category` für Tests und Kurs-Termine (mit `exercise` überlebt ein Test die Doppel-Regel in `getDeadlines()` neben einer Aufgabe am selben Tag), `source`, `url`, `start`, `location`; wie „erledigt“ nach `deadlines-done.json` kommt, ohne Handgesetztes zu überschreiben; ob alte Fristen wegfallen (ILIAS: `PAST_DAYS` 14); `deadline_id` in Python und `deadlineId()` in JS behandeln Sonderzeichen (U+FEFF, U+0085, U+001C–1F) verschieden, Moodle-Titel vorher säubern.

**Noch nicht abgedeckt:** beendeter Test → erledigt (braucht Versuche mit Fragen; heute bleibt er offen und erinnert weiter), Gruppen-Termine (nur mit `events[groupids]`, werden nicht abgefragt), Blatt erst während der Abgabe sichtbar; Gruppen-Überschreibungen rechnet Moodle selbst ein (Quellcode). Termine über Mitternacht/mehrtägig, 00:00 ohne Dauer und Verlängerung gegen Überschreibung sind seit R17 geregelt, aber nur mit ausgedachten Antworten getestet.

### Schalter und Quellen (festgelegt in R22: `studi_sync/sources.py`, gleich in `desktop/lib/sources.js`)

Reine Regeln ohne Nebenwirkungen. **Eingebunden ist bisher nur der Filter `ilias_pferd_courses` (Weiche Teil 1, R23); der Schalter selbst (`moodle_switch`, `courses_of`) wirkt noch nirgends: `ORDO_MOODLE=1` hat heute keine Wirkung**, ausprobieren geht nur über „Abruf von Hand“. Das Weitere kommt mit Weiche Teil 2 und den Electron-Teilen in M3. Beide Fassungen rechnen gleich (`tests/test_sources.py` vergleicht 1568 Fälle mit Node), die Regeln sind mit `moodle/client.py` (`normalize_url`) und `moodle/run.py` (`moodle_id`) abgeglichen.

- **Schalter:** Umgebungsvariable `ORDO_MOODLE` („1“ an, „0“ aus) vor dem Feld `moodle.enabled` in `config.json` (nur `true` schaltet ein). Ohne beides ist Moodle **aus**; dann gibt es keine Moodle-Kurse (`courses_of(cfg, "moodle", env) == []`), alles läuft wie heute. Die Umgebungsvariable ist nur zum Entwickeln im Vordergrund: Der launchd-Abruf bekommt nur `STUDI_DATA_DIR` (`backend.js`, Plist), dort gilt allein das Feld. Das Testgerüst entfernt `ORDO_MOODLE` aus der Umgebung.
- **Konfiguration** (rückwärtskompatibel: ohne neue Felder = ILIAS Uni Köln wie heute; geprüft an Rayyans echter `config.json` aus der Momentaufnahme):

  ```json
  {
    "username": "mmuster1",
    "targetDir": "/Users/…/Uni",
    "courses": [
      {"id": "crs-123", "kind": "crs", "refId": "123", "title": "…", "folder": "…", "selected": true},
      {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "…", "folder": "…", "selected": true}
    ],
    "moodle": {"enabled": true, "url": "https://moodle.example.org", "username": "student1", "login": "password"}
  }
  ```

  - `username` bleibt das **ILIAS**-Konto (`ilias_account`), auch wenn jemand nur Moodle hat (dann fehlt es).
  - `moodle` hält höchstens eine Moodle-Seite je Konto. `url` in der Form, die `normalize_url` ausgibt, nur strenger (https mit kleingeschriebenem ASCII-Host, Namensteile 1–63 Zeichen, zusammen höchstens 253; keine IP-v6-Adressen außer `[::1]` für http; http nur für localhost/127.0.0.1/[::1]; Port nur, wenn nicht Standard; Pfad aus `A–Z a–z 0–9 . _ ~ % + -` ohne leere Teile, ohne Schrägstrich am Ende und ohne Seiten wie `/login/index.php` oder `/my`). Ein Test belegt für über 60 Adressen, dass `normalize_url` jede so gültige unverändert zurückgibt und dass `sources` alles ablehnt, was `normalize_url` ablehnt (Skeptiker R24 fand vorher ungültige IP-v6-Formen und zu lange Hosts). Grenze: Eine Moodle-Seite unter einer IP-v6-Adresse oder unter einem Pfad, der auf `/my` oder `/index.php` endet, ginge so nicht; ebenso Eingaben, aus denen `normalize_url` nur eine von zwei Endseiten abschneidet (`…/index.php/my` → `…/index.php`, Test der Tests R24). `username` ohne Steuer-, Format-, Trenn- und Leerzeichen (Unicode-Kategorien C* und Z*); `login` = `password` oder `sso`. Token und Passwort stehen **nie** hier: Ein Block mit `token`, `privatetoken`, `password` oder `wstoken` gilt als ungültig (`loadConfig`/`saveConfig` behalten unbekannte Felder, ein Geheimnis bliebe sonst für immer in der Datei). `moodle_account(cfg)` gibt nur ein gültiges Konto zurück, unabhängig vom Schalter (der entscheidet nur über die Nutzung).
  - **Quelle eines Kurses** aus der Id: `crs-<n>`/`grp-<n>` = ILIAS, `mdl-<n>` = Moodle, `<n>` aus ASCII-Ziffern ohne führende Null (höchstens 18), `refId` als Text genau `<n>` (wie `saveSetup` und `moodle_id`; jeder so gültige Moodle-Eintrag geht durch `moodle_id`, Test). Ein Feld `source`, das nicht zur Id passt, macht den Eintrag ungültig (nie raten); nur `null` zählt wie „nicht angegeben“.
  - **Speichern einer Quelle** (`replace_courses(alt, neu, quelle)`): `neu` ist die fertige Liste aus `saveSetup` (mit `folder`). Die Kurse der anderen Quelle bleiben, ungültige Einträge fallen weg, Reihenfolge erst ILIAS, dann Moodle. Nur ILIAS: Ergebnis = `neu`, also das heutige Verhalten.
  - **Ordner über Quellen hinweg:** `folders_in_use(alt, quelle)` liefert die Ordner der anderen Quelle in Vergleichsform (`folder_key`: NFC, groß → klein mit voller Abbildung, damit wie auf APFS auch „Straße“/„STRASSE“, „ας“/„ασ“, „ſtat“/„Stat“ gleich sind; nachgebaut, nicht APFS' eigene Tabelle; Python und JS über alle 1.112.064 Zeichen gleich, R24). `saveSetup` legt sie vorab in seine Menge `used`, damit nie ein ILIAS- und ein Moodle-Kurs in denselben Ordner laden.
- **Noch zu verdrahten (M3), mit Reihenfolge:**
  1. **Zuerst die Weiche in `sync.py`** – erledigt in R23 (Teil 1): Moodle-Einträge gehen nie an PFERD, ILIAS-Anmeldung oder ILIAS-Kalender, **unabhängig vom Schalter**. Vorher machte `sync.py` aus jedem gewählten Eintrag einen ILIAS-Crawler (`mdl-86` → ILIAS-Objekt 86 im Moodle-Ordner). Das gilt weiter für **ältere, schon verteilte App-Fassungen** mit neuer Konfiguration (z. B. eine von Hand installierte ältere Fassung); deshalb schreibt die App Moodle-Kurse erst in `config.json`, wenn alle verteilten Fassungen die Weiche haben.
  2. `saveSetup` in `main.js` und `appapi/files.py`: `replace_courses` statt `cfg.courses = courses`, `folders_in_use` in `used`, Id-Regel aus `sources`.
  3. `listCourses` (`main.js`, `files.py`): `firstSetup = cfg.courses.length === 0` → nur die Kurse der eigenen Quelle zählen (sonst schlägt die ILIAS-Einrichtung nach einer Moodle-Einrichtung nichts mehr vor).
  4. `login()` leert bei anderem ILIAS-Konto alle Kurse → nur die ILIAS-Kurse. Für Moodle dieselbe Regel: ändern sich `moodle.url` oder `moodle.username` (andere Seite, anderes Konto), fallen alle `mdl-`-Kurse weg (`replace_courses(alt, [], "moodle")`), dazu `moodle-state/` und `moodle-deadlines.json`, weil die Id `mdl-<n>` die Seite nicht enthält.
  5. `logout()` setzt `username` auf `null`, `sync()` verlangt es → Moodle-Abruf ohne ILIAS-Konto erlauben.
  6. Mit Schalter aus liest die App auch `moodle-deadlines.json` nicht mehr (heute liest `getDeadlines()` sie immer; harmlos, solange es sie nur mit Moodle gibt).
  7. **Auswertungen nach dem Abruf** (`sheets.py`, `orga.py`, `pdfshape.py`, `textindex.py`) nehmen heute jeden gewählten Kurs, auch `mdl-`-Einträge: Steht (z. B. von Hand) ein Moodle-Kurs in `config.json`, liest schon der heutige Lauf dessen Ordner (Frische Augen R24: 5 Blatt-Fristen und 2 Wochentermine aus einem Moodle-Ordner, darunter ein Blatt mit dem alten Datum, während Moodle wegen Verlängerung ein späteres liefert). Gewollt ist das nur mit Schalter an und ohne Blatt-Fristen aus Dateien einer Moodle-Aufgabe (siehe „Für M3“ bei den Fristen).

### Weiche (M3)

- **Teil 1 (R23, gebaut):** Was sich als Moodle-Kurs ausgibt (Id „mdl-…“ oder `source` „moodle“, `sources.claims_moodle`), geht nie an den ILIAS-Weg: `sync.sync()` und die iPad-Vorprüfung (`appapi/session.py` `_precheck`) nehmen `sources.ilias_pferd_courses(cfg)`, der ILIAS-Kalender (`deadlines.refresh`) dieselbe Auswahl. Für ILIAS bleibt die Auswahl bewusst so locker wie vorher (`selected` wahr, keine Id-Prüfung), damit kein ILIAS-Kurs durch die strengere Regel von `courses_of` still wegfällt; nur kaputte Listen (`"courses": null`, Einträge, die keine Objekte sind) führen jetzt zu „Pick at least one course“ bzw. werden übersprungen statt den Abruf mit einem internen Fehler abzubrechen. Belegt: Golden-Test unverändert, `tests/test_weiche.py` (gemischte Konfiguration ohne PFERD-Abschnitt, Ordner oder Datei für Moodle; nur Moodle gewählt → keine ILIAS-Anmeldung, kein Schlüsselbund, kein PFERD; ILIAS-Kalender ohne Moodle-Einträge; iPad-Vorprüfung wie `sync`; echte Konfiguration unverändert). Ohne ILIAS-Kennung (`username`) kommt vorher „You are not signed in“ (`not_logged_in`), weil `sync()` die Kennung zuerst prüft. Noch offen für die Electron-Teile: `configured` in `getStatus` (Mac `main.js`, iPad `session.py`) zählt Moodle-Kurse mit; mit nur Moodle-Kursen startet die Mac-App beim Öffnen einen Abruf, der sofort mit „Pick at least one course“ endet (erst erreichbar, wenn die Einrichtung `mdl-`-Kurse speichert).
- **Teil 2 (Plan):** `sync.py` trennt die Kurse nach Quelle (`courses_of`): ILIAS-Kurse wie bisher über PFERD, Moodle-Kurse über `studi_sync/moodle/`. ILIAS-Anmeldung, ILIAS-Kalender und Lernmodule nur, wenn ILIAS-Kurse dabei sind. Der Golden-Test (`tests/test_golden_ilias.py`) muss dabei unverändert grün bleiben.
- Moodle-Module werden nur innerhalb der Moodle-Befehle importiert, nie oben in `__main__.py` oder `sync.py`. Ein Fehler beim Import würde sonst in der fertigen App alle Befehle lahmlegen. Der Helfer-Build muss danach `studi_sync.moodle` enthalten (heute nicht, geprüft R21).
- Eigener Schlüsselbund-Dienst `Ordo Moodle`, `Studi-Helfer ILIAS` bleibt unberührt.

### Sicherheit

- Token und Passwort nur im Schlüsselbund, nie in `config.json`, Logs, Fehlertexten, Argumenten oder gespeicherten Adressen. Datei-Adressen werden vor jedem Log gekürzt.
- Datei- und Abschnittsnamen aus Moodle sind fremde Daten: `..`, `/`, absolute Pfade, `:`, Steuerzeichen, Überlänge und reservierte Namen werden abgefangen; geschrieben wird nur unter dem Kursordner (gegengeprüft mit dem aufgelösten Pfad).
- Nur HTTPS, außer `localhost` fürs Test-Moodle.
- SSO-Fenster: eigene Sitzung (Partition), kein Node, nur `moodlemobile://` abfangen, `siteid` prüfen.

## Test-Moodle

Ein lokales Moodle 4.5 LTS zum Entwickeln und Testen, nur auf `http://localhost:8360`, nur Dummy-Zugangsdaten.

```bash
bash services/ilias-sync/dev/moodle/moodle.sh setup
```

Testdaten (nur ausgedacht): `bash services/ilias-sync/dev/moodle/moodle.sh testdata` löscht frühere Ordo-Testkurse (der Kurzname-Anfang `ordo-` ist dafür reserviert), dazu verwaiste Aufgaben-/Test-Termine im ganzen Test-Moodle und alle Mitteilungen an `student1`/`student2`, legt sie neu an und schreibt `/Users/<du>/ordo-moodle-dev/testdata/manifest.json` (absoluter Pfad: mit umgeleitetem `HOME`, wie im Testgerüst, führt `~` ins Leere; Skripte nehmen `ORDO_MOODLE_MANIFEST`, wenn gesetzt). Form: `generated`, `release`, `wwwroot`, `user`, `pathRule`, `validUntil` (Unix-Zeit), `courses[]` mit `key`, `id`, `shortname`, `fullnameRaw`, `title`, `format`, `classification` (Moodles Einteilung), `semester` (was Ordo erwartet: `current`/`past`/`unknown`), `startdate`, `enddate`, `files[]` (`section`, `sectionId`, `sectionName`, `cmid`, `modname`, `module`, `filepath`, `filename`, `size`, `path` = erwarteter Pfad relativ zum Kursordner), `hiddenFiles[]` (dazu `reason`: `hidden`/`restricted`), `deadlines[]`, `events[]`, `announcements[]`. Je Datei fehlt `timemodified` (Backlog). Weitere Felder: `deadlines[]` je Fall mit `cmid`, `instance`, `modname` (`assign`/`quiz`), `name` (= `title` in Ordo), `visible`, `raw` (Rohwerte aus Moodle) und `expected` (`{date, time, kind, done}`, `done` = `submitted` in Ordo; `"none"` = keine Frist); `events[]` mit `id`, `name`, `timestart`, `timeduration`, `expected` (`{date, time, kind, location}`); `hiddenFiles[]` hat **kein** `path` (die Datei soll ja gar nicht ankommen). Vorlage für den Fristen-Abgleich: `check_against_manifest` in `tests/test_moodle_deadlines.py`. **Fristen gelten kürzer als `validUntil`:** Ordo zeigt Fristen nur 14 Tage zurück (`PAST_DAYS`), „Übungsblatt 1“ (Vorwoche) fällt deshalb einige Tage vor `validUntil` heraus; Abgleiche mit `today` = Tag aus `manifest["generated"]` rechnen (wie der Live-Test). Offline-Tests nennen Pfade der Fixtures teils wörtlich (Abschnittsnamen im Wochenformat hängen an der Woche der Aufnahme): nach einer Neuaufnahme in einer anderen Woche diese Stellen anpassen; Live-Tests suchen Dateien über Aktivität und Namen. `python3 -I services/ilias-sync/dev/moodle/check_manifest.py` gleicht das Manifest streng mit der Schnittstelle ab (Kurse je Einteilung und Titel; Dateien als Liste mit Anzahl; Pfade unabhängig in Python nachgerechnet; Sicherheit und Eindeutigkeit jedes Pfads; ob alle gewollten Grenzfälle da sind).

Inhalt: vier Kurse (laufend im Wochenformat mit mehrsprachigem Titel und 18 Wochen-Abschnitten plus „Allgemeines“, laufend im Themenformat, vergangen, künftig – in Ordo `unknown`, weil er mehr als 30 Tage in der Zukunft beginnt), 27 Dateien, 11 Fristen-Fälle, ein Kurs-Termin mit Ort, eine Ankündigung. Das Manifest gilt bis `validUntil` (Schluss von „Online-Quiz 3“: Montag der Laufwoche + 10 Tage 18:00, spätestens + 14 Tage; je nach Wochentag also 4 bis 10 Tage), danach und nach jedem `reset` `testdata` neu ausführen; sonst scheitern `test_testmoodle` und `regress.sh`. Kurs- und Aktivitäts-Ids ändern sich bei jedem Lauf.

- **Dateien und Pfade:** gleiche Dateinamen in zwei Abschnitten und zweimal im selben Abschnitt, zwei unbenannte Abschnitte („Neuer Abschnitt“), Unterordner, Umlaute, NFD-Dateiname, `&`, `/`, `..`, HTML-Tag im Abschnittsnamen, mehrsprachiger Abschnitts- und Verzeichnisname, Groß/Klein-Varianten im selben Verzeichnis, ein Name über 120 Zeichen, U+202E im Dateinamen, ein Abschnitt nur aus U+200B, eine Datei mit 15 MB, eine Orga-Folie, Übungsblätter mit Abgabetermin im Text (auch als Aufgaben-Anhang).
- **Fristen:** Aufgabe mit Blatt und Abgabeschluss, Aufgabe mit Blatt von `student1` abgegeben (→ erledigt), Gruppenabgabe durch ein Teammitglied (`student2`, → erledigt), Entwurf (→ offen), Abgabe 00:00 (→ „by midnight“ am Vortag; das Blatt nennt 23:59), persönliche Verlängerung (mit Blatt), persönliche Überschreibung, Aufgabe ohne Fälligkeitsdatum (→ keine Frist), Test mit Schließdatum, Test mit Prüfungswort (→ `klausur`), Aufgabe im versteckten Abschnitt (darf keine Frist liefern). Alle Aufgaben mit Datei-Abgabe wie an Unis.
- **Sichtbarkeit und Sonstiges:** versteckter Abschnitt mit Datei, Datei mit Voraussetzung (erst ab übernächster Woche), Buch mit Kapitel, Textseite, Link, Kurs-Termin „Klausur“ (09:30–11:30, Hörsaal A1), Ankündigung „Raumänderung“ im Nachrichtenforum.

Daten relativ zum Tag des Laufs, damit laufend/vergangen/künftig und die Fristen stimmen. Das Test-Moodle verschickt keine Mails (`$CFG->noemailever`).

`setup` holt bei Bedarf den Moodle-Quellcode (Tag `v4.5.17`) nach `~/ordo-moodle-dev/moodle`, startet die Container, installiert Moodle, richtet es ein und ruft `check` auf. Mehrfach ausführen schadet nicht. Weitere Befehle: `up` (nach einem Neustart), `check` (öffentliche Konfiguration, Token per Passwort, echter REST-Aufruf `core_webservice_get_site_info`; Token nur gekürzt, an curl per stdin), `status`, `down`, `reset` (löscht nur die Daten dieses Test-Moodles), `php <datei.php>` (eigenes CLI-Skript im Container). Wurde eine Installation abgebrochen, sagt `setup` das und verlangt erst `reset`.

- **Voraussetzungen:** Docker über colima (läuft schon für Supabase), Docker Compose v2 oder neuer (`brew install docker-compose`, `mkdir -p ~/.docker/cli-plugins`, `ln -sfn "$(brew --prefix)/opt/docker-compose/bin/docker-compose" ~/.docker/cli-plugins/docker-compose`). Fehlt der Moodle-Klon, holt `setup` ihn von github.com (flach, einige hundert MB).
- **Datei ersetzen (Test „geänderte Datei“, R16):** `bash services/ilias-sync/dev/moodle/moodle.sh php services/ilias-sync/dev/moodle/php/replace_file.php ORDO_ACTION=replace|restore|status ORDO_CMID=<Aktivität> ORDO_FILEPATH=/ ORDO_FILENAME=<Name> [ORDO_CONTENT_B64=…]` ersetzt in einem Ordo-Testkurs den Inhalt einer Datei (Datei, Verzeichnis, Aufgaben-Anhang) und legt das Original zurück. Die Sicherung (Inhalt, voller Datei-Eintrag, Prüfsumme) liegt unter `$CFG->dataroot/ordo-replace/` im Container, geschrieben über Temp-Datei + Umbenennen; Ersetzen und Zurücklegen laufen je in einer Transaktion, `restore` legt die Datei auch an, wenn sie fehlt. `ORDO_ACTION=restore_all` legt jedes gesicherte Original zurück (ohne Angaben, für die Heilung).
- **Sperre und Markierung** (`services/ilias-sync/dev/moodle/moodlelock.py`, R16): Wer das Test-Moodle liest (alle Live-Tests über `tests.moodle_url`, `check_manifest.py`, `record_fixtures.py`), teilt ein `flock` auf `~/ordo-moodle-dev/moodle-tests.lock`; wer es verändert (`LiveChangeTest`, `record_fixtures.py --scenarios`), hält es allein. Parallele Läufe (mehrere Prüf-Agents, `regress.sh`) warten dann, statt einen Zwischenstand zu sehen (drei Läufe gleichzeitig geprüft). Vor dem Ersetzen schreibt der Test `~/ordo-moodle-dev/moodle-replaced.json` und löscht die Markierung erst nach dem Zurückstellen; SIGTERM/SIGHUP werden im Test zur normalen Ausnahme, damit `finally` zurückstellt, und während der PHP-Aufrufe zurückgehalten (sonst liefe das PHP im Container weiter, während schon zurückgestellt wird; R18). `record_fixtures.py --scenarios` schreibt die Markierung ebenfalls (`{"scenario": …}`); die Heilung stellt dann zusätzlich alle umgeschalteten Einstellungen auf den Normalzustand. `moodle.sh setup|testdata|reset|down` laufen unter der Sperre allein (`moodlelock.py run -- …`, R18: testdata wartete belegt auf einen Leser). Der Wechsel geteilt ↔ allein gibt die Sperre erst frei und nimmt sie dann neu (kein Hochstufen: auf macOS blockierten sich zwei hochstufende Läufe bis zum Ablauf der Wartezeit). Bleibt die Markierung nach einem harten Abbruch (SIGKILL, Zeitlimit), heilt der nächste Live-Test beim Holen der Sperre (`restore_all`), und `check_manifest.py`/`record_fixtures.py` brechen mit Hinweis ab. `ORDO_MOODLE_DEV` verlegt den Ordner (wie bei `moodle.sh`).
- **Leerer Datenordner für Tests** (wie in `regress.sh`): Ordner mit `config.json` `{"schedule":{"enabled":false},"notifications":false,"targetDir":"<Ordner>/Uni","courses":[]}`, einer leeren Datei `schedule-set` (sonst schreibt `saveSetup` den echten launchd-Job um) und `STUDI_DATA_DIR=<Ordner>`.
- **Aufbau:** eigene Compose-Datei `services/ilias-sync/dev/moodle/compose.yml`, Projekt `ordo-moodle`, zwei Container: `postgres:17` und `moodlehq/moodle-php-apache:8.3` (PHP 8.3, auch arm64), beide per Digest festgelegt. Port nur auf `127.0.0.1`. Der Moodle-Quellcode liegt außerhalb des Repos und wird nur lesend eingebunden; `moodle.sh` schreibt dort eine eigene `config.php` und verweigert, wenn dort eine fremde liegt. Ein vorhandener Klon muss genau Moodle 4.5.17 sein. Daten liegen in den Volumes `ordo-moodle_db` und `ordo-moodle_moodledata`.
- **Warum nicht `moodle-docker`:** Dessen Vorlage startet Moodle im Entwickler-Debug-Modus (`DEBUG_DEVELOPER`, Fehlerdetails sichtbar, Passwortregeln aus) und bringt Selenium und exttests mit. Mit Debug liefert Moodle Zusatztexte (`debuginfo`), die es an Unis nicht gibt; Ordo könnte sich dann versehentlich darauf verlassen.
- **Einrichtung** (`php/configure.php`, nutzt nur Moodles eigene Funktionen): Mobile-Dienst über Moodles Admin-Einstellung (`admin_setting_enablemobileservice`: Web-Services an, REST an, Dienst `moodle_mobile_app` aktiv, `webservice/rest:use` für angemeldete Nutzer), `typeoflogin = 1`, Zeitzone Europe/Berlin, deutsches Sprachpaket von download.moodle.org als Standardsprache, Debug aus, Filter „Mehrsprachiger Inhalt“ an (auch für Namen, `filterall = 1`). Fehler kommen deshalb wie an echten Unis: `errorcode` plus deutscher Text, kein `debuginfo`.
- **Dummy-Zugänge** (stehen bewusst im Repo, gelten nur hier): Admin `admin` / `ordo-test-ADMIN-1`, Student `student1` / `ordo-test-PW-1`.
- **Grenzen** (Unterschiede zu echten Uni-Moodles, die Tests täuschen können):
  - nur HTTP: kein `privatetoken`, keine HTTPS-Prüfung;
  - nur Passwort-Anmeldung (für SSO-Tests später `typeoflogin = 2`), eine Moodle-Version;
  - keine Kontosperre nach Fehlversuchen (`lockoutthreshold = 0`), an Unis oft gesetzt;
  - keine Nutzungsrichtlinie: Mit `tool_policy` wirft an manchen Unis jeder Web-Service-Aufruf `sitepolicynotagreed`, bis man im Browser zustimmt;
  - kein Cron: Hintergrundaufgaben laufen nie;
  - Fehlertexte sind deutsch und hängen ohne Anmeldung am `Accept-Language` (`autolang`), das Sprachpaket ist die jeweils neueste 4.5-Fassung: Tests prüfen deshalb nur `errorcode`, nie Texte;
  - Daten nur ausgedacht und klein; `student1` ist erst nach `moodle.sh testdata` eingeschrieben.

## Abruf von Hand (M1)

Solange es keinen Helfer-Befehl gibt (M3), geht ein Abruf nur aus Python. Dieses Beispiel macht einen ganzen Lauf wie `sync.py` (Dateien, `runs.jsonl`, `state.json`) und holt die Fristen (`moodle-deadlines.json`); so lief es in R24 mit leerem Datenordner (Status `ok`, 27 Dateien, 10 Fristen):

```bash
cd services/ilias-sync
(   # Unterschale: STUDI_DATA_DIR und HOME gelten nur hier, nicht für das eigene Terminal (git, ssh, brew …)
  export STUDI_DATA_DIR=/tmp/ordo-probe/data HOME=/tmp/ordo-probe/home PYTHONDONTWRITEBYTECODE=1
  mkdir -p "$STUDI_DATA_DIR" "$HOME" /tmp/ordo-probe/Uni && touch "$STUDI_DATA_DIR/schedule-set"
  echo '{"schedule":{"enabled":false},"notifications":false,"targetDir":"/tmp/ordo-probe/Uni","courses":[]}' > "$STUDI_DATA_DIR/config.json"
  PYTHONPATH=. .venv/bin/python -B - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "dev/moodle")
import moodlelock
from studi_sync.common import load_config
from studi_sync.moodle import courses, deadlines, run
from studi_sync.moodle.client import MoodleClient, MoodleSite
from studi_sync.sync import folder_name

assert moodlelock.read_marker() is None, "ein Test ist hart abgebrochen: erst einen Live-Test laufen lassen"
with moodlelock.Lock():                                          # geteilte Sperre (parallel laufende Tests)
    site = MoodleSite("http://localhost:8360")
    token = site.login_password("student1", "ordo-test-PW-1")    # nur Test-Moodle; Token bleibt im Speicher
    client = MoodleClient(site.url, token)                         # site.url = wwwroot
    kurse = [{**c, "folder": folder_name(c["title"]), "selected": True} for c in courses.list_courses(client)]
    record = run.run_once(client, kurse, Path(load_config()["targetDir"]))  # runs.jsonl, state.json
    print(record["status"], len(record["added"]), "neu")
    fristen = deadlines.refresh(client, [c["id"] for c in kurse])  # moodle-deadlines.json
    print(len(fristen["deadlines"]), "Fristen", fristen["problems"])
    client.close(); site.close()
PY
)
```

- `STUDI_DATA_DIR` und `HOME` müssen gesetzt sein, **bevor** `studi_sync` importiert wird (wie überall im Helfer: `common.DATA_DIR`, `VERSIONS` und `files.STATE_DIR` entstehen beim Import). Sonst schreibt der Abruf `moodle-state/` und `versions/` in den echten Datenordner.
- Ohne `PYTHONPATH=.` (bzw. Arbeitsordner `services/ilias-sync` und `-m`) findet Python `studi_sync` nicht; es ist nicht in die venv installiert. `-B` statt `-I`: `-I` schließt `-E` ein und hebt damit `PYTHONDONTWRITEBYTECODE` auf (dann entsteht `__pycache__` im Klon).
- Der leere Datenordner braucht `config.json` und `schedule-set` wie unter „Test-Moodle“; der Moodle-Abruf selbst liest aus `config.json` nur, was der Aufrufer übergibt (hier `targetDir`). Den Kursordner wie Ordo bilden: `folder_name(c["title"])` (der rohe Titel kann `/` oder `:` enthalten).
- Kurse für `run_once` als Liste `{"id": "mdl-86", "title": …, "refId": "86", "folder": …}` (wie in `config.json`); Rückgabe ist der `runs.jsonl`-Eintrag. Einzelner Kurs ohne Lauf: `files.sync_course(client, int(c["refId"]), ordner)` → `{"added": [Pfad], "changed": [{"path", "previous"}], "problems": [Text], "downloads": n, "cancelled": bool, "bytes": n, "seconds": s, "unreachable": n}`, Pfade relativ zum Kursordner in der Form, die `readdir` liefert.
- **Fristen:** `deadlines.refresh(client, ids)` (Kurs-Ids als `86` oder `"mdl-86"`) schreibt `moodle-deadlines.json` = `{"updatedAt", "deadlines", "problems"}` (Form wie `deadlines.json`, dazu `problems`: Teile, die Moodle verweigert hat); `collect(…)` liefert dasselbe ohne Datei. Achtung: Der erste Abruf des Abgabestands legt in Moodle einen leeren Abgabe-Eintrag an (wie die offizielle App); das zählt als Lesen (geteilte Sperre), ändert aber nichts, was Manifest oder Fixtures prüfen.
- **Abgleich mit dem Manifest** (`~/ordo-moodle-dev/testdata/manifest.json`): Kurse unter `courses[]`; Dateien, Fristen (`deadlines[]`), Termine (`events[]`) und Ankündigungen (`announcements[]`) stehen **je Kurs** darin (nur „ads“ hat Fristen und Termine). Vorlage: `LiveTest.test_abruf_gleich_manifest` in `tests/test_moodle_files.py`.
- **Sperre:** Laufen parallel Tests gegen das Test-Moodle, hält das Beispiel die geteilte Sperre; liegt eine Markierung (`read_marker()` nicht `None`), ist ein Test hart abgebrochen und das Test-Moodle noch verändert: erst einen Live-Test laufen lassen (heilt).

## Tests

```bash
cd services/ilias-sync
MOODLE_TEST_URL=http://localhost:8360 .venv/bin/python -m unittest discover -s tests -t . -v
```

- **Gerüst** (`tests/__init__.py`; jedes Testmodul beginnt mit `import tests`, `test_harness.py` prüft das; Aufruf mit `-t .`, damit das Paket sicher zuerst lädt):
  - eigener Temp-Ordner für `STUDI_DATA_DIR`, `HOME` und `ORDO_DEFAULT_TARGET` (`config.json` ohne Konto, Zeitplan und Mitteilungen aus, `schedule-set`), danach Prüfung, dass `studi_sync.common.DATA_DIR` dort liegt; weder der echte Datenordner noch `~/Uni` sind erreichbar; der Ordner wird am Ende gelöscht;
  - Schlüsselbund im Speicher (`MemoryKeyring`), Unterprozesse bekommen per `PYTHON_KEYRING_BACKEND` den leeren Schlüsselbund; `ORDO_MOODLE` wird aus der Umgebung entfernt (Tests setzen den Schalter ausdrücklich);
  - Netzsperre: TCP/UDP-Verbindungen, Senden und Namensauflösung nur zu localhost, Unix-Sockets gesperrt (z. B. Docker); Proxy-Variablen zeigen auf einen toten Proxy mit `NO_PROXY=localhost` (auch für Unterprozesse; sonst umginge ein lokaler oder der macOS-Systemproxy die Sperre). Ein gesperrter Zugriff wirft `NetworkBlocked` (eine `BaseException`, `except Exception` fängt sie nicht) und setzt den Exit-Code des Laufs auf 1, auch wenn Code ihn doch abgefangen hat;
  - Grenze: wer `_socket` direkt benutzt, umgeht die Sperre (im Helfer nicht der Fall).
- **Syntax:** `test_harness.py` übersetzt alle Python-Dateien unter `tests/`, `dev/moodle/` und `studi_sync/` mit einem echten Python 3.13 (`brew install python@3.13`, legt nur `python3.13` an); `ast.parse(feature_version=…)` reicht nicht, es lässt z. B. `lazy import` aus 3.15 durch.
- **Echtes Zuhause:** Das Gerüst liest `REAL_HOME` (für `~/ordo-moodle-dev/testdata/manifest.json`), bevor es `HOME` umleitet; den Testbefehl also nicht selbst mit umgeleitetem `HOME` starten (Skeptiker R15).
- **Test-Moodle in Tests:** `tests.moodle_url(self)`; ohne `MOODLE_TEST_URL` wird der Test übersprungen, ist die Adresse gesetzt, aber nicht erreichbar oder nicht localhost, scheitert er. `regress.sh` setzt sie immer. Unterprozesse starten mit `tests.subprocess_env()`; den Manifest-Pfad bekommen die Skripte über `ORDO_MOODLE_MANIFEST`.
- **Fixtures** (`tests/fixtures/moodle/`, für Tests des Abrufs ohne laufendes Moodle): nur über `python3 -I services/ilias-sync/dev/moodle/record_fixtures.py` aufnehmen (als `student1`). Ersetzt werden Token, `privatetoken`, `userprivateaccesskey` und jedes `token=`, `sesskey=`, `privatekey=`, `MoodleSession…=`; danach bricht das Skript ohne zu schreiben ab, wenn noch etwas wie ein Geheimnis aussieht (lange Hex-Werte) oder eine Adresse woanders hin zeigt als aufs Test-Moodle (erlaubt sind nur `download.moodle.org` aus Moodles Einstellungen und die Beispiel-Domains der Testdaten). Vor der Aufnahme fragt es den Abgabestand einmal ab (der erste Aufruf legt einen Eintrag an, siehe Fristen). `CHECKSUMS.json` hält die Prüfsummen fest, Änderungen von Hand fallen in `test_fixtures.py` auf. Dazu liegt das Manifest derselben Testdaten (gleiche Ids). `record_fixtures.py --check` nimmt neu auf und vergleicht nur die Form (Schlüssel, Typen, Anzahl; Listen ohne Reihenfolge, weil Moodle z. B. Aufgaben nicht immer gleich sortiert). Nach `moodle.sh testdata` stimmen die Ids der Fixtures nicht mehr mit dem Test-Moodle überein; das ist gewollt, die Fixtures sind ein fester Stand. Manifest und Fixtures-Form gelten bis `validUntil` (Schluss von „Online-Quiz 3“, danach fällt es aus der Zeitleiste).
- **Golden-Test für den ILIAS-Abruf (seit R20, `tests/test_golden_ilias.py`, Hülle `tests/golden_sync.py`):** hält fest, was ein ILIAS-Abruf auf dem Mac heute tut, **bevor** die Moodle-Weiche `sync.py` ändert.
  - Ablauf wie aus Electron: `python -m studi_sync sync [--auto]` als eigener Prozess (Arbeitsordner `services/ilias-sync`), PFERD als Unterprozess `pferd-run`, Abbrechen per SIGTERM an die `pid` aus `state.json`.
  - Ersetzt ist nur, was ILIAS, Netz oder Schlüsselbund bräuchte: Die echte `write_pferd_config` schreibt `pferd.cfg` (der Text wird aufgenommen), danach baut die Hülle jeden Crawler auf PFERDs Typ `local` um (gleiches `output_dir`, `on_conflict`, `transform`; `tasks`/`downloads` = 1; `ilias-web` läuft nie). Die ILIAS-Anmeldung wirft `unreachable` und schreibt Kennung und „Passwort leer?“ mit (im ersten Lauf gelingt sie: dann liefert der ILIAS-Kalender zwei Platzhalter-Fristen und die Selbstlerneinheiten eine neue Datei, beide schreiben mit, was `sync.py` übergibt); der Schlüsselbund schreibt Dienst und Kennung mit und ist leer; `wait_for_network` meldet „erreichbar“ (offline läuft die echte Funktion gegen eine Netzsperre, mit einer stehenden Uhr, die beim Schlafen nur vorstellt); `notify` schreibt nur mit; feste Uhrzeit (Mo 14.12.2026 08:00) und feste Zufallsverzögerung; jede geladene Datei braucht 0,1–0,2 s (sonst hätten Kurse die Dauer 0 und `course_history()` verwürfe sie, die Restzeit bliebe immer leer); Netz (Namensauflösung, Verbindungen, Senden, toter Proxy) und HTTP über `requests` werden gesperrt und mitgeschrieben.
  - Verglichen je Lauf: Ausgabe des Befehls, neuer `runs.jsonl`-Eintrag, `state.json` (beim Warten auch der Zwischenstand, Restzeit nur „gibt es / gibt es nicht“), Ordnerbaum mit Größe und Prüfsumme, versteckte Dateien, alte Fassungen in `versions/`, Dateien im Datenordner und in `logs/` (ein Log älter als 30 Tage wird weggeräumt), echte `pferd.cfg`, Aufrufe der Attrappen, alle Log-Zeilen von `sync.py` außer PFERDs eigener Ausgabe (Zeiten, Pfade, Zeitstempel ersetzt).
  - Elf Läufe in einem Datenordner: erster Import (ILIAS-Anmeldung gelingt), zweiter Lauf, geänderte und neue Datei, automatisch mit Mitteilung und Fristen-Erinnerung (mehrere Fristen, erledigte/ausgeblendete fallen weg), automatisch mit Fehler in einem Kurs (Datei ohne Leserecht) und Erinnerung an eine Frist, automatisch mit Anmeldefehler (Status `login`, Mitteilung über den Standardwert, wenn `notifications` fehlt), offline manuell (20 s, 1 Versuch), offline automatisch (3 × 300 s mit 10 min Pause, ILIAS down bei funktionierendem Internet), automatisch bei laufender App (keine Mitteilung, keine Erinnerung), Abbruch in der Wartezeit, ohne Anmeldung. Dazu ein Einheitstest für `course_history()`/`Run.eta()` (Median, erste Importe, Fehler, Dauer 0, ohne Grundlage keine Schätzung) und zwei Regel-Tests, weil die Zahl der fertigen Dateien vom Zeitpunkt abhängt: Abbruch mitten im Laden (Zwischenstand wie Electron ihn liest, danach holt der nächste Lauf den Rest) und PFERD stirbt (SIGKILL an `pferd-run`).
  - Aufnahme `tests/fixtures/golden/ilias_sync_mac.json` vom Code-Stand `db9d844` (vor jeder Änderung an `sync.py`); zwei Aufnahmen byte-gleich. Ist eine Änderung gewollt (z. B. ein behobener Punkt aus „Was heute ILIAS voraussetzt“): `GOLDEN_UPDATE=1 .venv/bin/python -m unittest tests.test_golden_ilias -v`, dann den Unterschied in STATUS.md begründen. Nicht als root starten (der Fall „ohne Leserecht“ braucht das).
  - **Was er nicht sieht:** den iPad-Weg im selben Prozess (dafür `mobile/parity/session_test.py`), echte ILIAS-Seiten, PFERDs ILIAS-Crawler samt `pferd_run.py`-Korrekturen (Unterpfad, Links, Lernmodule: der local-Crawler meldet keine `STUDI-LM`-Zeilen), was `deadlines.refresh` und `learnmods.refresh` selbst tun (im Test Platzhalter), Ergebnisse der Blätter, Orga und Kalender-Abos (liefern hier 0), den genauen Wert der Restzeit im Lauf (nur im Einheitstest), Mitteilungen auf dem Bildschirm (nur der Text).
  - **Beobachtet (Stand vor M3, kein Rückschritt):** Ein Abbruch per SIGTERM lässt die gerade geladene Datei als versteckte Temp-Datei `.<Name>.tmp.<zufall>` liegen (PFERD wird hart beendet; die App zeigt sie nicht, der nächste Lauf lädt die Datei richtig). Stirbt PFERD, gilt der gerade laufende Kurs ohne Fehlerzeile als `done`, der noch wartende als `error`, der Lauf als `error`. Den Anmeldefehler-Fall löst der Test über eine Fehlerzeile mit „Login failed“ im Dateinamen aus: `AUTH_ERRORS` wird auf jede Zeile angewendet, nicht nur auf PFERDs Anmeldemeldungen.
- **Heute (243 Tests, davon 12 gegen das laufende Test-Moodle):** `test_harness.py` (Gerüst, Pflicht-Import, verschluckte Sperre, Syntax 3.13), `test_fixtures.py` (unverändert seit Aufnahme, keine Geheimnisse, Fehler mit HTTP 200, Pfade und Fristen aus den Fixtures = Manifest), `test_rules.py` (Erledigt/Fälligkeit, Pfad-Regel, Pfad-Sicherheit, erlaubte Adressen, Ersetzen von Geheimnissen; ausgedachte Eingaben für reine Funktionen), `test_moodle_client.py` (Verbindung, Anmeldung, Fehlercodes, Härtung, Schlüsselbund), `test_moodle_files.py` (Datei-Abruf: Pfade aus den Fixtures = Manifest, Gedächtnis für Pfade und Ordner, Regel, erlaubte Datei-Adressen; Abruf offline mit nachgebauter Sitzung: neu, gleich, gleiche Bytes, geändert mit Sicherung, lokal gelöscht, Fehler-JSON, abgelaufenes Token, falsche Größe, Weiterleitung, fremder Host, Symlink-Ausbruch, Sicherung scheitert, Änderungsdatum und Rechte; seit R13 auch Abbrechen (nach zwei Dateien, mitten in einer Datei, hängende Verbindung an einem echten lokalen Server mit HTTP/1.0 und Keep-alive), Ausnahme im aufrufenden Thread, zwei Downloads nachweislich gleichzeitig, Fortschritt (vorwärts, gedrosselt, nur aufrufender Thread), Übernehmen nur im aufrufenden Thread, während des Laufs zurückgelegte Datei, alte Temp-Dateien, unbekannte Größe; live: erster Lauf = Manifest auf der Platte, zweiter lädt nichts, gelöschte Datei kommt wieder, falsches Token beim Laden, geänderte Datei mit `replace_file.php` samt Zurückstellen der Zeiten, Heilung nach hartem Abbruch), `test_moodle_run.py` (Lauf über alle Kurse: Eintrag mit genau den Feldern von sync.py, Status ok/error/offline/login/cancelled, `state.json` während des Laufs, `course_history()`, `recent_changes()` der App mit NFD-Namen, unerwartete Ausnahme in einem Kurs, Netz fällt mittendrin aus, fremde Kurse im selben Run, strenge Kurs-Id; live = Manifest), `test_moodle_deadlines.py` (Fristen aus den Fixtures und live = Manifest, Regeln mit ausgedachten Antworten: Klausur-Test, Reihenfolge Termin vor Test, gleiche Id, Verlängerung, verbotene Quelle, Ort je Serie, Zeitraum, Grenze am angezeigten Tag, Termine über Tage/Zeitumstellung, Id gleich wie in JS), `test_golden_ilias.py` (ILIAS-Abruf auf dem Mac-Weg = Aufnahme, siehe oben), `test_gaps_r24.py` (Lücken aus dem Test der Tests R24: Adress-Grenzfälle in Python und JS, Sortierung nach Codepunkten auch in JS, Anmeldeprüfung vor der Kursprüfung in `sync` und iPad-Vorprüfung, erster Import mit `folder` und nur versteckten Dateien, Kurs vor Gruppe im ILIAS-Kalender, Klausur-Test ohne Zeitfenster, Tab/Zeilenumbruch im Titel, `sso_required` beendet den Lauf, Kursordner selbst ist kein Ziel, Backslash im Namen), `test_weiche.py` (Weiche Teil 1: Moodle-Einträge nie an PFERD, ILIAS-Anmeldung oder ILIAS-Kalender; iPad-Vorprüfung; ILIAS-Auswahl wie vorher), `test_sources.py` (Schalter und Quellen: Regeln, Abgleich mit `normalize_url` und `moodle_id`, Python = JavaScript in 1568 Fällen, echte Konfiguration aus der Momentaufnahme wie heute), `test_moodle_gaps_r21.py` (Lücken aus dem Test der Tests R21: Moodle-Stand unendlich, nur `submitted: true` ist erledigt, Aufgabe und Test am selben Tag, echte JSON-Datei in Fehlerform, nach Abbruch nichts mehr übernommen, gemerkter Stand nur mit regelkonformen Teilen, kein Wechsel von https auf http auch lokal, andere Fehlercodes ohne Neuanmeldung, Blatt-Kopie in der Fristen-Erinnerung, gemischte Fehler sind nicht offline), `test_moodle_app.py` (Moodle-Fristen in `get_deadlines()` der App = Manifest, erledigt von Hand oder abgegeben, Blatt-Kopie fällt weg, jüngerer Stand, Kurse verdrängen sich nicht, ILIAS-Fristen bleiben offen, ohne oder mit kaputter Datei wie vorher), `test_moodle_deadline_gaps.py` (Lücken aus dem Test der Tests R18: Fristen-Grenzen, Abfragen-Zahl, URLs, `start` beim Klausur-Test, Kursfilter, `refresh` offline, Sperre allein/geteilt, Wechsel, kaputte Markierung), `test_moodle_gaps.py` (Lücken aus dem Test der Tests R15: Status-Regeln gemischt, jeder fatale Code, erster Import mit leerem Ordner und `.DS_Store`, Dauer auch für gescheiterte Kurse, Plattenform im Lauf, Zwischenstand, Abbruch über `run.cancelled`, kein Download nach Abbruch, zu lange Antwort, Fortschritt zählt Fehler, nach der Rückkehr läuft kein Download weiter), `test_moodle_courses.py` (Kursliste aus der Fixture = Manifest, Semester-Regeln einzeln mit festen Daten, kaputte Werte, Einrichtung vor Vorlesungsbeginn, Sortierung, live gegen das Test-Moodle), `test_testmoodle.py` (Abgleich und Fixtures-Form gegen das laufende Test-Moodle). Das Gerüst bricht einen Lauf nach 300 s mit Traceback ab (Schutz vor Endlosschleifen). `test_id_gleich_wie_deadlineId_in_js` liest `web/src/lib/desktop.ts` relativ zum Repo; wer die Tests in einer Kopie von `services/ilias-sync` laufen lässt (Test der Tests), legt die Datei dort an derselben relativen Stelle ab.

## Moodle-DL: kein Bauteil

Moodle-DL lädt Moodle-Kurse über dieselbe Schnittstelle. Ordo baut es nicht ein:

- Lizenz GPL-3.0: Eingebaut müsste die ganze App unter der GPL stehen, Ordo soll aber als eigene App verkauft werden.
- Viele Abhängigkeiten (u. a. `yt_dlp`, `sentry_sdk`, `aiodns`) und eine eigene Datenbank für den Stand.

Es taugt als Vergleich (in eigener venv gegen das Test-Moodle) und seine Issues als Katalog echter Moodle-Eigenheiten. Kein Code daraus. (Lizenz laut `NOTIZEN.md`, Abhängigkeiten und eigene Datenbank laut `LOOP.md`, beides vom 2026-12-05; vor einem Vergleichslauf an PyPI nachprüfen.)

## Quellen

- Moodle-Quellcode 4.5.17 (`MOODLE_405_STABLE`, Commit `9bf85a81`, 2026-12-04), geprüft am 2026-12-05. Alle Fundstellen oben beziehen sich darauf. Ab Moodle 5.1 liegt der Code unter `public/`.
- `moodlehq/moodle-docker`, Commit `f0583ec` (2026-10-19).
- Öffentliche Abfrage TH Köln (2026-12-05): siehe `NOTIZEN.md` → „Wissen und Stolperfallen“ → „TH Köln geprüft“.
- Ordo-Code: Stand `main` am 2026-12-05, Fundstellen oben mit Datei und Funktion.

# Ordo-Konto und Abgleich zwischen Geräten

Stand 2026-11-30. Vertrag für Server (`supabase/`), Abgleich (`web/src/lib/sync/`), Backend-Adapter (Mac: `desktop/lib/`, iPad: `studi_sync/appapi/`) und Oberfläche. Wer etwas daran ändert, ändert zuerst diese Datei.

## Ziel

- Mac und iPad zeigen dasselbe: abgehakte Fristen, eigene Termine, ausgeblendete Termine, gewählte Übungsgruppen, Modulnamen und -farben, „gesehen“, Kalender-Abos, Karteikarten-Stand, Lernstatistik, Auswertungen (Zusammenfassungen, Karten), Lernzettel und Spickzettel (mit PDF), Glossar, Wochentitel, Einstellungen der Oberfläche.
- Offline zuerst: Jedes Gerät arbeitet ohne Netz weiter, der Abgleich holt nach. Nie eine Wartezeit für den Nutzer.
- **Nie über den Server:** Uni-Passwort, ILIAS-Dateien selbst (die lädt jedes Gerät von ILIAS), Mails, Google-Token, Gerätedaten wie Fensterbreiten.
- Billig: nur Änderungen übertragen, gleiche Inhalte einmal (Auswertung je Datei-Hash, PDF je Hash), ein Realtime-Signal pro Push statt pro Zeile.

## Aufbau

```
Oberfläche (web, läuft auf Mac und iPad)
  web/src/lib/sync/          Abgleich: HLC, Outbox, Push/Pull, Realtime, Anmeldung
     │ liest/schreibt
     ├── localStorage (Whitelist, „pref“)
     └── window.studi.sync   Datendateien des Backends (gleiche Schnittstelle auf Mac und iPad)
            Mac:  desktop/lib/sync-files.js   (IPC „studi:sync:*“)
            iPad: studi_sync/appapi/syncfiles.py (über OrdoCore.call)
  ⇅ HTTPS (supabase-js)
Supabase (EU, Stockholm)
  Auth (E-Mail-Code, Sign in with Apple), Postgres + RLS, Storage (PDFs), Realtime, Edge Functions
```

Der Abgleich läuft in der Oberfläche, solange die App offen ist (Mac: Fenster offen oder im Dock, iPad: im Vordergrund). Das reicht, weil fast alle Änderungen aus Klicks in der Oberfläche entstehen.

## Datensatz (Record)

Alles, was abgeglichen wird, ist ein Record:

| Feld | Bedeutung |
|---|---|
| `collection` | Art, z. B. `done`, `card` (Kleinbuchstaben, 2–20 Zeichen) |
| `key` | Schlüssel in der Art (1–512 Zeichen), gleich auf allen Geräten |
| `value` | JSON, `null` = gelöscht (Grabstein) |
| `hlc` | Hybrid Logical Clock, entscheidet „wer zuletzt“ |

**HLC:** `"<ms, 13 Ziffern>-<Zähler, 4 hex>-<Geräte-Id, 12 Zeichen [a-z0-9]>"`, z. B. `1795261779969-0003-k3j9x0p2m1qa`. Vergleich als Text (Collation „C“). Senden: `ms = max(jetzt, letzte.ms)`, gleiche ms → Zähler + 1. Empfangen: letzte = max(letzte, empfangene) (nur ms+Zähler). Records aus der ersten Übernahme (siehe unten) bekommen `0000000000000-0000-<gerät>` und verlieren damit gegen alles, was schon auf dem Server liegt. Der Server lehnt HLCs mit ms > Serverzeit + 10 min ab (`clock_skew`).

Geräte-Id: 12 Zeichen `[a-z0-9]`, zufällig je Installation, gespeichert in den Metadaten des Abgleichs.

## Arten (collections)

Backend-Dateien liegen im Datenordner (`~/Library/Application Support/Studi-Helfer/` bzw. iPad `Library/Application Support/Studi-Helfer/`). „Weg“ = Ort in der Datei.

| collection | Datei · Weg | key | value | Zusammenführen |
|---|---|---|---|---|
| `done` | `deadlines-done.json` · `done{}` | Frist-Id (`kurs|titel|datum`) | ms (Zeitpunkt) | LWW |
| `event` | `custom-events.json` · `events[]` (nach `id`) | Termin-Id | Termin wie `cleanEvent` | LWW |
| `hidden` | `custom-events.json` · `hidden[]` (Texte) | ausgeblendeter Schlüssel | `true` | LWW |
| `slot` | `config.json` · `slotChoices{modul: string[]}` | `<modulId>/<slotKey>` (erstes `/` trennt) | `true` | LWW; leere Liste → Modul-Eintrag löschen |
| `module` | `config.json` · `modules{modul:{name?,color?}}` | `<modulId>/name`, `<modulId>/color` | Text | LWW; danach Ordner neu ordnen (applyLayout) |
| `calendar` | `config.json` · `calendars[]` (nach `id`) | Kalender-Id | `{id,url,name}` | LWW; danach Kalender neu holen |
| `seen` | `seen.json` · `seen{}` | Datei-Id (`kursId:relPfad`) | ms | **max** (größerer Zeitpunkt gewinnt) |
| `course` | `config.json` · `courses[]` | Kurs-Id | `{selected, videos, title, folder}` | nur senden; wird **nicht** in config.json geschrieben, sondern dient der Einrichtung auf einem neuen Gerät als Vorauswahl |
| `card` | `study/cards.json` · Wurzel `{cardId:{box,due,reviews,suspended?}}` | Karten-Id (`hash16:index`) | Kartenstand | LWW; bei der ersten Übernahme gewinnt der Stand mit mehr `reviews` |
| `studylog` | `study/log.json` | `d/<YYYY-MM-DD>/<gerät>` bzw. `n/<datum>/<gerät>` | Anzahl | eigenes Gerät = `log.days`/`log.newDays`; fremde Geräte stehen in `log.remote{gerät:{days,newDays}}`; Statistik summiert (G-Counter, nichts geht verloren). Nur die letzten 400 Tage |
| `analysis` | `study/analyses.json` · Wurzel `{sha256: Auswertung}` | sha256 (64 hex) | Auswertung | LWW |
| `sheet` | `study/sheets.json` · `sheets[]` (nach `id`) | Lernzettel-Id | Lernzettel **ohne** `pdf`, dazu `pdfSha`, `pdfSize` | LWW; PDF im Storage (unten) |
| `glossary` | `study/glossary.json` · `{modul:{custom[],edits{}}}` | `<modulId>/c/<eintragId>` bzw. `<modulId>/e/<autoKey>` (die ersten zwei `/` trennen) | Eintrag bzw. Änderung | LWW |
| `weektitle` | `study/week-titles.json` · Wurzel `{modul:{sig,titles,at}}` | Modul-Id | `{sig,titles,at}` | LWW (spart KI-Aufrufe auf dem anderen Gerät) |
| `pref` | localStorage (Whitelist unten) | Speicher-Schlüssel, bei Karten-Modus `<schlüssel>#<teil>` | geparster Wert | LWW |
| `resume` | nur im Abgleich | `last` | `{device, deviceName, at, screen}` | LWW („Weiter, wo du warst“) |

**localStorage-Whitelist** (Modus: `value` = ganzer Wert, `map` = je Eigenschaft eines Objekts, `set` = je Eintrag einer Liste von Texten). Vor dem Bauen die echte Form im Code prüfen:

| Schlüssel | Modus |
|---|---|
| `studi.weeksReviewed`, `studi.hiddenWeeks`, `studi.docTypes`, `studi.snoozed` | map |
| `studi.examRegistered`, `studi.unsubscribed`, `studi.ignoredEvents`, `studi.placeFavs` | set (falls Liste) |
| `studi.progress`, `studi.mensa.prefs`, `studi.sheetTone`, `studi.sheetPrefs3`, `studi.filesGroup`, `studi.showClasses`, `studi.calMode`, `studi.welcomeSeen`, `studi.reviewSince`, `studi.calendars` | value |
| Präfixe `studi.math.<modul>`, `studi.glossarySeen.<modul>` | value |

**Nie abgleichen:** `studi.weather`, `studi.places.v2`, `studi.mensa.v1`, `studi.reminderIds`, `studi.navClosed`, `studi.mailPanes`, `studi.vpnSetupDone`, `studi.vpnManual`, `studi.mailSeen`, `studi-theme` (Erscheinungsbild je Gerät), `ordo.demo`, alles mit `.demo` am Ende, `study/hashes.json`, `study/unreadable.json`, `reminders-sent.json`, `runs.jsonl` und alle übrigen Dateien.

## Server (Supabase)

### Tabellen (alle mit RLS)

- `profiles(user_id pk → auth.users on delete cascade, plan text 'free'|'plus' default 'free', plan_until timestamptz, created_at)`: legt ein Trigger bei neuem Nutzer an. Nutzer lesen nur sich selbst, ändern nichts (Plan setzt nur die RevenueCat-Funktion).
- `devices(user_id, id text, name text, platform 'mac'|'ipad'|'iphone'|'web', app_version text, created_at, last_seen, pk(user_id,id))`: lesen und löschen nur eigene.
- `records(user_id, collection, key, value jsonb, hlc text collate "C", device_id text, seq bigint, updated_at, pk(user_id,collection,key))`, Index `(user_id, seq)`. Nur lesen (eigene); schreiben nur über `sync_push`. Grenzen: Wert ≤ 256 KB, ≤ 50 000 Records je Nutzer.
- `ai_usage(user_id, day date, requests, input_tokens, output_tokens, pk(user_id,day))`: schreibt nur die KI-Funktion.
- `sync_settings` (eine Zeile): `horizon_seq`, bis wohin Grabsteine aufgeräumt sind.

### Funktionen (RPC, `security definer`, `search_path = ''`)

- `sync_hello(p_device text, p_name text, p_platform text, p_version text) → {plan, plan_until, devices:[{id,name,platform,app_version,last_seen}], server_time}`: Gerät eintragen/aktualisieren.
- `sync_push(p_device text, p_records jsonb) → {applied, ignored}`. `p_records = [{collection,key,value,hlc}]`, höchstens 500 je Aufruf. Pro Nutzer serialisiert (`pg_advisory_xact_lock`), damit `seq` in Commit-Reihenfolge vergeben wird. Übernimmt nur, wenn `hlc` neuer ist als der gespeicherte. Bei `applied > 0` genau ein `realtime.send({device}, 'changed', 'sync:<uid>', private)`. Fehler: `clock_skew`, `too_large`, `quota`.
- `sync_pull(p_since bigint default 0, p_limit int default 1000, p_device text default null) → {records:[{collection,key,value,hlc,seq}], next, more, reset}`. `reset = true`, wenn `0 < p_since < horizon_seq` (Gerät war zu lange weg, siehe Neuabgleich). Mit `p_device` fehlen Zeilen, die zuletzt von diesem Gerät kamen (spart das Echo jedes Pushs). Der Client lässt `p_device` weg, wenn er nicht sicher weiß, was auf dem Server liegt: Cursor 0, Neuabgleich, Push ohne Antwort oder Push mit `ignored > 0`. `next` ist ein undurchsichtiger Cursor (ohne weitere Seite die aktuelle Position); Seiten enden auch bei ~4 MB.
- Fehler (SQLSTATE / Text): `OR001 clock_skew`, `OR002 too_large`, `OR003 quota`, `OR004 invalid_*`, `OR005 not_signed_in`; anonyme Aufrufer `42501`.
- `sync_forget_device(p_device text)`.
- Aufräumen (pg_cron, täglich): Grabsteine älter als 180 Tage löschen, `horizon_seq` nachziehen.

### Realtime

Privater Kanal `sync:<uid>`; RLS auf `realtime.messages` erlaubt nur dem Nutzer selbst das Empfangen. Geräte verbinden sich nur, solange die App sichtbar ist. Fällt Realtime aus: Abfrage alle 5 min und bei jedem Fokus.

### Storage

Bucket `sheets` (privat, PDF, ≤ 25 MB), Pfad `<uid>/<sha256>.pdf`, Richtlinien: nur eigener Ordner. Gleicher Inhalt = gleicher Pfad (einmal hochladen). Wird der letzte Lernzettel mit einem Hash gelöscht, löscht der Abgleich die Datei.

### Edge Functions

- `account-delete` (POST, angemeldet): löscht Storage-Ordner und Nutzer (Records, Geräte, Profil per Cascade). Pflicht für den App Store.
- `ai` (POST, angemeldet): Tor für die bezahlten KI-Funktionen. Prüft Plan „plus“ und Tageskontingent, ruft Anthropic mit dem Server-Key, zählt Verbrauch. `AI_MOCK=1` oder kein Key → feste Testantwort (in Tests nie echte Aufrufe). Fehler: `not_signed_in`, `needs_plan`, `quota`, `upstream`.
- `revenuecat` (POST, Header `Authorization: Bearer <REVENUECAT_WEBHOOK_SECRET>`): setzt `profiles.plan/plan_until` je Kauf-Ereignis. `app_user_id` = Supabase-Nutzer-Id.

## Backend-Schnittstelle `window.studi.sync`

Typen in `web/src/lib/desktop.ts` (`SyncBackendApi`, `SyncPatchOp`, `SyncFile`). Mac (Node) und iPad (Python) verhalten sich gleich; Paritätstest in `mobile/parity/`.

- `stamps()`: Marke je Datei, `"<mtimeMs>:<size>"` oder `""`.
- `read(file)`: ganze Datei (fehlt sie: leerer Standard wie in backend.js, z. B. `{done:{}}`).
- `patch(file, ops)`: alle Änderungen einer Datei unter einer Sperre, dann einmal schreiben (tmp + rename). Antwort zusätzlich `effects` (`layout`/`calendars`/`deadlines`/`files`), damit das iPad ohne Ereignisse neu laden kann. `seen` übernimmt das Backend nur, wenn der Zeitpunkt größer ist. Erlaubte Wege je Datei:
  - `deadlines-done.json`: `done`
  - `custom-events.json`: `events` (Werte durch `cleanEvent`), `hidden`
  - `seen.json`: `seen`
  - `config.json`: `slotChoices`, `modules` (Name wie `renameModule` gesäubert, Farbe aus der Farbliste), `calendars`
  - `study/cards.json`, `study/analyses.json`, `study/glossary.json`, `study/week-titles.json`: Wurzel
  - `study/log.json`: `remote`
  - `study/sheets.json`: `sheets` (ein mitgeschicktes `pdf` wird ignoriert; lokales `pdf` bleibt erhalten, außer `pdfSha` ändert sich)
  
  Anderes wird verworfen und in `rejected` gezählt. Folgen: `modules` → Ordner neu ordnen; `calendars` → Kalender im Hintergrund holen; Fristen-Dateien → `deadlinesChanged`; `seen` → `filesChanged`. Die Oberfläche lädt nach dem Anwenden selbst neu (Ereignis `studi:synced`, unten).
- `blobInfo/blobUpload/blobDownload` für Lernzettel-PDFs: Upload direkt per PUT an die signierte Adresse (Body = PDF, `content-type: application/pdf`), Download direkt nach `<Uni-Ordner>/Study sheets/<Name>.pdf` (gleiche Namensregel wie `pdfPathFor`), danach `sheets[].pdf` setzen. Hash wird geprüft.

## Abgleich (`web/src/lib/sync/`)

**Lokale Metadaten** (IndexedDB `ordo-sync`): Geräte-Id, Nutzer-Id, Pull-Cursor, letzte HLC, je Record `{hlc, h}` (h = Hash des kanonischen JSON), Outbox.

**Ablauf**

1. *Scan* (bei `kick()`, alle 15 s solange sichtbar, beim Verstecken): Marken vergleichen, nur geänderte Dateien lesen, in Records zerlegen, mit `h` vergleichen. Neu/geändert → Outbox mit neuer HLC, verschwunden → Grabstein.
2. *Push* (1,5 s nach der letzten Änderung, sofort beim Verstecken/Schließen): Outbox in Paketen à 500.
3. *Pull* (Start, Fokus, Realtime-Signal, nach jedem Push mit `applied > 0` anderer Geräte): ab Cursor. Remote gewinnt, wenn seine HLC neuer ist als der bekannte Stand und als ein wartender Eintrag in der Outbox. Anwenden je Datei mit einem `patch`, danach die Datei neu lesen und `h` aus dem **gespeicherten** Wert bilden (sonst Echo durch Säubern im Backend). Danach `window.dispatchEvent(new CustomEvent("studi:synced", {detail:{collections}}))`, bei Einstellungen zusätzlich `"studi:prefs"` mit `{keys}`.
4. *Erste Übernahme* (Cursor 0, z. B. erstes Anmelden auf einem Gerät mit Daten): erst alles holen und anwenden (Server gewinnt; `seen` max; `card` mehr `reviews`), dann lokale Schlüssel, die der Server nicht kennt, mit HLC-Zeit 0 senden.
5. *Neuabgleich* (`reset`): alles ab 0 holen; bekannte Records, die nicht mehr kommen, lokal löschen.

**Fehler:** offline → Status „offline“, nichts geht verloren; Serverfehler → Wiederholen mit wachsender Pause (2 s … 5 min); `clock_skew` → Hinweis „Check the date and time on this device“; abgelaufene Anmeldung → Status „signed out“, Daten bleiben lokal.

**Lernzettel-PDFs:** Beim Erstellen speichert der Mac `pdfSha`/`pdfSize` in `sheets.json`. Fehlt auf dem Mac die PDF eines Lernzettels von einem anderen Gerät, meldet `openSheet` erst `not_downloaded` (die Oberfläche lädt die gleiche PDF vom Konto) und druckt nur neu, wenn das nicht klappt. Neuer/aktualisierter Lernzettel mit lokaler PDF → `blobInfo` → falls Hash neu: signierte Upload-Adresse holen → `blobUpload` → Record mit `pdfSha`. Auf dem anderen Gerät wird die PDF erst beim Öffnen geladen (`fetchSheet(id)`); das iPad lädt die 5 neuesten vorab. Der Mac braucht sie nicht zwingend, weil er Lernzettel aus den Daten neu drucken kann.

**Öffentliche API** (`import { sync, useSync } from "@/lib/sync"`):

```ts
type SyncState = "off" | "idle" | "syncing" | "offline" | "error";
interface SyncDevice { id: string; name: string; platform: "mac" | "ipad" | "iphone" | "web"; lastSeen: number; current: boolean }
interface SyncStatus {
  configured: boolean;          // Supabase-Adresse/Schlüssel beim Bauen gesetzt
  signedIn: boolean; email?: string; userId?: string;
  state: SyncState; error?: string; lastSyncAt?: number; pending: number;
  plan: "free" | "plus"; devices: SyncDevice[];
  appleAvailable: boolean;      // Sign in with Apple eingerichtet (NEXT_PUBLIC_APPLE_SIGNIN=1)
}
useSync(): SyncStatus
sync.start(): void                      // einmal in AppShell (nicht im Demo-Modus)
sync.requestCode(email): Promise<Ok | Fail>
sync.verifyCode(email, code): Promise<Ok | Fail>
sync.signInWithApple(): Promise<Ok | Fail>
sync.signOut(): Promise<void>           // lokale Daten bleiben
sync.deleteAccount(): Promise<Ok | Fail>
sync.syncNow(): Promise<void>
sync.kick(): void                       // nach jeder Nutzeraktion, die Daten ändert
sync.forgetDevice(id): Promise<void>
sync.fetchSheet(id): Promise<Ok<{ path: string }> | Fail>
sync.setResume(screen | null): void;  sync.useResume(): { deviceName: string; at: number; screen: unknown } | null
sync.remoteCourses(): Promise<Record<string, { selected: boolean; videos: boolean; title: string }>>
```

## Anmeldung

- **E-Mail-Code** (überall, sofort): `signInWithOtp` + `verifyOtp` mit 6 Ziffern, kein Link (Links landen im falschen Browser). Produktion braucht eigenen SMTP-Versand (Supabase selbst schickt nur wenige Mails pro Stunde), z. B. Resend.
- **Sign in with Apple** (iPad nativ über `OrdoCore.appleSignIn` → `signInWithIdToken`; Mac später über den Browser): braucht das Apple-Entwicklerkonto. Bis dahin ist der Knopf ausgeblendet (`appleAvailable`).
- Sitzung liegt im sicheren Speicher (`window.studi.secure`: Mac safeStorage-verschlüsselt, iPad Schlüsselbund), nur im Browser zum Entwickeln in localStorage.
- Abmelden lässt alle Daten auf dem Gerät. Konto löschen löscht alles auf dem Server, lokal bleibt alles.

## Study auf dem iPad

Mit Konto zeigt das iPad Study mit allem, was vom Mac kommt: Karteikarten lernen, Lernzettel öffnen, Glossar, Formeln, Fortschritt. Erstellen (Auswertung, neue Lernzettel) braucht KI und bleibt auf dem Mac, bis der bezahlte Plan über die Funktion `ai` läuft. Dafür gibt es `studi_sync/appapi/study.py` mit denselben Methoden wie `desktop/lib/study.js` (ohne KI).

## Kosten (Supabase Free: 500 MB Datenbank, 1 GB Speicher, 5 GB Traffic, 50 000 Nutzer/Monat, 200 Realtime-Verbindungen)

- Pro Nutzer und Semester grob 1–2 MB Datenbank (Auswertungen machen 80 % aus) und je Lernzettel ~0,3–2 MB Speicher.
- Ein Push = eine Anfrage + ein Realtime-Signal; Abfragen ohne Änderung liefern ein paar Bytes.
- Free reicht für die Beta (einige Hundert Nutzer). Danach Pro (25 $/Monat, 8 GB). Auswertungen je Datei-Hash für alle Studis eines Kurses zu teilen wäre der größte Hebel, ist aber **rechtlich offen** (Weitergabe einer Bearbeitung der Folien an andere, §§ 19a/23 UrhG; ILIAS-Material nur für Kursmitglieder; eigene Abgaben/Gruppen-Dateien enthalten Personendaten). Nur mit Anwalt oder Erlaubnis von Uni/Dozenten, dann nur Vorlesungsmaterial, nur an Nutzer mit derselben Datei (Hash), Zusammenfassung in eigenen Worten. Sichere Hebel ohne Teilen siehe NOTIZEN „KI-Kosten“.

## Tests

- Server: `supabase test db` (pgTAP in `supabase/tests/`), Funktionen mit `AI_MOCK=1`.
- Abgleich: `node --test "web/src/lib/sync/test/*.test.ts"` (mehr Zufallsläufe: `SYNC_FUZZ_SEEDS=1000`) mit simuliertem Server und mehreren Geräten (offline, Konflikte, Uhr falsch, Echo, erste Übernahme), dazu Integrationstest gegen das lokale Supabase.
- Adapter: Paritätstest Node ↔ Python (`bash mobile/parity/run.sh`).

## Einrichten (echtes Projekt)

1. supabase.com → Projekt (bei uns: Id `qvglltbbzrlxwovvkcha`, Region Stockholm `eu-north-1`; jede EU-Region passt).
2. Öffentliche Werte `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` in `web/.env` (committet); Befehlszeile: `supabase login`.
3. `supabase link --project-ref <id>`, `supabase db push --remote`, `supabase functions deploy --project-ref <id>`, Einstellungen `python3 supabase/scripts/config-production.py --push` (Vorlagen erst mit eigenem SMTP, sonst `--no-templates`).
4. Auth → SMTP (z. B. Resend), E-Mail-Vorlage mit `{{ .Token }}`.
5. Für die fertige Mac-App und das iPad: dieselben zwei `NEXT_PUBLIC_…`-Werte beim Bauen setzen (Actions-Variablen).
6. Später: Apple-Anbieter in Auth einschalten (Services-ID, Schlüssel), RevenueCat-Webhook auf die Funktion `revenuecat`.

Lokal: `colima start`, dann `supabase start` im Repo (Adressen und Schlüssel: `supabase status`).

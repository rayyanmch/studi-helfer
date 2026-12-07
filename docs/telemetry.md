# Nutzungsstatistik

Stand 2026-12-01. Entscheidung siehe NOTIZEN „Entscheidungen“ vom 01.12. (keine Rechtsberatung, vor dem Start prüfen lassen). Wer etwas ändert, ändert zuerst diese Datei.

## Grundsätze

- **Ohne Einwilligung** nur Summen aus Daten, die für eine Funktion ohnehin anfallen: aktive Geräte/Konten (aus `devices.last_seen` des Kontos) und laufende Mac-Apps (aus der stündlichen Update-Abfrage). Keine Kennung, keine IP, keine Verläufe pro Gerät.
- **Mit Einwilligung (Opt-in)** Ereignisse mit einer zufälligen Statistik-Kennung, die erst bei der Einwilligung entsteht, getrennt von Konto und Geräte-Id ist und beim Ausschalten lokal und auf dem Server gelöscht wird.
- Standard: aus. Frage in der Einrichtung für alle, Ja und Nein gleich sichtbar, kein vorausgewählter Haken, nicht an Konto/AGB gekoppelt. Schalter in Settings → Privacy, Widerruf so leicht wie Einwilligung.
- **Nie:** Kurs-/Dateinamen, Mail-Inhalte, Suchbegriffe, Uni-Kennung, E-Mail, Pfade, IP, freie Texte. Nur feste Wörter aus den Listen unten und Zahlen.
- Rohdaten 90 Tage, danach nur Tagessummen.

## Server

Schema `telemetry` (nicht über die API erreichbar; Zugriff nur über `service_role`-Funktionen), Auswertungen als Ansichten im Schema `stats` (für das Supabase-Dashboard, SQL-Editor).

| Tabelle | Inhalt |
|---|---|
| `telemetry.usage_daily(day, platform, app_version, devices_1d, devices_7d, devices_30d, accounts_1d, accounts_7d, accounts_30d)` | täglich (pg_cron) aus `public.devices.last_seen`; nur Summen |
| `telemetry.update_checks(hour, platform, channel, app_version, count)` | Abfragen pro Stunde × Plattform × Kanal × Version |
| `telemetry.installs(install_id uuid, first_day, last_day, platform, app_version, os, uni)` | nur Opt-in |
| `telemetry.events(id, install_id, day, at, kind, props jsonb, platform, app_version)` | nur Opt-in, 90 Tage |
| `telemetry.daily(day, kind, platform, app_version, events, installs)` | Tagessummen der Ereignisse, bleiben |

Ansichten in `stats`: laufende Apps pro Stunde/Tag, Versionen der letzten 7 Tage, aktive Geräte 1/7/30 Tage, Opt-in: Wiederkehr nach 1 und 4 Wochen, Funktionsnutzung, Fehlerquote beim Abruf.

### Funktionen (Edge Functions, ohne Anmeldung, CORS wie die anderen)

- `GET /functions/v1/latest?platform=mac&channel=stable|beta&version=<commit>` → liefert `latest.json` des passenden GitHub-Release unverändert (Zwischenspeicher 5 min je Release): `stable` → Release „stable“ (freigegebene Fassungen, Standard in der App), sonst → Release „latest“ (Beta; Apps vor dem Kanal schicken `latest`). Zählt dabei nur `(Stunde, Plattform, Kanal, Version)` hoch. Keine IP, kein User-Agent, keine Kennung gespeichert. GitHub nicht erreichbar → 502, die App fällt auf GitHub direkt zurück.
- `POST /functions/v1/events` mit `{ installId, app: { version, platform: "mac"|"ipad", os, uni }, events: [{ kind, at, props }] }` → `{ ok: true, accepted }`. Prüft und verwirft alles außerhalb der Listen unten (unbekannte Art → Ereignis weg, unbekannte Eigenschaft → Eigenschaft weg). Grenzen: 100 Ereignisse je Aufruf, 2000 je Kennung und Tag (`429 rate_limited`), `at` höchstens 7 Tage alt und nicht in der Zukunft (+10 min). `installId` = UUID v4.
- `DELETE /functions/v1/events` mit `{ installId }` → `{ ok: true, deleted }`: löscht Kennung, Ereignisse (Tagessummen bleiben, sie enthalten keine Kennung).

### Ereignisse (feste Liste)

| kind | props | wann |
|---|---|---|
| `ping` | – (App-Angaben stehen in `app`) | einmal pro Tag beim Start |
| `view` | `name`: today, calendar, new, courses, course, mail, study, progress, places, mensa, search, settings | Bereich geöffnet (höchstens einmal pro Bereich und Stunde) |
| `sync` | `result`: ok, error, offline, login, cancelled, ilias_down; `code`: Fehlercode (Wort); `seconds`: Zahl; `trigger`: auto, manual, start, background; `files`: Anzahl neuer Dateien | Abruf von ILIAS beendet |
| `study` | `action`: review, sheet_open, sheet_create, analyze, glossary, export | Funktion genutzt (nie Inhalt) |
| `account` | `action`: sign_in, sign_out, delete; `method`: email, apple | Ordo-Konto |
| `error` | `area`: Wort; `code`: Wort | unerwarteter Fehler (ohne Text, Pfad, Namen) |

Werte: Wörter `^[a-z0-9_.:-]{1,40}$`, Zahlen 0…10 000 000, Wahrheitswerte. `uni`: Kürzel wie `uni-koeln`. `os`: z. B. `macos-27.2`, `ipados-27.2`.

## App

- `web/src/lib/telemetry.ts`: `track(kind, props)`, `consent()` / `setConsent(on)`, `useTelemetryConsent()`. Ohne Einwilligung tut `track` nichts (nichts wird gemerkt). Mit Einwilligung: Warteschlange in localStorage (`ordo.telemetry.queue`, höchstens 500), Senden gebündelt alle 5 min und beim Verstecken der App. Kennung in `ordo.telemetry` (`{ consent, id, asked }`), wird **nicht** zwischen Geräten abgeglichen (Einwilligung gilt je Gerät).
- Einwilligung: Frage am Ende der Einrichtung (`Setup.tsx`) und einmalig auf der Startseite für alle, die schon eingerichtet sind und noch nicht gefragt wurden. Text englisch, ehrlich: „Help improve Ordo“ / „Share anonymous usage stats: which parts of Ordo you open and whether fetching from ILIAS works. Never your files, courses, mails or searches. You can turn it off anytime in Settings.“ (Wer nur Moodle nutzt, liest dort „Moodle“ statt „ILIAS“.) Knöpfe „Share stats“ und „No thanks“ gleich groß.
- Settings → Privacy: Schalter „Share anonymous usage stats“; aus → Kennung lokal löschen und `DELETE /events`.
- Mac: `desktop/lib/updater.js` fragt `latest.json` über die Funktion `latest` (Adresse aus `ORDO_UPDATE_URL` bzw. Konstante, solange leer: GitHub direkt), bei Fehler oder nach 5 s GitHub direkt.

## Präzisierungen (Stand der Umsetzung)

- `usage_daily` hat zusätzlich Zeilen mit `platform`/`app_version = 'all'` (ein Konto mit Mac und iPad zählt dort einmal).
- `events.day` = UTC-Tag von `at`; das Tageslimit gilt je Kennung und Tag; würde ein Aufruf es überschreiten, wird nichts gespeichert (429).
- Ungültige `app.version`/`os`/`uni` werden leer gespeichert; Update-Zähler kürzen Version/Kanal auf `[a-z0-9_.:-]{1,40}`, unbekannte Plattform = `other`, ab 200 verschiedenen Zeilen pro Stunde zählt alles unter `other`.
- Kennungen ohne Ereignis seit 180 Tagen verfallen (`installs`), Rohereignisse nach 90 Tagen, Tagessummen bleiben.
- Erlaubte Arten/Eigenschaften stehen an zwei Stellen: `supabase/functions/events/index.ts` (`KINDS`) und `telemetry.clean_props` in der Migration. Beide ändern.
- Anfragen an Supabase stehen mit IP kurz in den Protokollen von Supabase (außerhalb unserer Tabellen); steht in der Datenschutzerklärung (`[LOG-TAGE]`).
- Vor dem Release in `desktop/lib/updater.js` `UPDATE_PROXY_URL` auf `<Projekt>/functions/v1/latest` setzen.

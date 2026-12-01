# Supabase (Konto und Abgleich)

Server-Teil für Konto und Abgleich zwischen Geräten (Vertrag: `docs/sync.md`) und für die Nutzungsstatistik (Vertrag: `docs/telemetry.md`).

- `migrations/`: Tabellen (`profiles`, `devices`, `records`, `ai_usage`, `sync_settings`), RLS, RPCs `sync_hello`/`sync_push`/`sync_pull`/`sync_forget_device`, Realtime-Richtlinie, Bucket `sheets`, Aufräumen per pg_cron (täglich 03:23 UTC), Hilfsfunktionen für KI und RevenueCat (nur `service_role`).
- `functions/`: Edge Functions `account-delete`, `ai`, `revenuecat`, `latest`, `events` (gemeinsame Helfer in `_shared/`).
- `templates/sign-in-code.html`: E-Mail mit dem 6-stelligen Anmeldecode.
- `tests/`: pgTAP (`*_test.sql`), `integration.mjs` und `telemetry.integration.mjs` (gegen das laufende lokale Supabase).

## Lokal

```bash
colima start                     # Docker
supabase start                   # Adressen und Schlüssel: supabase status
supabase db reset                # Datenbank neu aus den Migrationen
supabase test db                 # pgTAP
supabase db lint                 # plpgsql prüfen
```

Edge Functions mit Testwerten (Datei **außerhalb** des Repos, z. B. `~/.ordo-functions.env`):

```bash
printf 'AI_MOCK=1\nREVENUECAT_WEBHOOK_SECRET=%s\n' "$(openssl rand -hex 24)" > ~/.ordo-functions.env
printf 'LATEST_JSON_URL=http://host.docker.internal:54390/latest.json\nLATEST_CACHE_SECONDS=2\n' >> ~/.ordo-functions.env
supabase functions serve --env-file ~/.ordo-functions.env
node --env-file=$HOME/.ordo-functions.env supabase/tests/integration.mjs             # zweites Terminal
node --env-file=$HOME/.ordo-functions.env supabase/tests/telemetry.integration.mjs   # Statistik
```

`integration.mjs` liest die lokalen Schlüssel aus `supabase status -o json`, legt zwei Wegwerf-Nutzer an (Code aus Mailpit bzw. Admin-API) und prüft Push/Pull, Realtime, Storage (signierte Adressen, roher PUT), `ai` im Mock, `revenuecat` und `account-delete`. Mit `VERBOSE=1` zeigt es Details. Ohne `ANTHROPIC_API_KEY` oder mit `AI_MOCK=1` ruft `ai` nie Anthropic auf.

## Fehler der RPCs

Der Client erkennt sie an `error.code` (SQLSTATE) bzw. `error.message`:

| code | message | wann |
|---|---|---|
| `OR001` | `clock_skew` | HLC mehr als 10 min nach der Serverzeit (Hinweis: „Check the date and time on this device“) |
| `OR002` | `too_large` | Wert > 256 KB oder mehr als 500 Records je Push |
| `OR003` | `quota` | mehr als 50 000 Records je Nutzer |
| `OR004` | `invalid_device`, `invalid_platform`, `invalid_record` | falsche Eingaben |
| `OR005` | `not_signed_in` | keine Anmeldung oder Konto gelöscht |

Edge Functions antworten mit JSON `{ "error": "not_signed_in" | "needs_plan" | "quota" | "rate_limited" | "upstream" | "bad_request" | "too_large" }` (HTTP 401/402/429/429/502/400/413); bei `bad_request` sagt `detail`, was nicht stimmt.

## Echtes Projekt

```bash
supabase login                                  # oder SUPABASE_ACCESS_TOKEN setzen
supabase link --project-ref <projekt-id>
supabase db push                                # Migrationen
supabase functions deploy                       # alle Funktionen (verify_jwt aus config.jsonc)
supabase secrets set ANTHROPIC_API_KEY=… REVENUECAT_WEBHOOK_SECRET=…
```

Im Dashboard (oder nach Prüfen per `supabase config push`): Auth → URL-Konfiguration (`http://127.0.0.1:38917`, `capacitor://localhost`), E-Mail-Vorlage „Magic Link“ und „Confirm signup“ mit `{{ .Token }}` (Inhalt aus `templates/sign-in-code.html`), eigener SMTP-Versand (z. B. Resend). RevenueCat-Webhook: `https://<projekt-id>.supabase.co/functions/v1/revenuecat`, Authorization-Wert `Bearer <REVENUECAT_WEBHOOK_SECRET>`.

## Secrets

| Name | wofür |
|---|---|
| `ANTHROPIC_API_KEY` | Funktion `ai`; fehlt er, liefert `ai` die feste Testantwort |
| `REVENUECAT_WEBHOOK_SECRET` | Funktion `revenuecat`; fehlt es, antwortet sie 500 `not_configured` |
| `AI_MOCK` | nur lokal/Tests: `1` = nie Anthropic aufrufen |
| `LATEST_JSON_URL` | optional, nur Tests: Quelle für `latest` statt GitHub (`…/releases/download/latest/latest.json`) |
| `LATEST_CACHE_SECONDS` | optional, nur Tests: Zwischenspeicher von `latest` (Standard 300, 1–3600) |

`SUPABASE_URL` und `SUPABASE_SERVICE_ROLE_KEY` (bzw. `SUPABASE_SECRET_KEYS`) setzt Supabase in den Funktionen selbst. Keine `.env`-Dateien ins Repo (`supabase/.gitignore`).

## Statistik

Vertrag und Ereignisliste: `docs/telemetry.md`. Rohdaten im Schema `telemetry`, Auswertungen als Ansichten im Schema `stats`; beide sind nicht über die API erreichbar (auch nicht mit dem Secret Key), gelesen wird im Dashboard → SQL Editor (Rolle `postgres`). Alle Tage und Stunden in UTC.

- `latest` (GET, ohne Anmeldung): `?platform=mac&channel=latest&version=<commit>` → `latest.json` unverändert (`application/json`, `no-store`, 5 min im Speicher), zählt `(Stunde, Plattform, Kanal, Version)`; GitHub nicht erreichbar → 502 `{ "error": "upstream" }`.
- `events` (ohne Anmeldung): `POST` → `{ "ok": true, "accepted": n }` (Verworfenes zählt nicht), `429 rate_limited` ab 2000 Ereignissen je Kennung und Tag (der ganze Aufruf wird dann nicht gespeichert), `400 bad_request` mit `detail` = `json` | `install_id` | `app` | `platform` | `events` | `too_many`, `413 too_large` (Body > 64 KB). `DELETE { installId }` → `{ "ok": true, "deleted": <Anzahl gelöschter Ereignisse> }` (auch 0 für unbekannte Kennungen).
- Erlaubte Arten und Eigenschaften stehen zweimal: `functions/events/index.ts` (`KINDS`) und `telemetry.clean_props` in der Migration. Immer beide ändern.
- pg_cron: `ordo-telemetry-usage` (00:05, `private.telemetry_usage_daily()`: aktive Geräte/Konten von gestern aus `devices.last_seen`), `ordo-telemetry-rollup` (00:15, `private.telemetry_rollup()`: Tagessummen, dann Ereignisse älter als 90 Tage löschen).

| Ansicht | Inhalt |
|---|---|
| `stats.running_apps_hourly` / `running_apps_daily` | Update-Abfragen je Stunde bzw. Spitze/Mittel je Tag (≈ laufende Mac-Apps) |
| `stats.versions_7d` | Versionen der letzten 7 Tage mit Anteil |
| `stats.active_devices` | aktive Geräte und Konten 1/7/30 Tage, gesamt (`all`) und je Plattform |
| `stats.optin_retention` | Opt-in: Wiederkehr nach 1 und 4 Wochen je Startwoche |
| `stats.feature_usage` | Opt-in: Nutzung je Tag, Art und Bereich (letzte 90 Tage) |
| `stats.events_daily` | Opt-in: Ereignisse je Tag und Art, dauerhaft |
| `stats.sync_failures` | Opt-in: Abrufe je Tag nach Ergebnis, `failed_pct` ohne offline/abgebrochen |
| `stats.errors_7d` | Opt-in: Fehlercodes der letzten 7 Tage |

```sql
select * from stats.active_devices where platform = 'all' limit 30;   -- aktive Geräte/Konten
select * from stats.running_apps_daily limit 14;                       -- laufende Mac-Apps
select * from stats.versions_7d;                                       -- welche Versionen laufen
select feature, sum(installs) from stats.feature_usage
 where kind = 'view' and day > current_date - 7 group by 1 order by 2 desc;  -- meistgenutzte Bereiche
select * from stats.sync_failures limit 14;                            -- Fehlerquote beim Abruf
```

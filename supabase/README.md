# Supabase (Konto und Abgleich)

Server-Teil für Konto und Abgleich zwischen Geräten. Vertrag: `docs/sync.md`.

- `migrations/`: Tabellen (`profiles`, `devices`, `records`, `ai_usage`, `sync_settings`), RLS, RPCs `sync_hello`/`sync_push`/`sync_pull`/`sync_forget_device`, Realtime-Richtlinie, Bucket `sheets`, Aufräumen per pg_cron (täglich 03:23 UTC), Hilfsfunktionen für KI und RevenueCat (nur `service_role`).
- `functions/`: Edge Functions `account-delete`, `ai`, `revenuecat` (gemeinsame Helfer in `_shared/`).
- `templates/sign-in-code.html`: E-Mail mit dem 6-stelligen Anmeldecode.
- `tests/`: pgTAP (`*_test.sql`) und `integration.mjs` (gegen das laufende lokale Supabase).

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
supabase functions serve --env-file ~/.ordo-functions.env
node --env-file=$HOME/.ordo-functions.env supabase/tests/integration.mjs   # zweites Terminal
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

Edge Functions antworten mit JSON `{ "error": "not_signed_in" | "needs_plan" | "quota" | "upstream" | "bad_request" }` (HTTP 401/402/429/502/400).

## Echtes Projekt

```bash
supabase login                                  # oder SUPABASE_ACCESS_TOKEN setzen
supabase link --project-ref <projekt-id>
supabase db push                                # Migrationen
supabase functions deploy                       # alle drei Funktionen (verify_jwt aus config.jsonc)
supabase secrets set ANTHROPIC_API_KEY=… REVENUECAT_WEBHOOK_SECRET=…
```

Im Dashboard (oder nach Prüfen per `supabase config push`): Auth → URL-Konfiguration (`http://127.0.0.1:38917`, `capacitor://localhost`), E-Mail-Vorlage „Magic Link“ und „Confirm signup“ mit `{{ .Token }}` (Inhalt aus `templates/sign-in-code.html`), eigener SMTP-Versand (z. B. Resend). RevenueCat-Webhook: `https://<projekt-id>.supabase.co/functions/v1/revenuecat`, Authorization-Wert `Bearer <REVENUECAT_WEBHOOK_SECRET>`.

## Secrets

| Name | wofür |
|---|---|
| `ANTHROPIC_API_KEY` | Funktion `ai`; fehlt er, liefert `ai` die feste Testantwort |
| `REVENUECAT_WEBHOOK_SECRET` | Funktion `revenuecat`; fehlt es, antwortet sie 500 `not_configured` |
| `AI_MOCK` | nur lokal/Tests: `1` = nie Anthropic aufrufen |

`SUPABASE_URL` und `SUPABASE_SERVICE_ROLE_KEY` (bzw. `SUPABASE_SECRET_KEYS`) setzt Supabase in den Funktionen selbst. Keine `.env`-Dateien ins Repo (`supabase/.gitignore`).

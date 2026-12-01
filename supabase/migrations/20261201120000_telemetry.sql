-- Nutzungsstatistik (Vertrag: docs/telemetry.md, Abschnitt „Server“).
-- Rohdaten im Schema telemetry, Auswertungen als Ansichten im Schema stats. Beide liegen nicht in den
-- API-Schemas (config.jsonc → api.schemas), anon/authenticated/service_role haben dort keine Rechte.
-- Geschrieben wird nur über public.telemetry_update_check / telemetry_ingest / telemetry_forget
-- (nur service_role, aufgerufen von den Edge Functions „latest“ und „events“) und die pg_cron-Jobs.
-- Gespeichert werden nie IP, User-Agent, andere Header oder freie Texte: nur feste Wörter und Zahlen.

create schema telemetry;
create schema stats;
revoke all on schema telemetry, stats from public, anon, authenticated, service_role;

-- Ohne Einwilligung: aktive Geräte und Konten je Tag (UTC), aus public.devices.last_seen.
-- platform bzw. app_version 'all' = über alle Plattformen bzw. Versionen (Konten lassen sich nicht
-- über Plattformen addieren, ein Konto mit Mac und iPad zählt dort einmal).
create table telemetry.usage_daily (
  day          date not null,
  platform     text not null,
  app_version  text not null,
  devices_1d   integer not null default 0,
  devices_7d   integer not null default 0,
  devices_30d  integer not null default 0,
  accounts_1d  integer not null default 0,
  accounts_7d  integer not null default 0,
  accounts_30d integer not null default 0,
  primary key (day, platform, app_version)
);

-- Ohne Einwilligung: Update-Abfragen je Stunde (UTC) × Plattform × Kanal × Version. Keine Kennung.
create table telemetry.update_checks (
  hour        timestamptz not null,
  platform    text not null,
  channel     text not null,
  app_version text not null,
  count       bigint not null default 0,
  primary key (hour, platform, channel, app_version)
);

-- Mit Einwilligung: zufällige Statistik-Kennung der App (UUID v4, getrennt von Konto und Geräte-Id).
-- first_day/last_day = UTC-Tag des ersten/letzten Ereignisses. Gelöscht über telemetry_forget.
create table telemetry.installs (
  install_id  uuid primary key,
  first_day   date not null,
  last_day    date not null,
  platform    text not null check (platform in ('mac', 'ipad')),
  app_version text not null default '',
  os          text not null default '',
  uni         text not null default ''
);

-- Mit Einwilligung: geprüfte Ereignisse, 90 Tage (private.telemetry_rollup). day = UTC-Tag von „at“.
create table telemetry.events (
  id          bigint generated always as identity primary key,
  install_id  uuid not null references telemetry.installs (install_id) on delete cascade,
  day         date not null,
  at          timestamptz not null,
  kind        text not null,
  props       jsonb not null default '{}'::jsonb,
  platform    text not null,
  app_version text not null default ''
);
create index events_install_day on telemetry.events (install_id, day);
create index events_day on telemetry.events (day);

-- Tagessummen der Ereignisse (ohne Kennung), bleiben dauerhaft.
create table telemetry.daily (
  day         date not null,
  kind        text not null,
  platform    text not null,
  app_version text not null,
  events      integer not null,
  installs    integer not null,
  primary key (day, kind, platform, app_version)
);

-- RLS ohne Policies: selbst bei versehentlich vergebenen Rechten sieht niemand etwas.
alter table telemetry.usage_daily   enable row level security;
alter table telemetry.update_checks enable row level security;
alter table telemetry.installs      enable row level security;
alter table telemetry.events        enable row level security;
alter table telemetry.daily         enable row level security;
revoke all on all tables in schema telemetry from public, anon, authenticated, service_role;
revoke all on all sequences in schema telemetry from public, anon, authenticated, service_role;

-- ---------------------------------------------------------------------------------------------
-- Prüfregeln (dieselben wie in functions/events/index.ts, KINDS; beide zusammen ändern).
-- ---------------------------------------------------------------------------------------------

-- Erlaubte Eigenschaften einer Ereignisart. Rückgabe null = unbekannte Art (Ereignis verwerfen),
-- sonst nur die erlaubten Eigenschaften mit gültigem Wert (Rest fällt weg).
-- Regeln: Liste = feste Wörter, 'word' = ^[a-z0-9_.:-]{1,40}$, 'number' = 0…10 000 000, 'boolean'.
create function telemetry.clean_props(p_kind text, p_props jsonb)
returns jsonb
language plpgsql
stable
set search_path = ''
as $$
declare
  v_spec constant jsonb := '{
    "ping":    {},
    "view":    {"name": ["today", "calendar", "new", "courses", "course", "mail", "study", "progress",
                         "places", "mensa", "search", "settings"]},
    "sync":    {"result": ["ok", "error", "offline", "login", "cancelled", "ilias_down"],
                "code": "word", "seconds": "number",
                "trigger": ["auto", "manual", "start", "background"], "files": "number"},
    "study":   {"action": ["review", "sheet_open", "sheet_create", "analyze", "glossary", "export"]},
    "account": {"action": ["sign_in", "sign_out", "delete"], "method": ["email", "apple"]},
    "error":   {"area": "word", "code": "word"}
  }'::jsonb;
  v_rules jsonb := v_spec -> p_kind;
  v_out   jsonb := '{}'::jsonb;
  v_key   text;
  v_val   jsonb;
  v_rule  jsonb;
begin
  if p_kind is null or v_rules is null then
    return null;
  end if;
  if jsonb_typeof(p_props) is distinct from 'object' then
    return v_out;
  end if;
  for v_key, v_val in select e.key, e.value from jsonb_each(p_props) e loop
    v_rule := v_rules -> v_key;
    continue when v_rule is null;
    if jsonb_typeof(v_rule) = 'array' then
      continue when jsonb_typeof(v_val) <> 'string' or not (v_rule @> jsonb_build_array(v_val));
    elsif v_rule = '"word"'::jsonb then
      continue when jsonb_typeof(v_val) <> 'string' or (v_val #>> '{}') !~ '^[a-z0-9_.:-]{1,40}$';
    elsif v_rule = '"number"'::jsonb then
      continue when jsonb_typeof(v_val) <> 'number' or v_val::numeric < 0 or v_val::numeric > 10000000;
    elsif v_rule = '"boolean"'::jsonb then
      continue when jsonb_typeof(v_val) <> 'boolean';
    else
      continue;
    end if;
    v_out := v_out || jsonb_build_object(v_key, v_val);
  end loop;
  return v_out;
end;
$$;

-- Zeitpunkt im ISO-Format mit Zeitzone (wie Date.toISOString), sonst null.
create function telemetry.parse_at(p_at text)
returns timestamptz
language plpgsql
stable
set search_path = ''
as $$
begin
  if p_at is null or p_at !~ '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$' then
    return null;
  end if;
  return p_at::timestamptz;
exception when others then
  return null;
end;
$$;

-- Freien Text auf erlaubte Zeichen und Länge kürzen (Version, Kanal der Update-Abfrage).
create function telemetry.word_or(p_value text, p_fallback text)
returns text
language sql
immutable
set search_path = ''
as $$
  select coalesce(nullif(left(regexp_replace(lower(coalesce(p_value, '')), '[^a-z0-9_.:-]', '', 'g'), 40), ''), p_fallback);
$$;

revoke execute on all functions in schema telemetry from public, anon, authenticated, service_role;

-- ---------------------------------------------------------------------------------------------
-- RPCs für die Edge Functions (nur service_role).
-- ---------------------------------------------------------------------------------------------

-- Update-Abfrage zählen (Funktion „latest“): count + 1 für (Stunde, Plattform, Kanal, Version).
-- Schutz gegen erfundene Werte: höchstens 200 verschiedene Zeilen je Stunde, danach zählt die
-- Abfrage unter Kanal/Version 'other'.
create function public.telemetry_update_check(p_platform text, p_channel text, p_version text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_hour     timestamptz := date_trunc('hour', now(), 'UTC');
  v_platform text := case when p_platform in ('mac', 'ipad', 'iphone', 'web') then p_platform else 'other' end;
  v_channel  text := telemetry.word_or(p_channel, 'unknown');
  v_version  text := telemetry.word_or(p_version, 'unknown');
begin
  update telemetry.update_checks u
  set count = u.count + 1
  where u.hour = v_hour and u.platform = v_platform and u.channel = v_channel and u.app_version = v_version;
  if found then
    return;
  end if;

  if (select count(*) from telemetry.update_checks u where u.hour = v_hour) >= 200 then
    v_channel := 'other';
    v_version := 'other';
  end if;
  insert into telemetry.update_checks as u (hour, platform, channel, app_version, count)
  values (v_hour, v_platform, v_channel, v_version, 1)
  on conflict (hour, platform, channel, app_version) do update set count = u.count + 1;
end;
$$;

-- Ereignisse speichern (Funktion „events“, POST). Prüft alles noch einmal selbst:
--   Kennung UUID v4, Plattform mac|ipad, höchstens 100 Ereignisse, Art/Eigenschaften nach
--   telemetry.clean_props, at höchstens 7 Tage alt und höchstens 10 min in der Zukunft.
-- Verworfenes zählt nicht. Tageslimit: 2000 Ereignisse je Kennung und (UTC-)Tag von „at“;
-- würde ein Aufruf es überschreiten, wird nichts gespeichert.
-- Rückgabe {result: 'ok', accepted} | {result: 'rate_limited'} | {result: 'invalid_install' |
-- 'invalid_platform' | 'invalid_events'}.
create function public.telemetry_ingest(p_install uuid, p_app jsonb, p_events jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_platform text := p_app ->> 'platform';
  v_version  text := coalesce(p_app ->> 'version', '');
  v_os       text := coalesce(p_app ->> 'os', '');
  v_uni      text := coalesce(p_app ->> 'uni', '');
  v_clean    jsonb;
  v_n        integer;
begin
  if p_install is null
     or p_install::text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' then
    return jsonb_build_object('result', 'invalid_install');
  end if;
  if v_platform is null or v_platform not in ('mac', 'ipad') then
    return jsonb_build_object('result', 'invalid_platform');
  end if;
  if jsonb_typeof(p_events) is distinct from 'array' or jsonb_array_length(p_events) > 100 then
    return jsonb_build_object('result', 'invalid_events');
  end if;
  -- App-Angaben: nur Wörter, sonst leer
  if v_version !~ '^[a-z0-9_.:-]{1,40}$' then v_version := ''; end if;
  if v_os !~ '^[a-z0-9_.:-]{1,40}$' then v_os := ''; end if;
  if v_uni !~ '^[a-z0-9_.:-]{1,40}$' then v_uni := ''; end if;

  select coalesce(jsonb_agg(jsonb_build_object('at', c.at, 'kind', c.kind, 'props', c.props)), '[]'::jsonb)
  into v_clean
  from (
    select telemetry.parse_at(e ->> 'at') as at,
           e ->> 'kind' as kind,
           telemetry.clean_props(e ->> 'kind', coalesce(e -> 'props', '{}'::jsonb)) as props
    from jsonb_array_elements(p_events) as e
    where jsonb_typeof(e) = 'object'
  ) c
  where c.props is not null
    and c.at is not null
    and c.at >= now() - interval '7 days'
    and c.at <= now() + interval '10 minutes';

  v_n := jsonb_array_length(v_clean);
  if v_n = 0 then
    return jsonb_build_object('result', 'ok', 'accepted', 0);
  end if;

  -- gleichzeitige Aufrufe derselben Kennung nacheinander (sonst ließe sich das Limit umgehen)
  perform pg_advisory_xact_lock(hashtextextended('telemetry:' || p_install::text, 0));

  if exists (
    select 1
    from (
      select ((c ->> 'at')::timestamptz at time zone 'utc')::date as day, count(*) as n
      from jsonb_array_elements(v_clean) c
      group by 1
    ) neu
    where neu.n + (select count(*) from telemetry.events e
                   where e.install_id = p_install and e.day = neu.day) > 2000
  ) then
    return jsonb_build_object('result', 'rate_limited');
  end if;

  insert into telemetry.installs as i (install_id, first_day, last_day, platform, app_version, os, uni)
  select p_install, min(d.day), max(d.day), v_platform, v_version, v_os, v_uni
  from (select ((c ->> 'at')::timestamptz at time zone 'utc')::date as day
        from jsonb_array_elements(v_clean) c) d
  on conflict (install_id) do update
    set first_day   = least(i.first_day, excluded.first_day),
        last_day    = greatest(i.last_day, excluded.last_day),
        platform    = excluded.platform,
        app_version = excluded.app_version,
        os          = excluded.os,
        uni         = excluded.uni;

  insert into telemetry.events (install_id, day, at, kind, props, platform, app_version)
  select p_install,
         ((c ->> 'at')::timestamptz at time zone 'utc')::date,
         (c ->> 'at')::timestamptz,
         c ->> 'kind',
         c -> 'props',
         v_platform,
         v_version
  from jsonb_array_elements(v_clean) c;

  return jsonb_build_object('result', 'ok', 'accepted', v_n);
end;
$$;

-- Kennung löschen (Funktion „events“, DELETE): Kennung und alle Ereignisse. Tagessummen bleiben
-- (sie enthalten keine Kennung). Rückgabe: Anzahl gelöschter Ereignisse (unbekannte Kennung → 0).
create function public.telemetry_forget(p_install uuid)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_events integer;
begin
  if p_install is null then
    return 0;
  end if;
  perform pg_advisory_xact_lock(hashtextextended('telemetry:' || p_install::text, 0));
  delete from telemetry.events e where e.install_id = p_install;
  get diagnostics v_events = row_count;
  delete from telemetry.installs i where i.install_id = p_install;
  return v_events;
end;
$$;

revoke execute on function public.telemetry_update_check(text, text, text),
                           public.telemetry_ingest(uuid, jsonb, jsonb),
                           public.telemetry_forget(uuid)
  from public, anon, authenticated;
grant execute on function public.telemetry_update_check(text, text, text),
                          public.telemetry_ingest(uuid, jsonb, jsonb),
                          public.telemetry_forget(uuid)
  to service_role;

-- ---------------------------------------------------------------------------------------------
-- Tägliche Jobs (pg_cron, UTC).
-- ---------------------------------------------------------------------------------------------

-- Aktive Geräte/Konten für p_day (Standard: gestern), als Momentaufnahme von devices.last_seen:
-- devices_Nd = Geräte mit last_seen ab Beginn von p_day − (N − 1) Tagen, accounts_Nd = verschiedene
-- Konten darunter. Läuft kurz nach Mitternacht; Geräte, die nur in diesen Minuten aktiv waren, zählen mit.
-- Idempotent: schreibt die Zeilen des Tages neu. Rückgabe: Anzahl Zeilen.
create function private.telemetry_usage_daily(p_day date default ((now() at time zone 'utc')::date - 1))
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_from1  timestamptz := p_day::timestamp at time zone 'utc';
  v_from7  timestamptz := (p_day - 6)::timestamp at time zone 'utc';
  v_from30 timestamptz := (p_day - 29)::timestamp at time zone 'utc';
  v_rows   integer;
begin
  delete from telemetry.usage_daily u where u.day = p_day;

  insert into telemetry.usage_daily (day, platform, app_version, devices_1d, devices_7d, devices_30d,
                                     accounts_1d, accounts_7d, accounts_30d)
  select p_day,
         case when grouping(d.platform) = 1 then 'all' else d.platform end,
         case when grouping(d.app_version) = 1 then 'all' else d.app_version end,
         count(*) filter (where d.last_seen >= v_from1),
         count(*) filter (where d.last_seen >= v_from7),
         count(*),
         count(distinct d.user_id) filter (where d.last_seen >= v_from1),
         count(distinct d.user_id) filter (where d.last_seen >= v_from7),
         count(distinct d.user_id)
  from public.devices d
  where d.last_seen >= v_from30
  group by grouping sets ((d.platform, d.app_version), (d.platform), ());
  get diagnostics v_rows = row_count;
  return v_rows;
end;
$$;

-- Ereignisse zu Tagessummen zusammenfassen (alle abgeschlossenen UTC-Tage, die noch Rohdaten haben),
-- danach Ereignisse älter als p_keep_days Tage löschen. Späte Ereignisse (bis 7 Tage) erhöhen die
-- Summe, gelöschte Kennungen senken sie nie (greatest). Idempotent.
-- Rückgabe {summarized: Zeilen in daily geschrieben, deleted: Ereignisse gelöscht}.
create function private.telemetry_rollup(p_keep_days integer default 90)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_today      date := (now() at time zone 'utc')::date;
  v_summarized integer;
  v_deleted    integer;
  v_expired    integer;
begin
  insert into telemetry.daily as t (day, kind, platform, app_version, events, installs)
  select e.day, e.kind, e.platform, e.app_version, count(*), count(distinct e.install_id)
  from telemetry.events e
  where e.day < v_today
  group by e.day, e.kind, e.platform, e.app_version
  on conflict (day, kind, platform, app_version) do update
    set events   = greatest(t.events, excluded.events),
        installs = greatest(t.installs, excluded.installs);
  get diagnostics v_summarized = row_count;

  delete from telemetry.events e where e.day < v_today - greatest(p_keep_days, 1);
  get diagnostics v_deleted = row_count;

  -- Kennungen, die 180 Tage nichts geschickt haben, verfallen (Datensparsamkeit). Die Wiederkehr nach
  -- 1 und 4 Wochen braucht nur die letzten Monate; Tagessummen bleiben ohne Kennung erhalten.
  delete from telemetry.installs i where i.last_day < v_today - 180;
  get diagnostics v_expired = row_count;
  return jsonb_build_object('summarized', v_summarized, 'deleted', v_deleted, 'expired', v_expired);
end;
$$;

revoke execute on function private.telemetry_usage_daily(date), private.telemetry_rollup(integer)
  from public, anon, authenticated, service_role;

select cron.schedule('ordo-telemetry-usage', '5 0 * * *', 'select private.telemetry_usage_daily()');
select cron.schedule('ordo-telemetry-rollup', '15 0 * * *', 'select private.telemetry_rollup()');

-- ---------------------------------------------------------------------------------------------
-- Ansichten fürs Dashboard (SQL-Editor). Alle Tage/Stunden in UTC.
-- ---------------------------------------------------------------------------------------------

-- Laufende Apps je Stunde: jede laufende Mac-App fragt etwa stündlich nach Updates (dazu beim Start
-- und bei „Check for updates“), die Abfragen je Stunde schätzen also die Zahl laufender Apps.
create view stats.running_apps_hourly as
select u.hour, u.platform, u.channel, sum(u.count)::bigint as checks
from telemetry.update_checks u
group by u.hour, u.platform, u.channel
order by u.hour desc, u.platform, u.channel;

-- Laufende Apps je Tag: Spitze und Mittel der stündlichen Abfragen (heute: Mittel bis jetzt).
create view stats.running_apps_daily as
with per_hour as (
  select (u.hour at time zone 'utc')::date as day, u.hour, u.platform, sum(u.count) as checks
  from telemetry.update_checks u
  group by u.hour, u.platform
)
select h.day,
       h.platform,
       max(h.checks)::bigint as peak_per_hour,
       round(sum(h.checks) / case when h.day = (now() at time zone 'utc')::date
                                  then extract(hour from now() at time zone 'utc') + 1
                                  else 24 end, 1) as avg_per_hour,
       sum(h.checks)::bigint as checks
from per_hour h
group by h.day, h.platform
order by h.day desc, h.platform;

-- Versionen der letzten 7 Tage (nach Update-Abfragen; Anteil je Plattform).
create view stats.versions_7d as
select u.platform,
       u.channel,
       u.app_version,
       sum(u.count)::bigint as checks,
       round(100.0 * sum(u.count) / nullif(sum(sum(u.count)) over (partition by u.platform), 0), 1) as share_pct,
       min(u.hour) as first_hour,
       max(u.hour) as last_hour
from telemetry.update_checks u
where u.hour >= now() - interval '7 days'
group by u.platform, u.channel, u.app_version
order by u.platform, max(u.hour) desc, sum(u.count) desc;

-- Aktive Geräte und Konten (Ordo-Konto) 1/7/30 Tage, gesamt ('all') und je Plattform.
-- Je Version: telemetry.usage_daily direkt abfragen.
create view stats.active_devices as
select u.day, u.platform, u.devices_1d, u.devices_7d, u.devices_30d,
       u.accounts_1d, u.accounts_7d, u.accounts_30d
from telemetry.usage_daily u
where u.app_version = 'all'
order by u.day desc, (u.platform = 'all') desc, u.platform;

-- Opt-in: Wiederkehr je Startwoche (Woche des ersten Ereignisses). back_1w = Kennungen, die
-- mindestens 7 Tage nach ihrem ersten Tag noch einmal kamen (back_4w: 28 Tage); due_* = Kennungen,
-- deren erster Tag dafür lange genug her ist (Basis der Prozente).
create view stats.optin_retention as
with i as (
  select f.first_day, f.last_day, f.platform, (now() at time zone 'utc')::date as today
  from telemetry.installs f
)
select date_trunc('week', i.first_day)::date as start_week,
       i.platform,
       count(*)::int as installs,
       count(*) filter (where i.first_day <= i.today - 7)::int as due_1w,
       count(*) filter (where i.first_day <= i.today - 7 and i.last_day >= i.first_day + 7)::int as back_1w,
       round(100.0 * count(*) filter (where i.first_day <= i.today - 7 and i.last_day >= i.first_day + 7)
             / nullif(count(*) filter (where i.first_day <= i.today - 7), 0), 1) as back_1w_pct,
       count(*) filter (where i.first_day <= i.today - 28)::int as due_4w,
       count(*) filter (where i.first_day <= i.today - 28 and i.last_day >= i.first_day + 28)::int as back_4w,
       round(100.0 * count(*) filter (where i.first_day <= i.today - 28 and i.last_day >= i.first_day + 28)
             / nullif(count(*) filter (where i.first_day <= i.today - 28), 0), 1) as back_4w_pct
from i
group by 1, 2
order by 1 desc, 2;

-- Opt-in: Funktionsnutzung je Tag und Art aus den Rohdaten (letzte 90 Tage). feature = Bereich (view),
-- Aktion (study, account), Auslöser (sync) bzw. Bereich des Fehlers (error).
create view stats.feature_usage as
select e.day,
       e.kind,
       coalesce(case e.kind
                  when 'view' then e.props ->> 'name'
                  when 'study' then e.props ->> 'action'
                  when 'account' then e.props ->> 'action'
                  when 'sync' then e.props ->> 'trigger'
                  when 'error' then e.props ->> 'area'
                end, '') as feature,
       count(*)::int as events,
       count(distinct e.install_id)::int as installs
from telemetry.events e
group by 1, 2, 3
order by 1 desc, 4 desc;

-- Opt-in: Ereignisse je Tag und Art, dauerhaft (Tagessummen, dazu noch nicht zusammengefasste Tage
-- aus den Rohdaten).
create view stats.events_daily as
select d.day, d.kind, d.platform, d.app_version, d.events, d.installs
from telemetry.daily d
union all
select e.day, e.kind, e.platform, e.app_version, count(*)::int, count(distinct e.install_id)::int
from telemetry.events e
where not exists (select 1 from telemetry.daily d where d.day = e.day)
group by e.day, e.kind, e.platform, e.app_version
order by 1 desc, 2, 3, 4;

-- Opt-in: Abrufe von ILIAS je Tag. failed_pct = (error + login + ilias_down) unter den Abrufen,
-- die ILIAS erreichen wollten (ohne offline und abgebrochen).
create view stats.sync_failures as
select e.day,
       e.platform,
       count(*)::int as syncs,
       count(*) filter (where e.props ->> 'result' = 'ok')::int as ok,
       count(*) filter (where e.props ->> 'result' = 'error')::int as error,
       count(*) filter (where e.props ->> 'result' = 'login')::int as login,
       count(*) filter (where e.props ->> 'result' = 'ilias_down')::int as ilias_down,
       count(*) filter (where e.props ->> 'result' = 'offline')::int as offline,
       count(*) filter (where e.props ->> 'result' = 'cancelled')::int as cancelled,
       round(100.0 * count(*) filter (where e.props ->> 'result' in ('error', 'login', 'ilias_down'))
             / nullif(count(*) filter (where e.props ->> 'result' in ('ok', 'error', 'login', 'ilias_down')), 0), 1)
         as failed_pct
from telemetry.events e
where e.kind = 'sync'
group by e.day, e.platform
order by e.day desc, e.platform;

-- Opt-in: Fehler der letzten 7 Tage (error-Ereignisse und nicht erfolgreiche Abrufe) nach Code.
create view stats.errors_7d as
select e.kind,
       coalesce(e.props ->> 'area', e.props ->> 'result', '') as area,
       coalesce(e.props ->> 'code', '') as code,
       count(*)::int as events,
       count(distinct e.install_id)::int as installs,
       max(e.day) as last_day
from telemetry.events e
where e.day >= (now() at time zone 'utc')::date - 6
  and (e.kind = 'error' or (e.kind = 'sync' and e.props ->> 'result' not in ('ok', 'cancelled')))
group by 1, 2, 3
order by 4 desc;

revoke all on all tables in schema stats from public, anon, authenticated, service_role;

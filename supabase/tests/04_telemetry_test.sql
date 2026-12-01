-- Nutzungsstatistik (docs/telemetry.md): Rechte auf telemetry/stats, Zähler der Update-Abfragen,
-- Ereignisse speichern (Prüfregeln, Tageslimit), Kennung löschen, tägliche Jobs, Ansichten.
begin;
create extension if not exists pgtap with schema extensions;
select plan(55);

create function pg_temp.login(p uuid) returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims', json_build_object('sub', p, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
end $$;
-- Ereignis wie von der Funktion „events“ (at als ISO-Zeit in UTC)
create function pg_temp.ev(p_kind text, p_at timestamptz, p_props jsonb default '{}') returns jsonb language sql stable as $$
  select jsonb_build_object('kind', p_kind, 'at', to_char(p_at at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'), 'props', p_props);
$$;
create function pg_temp.today() returns date language sql stable as $$ select (now() at time zone 'utc')::date $$;

-- sauberer Ausgangszustand (alles wird am Ende zurückgerollt)
delete from telemetry.events;
delete from telemetry.installs;
delete from telemetry.daily;
delete from telemetry.update_checks;
delete from telemetry.usage_daily;
delete from public.devices;

insert into auth.users (id, email) values
  ('dddddddd-0000-4000-8000-000000000001', 'ta@test.local'),
  ('dddddddd-0000-4000-8000-000000000002', 'tb@test.local'),
  ('dddddddd-0000-4000-8000-000000000003', 'tc@test.local');

-- --- Rechte ----------------------------------------------------------------------------------
select ok(not has_schema_privilege('anon', 'telemetry', 'usage') and not has_schema_privilege('authenticated', 'telemetry', 'usage'),
          'anon/authenticated have no access to schema telemetry');
select ok(not has_schema_privilege('anon', 'stats', 'usage') and not has_schema_privilege('authenticated', 'stats', 'usage'),
          'anon/authenticated have no access to schema stats');
select ok(not has_schema_privilege('service_role', 'telemetry', 'usage') and not has_schema_privilege('service_role', 'stats', 'usage'),
          'service_role reaches telemetry only through the functions');
select is((select count(*)::int from pg_class c join pg_namespace n on n.oid = c.relnamespace
           where n.nspname = 'telemetry' and c.relkind = 'r' and c.relrowsecurity), 5, 'RLS enabled on all telemetry tables');
select ok(not has_function_privilege('anon', 'private.telemetry_rollup(integer)', 'execute')
          and not has_function_privilege('authenticated', 'private.telemetry_usage_daily(date)', 'execute')
          and not has_function_privilege('service_role', 'private.telemetry_rollup(integer)', 'execute'),
          'nobody but postgres runs the daily jobs');

set local role anon;
select throws_ok($$select * from telemetry.events$$, '42501', null, 'anon cannot read telemetry.events');
select throws_ok($$select public.telemetry_update_check('mac', 'latest', 'x')$$, '42501', null, 'anon cannot call telemetry_update_check');
reset role;
select pg_temp.login('dddddddd-0000-4000-8000-000000000001');
select throws_ok($$select * from telemetry.installs$$, '42501', null, 'authenticated cannot read telemetry.installs');
select throws_ok($$select * from stats.active_devices$$, '42501', null, 'authenticated cannot read stats views');
select throws_ok($$select public.telemetry_ingest('11111111-1111-4111-8111-111111111111', '{"platform":"mac"}', '[]')$$,
                 '42501', null, 'authenticated cannot call telemetry_ingest');
select throws_ok($$select public.telemetry_forget('11111111-1111-4111-8111-111111111111')$$, '42501', null,
                 'authenticated cannot call telemetry_forget');
reset role;

-- --- Zähler der Update-Abfragen -------------------------------------------------------------
set local role service_role;
select public.telemetry_update_check('mac', 'latest', 'abc123');
select public.telemetry_update_check('mac', 'latest', 'abc123');
select public.telemetry_update_check('mac', 'Latest!!', 'AbC-1.0<script>');
select public.telemetry_update_check('mac', 'latest', repeat('a', 100));
select public.telemetry_update_check('windows', null, '');
reset role;
select is((select count from telemetry.update_checks
           where hour = date_trunc('hour', now(), 'UTC') and platform = 'mac' and channel = 'latest' and app_version = 'abc123'),
          2::bigint, 'same hour/platform/channel/version counts up');
select is((select count from telemetry.update_checks where channel = 'latest' and app_version = 'abc-1.0script'), 1::bigint,
          'channel and version cut to allowed characters');
select is((select max(length(app_version)) from telemetry.update_checks), 40, 'version cut to 40 characters');
select is((select count from telemetry.update_checks where platform = 'other' and channel = 'unknown' and app_version = 'unknown'),
          1::bigint, 'unknown platform → other, empty channel/version → unknown');
insert into telemetry.update_checks (hour, platform, channel, app_version, count)
select date_trunc('hour', now(), 'UTC'), 'mac', 'latest', 'fake-' || g, 1 from generate_series(1, 200) g;
set local role service_role;
select public.telemetry_update_check('mac', 'latest', 'yet-another');
reset role;
select ok(not exists (select 1 from telemetry.update_checks where app_version = 'yet-another')
          and (select count from telemetry.update_checks where channel = 'other' and app_version = 'other') = 1,
          'more than 200 rows per hour → counted as other');

-- --- Ereignisse speichern -------------------------------------------------------------------
set local role service_role;
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-000000000001',
            '{"platform": "mac", "version": "v1", "os": "macos-27.2", "uni": "uni-koeln"}',
            jsonb_build_array(
              pg_temp.ev('ping', now()),
              pg_temp.ev('view', now(), '{"name": "mail", "path": "/Users/x/Uni"}'),
              pg_temp.ev('sync', now(), '{"result": "ok", "seconds": 12.5, "files": 3, "trigger": "manual", "code": "Bad Word", "extra": 1}'),
              pg_temp.ev('view', now(), '{"name": "BWL Klausur"}'),
              pg_temp.ev('error', now(), '{"area": "sync", "code": "e_timeout", "seconds": -1}'),
              pg_temp.ev('search', now(), '{"q": "klausur"}'),
              pg_temp.ev('ping', now() - interval '8 days'),
              pg_temp.ev('ping', now() + interval '1 hour'),
              jsonb_build_object('kind', 'ping', 'at', 'yesterday'),
              '"nonsense"'::jsonb)),
          '{"result": "ok", "accepted": 5}'::jsonb, 'unknown kinds, bad times and non-objects are dropped');
reset role;
select results_eq(
  $$select kind, props from telemetry.events where install_id = 'aaaa0000-0000-4000-8000-000000000001' order by id$$,
  $$values ('ping', '{}'::jsonb),
           ('view', '{"name": "mail"}'::jsonb),
           ('sync', '{"result": "ok", "seconds": 12.5, "files": 3, "trigger": "manual"}'::jsonb),
           ('view', '{}'::jsonb),
           ('error', '{"area": "sync", "code": "e_timeout"}'::jsonb)$$,
  'only allowed properties with valid values are stored');
select results_eq(
  $$select first_day, last_day, platform, app_version, os, uni from telemetry.installs
    where install_id = 'aaaa0000-0000-4000-8000-000000000001'$$,
  $$values (pg_temp.today(), pg_temp.today(), 'mac'::text, 'v1'::text, 'macos-27.2'::text, 'uni-koeln'::text)$$,
  'install created with app info');
set local role service_role;
select public.telemetry_ingest('aaaa0000-0000-4000-8000-000000000001', '{"platform": "mac", "version": "v1"}',
                               jsonb_build_array(pg_temp.ev('ping', now() - interval '1 day')));
select public.telemetry_ingest('aaaa0000-0000-4000-8000-000000000002',
                               '{"platform": "ipad", "version": "V1 Beta", "os": "/Users/x", "uni": "Uni Köln"}',
                               jsonb_build_array(pg_temp.ev('ping', now())));
reset role;
select is((select first_day from telemetry.installs where install_id = 'aaaa0000-0000-4000-8000-000000000001'),
          pg_temp.today() - 1, 'late event moves first_day back');
select results_eq($$select app_version, os, uni from telemetry.installs where install_id = 'aaaa0000-0000-4000-8000-000000000002'$$,
                  $$values (''::text, ''::text, ''::text)$$, 'app info that is not a word is dropped');
set local role service_role;
select is(public.telemetry_ingest('11111111-1111-1111-8111-111111111111', '{"platform": "mac"}', jsonb_build_array(pg_temp.ev('ping', now())))
          ->> 'result', 'invalid_install', 'install id must be UUID v4');
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-000000000003', '{"platform": "android"}', jsonb_build_array(pg_temp.ev('ping', now())))
          ->> 'result', 'invalid_platform', 'platform must be mac or ipad');
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-000000000003', '{"platform": "mac"}',
                                  (select jsonb_agg(pg_temp.ev('ping', now())) from generate_series(1, 101)))
          ->> 'result', 'invalid_events', 'more than 100 events per call refused');
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-000000000003', '{"platform": "mac"}',
                                  jsonb_build_array(pg_temp.ev('search', now()))),
          '{"result": "ok", "accepted": 0}'::jsonb, 'nothing valid → accepted 0');
reset role;
select ok(not exists (select 1 from telemetry.installs where install_id = 'aaaa0000-0000-4000-8000-000000000003'),
          'no install without accepted events');

-- --- Tageslimit (2000 je Kennung und Tag) ------------------------------------------------------
insert into telemetry.installs (install_id, first_day, last_day, platform)
values ('aaaa0000-0000-4000-8000-0000000000cc', pg_temp.today(), pg_temp.today(), 'mac');
insert into telemetry.events (install_id, day, at, kind, platform)
select 'aaaa0000-0000-4000-8000-0000000000cc', pg_temp.today(), now(), 'ping', 'mac' from generate_series(1, 1999);
set local role service_role;
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-0000000000cc', '{"platform": "mac"}',
                                  jsonb_build_array(pg_temp.ev('ping', now()), pg_temp.ev('ping', now()))),
          '{"result": "rate_limited"}'::jsonb, 'call that would pass 2000 a day → rate_limited');
reset role;
select is((select count(*)::int from telemetry.events where install_id = 'aaaa0000-0000-4000-8000-0000000000cc'), 1999,
          'rate-limited call stores nothing');
set local role service_role;
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-0000000000cc', '{"platform": "mac"}', jsonb_build_array(pg_temp.ev('ping', now()))),
          '{"result": "ok", "accepted": 1}'::jsonb, 'up to 2000 a day accepted');
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-0000000000cc', '{"platform": "mac"}', jsonb_build_array(pg_temp.ev('ping', now())))
          ->> 'result', 'rate_limited', 'event 2001 → rate_limited');
select is(public.telemetry_ingest('aaaa0000-0000-4000-8000-0000000000cc', '{"platform": "mac"}',
                                  jsonb_build_array(pg_temp.ev('ping', now() - interval '1 day')))
          ->> 'result', 'ok', 'limit counts per day');
reset role;

-- --- Kennung löschen ------------------------------------------------------------------------
select private.telemetry_rollup();
select is((select events from telemetry.daily where day = pg_temp.today() - 1 and kind = 'ping' and app_version = 'v1'), 1,
          'yesterday summarized before deletion');
set local role service_role;
select is(public.telemetry_forget('aaaa0000-0000-4000-8000-000000000001'), 6, 'forget returns number of deleted events');
select is(public.telemetry_forget('aaaa0000-0000-4000-8000-0000000000ff'), 0, 'unknown id → 0');
reset role;
select ok(not exists (select 1 from telemetry.installs where install_id = 'aaaa0000-0000-4000-8000-000000000001')
          and not exists (select 1 from telemetry.events where install_id = 'aaaa0000-0000-4000-8000-000000000001'),
          'install and its events are gone');
select private.telemetry_rollup();
select is((select events from telemetry.daily where day = pg_temp.today() - 1 and kind = 'ping' and app_version = 'v1'), 1,
          'daily sums stay after forget and a new rollup');

-- --- usage_daily aus public.devices ----------------------------------------------------------
insert into public.devices (user_id, id, name, platform, app_version, last_seen) values
  ('dddddddd-0000-4000-8000-000000000001', 'tdev00000001', 'Mac', 'mac', 'v1', now()),
  ('dddddddd-0000-4000-8000-000000000001', 'tdev00000002', 'iPad', 'ipad', 'v1', now() - interval '3 days'),
  ('dddddddd-0000-4000-8000-000000000002', 'tdev00000003', 'Mac', 'mac', 'v2', now() - interval '20 days'),
  ('dddddddd-0000-4000-8000-000000000003', 'tdev00000004', 'Mac', 'mac', 'v2', now() - interval '40 days');
select is(private.telemetry_usage_daily(), 6, 'usage_daily writes 6 rows (versions, platforms, all)');
select results_eq(
  $$select platform, app_version, devices_1d, devices_7d, devices_30d, accounts_1d, accounts_7d, accounts_30d
    from telemetry.usage_daily where day = pg_temp.today() - 1 order by platform, app_version$$,
  $$values ('all'::text, 'all'::text, 1, 2, 3, 1, 1, 2),
           ('ipad', 'all', 0, 1, 1, 0, 1, 1),
           ('ipad', 'v1', 0, 1, 1, 0, 1, 1),
           ('mac', 'all', 1, 1, 2, 1, 1, 2),
           ('mac', 'v1', 1, 1, 1, 1, 1, 1),
           ('mac', 'v2', 0, 0, 1, 0, 0, 1)$$,
  'devices and accounts for 1/7/30 days');
select private.telemetry_usage_daily();
select is((select count(*)::int from telemetry.usage_daily), 6, 'running usage_daily again is idempotent');

-- --- Zusammenfassen und 90-Tage-Löschung ------------------------------------------------------
delete from telemetry.events;
delete from telemetry.daily;
insert into telemetry.installs (install_id, first_day, last_day, platform, app_version)
values ('aaaa0000-0000-4000-8000-0000000000dd', pg_temp.today() - 100, pg_temp.today(), 'mac', 'v3');
insert into telemetry.events (install_id, day, at, kind, props, platform, app_version) values
  ('aaaa0000-0000-4000-8000-0000000000dd', pg_temp.today() - 1, now() - interval '1 day', 'view', '{"name": "mail"}', 'mac', 'v3'),
  ('aaaa0000-0000-4000-8000-0000000000dd', pg_temp.today() - 1, now() - interval '1 day', 'view', '{"name": "today"}', 'mac', 'v3'),
  ('aaaa0000-0000-4000-8000-0000000000dd', pg_temp.today() - 1, now() - interval '1 day', 'ping', '{}', 'mac', 'v3'),
  ('aaaa0000-0000-4000-8000-0000000000dd', pg_temp.today(), now(), 'ping', '{}', 'mac', 'v3'),
  ('aaaa0000-0000-4000-8000-0000000000dd', pg_temp.today() - 100, now() - interval '100 days', 'ping', '{}', 'mac', 'v3');
insert into telemetry.installs (install_id, first_day, last_day, platform, app_version)
values ('aaaa0000-0000-4000-8000-0000000000ee', pg_temp.today() - 300, pg_temp.today() - 181, 'mac', 'v1');
select is(private.telemetry_rollup(), '{"summarized": 3, "deleted": 1, "expired": 1}'::jsonb, 'rollup summarizes past days, deletes > 90 days, expires ids idle > 180 days');
select ok(not exists (select 1 from telemetry.installs where install_id = 'aaaa0000-0000-4000-8000-0000000000ee')
          and exists (select 1 from telemetry.installs where install_id = 'aaaa0000-0000-4000-8000-0000000000dd'),
          'only the idle id expired');
select results_eq(
  $$select day, kind, events, installs from telemetry.daily order by day, kind$$,
  $$values (pg_temp.today() - 100, 'ping'::text, 1, 1), (pg_temp.today() - 1, 'ping', 1, 1), (pg_temp.today() - 1, 'view', 2, 1)$$,
  'daily sums per day and kind (today not yet)');
select is((select count(*)::int from telemetry.events), 4, 'events of the last 90 days kept');
select is(private.telemetry_rollup(), '{"summarized": 2, "deleted": 0, "expired": 0}'::jsonb, 'second rollup deletes nothing');
select results_eq(
  $$select day, kind, events, installs from telemetry.daily order by day, kind$$,
  $$values (pg_temp.today() - 100, 'ping'::text, 1, 1), (pg_temp.today() - 1, 'ping', 1, 1), (pg_temp.today() - 1, 'view', 2, 1)$$,
  'rollup is idempotent');

-- --- Ansichten ------------------------------------------------------------------------------
select lives_ok($$select * from stats.running_apps_hourly$$, 'stats.running_apps_hourly');
select lives_ok($$select * from stats.running_apps_daily$$, 'stats.running_apps_daily');
select lives_ok($$select * from stats.versions_7d$$, 'stats.versions_7d');
select is((select devices_7d from stats.active_devices where day = pg_temp.today() - 1 and platform = 'all'), 2,
          'stats.active_devices shows the totals');
insert into telemetry.installs (install_id, first_day, last_day, platform) values
  ('aaaa0000-0000-4000-8000-0000000000e1', pg_temp.today() - 35, pg_temp.today() - 1, 'mac'),
  ('aaaa0000-0000-4000-8000-0000000000e2', pg_temp.today() - 35, pg_temp.today() - 35, 'mac');
select results_eq(
  $$select installs, due_1w, back_1w, back_1w_pct, due_4w, back_4w, back_4w_pct from stats.optin_retention
    where start_week = date_trunc('week', pg_temp.today() - 35)::date and platform = 'mac'$$,
  $$values (2, 2, 1, 50.0, 2, 1, 50.0)$$,
  'stats.optin_retention: return after 1 and 4 weeks per start week');
select results_eq($$select feature, events from stats.feature_usage where day = pg_temp.today() - 1 and kind = 'view' order by feature$$,
                  $$values ('mail'::text, 1), ('today', 1)$$, 'stats.feature_usage per area');
select lives_ok($$select * from stats.events_daily$$, 'stats.events_daily');
select lives_ok($$select * from stats.sync_failures$$, 'stats.sync_failures');
select lives_ok($$select * from stats.errors_7d$$, 'stats.errors_7d');

select is((select count(*)::int from cron.job where jobname in ('ordo-telemetry-usage', 'ordo-telemetry-rollup')), 2,
          'daily jobs scheduled');

select * from finish();
rollback;

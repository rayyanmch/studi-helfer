-- Abgleich: Profil-Trigger, Rechte/RLS, sync_hello, sync_push (LWW, Grabsteine, Grenzen),
-- sync_pull (Seiten, Byte-Grenze, reset am Horizont), Aufräumen, Kontingent.
begin;
create extension if not exists pgtap with schema extensions;
select plan(66);

-- Hilfsfunktionen (nur in dieser Sitzung)
create function pg_temp.login(p uuid) returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims', json_build_object('sub', p, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
end $$;
create function pg_temp.hlc(p_offset_ms bigint, p_counter integer, p_dev text) returns text language sql stable as $$
  select lpad(((extract(epoch from now()) * 1000)::bigint + p_offset_ms)::text, 13, '0')
         || '-' || lpad(to_hex(p_counter), 4, '0') || '-' || p_dev;
$$;
create function pg_temp.rec(c text, k text, v jsonb, h text) returns jsonb language sql immutable as $$
  select jsonb_build_object('collection', c, 'key', k, 'value', v, 'hlc', h);
$$;

insert into auth.users (id, email) values
  ('aaaaaaaa-0000-4000-8000-000000000001', 'a@test.local'),
  ('aaaaaaaa-0000-4000-8000-000000000002', 'b@test.local'),
  ('aaaaaaaa-0000-4000-8000-000000000003', 'c@test.local');

-- Trigger und Rechte
select results_eq(
  $$select plan, plan_until from public.profiles where user_id = 'aaaaaaaa-0000-4000-8000-000000000001'$$,
  $$values ('free'::text, null::timestamptz)$$,
  'new auth user gets a free profile');
select is((select count(*)::int from pg_class
           where oid in ('public.profiles'::regclass, 'public.devices'::regclass, 'public.records'::regclass,
                         'public.ai_usage'::regclass, 'public.sync_settings'::regclass)
             and relrowsecurity), 5, 'RLS enabled on all tables');
select ok(not has_table_privilege('authenticated', 'public.records', 'insert')
          and not has_table_privilege('authenticated', 'public.records', 'update')
          and not has_table_privilege('authenticated', 'public.records', 'delete'),
          'authenticated cannot write records directly');
select ok(not has_table_privilege('anon', 'public.records', 'select')
          and not has_table_privilege('anon', 'public.profiles', 'select')
          and not has_table_privilege('anon', 'public.devices', 'select'),
          'anon cannot read tables');
select ok(not has_table_privilege('authenticated', 'public.profiles', 'update')
          and not has_table_privilege('authenticated', 'public.profiles', 'insert'),
          'authenticated cannot change profiles');
select ok(not has_table_privilege('authenticated', 'public.sync_settings', 'select'),
          'sync_settings hidden from users');
select ok(not has_function_privilege('anon', 'public.sync_push(text, jsonb)', 'execute')
          and not has_function_privilege('anon', 'public.sync_pull(bigint, integer, text)', 'execute')
          and not has_function_privilege('anon', 'public.sync_hello(text, text, text, text)', 'execute')
          and not has_function_privilege('anon', 'public.sync_forget_device(text)', 'execute'),
          'anon cannot call sync RPCs');
select ok(has_function_privilege('authenticated', 'public.sync_push(text, jsonb)', 'execute')
          and has_function_privilege('authenticated', 'public.sync_pull(bigint, integer, text)', 'execute'),
          'authenticated can call sync RPCs');
select ok(not has_function_privilege('authenticated', 'private.sync_cleanup(integer)', 'execute')
          and not has_function_privilege('authenticated', 'public.ai_begin(uuid, integer, bigint)', 'execute')
          and not has_function_privilege('authenticated', 'public.rc_apply(uuid, text, timestamptz, timestamptz)', 'execute'),
          'internal functions not callable by users');

-- Ohne Anmeldung
set local role anon;
select throws_ok($$select public.sync_pull()$$, '42501', null, 'anon gets permission denied on sync_pull');
reset role;
select set_config('request.jwt.claims', '{"role":"authenticated"}', true);
set local role authenticated;
select throws_ok($$select public.sync_pull()$$, 'OR005', 'not_signed_in', 'no sub claim → not_signed_in');
reset role;

-- sync_hello
select pg_temp.login('aaaaaaaa-0000-4000-8000-000000000001');
select is(public.sync_hello('deva00000001', 'Mac', 'mac', '1.0') ->> 'plan', 'free', 'hello returns plan free');
select throws_ok($$select public.sync_hello('deva00000001', 'X', 'android', '1')$$, 'OR004', 'invalid_platform', 'hello rejects unknown platform');
select throws_ok($$select public.sync_hello('DEV-1', 'X', 'mac', '1')$$, 'OR004', 'invalid_device', 'hello rejects bad device id');
select is(jsonb_array_length(public.sync_hello('deva00000001', 'MacBook', 'mac', '1.1') -> 'devices'), 1, 'hello upserts, one device');
select results_eq($$select name, app_version from public.devices$$, $$values ('MacBook'::text, '1.1'::text)$$, 'hello updates name and version');
select ok((public.sync_hello('deva00000001', 'MacBook', 'mac', '1.1') ->> 'server_time')::bigint > 1700000000000, 'server_time in ms');

-- sync_push: LWW
select is(public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k1', '1', pg_temp.hlc(0, 1, 'deva00000001')))),
          '{"applied":1,"ignored":0}'::jsonb, 'push new record applied');
create temp table seq1 as select seq from public.records where key = 'k1';
grant select on seq1 to authenticated;
select is(public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k1', '2', pg_temp.hlc(0, 0, 'deva00000001')))),
          '{"applied":0,"ignored":1}'::jsonb, 'older hlc ignored');
select is(public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k1', '3', pg_temp.hlc(0, 1, 'deva00000001')))),
          '{"applied":0,"ignored":1}'::jsonb, 'equal hlc ignored');
select is((select value from public.records where key = 'k1'), '1'::jsonb, 'value unchanged after ignored pushes');
select is(public.sync_push('devb00000002', jsonb_build_array(pg_temp.rec('done', 'k1', '4', pg_temp.hlc(5, 0, 'devb00000002')))),
          '{"applied":1,"ignored":0}'::jsonb, 'newer hlc wins');
select results_eq($$select value, device_id from public.records where key = 'k1'$$,
                  $$values ('4'::jsonb, 'devb00000002'::text)$$, 'newer value and device stored');
select ok((select seq from public.records where key = 'k1') > (select seq from seq1), 'update gets a new seq');

-- Grabsteine
select is(public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k1', null, pg_temp.hlc(6, 0, 'deva00000001')))),
          '{"applied":1,"ignored":0}'::jsonb, 'tombstone applied');
select ok((select value is null from public.records where key = 'k1'), 'tombstone stored as SQL null');
select is((select r -> 'value' from jsonb_array_elements(public.sync_pull(0) -> 'records') r where r ->> 'key' = 'k1'),
          'null'::jsonb, 'pull returns tombstone with value null');

-- Eigenes Echo auslassen (p_device): k1 kam zuletzt von deva…
select ok(not exists (select 1 from jsonb_array_elements(public.sync_pull(0, 1000, 'deva00000001') -> 'records') r where r ->> 'key' = 'k1'),
          'pull with own device skips rows last written by that device');
select ok(exists (select 1 from jsonb_array_elements(public.sync_pull(0, 1000, 'devb00000002') -> 'records') r where r ->> 'key' = 'k1'),
          'other device still gets the row');
select ok((public.sync_pull(0, 1000, 'deva00000001') ->> 'next')::bigint >= (select max(seq) from public.records),
          'cursor moves past own rows');

-- Doppelte Schlüssel in einem Paket
select is(public.sync_push('deva00000001', jsonb_build_array(
            pg_temp.rec('event', 'k2', '"a"', pg_temp.hlc(1, 0, 'deva00000001')),
            pg_temp.rec('event', 'k2', '"b"', pg_temp.hlc(2, 0, 'deva00000001')))),
          '{"applied":1,"ignored":1}'::jsonb, 'duplicate key in batch: one applied');
select is((select value from public.records where key = 'k2'), '"b"'::jsonb, 'duplicate key: highest hlc wins');

-- Ungültige Eingaben und Grenzen
select throws_ok($$select public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k3', '1', '123-0000-deva00000001')))$$,
                 'OR004', 'invalid_record', 'bad hlc format rejected');
select throws_ok($$select public.sync_push('deva00000001', jsonb_build_array(jsonb_build_object('collection', 'done', 'key', 'k3', 'hlc', pg_temp.hlc(0, 0, 'deva00000001'))))$$,
                 'OR004', 'invalid_record', 'missing value rejected');
select throws_ok($$select public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('Done!', 'k3', '1', pg_temp.hlc(0, 0, 'deva00000001'))))$$,
                 'OR004', 'invalid_record', 'bad collection rejected');
select throws_ok($$select public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', '', '1', pg_temp.hlc(0, 0, 'deva00000001'))))$$,
                 'OR004', 'invalid_record', 'empty key rejected');
select throws_ok($$select public.sync_push('deva00000001', '{"a":1}'::jsonb)$$, 'OR004', 'invalid_record', 'non-array rejected');
select throws_ok($$select public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k3', '1', pg_temp.hlc(660000, 0, 'deva00000001'))))$$,
                 'OR001', 'clock_skew', 'hlc 11 min ahead → clock_skew');
select is(public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('done', 'k3', '1', pg_temp.hlc(540000, 0, 'deva00000001')))) -> 'applied',
          '1'::jsonb, 'hlc 9 min ahead accepted');
select throws_ok($$select public.sync_push('deva00000001', jsonb_build_array(pg_temp.rec('analysis', 'big', jsonb_build_object('s', repeat('x', 270000)), pg_temp.hlc(0, 0, 'deva00000001'))))$$,
                 'OR002', 'too_large', 'value over 256 KB → too_large');
select throws_ok($$select public.sync_push('deva00000001', (select jsonb_agg(pg_temp.rec('done', 'n' || g, '1', pg_temp.hlc(0, 0, 'deva00000001'))) from generate_series(1, 501) g))$$,
                 'OR002', 'too_large', '501 records → too_large');
reset role;
select ok(exists(select 1 from realtime.messages
                 where topic = 'sync:aaaaaaaa-0000-4000-8000-000000000001' and event = 'changed'
                   and private and payload ->> 'device' = 'deva00000001'),
          'push sends realtime signal on sync:<uid>');

-- sync_pull: Seiten
select pg_temp.login('aaaaaaaa-0000-4000-8000-000000000002');
select is(public.sync_push('devc00000003', (select jsonb_agg(pg_temp.rec('seen', 'p' || g, to_jsonb(g), pg_temp.hlc(0, g, 'devc00000003'))) from generate_series(1, 5) g)),
          '{"applied":5,"ignored":0}'::jsonb, 'user B pushes 5 records');
create temp table pg1 as select public.sync_pull(0, 2) as r;
grant select on pg1 to authenticated;
select results_eq($$select jsonb_array_length(r -> 'records'), (r ->> 'more')::boolean, (r ->> 'reset')::boolean from pg1$$,
                  $$values (2, true, false)$$, 'page 1: 2 records, more');
select is((select (r ->> 'next')::bigint from pg1), (select (r -> 'records' -> 1 ->> 'seq')::bigint from pg1), 'page 1: next = last seq');
create temp table pg2 as select public.sync_pull((select (r ->> 'next')::bigint from pg1), 2) as r;
grant select on pg2 to authenticated;
select is((select array_agg(e ->> 'key' order by (e ->> 'seq')::bigint) from pg2, jsonb_array_elements(r -> 'records') e),
          array['p3', 'p4'], 'page 2 continues after cursor');
create temp table pg3 as select public.sync_pull((select (r ->> 'next')::bigint from pg2), 2) as r;
grant select on pg3 to authenticated;
select results_eq($$select jsonb_array_length(r -> 'records'), (r ->> 'more')::boolean from pg3$$,
                  $$values (1, false)$$, 'page 3: last record, no more');
select ok((select (r ->> 'next')::bigint from pg3) >= (select (r -> 'records' -> 0 ->> 'seq')::bigint from pg3), 'page 3: next ≥ last seq');
select is(jsonb_array_length(public.sync_pull((select (r ->> 'next')::bigint from pg3)) -> 'records'), 0, 'nothing after final cursor');

-- RLS-Trennung
select is((select count(*)::int from public.records), 5, 'user B sees only own records');
select ok(not exists(select 1 from jsonb_array_elements(public.sync_pull(0) -> 'records') e where e ->> 'key' like 'k%'),
          'user B pull has no records of user A');
select is((select count(*)::int from public.devices), 0, 'user B sees no devices of user A');
delete from public.devices where id = 'deva00000001';
select throws_ok($$insert into public.records (user_id, collection, key, value, hlc, device_id) values ('aaaaaaaa-0000-4000-8000-000000000002', 'done', 'x', '1', '0000000000000-0000-devc00000003', 'devc00000003')$$,
                 '42501', null, 'direct insert into records denied');
select throws_ok($$update public.records set value = '9'$$, '42501', null, 'direct update of records denied');
select throws_ok($$update public.profiles set plan = 'plus'$$, '42501', null, 'profile update denied');
reset role;
select is((select count(*)::int from public.devices where id = 'deva00000001'), 1, 'user B could not delete device of user A');

-- Gerät vergessen
select pg_temp.login('aaaaaaaa-0000-4000-8000-000000000001');
select public.sync_forget_device('deva00000001');
select is((select count(*)::int from public.devices), 0, 'forget_device removes own device');

-- Byte-Grenze einer Seite (~4 MB)
select pg_temp.login('aaaaaaaa-0000-4000-8000-000000000003');
select is(public.sync_push('devd00000004', (select jsonb_agg(pg_temp.rec('analysis', 'b' || g, jsonb_build_object('s', repeat('x', 250000)), pg_temp.hlc(0, g, 'devd00000004'))) from generate_series(1, 20) g)) -> 'applied',
          '20'::jsonb, '20 values of 250 KB pushed');
create temp table big1 as select public.sync_pull(0) as r;
grant select on big1 to authenticated;
select ok((select jsonb_array_length(r -> 'records') between 1 and 19 and (r ->> 'more')::boolean from big1), 'page stops near 4 MB with more = true');
select is((select jsonb_array_length(r -> 'records') from big1)
          + jsonb_array_length(public.sync_pull((select (r ->> 'next')::bigint from big1)) -> 'records'), 20, 'second page brings the rest');
reset role;

-- Aufräumen und Horizont
update public.records set updated_at = now() - interval '200 days'
where user_id = 'aaaaaaaa-0000-4000-8000-000000000001' and key = 'k1';
create temp table tomb as select seq from public.records where user_id = 'aaaaaaaa-0000-4000-8000-000000000001' and key = 'k1';
grant select on tomb to authenticated;
select ok(private.sync_cleanup() >= 1, 'cleanup deletes old tombstones');
select ok((select horizon_seq from public.sync_settings) >= (select seq from tomb)
          and not exists(select 1 from public.records where user_id = 'aaaaaaaa-0000-4000-8000-000000000001' and key = 'k1'),
          'horizon moved past deleted tombstone');
select pg_temp.login('aaaaaaaa-0000-4000-8000-000000000001');
select results_eq($$select (r ->> 'reset')::boolean, jsonb_array_length(r -> 'records'), (r ->> 'next')::bigint from (select public.sync_pull(1) as r) x$$,
                  $$values (true, 0, 0::bigint)$$, 'cursor below horizon → reset');
select ok(not (public.sync_pull(0) ->> 'reset')::boolean
          and not (public.sync_pull((select seq from tomb)) ->> 'reset')::boolean,
          'cursor 0 or at horizon → no reset');
reset role;

-- Kontingent 50 000 Records je Nutzer
insert into public.records (user_id, collection, key, value, hlc, device_id)
select 'aaaaaaaa-0000-4000-8000-000000000003', 'done', 'q' || g, '1', '0000000000000-0000-devd00000004', 'devd00000004'
from generate_series(1, 49980) g;
select pg_temp.login('aaaaaaaa-0000-4000-8000-000000000003');
select throws_ok($$select public.sync_push('devd00000004', jsonb_build_array(pg_temp.rec('done', 'new', '1', pg_temp.hlc(0, 0, 'devd00000004'))))$$,
                 'OR003', 'quota', 'new key beyond 50 000 → quota');
select is(public.sync_push('devd00000004', jsonb_build_array(pg_temp.rec('done', 'q1', '2', pg_temp.hlc(0, 0, 'devd00000004')))) -> 'applied',
          '1'::jsonb, 'updating existing key at quota still works');
reset role;

select * from finish();
rollback;

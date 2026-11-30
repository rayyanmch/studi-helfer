-- Storage-Bucket „sheets“ und seine Richtlinien, Realtime-Richtlinie für „sync:<uid>“.
begin;
create extension if not exists pgtap with schema extensions;
select plan(17);

create function pg_temp.login(p uuid) returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims', json_build_object('sub', p, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
end $$;

insert into auth.users (id, email) values
  ('bbbbbbbb-0000-4000-8000-000000000001', 'sa@test.local'),
  ('bbbbbbbb-0000-4000-8000-000000000002', 'sb@test.local');
insert into storage.buckets (id, name, public) values ('other', 'other', false);

-- Bucket
select results_eq($$select public, file_size_limit, allowed_mime_types from storage.buckets where id = 'sheets'$$,
                  $$values (false, 26214400::bigint, array['application/pdf'])$$,
                  'sheets bucket: private, 25 MB, PDF only');

-- Storage-Richtlinien
select pg_temp.login('bbbbbbbb-0000-4000-8000-000000000001');
select lives_ok($$insert into storage.objects (bucket_id, name, owner_id) values ('sheets', 'bbbbbbbb-0000-4000-8000-000000000001/aa.pdf', 'bbbbbbbb-0000-4000-8000-000000000001')$$,
                'user may upload into own folder');
select throws_ok($$insert into storage.objects (bucket_id, name) values ('sheets', 'bbbbbbbb-0000-4000-8000-000000000002/aa.pdf')$$,
                 '42501', null, 'user may not upload into another folder');
select throws_ok($$insert into storage.objects (bucket_id, name) values ('sheets', 'aa.pdf')$$,
                 '42501', null, 'user may not upload outside any folder');
select throws_ok($$insert into storage.objects (bucket_id, name) values ('other', 'bbbbbbbb-0000-4000-8000-000000000001/aa.pdf')$$,
                 '42501', null, 'user may not upload into other buckets');
select is((select count(*)::int from storage.objects where bucket_id = 'sheets'), 1, 'owner sees own object');
with u as (update storage.objects set metadata = '{"a":1}' where bucket_id = 'sheets' returning 1)
select is(count(*)::int, 1, 'owner may update own object') from u;

select pg_temp.login('bbbbbbbb-0000-4000-8000-000000000002');
select is((select count(*)::int from storage.objects where bucket_id = 'sheets'), 0, 'other user sees nothing');
with u as (update storage.objects set metadata = '{"b":1}' where bucket_id = 'sheets' returning 1)
select is(count(*)::int, 0, 'other user cannot update the object') from u;
select set_config('storage.allow_delete_query', 'true', true);
with d as (delete from storage.objects where bucket_id = 'sheets' returning 1)
select is(count(*)::int, 0, 'other user cannot delete the object') from d;

select pg_temp.login('bbbbbbbb-0000-4000-8000-000000000001');
with d as (delete from storage.objects where bucket_id = 'sheets' returning 1)
select is(count(*)::int, 1, 'owner may delete own object') from d;
reset role;

-- Realtime: nur der Nutzer selbst empfängt „sync:<uid>“ (Broadcast)
insert into realtime.messages (topic, extension, event, payload, private) values
  ('sync:bbbbbbbb-0000-4000-8000-000000000001', 'broadcast', 'changed', '{"device":"x"}', true),
  ('sync:bbbbbbbb-0000-4000-8000-000000000001', 'presence', 'sync', '{}', true);

select pg_temp.login('bbbbbbbb-0000-4000-8000-000000000001');
select set_config('realtime.topic', 'sync:bbbbbbbb-0000-4000-8000-000000000001', true);
select is((select count(*)::int from realtime.messages where topic = 'sync:bbbbbbbb-0000-4000-8000-000000000001' and extension = 'broadcast'),
          1, 'user receives broadcast on own topic');
select is((select count(*)::int from realtime.messages where extension = 'presence'), 0, 'presence not allowed');
select set_config('realtime.topic', 'sync:other', true);
select is((select count(*)::int from realtime.messages), 0, 'own messages invisible under another topic');

select pg_temp.login('bbbbbbbb-0000-4000-8000-000000000002');
select set_config('realtime.topic', 'sync:bbbbbbbb-0000-4000-8000-000000000001', true);
select is((select count(*)::int from realtime.messages), 0, 'other user cannot receive foreign topic');
select set_config('realtime.topic', 'sync:bbbbbbbb-0000-4000-8000-000000000002', true);
select is((select count(*)::int from realtime.messages), 0, 'other user sees no foreign messages on own topic');
reset role;

set local role anon;
select set_config('realtime.topic', 'sync:bbbbbbbb-0000-4000-8000-000000000001', true);
select is((select count(*)::int from realtime.messages), 0, 'anon receives nothing');
reset role;

select * from finish();
rollback;

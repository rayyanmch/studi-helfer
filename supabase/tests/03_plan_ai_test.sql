-- Plan (RevenueCat) und KI-Kontingent: rc_apply, ai_begin, ai_finish, Rechte, Plan in sync_hello.
begin;
create extension if not exists pgtap with schema extensions;
select plan(24);

create function pg_temp.login(p uuid) returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims', json_build_object('sub', p, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
end $$;

insert into auth.users (id, email) values
  ('cccccccc-0000-4000-8000-000000000001', 'pa@test.local'),
  ('cccccccc-0000-4000-8000-000000000002', 'pb@test.local');

-- Nutzer dürfen die Funktionen nicht aufrufen
select pg_temp.login('cccccccc-0000-4000-8000-000000000001');
select throws_ok($$select public.ai_begin('cccccccc-0000-4000-8000-000000000001', 200, 2000000)$$, '42501', null, 'users cannot call ai_begin');
select throws_ok($$select public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'RENEWAL', now() + interval '1 year', now())$$, '42501', null, 'users cannot call rc_apply');
select throws_ok($$insert into public.ai_usage (user_id, day) values ('cccccccc-0000-4000-8000-000000000001', current_date)$$, '42501', null, 'users cannot write ai_usage');
reset role;

set local role service_role;
select is(public.ai_begin('cccccccc-0000-4000-8000-000000000001', 200, 2000000), 'needs_plan', 'free plan → needs_plan');
select is(public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'INITIAL_PURCHASE', now() + interval '30 days', now() - interval '1 hour'),
          'applied', 'INITIAL_PURCHASE applied');
select results_eq($$select plan, plan_until from public.profiles where user_id = 'cccccccc-0000-4000-8000-000000000001'$$,
                  $$values ('plus'::text, now() + interval '30 days')$$, 'plan plus until expiration');
select is(public.ai_begin('cccccccc-0000-4000-8000-000000000001', 200, 2000000), 'ok', 'plus plan → ok');
select public.ai_finish('cccccccc-0000-4000-8000-000000000001', 100, 20);
select results_eq($$select requests, input_tokens, output_tokens from public.ai_usage where user_id = 'cccccccc-0000-4000-8000-000000000001'$$,
                  $$values (1, 100::bigint, 20::bigint)$$, 'usage counted');
select is(public.ai_begin('cccccccc-0000-4000-8000-000000000001', 1, 2000000), 'quota', 'request limit → quota');
select is(public.ai_begin('cccccccc-0000-4000-8000-000000000001', 200, 100), 'quota', 'token limit → quota');
select is((select requests from public.ai_usage where user_id = 'cccccccc-0000-4000-8000-000000000001'), 1, 'refused requests not counted');

-- Reihenfolge und Idempotenz
select is(public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'RENEWAL', now() + interval '60 days', now() - interval '2 hours'),
          'stale', 'older event ignored');
select is(public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'INITIAL_PURCHASE', now() + interval '30 days', now() - interval '1 hour'),
          'applied', 'same event again is harmless');
select is((select plan_until from public.profiles where user_id = 'cccccccc-0000-4000-8000-000000000001'), now() + interval '30 days',
          'redelivery leaves the same state');
select is(public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'CANCELLATION', now() + interval '30 days', now()), 'applied', 'CANCELLATION applied');
select is((select plan from public.profiles where user_id = 'cccccccc-0000-4000-8000-000000000001'), 'plus', 'cancelled plan stays plus until expiration');
reset role;

select pg_temp.login('cccccccc-0000-4000-8000-000000000001');
select is(public.sync_hello('devp00000001', 'iPad', 'ipad', '1.0') ->> 'plan', 'plus', 'hello reports plus');
select is((select count(*)::int from public.ai_usage), 1, 'user reads own usage');
select pg_temp.login('cccccccc-0000-4000-8000-000000000002');
select is((select count(*)::int from public.ai_usage), 0, 'other user sees no foreign usage');
reset role;

set local role service_role;
select is(public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'EXPIRATION', now() + interval '30 days', now() + interval '1 minute'),
          'applied', 'EXPIRATION applied');
select is(public.ai_begin('cccccccc-0000-4000-8000-000000000001', 200, 2000000), 'needs_plan', 'expired → needs_plan');
select is(public.rc_apply('cccccccc-0000-4000-8000-000000000001', 'RENEWAL', now() - interval '1 day', now() + interval '2 minutes'),
          'applied', 'renewal with past expiration applied');
reset role;
select pg_temp.login('cccccccc-0000-4000-8000-000000000001');
select is(public.sync_hello('devp00000001', 'iPad', 'ipad', '1.0') ->> 'plan', 'free', 'plus with past plan_until counts as free');
reset role;

set local role service_role;
select is(public.rc_apply('cccccccc-0000-4000-8000-0000000000ff', 'RENEWAL', now() + interval '1 day', now()), 'unknown_user', 'unknown user');
reset role;

select * from finish();
rollback;

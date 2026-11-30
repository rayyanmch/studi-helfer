-- Hilfsfunktionen für die Edge Functions „ai“ und „revenuecat“. Nur service_role darf sie aufrufen.

-- Vor einem KI-Aufruf: Plan prüfen und die Anfrage zählen, wenn das Tageskontingent reicht.
-- Rückgabe 'ok' | 'needs_plan' | 'quota'. Die Grenzen kommen als Konstanten aus der Funktion.
create function public.ai_begin(p_user uuid, p_max_requests integer, p_max_input_tokens bigint)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_plan  text;
  v_until timestamptz;
  v_day   date := (now() at time zone 'utc')::date;
begin
  select p.plan, p.plan_until into v_plan, v_until
  from public.profiles p
  where p.user_id = p_user;
  if v_plan is distinct from 'plus' or v_until is null or v_until <= now() then
    return 'needs_plan';
  end if;

  insert into public.ai_usage as u (user_id, day, requests)
  values (p_user, v_day, 1)
  on conflict (user_id, day) do update
    set requests = u.requests + 1
    where u.requests < p_max_requests and u.input_tokens < p_max_input_tokens;
  if not found then
    return 'quota';
  end if;
  return 'ok';
end;
$$;

-- Nach einem KI-Aufruf: Token-Verbrauch addieren.
create function public.ai_finish(p_user uuid, p_input_tokens bigint, p_output_tokens bigint)
returns void
language sql
security definer
set search_path = ''
as $$
  insert into public.ai_usage as u (user_id, day, input_tokens, output_tokens)
  values (p_user, (now() at time zone 'utc')::date, greatest(p_input_tokens, 0), greatest(p_output_tokens, 0))
  on conflict (user_id, day) do update
    set input_tokens = u.input_tokens + excluded.input_tokens,
        output_tokens = u.output_tokens + excluded.output_tokens;
$$;

-- RevenueCat-Ereignis anwenden. Idempotent: ein Ereignis, das älter ist als das zuletzt
-- übernommene (event_timestamp_ms), ändert nichts; dasselbe Ereignis zweimal ergibt denselben Stand.
--   INITIAL_PURCHASE, RENEWAL, PRODUCT_CHANGE, UNCANCELLATION → plus bis p_expires (ohne Ablauf: unbegrenzt)
--   CANCELLATION → Plan bleibt bis zum Ablauf (plan_until = p_expires, falls angegeben)
--   EXPIRATION → free
-- Rückgabe 'applied' | 'stale' | 'ignored' | 'unknown_user'.
create function public.rc_apply(p_user uuid, p_type text, p_expires timestamptz, p_event_at timestamptz)
returns text
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_type is null or p_type not in
     ('INITIAL_PURCHASE', 'RENEWAL', 'PRODUCT_CHANGE', 'UNCANCELLATION', 'CANCELLATION', 'EXPIRATION') then
    return 'ignored';
  end if;
  if not exists (select 1 from auth.users u where u.id = p_user) then
    return 'unknown_user';
  end if;

  insert into public.profiles (user_id) values (p_user) on conflict (user_id) do nothing;

  update public.profiles p
  set plan = case p_type
               when 'EXPIRATION' then 'free'
               when 'CANCELLATION' then p.plan
               else 'plus'
             end,
      plan_until = case p_type
                     when 'EXPIRATION' then coalesce(p_expires, p.plan_until)
                     when 'CANCELLATION' then coalesce(p_expires, p.plan_until)
                     else coalesce(p_expires, 'infinity'::timestamptz)
                   end,
      plan_event_at = coalesce(p_event_at, now())
  where p.user_id = p_user
    and (p.plan_event_at is null or p.plan_event_at <= coalesce(p_event_at, now()));
  if not found then
    return 'stale';
  end if;
  return 'applied';
end;
$$;

revoke execute on function public.ai_begin(uuid, integer, bigint),
                           public.ai_finish(uuid, bigint, bigint),
                           public.rc_apply(uuid, text, timestamptz, timestamptz)
  from public, anon, authenticated;
grant execute on function public.ai_begin(uuid, integer, bigint),
                          public.ai_finish(uuid, bigint, bigint),
                          public.rc_apply(uuid, text, timestamptz, timestamptz)
  to service_role;

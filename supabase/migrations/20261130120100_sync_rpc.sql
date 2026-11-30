-- RPCs für den Abgleich (docs/sync.md, „Funktionen“). Alle security definer, search_path leer,
-- nur für angemeldete Nutzer ausführbar.
--
-- Fehler (für den Client: error.code = SQLSTATE, error.message = Kennwort):
--   OR001 clock_skew      HLC liegt mehr als 10 min nach der Serverzeit
--   OR002 too_large       Wert > 256 KB oder mehr als 500 Records je Push
--   OR003 quota           mehr als 50 000 Records je Nutzer
--   OR004 invalid_device | invalid_platform | invalid_record
--   OR005 not_signed_in

-- Gerät eintragen/aktualisieren, Plan und Geräteliste zurückgeben.
create function public.sync_hello(p_device text, p_name text, p_platform text, p_version text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid   uuid := auth.uid();
  v_plan  text;
  v_until timestamptz;
begin
  -- Auch nach dem Löschen des Kontos gültige Zugangs-Token (bis zum Ablauf) gelten als abgemeldet.
  if v_uid is null or not exists (select 1 from auth.users u where u.id = v_uid) then
    raise exception 'not_signed_in' using errcode = 'OR005';
  end if;
  if p_device is null or p_device !~ '^[a-z0-9]{12}$' then
    raise exception 'invalid_device' using errcode = 'OR004', detail = 'device id must be 12 characters [a-z0-9]';
  end if;
  if p_platform is null or p_platform not in ('mac', 'ipad', 'iphone', 'web') then
    raise exception 'invalid_platform' using errcode = 'OR004', detail = 'platform must be mac, ipad, iphone or web';
  end if;

  insert into public.devices as d (user_id, id, name, platform, app_version)
  values (v_uid, p_device, left(coalesce(p_name, ''), 100), p_platform, left(coalesce(p_version, ''), 50))
  on conflict (user_id, id) do update
    set name = excluded.name,
        platform = excluded.platform,
        app_version = excluded.app_version,
        last_seen = now();

  select p.plan, p.plan_until into v_plan, v_until
  from public.profiles p
  where p.user_id = v_uid;

  return jsonb_build_object(
    -- wirksamer Plan: „plus“ nur, solange plan_until in der Zukunft liegt
    'plan', case when v_plan = 'plus' and v_until > now() then 'plus' else 'free' end,
    'plan_until', v_until,
    'devices', (
      select coalesce(jsonb_agg(jsonb_build_object(
               'id', d.id, 'name', d.name, 'platform', d.platform,
               'app_version', d.app_version, 'last_seen', d.last_seen
             ) order by d.last_seen desc), '[]'::jsonb)
      from public.devices d
      where d.user_id = v_uid
    ),
    -- Millisekunden seit 1970 (wie die HLC), damit das Gerät seine Uhr prüfen kann
    'server_time', (extract(epoch from clock_timestamp()) * 1000)::bigint
  );
end;
$$;

-- Records übernehmen, wenn ihre HLC neuer ist (LWW). Rückgabe {applied, ignored}.
create function public.sync_push(p_device text, p_records jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid     uuid := auth.uid();
  v_n       integer;
  v_bad     integer;
  v_big     integer;
  v_max_ms  bigint;
  v_now_ms  bigint := (extract(epoch from clock_timestamp()) * 1000)::bigint;
  v_new     bigint;
  v_total   bigint;
  v_applied integer;
begin
  -- Auch nach dem Löschen des Kontos gültige Zugangs-Token (bis zum Ablauf) gelten als abgemeldet.
  if v_uid is null or not exists (select 1 from auth.users u where u.id = v_uid) then
    raise exception 'not_signed_in' using errcode = 'OR005';
  end if;
  if p_device is null or p_device !~ '^[a-z0-9]{12}$' then
    raise exception 'invalid_device' using errcode = 'OR004', detail = 'device id must be 12 characters [a-z0-9]';
  end if;
  if p_records is null or jsonb_typeof(p_records) <> 'array' then
    raise exception 'invalid_record' using errcode = 'OR004', detail = 'p_records must be a JSON array';
  end if;

  v_n := jsonb_array_length(p_records);
  if v_n = 0 then
    return jsonb_build_object('applied', 0, 'ignored', 0);
  end if;
  if v_n > 500 then
    raise exception 'too_large' using errcode = 'OR002', detail = format('%s records, at most 500 per push', v_n);
  end if;

  -- Form prüfen (ohne Sperre)
  select count(*) filter (where not coalesce(
           jsonb_typeof(e) = 'object'
           and jsonb_typeof(e -> 'collection') = 'string' and (e ->> 'collection') ~ '^[a-z]{2,20}$'
           and jsonb_typeof(e -> 'key') = 'string' and char_length(e ->> 'key') between 1 and 512
           and jsonb_typeof(e -> 'hlc') = 'string' and (e ->> 'hlc') ~ '^[0-9]{13}-[0-9a-f]{4}-[a-z0-9]{12}$'
           and e ? 'value', false))
    into v_bad
  from jsonb_array_elements(p_records) e;
  if v_bad > 0 then
    raise exception 'invalid_record' using errcode = 'OR004',
      detail = format('%s of %s records malformed (need collection, key, value, hlc)', v_bad, v_n);
  end if;

  select count(*) filter (where octet_length((e -> 'value')::text) > 262144),
         max(left(e ->> 'hlc', 13)::bigint)
    into v_big, v_max_ms
  from jsonb_array_elements(p_records) e;
  if v_big > 0 then
    raise exception 'too_large' using errcode = 'OR002', detail = format('%s values larger than 256 KB', v_big);
  end if;
  if v_max_ms > v_now_ms + 600000 then
    raise exception 'clock_skew' using errcode = 'OR001',
      detail = format('hlc %s ms is ahead of server time %s ms', v_max_ms, v_now_ms),
      hint = 'Check the date and time on this device';
  end if;

  -- Pro Nutzer serialisieren: seq wird in Commit-Reihenfolge vergeben, Kontingent ist exakt.
  perform pg_advisory_xact_lock(hashtextextended('ordo.sync:' || v_uid::text, 0));

  select count(*) into v_new
  from (select distinct e ->> 'collection' as c, e ->> 'key' as k
        from jsonb_array_elements(p_records) e) i
  where not exists (
    select 1 from public.records r
    where r.user_id = v_uid and r.collection = i.c and r.key = i.k
  );
  if v_new > 0 then
    select count(*) into v_total from public.records r where r.user_id = v_uid;
    if v_total + v_new > 50000 then
      raise exception 'quota' using errcode = 'OR003',
        detail = format('%s records stored, %s new, at most 50000', v_total, v_new);
    end if;
  end if;

  -- Ein INSERT … ON CONFLICT: nur wenn die neue HLC größer ist (gleiche HLC = schon bekannt).
  -- Doppelte Schlüssel in einem Paket: der mit der größten HLC zählt.
  with input as (
    select distinct on (e ->> 'collection', e ->> 'key')
           e ->> 'collection' as collection,
           e ->> 'key' as key,
           case when jsonb_typeof(e -> 'value') = 'null' then null else e -> 'value' end as value,
           e ->> 'hlc' as hlc
    from jsonb_array_elements(p_records) e
    order by e ->> 'collection', e ->> 'key', (e ->> 'hlc') collate "C" desc
  ), up as (
    insert into public.records as r (user_id, collection, key, value, hlc, device_id)
    select v_uid, i.collection, i.key, i.value, i.hlc, p_device
    from input i
    on conflict (user_id, collection, key) do update
      set value = excluded.value,
          hlc = excluded.hlc,
          device_id = excluded.device_id,
          seq = excluded.seq,
          updated_at = now()
      where excluded.hlc collate "C" > r.hlc collate "C"
    returning 1
  )
  select count(*) into v_applied from up;

  -- Ein Signal pro Push an die anderen Geräte. Ein Realtime-Fehler darf den Push nie scheitern lassen.
  if v_applied > 0 then
    begin
      perform realtime.send(jsonb_build_object('device', p_device), 'changed', 'sync:' || v_uid::text, true);
    exception when others then
      raise warning 'sync_push: realtime.send failed: %', sqlerrm;
    end;
  end if;

  return jsonb_build_object('applied', v_applied, 'ignored', v_n - v_applied);
end;
$$;

-- Änderungen ab Cursor holen. Rückgabe {records, next, more, reset}.
-- next ist ein Cursor: bei more = false die aktuelle Position der Sequenz (unter der Sperre
-- des Nutzers sicher), damit Geräte inaktiver Nutzer nach dem Aufräumen nicht unnötig neu abgleichen.
-- Eine Seite hat höchstens p_limit (≤ 1000) Records und etwa 4 MB.
create function public.sync_pull(p_since bigint default 0, p_limit integer default 1000)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid     uuid := auth.uid();
  v_since   bigint := greatest(coalesce(p_since, 0), 0);
  v_limit   integer := least(greatest(coalesce(p_limit, 1000), 1), 1000);
  v_records jsonb;
  v_taken   integer;
  v_total   integer;
  v_last    bigint;
  v_pos     bigint;
  v_horizon bigint;
  v_more    boolean;
begin
  if v_uid is null then
    raise exception 'not_signed_in' using errcode = 'OR005';
  end if;

  -- Wartet auf einen laufenden Push desselben Nutzers; danach sind alle seq ≤ Position sichtbar.
  perform pg_advisory_xact_lock_shared(hashtextextended('ordo.sync:' || v_uid::text, 0));

  with page as (
    select r.collection, r.key, r.value, r.hlc, r.seq,
           row_number() over (order by r.seq) as n,
           coalesce(sum(coalesce(octet_length(r.value::text), 0))
                      over (order by r.seq rows between unbounded preceding and 1 preceding), 0) as bytes_before
    from (
      select * from public.records
      where user_id = v_uid and seq > v_since
      order by seq
      limit v_limit + 1
    ) r
  ), marked as (
    select *, (n <= v_limit and (n = 1 or bytes_before < 4194304)) as take from page
  )
  select coalesce(jsonb_agg(jsonb_build_object(
           'collection', collection, 'key', key, 'value', value, 'hlc', hlc, 'seq', seq
         ) order by seq) filter (where take), '[]'::jsonb),
         count(*) filter (where take),
         count(*),
         max(seq) filter (where take)
    into v_records, v_taken, v_total, v_last
  from marked;

  -- Horizont erst nach dem Lesen prüfen: räumt das Aufräumen gleichzeitig einen Grabstein weg,
  -- den diese Seite nicht mehr sieht, ist der neue Horizont hier schon sichtbar.
  select s.horizon_seq into v_horizon from public.sync_settings s where s.id;
  if v_since > 0 and v_since < coalesce(v_horizon, 0) then
    return jsonb_build_object('records', '[]'::jsonb, 'next', 0, 'more', true, 'reset', true);
  end if;

  v_more := v_total > v_taken;
  if not v_more then
    select case when s.is_called then s.last_value else s.last_value - 1 end into v_pos
    from public.records_seq s;
  end if;

  return jsonb_build_object(
    'records', v_records,
    'next', case when v_more then v_last else greatest(v_since, coalesce(v_last, 0), coalesce(v_pos, 0)) end,
    'more', v_more,
    'reset', false
  );
end;
$$;

-- Gerät aus der Liste entfernen (Records bleiben).
create function public.sync_forget_device(p_device text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
begin
  if v_uid is null then
    raise exception 'not_signed_in' using errcode = 'OR005';
  end if;
  delete from public.devices d where d.user_id = v_uid and d.id = p_device;
end;
$$;

revoke execute on function public.sync_hello(text, text, text, text),
                           public.sync_push(text, jsonb),
                           public.sync_pull(bigint, integer),
                           public.sync_forget_device(text)
  from public, anon;
grant execute on function public.sync_hello(text, text, text, text),
                          public.sync_push(text, jsonb),
                          public.sync_pull(bigint, integer),
                          public.sync_forget_device(text)
  to authenticated;

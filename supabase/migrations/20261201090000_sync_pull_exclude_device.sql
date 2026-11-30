-- sync_pull mit p_device: Zeilen, die zuletzt von diesem Gerät kamen, auslassen (das Gerät hat sie schon).
-- Spart das Echo jedes Pushs (bei der ersten Übernahme ~0,7 MB je Gerät). Beim Neuabgleich lässt der Client
-- p_device weg, dann kommt alles. Der Cursor bleibt gleich sicher: ohne weitere Seite steht er auf der aktuellen
-- Position, eigene Zeilen davor sind beim Gerät schon bekannt.

drop function public.sync_pull(bigint, integer);

create function public.sync_pull(p_since bigint default 0, p_limit integer default 1000, p_device text default null)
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
        and (p_device is null or device_id is distinct from p_device)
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

revoke execute on function public.sync_pull(bigint, integer, text) from public, anon;
grant execute on function public.sync_pull(bigint, integer, text) to authenticated;

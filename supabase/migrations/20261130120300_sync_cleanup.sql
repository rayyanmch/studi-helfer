-- Aufräumen: Grabsteine (value IS NULL) älter als 180 Tage löschen und den Horizont nachziehen.
-- Geräte mit Cursor unter dem Horizont bekommen beim nächsten sync_pull „reset“ (Neuabgleich).
create function private.sync_cleanup(p_days integer default 180)
returns bigint
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_deleted bigint;
  v_max     bigint;
begin
  with gone as (
    delete from public.records r
    where r.value is null
      and r.updated_at < now() - make_interval(days => p_days)
    returning r.seq
  )
  select count(*), max(seq) into v_deleted, v_max from gone;

  -- Löschen und Horizont in derselben Transaktion (sync_pull liest den Horizont nach den Records).
  if v_max is not null then
    update public.sync_settings s set horizon_seq = greatest(s.horizon_seq, v_max) where s.id;
  end if;
  return v_deleted;
end;
$$;
revoke execute on function private.sync_cleanup(integer) from public, anon, authenticated;

-- Täglich um 03:23 UTC.
create extension if not exists pg_cron with schema pg_catalog;
grant usage on schema cron to postgres;
select cron.schedule('ordo-sync-cleanup', '23 3 * * *', 'select private.sync_cleanup()');

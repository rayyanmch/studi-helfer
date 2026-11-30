-- Konto und Abgleich zwischen Geräten: Tabellen, RLS, Rechte.
-- Vertrag: docs/sync.md, Abschnitt „Server“. Schreiben in records nur über public.sync_push.

-- Interne Funktionen (Trigger, Aufräumen) liegen nicht im API-Schema.
create schema if not exists private;
revoke all on schema private from public;

-- Profil je Nutzer. Den Plan setzt nur die RevenueCat-Funktion (über public.rc_apply).
-- plan_event_at: Zeitpunkt des zuletzt übernommenen RevenueCat-Ereignisses
-- (verspätet zugestellte, ältere Ereignisse werden ignoriert).
create table public.profiles (
  user_id       uuid primary key references auth.users (id) on delete cascade,
  plan          text not null default 'free' check (plan in ('free', 'plus')),
  plan_until    timestamptz,
  plan_event_at timestamptz,
  created_at    timestamptz not null default now()
);

create table public.devices (
  user_id     uuid not null references auth.users (id) on delete cascade,
  id          text not null check (id ~ '^[a-z0-9]{12}$'),
  name        text not null default '' check (char_length(name) <= 100),
  platform    text not null check (platform in ('mac', 'ipad', 'iphone', 'web')),
  app_version text not null default '' check (char_length(app_version) <= 50),
  created_at  timestamptz not null default now(),
  last_seen   timestamptz not null default now(),
  primary key (user_id, id)
);

-- Eine Sequenz für alle Nutzer. Pro Nutzer vergibt sync_push seq unter einer Sperre,
-- also in Commit-Reihenfolge. Cache muss 1 bleiben (Standard), sonst stimmt die
-- Position, die sync_pull als Cursor zurückgibt, nicht.
create sequence public.records_seq as bigint;

create table public.records (
  user_id    uuid not null references auth.users (id) on delete cascade,
  collection text not null check (collection ~ '^[a-z]{2,20}$'),
  key        text not null check (char_length(key) between 1 and 512),
  -- null = gelöscht (Grabstein); JSON-null wird in sync_push zu SQL-null
  value      jsonb check (value is null or (jsonb_typeof(value) <> 'null' and octet_length(value::text) <= 262144)),
  hlc        text collate "C" not null check (hlc ~ '^[0-9]{13}-[0-9a-f]{4}-[a-z0-9]{12}$'),
  device_id  text not null,
  seq        bigint not null default nextval('public.records_seq'),
  updated_at timestamptz not null default now(),
  primary key (user_id, collection, key)
);
alter sequence public.records_seq owned by public.records.seq;
create index records_user_seq on public.records (user_id, seq);

-- KI-Verbrauch je Tag (UTC). Schreibt nur die Funktion „ai“ (über ai_begin/ai_finish).
create table public.ai_usage (
  user_id       uuid not null references auth.users (id) on delete cascade,
  day           date not null,
  requests      integer not null default 0,
  input_tokens  bigint not null default 0,
  output_tokens bigint not null default 0,
  primary key (user_id, day)
);

-- Genau eine Zeile: bis zu welcher seq Grabsteine aufgeräumt sind.
create table public.sync_settings (
  id          boolean primary key default true check (id),
  horizon_seq bigint not null default 0
);
insert into public.sync_settings default values;

-- RLS: Nutzer sehen nur eigene Zeilen.
alter table public.profiles      enable row level security;
alter table public.devices       enable row level security;
alter table public.records       enable row level security;
alter table public.ai_usage      enable row level security;
alter table public.sync_settings enable row level security;

create policy "profiles: read own" on public.profiles
  for select to authenticated using (user_id = (select auth.uid()));
create policy "devices: read own" on public.devices
  for select to authenticated using (user_id = (select auth.uid()));
create policy "devices: delete own" on public.devices
  for delete to authenticated using (user_id = (select auth.uid()));
create policy "records: read own" on public.records
  for select to authenticated using (user_id = (select auth.uid()));
create policy "ai_usage: read own" on public.ai_usage
  for select to authenticated using (user_id = (select auth.uid()));
-- sync_settings: keine Policy, nur die RPCs lesen sie.

-- Supabase vergibt per Standard alle Rechte an anon/authenticated. Nur das Nötige behalten.
revoke all on public.profiles, public.devices, public.records, public.ai_usage, public.sync_settings
  from anon, authenticated;
revoke all on sequence public.records_seq from anon, authenticated;
grant select on public.profiles, public.records, public.ai_usage to authenticated;
grant select, delete on public.devices to authenticated;

-- Profil für jeden neuen Auth-Nutzer.
create function private.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (user_id) values (new.id) on conflict (user_id) do nothing;
  return new;
end;
$$;
revoke execute on function private.handle_new_user() from public, anon, authenticated;

create trigger on_auth_user_created_profile
  after insert on auth.users
  for each row execute function private.handle_new_user();

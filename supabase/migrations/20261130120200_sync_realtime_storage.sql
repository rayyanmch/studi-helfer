-- Realtime: privater Kanal „sync:<uid>“, nur der Nutzer selbst darf empfangen.
-- Senden tut nur sync_push (realtime.send als Eigentümer), deshalb keine Insert-Policy.
create policy "sync: receive own changes" on realtime.messages
  for select to authenticated
  using (
    realtime.messages.extension = 'broadcast'
    and realtime.messages.topic = 'sync:' || (select auth.uid())::text
    and realtime.messages.topic = (select realtime.topic())
  );

-- Storage: Lernzettel-PDFs unter „<uid>/<sha256>.pdf“, privat, höchstens 25 MB.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('sheets', 'sheets', false, 26214400, array['application/pdf'])
on conflict (id) do update
  set public = excluded.public,
      file_size_limit = excluded.file_size_limit,
      allowed_mime_types = excluded.allowed_mime_types;

create policy "sheets: read own" on storage.objects
  for select to authenticated
  using (bucket_id = 'sheets' and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy "sheets: upload own" on storage.objects
  for insert to authenticated
  with check (bucket_id = 'sheets' and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy "sheets: update own" on storage.objects
  for update to authenticated
  using (bucket_id = 'sheets' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'sheets' and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy "sheets: delete own" on storage.objects
  for delete to authenticated
  using (bucket_id = 'sheets' and (storage.foldername(name))[1] = (select auth.uid())::text);

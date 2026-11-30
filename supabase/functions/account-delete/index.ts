// Konto löschen (POST, angemeldet): erst alle Dateien unter „<uid>/“ im Storage, dann den Nutzer.
// Profil, Geräte, Records und KI-Verbrauch verschwinden per „on delete cascade“.
import type { SupabaseClient } from "npm:@supabase/supabase-js@2.119.2";
import { adminClient, json, preflight, userFrom } from "../_shared/http.ts";

const BUCKETS = ["sheets"];
const PAGE = 1000;
const MAX_PAGES = 1000; // Schutz gegen Endlosschleifen

/** Löscht alle Objekte unter prefix (auch in Unterordnern), seitenweise. Gibt die Anzahl zurück. */
async function removeFolder(admin: SupabaseClient, bucket: string, prefix: string): Promise<number> {
  let removed = 0;
  for (let page = 0; page < MAX_PAGES; page++) {
    const { data, error } = await admin.storage.from(bucket).list(prefix, { limit: PAGE, offset: 0 });
    if (error) throw error;
    if (!data || data.length === 0) return removed;
    const files = data.filter((o) => o.id).map((o) => `${prefix}/${o.name}`);
    const folders = data.filter((o) => !o.id).map((o) => `${prefix}/${o.name}`);
    for (const folder of folders) removed += await removeFolder(admin, bucket, folder);
    if (files.length > 0) {
      const { error: rmError } = await admin.storage.from(bucket).remove(files);
      if (rmError) throw rmError;
      removed += files.length;
    }
  }
  throw new Error(`too many objects under ${bucket}/${prefix}`);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return preflight(req);
  if (req.method !== "POST") return json(req, 405, { error: "method_not_allowed" });

  const admin = adminClient();
  const user = await userFrom(req, admin);
  if (!user) return json(req, 401, { error: "not_signed_in" });

  try {
    let files = 0;
    for (const bucket of BUCKETS) files += await removeFolder(admin, bucket, user.id);
    const { error } = await admin.auth.admin.deleteUser(user.id);
    if (error) throw error;
    return json(req, 200, { ok: true, files });
  } catch (err) {
    console.error("account-delete failed", user.id, err);
    return json(req, 500, { error: "server_error" });
  }
});

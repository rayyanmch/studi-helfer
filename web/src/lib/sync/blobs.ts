// Lernzettel-PDFs im Storage (Bucket „sheets“, Pfad <uid>/<sha256>.pdf, gleicher Inhalt = gleicher Pfad).
// Die PDF selbst geht nie durch die Oberfläche: Das Backend lädt direkt an die signierte Adresse hoch bzw. von dort herunter.

import type { Fail, Ok, SyncBackendApi } from "../desktop";
import { isObj } from "./canon";
import type { Meta } from "./meta";
import { SyncError, toSyncError, type Remote } from "./remote";

export interface BlobCtx {
  backend: SyncBackendApi;
  remote: Remote;
  meta: Meta;
  userId: string | null;
}

export type BlobCache = Map<string, { pdf: string; sha: string; size: number }>;

const blobPath = (userId: string, sha: string) => `${userId}/${sha}.pdf`;
const ref = (id: string) => ({ kind: "sheet" as const, id });
const sheetsOf = (data: unknown): Record<string, unknown>[] =>
  isObj(data) && Array.isArray(data.sheets) ? data.sheets.filter((s): s is Record<string, unknown> => isObj(s) && typeof s.id === "string") : [];

export const pdfShaOf = (v: unknown) => (isObj(v) && typeof v.pdfSha === "string" ? v.pdfSha : undefined);

/** Lokale PDFs der Lernzettel (Hash, Größe). blobInfo nur, wenn sich der Pfad der PDF geändert hat. */
export async function sheetBlobs(backend: SyncBackendApi, data: unknown, cache: BlobCache) {
  const out = new Map<string, { sha: string; size: number }>();
  for (const s of sheetsOf(data)) {
    const id = s.id as string;
    if (typeof s.pdf !== "string" || !s.pdf) continue;
    const hit = cache.get(id);
    if (hit && hit.pdf === s.pdf) {
      out.set(id, { sha: hit.sha, size: hit.size });
      continue;
    }
    const r = await backend.blobInfo(ref(id));
    if (r.ok && r.exists && r.sha) {
      cache.set(id, { pdf: s.pdf, sha: r.sha, size: r.size ?? 0 });
      out.set(id, { sha: r.sha, size: r.size ?? 0 });
    }
  }
  return out;
}

/**
 * PDFs neuer oder geänderter Lernzettel hochladen, bevor ihr Datensatz rausgeht. Schlägt ein Upload fehl (außer offline),
 * geht der Datensatz trotzdem raus; die PDF wird beim nächsten Push erneut versucht („needUpload“).
 */
export async function uploadSheets(ctx: BlobCtx, ids: string[]) {
  if (!ctx.userId) return;
  const uploaded = new Set(ctx.meta.get<string[]>("uploaded") ?? []);
  const want = new Set([...ids, ...(ctx.meta.get<string[]>("needUpload") ?? [])]);
  if (!want.size) return;
  const again: string[] = [];
  for (const id of want) {
    const info = await ctx.backend.blobInfo(ref(id));
    if (!info.ok || !info.exists || !info.sha || uploaded.has(info.sha)) continue;
    try {
      const url = await ctx.remote.uploadUrl(blobPath(ctx.userId, info.sha));
      if (url) {
        const r = await ctx.backend.blobUpload(ref(id), url);
        if (!r.ok) throw new SyncError("local", r.message);
      }
      uploaded.add(info.sha);
    } catch (e) {
      if (toSyncError(e).code === "offline") throw toSyncError(e);
      again.push(id);
    }
  }
  ctx.meta.set("uploaded", [...uploaded]);
  ctx.meta.set("needUpload", again);
}

/** PDFs löschen, auf die kein Lernzettel mehr zeigt (nach dem Push eines gelöschten oder neu gedruckten Lernzettels). */
export async function cleanupSheets(ctx: BlobCtx, freed: Set<string>) {
  if (!ctx.userId || !freed.size) return;
  const still = new Set<string>();
  for (const m of ctx.meta.records.values()) if (m.sha) still.add(m.sha);
  for (const e of ctx.meta.outbox.values()) {
    const sha = e.c === "sheet" ? pdfShaOf(e.v) : undefined;
    if (sha) still.add(sha);
  }
  const gone = [...freed].filter((s) => !still.has(s));
  if (!gone.length) return;
  try {
    await ctx.remote.removeBlobs(gone.map((s) => blobPath(ctx.userId!, s)));
    ctx.meta.set("uploaded", (ctx.meta.get<string[]>("uploaded") ?? []).filter((s) => !gone.includes(s)));
  } catch {
    // Übrig gebliebene PDFs stören nicht, das Konto-Löschen räumt den ganzen Ordner
  }
}

const fail = (code: Fail["code"], message: string): Fail => ({ ok: false, code, message });

/** PDF eines Lernzettels: lokal, sonst aus dem Storage laden. */
export async function fetchSheet(ctx: BlobCtx, id: string): Promise<Ok<{ path: string }> | Fail> {
  const r = await ctx.backend.read("study/sheets.json");
  if (!r.ok) return r;
  const sheet = sheetsOf(r.data).find((s) => s.id === id);
  if (!sheet) return fail("invalid", "This study sheet isn't on this device yet. Sync, then try again.");
  if (typeof sheet.pdf === "string" && sheet.pdf) {
    const info = await ctx.backend.blobInfo(ref(id));
    if (info.ok && info.exists) return { ok: true, path: sheet.pdf };
  }
  const sha = pdfShaOf(sheet);
  if (!sha) return fail("unsupported", "This study sheet has no PDF yet. Open it on your Mac first.");
  if (!ctx.userId) return fail("not_logged_in", "Sign in to your Ordo account to get this PDF.");
  let url: string;
  try {
    url = await ctx.remote.downloadUrl(blobPath(ctx.userId, sha));
  } catch (e) {
    const code = toSyncError(e).code;
    if (code === "offline") return fail("unreachable", "No connection. Check your internet and try again.");
    if (code === "missing") return fail("unsupported", "This PDF isn't uploaded yet. Open Ordo on the device that made it, then try again.");
    return fail("internal", "Couldn't download the PDF. Try again in a moment.");
  }
  const d = await ctx.backend.blobDownload(ref(id), url, sha);
  return d.ok ? { ok: true, path: d.path } : d;
}

/** iPad: die 5 neuesten Lernzettel vorab laden, damit sie auch ohne Netz aufgehen. */
export async function prefetchSheets(ctx: BlobCtx, count = 5) {
  const r = await ctx.backend.read("study/sheets.json");
  if (!r.ok) return;
  const newest = sheetsOf(r.data)
    .sort((a, b) => Number(b.createdAt ?? 0) - Number(a.createdAt ?? 0))
    .slice(0, count)
    .filter((s) => !s.pdf && pdfShaOf(s));
  for (const s of newest) {
    const res = await fetchSheet(ctx, s.id as string);
    if (!res.ok && res.code === "unreachable") return;
  }
}

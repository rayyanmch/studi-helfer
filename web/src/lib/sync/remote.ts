// Server-Zugriff hinter einer schmalen Schnittstelle (docs/sync.md „Server“). Die Engine kennt nur `Remote`;
// Tests setzen einen simulierten Server ein, die App den echten über supabase-js.

import type { SupabaseClient } from "@supabase/supabase-js";

export type SyncErrorCode = "offline" | "auth" | "clock_skew" | "too_large" | "quota" | "server" | "missing" | "local";

export class SyncError extends Error {
  code: SyncErrorCode;
  constructor(code: SyncErrorCode, message?: string) {
    super(message ?? code);
    this.code = code;
  }
}

export interface WireRecord {
  collection: string;
  key: string;
  value: unknown; // null = Grabstein
  hlc: string;
}

export interface PulledRecord extends WireRecord {
  seq: number;
}

export type Platform = "mac" | "ipad" | "iphone" | "web";

export interface RemoteDevice {
  id: string;
  name: string;
  platform: Platform;
  appVersion: string;
  lastSeen: number; // ms
}

export interface HelloResult {
  plan: "free" | "plus";
  planUntil: number | null;
  devices: RemoteDevice[];
  serverTime: number; // ms
}

export interface PullResult {
  records: PulledRecord[];
  next: number;
  more: boolean;
  reset: boolean;
}

export interface Remote {
  hello(p: { device: string; name: string; platform: Platform; version: string }): Promise<HelloResult>;
  push(device: string, records: WireRecord[]): Promise<{ applied: number; ignored: number }>;
  /** device: eigene Zeilen dieses Geräts auslassen (spart das Echo). Beim Neuabgleich weglassen, dann kommt alles. */
  pull(since: number, limit: number, device?: string): Promise<PullResult>;
  forgetDevice(device: string): Promise<void>;
  /** Realtime-Kanal sync:<uid>. onChanged(gerät) bei jedem Push mit Änderungen; onLive(false) = Signal fehlt → Abfrage. */
  listen(userId: string, onChanged: (device: string | null) => void, onLive: (live: boolean) => void): () => void;
  /** Signierte Upload-Adresse für eine PDF; null = liegt schon im Storage. */
  uploadUrl(path: string): Promise<string | null>;
  downloadUrl(path: string): Promise<string>;
  removeBlobs(paths: string[]): Promise<void>;
}

// ------------------------------------------------------------------ supabase-js

const BUCKET = "sheets";

/** Fehler von supabase-js in SyncError übersetzen. */
export function toSyncError(e: unknown): SyncError {
  if (e instanceof SyncError) return e;
  const err = (e ?? {}) as { message?: string; code?: string; status?: number; name?: string; statusCode?: string | number };
  const msg = String(err.message ?? e ?? "");
  const status = Number(err.status ?? err.statusCode ?? 0);
  for (const code of ["clock_skew", "too_large", "quota"] as const) if (msg.includes(code)) return new SyncError(code, msg);
  if (/failed to fetch|fetch failed|network|load failed|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|socket|aborted/i.test(msg) || err.name === "AuthRetryableFetchError")
    return new SyncError("offline", msg);
  if (status === 401 || /jwt|not_signed_in|invalid claim|refresh token/i.test(msg) || err.code === "PGRST301") return new SyncError("auth", msg);
  if (status === 404 || err.code === "PGRST202" || /not found/i.test(msg)) return new SyncError("missing", msg);
  return new SyncError("server", msg);
}

async function rpc<T>(client: SupabaseClient, fn: string, args: Record<string, unknown>): Promise<T> {
  let res;
  try {
    res = await client.rpc(fn, args);
  } catch (e) {
    throw toSyncError(e);
  }
  if (res.error) throw toSyncError({ ...res.error, status: res.status });
  return res.data as T;
}

const ms = (v: unknown) => (typeof v === "number" ? v : v ? Date.parse(String(v)) || 0 : 0);

export function supabaseRemote(client: SupabaseClient): Remote {
  return {
    async hello(p) {
      const r = await rpc<{
        plan?: string;
        plan_until?: string | null;
        devices?: { id: string; name: string; platform: Platform; app_version?: string; last_seen?: string }[];
        server_time?: string | number;
      }>(client, "sync_hello", { p_device: p.device, p_name: p.name, p_platform: p.platform, p_version: p.version });
      return {
        plan: r?.plan === "plus" ? "plus" : "free",
        planUntil: r?.plan_until ? ms(r.plan_until) : null,
        devices: (r?.devices ?? []).map((d) => ({ id: d.id, name: d.name, platform: d.platform, appVersion: d.app_version ?? "", lastSeen: ms(d.last_seen) })),
        serverTime: ms(r?.server_time) || Date.now(),
      };
    },
    async push(device, records) {
      const r = await rpc<{ applied?: number; ignored?: number }>(client, "sync_push", { p_device: device, p_records: records });
      return { applied: Number(r?.applied ?? 0), ignored: Number(r?.ignored ?? 0) };
    },
    async pull(since, limit, device) {
      const r = await rpc<{ records?: PulledRecord[]; next?: number | string; more?: boolean; reset?: boolean }>(client, "sync_pull", {
        p_since: since,
        p_limit: limit,
        ...(device ? { p_device: device } : {}),
      });
      return {
        records: (r?.records ?? []).map((x) => ({ ...x, seq: Number(x.seq) })),
        next: Number(r?.next ?? since),
        more: Boolean(r?.more),
        reset: Boolean(r?.reset),
      };
    },
    async forgetDevice(device) {
      await rpc(client, "sync_forget_device", { p_device: device });
    },
    listen(userId, onChanged, onLive) {
      let channel: ReturnType<SupabaseClient["channel"]> | null = null;
      let stopped = false;
      void (async () => {
        try {
          await client.realtime.setAuth(); // privater Kanal braucht das Token der Sitzung
        } catch {
          onLive(false);
          return;
        }
        if (stopped) return;
        channel = client
          .channel(`sync:${userId}`, { config: { private: true } })
          .on("broadcast", { event: "changed" }, (m: { payload?: { device?: string } }) => onChanged(m.payload?.device ?? null))
          .subscribe((status) => onLive(status === "SUBSCRIBED"));
      })();
      return () => {
        stopped = true;
        if (channel) void client.removeChannel(channel);
      };
    },
    async uploadUrl(path) {
      const bucket = client.storage.from(BUCKET);
      const ex = await bucket.exists(path);
      if (ex.data) return null;
      const r = await bucket.createSignedUploadUrl(path, { upsert: true });
      if (r.error) throw toSyncError(r.error);
      return r.data.signedUrl;
    },
    async downloadUrl(path) {
      const r = await client.storage.from(BUCKET).createSignedUrl(path, 600);
      if (r.error) throw toSyncError(r.error);
      return r.data.signedUrl;
    },
    async removeBlobs(paths) {
      if (!paths.length) return;
      const r = await client.storage.from(BUCKET).remove(paths);
      if (r.error) throw toSyncError(r.error);
    },
  };
}

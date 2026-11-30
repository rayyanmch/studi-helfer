"use client";

// Google-Konto in der Mac-App (desktop/lib/google.js). Im Browser gibt es das nicht: getGoogle() liefert null.

import { getDesktop } from "./desktop";
import type { GoogleEvent, MailMessage } from "./mail-data";

export type GoogleFail = { ok: false; code: string; message: string };

export interface GoogleStatus {
  available: boolean; // Zugangsdatei (google-client.json) gefunden
  connected: boolean;
  expired: boolean; // Anmeldung abgelaufen (im Testmodus nach 7 Tagen): neu verbinden
  email: string;
  scope: string;
}

/** Mail aus Gmail: wie MailMessage plus die Kennungen, die man zum Antworten braucht. */
export type GoogleMail = MailMessage & { threadId?: string; messageIdHeader?: string };

export interface GoogleApi {
  status(): Promise<GoogleStatus>;
  connect(): Promise<{ ok: true; email: string; scope: string } | GoogleFail>;
  disconnect(): Promise<{ ok: true }>;
  events(days?: number): Promise<{ ok: true; events: GoogleEvent[] } | GoogleFail>;
  mails(): Promise<{ ok: true; mails: GoogleMail[] } | GoogleFail>;
  modify(id: string, change: { unread?: boolean; archive?: boolean }): Promise<{ ok: true } | GoogleFail>;
  send(mail: { to: string; subject: string; body: string; threadId?: string; inReplyTo?: string }): Promise<{ ok: true; id: string } | GoogleFail>;
}

/** Uni-Postfach (Uni Köln) mit dem ILIAS-Login, über den Python-Helfer (IMAP/SMTP). */
export interface UniMailApi {
  status(): Promise<{ signedIn: boolean; connected: boolean; address: string }>;
  connect(): Promise<{ ok: true; address: string } | GoogleFail>;
  disconnect(): Promise<{ ok: true }>;
  mails(): Promise<{ ok: true; mails: GoogleMail[] } | GoogleFail>;
  modify(id: string, change: { unread?: boolean; archive?: boolean }): Promise<{ ok: true } | GoogleFail>;
  send(mail: { to: string; subject: string; body: string; inReplyTo?: string }): Promise<{ ok: true; id: string } | GoogleFail>;
}

/** Newsletter abbestellen: „done“ = direkt abbestellt, „opened“ = die Seite des Absenders ist im Browser offen. */
export interface MailToolsApi {
  unsubscribe(arg: { url: string; oneClick: boolean }): Promise<{ ok: true; how: "done" | "opened" } | GoogleFail>;
  /** Anhang in „<folder>/Mail attachments/“ speichern; `part` aus `MailMessage.files`. */
  saveAttachment(arg: { account: "gmail" | "uni"; mailId: string; part: string; folder: string }): Promise<{ ok: true; path: string } | GoogleFail>;
}

declare module "./desktop" {
  interface StudiDesktop {
    /** fehlt in älteren Fassungen der App */
    google?: GoogleApi;
    unimail?: UniMailApi;
    mailtools?: MailToolsApi;
  }
}

export function getGoogle(): GoogleApi | null {
  return getDesktop()?.google ?? null;
}

export function getUniMail(): UniMailApi | null {
  return getDesktop()?.unimail ?? null;
}

export function getMailTools(): MailToolsApi | null {
  return getDesktop()?.mailtools ?? null;
}

/**
 * Gibt es Mail (Google oder Uni-Postfach)? Im Browser ja (Beispieldaten), in der Mac-App ja. In der iPad-App
 * noch nicht: Dann blendet die Oberfläche den Mail-Tab, „Accounts“ und „New mail“ aus.
 */
export function mailAvailable(): boolean {
  return !getDesktop() || getGoogle() !== null || getUniMail() !== null;
}

/**
 * Moodle in der Mac-App (hinter dem Schalter, docs/moodle/README.md „In der App“): die vier IPC-Funktionen hinter
 * window.studi.moodleCheck/-Login/-Courses/-Logout. Ohne Electron, damit Tests sie mit einem nachgebauten Helfer
 * aufrufen können; main.js gibt runHelper und den Abruf-Stand hinein.
 * Python-Gegenstück für das iPad: services/ilias-sync/studi_sync/appapi/session.py (moodle_check …).
 *
 * Passwort und Token gehen nur über stdin an den Helfer und landen nur im Schlüsselbund-Dienst „Ordo Moodle“;
 * config.json bekommt nur Adresse, Name und Anmeldeart (setup.js).
 */

const backend = require("./backend");
const setupLib = require("./setup");
const sources = require("./sources");

const MOODLE_OFF = { ok: false, code: "invalid", message: "Moodle is turned off." };
const SYNC_BUSY = { ok: false, code: "busy", message: "Wait until Ordo has finished checking for new files." };
const NO_LOGIN = { ok: false, code: "wrong_password", message: "Enter your Moodle username and password." };
const SIGNING_IN = { ok: false, code: "busy", message: "Finish the Moodle sign-in that's already open." };

function helperError(res) {
  return { ok: false, code: res.code, message: res.message };
}

function moodleBlock(cfg) {
  return cfg.moodle !== null && typeof cfg.moodle === "object" && !Array.isArray(cfg.moodle) ? cfg.moodle : {};
}

/**
 * @param {{runHelper: Function, isPackaged: () => boolean, isRunning: () => boolean, env?: object,
 *          openSso?: (launchUrl: string) => Promise<{ok: boolean, url?: string, code?: string, message?: string}>}} deps
 */
function createMoodleIpc({ runHelper, isPackaged, isRunning, env = process.env, openSso = null }) {
  const run = (command, input, timeoutMs) =>
    runHelper(isPackaged(), [command], { stdin: JSON.stringify(input), timeoutMs });
  const switchOn = () => sources.moodleSwitch(backend.loadConfig(), env);
  let signingIn = false; // eine Anmeldung zur Zeit (sonst bliebe ein Schlüssel ohne Konto liegen, Prüfer R38)
  const exclusive = (fn) => async (...args) => {
    if (signingIn) return SIGNING_IN;
    signingIn = true;
    try {
      return await fn(...args);
    } finally {
      signingIn = false;
    }
  };

  /** Öffentliche Abfrage der Seite (Prüfung der Eingabe macht der Helfer, wie auf dem iPad). */
  async function check(url) {
    if (!switchOn()) return MOODLE_OFF;
    if (typeof url !== "string") return { ok: false, code: "invalid", message: "Enter your university's Moodle address." };
    const res = await run("moodle-check", { url }, 60_000);
    if (res.type !== "result") return helperError(res);
    return { ok: true, url: res.url, login: res.login, siteName: res.siteName, providers: res.providers };
  }

  /**
   * Anmelden. Anderes Konto als zuletzt: dessen Schlüssel wird gelöscht, Moodle-Kurse und Stand fallen weg
   * (setup.applyMoodleLogin). Hat inzwischen ein Abruf begonnen, wird ein neues Konto nicht übernommen und sein
   * gerade gespeicherter Schlüssel wieder entfernt (der Abruf schreibt den Stand, den der Wechsel löschen würde).
   */
  async function login(url, username, password) {
    if (!switchOn()) return MOODLE_OFF;
    if (typeof url !== "string" || typeof username !== "string" || typeof password !== "string") return NO_LOGIN;
    if (isRunning()) return SYNC_BUSY;
    const res = await run("moodle-login", { url, username, password }, 60_000);
    if (res.type !== "result") return helperError(res);
    return adopt(res);
  }

  /**
   * Gerade angemeldetes Konto übernehmen (Passwort und SSO gleich): anderes Konto als zuletzt → alter Schlüssel weg,
   * Moodle-Kurse und Stand fallen weg; hat inzwischen ein Abruf begonnen, wird ein neues Konto nicht übernommen.
   */
  async function adopt(res) {
    const prev = moodleBlock(backend.loadConfig());
    const same = prev.url === res.url && prev.username === res.username;
    if (!same && isRunning()) {
      await run("moodle-logout", { url: res.url, username: res.username, only: true }, 30_000);
      return SYNC_BUSY;
    }
    if (!same && typeof prev.url === "string" && typeof prev.username === "string") {
      const old = await run("moodle-logout", { url: prev.url, username: prev.username, only: true }, 30_000);
      if (old.type !== "result") console.error("[moodle] alter Schlüssel nicht gelöscht:", old.code);
    }
    return setupLib.applyMoodleLogin({ url: res.url, username: res.username, login: res.login });
  }

  /**
   * Anmeldung über die Seite der Hochschule (SSO): Startadresse vom Helfer, Fenster (moodle-sso.js), die abgefangene
   * Umleitung mit dem Token per stdin an den Helfer (prüft `siteid`, holt den Kontonamen, speichert das Token).
   */
  async function ssoLogin(url) {
    if (!switchOn()) return MOODLE_OFF;
    if (typeof url !== "string") return { ok: false, code: "invalid", message: "Enter your university's Moodle address." };
    if (typeof openSso !== "function") return { ok: false, code: "invalid", message: "Signing in through your university isn't available here." };
    if (isRunning()) return SYNC_BUSY;
    const started = await run("moodle-sso-start", { url }, 60_000);
    if (started.type !== "result") return helperError(started);
    const got = await openSso(started.launchUrl);
    if (!got || got.ok !== true || typeof got.url !== "string") {
      return { ok: false, code: got?.code || "cancelled", message: got?.message || "Sign-in was cancelled." };
    }
    const res = await run(
      "moodle-sso-finish",
      { url: started.url, siteRoot: started.siteRoot, passport: started.passport, redirect: got.url },
      60_000,
    );
    if (res.type !== "result") return helperError(res);
    return adopt(res);
  }

  /** Moodle-Kurse für die Einrichtung (Form wie listCourses). */
  async function courses() {
    if (!switchOn()) return MOODLE_OFF;
    const res = await runHelper(isPackaged(), ["moodle-courses"], { timeoutMs: 90_000 });
    if (res.type !== "result") return helperError(res);
    return setupLib.coursesPayload(res.courses, sources.MOODLE);
  }

  /**
   * Abmelden: Schlüssel weg, Konto gilt als abgemeldet; geht auch mit Schalter aus, ILIAS bleibt. Nicht während
   * eines Abrufs: dessen stille Neuanmeldung legte den Schlüssel sonst gleich wieder an.
   */
  async function logout() {
    if (isRunning()) return SYNC_BUSY;
    const block = moodleBlock(backend.loadConfig());
    const res = await run("moodle-logout", { url: block.url, username: block.username }, 30_000);
    if (res.type !== "result") return helperError(res);
    return setupLib.applyMoodleLogout();
  }

  return { check, login: exclusive(login), ssoLogin: exclusive(ssoLogin), courses, logout };
}

module.exports = { createMoodleIpc, MOODLE_OFF, SYNC_BUSY };

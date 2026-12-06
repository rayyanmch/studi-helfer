/**
 * Moodle-Anmeldung über die Seite der Hochschule (SSO, M4): Fenster für launch.php, fängt die Umleitung
 * `moodlemobile://token=…` ab und gibt sie zurück (prüfen und speichern macht der Helfer, `moodle-sso-finish`).
 * Protokoll und Prüfung: services/ilias-sync/studi_sync/moodle/sso.py.
 *
 * Sicherheit (LOOP.md Regel 15): eigene Sitzung nur im Speicher (Partition ohne „persist:“, je Anmeldung neu, danach
 * geleert), kein Node, Sandbox, keine neuen Fenster, keine Downloads, keine Berechtigungen (Kamera, Mitteilungen …).
 * Abgefangen wird nur das Schema `moodlemobile` (Moodle erzwingt es über `forcedurlscheme`), über `will-redirect`
 * (Location-Header) und `will-navigate` (Moodle klickt den Link per JavaScript, z. B. für iOS-Browser). Die Adresse
 * mit dem Token geht nur an den Aufrufer (dann per stdin an den Helfer), nie in Logs.
 *
 * Ohne Electron testbar: `BrowserWindow` und `session` werden hineingegeben.
 */

const crypto = require("node:crypto");

const SCHEME = "moodlemobile://";

function isRedirect(url) {
  return typeof url === "string" && url.slice(0, SCHEME.length).toLowerCase() === SCHEME;
}

/** Umleitung mit Token an ein anderes App-Schema (Seite mit eigenem `forcedurlscheme`): nicht weitergeben. */
function isOtherAppRedirect(url) {
  return typeof url === "string" && /^[a-z][a-z0-9+.-]*:\/\/token=/i.test(url) && !/^https?:/i.test(url) && !isRedirect(url);
}

function hostOf(url) {
  try {
    return new URL(url).host;
  } catch {
    return "";
  }
}

const UNAVAILABLE = {
  ok: false,
  code: "sso_unavailable",
  message: "This Moodle site doesn't let apps like Ordo sign in through your university's page.",
};

/**
 * Öffnet das Anmeldefenster und wartet auf die Umleitung.
 * @returns {Promise<{ok: true, url: string} | {ok: false, code: string, message: string}>}
 */
function openSsoWindow({ BrowserWindow, session, launchUrl, parent = null, timeoutMs = 15 * 60_000 }) {
  return new Promise((resolve) => {
    const partition = `moodle-sso-${crypto.randomUUID()}`; // ohne „persist:“: nur im Speicher
    const ses = session.fromPartition(partition);
    ses.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
    ses.on("will-download", (event) => event.preventDefault());
    const win = new BrowserWindow({
      width: 520,
      height: 720,
      parent: parent || undefined,
      title: "Sign in to Moodle",
      autoHideMenuBar: true,
      webPreferences: { partition, nodeIntegration: false, contextIsolation: true, sandbox: true },
    });
    let done = false;
    let timer = null;
    const finish = (result) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (!win.isDestroyed()) win.destroy();
      Promise.resolve(ses.clearStorageData?.()).catch(() => {});
      resolve(result);
    };
    const intercept = (event, url) => {
      if (isRedirect(url)) {
        event.preventDefault();
        finish({ ok: true, url });
      } else if (isOtherAppRedirect(url)) {
        event.preventDefault(); // Token für eine fremde App: verwerfen, verständlich abbrechen (Prüfer R38)
        finish(UNAVAILABLE);
      }
    };
    win.webContents.on("will-redirect", intercept);
    win.webContents.on("will-navigate", intercept);
    // Fenster ohne Adresszeile: der Titel zeigt immer den Host der Seite, nie den Titel, den die Seite setzt (Phishing)
    const showHost = (url) => {
      const host = hostOf(url);
      if (host && !win.isDestroyed()) win.setTitle(`Sign in to Moodle · ${host}`);
    };
    win.on("page-title-updated", (event) => event.preventDefault());
    win.webContents.on("did-navigate", (_event, url) => showHost(url));
    win.webContents.setWindowOpenHandler(({ url }) => {
      if (isRedirect(url)) finish({ ok: true, url });
      else if (isOtherAppRedirect(url)) finish(UNAVAILABLE);
      else if (/^https?:\/\//i.test(url) && !done) win.loadURL(url).catch(() => {}); // „Neues Fenster“ hier laden
      return { action: "deny" };
    });
    win.on("closed", () => finish({ ok: false, code: "cancelled", message: "Sign-in was cancelled." }));
    timer = setTimeout(
      () => finish({ ok: false, code: "cancelled", message: "Sign-in took too long. Please try again." }),
      timeoutMs,
    );
    showHost(launchUrl);
    win.loadURL(launchUrl).catch((err) => {
      // Abbrüche durch das Abfangen selbst sind kein Fehler; sonst: Seite nicht erreichbar
      if (!done && !String(err?.message || "").includes("ERR_ABORTED")) {
        finish({ ok: false, code: "unreachable", message: "Can't reach Moodle. Check your internet connection and try again." });
      }
    });
  });
}

module.exports = { openSsoWindow, isRedirect, isOtherAppRedirect };

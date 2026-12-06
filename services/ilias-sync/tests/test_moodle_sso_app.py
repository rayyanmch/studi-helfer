import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

"""SSO in der Mac-App (M4): das Anmeldefenster `desktop/lib/moodle-sso.js` mit nachgebautem Electron und die Hülle
`moodleSsoLogin` in `desktop/lib/moodle-ipc.js` mit nachgebautem Helfer und Fenster. Den Ablauf mit echtem Moodle
prüft `tests/test_moodle_sso.py` (Helfer-Seite) und der Ende-zu-Ende-Test in der App."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Any

from studi_sync.common import CONFIG

REPO = Path(__file__).resolve().parents[3]

WINDOW_NODE = r"""
const [ssoPath, scenarioJson] = process.argv.slice(1);
const { openSsoWindow } = require(ssoPath);
const sc = JSON.parse(scenarioJson);
const log = { partitions: [], prefs: null, prevented: [], destroyed: false, cleared: 0, permission: null, downloads: 0,
              openHandler: null, loaded: null, loads: [], titles: [], titleBlocked: false };
class Ses {
  setPermissionRequestHandler(fn) { fn(null, "media", (ok) => { log.permission = ok; }); }
  on(name, fn) { if (name === "will-download") { const ev = { preventDefault() { log.downloads += 1; } }; fn(ev); } }
  clearStorageData() { log.cleared += 1; return Promise.resolve(); }
}
const session = { fromPartition(p) { log.partitions.push(p); return new Ses(); } };
class FakeWindow {
  constructor(opts) { log.prefs = opts.webPreferences; this.handlers = {}; this.winHandlers = {}; const self = this;
    this.webContents = { on(n, f) { self.handlers[n] = f; }, setWindowOpenHandler(f) { log.openHandler = f; } }; }
  on(n, f) { this.winHandlers[n] = f; if (n === "page-title-updated") { const ev = { preventDefault() { log.titleBlocked = true; } }; f(ev, "Nachgebaute Uni-Seite"); } }
  isDestroyed() { return log.destroyed; }
  destroy() { log.destroyed = true; }
  setTitle(t) { log.titles.push(t); }
  loadURL(u) { if (log.loaded === null) log.loaded = u; log.loads.push(u); return sc.loadError ? Promise.reject(new Error(sc.loadError)) : Promise.resolve(); }
}
let win = null;
const Wrapped = class extends FakeWindow { constructor(o) { super(o); win = this; } };
const p = openSsoWindow({ BrowserWindow: Wrapped, session, launchUrl: "http://localhost:8360/admin/tool/mobile/launch.php?x", timeoutMs: sc.timeoutMs || 5000 });
setTimeout(() => {
  for (const [kind, url] of sc.events) {
    if (kind === "closed") { win.winHandlers.closed(); continue; }
    if (kind === "open") { log.openResult = log.openHandler({ url }); continue; }
    if (kind === "did-navigate") { win.handlers["did-navigate"]({}, url); continue; }
    const ev = { preventDefault() { log.prevented.push(url); } };
    win.handlers[kind](ev, url);
  }
}, 10);
p.then((out) => process.stdout.write(JSON.stringify({ out, log })));
"""

IPC_NODE = r"""
const [ipcPath, scenarioJson] = process.argv.slice(1);
const { createMoodleIpc } = require(ipcPath);
const sc = JSON.parse(scenarioJson);
const calls = [];
const opened = [];
const ipc = createMoodleIpc({
  runHelper: async (packaged, args, opts) => {
    calls.push({ args, stdin: opts.stdin === undefined ? null : JSON.parse(opts.stdin) });
    return sc.helper[args[0]] ?? { type: "error", code: "x", message: "kein Ergebnis" };
  },
  isPackaged: () => false,
  isRunning: () => sc.running,
  env: sc.env || {},
  openSso: sc.noWindow ? null : async (launchUrl) => { opened.push(launchUrl); await new Promise((r) => setTimeout(r, 30)); return sc.window; },
});
if (sc.twice) {
  // zwei Anmeldungen gleichzeitig: die zweite (Passwort oder SSO) kommt, während das erste Fenster noch offen ist
  Promise.all([ipc.ssoLogin(...sc.args), new Promise((r) => setTimeout(r, 5)).then(() => ipc[sc.twice](...sc.secondArgs))])
    .then((out) => process.stdout.write(JSON.stringify({ out, calls, opened })));
} else {
  ipc.ssoLogin(...sc.args).then((out) => process.stdout.write(JSON.stringify({ out, calls, opened })));
}
"""

REDIRECT = "moodlemobile://token=" + "QUJD" * 8  # Platzhalter, kein echtes Token
STARTED = {"type": "result", "url": "http://localhost:8360", "siteRoot": "http://localhost:8360",
           "passport": "0123456789abcdef0123456789abcdef",
           "launchUrl": "http://localhost:8360/admin/tool/mobile/launch.php?service=moodle_mobile_app"}
FINISHED = {"type": "result", "ok": True, "url": "http://localhost:8360", "username": "student1", "login": "sso"}


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class FensterTest(unittest.TestCase):
    def window(self, events: list[list[str]], **extra: Any) -> tuple[Any, Any]:
        sc = {"events": events, **extra}
        r = subprocess.run(["node", "-e", WINDOW_NODE, str(REPO / "desktop/lib/moodle-sso.js"), json.dumps(sc)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        return res["out"], res["log"]

    def test_umleitung_per_location(self) -> None:
        out, log = self.window([["will-redirect", "https://idp.uni.example/login"], ["will-redirect", REDIRECT]])
        self.assertEqual(out, {"ok": True, "url": REDIRECT})
        self.assertEqual(log["prevented"], [REDIRECT])  # fremde Seiten (IdP) laufen normal weiter
        self.assertTrue(log["destroyed"])
        self.assertEqual(log["cleared"], 1)  # Sitzung danach geleert

    def test_umleitung_per_javascript_gross_geschrieben(self) -> None:
        url = REDIRECT.replace("moodlemobile", "MoodleMobile")
        out, log = self.window([["will-navigate", "http://localhost:8360/login/index.php"], ["will-navigate", url]])
        self.assertEqual(out, {"ok": True, "url": url})

    def test_sichere_einstellungen(self) -> None:
        out, log = self.window([["will-redirect", REDIRECT]])
        self.assertEqual(log["prefs"]["nodeIntegration"], False)
        self.assertEqual(log["prefs"]["contextIsolation"], True)
        self.assertEqual(log["prefs"]["sandbox"], True)
        self.assertFalse(log["partitions"][0].startswith("persist:"))  # nur im Speicher
        self.assertEqual(log["prefs"]["partition"], log["partitions"][0])
        self.assertIs(log["permission"], False)
        self.assertEqual(log["downloads"], 1)
        self.assertTrue(log["loaded"].startswith("http://localhost:8360/admin/tool/mobile/launch.php"))

    def test_neue_fenster_verboten(self) -> None:
        out, log = self.window([["open", "https://andere.example/"], ["open", REDIRECT]])
        self.assertEqual(log["openResult"], {"action": "deny"})
        self.assertEqual(out, {"ok": True, "url": REDIRECT})

    def test_fremdes_app_schema(self) -> None:
        """Prüfer R38: Seite mit eigenem `forcedurlscheme` schickt das Token an ihre eigene App; Ordo verwirft es und
        bricht verständlich ab, statt das Fenster stehen zu lassen."""
        out, log = self.window([["will-redirect", "uniapp://token=QUJD"]])
        self.assertEqual(out["code"], "sso_unavailable")
        self.assertEqual(log["prevented"], ["uniapp://token=QUJD"])
        self.assertNotIn("QUJD", json.dumps(out))

    def test_titel_zeigt_den_host(self) -> None:
        """Prüfer R38 (Phishing): kein Adressfeld, deshalb steht der Host im Titel und die Seite kann ihn nicht ändern."""
        out, log = self.window([["did-navigate", "https://idp.uni.example/idp/profile/SAML2"], ["will-redirect", REDIRECT]])
        self.assertTrue(log["titleBlocked"])
        self.assertEqual(log["titles"], ["Sign in to Moodle · localhost:8360", "Sign in to Moodle · idp.uni.example"])

    def test_link_mit_neuem_fenster_im_selben_fenster(self) -> None:
        out, log = self.window([["open", "https://idp.uni.example/passwort-vergessen"], ["will-redirect", REDIRECT]])
        self.assertEqual(log["openResult"], {"action": "deny"})
        self.assertEqual(log["loads"][-1], "https://idp.uni.example/passwort-vergessen")

    def test_geschlossen_ist_abgebrochen(self) -> None:
        out, log = self.window([["closed", ""]])
        self.assertEqual(out["code"], "cancelled")

    def test_zeitlimit(self) -> None:
        out, _ = self.window([], timeoutMs=50)
        self.assertEqual(out["code"], "cancelled")

    def test_seite_nicht_erreichbar(self) -> None:
        out, _ = self.window([], loadError="net::ERR_NAME_NOT_RESOLVED")
        self.assertEqual(out["code"], "unreachable")
        out, _ = self.window([["will-redirect", REDIRECT]], loadError="net::ERR_ABORTED (-3)")  # durch Abfangen
        self.assertEqual(out, {"ok": True, "url": REDIRECT})


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class SsoIpcTest(unittest.TestCase):
    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.base = json.loads(saved)

    def ipc(self, cfg: dict[str, Any], window: Any = None, running: bool = False, helper: Any = None,
            no_window: bool = False, **extra: Any) -> tuple[Any, list[Any], list[Any], dict[str, Any]]:
        CONFIG.write_text(json.dumps({**self.base, **cfg}))
        sc = {**extra, "args": ["http://localhost:8360"], "window": window, "running": running, "noWindow": no_window,
              "helper": helper or {"moodle-sso-start": STARTED, "moodle-sso-finish": FINISHED,
                                   "moodle-logout": {"type": "result", "ok": True}}}
        r = subprocess.run(["node", "-e", IPC_NODE, str(REPO / "desktop/lib/moodle-ipc.js"), json.dumps(sc)],
                           capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        return res["out"], res["calls"], res["opened"], json.loads(CONFIG.read_text())

    def test_anmelden(self) -> None:
        out, calls, opened, cfg = self.ipc({"moodle": {"enabled": True}, "courses": []}, {"ok": True, "url": REDIRECT})
        self.assertEqual(out, {"ok": True, "url": "http://localhost:8360", "username": "student1", "cleared": True})
        self.assertEqual([c["args"] for c in calls], [["moodle-sso-start"], ["moodle-sso-finish"]])
        self.assertEqual(calls[0]["stdin"], {"url": "http://localhost:8360"})
        # Token nur über stdin, nie als Argument
        self.assertEqual(calls[1]["stdin"], {"url": STARTED["url"], "siteRoot": STARTED["siteRoot"],
                                             "passport": STARTED["passport"], "redirect": REDIRECT})
        self.assertNotIn(REDIRECT, json.dumps([c["args"] for c in calls]))
        self.assertEqual(opened, [STARTED["launchUrl"]])
        self.assertEqual(cfg["moodle"], {"enabled": True, "url": "http://localhost:8360", "username": "student1",
                                         "login": "sso"})

    def test_abgebrochen(self) -> None:
        before = {"moodle": {"enabled": True}, "courses": []}
        out, calls, _, cfg = self.ipc(before, {"ok": False, "code": "cancelled", "message": "Sign-in was cancelled."})
        self.assertEqual(out["code"], "cancelled")
        self.assertEqual([c["args"] for c in calls], [["moodle-sso-start"]])  # kein finish
        self.assertEqual(cfg["moodle"], {"enabled": True})

    def test_schalter_aus_und_besetzt(self) -> None:
        out, calls, opened, _ = self.ipc({"moodle": {"enabled": False}}, {"ok": True, "url": REDIRECT})
        self.assertEqual((out["code"], calls, opened), ("invalid", [], []))
        out, calls, opened, _ = self.ipc({"moodle": {"enabled": True}}, {"ok": True, "url": REDIRECT}, running=True)
        self.assertEqual((out["code"], calls, opened), ("busy", [], []))
        out, calls, _, _ = self.ipc({"moodle": {"enabled": True}}, no_window=True)
        self.assertEqual((out["code"], calls), ("invalid", []))  # ohne Fenster (z. B. iPad-Weg): nicht verfügbar

    def test_helfer_fehler(self) -> None:
        helper = {"moodle-sso-start": STARTED,
                  "moodle-sso-finish": {"type": "error", "code": "sso_failed", "message": "Signing in … didn't finish."}}
        out, _, _, cfg = self.ipc({"moodle": {"enabled": True}}, {"ok": True, "url": REDIRECT}, helper=helper)
        self.assertEqual(out["code"], "sso_failed")
        self.assertEqual(cfg["moodle"], {"enabled": True})

    def test_nur_eine_anmeldung_zur_zeit(self) -> None:
        """Prüfer R38: während das SSO-Fenster offen ist, wird eine zweite Anmeldung (SSO oder Passwort) abgewiesen;
        sonst überschreibt die eine das Konto der anderen und ein Schlüssel bleibt ohne Konto liegen."""
        for second, args in (("ssoLogin", ["http://localhost:8360"]), ("login", ["http://localhost:8360", "bob", "pw"])):
            with self.subTest(second=second):
                out, calls, opened, cfg = self.ipc({"moodle": {"enabled": True}, "courses": []},
                                                   {"ok": True, "url": REDIRECT}, twice=second, secondArgs=args)
                self.assertEqual(out[0]["ok"], True)
                self.assertEqual((out[1]["ok"], out[1]["code"]), (False, "busy"))
                self.assertEqual(len(opened), 1)
                self.assertEqual([c["args"][0] for c in calls], ["moodle-sso-start", "moodle-sso-finish"])
                self.assertEqual(cfg["moodle"]["username"], "student1")

    def test_anderes_konto_raeumt_auf(self) -> None:
        old = {"enabled": True, "url": "http://localhost:8360", "username": "alt", "login": "password"}
        course = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                  "selected": True}
        out, calls, _, cfg = self.ipc({"moodle": old, "courses": [course]}, {"ok": True, "url": REDIRECT})
        self.assertEqual(out["cleared"], True)
        self.assertEqual(calls[-1], {"args": ["moodle-logout"], "stdin": {"url": "http://localhost:8360",
                                                                          "username": "alt", "only": True}})
        self.assertEqual(cfg["courses"], [])
        self.assertEqual(cfg["moodle"]["login"], "sso")


if __name__ == "__main__":
    unittest.main()

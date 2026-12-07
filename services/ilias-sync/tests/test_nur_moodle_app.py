"""„Nur Moodle“ in der Mac-App (M5, Teil 1): Die Anmeldeseite schaltet Moodle ein (setup.enableMoodle, Kanal
studi:moodleEnable), danach geht die Einrichtung ganz ohne ILIAS-Konto. Nur Node: Das iPad bietet Moodle noch nicht an
(M7), deshalb gibt es kein Python-Gegenstück zu enableMoodle.
"""

import tests  # noqa: I001  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from studi_sync.common import CONFIG

REPO = Path(__file__).resolve().parents[3]

NODE = """
const [setupPath, backendPath, steps] = process.argv.slice(1);
const setup = require(setupPath);
const backend = require(backendPath);
const out = [];
for (const [fn, arg] of JSON.parse(steps)) {
  if (fn === "enable") out.push(setup.enableMoodle());
  else if (fn === "login_apply") out.push(setup.applyMoodleLogin(arg));
  else if (fn === "save") { const r = setup.saveSetup(arg); out.push(r.ok ? { ok: true } : r); }
  else if (fn === "status") {
    const cfg = backend.loadConfig();
    out.push({ configured: setup.isConfigured(cfg), canAutoSync: setup.canAutoSync(cfg), moodle: setup.moodleStatus(cfg) ?? null });
  }
}
process.stdout.write(JSON.stringify(out));
"""

ACCOUNT = {"url": "http://localhost:8360", "username": "student1", "login": "sso"}
COURSE = {"id": "mdl-86", "kind": "crs", "refId": "86", "title": "Datenbanken", "semester": "current", "selected": True}


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class NurMoodleAppTest(unittest.TestCase):
    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.base = json.loads(saved)
        self.tmp = Path(tempfile.mkdtemp(prefix="nur-moodle-", dir=tests.TEST_ROOT))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_node(self, cfg: dict[str, Any], steps: list[list[Any]], env: dict[str, str] | None = None) -> tuple[list[Any], dict[str, Any]]:
        target = self.tmp / "Uni"
        target.mkdir(exist_ok=True)
        CONFIG.write_text(json.dumps({**self.base, **cfg, "targetDir": str(target)}))
        r = subprocess.run(["node", "-e", NODE, str(REPO / "desktop/lib/setup.js"), str(REPO / "desktop/lib/backend.js"),
                            json.dumps(steps)], capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout), json.loads(CONFIG.read_text())

    def test_einschalten_ohne_block(self) -> None:
        for block in (None, "x", [1], {}):
            with self.subTest(block=block):
                cfg = {"courses": []} if block is None else {"courses": [], "moodle": block}
                out, after = self.run_node(cfg, [["enable", None], ["status", None]])
                self.assertEqual(out[0], {"ok": True})
                self.assertEqual(after["moodle"], {"enabled": True})
                self.assertEqual(out[1]["moodle"], {"signedIn": False, "url": None, "username": None, "login": None})

    def test_einschalten_laesst_konto_und_ilias_stehen(self) -> None:
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "BWL", "folder": "BWL", "selected": True}
        block = {"enabled": False, **ACCOUNT}
        out, after = self.run_node({"username": "mmuster1", "courses": [ilias], "moodle": block}, [["enable", None]])
        self.assertEqual(out, [{"ok": True}])
        self.assertEqual(after["moodle"], {**ACCOUNT, "enabled": True})
        self.assertEqual((after["username"], after["courses"]), ("mmuster1", [ilias]))

    def test_schon_an_bleibt_gleich(self) -> None:
        block = {"enabled": True, **ACCOUNT}
        out, after = self.run_node({"courses": [], "moodle": block}, [["enable", None], ["enable", None]])
        self.assertEqual((out, after["moodle"]), ([{"ok": True}, {"ok": True}], block))

    def test_entwicklungs_schalter_aus_gewinnt(self) -> None:
        out, after = self.run_node({"courses": []}, [["enable", None], ["status", None]], env={"ORDO_MOODLE": "0"})
        self.assertEqual(after["moodle"], {"enabled": True})
        self.assertIsNone(out[1]["moodle"])  # ORDO_MOODLE=0 schlägt weiter alles

    def test_ganz_ohne_ilias_einrichten(self) -> None:
        """Ablauf wie in der App: einschalten, anmelden (SSO), Moodle-Kurse speichern → eingerichtet, Abruf möglich."""
        cfg = {"username": None, "courses": []}
        steps = [["status", None], ["enable", None], ["login_apply", ACCOUNT],
                 ["save", {"source": "moodle", "courses": [COURSE]}], ["status", None]]
        out, after = self.run_node(cfg, steps)
        self.assertEqual(out[0], {"configured": False, "canAutoSync": False, "moodle": None})
        self.assertEqual(out[2]["cleared"], True)
        self.assertEqual(out[3], {"ok": True})
        self.assertEqual(out[4], {"configured": True, "canAutoSync": True,
                                  "moodle": {"signedIn": True, "url": ACCOUNT["url"], "username": "student1", "login": "sso"}})
        self.assertIsNone(after["username"])
        self.assertEqual([c["id"] for c in after["courses"]], ["mdl-86"])
        self.assertEqual(after["courses"][0]["source"], "moodle")
        for key in ("token", "password", "privatetoken"):
            self.assertNotIn(key, json.dumps(after["moodle"]))

    def test_nach_ilias_abmelden_mit_moodle_weiter(self) -> None:
        """Prüfer 07.12.: ILIAS abgemeldet (Kennung weg, Kurse noch gewählt), dann Moodle → nicht mehr „eingerichtet“
        mit alten ILIAS-Kursen (jeder Abruf bräche ab), sondern Einrichtung; danach Abruf ohne ILIAS möglich."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "BWL", "folder": "BWL", "selected": True}
        cfg = {"username": None, "courses": [ilias]}
        steps = [["status", None], ["enable", None], ["login_apply", ACCOUNT], ["status", None],
                 ["save", {"source": "moodle", "courses": [COURSE]}], ["status", None]]
        out, after = self.run_node(cfg, steps)
        self.assertEqual((out[0]["configured"], out[0]["canAutoSync"]), (True, False))  # so kam der Fehler zustande
        self.assertEqual((out[3]["configured"], out[3]["canAutoSync"]), (False, False))
        self.assertEqual((out[5]["configured"], out[5]["canAutoSync"]), (True, True))
        self.assertEqual(after["courses"][0], {**ilias, "selected": False})  # Eintrag und Ordner bleiben

    def test_ohne_einschalten_kein_moodle(self) -> None:
        out, after = self.run_node({"courses": []}, [["login_apply", ACCOUNT], ["save", {"source": "moodle", "courses": [COURSE]}]])
        self.assertEqual(out[1]["message"], "Moodle is turned off.")
        self.assertEqual(after["courses"], [])


if __name__ == "__main__":
    unittest.main()

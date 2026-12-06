import tests  # noqa: F401  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE (test_harness verlangt das)

"""Lücken aus dem Test der Tests R30 (Moodle-Einrichtung und -Konto, R28/R29): je ein eingebauter Fehler, den die
bisherigen Tests nicht bemerkten. Jeder Test hier ist mit dem Fehler rot und ohne grün (STATUS.md, R30)."""

import json
import os
import shutil
import subprocess
import unittest
from typing import Any
from unittest import mock

from studi_sync.common import CONFIG
from tests import test_setup_quellen as tsq

ACCOUNT = tsq.ACCOUNT
ACCOUNT_A = tsq.ACCOUNT_A
MOODLE_COURSE = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                 "selected": True}


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class GapSetupTest(unittest.TestCase):
    """Speichern der Einrichtung, Python und Node auf derselben Ausgangslage (Helfer aus test_setup_quellen)."""

    setUp = tsq.SetupQuellenTest.setUp
    both = tsq.SetupQuellenTest.both

    def test_zusatz_kette_ueber_drei_schritte(self) -> None:
        """„Kurs“ belegt, „Kurs (86)“ belegt, „Kurs (86, 2)“ belegt → „Kurs (86, 3)“. Prüft die Schleife, nicht nur
        einen Schritt (eingebauter Fehler: while → if, dann landen zwei Kurse in „Kurs (86, 2)“)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs", "folder": "Kurs", "selected": True}
        out, cfg, _ = self.both({"courses": [ilias], "moodle": ACCOUNT}, "save", {"source": "moodle", "courses": [
            {"id": "mdl-91", "refId": "91", "title": "Kurs (86)", "selected": True},
            {"id": "mdl-92", "refId": "92", "title": "Kurs (86, 2)", "selected": True},
            {"id": "mdl-86", "refId": "86", "title": "Kurs", "selected": True}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Kurs", "Kurs (86)", "Kurs (86, 2)", "Kurs (86, 3)"])
        # dasselbe bei ILIAS allein (nicht gewählt, sonst legt applyLayout gleichnamige Kurse danach in ein Modul,
        # siehe test_layout_gleichnamige_ilias_kurse)
        out, cfg, _ = self.both({"courses": []}, "save", {"courses": [
            {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs (2)", "selected": False},
            {"id": "crs-3", "kind": "crs", "refId": "3", "title": "Kurs (2, 2)", "selected": False},
            {"id": "crs-9", "kind": "crs", "refId": "9", "title": "Kurs", "selected": False},
            {"id": "crs-2", "kind": "crs", "refId": "2", "title": "Kurs", "selected": False}]})
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Kurs (2)", "Kurs (2, 2)", "Kurs", "Kurs (2, 3)"])

    def test_moodle_ordner_nur_aus_gueltigen_eintraegen(self) -> None:
        """README: „Gespeicherte Ordner nimmt Moodle nur von gültigen Moodle-Einträgen“. Ein ungültiger Eintrag mit
        derselben Id (refId als Zahl) gibt seinen Ordner nicht weiter, auch wenn er nichts berührt."""
        broken = {"id": "mdl-5", "refId": 5, "title": "Alt", "folder": "Irgendwo", "selected": True}
        out, cfg, _ = self.both({"courses": [broken], "moodle": ACCOUNT}, "save",
                                {"source": "moodle", "courses": [{"id": "mdl-5", "refId": "5", "title": "Analysis"}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([(c["id"], c["folder"]) for c in cfg["courses"]], [("mdl-5", "Analysis")])

    def test_ilias_untereinander_wie_bisher(self) -> None:
        """README: „Untereinander vergleicht ILIAS wie bisher nur ohne Groß/klein“; die einzige Änderung für ILIAS ohne
        Moodle ist die erneute Prüfung des Zusatzes. Titel, die nur mit voller Groß/klein-Abbildung gleich sind, bekommen
        bei ILIAS also weiter eigene Ordner (eingebauter Fehler: folder_key auch für ILIAS). Nicht gewählt, sonst
        überschreibt applyLayout die Ordner danach mit den Modul-Namen."""
        out, cfg, _ = self.both({"courses": []}, "save", {"courses": [
            {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Straße", "selected": False},
            {"id": "crs-2", "kind": "crs", "refId": "2", "title": "STRASSE", "selected": False}]})
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Straße", "STRASSE"])

    def test_moodle_untereinander_wie_apfs(self) -> None:
        """Moodle vergleicht untereinander in Vergleichsform (folder_key): „Straße“ und „STRASSE“ wären auf APFS-Art
        derselbe Ordner, der zweite bekommt einen Zusatz (eingebauter Fehler: nur lower() wie ILIAS)."""
        out, cfg, _ = self.both({"courses": [], "moodle": ACCOUNT}, "save", {"source": "moodle", "courses": [
            {"id": "mdl-1", "refId": "1", "title": "Straße", "selected": True},
            {"id": "mdl-2", "refId": "2", "title": "STRASSE", "selected": True},
            {"id": "mdl-3", "refId": "3", "title": "Übung", "selected": True},
            {"id": "mdl-4", "refId": "4", "title": "Übung", "selected": True}]})
        self.assertEqual([c["folder"] for c in cfg["courses"]],
                         ["Straße", "STRASSE (2)", "Übung", "Übung (4)"])

    def test_status_ohne_text_im_block(self) -> None:
        """Nicht-Text in url/username des Blocks: Status zeigt null (Python und Node gleich)."""
        out, _, _ = self.both({"courses": [], "moodle": {"enabled": True, "url": 5, "username": ["student1"]}}, "status")
        self.assertEqual(out["moodle"], {"signedIn": False, "url": None, "username": None, "login": None})


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class GapStateTest(unittest.TestCase):
    """Kontowechsel löscht den Moodle-Stand auch, wenn moodle-state ein Symlink ist, ohne dessen Ziel anzufassen."""

    NODE = """
const [setupPath, arg] = process.argv.slice(1);
process.stdout.write(JSON.stringify(require(setupPath).applyMoodleLogin(JSON.parse(arg))));
"""

    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.base = json.loads(saved)
        self.data = CONFIG.parent
        self.target = tests.TEST_ROOT / "r30-ziel"

    def prepare(self) -> None:
        shutil.rmtree(self.target, ignore_errors=True)
        self.target.mkdir()
        (self.target / "behalten.txt").write_text("x")
        link = self.data / "moodle-state"
        if link.is_symlink() or link.is_file():
            link.unlink()
        elif link.is_dir():
            shutil.rmtree(link)
        link.symlink_to(self.target, target_is_directory=True)
        CONFIG.write_text(json.dumps({**self.base, "courses": [MOODLE_COURSE], "moodle": {**ACCOUNT, "username": "alt"}}))
        self.addCleanup(lambda: link.unlink() if link.is_symlink() else None)
        self.addCleanup(shutil.rmtree, self.target, True)

    def test_symlink_als_stand(self) -> None:
        from studi_sync.appapi import files

        account = {"url": ACCOUNT["url"], "username": "student1", "login": "password"}
        for side in ("py", "node"):
            with self.subTest(side):
                self.prepare()
                if side == "py":
                    out = files.apply_moodle_login(account)
                else:
                    r = subprocess.run(["node", "-e", self.NODE, str(tsq.REPO / "desktop/lib/setup.js"), json.dumps(account)],
                                       capture_output=True, text=True, timeout=60, env=os.environ.copy())
                    self.assertEqual(r.returncode, 0, r.stderr)
                    out = json.loads(r.stdout)
                self.assertTrue(out["cleared"])
                link = self.data / "moodle-state"
                self.assertFalse(link.is_symlink() or link.exists(), "Symlink blieb liegen")
                self.assertTrue((self.target / "behalten.txt").exists(), "Ziel des Symlinks angefasst")


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class GapIpcTest(unittest.TestCase):
    """Hüllen hinter window.studi.moodle* (Mac moodle-ipc.js mit nachgebautem Helfer, iPad session.py)."""

    setUp = tsq.MoodleIpcTest.setUp
    node = tsq.MoodleIpcTest.node
    ipad = tsq.MoodleIpcTest.ipad

    def test_echter_kontoname_statt_getipptem(self) -> None:
        """Moodle bereinigt den getippten Namen („Student1“ → „student1“, README). Vergleich und config.json nehmen den
        Namen aus der Antwort: gleiches Konto → kein Schlüssel gelöscht (sonst wäre der gerade gespeicherte weg, beide
        liegen unter „student1@…“), cleared false; neues Konto → „student1“ in config.json."""
        login_ok = {"type": "result", "ok": True, **ACCOUNT_A}
        signed_out = {"enabled": True, "url": ACCOUNT_A["url"], "username": "student1"}
        cases = [
            ("gleiches Konto, abgemeldet", {"moodle": signed_out, "courses": [MOODLE_COURSE]}, False, [MOODLE_COURSE]),
            ("erstes Konto", {"moodle": {"enabled": True}, "courses": []}, True, []),
        ]
        for name, cfg, cleared, courses in cases:
            with self.subTest(name):
                out, calls, after = self.node(cfg, "login", [ACCOUNT_A["url"], "Student1", "pw"],
                                              {"moodle-login": login_ok, "moodle-logout": {"type": "result", "ok": True}},
                                              [False])
                expected = {"ok": True, "url": ACCOUNT_A["url"], "username": "student1", "cleared": cleared}
                self.assertEqual(out, expected)
                self.assertEqual([c["args"][0] for c in calls], ["moodle-login"])  # kein moodle-logout
                self.assertEqual(after["moodle"], {"enabled": True, **ACCOUNT_A})
                self.assertEqual(after["courses"], courses)
                out2, logouts2, after2 = self.ipad(cfg, "moodleLogin", [ACCOUNT_A["url"], "Student1", "pw"],
                                                   dict(ACCOUNT_A), [False])
                self.assertEqual((out2, logouts2, after2), (expected, [], after))

    def test_abmelden_scheitert_konto_bleibt(self) -> None:
        """Kann der Schlüssel nicht gelöscht werden (Schlüsselbund gesperrt), meldet das Abmelden den Fehler und das
        Konto bleibt in config.json angemeldet (sonst zeigte die App „abgemeldet“, der Schlüssel läge aber weiter da)."""
        import keyring.errors

        from studi_sync import appapi
        from studi_sync.moodle import account

        block = {"enabled": True, **ACCOUNT_A}
        cfg = {"moodle": block, "courses": [MOODLE_COURSE]}
        failed = {"type": "error", "code": "internal", "message": "Something went wrong. Please try again."}
        out, calls, after = self.node(cfg, "logout", [], {"moodle-logout": failed}, [False])
        self.assertEqual(out, {"ok": False, "code": "internal", "message": failed["message"]})
        self.assertEqual(after["moodle"], block)

        def locked(_candidates: Any) -> None:
            raise keyring.errors.KeyringLocked("gesperrt")

        CONFIG.write_text(json.dumps({**self.base, **cfg}))
        with mock.patch.object(account, "logout", side_effect=locked), \
                mock.patch("studi_sync.appapi.session._active_job", return_value=None):
            out2 = json.loads(appapi.call("moodleLogout", "[]"))
        self.assertEqual((out2["ok"], out2["code"]), (False, "internal"))
        self.assertEqual(json.loads(CONFIG.read_text())["moodle"], block)

    def test_kursliste_erste_moodle_einrichtung_mac(self) -> None:
        """moodleCourses auf dem Mac: erste Moodle-Einrichtung (kein Moodle-Kurs gespeichert, ILIAS schon) → Vorschläge
        vorausgewählt (Regel coursesPayload(raw, "moodle"); mit der ILIAS-Regel wäre nichts gewählt)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        raw = [{"id": "mdl-86", "kind": "crs", "refId": "86", "title": "Analysis", "semester": "current",
                "parent": None, "suggested": True, "source": "moodle"},
               {"id": "mdl-90", "kind": "crs", "refId": "90", "title": "Alt", "semester": "past",
                "parent": None, "suggested": False, "source": "moodle"}]
        out, calls, _ = self.node({"moodle": {"enabled": True, **ACCOUNT_A}, "courses": [ilias]}, "courses", [],
                                  {"moodle-courses": {"type": "result", "courses": raw}}, [False])
        self.assertEqual([c["selected"] for c in out["courses"]], [True, False])
        self.assertEqual(calls, [{"args": ["moodle-courses"], "stdin": None}])

    def test_pruefen_gibt_alle_felder(self) -> None:
        """moodleCheck: Mac und iPad geben dieselben Felder zurück (README-Tabelle „In der App“)."""
        from studi_sync import appapi
        from studi_sync.moodle import account

        result = {"url": ACCOUNT_A["url"], "login": "sso", "siteName": "Test-Moodle", "providers": ["Uni"]}
        on = {"moodle": {"enabled": True}, "courses": []}
        out, calls, _ = self.node(on, "check", [ACCOUNT_A["url"] + "/login/index.php"],
                                  {"moodle-check": {"type": "result", **result}}, [False])
        self.assertEqual(out, {"ok": True, **result})
        CONFIG.write_text(json.dumps({**self.base, **on}))
        with mock.patch.object(account, "check", return_value=dict(result)):
            out2 = json.loads(appapi.call("moodleCheck", json.dumps([ACCOUNT_A["url"]])))
        self.assertEqual(out2, out)


class GapLogoutTest(unittest.TestCase):
    """Abmelden mit Nicht-Text im Block (von Hand bearbeitete config.json): kein interner Fehler, Konto abgemeldet."""

    def test_nicht_text_im_block(self) -> None:
        from studi_sync import appapi
        from studi_sync.moodle import account

        account.logout([(5, "student1"), (ACCOUNT_A["url"], 7), (["x"], None)])  # wirft nicht
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        CONFIG.write_text(json.dumps({**json.loads(saved), "moodle": {"enabled": True, "url": 5, "username": ["x"],
                                                                      "login": "password"}}))
        with mock.patch("studi_sync.appapi.session._active_job", return_value=None):
            out = json.loads(appapi.call("moodleLogout", "[]"))
        self.assertEqual(out, {"ok": True})
        self.assertEqual(json.loads(CONFIG.read_text())["moodle"], {"enabled": True, "url": 5, "username": ["x"]})


class GapStatusTest(unittest.TestCase):
    """getStatus auf dem iPad (appapi): Feld moodle nur mit Schalter an, configured nach der neuen Regel."""

    def test_get_status(self) -> None:
        from studi_sync import appapi

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        base = {**json.loads(saved), "targetDir": str(tests.TARGET_DIR)}
        for moodle, env, has_field, configured in (({"enabled": False, **ACCOUNT_A}, {}, False, False),
                                                    ({"enabled": True, **ACCOUNT_A}, {}, True, True),
                                                    ({"enabled": True, **ACCOUNT_A}, {"ORDO_MOODLE": "0"}, False, False)):
            with self.subTest(moodle=moodle, env=env):
                CONFIG.write_text(json.dumps({**base, "courses": [MOODLE_COURSE], "moodle": moodle}))
                with mock.patch.dict(os.environ, env):
                    status = json.loads(appapi.call("getStatus", "[]"))
                self.assertEqual("moodle" in status, has_field)
                self.assertIs(status["configured"], configured)


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class GapAutoSyncTest(unittest.TestCase):
    """setup.canAutoSync (Abruf beim Start der Mac-App) = „die Prüfungen in sync()“ (README), hier gegen die
    iPad-Vorprüfung session._precheck, die genau diese Prüfungen nachbaut."""

    NODE = """
const [setupPath, backendPath, casesJson] = process.argv.slice(1);
const setup = require(setupPath);
const backend = require(backendPath);
const fs = require("node:fs");
const out = [];
for (const c of JSON.parse(casesJson)) {
  fs.writeFileSync(c.config, JSON.stringify(c.cfg));
  out.push(setup.canAutoSync(backend.loadConfig(), c.env));
}
process.stdout.write(JSON.stringify(out));
"""

    def test_wie_die_vorpruefung(self) -> None:
        from studi_sync.appapi import session

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        base = json.loads(saved)
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        lenient = {"id": "crs-007", "refId": "007", "folder": "L", "selected": True}
        cases = []
        for username in (None, "", "mmuster1"):
            for target in (None, str(tests.TARGET_DIR)):
                for courses in ([], [ilias], [MOODLE_COURSE], [ilias, MOODLE_COURSE], [lenient],
                                [{**MOODLE_COURSE, "selected": False}], [{**ilias, "selected": False}, MOODLE_COURSE]):
                    for moodle, env in (({"enabled": False}, {}), ({"enabled": True}, {}), ({"enabled": False},
                                                                                            {"ORDO_MOODLE": "1"}),
                                        ({"enabled": True}, {"ORDO_MOODLE": "0"})):
                        cfg = {**base, "username": username, "targetDir": target, "courses": courses, "moodle": moodle}
                        cases.append({"config": str(CONFIG), "cfg": cfg, "env": env})
        r = subprocess.run(["node", "-e", self.NODE, str(tsq.REPO / "desktop/lib/setup.js"),
                            str(tsq.REPO / "desktop/lib/backend.js"), json.dumps(cases)],
                           capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        diffs = []
        for case, js in zip(cases, got):
            CONFIG.write_text(json.dumps(case["cfg"]))
            with mock.patch.dict(os.environ, case["env"]):
                py = session._precheck() is None
            if py != js:
                diffs.append((case["cfg"]["username"], case["cfg"]["targetDir"], case["cfg"]["courses"],
                              case["cfg"]["moodle"], case["env"], py, js))
        self.assertEqual(diffs, [])
        self.assertEqual(len(cases), 168)


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class GapFoldersInUseTest(unittest.TestCase):
    """foldersInUse in Python und JS gleich, auch mit leerem Ordner (zählt nicht) und nicht gesetztem Ordner."""

    def test_leerer_ordner(self) -> None:
        from studi_sync import sources
        from tests.test_sources import js_results

        courses = [{**MOODLE_COURSE, "folder": ""}, {**MOODLE_COURSE, "id": "mdl-87", "refId": "87", "folder": "B"},
                   {"id": "crs-1", "refId": "1", "folder": ""}, {"id": "crs-2", "refId": "2"}]
        cases = [{"fn": "foldersInUse", "args": [courses, source]} for source in ("ilias", "moodle")]
        self.assertEqual(js_results(cases), [sources.folders_in_use(courses, "ilias"), sources.folders_in_use(courses, "moodle")])
        self.assertEqual(js_results(cases), [["b"], []])


if __name__ == "__main__":
    unittest.main()

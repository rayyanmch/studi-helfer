"""Weiche Teil 2c (R28): Kurseinrichtung mit zwei Quellen, Mac (desktop/lib/setup.js, backend.js) und iPad
(appapi/files.py) rechnen gleich.

Jeder Fall läuft zweimal auf derselben Ausgangslage (Datenordner des Testgerüsts, eigener Uni-Ordner im Temp-Ordner):
einmal in Python, einmal in Node. Verglichen werden Rückgabe, config.json und Ordnerbaum; die Python-Seite prüft
außerdem das gewollte Verhalten. Ohne Moodle-Einträge bleibt alles wie vorher (Paritätstest mit echten Daten:
mobile/parity/run.sh).
"""

import tests  # noqa: I001  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE (test_harness verlangt das)

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from studi_sync.appapi import files
from studi_sync.common import CONFIG

REPO = Path(__file__).resolve().parents[3]
ACCOUNT = {"enabled": True, "url": "http://localhost:8360", "username": "student1", "login": "password"}

NODE = """
const [setupPath, backendPath, fn, arg] = process.argv.slice(1);
const setup = require(setupPath);
const backend = require(backendPath);
let out;
if (fn === "save") {
  const res = setup.saveSetup(JSON.parse(arg));
  out = res.ok ? { ok: true } : res;  // wie saveSetup in main.js
} else if (fn === "payload") {
  out = setup.coursesPayload(JSON.parse(arg));
} else if (fn === "layout") {
  out = backend.applyLayout();
} else if (fn === "modules") {
  const { modules, moduleOfCourse } = backend.currentModules();
  out = { modules: modules.map((m) => ({ id: m.id, name: m.name, parts: m.parts.map((p) => p.courseId) })),
          moduleOfCourse: Object.fromEntries(moduleOfCourse) };
}
process.stdout.write(JSON.stringify(out));
"""


def modules_py(_: Any = None) -> dict[str, Any]:
    built = files.current_modules()
    return {"modules": [{"id": m["id"], "name": m["name"], "parts": [p["courseId"] for p in m["parts"]]}
                        for m in built["modules"]], "moduleOfCourse": built["moduleOfCourse"]}


def tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.name != ".DS_Store")


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class SetupQuellenTest(unittest.TestCase):
    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.base = json.loads(saved)
        self.tmp = Path(tempfile.mkdtemp(prefix="setup-", dir=tests.TEST_ROOT))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def both(self, cfg: dict[str, Any], fn: str, arg: Any = None, uni: dict[str, str] | None = None,
             env: dict[str, str] | None = None) -> tuple[Any, dict[str, Any], list[str]]:
        """Fall in Python und Node; gibt (Rückgabe, config.json danach, Ordnerbaum) zurück und verlangt Gleichheit."""
        results = []
        for side in ("py", "node"):
            target = self.tmp / side / "Uni"
            if target.parent.exists():
                shutil.rmtree(target.parent)
            target.mkdir(parents=True)
            for rel, text in (uni or {}).items():
                (target / rel).parent.mkdir(parents=True, exist_ok=True)
                (target / rel).write_text(text)
            CONFIG.write_text(json.dumps({**self.base, **cfg, "targetDir": str(target)}))
            old_env = {k: os.environ.get(k) for k in (env or {})}
            os.environ.update(env or {})
            try:
                if side == "py":
                    out = {"save": files.save_setup, "payload": files.courses_payload,
                           "layout": lambda _=None: files.apply_layout(), "modules": modules_py}[fn](arg)
                else:
                    r = subprocess.run(["node", "-e", NODE, str(REPO / "desktop/lib/setup.js"),
                                        str(REPO / "desktop/lib/backend.js"), fn, json.dumps(arg)],
                                       capture_output=True, text=True, timeout=60, env=os.environ.copy())
                    self.assertEqual(r.returncode, 0, r.stderr)
                    out = json.loads(r.stdout)
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            after = json.loads(CONFIG.read_text())
            after["targetDir"] = "<UNI>"
            results.append((json.loads(json.dumps(out)), after, tree(target)))
        self.assertEqual(results[0], results[1], "Python und Node rechnen verschieden")
        return results[0]

    # ------------------------------------------------------------------ Speichern

    def test_ilias_speichern_laesst_moodle_stehen(self) -> None:
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "Analysis",
                  "folder": "Analysis", "selected": True}
        old_ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Alt", "folder": "Alt", "selected": True}
        incoming = [{"id": "crs-2", "kind": "crs", "refId": "2", "title": "[WS26/27] Analysis", "selected": True},
                    {"id": "mdl-90", "kind": "crs", "refId": "90", "title": "Fremd", "selected": True}]
        out, cfg, _ = self.both({"courses": [moodle, old_ilias]}, "save", {"courses": incoming})
        self.assertEqual(out, {"ok": True})
        ids = [c["id"] for c in cfg["courses"]]
        self.assertEqual(ids, ["crs-2", "mdl-86"])  # neue ILIAS-Liste vorn, Moodle unverändert dahinter
        self.assertEqual(cfg["courses"][1], moodle)
        # Ordner nie gleich dem Moodle-Ordner (Vergleich ohne Groß/klein wie auf APFS)
        self.assertNotEqual(cfg["courses"][0]["folder"].lower(), "analysis")

    def test_ilias_speichern_ohne_moodle_wie_vorher(self) -> None:
        """Ohne Moodle-Einträge: Ergebnis genau die gespeicherte ILIAS-Liste (keine fremden Einträge bleiben)."""
        incoming = [{"id": "crs-2", "kind": "crs", "refId": "2", "title": "Kurs", "selected": True},
                    {"id": "crs-3", "kind": "crs", "refId": "3", "title": "kurs", "selected": False},
                    {"id": "crs-007", "kind": "crs", "refId": "007", "title": "Null vorn", "selected": True}]
        out, cfg, _ = self.both({"courses": [{"id": "kaputt"}, {"id": "crs-9", "refId": "9", "title": "x"}]}, "save",
                                {"courses": incoming})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([(c["id"], c["folder"]) for c in cfg["courses"]],
                         [("crs-2", "Kurs"), ("crs-3", "kurs (3)"), ("crs-007", "Null vorn")])

    def test_moodle_speichern(self) -> None:
        lenient = {"id": "crs-007", "refId": "007", "title": "Alt", "folder": "Alt", "selected": True}
        ilias = [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs A", "folder": "Kurs A", "selected": True},
                 {"id": "crs-2", "kind": "crs", "refId": "2", "title": "[WS26/27] Mathematik I", "folder": "Mathe I/Lecture",
                  "semester": "current", "selected": True},
                 {"id": "crs-3", "kind": "crs", "refId": "3", "title": "[WS26/27] Mathematik I - Übung",
                  "folder": "Mathe I/Exercises", "semester": "current", "selected": True}, lenient]
        old_moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Weg", "folder": "Weg",
                      "selected": True}
        incoming = [
            {"id": "mdl-86", "refId": "86", "title": "Kurs A", "kind": "grp", "parent": "crs-1", "selected": True,
             "semester": "current", "videos": True},
            {"id": "mdl-90", "refId": 90, "title": "Mathe I", "selected": 1},  # über dem ILIAS-Ordner Mathe I/Lecture
            {"id": "mdl-91", "refId": "91", "title": "Kurs A (86)", "selected": False},  # Zusatz schon vergeben? nein
            {"id": "mdl-007", "refId": "007", "title": "Null vorn", "selected": True},
            {"id": "mdl-92", "refId": "93", "title": "Falsche refId", "selected": True},
            {"id": "crs-4", "refId": "4", "title": "ILIAS in Moodle", "selected": True},
        ]
        cfg_in = {"courses": [*ilias, old_moodle], "moodle": ACCOUNT}
        out, cfg, _ = self.both(cfg_in, "save", {"source": "moodle", "courses": incoming})
        self.assertEqual(out, {"ok": True})
        self.assertEqual(cfg["courses"][:4], ilias)  # ILIAS unverändert vorn, auch der lockere Eintrag
        moodle = cfg["courses"][4:]
        self.assertEqual([c["id"] for c in moodle], ["mdl-86", "mdl-90", "mdl-91"])
        self.assertEqual(moodle[0], {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86",
                                     "title": "Kurs A", "folder": "Kurs A (86)", "semester": "current",
                                     "parent": None, "selected": True})
        self.assertEqual(moodle[1]["folder"], "Mathe I (90)")
        self.assertEqual(moodle[1]["refId"], "90")
        self.assertIs(moodle[1]["selected"], True)
        self.assertEqual(moodle[2]["folder"], "Kurs A (86) (91)")  # derselbe Ordner wie mdl-86: Zusatz

    def test_moodle_speichern_braucht_schalter_und_konto(self) -> None:
        course = [{"id": "mdl-86", "refId": "86", "title": "A", "selected": True}]
        before = [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}]
        for cfg, env, expected in (
            ({"moodle": {**ACCOUNT, "enabled": False}}, {}, {"ok": False, "code": "invalid", "message": "Moodle is turned off."}),
            ({"moodle": ACCOUNT}, {"ORDO_MOODLE": "0"}, {"ok": False, "code": "invalid", "message": "Moodle is turned off."}),
            ({"moodle": {"enabled": True}}, {}, {"ok": False, "code": "not_logged_in",
                                                 "message": "You are not signed in to Moodle."}),
            ({"moodle": {**ACCOUNT, "token": "x"}}, {}, {"ok": False, "code": "not_logged_in",
                                                         "message": "You are not signed in to Moodle."}),
        ):
            with self.subTest(cfg=cfg, env=env):
                out, after, _ = self.both({**cfg, "courses": before}, "save", {"source": "moodle", "courses": course},
                                          env=env)
                self.assertEqual(out, expected)
                self.assertEqual(after["courses"], before)  # nichts geschrieben
        out, _, _ = self.both({"moodle": {**ACCOUNT, "enabled": False}, "courses": before}, "save",
                              {"source": "moodle", "courses": course}, env={"ORDO_MOODLE": "1"})
        self.assertEqual(out, {"ok": True})
        for bad in ("Moodle", "stud.ip", 5, False, ""):
            with self.subTest(source=bad):
                out, after, _ = self.both({"moodle": ACCOUNT, "courses": before}, "save", {"source": bad, "courses": []})
                self.assertEqual(out, {"ok": False, "code": "invalid", "message": "Invalid setup."})
                self.assertEqual(after["courses"], before)
        out, after, _ = self.both({"courses": before}, "save", {"source": None, "courses": []})
        self.assertEqual((out, after["courses"]), ({"ok": True}, []))  # null = ILIAS wie ohne Feld

    def test_kein_endloser_zusatz(self) -> None:
        """Gespeicherter Ordner unter einem bleibenden Ordner: Zusatz am letzten Teil führte nie heraus (Prüfer R28,
        Mac-Hauptprozess bzw. iPad-Schreibsperre hingen). Jetzt neuer Ordner aus dem Titel."""
        lenient = {"id": "crs-007", "refId": "007", "kind": "crs", "title": "Alt", "folder": "Mathe I/Lecture",
                   "selected": True}
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Mathe I",
                  "folder": "Mathe I", "selected": True}
        out, cfg, _ = self.both({"courses": [lenient, moodle], "moodle": ACCOUNT}, "save",
                                {"courses": [{**lenient, "title": "Alt"}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([(c["id"], c["folder"]) for c in cfg["courses"]], [("crs-007", "Alt"), ("mdl-5", "Mathe I")])
        # zweiter Auslöser: ungültiger Eintrag mit derselben Id als gespeicherter Ordner
        broken = {"id": "mdl-5", "refId": 5, "folder": "A/B", "selected": True}
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "A", "folder": "A", "selected": True}
        out, cfg, _ = self.both({"courses": [ilias, broken], "moodle": ACCOUNT}, "save",
                                {"source": "moodle", "courses": [{"id": "mdl-5", "refId": "5", "title": "A"}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([(c["id"], c["folder"]) for c in cfg["courses"]], [("crs-1", "A"), ("mdl-5", "A (5)")])

    def test_lockere_ilias_ordner_geschuetzt(self) -> None:
        """Moodle speichern meidet auch Ordner lockerer ILIAS-Einträge, die der Abruf weiter holt (Prüfer R28)."""
        lenient = {"id": "crs-007", "refId": "007", "kind": "crs", "title": "Alt", "folder": "Alt", "selected": True}
        nested = {"id": "crs-0", "refId": "0", "kind": "crs", "title": "Neu", "folder": "Mathe I/Lecture",
                  "selected": True}
        out, cfg, _ = self.both({"courses": [lenient, nested], "moodle": ACCOUNT}, "save", {"source": "moodle", "courses": [
            {"id": "mdl-5", "refId": "5", "title": "Alt", "selected": True},
            {"id": "mdl-6", "refId": "6", "title": "Mathe I", "selected": True}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([(c["id"], c["folder"]) for c in cfg["courses"]],
                         [("crs-007", "Alt"), ("crs-0", "Neu"), ("mdl-5", "Alt (5)"), ("mdl-6", "Mathe I (6)")])
        # („Neu“: crs-0 war noch nicht geladen, applyLayout gibt ihm danach den Modul-Ordner; beim Speichern lag er noch
        # in „Mathe I/Lecture“, deshalb bekam mdl-6 den Zusatz)

    def test_zusatz_nie_doppelt(self) -> None:
        """Auch der Name mit Zusatz wird geprüft: nie zwei Kurse in einem Ordner (Prüfer R28)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs A", "folder": "Kurs A", "selected": True}
        out, cfg, _ = self.both({"courses": [ilias], "moodle": ACCOUNT}, "save", {"source": "moodle", "courses": [
            {"id": "mdl-91", "refId": "91", "title": "Kurs A (86)", "selected": True},
            {"id": "mdl-86", "refId": "86", "title": "Kurs A", "selected": True}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Kurs A", "Kurs A (86)", "Kurs A (86, 2)"])
        # über die Quellen hinweg: Moodle-Ordner „Kurs“, ILIAS „Kurs (2)“ und „Kurs“ mit refId 2
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Kurs", "folder": "Kurs",
                  "selected": True}
        out, cfg, _ = self.both({"courses": [moodle], "moodle": ACCOUNT}, "save", {"courses": [
            {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs (2)", "selected": True},
            {"id": "crs-2", "kind": "crs", "refId": "2", "title": "Kurs", "selected": True}]})
        self.assertEqual([c["folder"] for c in cfg["courses"] if c["id"] != "mdl-5"], ["Kurs (2)", "Kurs (2, 2)"])
        # nur ILIAS: bisher landeten in diesem Sonderfall beide in „Kurs (2)“ (dieselbe Lücke wie oben, jetzt zu)
        out, cfg, _ = self.both({"courses": []}, "save", {"courses": [
            {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs (2)", "selected": False},
            {"id": "crs-9", "kind": "crs", "refId": "9", "title": "Kurs", "selected": False},
            {"id": "crs-2", "kind": "crs", "refId": "2", "title": "Kurs", "selected": False}]})
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Kurs (2)", "Kurs", "Kurs (2, 2)"])

    def test_moodle_eingabe_robust(self) -> None:
        """null in der Moodle-Liste wird übersprungen (Node warf vorher), Steuer- und Formatzeichen aus dem Titel."""
        out, cfg, _ = self.both({"courses": [], "moodle": ACCOUNT}, "save", {"source": "moodle", "courses": [
            None, 5, "mdl-1", {"id": "mdl-5", "refId": "5", "title": "Kurs\u0000A\u202eB\n", "selected": True}]})
        self.assertEqual(out, {"ok": True})
        self.assertEqual([(c["id"], c["title"], c["folder"]) for c in cfg["courses"]], [("mdl-5", "Kurs AB", "Kurs AB")])

    # ------------------------------------------------------------------ Kursliste

    def test_erste_einrichtung_zaehlt_nur_ilias(self) -> None:
        raw = [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Kurs", "semester": "current",
                "parent": None, "suggested": True},
               {"id": "crs-2", "kind": "crs", "refId": "2", "title": "[SoSe26] Alt", "semester": "past",
                "parent": None, "suggested": False}]
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "M", "folder": "M",
                  "selected": True}
        out, _, _ = self.both({"courses": [moodle]}, "payload", raw)
        self.assertEqual([c["selected"] for c in out["courses"]], [True, False])  # Vorschlag vorausgewählt
        for courses in ([moodle, {"id": "kaputt"}], [moodle, {"id": "crs-9", "refId": "9", "selected": False}]):
            out, _, _ = self.both({"courses": courses}, "payload", raw)
            self.assertEqual([c["selected"] for c in out["courses"]], [False, False])  # wie vorher: nicht erstmals

    # ------------------------------------------------------------------ Ordner

    def test_layout_verschmilzt_nicht_mit_moodle(self) -> None:
        """Gleichnamige Kurse: ILIAS bleibt in seinem Modul-Ordner, Moodle in seinem eigenen (vorher: beide in
        „Mathe I/Lecture“)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Mathematik I", "folder": "Mathe I",
                 "semester": "current", "selected": True}
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Mathematik I",
                  "folder": "Mathematik I", "semester": "current", "selected": True}
        uni = {"Mathe I/vl.pdf": "i", "Mathematik I/m.pdf": "m"}
        out, cfg, files_after = self.both({"courses": [ilias, moodle]}, "layout", uni=uni)
        self.assertEqual(out, {"ok": True, "moved": []})
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Mathe I", "Mathematik I"])
        self.assertEqual(files_after, ["Mathe I", "Mathe I/vl.pdf", "Mathematik I", "Mathematik I/m.pdf"])

    def test_layout_nie_in_einen_moodle_ordner(self) -> None:
        """Ein ILIAS-Kurs, dessen Modul-Ordner ein Moodle-Ordner ist (oder darüber/darin liegt), behält seinen Ordner."""
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Mathe I",
                  "folder": "Mathe I", "semester": "current", "selected": True}
        new = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Mathematik I",
               "folder": "Mathematik I", "semester": "current", "selected": True}  # noch nicht geladen
        loaded = {"id": "crs-2", "kind": "crs", "refId": "2", "title": "[WS26/27] BWL", "folder": "Alt BWL",
                  "semester": "current", "selected": True}  # geladen: wird wie vorher verschoben
        out, cfg, files_after = self.both({"courses": [new, loaded, moodle]}, "layout",
                                          uni={"Mathe I/m.pdf": "m", "Alt BWL/b.pdf": "b"})
        self.assertEqual(out["moved"], [{"from": "Alt BWL", "to": "BWL"}])
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Mathematik I", "BWL", "Mathe I"])
        self.assertIn("BWL/b.pdf", files_after)

    def test_layout_nie_unter_einen_moodle_ordner(self) -> None:
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Mathe I",
                  "folder": "Mathe I", "semester": "current", "selected": True}
        ilias = [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Mathematik I", "folder": "Alt1",
                  "semester": "current", "selected": True},
                 {"id": "crs-2", "kind": "crs", "refId": "2", "title": "[WS26/27] Mathematik I - Übung",
                  "folder": "Alt2", "semester": "current", "selected": True}]
        out, cfg, _ = self.both({"courses": [*ilias, moodle]}, "layout", uni={"Alt1/a.pdf": "a", "Mathe I/m.pdf": "m"})
        self.assertEqual(out, {"ok": True, "moved": []})  # Ziele „Mathe I/Lecture“, „Mathe I/Exercises“ lägen darunter
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Alt1", "Alt2", "Mathe I"])

    def test_module_getrennt_wie_layout(self) -> None:
        """Anzeige (currentModules) und Layout bilden dieselben ILIAS-Module; Moodle-Kurse eigene (Prüfer R28: sonst
        landete ein Umbenennen unter der Modul-Id der Anzeige und das Layout fand es nicht)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Mathematik I - Übung",
                 "folder": "Mathe I", "semester": "current", "selected": True}
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "Mathematik I",
                  "folder": "Mathematik I", "semester": "current", "selected": True}
        out, _, _ = self.both({"courses": [ilias, moodle]}, "modules")
        self.assertEqual([m["parts"] for m in out["modules"]], [["crs-1"], ["mdl-5"]])
        ilias_module = out["moduleOfCourse"]["crs-1"]
        self.assertNotEqual(ilias_module, out["moduleOfCourse"]["mdl-5"])
        # Umbenennen unter der Id aus der Anzeige wirkt im Layout
        out, cfg, files_after = self.both({"courses": [ilias, moodle], "modules": {ilias_module: {"name": "Analysis"}}},
                                          "layout", uni={"Mathe I/x.pdf": "x"})
        self.assertEqual(out["moved"], [{"from": "Mathe I", "to": "Analysis"}])
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Analysis", "Mathematik I"])
        out, _, _ = self.both({"courses": [ilias]}, "modules")  # ohne Moodle wie vorher
        self.assertEqual(out["moduleOfCourse"]["crs-1"], ilias_module)

    def test_layout_ohne_moodle_wie_vorher(self) -> None:
        ilias = [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Mathematik I", "folder": "M",
                  "semester": "current", "selected": True},
                 {"id": "crs-2", "kind": "crs", "refId": "2", "title": "[WS26/27] Mathematik I - Übung", "folder": "Ü",
                  "semester": "current", "selected": True}]
        out, cfg, _ = self.both({"courses": ilias}, "layout", uni={"M/a.pdf": "a"})
        self.assertEqual(out["moved"], [{"from": "M", "to": "Mathe I/Lecture"}])
        self.assertEqual([c["folder"] for c in cfg["courses"]], ["Mathe I/Lecture", "Mathe I/Exercises"])



class LoginQuellenTest(unittest.TestCase):
    """iPad-login (appapi/session.py): anderes ILIAS-Konto leert nur die ILIAS-Kurse. Der Mac (main.js) ruft dieselbe
    Regel `keptOnSave(cfg.courses, "ilias")` auf (Parität in test_sources)."""

    def test_kontowechsel_laesst_moodle_stehen(self) -> None:
        from unittest import mock

        from studi_sync.appapi import session

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        base = json.loads(saved)
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        moodle = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "M", "folder": "M",
                  "selected": True}
        for old_user, new_user, expected in (("alt", "neu", [moodle]), ("neu", "neu", [ilias, moodle]),
                                             (None, "neu", [ilias, moodle])):
            with self.subTest(old=old_user, new=new_user):
                CONFIG.write_text(json.dumps({**base, "username": old_user, "courses": [ilias, moodle]}))
                with mock.patch("studi_sync.ilias.login", return_value=None), \
                        mock.patch("studi_sync.appapi.session.is_ios", return_value=False):
                    self.assertEqual(session.login(new_user, "pw"), {"ok": True, "username": new_user})
                after = json.loads(CONFIG.read_text())
                self.assertEqual((after["username"], after["courses"]), (new_user, expected))


if __name__ == "__main__":
    unittest.main()

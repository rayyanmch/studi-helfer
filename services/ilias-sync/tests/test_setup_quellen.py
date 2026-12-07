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
(async () => {
let out;
if (fn === "files") {
  out = (await backend.listFiles()).map((m) => ({ id: m.id, iliasUrl: m.iliasUrl, lmsUrl: "lmsUrl" in m ? m.lmsUrl : "fehlt" }));
} else if (fn === "save") {
  const res = setup.saveSetup(JSON.parse(arg));
  out = res.ok ? { ok: true } : res;  // wie saveSetup in main.js
} else if (fn === "payload") {
  out = setup.coursesPayload(JSON.parse(arg));
} else if (fn === "layout") {
  out = backend.applyLayout();
} else if (fn === "payload_moodle") {
  out = setup.coursesPayload(JSON.parse(arg), "moodle");
} else if (fn === "login_apply") {
  out = setup.applyMoodleLogin(JSON.parse(arg));
} else if (fn === "logout_apply") {
  out = setup.applyMoodleLogout();
} else if (fn === "status") {
  const cfg = backend.loadConfig();
  out = { configured: setup.isConfigured(cfg), moodle: setup.moodleStatus(cfg) ?? null };
} else if (fn === "modules") {
  const { modules, moduleOfCourse } = backend.currentModules();
  out = { modules: modules.map((m) => ({ id: m.id, name: m.name, parts: m.parts.map((p) => p.courseId) })),
          moduleOfCourse: Object.fromEntries(moduleOfCourse) };
}
process.stdout.write(JSON.stringify(out));
})();
"""


def files_py(_: Any = None) -> list[dict[str, Any]]:
    return [{"id": m["id"], "iliasUrl": m["iliasUrl"], "lmsUrl": m.get("lmsUrl", "fehlt")} for m in files.get_files()]


def status_py(_: Any = None) -> dict[str, Any]:
    cfg = files.load_config()
    return {"configured": files.is_configured(cfg), "moodle": files.moodle_status(cfg)}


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
             env: dict[str, str] | None = None, data: dict[str, str] | None = None) -> tuple[Any, dict[str, Any], list[str]]:
        """Fall in Python und Node; gibt (Rückgabe, config.json danach, Ordnerbaum) zurück und verlangt Gleichheit.
        `data`: Dateien im Datenordner vorher; welche danach noch da sind, steht im Baum als „data:<Pfad>“."""
        results = []
        for side in ("py", "node"):
            for rel, text in (data or {}).items():
                (CONFIG.parent / rel).parent.mkdir(parents=True, exist_ok=True)
                (CONFIG.parent / rel).write_text(text)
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
                           "layout": lambda _=None: files.apply_layout(), "modules": modules_py,
                           "payload_moodle": lambda a: files.courses_payload(a, "moodle"),
                           "login_apply": files.apply_moodle_login, "logout_apply": lambda _=None: files.apply_moodle_logout(),
                           "status": status_py, "files": files_py}[fn](arg)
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
            left = [f"data:{rel}" for rel in (data or {}) if (CONFIG.parent / rel).exists()]
            for rel in data or {}:  # aufräumen, auch den Ordner (moodle-state/)
                target_file = CONFIG.parent / rel
                target_file.unlink(missing_ok=True)
                if target_file.parent != CONFIG.parent and target_file.parent.exists():
                    shutil.rmtree(target_file.parent)
            results.append((json.loads(json.dumps(out)), after, tree(target) + left))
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

    # ------------------------------------------------------------------ Moodle-Konto (R29)

    def test_moodle_anmelden_gleiches_konto(self) -> None:
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                  "selected": True}
        prev = {"enabled": False, "url": "http://localhost:8360", "username": "student1", "token": "geheim", "x": 1}
        state = {"moodle-state/mdl-86.json": "{}", "moodle-deadlines.json": "{}"}
        out, cfg, left = self.both({"courses": [moodle], "moodle": prev}, "login_apply",
                                   {"url": "http://localhost:8360", "username": "student1", "login": "password"}, data=state)
        self.assertEqual(out, {"ok": True, "url": "http://localhost:8360", "username": "student1", "cleared": False})
        self.assertEqual(cfg["courses"], [moodle])
        # Schalter wie vorher, nichts Unbekanntes und nie ein Geheimnis im Block
        self.assertEqual(cfg["moodle"], {"enabled": False, "url": "http://localhost:8360", "username": "student1",
                                         "login": "password"})
        self.assertEqual(sorted(x for x in left if x.startswith("data:")), ["data:moodle-deadlines.json",
                                                                             "data:moodle-state/mdl-86.json"])

    def test_moodle_anmelden_anderes_konto(self) -> None:
        """Andere Seite, anderes Konto oder kein bekanntes: Moodle-Kurse und Stand weg, ILIAS (auch locker) bleibt."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        lenient = {"id": "crs-007", "refId": "007", "folder": "Alt", "selected": True}
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                  "selected": True}
        account = {"url": "http://localhost:8360", "username": "student2", "login": "password"}
        state = {"moodle-state/mdl-86.json": "{}", "moodle-deadlines.json": "{}"}
        for prev in ({"enabled": True, "url": "http://localhost:8360", "username": "student1", "login": "password"},
                     {"enabled": True, "url": "http://127.0.0.1:8360", "username": "student2"}, {"enabled": True},
                     None, "kaputt"):
            with self.subTest(prev=prev):
                out, cfg, left = self.both({"username": "mmuster1", "courses": [ilias, moodle, lenient], "moodle": prev},
                                           "login_apply", account, data=state)
                self.assertEqual(out["cleared"], True)
                self.assertEqual(cfg["courses"], [ilias, lenient])
                self.assertEqual([x for x in left if x.startswith("data:")], [])
                expected = {"enabled": True} if isinstance(prev, dict) else {}
                self.assertEqual(cfg["moodle"], {**expected, **account})

    def test_moodle_anmelden_ohne_ilias_konto(self) -> None:
        """Nur Moodle (keine ILIAS-Kennung, z. B. nach ILIAS-Abmelden): gewählte ILIAS-Kurse werden abgewählt (Einträge
        und Ordner bleiben), sonst gälte Ordo als eingerichtet und jeder Abruf bräche ab (Prüfer 07.12.)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        lenient = {"id": "crs-007", "refId": "007", "folder": "Alt", "selected": True}
        off = {"id": "crs-2", "kind": "crs", "refId": "2", "title": "L", "folder": "L", "selected": False}
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                  "selected": True}
        account = {"url": "http://localhost:8360", "username": "student1", "login": "sso"}
        prev = {"enabled": True, **account}
        for username in (None, "", 7):
            with self.subTest(username=username):
                out, cfg, _ = self.both({"username": username, "courses": [ilias, lenient, off, moodle], "moodle": prev},
                                        "login_apply", account)
                self.assertEqual(out["cleared"], False)
                self.assertEqual(cfg["courses"], [{**ilias, "selected": False}, {**lenient, "selected": False}, off, moodle])

    def test_stand_kaputt_als_ordner(self) -> None:
        """Test der Tests R30: moodle-deadlines.json als Ordner → Node warf (EISDIR), Python löschte; jetzt beide."""
        out, cfg, left = self.both({"courses": [], "moodle": {"url": "x", "username": "y"}}, "login_apply",
                                   {"url": "http://localhost:8360", "username": "student1", "login": "password"},
                                   data={"moodle-deadlines.json/x": "{}"})
        self.assertEqual((out["ok"], out["cleared"]), (True, True))
        self.assertEqual([x for x in left if x.startswith("data:")], [])

    def test_moodle_abmelden(self) -> None:
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                  "selected": True}
        block = {"enabled": True, "url": "http://localhost:8360", "username": "student1", "login": "password", "x": 1}
        out, cfg, left = self.both({"courses": [moodle], "moodle": block}, "logout_apply",
                                   data={"moodle-state/mdl-86.json": "{}"})
        self.assertEqual(out, {"ok": True})
        self.assertEqual(cfg["moodle"], {"enabled": True, "url": "http://localhost:8360", "username": "student1"})
        self.assertEqual(cfg["courses"], [moodle])  # Kurse und Stand bleiben wie bei ILIAS
        self.assertIn("data:moodle-state/mdl-86.json", left)
        for odd in (None, "x", [1]):
            with self.subTest(block=odd):
                out, cfg, _ = self.both({"courses": [], "moodle": odd}, "logout_apply")
                self.assertEqual((out, cfg["moodle"]), ({"ok": True}, odd))

    def test_status_und_configured(self) -> None:
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        moodle = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                  "selected": True}
        signed_in = {"enabled": True, "url": "http://localhost:8360", "username": "student1", "login": "password"}
        signed_out = {"enabled": True, "url": "http://localhost:8360", "username": "student1"}
        for cfg, env, configured, moodle_out in (
            ({"courses": [ilias]}, {}, True, None),  # ohne Moodle wie vorher
            ({"courses": [{**ilias, "selected": False}]}, {}, False, None),
            ({"courses": [moodle]}, {}, False, None),  # Schalter aus: Moodle zählt nicht, kein Feld
            ({"courses": [moodle], "moodle": signed_in}, {}, True,
             {"signedIn": True, "url": "http://localhost:8360", "username": "student1", "login": "password"}),
            ({"courses": [moodle], "moodle": signed_out}, {}, True,
             {"signedIn": False, "url": "http://localhost:8360", "username": "student1", "login": None}),
            ({"courses": [moodle], "moodle": signed_in}, {"ORDO_MOODLE": "0"}, False, None),
            ({"courses": [], "moodle": {"enabled": False}}, {"ORDO_MOODLE": "1"}, False,
             {"signedIn": False, "url": None, "username": None, "login": None}),
            ({"courses": [None, "x", {"id": "kaputt", "selected": True}]}, {}, True, None),
        ):
            with self.subTest(cfg=cfg, env=env):
                out, _, _ = self.both(cfg, "status", env=env)
                self.assertEqual(out, {"configured": configured, "moodle": moodle_out})
        out, _, _ = self.both({"courses": [ilias], "targetDir": ""}, "status")
        self.assertIs(out["configured"], True)  # targetDir setzt both selbst; ohne Ordner prüft der Python-Test unten
        self.assertFalse(files.is_configured({"targetDir": "", "courses": [ilias]}))

    def test_moodle_kursliste_erste_einrichtung(self) -> None:
        raw = [{"id": "mdl-86", "kind": "crs", "refId": "86", "title": "Analysis", "semester": "current",
                "parent": None, "suggested": True, "source": "moodle"},
               {"id": "mdl-90", "kind": "crs", "refId": "90", "title": "Alt", "semester": "past",
                "parent": None, "suggested": False, "source": "moodle"}]
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        out, _, _ = self.both({"courses": [ilias]}, "payload_moodle", raw)
        self.assertEqual([c["selected"] for c in out["courses"]], [True, False])  # ILIAS zählt nicht
        saved = {"id": "mdl-90", "source": "moodle", "kind": "crs", "refId": "90", "title": "Alt", "folder": "Alt",
                 "selected": True}
        out, _, _ = self.both({"courses": [ilias, saved]}, "payload_moodle", raw)
        self.assertEqual([c["selected"] for c in out["courses"]], [False, True])  # gespeicherte Auswahl gilt
        self.assertEqual([m["parts"][0]["courseId"] for m in out["modules"]], ["mdl-86", "mdl-90"])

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

    def test_moodle_modul_ohne_ilias_link(self) -> None:
        """Skeptiker R30: mdl-98 bekam den Link auf das ILIAS-Objekt 98. Jetzt iliasUrl null und lmsUrl zur Moodle-Seite;
        ILIAS-Module unverändert (ohne Feld lmsUrl)."""
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] K", "folder": "K", "selected": True}
        moodle = {"id": "mdl-98", "source": "moodle", "kind": "crs", "refId": "98", "title": "M", "folder": "M",
                  "selected": True}
        for block, lms in (({**ACCOUNT}, "http://localhost:8360/course/view.php?id=98"), ({"enabled": True}, None),
                           ({"enabled": True, "url": "http://localhost:8360/my"}, None)):
            with self.subTest(block=block):
                out, _, _ = self.both({"courses": [ilias, moodle], "moodle": block}, "files",
                                      uni={"K/a.pdf": "a", "M/b.pdf": "b"})
                self.assertEqual(sorted(out, key=lambda m: m["id"]), sorted([
                    {"id": out[0]["id"], "iliasUrl": "https://www.ilias.uni-koeln.de/ilias/goto.php/crs/1", "lmsUrl": "fehlt"},
                    {"id": out[1]["id"], "iliasUrl": None, "lmsUrl": lms}], key=lambda m: m["id"]))

    def test_stand_als_symlink(self) -> None:
        """Prüfer R29 Punkt 9: moodle-state als Symlink → beide Seiten entfernen nur den Link, das Ziel bleibt."""
        target = self.tmp / "fremd"
        target.mkdir()
        (target / "wichtig.txt").write_text("x")
        link = CONFIG.parent / "moodle-state"
        for side in ("py", "node"):
            with self.subTest(side=side):
                link.symlink_to(target, target_is_directory=True)
                self.addCleanup(lambda: link.unlink() if link.is_symlink() else None)
                CONFIG.write_text(json.dumps({**self.base, "courses": [], "moodle": {"url": "x", "username": "y"}}))
                account = {"url": "http://localhost:8360", "username": "student1", "login": "password"}
                if side == "py":
                    files.apply_moodle_login(account)
                else:
                    r = subprocess.run(["node", "-e", NODE, str(REPO / "desktop/lib/setup.js"),
                                        str(REPO / "desktop/lib/backend.js"), "login_apply", json.dumps(account)],
                                       capture_output=True, text=True, timeout=60, env=os.environ.copy())
                    self.assertEqual(r.returncode, 0, r.stderr)
                self.assertFalse(link.is_symlink() or link.exists())
                self.assertTrue((target / "wichtig.txt").exists())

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



IPC_NODE = """
const [ipcPath, scenarioJson] = process.argv.slice(1);
const { createMoodleIpc } = require(ipcPath);
const sc = JSON.parse(scenarioJson);
const calls = [];
let asked = 0;
const ipc = createMoodleIpc({
  runHelper: async (packaged, args, opts) => {
    calls.push({ args, stdin: opts.stdin === undefined ? null : JSON.parse(opts.stdin) });
    return sc.helper[args[0]] ?? { type: "error", code: "x", message: "kein Ergebnis" };
  },
  isPackaged: () => false,
  isRunning: () => sc.running[Math.min(asked++, sc.running.length - 1)],
  env: sc.env,
});
ipc[sc.fn](...sc.args).then((out) => process.stdout.write(JSON.stringify({ out, calls })));
"""

ACCOUNT_A = {"url": "http://localhost:8360", "username": "student1", "login": "password"}


class MoodleIpcTest(unittest.TestCase):
    """Die Hüllen hinter window.studi.moodle* auf beiden Seiten (Prüfer R29): Mac desktop/lib/moodle-ipc.js mit
    nachgebautem Helfer, iPad appapi/session.py mit nachgebautem account-Modul. Gleiche Rückgabe, gleiche config.json,
    gleicher Schlüsselbund-Effekt; die Mac-Seite zeigt zusätzlich, was über stdin an den Helfer geht."""

    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.base = json.loads(saved)
        self.addCleanup(lambda: [tests.KEYRING.items.pop(k) for k in list(tests.KEYRING.items) if k[0] == "Ordo Moodle"])

    def node(self, cfg: dict[str, Any], fn: str, args: list[Any], helper: dict[str, Any], running: list[bool],
             env: dict[str, str] | None = None) -> tuple[Any, list[Any], dict[str, Any]]:
        CONFIG.write_text(json.dumps({**self.base, **cfg}))
        sc = {"fn": fn, "args": args, "helper": helper, "running": running, "env": env or {}}
        r = subprocess.run(["node", "-e", IPC_NODE, str(REPO / "desktop/lib/moodle-ipc.js"), json.dumps(sc)],
                           capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        return res["out"], res["calls"], json.loads(CONFIG.read_text())

    def ipad(self, cfg: dict[str, Any], fn: str, args: list[Any], login_result: Any, running: list[bool],
             env: dict[str, str] | None = None) -> tuple[Any, list[Any], dict[str, Any]]:
        """iPad-Gegenstück; account.login liefert login_result (oder wirft ihn als AppError), account.logout zeichnet auf."""
        from unittest import mock

        from studi_sync import appapi
        from studi_sync.common import AppError
        from studi_sync.moodle import account

        CONFIG.write_text(json.dumps({**self.base, **cfg}))
        logouts: list[Any] = []
        asked = {"n": 0}

        def active_job() -> Any:
            value = running[min(asked["n"], len(running) - 1)]
            asked["n"] += 1
            return object() if value else None

        def fake_login(*a: Any) -> Any:
            if isinstance(login_result, AppError):
                raise login_result
            return login_result

        with mock.patch.object(account, "login", side_effect=fake_login), \
                mock.patch.object(account, "logout", side_effect=lambda c: logouts.append([list(x) for x in c])), \
                mock.patch("studi_sync.appapi.session._active_job", side_effect=active_job), \
                mock.patch.dict(os.environ, env or {}):
            out = json.loads(appapi.call(fn, json.dumps(args)))
        return out, logouts, json.loads(CONFIG.read_text())

    def test_anmelden_faelle(self) -> None:
        from studi_sync.common import AppError

        on = {"enabled": True}
        moodle_course = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "A", "folder": "A",
                         "selected": True}
        old = {"enabled": True, "url": "http://localhost:8360", "username": "alt", "login": "password"}
        login_ok = {"type": "result", "ok": True, **ACCOUNT_A}
        logout_ok = {"type": "result", "ok": True}
        busy = {"ok": False, "code": "busy", "message": "Wait until Ordo has finished checking for new files."}
        cases = [
            # (Name, cfg, running, Helfer-Antwort, erwartete Rückgabe, erwartete Abmeldungen (Mac stdin), Moodle-Block danach)
            ("gleiches Konto", {"moodle": {**ACCOUNT_A, "enabled": True}, "courses": [moodle_course]}, [False],
             login_ok, {"ok": True, **{k: ACCOUNT_A[k] for k in ("url", "username")}, "cleared": False}, [],
             {"enabled": True, **ACCOUNT_A}),
            ("anderes Konto", {"moodle": old, "courses": [moodle_course]}, [False], login_ok,
             {"ok": True, "url": ACCOUNT_A["url"], "username": "student1", "cleared": True},
             [{"url": old["url"], "username": "alt", "only": True}], {"enabled": True, **ACCOUNT_A}),
            ("erstes Konto", {"moodle": on, "courses": []}, [False], login_ok,
             {"ok": True, "url": ACCOUNT_A["url"], "username": "student1", "cleared": True}, [],
             {"enabled": True, **ACCOUNT_A}),
            ("Abruf läuft schon", {"moodle": old, "courses": [moodle_course]}, [True], login_ok, busy, None, old),
            ("Abruf beginnt während der Anmeldung", {"moodle": old, "courses": [moodle_course]}, [False, True],
             login_ok, busy, [{"url": ACCOUNT_A["url"], "username": "student1", "only": True}], old),
            ("Abruf beginnt, gleiches Konto", {"moodle": {**ACCOUNT_A, "enabled": True}, "courses": [moodle_course]},
             [False, True], login_ok, {"ok": True, "url": ACCOUNT_A["url"], "username": "student1", "cleared": False},
             [], {"enabled": True, **ACCOUNT_A}),
            ("falsches Passwort", {"moodle": old, "courses": [moodle_course]}, [False],
             {"type": "error", "code": "wrong_password", "message": "Wrong username or password."},
             {"ok": False, "code": "wrong_password", "message": "Wrong username or password."}, [], old),
        ]
        for name, cfg, running, helper_res, expected, logouts, block in cases:
            with self.subTest(name):
                out, calls, after = self.node(cfg, "login", [ACCOUNT_A["url"], "student1", "geheimes-pw"],
                                              {"moodle-login": helper_res, "moodle-logout": logout_ok}, running)
                self.assertEqual(out, expected)
                self.assertEqual(after.get("moodle"), block)
                if logouts is None:
                    self.assertEqual(calls, [])  # nicht einmal angemeldet
                else:
                    self.assertEqual(calls[0], {"args": ["moodle-login"], "stdin": {
                        "url": ACCOUNT_A["url"], "username": "student1", "password": "geheimes-pw"}})
                    self.assertEqual([c["stdin"] for c in calls[1:]], logouts)
                    self.assertTrue(all("geheimes-pw" not in json.dumps(c["args"]) for c in calls))  # nie als Argument
                ipad_res = (AppError(helper_res["code"], helper_res["message"]) if helper_res["type"] == "error"
                            else {k: helper_res[k] for k in ("url", "username", "login")})
                out2, logouts2, after2 = self.ipad(cfg, "moodleLogin", [ACCOUNT_A["url"], "student1", "geheimes-pw"],
                                                   ipad_res, running)
                self.assertEqual(out2, expected)
                self.assertEqual(after2, after)  # gleiche config.json auf Mac und iPad
                self.assertEqual(logouts2, [[[x["url"], x["username"]]] for x in (logouts or [])])

    def test_schalter_aus_und_abmelden(self) -> None:
        off = {"moodle": {**ACCOUNT_A, "enabled": False}, "courses": []}
        turned_off = {"ok": False, "code": "invalid", "message": "Moodle is turned off."}
        for fn, ipad_fn, args in (("check", "moodleCheck", ["http://localhost:8360"]),
                                  ("login", "moodleLogin", [ACCOUNT_A["url"], "student1", "pw"]),
                                  ("courses", "moodleCourses", [])):
            with self.subTest(fn):
                out, calls, _ = self.node(off, fn, args, {}, [False])
                self.assertEqual((out, calls), (turned_off, []))
                out2, logouts2, _ = self.ipad(off, ipad_fn, args, {}, [False])
                self.assertEqual((out2, logouts2), (turned_off, []))
        # Abmelden geht auch mit Schalter aus (Mac: beide Konten über den Helfer, iPad: dieselben Kandidaten)
        out, calls, after = self.node(off, "logout", [], {"moodle-logout": {"type": "result", "ok": True}}, [False])
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls, [{"args": ["moodle-logout"], "stdin": {"url": ACCOUNT_A["url"], "username": "student1"}}])
        self.assertEqual(after["moodle"], {"enabled": False, "url": ACCOUNT_A["url"], "username": "student1"})
        out2, logouts2, after2 = self.ipad(off, "moodleLogout", [], {}, [False])
        self.assertEqual((out2, after2), (out, after))
        self.assertEqual(logouts2, [[[ACCOUNT_A["url"], "student1"], [ACCOUNT_A["url"], "student1"]]])
        # nicht während eines Abrufs (dessen stille Neuanmeldung legte den Schlüssel wieder an)
        busy = {"ok": False, "code": "busy", "message": "Wait until Ordo has finished checking for new files."}
        out, calls, after = self.node(off, "logout", [], {}, [True])
        self.assertEqual((out, calls, after["moodle"]), (busy, [], off["moodle"]))
        out2, logouts2, after2 = self.ipad(off, "moodleLogout", [], {}, [True])
        self.assertEqual((out2, logouts2, after2["moodle"]), (busy, [], off["moodle"]))

    def test_alter_schluessel_nicht_loeschbar(self) -> None:
        """Skeptiker R30: scheitert der Schlüsselbund beim Löschen des alten Kontos, gilt die Anmeldung trotzdem (iPad wie
        Mac; vorher antwortete das iPad „internal“, obwohl der neue Schlüssel schon gespeichert war)."""
        from unittest import mock

        import keyring.errors

        from studi_sync import appapi
        from studi_sync.moodle import account

        old = {"enabled": True, "url": "http://localhost:8360", "username": "alt", "login": "password"}
        CONFIG.write_text(json.dumps({**self.base, "moodle": old, "courses": []}))
        with mock.patch.object(account, "login", return_value=dict(ACCOUNT_A)), \
                mock.patch.object(account, "logout", side_effect=keyring.errors.KeyringError("gesperrt")), \
                mock.patch("studi_sync.appapi.session._active_job", return_value=None):
            out = json.loads(appapi.call("moodleLogin", json.dumps([ACCOUNT_A["url"], "student1", "pw"])))
        self.assertEqual(out, {"ok": True, "url": ACCOUNT_A["url"], "username": "student1", "cleared": True})
        self.assertEqual(json.loads(CONFIG.read_text())["moodle"], {"enabled": True, **ACCOUNT_A})
        out, calls, after = self.node({"moodle": old, "courses": []}, "login", [ACCOUNT_A["url"], "student1", "pw"],
                                      {"moodle-login": {"type": "result", "ok": True, **ACCOUNT_A},
                                       "moodle-logout": {"type": "error", "code": "keychain", "message": "x"}}, [False])
        self.assertEqual(out, {"ok": True, "url": ACCOUNT_A["url"], "username": "student1", "cleared": True})
        self.assertEqual(after["moodle"], {"enabled": True, **ACCOUNT_A})

    def test_kein_text_als_adresse(self) -> None:
        on = {"moodle": {"enabled": True}, "courses": []}
        out, calls, _ = self.node(on, "check", [5], {}, [False])
        self.assertEqual((out["code"], calls), ("invalid", []))
        out, calls, _ = self.node(on, "check", ["\ufeff"], {"moodle-check": {"type": "error", "code": "invalid",
                                                                              "message": "x"}}, [False])
        self.assertEqual(calls, [{"args": ["moodle-check"], "stdin": {"url": "\ufeff"}}])  # Prüfung im Helfer
        from studi_sync.common import AppError
        from studi_sync.moodle import account

        # Mac und iPad prüfen die Eingabe beide in account.check (Python), also gleich (Prüfer R29: vorher JS-trim/-length)
        for bad in ("   ", "\t\n", "https://" + "a" * 2000, 5, None):
            with self.subTest(url=bad), self.assertRaises(AppError) as cm:
                account.check(bad)
            self.assertEqual(cm.exception.code, "invalid")

    def test_nur_genanntes_konto_abmelden(self) -> None:
        """Helfer moodle-logout mit „only“: löscht nur das genannte Konto, nicht das aus config.json."""
        from tests.test_moodle_commands import Helper

        h = Helper("only-r29", moodle={**ACCOUNT_A, "enabled": True})
        h.keyring_file.write_text(json.dumps({"student1@localhost:8360": "{}", "alt@localhost:8360": "{}"}))
        rc, out, _ = h.run("moodle-logout", {"url": ACCOUNT_A["url"], "username": "alt", "only": True})
        self.assertEqual((rc, out, sorted(h.keyring())), (0, {"type": "result", "ok": True}, ["student1@localhost:8360"]))
        rc, out, _ = h.run("moodle-logout", {"url": ACCOUNT_A["url"], "username": "alt", "only": "ja"})  # nur true
        self.assertEqual((rc, sorted(h.keyring())), (0, []))


class IpadMoodleLiveTest(unittest.TestCase):
    """iPad-Schnittstelle (appapi.call, wie die native Schicht) gegen das Test-Moodle: prüfen, anmelden, Kursliste,
    Moodle-Auswahl speichern, Status, abmelden, wieder anmelden. Schlüsselbund im Speicher (Testgerüst)."""

    PASSWORD = "ordo-test-PW-1"  # Dummy-Passwort des Test-Moodles (README „Test-Moodle“), nie ein echtes Konto

    def call(self, method: str, *args: Any) -> Any:
        from studi_sync import appapi

        return json.loads(appapi.call(method, json.dumps(list(args))))

    def test_ablauf(self) -> None:
        url = tests.moodle_url(self)
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.addCleanup(lambda: [tests.KEYRING.items.pop(k) for k in list(tests.KEYRING.items) if k[0] == "Ordo Moodle"])
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "folder": "K", "selected": True}
        base = {**json.loads(saved), "targetDir": str(tests.TARGET_DIR), "courses": [ilias]}
        CONFIG.write_text(json.dumps(base))
        self.assertEqual(self.call("moodleCheck", url), {"ok": False, "code": "invalid", "message": "Moodle is turned off."})
        self.assertEqual(self.call("moodleLogin", url, "student1", self.PASSWORD)["code"], "invalid")
        CONFIG.write_text(json.dumps({**base, "moodle": {"enabled": True}}))
        check = self.call("moodleCheck", url)
        self.assertEqual((check["ok"], check["url"], check["login"]), (True, url, "password"))
        self.assertEqual(self.call("moodleCourses")["code"], "not_logged_in")
        wrong = self.call("moodleLogin", url, "student1", "falsch")
        self.assertEqual((wrong["ok"], wrong["code"]), (False, "wrong_password"))
        self.assertEqual(self.call("moodleLogin", url, "student1", self.PASSWORD),
                         {"ok": True, "url": url, "username": "student1", "cleared": True})
        status = self.call("getStatus")
        self.assertEqual(status["moodle"], {"signedIn": True, "url": url, "username": "student1", "login": "password"})
        listed = self.call("moodleCourses")
        self.assertTrue(listed["ok"], listed)
        ids = [c["id"] for c in listed["courses"]]
        self.assertTrue(ids and all(i.startswith("mdl-") for i in ids), ids)
        self.assertEqual([c["selected"] for c in listed["courses"]], [c["suggested"] for c in listed["courses"]])
        pick = [{**c, "selected": True} for c in listed["courses"][:2]]
        self.assertEqual(self.call("saveSetup", {"source": "moodle", "courses": pick}), {"ok": True})
        cfg = json.loads(CONFIG.read_text())
        self.assertEqual([c["id"] for c in cfg["courses"]], ["crs-1"] + [c["id"] for c in pick])
        self.assertNotIn("token", json.dumps(cfg))  # nie ein Geheimnis in config.json
        self.assertNotIn(self.PASSWORD, CONFIG.read_text())
        self.assertEqual(self.call("moodleLogout"), {"ok": True})
        self.assertEqual([k for k in tests.KEYRING.items if k[0] == "Ordo Moodle"], [])
        status = self.call("getStatus")
        self.assertEqual(status["moodle"], {"signedIn": False, "url": url, "username": "student1", "login": None})
        self.assertEqual(self.call("moodleCourses")["code"], "not_logged_in")
        self.assertEqual(len(json.loads(CONFIG.read_text())["courses"]), 3)  # Kurse bleiben
        again = self.call("moodleLogin", url, "student1", self.PASSWORD)
        self.assertEqual((again["ok"], again["cleared"]), (True, False))  # dasselbe Konto: Auswahl bleibt
        self.assertEqual(len(json.loads(CONFIG.read_text())["courses"]), 3)
        self.assertEqual(self.call("moodleLogout"), {"ok": True})


if __name__ == "__main__":
    unittest.main()

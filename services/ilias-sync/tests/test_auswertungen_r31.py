import tests  # noqa: F401  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE (test_harness verlangt das)

"""M3-Rest (R31): Auswertungen nach dem Abruf nur für aktive Kurse, Blatt-Fristen aus Dateien einer Moodle-Aufgabe
fallen weg (die Moodle-Frist gilt, auch mit anderem Datum). Dass Mac (backend.js) und iPad (appapi/deadlines.py) bei
den Fristen gleich rechnen, prüfen `FristenTest.test_node_gleich` und `test_nfd_pfad` hier; ohne Moodle-Stand rechnet
der Paritätstest mit echten Daten wie bisher."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from studi_sync import orga, pdfshape, sheets, sources, textindex
from studi_sync.common import CONFIG

REPO = Path(__file__).resolve().parents[3]
SNAPSHOT_CONFIG = tests.DEV_DIR / "data-snapshot" / "config.json"

ILIAS = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "Kurs", "folder": "ILIAS Kurs", "selected": True}
LENIENT = {"id": "crs-007", "refId": 7, "title": "Alt", "folder": "Alt", "selected": 1}  # heute dabei, bleibt dabei
MOODLE = {"id": "mdl-5", "source": "moodle", "kind": "crs", "refId": "5", "title": "M", "folder": "Moodle Kurs",
          "selected": True}


class ActiveCoursesTest(unittest.TestCase):
    def test_regel(self) -> None:
        off_ = {"id": "crs-2", "refId": "2", "folder": "Aus", "selected": False}
        bad_moodle = {"id": "mdl-007", "refId": "007", "folder": "X", "selected": True}  # ungültig: nie
        truthy_moodle = {**MOODLE, "id": "mdl-6", "refId": "6", "selected": 1}  # Moodle nur mit selected true
        courses = [ILIAS, MOODLE, LENIENT, off_, bad_moodle, truthy_moodle, "kaputt", None]
        self.assertEqual(sources.active_courses({"courses": courses}, {}), [ILIAS, LENIENT])
        self.assertEqual(sources.active_courses({"courses": courses, "moodle": {"enabled": True}}, {}),
                         [ILIAS, MOODLE, LENIENT])
        self.assertEqual(sources.active_courses({"courses": courses}, {"ORDO_MOODLE": "1"}), [ILIAS, MOODLE, LENIENT])
        self.assertEqual(sources.active_courses({"courses": courses, "moodle": {"enabled": True}}, {"ORDO_MOODLE": "0"}),
                         [ILIAS, LENIENT])
        for bad in ({}, {"courses": None}, {"courses": "x"}, None, []):
            self.assertEqual(sources.active_courses(bad, {}), [])

    def test_ohne_moodle_wie_vorher(self) -> None:
        """Ohne Moodle-Einträge genau die alte Auswahl (`selected` wahr), auch mit Rayyans echter Konfiguration."""
        courses = [ILIAS, LENIENT, {"id": "grp-3", "selected": "ja"}, {"id": "crs-4", "selected": 0}, {"selected": True}]
        self.assertEqual(sources.active_courses({"courses": courses}, {"ORDO_MOODLE": "1"}),
                         [c for c in courses if c.get("selected")])
        if not SNAPSHOT_CONFIG.is_file():
            if tests.DEV_DIR.is_dir():
                self.fail(f"Momentaufnahme fehlt: {SNAPSHOT_CONFIG}")
            self.skipTest("keine Momentaufnahme")
        cfg = json.loads(SNAPSHOT_CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(sources.active_courses(cfg, {}), [c for c in cfg["courses"] if c.get("selected")])


class AuswertungenTest(unittest.TestCase):
    """Die vier Auswertungen lesen einen Moodle-Ordner nur mit Schalter an; ILIAS-Ordner wie bisher."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="auswertung-", dir=tests.TEST_ROOT))
        self.addCleanup(shutil.rmtree, self.root, True)
        for folder in ("ILIAS Kurs", "Moodle Kurs"):
            (self.root / folder / "Woche 1").mkdir(parents=True)
            (self.root / folder / "Woche 1" / "Orga_Kurs.pdf").write_bytes(b"%PDF-1.4\n")
            (self.root / folder / "Woche 1" / "Blatt05.pdf").write_bytes(b"%PDF-1.4\n")

    def folders(self, cfg: dict[str, Any], env: dict[str, str]) -> dict[str, set[str]]:
        with mock.patch.dict(os.environ, env):
            return {
                "sheets": {p.relative_to(self.root).parts[0] for _, p in sheets.candidates(cfg)},
                "orga": {p.relative_to(self.root).parts[0] for _, p in orga.candidates(cfg)},
                "pdfshape": {p.relative_to(self.root).parts[0] for p in pdfshape.course_pdfs(cfg)},
                "textindex": {root.name for _, _, root in textindex.course_roots(cfg)},
            }

    def test_moodle_nur_mit_schalter(self) -> None:
        cfg = {"targetDir": str(self.root), "courses": [ILIAS, MOODLE]}
        only_ilias = {"ILIAS Kurs"}
        both = {"ILIAS Kurs", "Moodle Kurs"}
        self.assertEqual(self.folders(cfg, {}), dict.fromkeys(("sheets", "orga", "pdfshape", "textindex"), only_ilias))
        on = {**cfg, "moodle": {"enabled": True}}
        self.assertEqual(self.folders(on, {}), dict.fromkeys(("sheets", "orga", "pdfshape", "textindex"), both))
        self.assertEqual(self.folders(cfg, {"ORDO_MOODLE": "1"}),
                         dict.fromkeys(("sheets", "orga", "pdfshape", "textindex"), both))
        self.assertEqual(self.folders(on, {"ORDO_MOODLE": "0"}),
                         dict.fromkeys(("sheets", "orga", "pdfshape", "textindex"), only_ilias))


ACCOUNT = {"enabled": True, "url": "http://localhost:8360", "username": "student1", "login": "password"}
FILES = ("sheet-deadlines.json", "moodle-deadlines.json", "deadlines.json", "deadlines-done.json", "calendar-events.json",
         "custom-events.json", "ai-deadlines.json", "reminders-sent.json")


def moodle_deadline(cmid: int, title: str, date: str, time: str = "by 12:00", course: str = "mdl-98") -> dict[str, Any]:
    return {"id": f"{course}|{title.lower()}|{date}", "courseId": course, "title": title, "date": date, "time": time,
            "kind": "abgabe", "category": "exercise", "source": "Moodle", "start": f"{date}T12:00:00+01:00",
            "url": f"http://localhost:8360/mod/assign/view.php?id={cmid}", "location": None, "submitted": False}


def sheet_deadline(path: str, title: str, date: str, course: str = "mdl-98") -> dict[str, Any]:
    return {"id": f"{course}|{title.lower()}|{date}", "courseId": course, "title": title, "date": date,
            "time": "by 10:00", "kind": "abgabe", "category": "sheet", "source": f"Exercise sheet: {Path(path).name}",
            "start": f"{date}T10:00:00", "url": None, "location": None, "file": path, "evidence": "Abgabe bis …"}


class FristenTest(unittest.TestCase):
    """getDeadlines: Blatt-Fristen aus Dateien einer Moodle-Aufgabe fallen weg, die Moodle-Frist bekommt das Blatt."""

    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        self.base = json.loads(saved)
        self.target = Path(tempfile.mkdtemp(prefix="fristen-", dir=tests.TEST_ROOT))
        self.addCleanup(shutil.rmtree, self.target, True)
        self.data = CONFIG.parent
        self.addCleanup(self.clean)
        self.clean()

    def clean(self) -> None:
        for name in FILES:
            (self.data / name).unlink(missing_ok=True)
        shutil.rmtree(self.data / "moodle-state", ignore_errors=True)

    def prepare(self, folder: str = "AlgoDat") -> dict[str, Any]:
        course = {"id": "mdl-98", "source": "moodle", "kind": "crs", "refId": "98", "title": "AlgoDat", "folder": folder,
                  "selected": True}
        ilias = {"id": "crs-1", "kind": "crs", "refId": "1", "title": "[WS26/27] Kurs", "folder": "Kurs", "selected": True}
        CONFIG.write_text(json.dumps({**self.base, "targetDir": str(self.target), "courses": [ilias, course],
                                      "moodle": ACCOUNT}))
        state = {"version": 1, "course": 98, "sections": {}, "modules": {}, "files": [
            {"cmid": 850, "filepath": "/", "filename": "Blatt05.pdf", "path": "16. November - 22. November/Blatt05.pdf"},
            {"cmid": 847, "filepath": "/", "filename": "Blatt03.pdf", "path": "2. November - 8. November/Blatt03.pdf"},
            {"cmid": 853, "filepath": "/", "filename": "Blatt07.pdf", "path": "Woche 7/Blatt07.pdf"},
            {"cmid": 842, "filepath": "/", "filename": "Folien.pdf", "path": "Woche 1/Folien.pdf"},
        ]}
        (self.data / "moodle-state").mkdir(exist_ok=True)
        (self.data / "moodle-state" / "mdl-98.json").write_text(json.dumps(state))
        (self.data / "moodle-deadlines.json").write_text(json.dumps({"updatedAt": 1, "problems": [], "deadlines": [
            moodle_deadline(850, "Übungsblatt 5", "2026-12-23"),  # verlängert: Blatt sagt 21.12.
            moodle_deadline(847, "Übungsblatt 3", "2026-12-07", "by 10:00"),
            # Blatt 7 hat in Moodle keine Frist (keine Moodle-Frist zu cmid 853) → Blatt-Frist bleibt
        ]}))
        root = self.target / folder
        (self.data / "sheet-deadlines.json").write_text(json.dumps({"updatedAt": 1, "deadlines": [
            sheet_deadline(str(root / "16. November - 22. November/Blatt05.pdf"), "Submit Blatt05", "2026-12-21"),
            sheet_deadline(str(root / "2. November - 8. November/Blatt03.pdf"), "Submit Blatt03", "2026-12-07"),
            sheet_deadline(str(root / "Woche 7/Blatt07.pdf"), "Submit Blatt07", "2027-01-11"),
            sheet_deadline(str(root / "Woche 1/Folien.pdf"), "Submit Projekt", "2027-01-20"),  # keine Aufgabe
            sheet_deadline(str(self.target / "Kurs/Blatt05.pdf"), "Submit Blatt05", "2026-12-21", "crs-1"),  # ILIAS
        ]}))
        return course

    def python(self) -> list[dict[str, Any]]:
        from studi_sync.appapi import deadlines as app

        return app.get_deadlines()["deadlines"]

    def node(self) -> list[dict[str, Any]]:
        script = "process.stdout.write(JSON.stringify(require(process.argv[1]).getDeadlines().deadlines))"
        r = subprocess.run(["node", "-e", script, str(REPO / "desktop/lib/backend.js")], capture_output=True, text=True,
                           timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def check(self, entries: list[dict[str, Any]]) -> None:
        sheet_titles = sorted((d["courseId"], d["title"]) for d in entries if d.get("category") == "sheet")
        self.assertEqual(sheet_titles, [("crs-1", "Submit Blatt05"), ("mdl-98", "Submit Blatt07"),
                                        ("mdl-98", "Submit Projekt")])
        by_title = {d["title"]: d for d in entries if d.get("category") == "exercise"}
        root = self.target / "AlgoDat"
        # die Moodle-Frist bekommt das Blatt („Open the sheet“), auch bei anderem Datum
        self.assertEqual(by_title["Übungsblatt 5"].get("file"), str(root / "16. November - 22. November/Blatt05.pdf"))
        self.assertEqual(by_title["Übungsblatt 3"].get("file"), str(root / "2. November - 8. November/Blatt03.pdf"))
        self.assertEqual(by_title["Übungsblatt 5"]["date"], "2026-12-23")

    def test_python(self) -> None:
        self.prepare()
        self.check(self.python())

    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_node_gleich(self) -> None:
        self.prepare()
        got_js = self.node()
        self.check(got_js)
        self.assertEqual(got_js, json.loads(json.dumps(self.python())))

    def test_ohne_moodle_stand_bleibt_alles(self) -> None:
        """Ohne moodle-state (z. B. vor dem ersten Abruf) kennt Ordo die Dateien der Aufgaben nicht: nichts fällt weg
        außer der gleichtägigen Kopie (alte Regel)."""
        self.prepare()
        shutil.rmtree(self.data / "moodle-state")
        titles = sorted(d["title"] for d in self.python() if d.get("category") == "sheet")
        self.assertEqual(titles, ["Submit Blatt05", "Submit Blatt05", "Submit Blatt07", "Submit Projekt"])

    def test_nfd_pfad(self) -> None:
        """Pfade auf der Platte können NFD sein (macOS), der Stand NFC: Vergleich in NFC."""
        import unicodedata

        self.prepare(folder="Übung")
        data = json.loads((self.data / "sheet-deadlines.json").read_text())
        for d in data["deadlines"]:
            d["file"] = unicodedata.normalize("NFD", d["file"])
        (self.data / "sheet-deadlines.json").write_text(json.dumps(data))
        titles = sorted(d["title"] for d in self.python() if d.get("category") == "sheet" and d["courseId"] == "mdl-98")
        self.assertEqual(titles, ["Submit Blatt07", "Submit Projekt"])
        # und umgekehrt: Blatt-Pfade NFC, Stand mit NFD-Abschnitt („Woche ü“)
        state_file = self.data / "moodle-state" / "mdl-98.json"
        state = json.loads(state_file.read_text())
        for f in state["files"]:
            f["path"] = unicodedata.normalize("NFD", "Übung " + f["path"])
        state_file.write_text(json.dumps(state))
        for d in data["deadlines"]:
            if d["courseId"] == "mdl-98":
                rel = Path(unicodedata.normalize("NFC", d["file"])).relative_to(self.target / "Übung")
                d["file"] = str(self.target / "Übung" / ("Übung " + str(rel)))
        (self.data / "sheet-deadlines.json").write_text(json.dumps(data))
        titles = sorted(d["title"] for d in self.python() if d.get("category") == "sheet" and d["courseId"] == "mdl-98")
        self.assertEqual(titles, ["Submit Blatt07", "Submit Projekt"])
        if shutil.which("node"):  # Mac rechnet gleich (NFC auf beiden Seiten)
            self.assertEqual(self.node(), json.loads(json.dumps(self.python())))


class FristenFaelleTest(FristenTest):
    """Prüfer R31: Kopie mit gleichem Inhalt, mehrere Fristen in einer Datei, falsche Datei aus der alten Regel,
    kaputte Pfade und Kurs-Ids, Kurs ohne `folder`. Jeder Fall in Python und (wenn da) Node gleich."""

    def both_sides(self) -> list[dict[str, Any]]:
        py = self.python()
        if shutil.which("node"):
            self.assertEqual(self.node(), json.loads(json.dumps(py)))
        return py

    def write(self, name: str, data: Any) -> None:
        (self.data / name).write_text(json.dumps(data))

    def sheets_of(self, entries: list[dict[str, Any]], course: str = "mdl-98") -> list[tuple[str, str]]:
        return sorted((d["title"], d["date"]) for d in entries if d.get("category") == "sheet" and d["courseId"] == course)

    def test_kopie_mit_gleichem_inhalt(self) -> None:
        """Dieselbe PDF als Datei-Aktivität (cmid 900) und als Anhang der Aufgabe (850); sheets.py wertet nur eine
        aus (gleiche Bytes), und zwar die Datei-Aktivität: die Frist fällt trotzdem weg."""
        self.prepare()
        root = self.target / "AlgoDat"
        (root / "Woche 5").mkdir(parents=True)
        (root / "Woche 5" / "Blatt05.pdf").write_bytes(b"%PDF Blatt 5")
        (root / "Woche 5" / "Blatt05 (850).pdf").write_bytes(b"%PDF Blatt 5")
        (root / "Woche 5" / "Anderes.pdf").write_bytes(b"%PDF Blatt 6")  # gleiche Größe, anderer Inhalt
        state = json.loads((self.data / "moodle-state" / "mdl-98.json").read_text())
        state["files"] = [{"cmid": 900, "filepath": "/", "filename": "Blatt05.pdf", "path": "Woche 5/Blatt05.pdf"},
                          {"cmid": 850, "filepath": "/", "filename": "Blatt05.pdf", "path": "Woche 5/Blatt05 (850).pdf"},
                          {"cmid": 901, "filepath": "/", "filename": "Anderes.pdf", "path": "Woche 5/Anderes.pdf"}]
        self.write("moodle-state/mdl-98.json", state)
        self.write("sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            sheet_deadline(str(root / "Woche 5/Blatt05.pdf"), "Submit Blatt05", "2026-12-21"),
            sheet_deadline(str(root / "Woche 5/Anderes.pdf"), "Submit Anderes", "2026-12-22")]})
        entries = self.both_sides()
        self.assertEqual(self.sheets_of(entries), [("Submit Anderes", "2026-12-22")])
        moodle5 = next(d for d in entries if d["title"] == "Übungsblatt 5")
        self.assertEqual(moodle5["file"], str(root / "Woche 5/Blatt05.pdf"))

    def test_mehrere_fristen_in_einer_datei(self) -> None:
        """Aus der Datei einer Aufgabe fällt nur die Abgabe weg, die der Moodle-Frist am nächsten liegt; Testat und
        weitere Abgaben (Zwischenbericht) bleiben."""
        self.prepare()
        blatt = str(self.target / "AlgoDat" / "16. November - 22. November/Blatt05.pdf")
        # Testat am Tag der Moodle-Frist (näher als jede Abgabe): bleibt, weil Moodle nur die Abgabe kennt
        testat = {**sheet_deadline(blatt, "Exam: Testat Blatt 5", "2026-12-23"), "kind": "klausur"}
        self.write("sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            sheet_deadline(blatt, "Submit Zwischenbericht", "2026-12-01"),
            sheet_deadline(blatt, "Submit Blatt05", "2026-12-21"),
            sheet_deadline(blatt, "Submit Endfassung", "2027-01-15"),
            testat]})
        entries = self.both_sides()
        self.assertEqual(self.sheets_of(entries), [("Exam: Testat Blatt 5", "2026-12-23"),
                                                   ("Submit Endfassung", "2027-01-15"),
                                                   ("Submit Zwischenbericht", "2026-12-01")])

    def test_gleich_weit_die_fruehere(self) -> None:
        """Skeptiker R33: Zwei Abgaben aus der Aufgaben-Datei gleich weit von der Moodle-Frist (23.12.): die frühere
        (21.12.) fällt weg, die spätere (25.12.) bleibt – in beiden Reihenfolgen der Blatt-Liste."""
        self.prepare()
        blatt = str(self.target / "AlgoDat" / "16. November - 22. November/Blatt05.pdf")
        for order in ((("Submit Erst", "2026-12-21"), ("Submit Spaet", "2026-12-25")),
                      (("Submit Spaet", "2026-12-25"), ("Submit Erst", "2026-12-21"))):
            with self.subTest(order=order):
                self.write("sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
                    sheet_deadline(blatt, title, date) for title, date in order]})
                self.assertEqual(self.sheets_of(self.both_sides()), [("Submit Spaet", "2026-12-25")])

    def test_eigenes_blatt_gewinnt_gegen_alte_regel(self) -> None:
        """Gleichtägige Blatt-Frist mit derselben Nummer aus einer anderen PDF setzte über die alte Regel zuerst ihre
        Datei; „Open the sheet“ öffnet jetzt das Blatt der Aufgabe."""
        self.prepare()
        root = self.target / "AlgoDat"
        orga = sheet_deadline(str(root / "Orga/Orga.pdf"), "Abgabe Übungsblatt 5", "2026-12-23")
        self.write("sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            orga, sheet_deadline(str(root / "16. November - 22. November/Blatt05.pdf"), "Submit Blatt05", "2026-12-21")]})
        entries = self.both_sides()
        moodle5 = next(d for d in entries if d["title"] == "Übungsblatt 5")
        self.assertEqual(moodle5["file"], str(root / "16. November - 22. November/Blatt05.pdf"))
        self.assertEqual(self.sheets_of(entries), [])

    def test_kaputte_pfade_und_ids(self) -> None:
        """Gemerkter Pfad mit „..“ trifft nie eine Datei außerhalb des Kursordners (hier eine ILIAS-Frist); eine kaputte
        Kurs-Id lässt die Übersicht nicht leer (vorher: ValueError in Python)."""
        self.prepare()
        state = json.loads((self.data / "moodle-state" / "mdl-98.json").read_text())
        state["files"] = [{"cmid": 850, "filepath": "/", "filename": "Blatt05.pdf", "path": "../Kurs/Blatt05.pdf"},
                          # löst sich zum echten Blatt auf, ist aber kein gültiger gemerkter Pfad → nie benutzen
                          {"cmid": 850, "filepath": "/", "filename": "Blatt05.pdf",
                           "path": "x/../16. November - 22. November/Blatt05.pdf"},
                          {"cmid": 850, "filepath": "/", "filename": "x.pdf", "path": "/abs/x.pdf"},
                          {"cmid": 850, "filepath": "/", "filename": "y.pdf", "path": "a//y.pdf"},
                          {"cmid": True, "filepath": "/", "filename": "z.pdf", "path": "z.pdf"}]
        self.write("moodle-state/mdl-98.json", state)
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"].append({**moodle_deadline(851, "Kaputt", "2026-12-24"), "courseId": "mdl-98|x"})
        self.write("moodle-deadlines.json", moodle)
        entries = self.both_sides()
        self.assertIn(("Submit Blatt05", "2026-12-21"), self.sheets_of(entries, "crs-1"))  # ILIAS-Frist bleibt
        self.assertIn(("Submit Blatt05", "2026-12-21"), self.sheets_of(entries))  # Moodle-Blatt: Pfad unbekannt
        self.assertTrue(any(d["title"] == "Kaputt" for d in entries))

    def test_schalter_aus(self) -> None:
        """R32: Mit Schalter aus liest die App moodle-deadlines.json nicht und zeigt keine Einträge an Moodle-Kursen
        (Mac und iPad gleich)."""
        self.prepare()
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {**cfg["moodle"], "enabled": False}}))
        entries = self.both_sides()
        self.assertFalse(any(d.get("source") == "Moodle" for d in entries))
        # auch ältere Blatt-Fristen an Moodle-Kursen (aus einer Auswertung mit Schalter an) zeigt die App dann nicht
        self.assertEqual(self.sheets_of(entries), [])
        self.assertIn(("Submit Blatt05", "2026-12-21"), self.sheets_of(entries, "crs-1"))  # ILIAS bleibt

    def test_schalter_aus_stundenplan_und_kalender(self) -> None:
        """Prüfer R32: Mit Schalter aus fällt der Stundenplan eines Moodle-Kurses (aus Orga-Folien im Moodle-Ordner)
        weg, ein Kalender-Abo-Termin (KLIPS, Google), der dem Moodle-Modul zugeordnet ist, aber nicht."""
        self.prepare()
        (self.data / "orga-events.json").write_text(json.dumps({"courses": {
            "mdl-98": {"slots": [{"key": "lec-tue", "type": "lecture", "weekday": 1, "start": "10:00", "end": "11:30"}]},
            "crs-1": {"slots": [{"key": "lec-wed", "type": "lecture", "weekday": 2, "start": "12:00", "end": "13:30"}]}}}))
        self.addCleanup((self.data / "orga-events.json").unlink, True)
        (self.data / "calendar-events.json").write_text(json.dumps({"events": [
            {"uid": "klips-2", "title": "AlgoDat Klausur", "date": "2027-02-10", "time": "09:00", "end": "11:00",
             "kind": "klausur", "start": "2027-02-10T09:00:00", "location": "Aula"}]}))
        def picks(entries: list[dict[str, Any]]) -> tuple[list[str], list[tuple[str, Any]]]:
            schedule = sorted({d["courseId"] for d in entries if d.get("category") == "schedule"})
            calendar = sorted((d["id"], d.get("courseId")) for d in entries if d.get("category") == "calendar")
            return schedule, calendar
        on = picks(self.both_sides())
        self.assertEqual(on, (["crs-1", "mdl-98"], [("cal|klips-2", "mdl-98")]))
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {**cfg["moodle"], "enabled": False}}))
        self.assertEqual(picks(self.both_sides()), (["crs-1"], [("cal|klips-2", "mdl-98")]))

    def test_stempel_kennt_moodle_fristen(self) -> None:
        """R32: Der Stempel der Fristen-Dateien (iPad, Gegenstück zu watchDeadlineFiles) ändert sich mit
        moodle-deadlines.json, damit die Oberfläche neue Moodle-Fristen ohne Neustart sieht."""
        from studi_sync import appapi

        self.prepare()
        before = appapi.deadline_stamp()["stamp"]
        target = self.data / "moodle-deadlines.json"
        os.utime(target, ns=(target.stat().st_atime_ns, target.stat().st_mtime_ns + 5_000_000_000))
        self.assertNotEqual(appapi.deadline_stamp()["stamp"], before)
        self.assertIn('"moodle-deadlines.json"', (REPO / "desktop/main.js").read_text())  # Mac beobachtet sie auch

    def test_kurs_ohne_folder(self) -> None:
        """Von Hand eingetragener Moodle-Kurs ohne `folder`: Ordner = Titel (wie sheets.py)."""
        self.prepare()
        cfg = json.loads(CONFIG.read_text())
        for c in cfg["courses"]:
            if c["id"] == "mdl-98":
                del c["folder"]
        CONFIG.write_text(json.dumps(cfg))
        entries = self.both_sides()
        self.assertEqual(self.sheets_of(entries), [("Submit Blatt07", "2027-01-11"), ("Submit Projekt", "2027-01-20")])

    # FristenTest-Tests nicht noch einmal ausführen
    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]


class UniTermineTest(FristenFaelleTest):
    """Frische Augen R36 (Ende-zu-Ende in der App): Wer nur Moodle nutzt (kein ILIAS-Konto), sah in getDeadlines die
    Uni-Köln-Termine (KLIPS-Belegung, Semesterbeitrag), obwohl er oft an einer anderen Hochschule ist; die Erinnerungen
    ließen sie schon weg (main.js, R32). Jetzt auch die Übersicht; ohne Moodle-Kurse oder mit ILIAS-Konto wie bisher."""

    def uni(self, username: Any = None, enabled: bool = True, moodle_courses: bool = True) -> int:
        self.prepare()
        cfg = json.loads(CONFIG.read_text())
        cfg.pop("username", None)
        if username is not None:
            cfg["username"] = username
        cfg["moodle"] = {**cfg["moodle"], "enabled": enabled}
        if not moodle_courses:
            cfg["courses"] = [c for c in cfg["courses"] if not str(c["id"]).startswith("mdl-")]
        CONFIG.write_text(json.dumps(cfg))
        return sum(1 for d in self.both_sides() if d.get("category") == "uni")

    def test_nur_moodle_ohne_uni_koeln_termine(self) -> None:
        self.assertEqual(self.uni(), 0)
        self.assertEqual(self.uni(username=""), 0)  # leerer Name zählt nicht (wie JS)

    def test_sonst_wie_bisher(self) -> None:
        self.assertGreater(self.uni(username="testkennung"), 0)  # ILIAS-Konto (Uni Köln)
        self.assertGreater(self.uni(enabled=False), 0)  # Schalter aus: unverändert
        self.assertGreater(self.uni(moodle_courses=False), 0)  # keine Moodle-Kurse: unverändert


class DigestMoodleTest(FristenTest):
    """R32: Morgen-Mitteilung bei geschlossener App (sync.deadline_digest) mit Moodle-Fristen, nur mit Schalter an;
    abgegebene zählen nicht, die Blatt-Kopie einer verlängerten Aufgabe auch nicht."""

    def digest(self, day: int, hour: int = 8) -> Any:
        from datetime import datetime

        from studi_sync import sync

        (self.data / "reminders-sent.json").unlink(missing_ok=True)
        return sync.deadline_digest(datetime(2026, 12, day, hour, 0))

    def test_mit_und_ohne_schalter(self) -> None:
        self.prepare()
        # 20.12.: Die Blatt-Kopie der verlängerten Moodle-Aufgabe (21.12.) zählt nicht, die ILIAS-Abgabe gleichen Namens
        # (crs-1, ebenfalls 21.12.) schon; die Moodle-Frist ist erst am 23.12.
        self.assertEqual(self.digest(20), "Due tomorrow: Submit Blatt05, by 10:00")
        # 22.12.: „Übungsblatt 5“ morgen (Moodle)
        self.assertEqual(self.digest(22), "Due tomorrow: Übungsblatt 5, by 12:00")
        # Schalter aus: nur ILIAS und Blätter, aber keine Einträge an Moodle-Kursen (wie getDeadlines; Prüfer R32)
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {**cfg["moodle"], "enabled": False}}))
        self.assertEqual(self.digest(20), "Due tomorrow: Submit Blatt05, by 10:00")
        self.assertIsNone(self.digest(6))  # „Submit Blatt03“ an mdl-98: nicht gemeldet
        self.assertIsNone(self.digest(22))
        # wieder an, aber in Moodle abgegeben: keine Erinnerung
        CONFIG.write_text(json.dumps(cfg))
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        for d in moodle["deadlines"]:
            d["submitted"] = True
        (self.data / "moodle-deadlines.json").write_text(json.dumps(moodle))
        self.assertIsNone(self.digest(22))

    def test_gleicher_tag_wie_moodle(self) -> None:
        """Blatt-Frist am selben Tag wie die Moodle-Abgabe desselben Kurses: eine Frist, nicht zwei, und zwar die aus
        Moodle (Moodle vor den Blättern, wie ILIAS) – auch wenn die Blatt-Frist aus einer anderen PDF kommt."""
        self.prepare()
        self.assertEqual(self.digest(6), "Due tomorrow: Übungsblatt 3, by 10:00")
        sheets_data = json.loads((self.data / "sheet-deadlines.json").read_text())
        sheets_data["deadlines"].insert(0, sheet_deadline(str(self.target / "AlgoDat/Orga/Orga.pdf"),
                                                          "Abgabe Übungsblatt 3", "2026-12-07"))
        (self.data / "sheet-deadlines.json").write_text(json.dumps(sheets_data))
        self.assertEqual(self.digest(6), "Due tomorrow: Übungsblatt 3, by 10:00")

    def test_abgegebene_aufgabe_ohne_blatt_kopie(self) -> None:
        """Prüfer R32: In Moodle abgegeben → weder die Aufgabe noch die Blatt-Kopie ihrer Datei meldet sich (vorher fiel
        die Abgabe vor dem Abgleich weg und die Kopie rutschte nach: „Due tomorrow: Submit Blatt03“)."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        for d in moodle["deadlines"]:
            d["submitted"] = True
        (self.data / "moodle-deadlines.json").write_text(json.dumps(moodle))
        self.assertIsNone(self.digest(6))
        self.assertEqual(self.digest(20), "Due tomorrow: Submit Blatt05, by 10:00")  # nur die ILIAS-Abgabe

    def test_kaputte_moodle_datei(self) -> None:
        """Prüfer R32: Eine kaputte moodle-deadlines.json lässt die Mitteilung nicht ausfallen (ILIAS bleibt)."""
        self.prepare()
        for broken in ("[]", "null", '{"deadlines": 5}', '{"deadlines": [5, null]}',
                       '{"deadlines": [{"kind": "abgabe", "date": ["2026-12-21"], "id": "mdl-98|x|y"}]}'):
            with self.subTest(broken=broken):
                (self.data / "moodle-deadlines.json").write_text(broken)
                self.assertEqual(self.digest(20), "2 deadlines tomorrow: Submit Blatt05, Submit Blatt05")

    def test_fehler_laesst_mitteilung_nicht_ausfallen(self) -> None:
        self.prepare()
        with mock.patch("studi_sync.appapi.deadlines.moodle_assignment_sheets", side_effect=RuntimeError("kaputt")):
            self.assertEqual(self.digest(20), "2 deadlines tomorrow: Submit Blatt05, Submit Blatt05")

    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]


class RunNoticeTest(unittest.TestCase):
    """R34: Mitteilung am Ende eines automatischen Laufs (sync.run_notice). Ohne Moodle genau die alten Texte."""

    def test_ilias_texte_wie_bisher(self) -> None:
        from studi_sync import sync

        ilias = {"crs-1": {"status": "done"}, "crs-2": {"status": "error"}}
        self.assertEqual(sync.run_notice("login", [], ilias, False), "Your ILIAS sign-in expired. Please sign in again in Ordo.")
        self.assertIsNone(sync.run_notice("offline", [{"course": "crs-1"}], ilias, False))
        self.assertEqual(sync.run_notice("error", [], ilias, False), "Couldn't check for new files. Open Ordo for details.")
        self.assertEqual(sync.run_notice("ok", [{"course": "crs-1"}], ilias, False), "1 new file from ILIAS")
        self.assertEqual(sync.run_notice("ok", [{"course": "crs-1"}, {"course": "grp-2"}], ilias, False),
                         "2 new files from ILIAS")
        self.assertIsNone(sync.run_notice("ok", [], ilias, False))

    def test_moodle(self) -> None:
        from studi_sync import sync

        added = [{"course": "mdl-98"}, {"course": "mdl-99"}]
        self.assertEqual(sync.run_notice("ok", added, {}, False), "2 new files from Moodle")
        self.assertEqual(sync.run_notice("ok", added + [{"course": "crs-1"}], {}, False), "3 new files from ILIAS and Moodle")
        moodle_err = {"mdl-98": {"status": "error"}, "crs-1": {"status": "done"}}
        self.assertEqual(sync.run_notice("error", [], moodle_err, True),
                         "Your Moodle sign-in has expired. Please sign in again in Ordo.")
        # ILIAS hat auch einen Fehler, oder Moodle-Fehler ohne Anmeldeproblem: allgemeiner Text
        self.assertEqual(sync.run_notice("error", [], {**moodle_err, "crs-1": {"status": "error"}}, True),
                         "Couldn't check for new files. Open Ordo for details.")
        self.assertEqual(sync.run_notice("error", [], moodle_err, False),
                         "Couldn't check for new files. Open Ordo for details.")
        self.assertEqual(sync.source_label([]), "ILIAS")  # ohne Angabe wie bisher
        # offline mit Moodle-Kursen (Aufwachen ohne Netz, R35): still wie bei ILIAS (Skeptiker R36)
        self.assertIsNone(sync.run_notice("offline", [], {"mdl-98": {"status": "error"}}, False))
        self.assertIsNone(sync.run_notice("offline", [], {"mdl-98": {"status": "error"}, "crs-1": {"status": "error"}}, True))

    def test_gemischt_und_abgemeldet(self) -> None:
        """Prüfer R34: neue Dateien der einen Quelle gehen bei einem Fehler der anderen nicht verloren; nach bewusstem
        Abmelden von Moodle (kein Konto) keine „expired“-Mitteilung bei jedem Lauf."""
        from studi_sync import sync

        ilias_files = [{"course": "crs-1"}] * 3
        moodle_expired = {"crs-1": {"status": "done"}, "mdl-98": {"status": "error"}}
        self.assertEqual(sync.run_notice("error", ilias_files, moodle_expired, True),
                         "3 new files from ILIAS. Your Moodle sign-in has expired. Please sign in again in Ordo.")
        self.assertEqual(sync.run_notice("error", ilias_files, moodle_expired, True, moodle_signed_out=True),
                         "3 new files from ILIAS")
        self.assertIsNone(sync.run_notice("error", [], {"mdl-98": {"status": "error"}}, True, moodle_signed_out=True))
        ilias_down = {"crs-1": {"status": "error"}, "mdl-98": {"status": "done"}}
        self.assertEqual(sync.run_notice("error", [{"course": "mdl-98"}] * 2, ilias_down, False),
                         "2 new files from Moodle. Couldn't check for new files. Open Ordo for details.")
        # ohne Moodle-Kurse unverändert: Fehler verschluckt die neuen Dateien wie bisher
        self.assertEqual(sync.run_notice("error", ilias_files, {"crs-1": {"status": "error"}}, False),
                         "Couldn't check for new files. Open Ordo for details.")
        self.assertEqual(sync.run_notice("login", ilias_files, moodle_expired, True),
                         "Your ILIAS sign-in expired. Please sign in again in Ordo.")

    def test_mac_gleiche_quelle(self) -> None:
        """sourceLabel in main.js rechnet wie source_label (Mitteilung der laufenden App, wenn kein Modulname da ist)."""
        from studi_sync import sync

        text = (REPO / "desktop/main.js").read_text()
        start = text.index("function sourceLabel(")
        body = text[start:text.index("\n}\n", start) + 3]
        cases = [[], ["crs-1"], ["mdl-5"], ["mdl-5", "crs-1"], ["grp-2", "mdl-x"], [None]]
        script = body + "process.stdout.write(JSON.stringify(JSON.parse(process.argv[1]).map(sourceLabel)))"
        r = subprocess.run(["node", "-e", script, json.dumps(cases)], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [sync.source_label(c) for c in cases])
        # und main.js nutzt es (Mitteilung) und lässt den Ordnerdialog ohne Schalter wie bisher
        self.assertIn("`from ${sourceLabel(added.map((a) => a.course))}`", text)
        self.assertIn('sources.moodleSwitch(cfg) ? "Destination folder for your course files" : "Destination folder for ILIAS files"', text)


if __name__ == "__main__":
    unittest.main()

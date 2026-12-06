import tests  # noqa: F401  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE (test_harness verlangt das)

"""Lücken aus dem Test der Tests R33 (Runden 31 und 32: Auswertungen nur für aktive Kurse, Blatt-Fristen aus
Moodle-Aufgaben, Schalter in getDeadlines, Morgen-Mitteilung mit Moodle). Jeder Test hier findet einen eingebauten
Fehler, den die bisherigen Tests nicht bemerkten; die Fälle laufen, wo es geht, in Python (iPad) und Node (Mac)."""

import json
import os
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any

import tests.test_auswertungen_r31 as r31
from studi_sync import sources
from studi_sync.common import CONFIG

NODE = shutil.which("node")


def write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class FristenR33Test(r31.FristenTest):
    """getDeadlines: Wahl der einen Blatt-Abgabe je Aufgabe, Kursvergleich, NFC und Schalter auf beiden Seiten."""

    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]

    def both(self) -> list[dict[str, Any]]:
        py = self.python()
        if NODE:
            self.assertEqual(self.node(), json.loads(json.dumps(py)))
        return py

    def sheets_of(self, entries: list[dict[str, Any]], course: str = "mdl-98") -> list[tuple[str, str]]:
        return sorted((d["title"], d["date"]) for d in entries if d.get("category") == "sheet" and d["courseId"] == course)

    def node_full(self, script: str) -> Any:
        r = subprocess.run(["node", "-e", script, str(r31.REPO / "desktop/lib/backend.js")], capture_output=True,
                           text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_abstand_gleichstand_monat_februar(self) -> None:
        """Gleich weit entfernt → die frühere Blatt-Abgabe fällt weg (auch wenn sie in der Liste zuerst steht);
        Tageszahlen über Monats-/Jahresgrenze und durch den Februar (Fehler: `mo < 2`, Bruchteile ohne floor)."""
        self.prepare()
        root = self.target / "AlgoDat"
        b5, b3, b7 = (str(root / p) for p in ("16. November - 22. November/Blatt05.pdf",
                                               "2. November - 8. November/Blatt03.pdf", "Woche 7/Blatt07.pdf"))
        write(self.data / "moodle-deadlines.json", {"updatedAt": 1, "problems": [], "deadlines": [
            r31.moodle_deadline(850, "Übungsblatt 5", "2026-12-23"),
            r31.moodle_deadline(847, "Übungsblatt 3", "2026-12-31"),
            r31.moodle_deadline(853, "Übungsblatt 7", "2027-03-01")]})
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(b5, "Submit A1", "2026-12-21"), r31.sheet_deadline(b5, "Submit A2", "2026-12-25"),
            r31.sheet_deadline(b3, "Submit B1", "2026-12-29"), r31.sheet_deadline(b3, "Submit B2", "2027-01-02"),
            r31.sheet_deadline(b7, "Submit C1", "2027-02-27"), r31.sheet_deadline(b7, "Submit C2", "2027-03-04")]})
        self.assertEqual(self.sheets_of(self.both()), [("Submit A2", "2026-12-25"), ("Submit B2", "2027-01-02"),
                                                       ("Submit C2", "2027-03-04")])

    def test_tageszahl_wie_kalender(self) -> None:
        """day_number/dayNumber = fortlaufende Tageszahl (Abstand zweier Tage stimmt mit dem Kalender überein)."""
        from datetime import date, timedelta

        from studi_sync.appapi.deadlines import day_number

        days = [date(2024, 1, 1) + timedelta(days=i) for i in range(0, 1200, 7)] + [date(2028, 2, 29), date(2100, 3, 1)]
        base = day_number("2026-01-01")
        assert base is not None
        for d in days:
            self.assertEqual(day_number(d.isoformat()) - base, (d - date(2026, 1, 1)).days, d)

    def test_kurs_wird_verglichen(self) -> None:
        """Dieselbe PDF im ILIAS-Kurs und als Datei einer Moodle-Aufgabe: Die ILIAS-Blatt-Frist bleibt, auch wenn sie
        näher an der Moodle-Frist liegt als die Moodle-Kopie (Fehler: Datei aus jedem Kurs zählt)."""
        self.prepare()
        blatt = self.target / "AlgoDat" / "16. November - 22. November" / "Blatt05.pdf"
        ilias = self.target / "Kurs" / "Blatt05.pdf"
        for p in (blatt, ilias):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"%PDF gleiches Blatt")
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(str(ilias), "Submit Blatt05", "2026-12-23", "crs-1"),
            r31.sheet_deadline(str(blatt), "Submit Blatt05", "2026-12-21")]})
        entries = self.both()
        self.assertEqual(self.sheets_of(entries, "crs-1"), [("Submit Blatt05", "2026-12-23")])
        self.assertEqual(self.sheets_of(entries), [])

    @unittest.skipUnless(NODE, "node fehlt")
    def test_nfd_blatt_pfad_auch_auf_dem_mac(self) -> None:
        """Blatt-Pfade NFD, Stand NFC: auch Node vergleicht in NFC (test_nfd_pfad prüfte diesen Fall nur in Python)."""
        import unicodedata

        self.prepare(folder="Übung")
        data = json.loads((self.data / "sheet-deadlines.json").read_text())
        for d in data["deadlines"]:
            d["file"] = unicodedata.normalize("NFD", d["file"])
        write(self.data / "sheet-deadlines.json", data)
        self.assertEqual(self.sheets_of(self.both()), [("Submit Blatt07", "2027-01-11"), ("Submit Projekt", "2027-01-20")])

    def test_schalter_aus_stand_ohne_moodle(self) -> None:
        """Schalter aus: auch der Stand (`updatedAt`) kommt nicht aus moodle-deadlines.json (Mac und iPad)."""
        self.prepare()
        write(self.data / "deadlines.json", {"updatedAt": 1000, "deadlines": []})
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        write(self.data / "moodle-deadlines.json", {**moodle, "updatedAt": 5000})
        from studi_sync.appapi import deadlines as app

        script = "process.stdout.write(JSON.stringify(require(process.argv[1]).getDeadlines().updatedAt))"
        self.assertEqual(app.get_deadlines()["updatedAt"], 5_000_000)  # an: der jüngere Stand (Moodle)
        if NODE:
            self.assertEqual(self.node_full(script), 5_000_000)
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {**cfg["moodle"], "enabled": False}}))
        self.assertEqual(app.get_deadlines()["updatedAt"], 1_000_000)
        if NODE:
            self.assertEqual(self.node_full(script), 1_000_000)

    def test_submitted_nur_true_auch_auf_dem_mac(self) -> None:
        """Nur `submitted: true` ist erledigt, auch in Node (test_nur_submitted_true_ist_erledigt prüft nur Python)."""
        self.prepare()
        entries = [{**r31.moodle_deadline(860 + i, f"Aufgabe {i}", "2026-12-28"), "submitted": v}
                   for i, v in enumerate(("yes", 1, "false", True))]
        write(self.data / "moodle-deadlines.json", {"updatedAt": 1, "deadlines": entries})
        done = {d["title"]: d["done"] for d in self.both() if d["title"].startswith("Aufgabe")}
        self.assertEqual(done, {"Aufgabe 0": False, "Aufgabe 1": False, "Aufgabe 2": False, "Aufgabe 3": True})

    def test_kurs_id_mit_raute(self) -> None:
        """Kurs-Id „mdl-98#853“ in moodle-deadlines.json ist keine Aufgabe: Python stürzt nicht ab (split) und Node
        unterdrückt nicht die Blatt-Frist der Datei 853 (Blatt07, ohne Moodle-Frist)."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"].append({**r31.moodle_deadline(999, "Raute", "2027-01-11"), "courseId": "mdl-98#853"})
        write(self.data / "moodle-deadlines.json", moodle)
        entries = self.both()
        self.assertIn(("Submit Blatt07", "2027-01-11"), self.sheets_of(entries))
        self.assertTrue(any(d["title"] == "Raute" for d in entries))

    def test_inhalt_neu_gelesen_nach_aenderung(self) -> None:
        """Zwischenspeicher der Prüfsummen: Ändert sich die Kopie (gleiche Größe, neue Zeit), zählt sie nicht mehr als
        dasselbe Blatt (Fehler: Schlüssel ohne Änderungszeit). Python im selben Prozess, Node in einem Prozess."""
        self.prepare()
        root = self.target / "AlgoDat" / "Woche 5"
        root.mkdir(parents=True)
        (root / "Blatt05 (850).pdf").write_bytes(b"%PDF Blatt 5")
        copy = root / "Blatt05.pdf"
        copy.write_bytes(b"%PDF Blatt 5")
        state = json.loads((self.data / "moodle-state" / "mdl-98.json").read_text())
        state["files"] = [{"cmid": 850, "filepath": "/", "filename": "Blatt05.pdf", "path": "Woche 5/Blatt05 (850).pdf"},
                          {"cmid": 900, "filepath": "/", "filename": "Blatt05.pdf", "path": "Woche 5/Blatt05.pdf"}]
        write(self.data / "moodle-state" / "mdl-98.json", state)
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(str(copy), "Submit Blatt05", "2026-12-21")]})
        from studi_sync.appapi import deadlines as app

        def change() -> None:
            copy.write_bytes(b"%PDF Blatt 6")  # gleiche Größe, anderer Inhalt
            st = copy.stat()
            os.utime(copy, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000_000))

        self.assertEqual(self.sheets_of(app.get_deadlines()["deadlines"]), [])
        change()
        self.assertEqual(self.sheets_of(app.get_deadlines()["deadlines"]), [("Submit Blatt05", "2026-12-21")])
        if not NODE:
            return
        copy.write_bytes(b"%PDF Blatt 5")
        script = ("const b=require(process.argv[1]);const fs=require('fs');const p=process.argv[2];"
                  "const pick=()=>b.getDeadlines().deadlines.filter((d)=>d.category==='sheet'&&d.courseId==='mdl-98').length;"
                  "const first=pick();fs.writeFileSync(p,'%PDF Blatt 6');const t=new Date(Date.now()+20000);"
                  "fs.utimesSync(p,t,t);process.stdout.write(JSON.stringify([first,pick()]));")
        r = subprocess.run(["node", "-e", script, str(r31.REPO / "desktop/lib/backend.js"), str(copy)],
                           capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [0, 1])


class DigestR33Test(r31.FristenTest):
    """sync.deadline_digest mit Moodle (Schalter an)."""

    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]

    def digest(self, month: int, day: int, hour: int = 8) -> Any:
        from studi_sync import sync

        (self.data / "reminders-sent.json").unlink(missing_ok=True)
        return sync.deadline_digest(datetime(2026, month, day, hour, 0))

    def test_erledigt_sperrt_gleichtaegige_blattfrist(self) -> None:
        """In Moodle abgegeben bzw. ILIAS-Abgabe abgehakt: Auch eine Blatt-Frist aus einer anderen PDF am selben Tag im
        selben Kurs meldet sich nicht (Fehler: `seen` erst nach der Erledigt-Prüfung)."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        for d in moodle["deadlines"]:
            d["submitted"] = True
        write(self.data / "moodle-deadlines.json", moodle)
        sheets_data = json.loads((self.data / "sheet-deadlines.json").read_text())
        sheets_data["deadlines"].append(r31.sheet_deadline(str(self.target / "AlgoDat/Orga/Orga.pdf"),
                                                           "Abgabe Übungsblatt 3", "2026-12-07"))
        write(self.data / "sheet-deadlines.json", sheets_data)
        self.assertIsNone(self.digest(12, 6))
        # ILIAS: abgehakte Abgabe sperrt ihre Blatt-Kopie (crs-1, 21.12.)
        ilias = {"id": "crs-1|homework 5|2026-12-21", "courseId": "crs-1", "title": "Homework 5", "date": "2026-12-21",
                 "time": "by 10:00", "kind": "abgabe", "source": "ILIAS"}
        write(self.data / "deadlines.json", {"deadlines": [ilias]})
        write(self.data / "deadlines-done.json", {"done": {ilias["id"]: True}})
        self.assertIsNone(self.digest(12, 20))

    def test_moodle_liste_wie_get_deadlines_gefiltert(self) -> None:
        """Ein Moodle-Eintrag ohne Datum (kaputte Datei) zur selben Aufgabe zählt für die Wahl der Blatt-Kopie nicht,
        wie in getDeadlines (`_usable`): sonst fiele die früheste Abgabe aus der Datei weg statt der nächsten."""
        self.prepare()
        blatt = str(self.target / "AlgoDat" / "16. November - 22. November/Blatt05.pdf")
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        broken = {**r31.moodle_deadline(850, "Übungsblatt 5", "2026-12-23"), "date": None}
        moodle["deadlines"].insert(0, broken)
        write(self.data / "moodle-deadlines.json", moodle)
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(blatt, "Submit Zwischenbericht", "2026-12-08"),
            r31.sheet_deadline(blatt, "Submit Blatt05", "2026-12-21")]})
        from studi_sync.appapi import deadlines as app

        self.assertEqual(self.sheets_of(app.get_deadlines()["deadlines"]), [("Submit Zwischenbericht", "2026-12-08")])
        self.assertEqual(self.digest(12, 7), "2 deadlines today and tomorrow: Übungsblatt 3, Submit Zwischenbericht")

    def sheets_of(self, entries: list[dict[str, Any]]) -> list[tuple[str, str]]:
        return sorted((d["title"], d["date"]) for d in entries if d.get("category") == "sheet" and d["courseId"] == "mdl-98")

    # echter Fehler (R33, behoben in derselben Runde): sync.py deadline_digest prüft das Datum jetzt als Text
    def test_kaputtes_datum_laesst_mitteilung_nicht_ausfallen(self) -> None:
        """Echter Fehler, kein eingebauter: Ein Moodle-Eintrag mit Liste als Datum ({"kind": "abgabe", "date": [...]})
        wirft TypeError (unhashable) in `d.get("date") not in days`; der Aufrufer fängt das ab, die ganze
        Morgen-Mitteilung (auch ILIAS) fällt aus. R32 versprach: kaputte moodle-deadlines.json lässt sie nicht ausfallen."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"].insert(0, {"kind": "abgabe", "date": ["2026-12-21"], "id": "x"})
        write(self.data / "moodle-deadlines.json", moodle)
        self.assertEqual(self.digest(12, 20), "Due tomorrow: Submit Blatt05, by 10:00")


class AppKaputteDateiR33Test(r31.FristenTest):
    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]

    # echter Fehler (R33, behoben in derselben Runde): appapi/deadlines.py moodle_assignment_sheets prüft die Kurs-Id
    def test_liste_als_kurs_id_in_blatt_datei(self) -> None:
        """Echter Fehler: Blatt-Frist mit Liste als courseId (kaputte sheet-deadlines.json) → Python wirft TypeError
        (unhashable) in `d.get("courseId") not in by_course`, die iPad-Übersicht bleibt leer; Node rechnet weiter
        (Map.has). Vor R31 fing module_of_fn genau diesen Fall ab (try/except TypeError)."""
        self.prepare()
        data = json.loads((self.data / "sheet-deadlines.json").read_text())
        data["deadlines"].append({**r31.sheet_deadline("/x/y.pdf", "Kaputt", "2026-12-22"), "courseId": ["mdl-98"]})
        write(self.data / "sheet-deadlines.json", data)
        from studi_sync.appapi import deadlines as app

        app.get_deadlines()


class ActiveCoursesR33Test(unittest.TestCase):
    def test_source_moodle_mit_ilias_id(self) -> None:
        """Eintrag gibt sich per `source` als Moodle aus, hat aber eine ILIAS-Id: ungültig, nie in den Auswertungen
        (weder als ILIAS noch als Moodle), egal wie der Schalter steht (Fehler: Moodle-Anspruch nur über die Id)."""
        odd = {"id": "crs-5", "refId": "5", "source": "moodle", "title": "X", "folder": "X", "selected": True}
        for env in ({}, {"ORDO_MOODLE": "1"}):
            self.assertEqual(sources.active_courses({"courses": [odd]}, env), [])


if __name__ == "__main__":
    unittest.main()

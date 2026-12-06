"""Moodle-Fristen in der App-Logik (getDeadlines in desktop/lib/backend.js, hier über den Python-Port
studi_sync/appapi/deadlines.py; dass beide gleich rechnen, prüft mobile/parity/run.sh mit den Fällen „moodle-…“).

Die Moodle-Datei entsteht wie im echten Ablauf mit studi_sync/moodle/deadlines.refresh aus den aufgenommenen Fixtures.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import unittest
from typing import Any

from studi_sync.appapi import deadlines as app
from studi_sync.common import CONFIG
from studi_sync.moodle import deadlines as md
from tests.test_moodle_deadlines import MANIFEST, RECORDED, FixtureClient

FILES = ("deadlines.json", "sheet-deadlines.json", "moodle-deadlines.json", "deadlines-done.json", "calendar-events.json",
         "custom-events.json", "ai-deadlines.json")


def clean() -> None:
    for name in FILES:
        (tests.DATA_DIR / name).unlink(missing_ok=True)


class AppDeadlinesTest(unittest.TestCase):
    def setUp(self) -> None:
        clean()
        self.addCleanup(clean)
        # seit R32 liest die App moodle-deadlines.json nur mit Schalter an
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        CONFIG.write_text(json.dumps({**json.loads(saved), "moodle": {"enabled": True}}))
        self.ids = [c["id"] for c in MANIFEST["courses"]]
        md.refresh(FixtureClient(), self.ids, RECORDED)  # type: ignore[arg-type]

    def moodle_entries(self) -> list[dict[str, Any]]:
        return [d for d in app.get_deadlines()["deadlines"] if str(d.get("courseId", "")).startswith("mdl-")]

    def test_fristen_wie_manifest(self) -> None:
        got = {(d["courseId"], d["title"]): d for d in self.moodle_entries()}
        n = 0
        for c in MANIFEST["courses"]:
            for d in c["deadlines"]:
                key = (f"mdl-{c['id']}", d["name"])
                if d["expected"] == "none":
                    self.assertNotIn(key, got)
                    continue
                n += 1
                e = d["expected"]
                self.assertEqual((got[key]["date"], got[key]["time"], got[key]["kind"], got[key]["done"]),
                                 (e["date"], e["time"], e["kind"], e["done"]), d["name"])
            for ev in c["events"]:
                n += 1
                e = ev["expected"]
                g = got[(f"mdl-{c['id']}", ev["name"])]
                self.assertEqual((g["date"], g["time"], g["kind"], g["location"]), (e["date"], e["time"], e["kind"], e["location"]))
        self.assertEqual(len(got), n)  # nichts verloren

    def test_erledigt_von_hand_oder_abgegeben(self) -> None:
        entries = self.moodle_entries()
        submitted = next(d for d in entries if d["submitted"] is True)
        open_ = next(d for d in entries if d["submitted"] is False and d["kind"] == "abgabe")
        app.set_deadline_done(submitted["id"], False)  # in Moodle abgegeben: bleibt erledigt
        app.set_deadline_done(open_["id"], True)       # von Hand abgehakt
        after = {d["id"]: d["done"] for d in self.moodle_entries()}
        self.assertTrue(after[submitted["id"]])
        self.assertTrue(after[open_["id"]])
        self.assertNotIn(submitted["id"], app.get_done_deadlines())  # deadlines-done.json enthält nur Handgesetztes
        self.assertIn(open_["id"], app.get_done_deadlines())

    def test_blatt_kopie_faellt_weg(self) -> None:
        """Die Frist aus dem Übungsblatt (gleicher Kurs, Tag, Art) fällt weg; die Moodle-Frist bekommt das Blatt."""
        blatt = next(d for d in self.moodle_entries() if d["title"] == "Übungsblatt 3")
        sheet = {"id": "sheet|x", "courseId": blatt["courseId"], "title": "Submission Übungsblatt 3", "date": blatt["date"],
                 "time": blatt["time"], "kind": "abgabe", "category": "sheet", "source": "Übungsblatt: Blatt03.pdf",
                 "file": "Woche 6/Blatt03.pdf", "start": blatt["start"]}
        (tests.DATA_DIR / "sheet-deadlines.json").write_text(json.dumps({"deadlines": [sheet]}))
        entries = self.moodle_entries()
        self.assertFalse(any(d["id"] == "sheet|x" for d in entries))
        kept = next(d for d in entries if d["id"] == blatt["id"])
        self.assertEqual(kept.get("file"), "Woche 6/Blatt03.pdf")

    def test_stand_ist_der_juengere(self) -> None:
        (tests.DATA_DIR / "deadlines.json").write_text(json.dumps({"updatedAt": 1000, "deadlines": []}))
        moodle = json.loads((tests.DATA_DIR / "moodle-deadlines.json").read_text())
        self.assertEqual(app.get_deadlines()["updatedAt"], moodle["updatedAt"] * 1000)
        (tests.DATA_DIR / "deadlines.json").write_text(json.dumps({"updatedAt": moodle["updatedAt"] + 60, "deadlines": []}))
        self.assertEqual(app.get_deadlines()["updatedAt"], (moodle["updatedAt"] + 60) * 1000)

    def entry(self, course: str, title: str, day: str, kind: str = "abgabe", category: str = "exercise",
              submitted: bool = False) -> dict[str, Any]:
        return {"id": f"{course}|{title.lower()}|{day}", "courseId": course, "title": title, "date": day, "time": "by 10:00",
                "kind": kind, "category": category, "source": "Moodle", "start": f"{day}T10:00:00+01:00",
                "url": "https://moodle.example.org/", "location": None, "submitted": submitted}

    def write_moodle(self, entries: list[dict[str, Any]]) -> None:
        (tests.DATA_DIR / "moodle-deadlines.json").write_text(json.dumps({"updatedAt": 1, "deadlines": entries}))

    def test_kurse_verdraengen_sich_nicht(self) -> None:
        """Moodle-Kurse ohne Modul bleiben je Kurs getrennt (Prüfer R19): gleicher Titel in zwei Kursen am selben Tag,
        zwei Klausurtermine in zwei Kursen, und eine Moodle-Abgabe am Tag des Semesterbeitrags (Uni-Termin) – alle
        bleiben stehen."""
        self.write_moodle([
            self.entry("mdl-86", "Übungsblatt 5", "2026-12-14"), self.entry("mdl-90", "Übungsblatt 5", "2026-12-14"),
            self.entry("mdl-86", "Klausur Analysis", "2027-02-10", "klausur", "session"),
            self.entry("mdl-90", "Klausur Statistik", "2027-02-10", "klausur", "session"),
            self.entry("mdl-86", "Hausarbeit", "2027-02-15"),
        ])
        ids = {d["id"] for d in app.get_deadlines()["deadlines"]}
        for want in ("mdl-86|übungsblatt 5|2026-12-14", "mdl-90|übungsblatt 5|2026-12-14", "mdl-86|klausur analysis|2027-02-10",
                     "mdl-90|klausur statistik|2027-02-10", "mdl-86|hausarbeit|2027-02-15", "uni|2027S-fee"):
            self.assertIn(want, ids)

    def test_ilias_fristen_bleiben_offen(self) -> None:
        """Nur Moodle-Fristen mit `submitted: true` gelten von selbst als erledigt; ILIAS-, Blatt- und Uni-Fristen nie."""
        ilias = {"id": "crs-1|blatt 9|2026-12-20", "courseId": "crs-1", "title": "Blatt 9", "date": "2026-12-20",
                 "time": "by 10:00", "kind": "abgabe", "category": "exercise", "source": "ILIAS calendar",
                 "start": "2026-12-20T10:00:00+01:00", "url": None, "location": None}
        (tests.DATA_DIR / "deadlines.json").write_text(json.dumps({"updatedAt": 1, "deadlines": [ilias]}))
        out = app.get_deadlines()["deadlines"]
        non_moodle = [d for d in out if not str(d.get("courseId", "")).startswith("mdl-")]
        self.assertTrue(any(d["id"] == ilias["id"] for d in non_moodle))
        self.assertTrue(non_moodle)
        self.assertFalse(any(d["done"] for d in non_moodle))  # nichts abgehakt, nichts abgegeben → nichts erledigt

    def test_schalter_aus_keine_moodle_fristen(self) -> None:
        """R32: Mit Schalter aus liest die App moodle-deadlines.json nicht (README „Noch zu verdrahten“ Punkt 6)."""
        self.assertTrue(self.moodle_entries())
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {"enabled": False}}))
        self.assertEqual(self.moodle_entries(), [])
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "1"}):
            self.assertTrue(self.moodle_entries())

    def test_ohne_moodle_wie_vorher(self) -> None:
        (tests.DATA_DIR / "moodle-deadlines.json").unlink()
        before = app.get_deadlines()
        for broken in ("[1, 2]", '"kaputt"', "{kaputt", '{"deadlines": "keine Liste", "updatedAt": "gestern"}'):
            with self.subTest(broken=broken):
                (tests.DATA_DIR / "moodle-deadlines.json").write_text(broken)
                self.assertEqual(app.get_deadlines(), before)


if __name__ == "__main__":
    unittest.main()

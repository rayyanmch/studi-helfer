"""Weiche in sync.py, Teil 1 (M3, Runde 23): Moodle-Kurse gehen nie an den ILIAS-Weg.

Läuft wie der Golden-Test als eigener Prozess über tests/golden_sync.py (PFERD-Crawler „local“, Netz, Anmeldung und
Schlüsselbund gesperrt bzw. aufgezeichnet). Der ILIAS-Teil selbst ist durch tests/test_golden_ilias.py abgesichert,
der unverändert grün bleiben muss.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import unittest
from typing import Any

from studi_sync import sources
from tests.test_golden_ilias import Workspace

SNAPSHOT_CONFIG_PATH = tests.DEV_DIR / "data-snapshot" / "config.json"

MOODLE = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "Analysis I", "folder": "Analysis",
          "selected": True}
# gibt sich als Moodle aus, ist aber kein gültiger Eintrag: darf trotzdem nie als ILIAS-Objekt an PFERD
FAKE_MOODLE = {"id": "crs-77", "source": "moodle", "kind": "crs", "refId": "77", "title": "Kaputt", "folder": "Kaputt",
               "selected": True}
BROKEN_MOODLE = {"id": "mdl-x", "kind": "crs", "refId": "x", "title": "Kaputt 2", "folder": "Kaputt 2", "selected": True}


class WeicheTest(unittest.TestCase):
    def workspace(self, name: str) -> Workspace:
        ws = Workspace(name)
        ws.put("101/Blatt 1.txt", "A\n", mtime=1_790_000_100)
        ws.put("202/Blatt 1.txt", "B\n", mtime=1_790_000_200)
        for ref in ("86", "77", "x"):  # Fallen: liefe ein Moodle-Eintrag als ILIAS-Objekt, käme diese Datei an
            ws.put(f"{ref}/Falle.txt", "falsch\n", mtime=1_790_000_300)
        return ws

    def test_moodle_kurse_gehen_nicht_an_pferd(self) -> None:
        for env in ({}, {"ORDO_MOODLE": "1"}):
            with self.subTest(env=env):
                ws = self.workspace("weiche-gemischt" + ("-an" if env else ""))
                ws.config["courses"] += [MOODLE, FAKE_MOODLE, BROKEN_MOODLE]
                ws.config["moodle"] = {"enabled": True, "url": "https://moodle.example.org", "username": "student1",
                                       "login": "password"}
                ws.save_config()
                snap = ws.run(**env)
                run = snap["runs"][0]
                self.assertEqual(run["status"], "ok", snap)
                self.assertEqual(sorted(run["courses"]), ["crs-101", "grp-202"])  # nur ILIAS im Lauf
                cfg_text = snap["calls"]["pferdCfg"][0]
                for cid in ("mdl-86", "crs-77", "mdl-x"):
                    self.assertNotIn(f"[crawl:{cid}]", cfg_text)
                self.assertEqual(sorted(snap["tree"]), ["Kurs A/Blatt 1.txt",
                                                        "Übung - Analysis - Lineare Algebra/Blatt 1.txt"])
                self.assertFalse(any("Falle" in p for p in snap["tree"]))
                # auch kein leerer Ordner für die Moodle-Einträge (tree zählt nur Dateien)
                self.assertEqual(sorted(p.name for p in ws.target.iterdir()),
                                 ["Kurs A", "Übung - Analysis - Lineare Algebra"])
                self.assertEqual(run["initialCourses"], ["crs-101", "grp-202"])
                self.assertEqual(snap["calls"]["blocked"], {})
                self.assertEqual(snap["calls"]["http"], [])

    def test_nur_moodle_gewaehlt_keine_ilias_anmeldung(self) -> None:
        """Nur Moodle-Kurse gewählt: der ILIAS-Weg startet gar nicht (keine Anmeldung, kein Schlüsselbund, kein PFERD,
        kein Eintrag). Bis der Moodle-Abruf eingebaut ist (Weiche Teil 2) bleibt es bei „Pick at least one course“."""
        for env in ({}, {"ORDO_MOODLE": "1"}):
            with self.subTest(env=env):
                ws = self.workspace("weiche-nur-moodle" + ("-an" if env else ""))
                for c in ws.config["courses"]:
                    c["selected"] = False
                ws.config["courses"] += [MOODLE, FAKE_MOODLE]
                ws.save_config()
                snap = ws.run(**env)
                self.assertEqual(snap["rc"], 1)
                self.assertEqual(snap["stdout"], [{"type": "error", "code": "not_configured",
                                                   "message": "Pick at least one course first."}])
                self.assertEqual((snap["calls"]["ilias.login"], snap["calls"]["keyring"], snap["calls"]["pferdCfg"]),
                                 ([], [], []))
                self.assertEqual(snap["runs"], [])
                self.assertEqual(snap["tree"], {})
                self.assertNotIn("pferd.cfg", snap["dataFiles"])


class IliasKalenderTest(unittest.TestCase):
    """deadlines.refresh (ILIAS-Kalender nach dem Abruf) nimmt dieselbe Auswahl wie sync.py: ein Eintrag, der sich als
    Moodle-Kurs ausgibt, bekommt keine ILIAS-Termine, auch wenn seine Id wie ein ILIAS-Kurs aussieht (Prüfer R23)."""

    def test_keine_ilias_termine_fuer_moodle_eintraege(self) -> None:
        from datetime import date, datetime, timedelta, timezone
        from unittest import mock

        from studi_sync import deadlines as dl
        from studi_sync.common import CONFIG

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        for f in (dl.DEADLINES, dl.PARENTS):
            self.addCleanup(f.unlink, missing_ok=True)
        cfg = json.loads(saved)
        cfg["courses"] = [{"id": "crs-101", "kind": "crs", "refId": "101", "title": "Kurs A", "selected": True},
                          FAKE_MOODLE, MOODLE]
        CONFIG.write_text(json.dumps(cfg))
        dl.PARENTS.write_text(json.dumps({"exc/1": ["crs-101"], "exc/2": ["crs-77"], "exc/3": ["crs-101", "crs-77"]}))
        day = date.today() + timedelta(days=2)

        def event(obj: str, title: str) -> dict[str, Any]:
            return {"start": datetime.now(timezone.utc) + timedelta(days=2), "url": "", "location": None,
                    "info": {"object": obj, "day": day, "title": title, "time": "by 10:00", "kind": "abgabe",
                             "category": "exercise"}}

        events = [event("exc/1", "Blatt 1"), event("exc/2", "Blatt 2"), event("exc/3", "Blatt 3")]
        with mock.patch.object(dl, "fetch_ics", lambda _s: ""), mock.patch.object(dl, "parse_events", lambda _t: events), \
                mock.patch.object(dl, "classify", lambda ev: ev["info"]):
            result = dl.refresh(None)  # type: ignore[arg-type]
        got = sorted((d["courseId"], d["title"]) for d in result["deadlines"])
        self.assertEqual(got, [("crs-101", "Blatt 1"), ("crs-101", "Blatt 3")])  # Blatt 2 (nur unter crs-77) fehlt


class IpadVorpruefungTest(unittest.TestCase):
    """appapi/session.py _precheck (iPad: startSync antwortet sofort) prüft wie sync.sync(): nur Moodle-Kurse gewählt
    → gleich „Pick at least one course first“ statt eines Abrufs, der im Hintergrund still scheitert (Prüfer R23)."""

    def test_wie_sync(self) -> None:
        from studi_sync.appapi import session
        from studi_sync.common import CONFIG

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        base = {**json.loads(saved), "username": "golden-test", "targetDir": str(tests.TARGET_DIR)}
        CONFIG.write_text(json.dumps({**base, "courses": [MOODLE, FAKE_MOODLE]}))
        self.assertEqual(session._precheck(), session._fail("not_configured", "Pick at least one course first."))
        lenient = {"id": "crs-5", "refId": 5, "kind": "crs", "title": "Alt", "selected": 1}  # wie heute: zählt
        CONFIG.write_text(json.dumps({**base, "courses": [MOODLE, lenient]}))
        self.assertIsNone(session._precheck())


class PferdCoursesTest(unittest.TestCase):
    def test_wie_heute_ohne_moodle(self) -> None:
        """Die ILIAS-Auswahl bleibt so locker wie heute (`selected` wahr, keine Id-Prüfung); nur Moodle fällt weg."""
        lenient = {"id": "crs-5", "refId": 5, "kind": "crs", "title": "Alt", "selected": 1}  # heute dabei, bleibt dabei
        old_style = {"id": "grp-9", "kind": "grp", "refId": "9", "title": "Gruppe", "selected": "ja"}
        off = {"id": "crs-6", "refId": "6", "kind": "crs", "title": "Aus", "selected": False}
        cfg: dict[str, Any] = {"courses": [lenient, MOODLE, old_style, FAKE_MOODLE, BROKEN_MOODLE, off, "kaputt", None,
                                           {"id": "mdl-1", "refId": "1", "selected": True}]}
        self.assertEqual(sources.ilias_pferd_courses(cfg), [lenient, old_style])
        for bad in ({}, {"courses": None}, {"courses": "x"}, None, []):
            self.assertEqual(sources.ilias_pferd_courses(bad), [])
        self.assertTrue(sources.claims_moodle({"id": "mdl-"}))
        self.assertTrue(sources.claims_moodle({"id": 5, "source": "moodle"}))
        self.assertFalse(sources.claims_moodle({"id": "crs-1", "source": "ilias"}))
        self.assertFalse(sources.claims_moodle("mdl-1"))

    def test_echte_konfiguration_unveraendert(self) -> None:
        """Mit Rayyans echter config.json (Momentaufnahme, nur gelesen) nimmt sync.py genau dieselben Kurse wie vorher."""
        if not SNAPSHOT_CONFIG_PATH.is_file():
            if tests.DEV_DIR.is_dir():
                self.fail(f"Momentaufnahme fehlt: {SNAPSHOT_CONFIG_PATH}")
            self.skipTest("keine Momentaufnahme")
        cfg = json.loads(SNAPSHOT_CONFIG_PATH.read_text(encoding="utf-8"))
        before = [c for c in cfg.get("courses", []) if c.get("selected")]  # Regel vor Runde 23
        self.assertTrue(before)
        self.assertEqual(sources.ilias_pferd_courses(cfg), before)


if __name__ == "__main__":
    unittest.main()

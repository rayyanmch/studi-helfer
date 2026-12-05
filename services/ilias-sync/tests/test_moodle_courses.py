"""Kursliste aus Moodle (studi_sync/moodle/courses.py): offline aus den Fixtures, Semester-Regel einzeln, live."""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from studi_sync.common import AppError
from studi_sync.moodle import courses
from studi_sync.moodle.client import MoodleClient, MoodleSite

FIX = Path(__file__).resolve().parent / "fixtures" / "moodle"
MANIFEST = json.loads((FIX / "manifest.json").read_text())
BERLIN = ZoneInfo("Europe/Berlin")
RECORDED = datetime.fromisoformat(MANIFEST["generated"]).astimezone(BERLIN).date()
KEYS = ("id", "kind", "refId", "title", "semester", "parent", "suggested")


def ts(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, 12, tzinfo=BERLIN).timestamp())


def expected() -> dict[str, dict[str, Any]]:
    """Erwartung aus dem Manifest (unabhängig vom Code): Titel, Ordo-Semester, Vorschlag = laufend."""
    return {f"mdl-{c['id']}": {"title": c["title"], "semester": c["semester"], "suggested": c["semester"] == "current"}
            for c in MANIFEST["courses"]}


class FixtureTest(unittest.TestCase):
    def test_kursliste_aus_fixture(self) -> None:
        raw = json.loads((FIX / "users_courses.json").read_text())["response"]
        got = courses.to_courses(raw, RECORDED)
        want = expected()
        self.assertEqual({c["id"] for c in got}, set(want))
        for c in got:
            with self.subTest(course=c["title"]):
                self.assertEqual(set(c), set(KEYS) | {"source"})  # Form wie ilias.list_courses() + Quelle
                self.assertEqual((c["kind"], c["parent"], c["source"], c["refId"]), ("crs", None, "moodle", c["id"][4:]))
                self.assertEqual({k: c[k] for k in ("title", "semester", "suggested")}, want[c["id"]])
        self.assertEqual([c["semester"] for c in got], sorted((c["semester"] for c in got),
                                                              key=lambda s: {"current": 0, "unknown": 1, "past": 2}[s]))
        self.assertIn("Grundlagen der BWL & Rechnungswesen", [c["title"] for c in got])  # einmal entschlüsselt

    def test_kaputte_antwort(self) -> None:
        with self.assertRaises(AppError):
            courses.to_courses({"exception": "x"}, RECORDED)
        self.assertEqual(courses.to_courses([None, {"id": "7"}, {"id": True}, {"id": 0}, {"fullname": "ohne Id"}], RECORDED), [])


class SemesterRuleTest(unittest.TestCase):
    TODAY = date(2026, 12, 5)

    def course(self, start: Any, end: Any, title: str = "Kurs", hidden: bool = False, fmt: str = "topics",
               cid: int = 5) -> dict[str, Any]:
        conv = lambda d: ts(d) if isinstance(d, date) else (d or 0)  # noqa: E731
        return {"id": cid, "fullname": title, "startdate": conv(start), "enddate": conv(end), "hidden": hidden, "format": fmt}

    def test_regeln(self) -> None:
        t = self.TODAY
        cases = [
            ("laufend", t - timedelta(weeks=8), t + timedelta(weeks=10), "topics", "current"),
            ("neu, ohne Ende", t - timedelta(weeks=8), None, "topics", "current"),
            ("Dauerkurs ohne Ende", date(2019, 4, 1), None, "topics", "unknown"),
            ("Sammlung über Jahre", date(2024, 10, 1), date(2030, 9, 30), "topics", "unknown"),
            ("künftig (> 30 Tage)", t + timedelta(weeks=6), t + timedelta(weeks=20), "topics", "unknown"),
            ("beginnt bald (7 Tage)", t + timedelta(days=7), t + timedelta(weeks=15), "topics", "current"),
            ("vergangen", date(2026, 4, 13), date(2026, 7, 17), "topics", "past"),
            # Wochenformat mit wenigen Abschnitten: Moodle setzt das Ende selbst zu früh, Beginn in diesem Semester
            ("automaticenddate Wochenformat", t - timedelta(weeks=8), t - timedelta(weeks=4), "weeks", "current"),
            ("Ende von Hand, Themenformat", t - timedelta(weeks=8), t - timedelta(weeks=4), "topics", "past"),
            ("Vorkurs September", date(2026, 9, 7), date(2026, 10, 2), "topics", "past"),
            ("Titel mit Semester zählt nicht", t - timedelta(weeks=8), t + timedelta(weeks=10), "topics", "current"),
            # Moodles Standard: Ende = Beginn + 1 Jahr (courseduration). Kurs aus dem Sommersemester → nicht laufend
            ("SoSe mit Standard-Ende", date(2026, 4, 13), date(2027, 4, 13), "topics", "unknown"),
            ("dieses Semester mit Standard-Ende", date(2026, 10, 12), date(2027, 10, 12), "topics", "current"),
            ("Jahreskurs von Hand, im Semester begonnen", date(2026, 9, 1), date(2027, 7, 31), "topics", "current"),
            ("SoSe bis Ende Oktober (Nachprüfung)", date(2026, 4, 13), date(2026, 10, 31), "topics", "past"),
        ]
        for name, start, end, fmt, want in cases:
            with self.subTest(name):
                title = "Mathe [WS25/26]" if "Titel" in name else "Kurs"
                self.assertEqual(courses.classify(self.course(start, end, title, fmt=fmt), t), want)
        self.assertEqual(courses.classify(self.course(date(2026, 10, 5), date(2026, 10, 9)), date(2027, 2, 20)), "past")  # O-Woche
        self.assertEqual(courses.classify(self.course(date(2026, 10, 12), date(2027, 2, 5), fmt="weeks"),
                                          date(2027, 3, 10)), "past")  # März: Wintersemester ist vorbei

    def test_kaputte_werte(self) -> None:
        t = self.TODAY
        for start, end in ((1791151200000, 1802041200000), (10 ** 20, 2 ** 63), ("x", None), (True, False), (-5, -1)):
            with self.subTest(start=start, end=end):
                self.assertEqual(courses.classify(self.course(start, end), t), "unknown")
        for title in ("Tutorium ab 31.04.2027", "Klausur 29.02.2027", "Hauptseminar: Die Waffen-SS 1939–1945"):
            with self.subTest(title=title):
                self.assertEqual(courses.classify(self.course(t - timedelta(weeks=8), t + timedelta(weeks=10), title), t),
                                 "current")

    def test_titel_genau_einmal_entschluesselt(self) -> None:
        """Moodle maskiert „&“ einmal; ein Name, der wirklich „&lt;“ enthält, darf nicht zu „<“ werden."""
        self.assertEqual(courses.title_of({"id": 1, "fullname": "Märkte &amp; Preise"}), "Märkte & Preise")
        self.assertEqual(courses.title_of({"id": 1, "fullname": "HTML: &amp;lt;div&amp;gt;"}), "HTML: &lt;div&gt;")

    def test_grenzen(self) -> None:
        """Grenzfälle aus dem Test der Tests (R12): 30 Tage, Mitternacht in Berlin, Ende nach 2100 ohne Beginn."""
        t = self.TODAY
        self.assertEqual(courses.classify(self.course(t + timedelta(days=30), None), t), "current")
        self.assertEqual(courses.classify(self.course(t + timedelta(days=31), None), t), "unknown")
        start = int(datetime(2026, 9, 1, 0, 30, tzinfo=BERLIN).timestamp())  # = 31. August in UTC
        self.assertEqual(courses.classify(self.course(start, None), t), "current")
        self.assertEqual(courses.classify(self.course(None, 7258118400), t), "unknown")

    def test_semesterbeginn(self) -> None:
        self.assertEqual(courses.semester_start(date(2026, 12, 5)), date(2026, 9, 1))
        self.assertEqual(courses.semester_start(date(2027, 2, 10)), date(2026, 9, 1))
        self.assertEqual(courses.semester_start(date(2027, 3, 1)), date(2027, 3, 1))
        self.assertEqual(courses.semester_start(date(2027, 8, 31)), date(2027, 3, 1))
        self.assertEqual(courses.semester_start(date(2027, 9, 1)), date(2027, 9, 1))

    def test_ausgeblendet_nicht_vorgeschlagen(self) -> None:
        t = self.TODAY
        raw = [self.course(t - timedelta(weeks=8), None, "Sichtbar"),
               self.course(t - timedelta(weeks=8), None, "Ausgeblendet", hidden=True, cid=6)]
        got = {c["title"]: c["suggested"] for c in courses.to_courses(raw, t)}
        self.assertEqual(got, {"Sichtbar": True, "Ausgeblendet": False})

    def test_einrichtung_vor_vorlesungsbeginn(self) -> None:
        """5. Oktober: Vorkurs vorbei, Dauerkurs, echte Kurse beginnen am 12. → die echten werden vorgeschlagen."""
        today = date(2026, 10, 5)
        raw = [self.course(date(2026, 9, 7), date(2026, 10, 2), "Vorkurs Mathematik", cid=1),
               self.course(date(2019, 4, 1), None, "Studienberatung Informatik", cid=2),
               self.course(date(2026, 10, 12), date(2027, 2, 5), "Algorithmen und Datenstrukturen", fmt="weeks", cid=3),
               self.course(date(2026, 10, 12), date(2027, 2, 5), "Mathe I", cid=4)]
        got = {c["title"]: (c["semester"], c["suggested"]) for c in courses.to_courses(raw, today)}
        self.assertEqual(got, {"Vorkurs Mathematik": ("past", False), "Studienberatung Informatik": ("unknown", False),
                               "Algorithmen und Datenstrukturen": ("current", True), "Mathe I": ("current", True)})

    def test_ohne_laufende_kurse_die_unbekannten(self) -> None:
        t = self.TODAY
        raw = [self.course(t + timedelta(weeks=8), None, "Vorkurs"), self.course(date(2026, 4, 1), date(2026, 7, 1), "Alt", cid=6)]
        got = {c["title"]: c["suggested"] for c in courses.to_courses(raw, t)}
        self.assertEqual(got, {"Vorkurs": True, "Alt": False})

    def test_sortierung(self) -> None:
        t = self.TODAY
        raw = [self.course(t - timedelta(weeks=1), None, "b-Kurs", cid=1), self.course(t - timedelta(weeks=1), None, "A-Kurs", cid=2),
               self.course(date(2026, 4, 1), date(2026, 7, 1), "Alt", cid=3), self.course(t + timedelta(weeks=8), None, "Zukunft", cid=4)]
        self.assertEqual([c["title"] for c in courses.to_courses(raw, t)], ["A-Kurs", "b-Kurs", "Zukunft", "Alt"])
        mixed = [self.course(t - timedelta(weeks=1), None, "B-Kurs", cid=1), self.course(t - timedelta(weeks=1), None, "a-Kurs", cid=2)]
        self.assertEqual([c["title"] for c in courses.to_courses(mixed, t)], ["a-Kurs", "B-Kurs"])  # ohne Groß/Klein
        same = [self.course(t - timedelta(weeks=1), None, "Gleich", cid=10), self.course(t - timedelta(weeks=1), None, "Gleich", cid=9)]
        self.assertEqual([c["id"] for c in courses.to_courses(same, t)], ["mdl-9", "mdl-10"])  # Id als Zahl


class LiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)

    def test_kursliste_live(self) -> None:
        manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())
        site = MoodleSite(self.url)
        token = site.login_password("student1", "ordo-test-PW-1")
        mc = MoodleClient(site.url, token)
        try:
            got = {c["id"]: c for c in courses.list_courses(mc)}
        finally:
            mc.close()
            site.close()
        for c in manifest["courses"]:
            with self.subTest(course=c["key"]):
                g = got[f"mdl-{c['id']}"]
                self.assertEqual(set(g), set(KEYS) | {"source"})
                self.assertEqual((g["title"], g["semester"], g["suggested"]),
                                 (c["title"], c["semester"], c["semester"] == "current"))
        order = [c for c in got.values()]
        self.assertEqual(list(got), [c["id"] for c in sorted(order, key=lambda c: (
            {"current": 0, "unknown": 1, "past": 2}[c["semester"]], c["title"].lower(), int(c["refId"])))])


if __name__ == "__main__":
    unittest.main()

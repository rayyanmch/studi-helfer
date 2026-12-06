"""Lücken-Tests aus dem Test der Tests in Prüfrunde 18 (Moodle-Fristen und Sperre des Test-Moodles), vom Agenten
vorgeschlagen und übernommen: jeder ist mit dem Original grün und mit dem im Test genannten eingebauten Fehler rot.
Laufen ohne Test-Moodle; die Sperr-Tests nutzen einen eigenen Ordner über ORDO_MOODLE_DEV.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import io
import json
import os
import tempfile
import unicodedata
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from studi_sync.common import AppError
from studi_sync.deadlines import PAST_DAYS
from studi_sync.moodle import deadlines as md
from tests.test_moodle_deadlines import BASE, BERLIN, MANIFEST, RECORDED, FixtureClient, Synthetic, ts

TODAY = date(2027, 1, 10)


def assignment(cid: int = 5, aid: int = 1, name: str = "Blatt", due: int = 0, cmid: Any = 2) -> dict[str, Any]:
    a: dict[str, Any] = {"id": aid, "name": name, "duedate": due}
    if cmid is not None:
        a["cmid"] = cmid
    return a


class TitleGapTest(unittest.TestCase):
    def test_titel_nfc(self) -> None:
        """Fehler „NFC weg“: zerlegte Umlaute (Namen vom Mac hochgeladen, U+0308) kommen als ein Zeichen an, sonst
        stehen in der App und in der Suche zwei Schreibweisen desselben Titels."""
        got = md.clean_title("Übung 3 – Flächen")
        self.assertEqual(got, "Übung 3 – Flächen")
        self.assertTrue(unicodedata.is_normalized("NFC", got))


class QuizGapTest(unittest.TestCase):
    def test_mehrtaegiger_test_mit_pruefungswort_ist_abgabe(self) -> None:
        """Fehler „Klausur auch mehrtägig“: Der vorhandene Fall in test_klausur_test heißt „Probeklausur“, das trifft
        EXAM (Wortgrenze vor „klausur“) gar nicht, prüft also die Mehrtägig-Regel nicht. Hier mit echtem Prüfungswort:
        Tage offen → Abgabe bis zum Schluss, kein Zeitfenster ab Öffnen."""
        opened, close = ts(2026, 12, 9, 8, 0), ts(2026, 12, 16, 23, 59)
        for title in ("Zwischentest Kapitel 4", "Klausur (online, eine Woche offen)"):
            with self.subTest(title=title):
                self.assertTrue(md.EXAM.search(title))
                self.assertEqual(md.quiz_fields(opened, close, title), ("2026-12-16", "by 23:59", "abgabe", close))


class BoundaryGapTest(unittest.TestCase):
    def test_grenze_tests_am_angezeigten_tag(self) -> None:
        """Fehler „Grenze bei Tests am Zeitstempel“: Ein Test mit Schluss 00:00 wird am Vortag „by midnight“ gezeigt
        und fällt wie Aufgaben am Tag X+15 weg (gemessen am angezeigten Tag, nicht am Zeitstempel)."""
        c = Synthetic(mod_quiz_get_quizzes_by_courses={"quizzes": [
            {"course": 5, "name": "Online-Quiz 4", "coursemodule": 9, "timeclose": ts(2027, 1, 1, 0, 0)}]})
        first = md.collect(c, [5], date(2027, 1, 14))[0]  # type: ignore[arg-type]
        self.assertEqual([(e["date"], e["time"]) for e in first], [("2026-12-31", "by midnight")])
        self.assertEqual(md.collect(c, [5], date(2027, 1, 15))[0], [])  # type: ignore[arg-type]

    def test_grenze_termine_am_aeltesten_tag(self) -> None:
        """Fehler „Grenze bei Termen um einen Tag verschoben“: Ein Kurs-Termin am ältesten Tag (heute − 14) bleibt,
        einer am Tag davor nicht (Moodle liefert je nach Abfrage auch ältere)."""
        oldest = TODAY - timedelta(days=PAST_DAYS)
        before = oldest - timedelta(days=1)
        events = [{"id": 1, "courseid": 5, "eventtype": "course", "name": "Tutorium",
                   "timestart": ts(oldest.year, oldest.month, oldest.day, 10), "timeduration": 3600},
                  {"id": 2, "courseid": 5, "eventtype": "course", "name": "Tutorium",
                   "timestart": ts(before.year, before.month, before.day, 10), "timeduration": 3600}]
        c = Synthetic(core_calendar_get_calendar_events={"events": events},
                      core_calendar_get_calendar_event_by_id={"event": {}})
        entries, _ = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual([e["date"] for e in entries], [oldest.isoformat()])


class StatusGapTest(unittest.TestCase):
    def test_kein_abgabestand_fuer_lange_vergangene_aufgaben(self) -> None:
        """Fehler „STATUS_HORIZON weg“: Für Aufgaben, die länger als PAST_DAYS + STATUS_HORIZON vorbei sind, wird der
        Abgabestand nicht abgefragt (kostet je Aufgabe eine Abfrage und legt in Moodle einen leeren Eintrag an)."""
        horizon = PAST_DAYS + md.STATUS_HORIZON
        old, recent = TODAY - timedelta(days=horizon + 1), TODAY - timedelta(days=horizon - 1)
        asked: list[int] = []
        c = Synthetic(
            mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
                assignment(aid=1, name="Blatt 1", due=ts(old.year, old.month, old.day, 10), cmid=11),
                assignment(aid=2, name="Blatt 2", due=ts(recent.year, recent.month, recent.day, 10), cmid=12)]}]},
            mod_assign_get_submission_status=lambda p: asked.append(p["assignid"]) or {})
        entries, _ = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual(asked, [2])  # nur die jüngere (Verlängerung dort noch denkbar)
        self.assertEqual(entries, [])  # beide zu alt für die Anzeige

    def test_verbot_der_termin_details_nur_einmal(self) -> None:
        """Fehler „Verbot bei Termin-Details nicht gemerkt“: Verbietet die Uni core_calendar_get_calendar_event_by_id,
        wird es in diesem Lauf nicht für jeden weiteren Termin (andere Serien) noch einmal gefragt."""
        def deny(_p: Any) -> Any:
            raise AppError("access_denied", "nein")

        events = [{"id": 10 + i, "courseid": 5, "eventtype": "course", "name": f"Sprechstunde {i}",
                   "timestart": ts(2027, 1, 11 + i, 14), "timeduration": 3600} for i in range(5)]
        c = Synthetic(core_calendar_get_calendar_events={"events": events},
                      core_calendar_get_calendar_event_by_id=deny)
        entries, problems = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual(c.calls.count("core_calendar_get_calendar_event_by_id"), 1)
        self.assertEqual(len(entries), 5)
        self.assertEqual({e["location"] for e in entries}, {None})
        self.assertEqual(problems, ["Moodle: couldn't read event details (not allowed by your university's Moodle)"])


class MergeGapTest(unittest.TestCase):
    def test_gleiche_id_abgegeben_per_oder(self) -> None:
        """Fehler „submitted nicht per ODER“: Zwei gleichnamige Aufgaben am selben Tag (z. B. je Gruppe eine), nur die
        zweite abgegeben → die eine Frist gilt als abgegeben."""
        due = ts(2027, 1, 20, 12)
        c = Synthetic(
            mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
                assignment(aid=1, name="Blatt 7", due=due, cmid=11), assignment(aid=2, name="Blatt 7", due=due, cmid=12)]}]},
            mod_assign_get_submission_status=lambda p: {"lastattempt": {"submission": {
                "status": "submitted" if p["assignid"] == 2 else "new"}}})
        entries, _ = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual([(e["title"], e["submitted"]) for e in entries], [("Blatt 7", True)])
        self.assertTrue(entries[0]["url"].endswith("/mod/assign/view.php?id=11"))  # der erste bleibt


class FieldGapTest(unittest.TestCase):
    def test_urls_termin_und_aufgabe_ohne_cmid(self) -> None:
        """Fehler „falsche url“ bei Kurs-Terminen bzw. bei Aufgaben ohne cmid: beide zeigen auf die Kursseite."""
        c = Synthetic(
            mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
                assignment(aid=31, name="Blatt", due=ts(2027, 1, 20, 12), cmid=None)]}]},
            core_calendar_get_calendar_events={"events": [{"id": 77, "courseid": 5, "eventtype": "course",
                                                           "name": "Vorlesung", "timestart": ts(2027, 1, 21, 10),
                                                           "timeduration": 5400}]},
            core_calendar_get_calendar_event_by_id={"event": {"location": "HS 1"}})
        entries, _ = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual({e["category"]: e["url"] for e in entries},
                         {"exercise": f"{BASE}/course/view.php?id=5", "session": f"{BASE}/course/view.php?id=5"})

    def test_klausur_test_start_ist_oeffnen(self) -> None:
        """Fehler „start = Schluss“ in collect: Bei einem Klausur-Test zählt der Beginn (Öffnen), wie bei ILIAS."""
        c = Synthetic(mod_quiz_get_quizzes_by_courses={"quizzes": [
            {"course": 5, "name": "Zwischentest", "coursemodule": 9, "timeopen": ts(2027, 1, 20, 8),
             "timeclose": ts(2027, 1, 20, 9)}]})
        entries, _ = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual([(e["kind"], e["time"]) for e in entries], [("klausur", "08:00–09:00")])
        self.assertEqual(datetime.fromisoformat(entries[0]["start"]), datetime(2027, 1, 20, 8, tzinfo=BERLIN))

    def test_termine_nur_gewaehlte_kurse(self) -> None:
        """Fehler „Termine nicht nach wanted gefiltert“: Liefert Moodle einen Termin eines anderen Kurses mit (z. B.
        Gruppen-Termin), kommt er nicht in die Fristen."""
        c = Synthetic(core_calendar_get_calendar_events={"events": [
            {"id": 1, "courseid": 6, "eventtype": "course", "name": "Fremd", "timestart": ts(2027, 1, 20, 10),
             "timeduration": 0},
            {"id": 2, "courseid": 5, "eventtype": "course", "name": "Eigen", "timestart": ts(2027, 1, 20, 12),
             "timeduration": 0}]},
            core_calendar_get_calendar_event_by_id={"event": {}})
        entries, _ = md.collect(c, [5], TODAY)  # type: ignore[arg-type]
        self.assertEqual([(e["courseId"], e["title"]) for e in entries], [("mdl-5", "Eigen")])


class RefreshGapTest(unittest.TestCase):
    def test_refresh_bei_appfehler_bleibt_alte_datei(self) -> None:
        """Fehler „refresh schreibt bei AppError“: Netz weg oder Anmeldung abgelaufen mitten im Abruf → AppError
        nach oben, die letzte gute moodle-deadlines.json bleibt stehen (sonst wären alle Fristen weg)."""
        class Offline(FixtureClient):
            def call(self, function: str, **params: Any) -> Any:
                if function == "core_calendar_get_calendar_events":
                    raise AppError("unreachable", "offline")
                return super().call(function, **params)

        md.MOODLE_DEADLINES.write_text('{"alt": true}')
        self.addCleanup(md.MOODLE_DEADLINES.unlink, missing_ok=True)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(AppError) as cm:
                md.refresh(Offline(), [c["id"] for c in MANIFEST["courses"]], RECORDED)  # type: ignore[arg-type]
        self.assertEqual(cm.exception.code, "unreachable")
        self.assertEqual(json.loads(md.MOODLE_DEADLINES.read_text()), {"alt": True})


class MoodleLockGapTest(unittest.TestCase):
    """dev/moodle/moodlelock.py ohne Test-Moodle: eigener Ordner über ORDO_MOODLE_DEV (Sperre und Markierung)."""

    def setUp(self) -> None:
        self.ml = tests.moodlelock()
        tmp = tempfile.TemporaryDirectory(prefix="ordo-lock-")
        self.addCleanup(tmp.cleanup)
        old = os.environ.get("ORDO_MOODLE_DEV")
        os.environ["ORDO_MOODLE_DEV"] = tmp.name
        self.addCleanup(lambda: os.environ.__setitem__("ORDO_MOODLE_DEV", old) if old is not None
                        else os.environ.pop("ORDO_MOODLE_DEV", None))
        self.assertEqual(self.ml.dev_dir(), Path(tmp.name))

    def lock(self, exclusive: bool) -> Any:
        lk = self.ml.Lock(exclusive=exclusive, wait=0.3)
        self.addCleanup(lk.release)
        return lk

    def test_allein_schliesst_geteilt_aus(self) -> None:
        """Fehler „Sperre immer geteilt“: Hält ein Schreiber die Sperre allein, bekommt ein Leser sie nicht (sonst
        sähe ein paralleler Lauf die ersetzte Datei)."""
        writer = self.lock(True).acquire()
        with self.assertRaises(TimeoutError):
            self.lock(False).acquire()
        writer.release()
        self.lock(False).acquire()  # danach wieder frei

    def test_set_mode_wechselt_wirklich(self) -> None:
        """Fehler „set_mode wechselt nur das Feld“: Die Heilung (lock_test_moodle) wechselt auf allein; das muss auf
        einen zweiten Leser warten und danach weitere Leser aussperren."""
        a, b = self.lock(False).acquire(), self.lock(False).acquire()
        with self.assertRaises(TimeoutError):
            a.set_mode(True)
        b.release()
        a.set_mode(True)
        self.assertTrue(a.exclusive)
        with self.assertRaises(TimeoutError):
            self.lock(False).acquire()

    def test_kaputte_markierung_zaehlt_als_vorhanden(self) -> None:
        """Fehler „read_marker ignoriert kaputte Datei“: Eine halb geschriebene oder kaputte Markierung heißt
        trotzdem „Test-Moodle noch verändert“ (sonst würde nie geheilt)."""
        self.assertIsNone(self.ml.read_marker())
        for raw in ("{kaputt", "[1, 2]", ""):
            with self.subTest(raw=raw):
                self.ml.marker_path().write_text(raw)
                self.assertEqual(self.ml.read_marker(), {})
        self.ml.write_marker({"cmid": 1})
        self.assertEqual(self.ml.read_marker(), {"cmid": 1})
        self.ml.clear_marker()
        self.assertIsNone(self.ml.read_marker())


if __name__ == "__main__":
    unittest.main()

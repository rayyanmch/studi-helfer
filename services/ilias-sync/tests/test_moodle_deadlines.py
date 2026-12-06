"""Fristen aus Moodle (studi_sync/moodle/deadlines.py): offline aus den Fixtures gegen die Erwartung im Manifest,
Regeln einzeln, live gegen das Test-Moodle."""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import copy
import io
import json
import re
import unicodedata
import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from studi_sync.common import AppError
from studi_sync.deadlines import deadline_id
from studi_sync.moodle import deadlines as md
from studi_sync.moodle.client import MoodleClient, MoodleSite

FIX = Path(__file__).resolve().parent / "fixtures" / "moodle"
MANIFEST = json.loads((FIX / "manifest.json").read_text())
BERLIN = ZoneInfo("Europe/Berlin")
RECORDED = datetime.fromisoformat(MANIFEST["generated"]).astimezone(BERLIN).date()
BASE = MANIFEST["wwwroot"].rstrip("/")


def fixture(name: str) -> Any:
    return json.loads((FIX / f"{name}.json").read_text())["response"]


def slug(name: str) -> str:
    """Wie record_fixtures.slug (Dateinamen der Fixtures)."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "x"


class FixtureClient:
    """Liefert die aufgenommenen Antworten je Funktion (Abgabestand je Aufgabe, Termine je Kurs zusammengeführt)."""

    url = BASE

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.deny: set[str] = set()
        self.assignments = fixture("assignments")
        self.key_of = {c["id"]: c["key"] for c in MANIFEST["courses"]}

    def call(self, function: str, **params: Any) -> Any:
        self.calls.append((function, params))
        if function in self.deny:
            raise AppError("access_denied", "nicht erlaubt")
        if function == "mod_assign_get_assignments":
            return copy.deepcopy(self.assignments)
        if function == "mod_assign_get_submission_status":
            for c in self.assignments["courses"]:
                for a in c["assignments"]:
                    if a["id"] == params["assignid"]:
                        return fixture(f"submission_status_{self.key_of[c['id']]}_{slug(a['name'])}")
            raise AssertionError(params)
        if function == "mod_quiz_get_quizzes_by_courses":
            return fixture("quizzes")
        if function == "core_calendar_get_calendar_events":
            events = []
            for cid in params["events"]["courseids"]:
                events += fixture(f"calendar_events_{self.key_of[cid]}")["events"]
            return {"events": events, "warnings": []}
        if function == "core_calendar_get_calendar_event_by_id":
            for c in MANIFEST["courses"]:
                for ev in c["events"]:
                    if ev["id"] == params["eventid"]:
                        return fixture(f"calendar_event_{c['key']}_{slug(ev['name'])}")
            raise AssertionError(params)
        raise AssertionError(function)


def check_against_manifest(test: unittest.TestCase, manifest: dict[str, Any], entries: list[dict[str, Any]]) -> None:
    """Erwartung je Frist und Termin aus dem Manifest (unabhängig vom Code)."""
    by_key = {(e["courseId"], e["title"]): e for e in entries}
    expected_keys = set()
    for c in manifest["courses"]:
        cid = f"mdl-{c['id']}"
        for d in c["deadlines"]:
            with test.subTest(course=c["key"], deadline=d["name"]):
                got = by_key.get((cid, d["name"]))
                if d["expected"] == "none":
                    test.assertIsNone(got)
                    continue
                expected_keys.add((cid, d["name"]))
                test.assertIsNotNone(got, d["name"])
                exp = d["expected"]
                test.assertEqual((got["date"], got["time"], got["kind"], got["submitted"]),
                                 (exp["date"], exp["time"], exp["kind"], exp["done"]))
                test.assertEqual((got["category"], got["source"]), ("exercise", "Moodle"))
                test.assertEqual(got["id"], deadline_id(cid, d["name"], exp["date"]))
                test.assertIn(f"/mod/{d['modname']}/view.php?id={d['cmid']}", got["url"])
        for ev in c["events"]:
            with test.subTest(course=c["key"], event=ev["name"]):
                expected_keys.add((cid, ev["name"]))
                got = by_key[(cid, ev["name"])]
                exp = ev["expected"]
                test.assertEqual((got["date"], got["time"], got["kind"], got["location"]),
                                 (exp["date"], exp["time"], exp["kind"], exp["location"]))
                test.assertEqual((got["category"], got["submitted"]), ("session", False))
    test.assertEqual(set(by_key), expected_keys)  # nichts darüber hinaus (versteckte Aufgabe, Nutzer-Termine …)


class FixtureTest(unittest.TestCase):
    def test_fristen_gleich_manifest(self) -> None:
        client = FixtureClient()
        entries, problems = md.collect(client, [c["id"] for c in MANIFEST["courses"]], RECORDED)  # type: ignore[arg-type]
        self.assertEqual(problems, [])
        check_against_manifest(self, MANIFEST, entries)
        for e in entries:
            self.assertEqual(set(e), {"id", "courseId", "title", "date", "time", "kind", "category", "source", "start",
                                      "url", "location", "submitted"})
            self.assertEqual(datetime.fromisoformat(e["start"]).utcoffset() is not None, True)
        # Termine: ohne Nutzer- und Seiten-Termine, ab dem ältesten Tag (ohne timestart liefert Moodle alles ab 0)
        cal = next(p for f, p in client.calls if f == "core_calendar_get_calendar_events")
        self.assertEqual((cal["options"]["userevents"], cal["options"]["siteevents"]), (0, 0))
        self.assertLess(cal["options"]["timestart"], datetime(RECORDED.year, RECORDED.month, RECORDED.day,
                                                              tzinfo=BERLIN).timestamp())

    def test_eine_quelle_verboten(self) -> None:
        client = FixtureClient()
        client.deny.add("mod_quiz_get_quizzes_by_courses")
        entries, problems = md.collect(client, [c["id"] for c in MANIFEST["courses"]], RECORDED)  # type: ignore[arg-type]
        self.assertEqual(problems, ["Moodle: couldn't read the quizzes (not allowed by your university's Moodle)"])
        self.assertTrue(any(e["category"] == "exercise" and e["kind"] == "abgabe" for e in entries))
        self.assertFalse(any("Quiz" in e["title"] or "Zwischentest" in e["title"] for e in entries))

    def test_alte_fristen_fallen_weg(self) -> None:
        later = date(RECORDED.year + 1, RECORDED.month, 1)
        entries, _ = md.collect(FixtureClient(), [c["id"] for c in MANIFEST["courses"]], later)  # type: ignore[arg-type]
        self.assertEqual(entries, [])

    def test_nur_gewaehlte_kurse(self) -> None:
        bwl = next(c for c in MANIFEST["courses"] if c["key"] == "bwl")
        entries, _ = md.collect(FixtureClient(), [bwl["id"]], RECORDED)  # type: ignore[arg-type]
        self.assertTrue(all(e["courseId"] == f"mdl-{bwl['id']}" for e in entries))
        self.assertEqual(md.collect(FixtureClient(), [], RECORDED), ([], []))  # type: ignore[arg-type]

    def test_kurs_ids_beider_formen(self) -> None:
        ids = [c["id"] for c in MANIFEST["courses"]]
        a, _ = md.collect(FixtureClient(), ids, RECORDED)  # type: ignore[arg-type]
        b, _ = md.collect(FixtureClient(), [f"mdl-{i}" for i in ids], RECORDED)  # type: ignore[arg-type]
        self.assertEqual(a, b)
        client = FixtureClient()
        for bad in ("crs-86", "mdl-x", 0, True, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    md.refresh(client, [bad], RECORDED)  # type: ignore[arg-type,list-item]
        self.assertEqual(client.calls, [])  # Moodle gar nicht gefragt

    def test_refresh_schreibt_datei(self) -> None:
        md.MOODLE_DEADLINES.unlink(missing_ok=True)
        self.addCleanup(md.MOODLE_DEADLINES.unlink, missing_ok=True)
        r = md.refresh(FixtureClient(), [c["id"] for c in MANIFEST["courses"]], RECORDED)  # type: ignore[arg-type]
        self.assertEqual(json.loads(md.MOODLE_DEADLINES.read_text()), json.loads(json.dumps(r)))
        self.assertEqual(set(r), {"updatedAt", "deadlines", "problems"})

    def test_unerwartete_antwort_laesst_alte_datei(self) -> None:
        class Exploding(FixtureClient):
            def call(self, function: str, **params: Any) -> Any:
                if function == "mod_quiz_get_quizzes_by_courses":
                    raise KeyError("unerwartete Form")
                return super().call(function, **params)

        md.MOODLE_DEADLINES.write_text('{"alt": true}')
        self.addCleanup(md.MOODLE_DEADLINES.unlink, missing_ok=True)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(AppError) as cm:
                md.refresh(Exploding(), [c["id"] for c in MANIFEST["courses"]], RECORDED)  # type: ignore[arg-type]
        self.assertEqual(cm.exception.code, "moodle_error")
        self.assertEqual(json.loads(md.MOODLE_DEADLINES.read_text()), {"alt": True})  # alte Datei bleibt

    def test_kaputte_eintraege_teilweise(self) -> None:
        class Broken(FixtureClient):
            def call(self, function: str, **params: Any) -> Any:
                if function == "mod_quiz_get_quizzes_by_courses":
                    return {"quizzes": [{"course": MANIFEST["courses"][0]["id"], "timeclose": 1797408000, "name": None,
                                         "coursemodule": "x"}]}
                return super().call(function, **params)

        entries, _ = md.collect(Broken(), [c["id"] for c in MANIFEST["courses"]], RECORDED)  # type: ignore[arg-type]
        broken = [e for e in entries if e["title"] == "Untitled"]  # kaputter Name → „Untitled“, kaputte Id → Kursseite
        self.assertEqual(len(broken), 1)
        self.assertTrue(broken[0]["url"].endswith(f"/course/view.php?id={MANIFEST['courses'][0]['id']}"))


class Synthetic:
    """Kleiner Client mit ausgedachten Antworten (je Funktion eine Funktion der Parameter) und Zähler."""

    url = BASE

    def __init__(self, **answers: Any) -> None:
        self.answers = answers
        self.calls: list[str] = []

    def call(self, function: str, **params: Any) -> Any:
        self.calls.append(function)
        answer = self.answers.get(function, {})
        return answer(params) if callable(answer) else copy.deepcopy(answer)


def ts(*a: int) -> int:
    return int(datetime(*a, tzinfo=BERLIN).timestamp())


class CollectRulesTest(unittest.TestCase):
    """Regeln von collect mit ausgedachten Antworten (Prüfer R17)."""

    TODAY = date(2027, 1, 10)

    def test_klausurtermin_vor_klausurtest(self) -> None:
        """Gleicher Tag: Klausur-Test 08–09 und Kurs-Termin „Klausur“ 10:00 → der Termin steht vorn, damit ihn die
        Doppel-Regel in getDeadlines (nur „exercise“ überlebt) nicht verwirft."""
        c = Synthetic(
            mod_quiz_get_quizzes_by_courses={"quizzes": [{"course": 5, "name": "Zwischentest", "coursemodule": 9,
                                                          "timeopen": ts(2027, 1, 20, 8), "timeclose": ts(2027, 1, 20, 9)}]},
            core_calendar_get_calendar_events={"events": [{"id": 1, "courseid": 5, "eventtype": "course",
                                                           "name": "Klausur Mathe", "timestart": ts(2027, 1, 20, 10),
                                                           "timeduration": 7200}]},
            core_calendar_get_calendar_event_by_id={"event": {"location": "Aula"}})
        entries, _ = md.collect(c, [5], self.TODAY)  # type: ignore[arg-type]
        self.assertEqual([(e["category"], e["time"]) for e in entries], [("session", "10:00–12:00"),
                                                                         ("exercise", "08:00–09:00")])

    def test_gleiche_id_erster_bleibt(self) -> None:
        """Aufgabe und gleichnamiger Kurs-Termin am selben Tag: die Aufgabe bleibt (mit Abgabekreis), abgegeben bleibt."""
        due = ts(2027, 1, 20, 23, 59)
        c = Synthetic(
            mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
                {"id": 1, "cmid": 2, "name": "Abgabe Projektbericht", "duedate": due}]}]},
            mod_assign_get_submission_status={"lastattempt": {"submission": {"status": "submitted"}}},
            core_calendar_get_calendar_events={"events": [{"id": 1, "courseid": 5, "eventtype": "course",
                                                           "name": "Abgabe Projektbericht", "timestart": due,
                                                           "timeduration": 0}]})
        entries, _ = md.collect(c, [5], self.TODAY)  # type: ignore[arg-type]
        self.assertEqual(len(entries), 1)
        self.assertEqual((entries[0]["kind"], entries[0]["category"], entries[0]["submitted"]),
                         ("abgabe", "exercise", True))

    def test_verlaengerung_frueher_als_ueberschreibung(self) -> None:
        c = Synthetic(
            mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
                {"id": 1, "cmid": 2, "name": "Blatt", "duedate": ts(2027, 1, 25, 10)}]}]},
            mod_assign_get_submission_status={"lastattempt": {"extensionduedate": ts(2027, 1, 22, 10)}})
        entries, _ = md.collect(c, [5], self.TODAY)  # type: ignore[arg-type]
        self.assertEqual(entries[0]["date"], "2027-01-25")  # das spätere zählt, wie in Moodle

    def test_verbotene_quelle_nur_einmal(self) -> None:
        def deny(_p: Any) -> Any:
            raise AppError("access_denied", "nein")

        c = Synthetic(
            mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
                {"id": i, "cmid": i, "name": f"Blatt {i}", "duedate": ts(2027, 1, 20, 10)} for i in range(1, 21)]}]},
            mod_assign_get_submission_status=deny)
        entries, problems = md.collect(c, [5], self.TODAY)  # type: ignore[arg-type]
        self.assertEqual(c.calls.count("mod_assign_get_submission_status"), 1)
        self.assertEqual(len(entries), 20)
        self.assertEqual(len(problems), 1)

    def test_ort_je_serie_einmal(self) -> None:
        events = [{"id": 100 + w, "repeatid": 100, "courseid": 5, "eventtype": "course", "name": "Tutorium",
                   "timestart": ts(2027, 1, 11, 14) + w * 7 * 86400, "timeduration": 5400} for w in range(15)]
        c = Synthetic(core_calendar_get_calendar_events={"events": events},
                      core_calendar_get_calendar_event_by_id={"event": {"location": "Raum 1.23"}})
        entries, _ = md.collect(c, [5], self.TODAY)  # type: ignore[arg-type]
        self.assertEqual(len(entries), 15)
        self.assertEqual({e["location"] for e in entries}, {"Raum 1.23"})
        self.assertEqual(c.calls.count("core_calendar_get_calendar_event_by_id"), 1)

    def test_zeitraum_der_termine(self) -> None:
        seen: dict[str, Any] = {}
        c = Synthetic(core_calendar_get_calendar_events=lambda p: seen.update(p) or {"events": []})
        md.collect(c, [5], self.TODAY)  # type: ignore[arg-type]
        self.assertEqual(seen["options"]["timestart"], ts(2026, 12, 27))  # heute − 14 Tage
        self.assertEqual(seen["options"]["timeend"], ts(2027, 1, 10) + 400 * 86400)

    def test_grenze_am_angezeigten_tag(self) -> None:
        """„by midnight“ zählt zum Vortag: Anzeige X bleibt bis X+14 (wie ILIAS), an X+15 nicht mehr."""
        due = ts(2027, 1, 1, 0, 0)  # angezeigt 31.12., „by midnight“
        c = Synthetic(mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
            {"id": 1, "cmid": 2, "name": "Blatt", "duedate": due}]}]})
        self.assertEqual(len(md.collect(c, [5], date(2027, 1, 14))[0]), 1)  # type: ignore[arg-type]
        self.assertEqual(len(md.collect(c, [5], date(2027, 1, 15))[0]), 0)  # type: ignore[arg-type]


class RulesTest(unittest.TestCase):
    def ts(self, *a: int) -> int:
        return int(datetime(*a, tzinfo=BERLIN).timestamp())

    def test_zeiten(self) -> None:
        self.assertEqual(md.due_fields(self.ts(2027, 3, 1, 0, 0)), ("2027-02-28", "by midnight"))
        self.assertEqual(md.due_fields(self.ts(2027, 3, 28, 12, 0)), ("2027-03-28", "by 12:00"))  # Zeitumstellung
        self.assertEqual(md.event_fields(self.ts(2027, 2, 2, 9, 30), 7200), ("2027-02-02", "09:30–11:30"))
        self.assertEqual(md.event_fields(self.ts(2027, 2, 2, 9, 30), 0), ("2027-02-02", "09:30"))
        self.assertEqual(md.event_fields(self.ts(2027, 2, 2, 0, 0), 0), ("2027-02-02", "all day"))
        self.assertEqual(md.event_fields(self.ts(2027, 2, 2, 0, 0), 2 * 86400), ("2027-02-02", "all day"))

    def test_titel_gleich_in_python_und_js(self) -> None:
        """Nach clean_title bleibt als Leerraum nur „ “: Pythons `\\s` und JS' `\\s` (deadlineId in desktop.ts)
        behandeln U+001C–1F, U+0085, U+FEFF verschieden, also müssen die Zeichen vorher weg."""
        for raw, want in (("Blatt&amp;nbsp;1", "Blatt&nbsp;1"), ("Blatt﻿ 2", "Blatt 2"), ("Blatt\x1c3", "Blatt3"),
                          ("A\u0085B", "AB"), ("  Übung  4\n", "Übung 4"), ("", "Untitled"), (None, "Untitled"),
                          ("Märkte &amp; Preise", "Märkte & Preise")):
            with self.subTest(raw=raw):
                got = md.clean_title(raw)
                self.assertEqual(got, want)
                self.assertFalse(re.search(r"[^\S ]", got))  # kein anderer Leerraum als „ “

    def test_id_gleich_wie_deadlineId_in_js(self) -> None:
        """Die Id-Regel aus web/src/lib/desktop.ts (echte Zeile, mit Node ausgeführt) ergibt für bereinigte Titel
        dieselbe Id wie deadline_id in Python; für rohe Titel mit U+001C oder U+0085 nicht (deshalb clean_title)."""
        import shutil
        import subprocess

        node = shutil.which("node")
        if node is None:
            self.skipTest("node nicht installiert")
        src = (Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "desktop.ts").read_text()
        m = re.search(r"const norm = \(s: string\) => (.+);\n", src)
        assert m, "deadlineId in desktop.ts nicht gefunden"
        raw = ["Blatt\x1c3", "A\u0085B", "Übung\u00a0 4", "Blatt\ufeff 2", "  ÜBUNG   5  ", "Ü" + "\u0308"]
        cleaned = [md.clean_title(r) for r in raw]
        script = f"const norm = (s) => {m.group(1)}; process.stdout.write(JSON.stringify(JSON.parse(require('fs').readFileSync(0, 'utf8')).map(norm)))"
        out = subprocess.run([node, "-e", script], input=json.dumps(raw + cleaned), capture_output=True, text=True,
                             timeout=30, env=tests.subprocess_env())
        self.assertEqual(out.returncode, 0, out.stderr)
        js = json.loads(out.stdout)
        py = [deadline_id("c", t, "d").split("|")[1] for t in raw + cleaned]
        self.assertEqual(js[len(raw):], py[len(raw):])  # bereinigt: gleich
        self.assertNotEqual(js[:2], py[:2])  # roh: verschieden (Grund für clean_title)

    def test_klausur_test(self) -> None:
        """Test mit Prüfungswort: Öffnen und Schluss am selben Tag → Klausur mit Zeitspanne ab Öffnen; mehrtägig
        offen oder ohne Öffnen → Abgabe bis zum Schluss; ohne Prüfungswort immer Abgabe (Prüfer R17)."""
        o, c = self.ts(2026, 12, 16, 8, 0), self.ts(2026, 12, 16, 9, 0)
        self.assertEqual(md.quiz_fields(o, c, "Zwischentest Kapitel 1"), ("2026-12-16", "08:00–09:00", "klausur", o))
        week = self.ts(2026, 12, 9, 8, 0)
        self.assertEqual(md.quiz_fields(week, self.ts(2026, 12, 16, 23, 59), "Probeklausur")[1:3], ("by 23:59", "abgabe"))
        self.assertEqual(md.quiz_fields(0, c, "Klausur online")[1:3], ("by 09:00", "abgabe"))
        self.assertEqual(md.quiz_fields(o, c, "Online-Quiz 3"), ("2026-12-16", "by 09:00", "abgabe", c))

    def test_termine_ueber_tage_und_zeitumstellung(self) -> None:
        self.assertEqual(md.event_fields(self.ts(2027, 1, 15, 14, 0), 2 * 86400 + 7200), ("2027-01-15", "14:00"))
        self.assertEqual(md.event_fields(self.ts(2027, 1, 15, 22, 0), 3 * 3600), ("2027-01-15", "22:00"))
        self.assertEqual(md.event_fields(self.ts(2027, 3, 28, 0, 0), 23 * 3600), ("2027-03-28", "all day"))  # Sommerzeit
        self.assertEqual(md.event_fields(self.ts(2026, 10, 24, 0, 0), 2 * 86400 + 3600), ("2026-10-24", "all day"))
        self.assertEqual(md.event_fields(self.ts(2027, 1, 15, 0, 0), 3600), ("2027-01-15", "00:00–01:00"))

    def test_erledigt(self) -> None:
        self.assertTrue(md.submission_done({"teamsubmission": {"status": "submitted"}, "submission": {"status": "new"}}))
        self.assertFalse(md.submission_done({"submission": {"status": "draft"}}))
        self.assertFalse(md.submission_done(None))


class LiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)

    def test_fristen_live(self) -> None:
        manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())
        site = MoodleSite(self.url)
        token = site.login_password("student1", "ordo-test-PW-1")
        client = MoodleClient(site.url, token)
        err = io.StringIO()
        try:
            # „heute“ = Tag der Testdaten (Prüfer R17: sonst fiele „Übungsblatt 1“ vor validUntil aus dem Zeitraum)
            day = datetime.fromisoformat(manifest["generated"]).astimezone(BERLIN).date()
            with contextlib.redirect_stderr(err):
                entries, problems = md.collect(client, [c["id"] for c in manifest["courses"]], day)
        finally:
            client.close()
            site.close()
        self.assertEqual(problems, [])
        check_against_manifest(self, manifest, entries)
        self.assertNotIn(token.token, err.getvalue())


if __name__ == "__main__":
    unittest.main()

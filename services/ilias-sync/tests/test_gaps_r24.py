"""Lücken-Tests aus dem Test der Tests in Prüfrunde 24 (Schalter und Quellen, Weiche in sync.py, ILIAS-Kalender,
iPad-Vorprüfung, Stichproben in moodle/). Jeder Test ist mit dem Original grün und mit dem im Kommentar genannten
eingebauten Fehler rot. Laufen ohne Test-Moodle (Golden-Hülle mit PFERD-Crawler „local“ wie test_weiche).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import shutil
import unittest
from datetime import date, datetime, timedelta, timezone
from typing import Any
from unittest import mock

from studi_sync import sources
from studi_sync.common import CONFIG, AppError
from tests.test_golden_ilias import Workspace
from tests.test_moodle_deadlines import Synthetic, ts
from tests.test_sources import ACCOUNT, js_results
from tests.test_weiche import MOODLE

ILIAS_101 = {"id": "crs-101", "kind": "crs", "refId": "101", "title": "Kurs A", "selected": True}
GROUP_202 = {"id": "grp-202", "kind": "grp", "refId": "202", "title": "Gruppe 3", "selected": True}


def with_config(test: unittest.TestCase, **fields: Any) -> None:
    """config.json des Testgerüsts für einen Test ändern (danach zurück)."""
    saved = CONFIG.read_bytes()
    test.addCleanup(CONFIG.write_bytes, saved)
    CONFIG.write_text(json.dumps({**json.loads(saved), **fields}))


class AdresseGrenzfaelleTest(unittest.TestCase):
    """Adressen, die weder GOOD_URLS noch BAD_URLS in test_sources abdecken (Python und JS je für sich)."""

    CASES = [
        # Fehler „/my/courses.php fehlt in _TAIL_PAGES“: normalize_url schneidet die Seite ab, sources muss sie ablehnen
        ("https://moodle.example.org/my/courses.php", False),
        ("https://moodle.example.org/lms/my/courses.php", False),
        # Fehler „Namensteil höchstens 62 Zeichen“: 63 Zeichen sind im DNS erlaubt, normalize_url lässt sie stehen
        ("https://" + "a" * 63 + ".example.org", True),
        ("https://" + "a" * 63 + "." + "b" * 63 + ".example.org", True),
        # Fehler „IPv6 mit Großbuchstaben“: normalize_url schreibt IPv6 klein, also nie in config.json
        ("https://[2001:DB8::1]", False),
        ("https://[2001:db8::A]", False),
    ]

    def test_python(self) -> None:
        from studi_sync.moodle.client import normalize_url

        for url, want in self.CASES:
            with self.subTest(url=url):
                self.assertEqual(sources.moodle_url_ok(url), want)
                self.assertEqual(sources.moodle_account({"moodle": {**ACCOUNT, "url": url}}) is not None, want)
                if want:  # was sources gelten lässt, gibt normalize_url unverändert zurück
                    self.assertEqual(normalize_url(url), url)
        for typed in ("https://moodle.example.org/my/courses.php", "moodle.example.org/lms/my/courses.php?x=1"):
            with self.subTest(typed=typed):  # was normalize_url aus der Kursliste-Seite macht, gilt
                self.assertTrue(sources.moodle_url_ok(normalize_url(typed)), normalize_url(typed))

    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_javascript(self) -> None:
        # dieselben Fehler in desktop/lib/sources.js (TAIL_PAGES, LABEL, URL_RE)
        got = js_results([{"fn": "moodleUrlOk", "args": [url]} for url, _ in self.CASES])
        self.assertEqual(got, [want for _, want in self.CASES])


class OrdnerSortierungTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_codepunkte_auch_in_javascript(self) -> None:
        """Fehler „foldersInUse sortiert mit .sort() (UTF-16)“: Zeichen über U+FFFF (Emoji, als Ersatzpaar ab U+D800)
        stehen dann vor Zeichen aus U+E000–U+FFFF (Vollbreite „Ａ“); Python sortiert nach Codepunkten. Die Ordner im
        Vergleich in test_sources liegen alle unter U+D800 und merken das nicht."""
        courses = [{"id": "crs-1", "refId": "1", "folder": "😀 Notizen"}, {"id": "crs-2", "refId": "2", "folder": "Ａnalysis"}]
        want = ["ａnalysis", "😀 notizen"]  # U+FF41 < U+1F600 (UTF-16: U+D83D … < U+FF41)
        self.assertEqual(sources.folders_in_use(courses, "moodle"), want)
        self.assertEqual(js_results([{"fn": "foldersInUse", "args": [courses, "moodle"]}]), [want])


class ReihenfolgeDerPruefungenTest(unittest.TestCase):
    """Fehler „Kursprüfung vor der Anmeldeprüfung“ (sync.sync und appapi/session._precheck): Ohne ILIAS-Kennung muss
    die Antwort not_logged_in bleiben (die App zeigt dann die Anmeldung), auch wenn nur Moodle-Kurse gewählt sind. Im
    Golden-Lauf „ohne Anmeldung“ ist immer ein ILIAS-Kurs gewählt, da merkt man die Reihenfolge nicht."""

    def test_sync(self) -> None:
        from studi_sync import sync

        with_config(self, courses=[MOODLE], targetDir=str(tests.TARGET_DIR))
        cfg = json.loads(CONFIG.read_text())
        cfg.pop("username", None)
        CONFIG.write_text(json.dumps(cfg))
        with self.assertRaises(AppError) as ctx:
            sync.sync(False)
        self.assertEqual(ctx.exception.code, "not_logged_in")

    def test_ipad_vorpruefung(self) -> None:
        from studi_sync.appapi import session

        not_logged_in = session._fail("not_logged_in", "You are not signed in. Please sign in again.")
        # Fehler „Anmeldeprüfung vergessen“: mit gewähltem ILIAS-Kurs, aber ohne Kennung kein Abruf
        for courses in ([MOODLE], [ILIAS_101]):
            with self.subTest(courses=courses):
                with_config(self, courses=courses, targetDir=str(tests.TARGET_DIR))
                cfg = json.loads(CONFIG.read_text())
                cfg.pop("username", None)
                CONFIG.write_text(json.dumps(cfg))
                self.assertEqual(session._precheck(), not_logged_in)


class ErsterImportTest(unittest.TestCase):
    def test_erster_import_wie_heute(self) -> None:
        """Welche Kurse als erster Import gelten (initialCourses; davon hängen „Fristen vorab“ und die Restzeit ab):
        - Fehler „versteckte Dateien zählen“: ein Kursordner mit nur PFERDs „.report“ ist weiter ein erster Import;
        - Fehler „Feld folder ignoriert“: maßgeblich ist der Ordner aus `folder`, nicht der aus dem Titel.
        Im Golden-Test stimmen `folder` und Titel-Ordner überein und kein Ordner hat nur versteckte Dateien."""
        ws = Workspace("r24-erster-import")
        ws.config["courses"][0]["folder"] = "Eigener Name"  # Titel „[WS26/27] Kurs A“ ergäbe „Kurs A“
        ws.save_config()
        ws.put("101/Blatt 1.txt", "A\n", mtime=1_790_000_100)
        ws.put("202/Blatt 1.txt", "B\n", mtime=1_790_000_200)
        (ws.target / "Eigener Name").mkdir()
        (ws.target / "Eigener Name" / "Alt.txt").write_text("alt\n")
        group = ws.target / "Übung - Analysis - Lineare Algebra"
        group.mkdir()
        (group / ".report").write_text("{}")
        snap = ws.run()
        run = snap["runs"][0]
        self.assertEqual(run["status"], "ok", snap)
        self.assertEqual(run["initialCourses"], ["grp-202"])


class KalenderKursVorGruppeTest(unittest.TestCase):
    def test_gewaehlter_kurs_gewinnt(self) -> None:
        """Fehler „Gruppe gewinnt gegen gewählten Kurs“ (deadlines.refresh): Liegt eine Übungsgruppe in einem gewählten
        Kurs und sind beide gewählt, gehört der Termin dem Kurs (Kursfarben); nur ohne gewählten Kurs der Gruppe."""
        from studi_sync import deadlines as dl

        with_config(self, courses=[ILIAS_101, GROUP_202, MOODLE])
        for f in (dl.DEADLINES, dl.PARENTS):
            self.addCleanup(f.unlink, missing_ok=True)
        dl.PARENTS.write_text(json.dumps({"exc/1": ["crs-101", "grp-202"], "exc/2": ["crs-999", "grp-202"]}))
        day = date.today() + timedelta(days=2)

        def event(obj: str, title: str) -> dict[str, Any]:
            return {"start": datetime.now(timezone.utc) + timedelta(days=2), "url": "", "location": None,
                    "info": {"object": obj, "day": day, "title": title, "time": "by 10:00", "kind": "abgabe",
                             "category": "exercise"}}

        events = [event("exc/1", "Blatt 1"), event("exc/2", "Blatt 2")]
        with mock.patch.object(dl, "fetch_ics", lambda _s: ""), mock.patch.object(dl, "parse_events", lambda _t: events), \
                mock.patch.object(dl, "classify", lambda ev: ev["info"]):
            result = dl.refresh(None)  # type: ignore[arg-type]
        got = sorted((d["courseId"], d["title"]) for d in result["deadlines"])
        self.assertEqual(got, [("crs-101", "Blatt 1"), ("grp-202", "Blatt 2")])


class MoodleFristenGrenzfaelleTest(unittest.TestCase):
    """Stichproben in moodle/deadlines.py."""

    def test_test_ohne_zeitfenster_ist_abgabe(self) -> None:
        """Fehler „Klausur-Test auch bei Öffnen = Schluss“: Ein Test mit Prüfungswort, der im selben Moment öffnet und
        schließt, hat kein Zeitfenster; er bleibt eine Abgabe „by HH:MM“ statt „09:00–09:00“."""
        from studi_sync.moodle import deadlines as md

        t = ts(2027, 1, 20, 9)
        self.assertEqual(md.quiz_fields(t, t, "Klausur Teil 1"), ("2027-01-20", "by 09:00", "abgabe", t))

    def test_titel_tab_und_zeilenumbruch_werden_leerzeichen(self) -> None:
        """Fehler „Tab und Zeilenumbruch fallen weg“ (clean_title): sie trennen Wörter, also ein Leerzeichen, nicht
        „Blatt3“ (sonst rechnet auch deadline_id in Python und JS mit anderem Titel)."""
        from studi_sync.moodle import deadlines as md

        self.assertEqual(md.clean_title("Blatt\t3\r\nAbgabe"), "Blatt 3 Abgabe")
        c = Synthetic(mod_assign_get_assignments={"courses": [{"id": 5, "assignments": [
            {"id": 1, "name": "Übung\n7", "duedate": ts(2027, 1, 20, 12), "cmid": 3}]}]},
            mod_assign_get_submission_status={})
        entries, _ = md.collect(c, [5], date(2027, 1, 10))  # type: ignore[arg-type]
        self.assertEqual([(e["title"], e["id"]) for e in entries], [("Übung 7", "mdl-5|übung 7|2027-01-20")])


class MoodleAnmeldungTest(unittest.TestCase):
    def test_sso_pflicht_ist_anmeldeproblem(self) -> None:
        """Fehler „sso_required fehlt in _LOGIN“ (moodle/run.py): Verlangt Moodle die Anmeldung über die Uni-Seite,
        hilft nur eine neue Anmeldung; der Lauf endet mit Status login (App: „Sign in again“) und versucht keinen
        weiteren Kurs. Die vorhandenen Tests prüfen login nur für invalidtoken und wsaccessuserdeleted."""
        from studi_sync.moodle import run as mrun

        calls: list[int] = []

        def fail(_client: Any, mid: int, _folder: Any, **_kw: Any) -> Any:
            calls.append(mid)
            raise AppError("sso_required", "Sign in through your university's page.")

        courses = [{"id": "mdl-86", "refId": "86", "title": "Analysis", "folder": "Analysis"},
                   {"id": "mdl-90", "refId": "90", "title": "Statistik", "folder": "Statistik"}]
        with mock.patch.object(mrun.files, "sync_course", fail):
            record = mrun.run_once(None, courses, tests.TEST_ROOT / "r24-sso", write=False)  # type: ignore[arg-type]
        self.assertEqual(record["status"], "login")
        self.assertEqual(calls, [86])
        self.assertEqual({c["status"] for c in record["courses"].values()}, {"error"})


class PfadSchutzTest(unittest.TestCase):
    def test_kursordner_selbst_ist_nicht_drinnen(self) -> None:
        """Fehler „_inside lässt den Kursordner selbst zu“ (moodle/files.py): Ein Dateipfad, der (z. B. über einen
        Link) auf den Kursordner selbst zeigt, ist kein sicheres Ziel; test_symlink_ausbruch prüft nur Links nach
        draußen."""
        from studi_sync.moodle import files

        root = (tests.TEST_ROOT / "r24-inside").resolve()
        (root / "Woche 1").mkdir(parents=True)
        self.assertTrue(files._inside(root, root / "Woche 1" / "Folien.pdf"))
        self.assertFalse(files._inside(root, root))
        link = root / "Woche 1" / "Skript.pdf"
        link.symlink_to(root, target_is_directory=True)
        self.assertFalse(files._inside(root, link))
        self.assertFalse(files._inside(root, root / "Woche 1" / ".." / ".."))

    def test_backslash_wird_trenner(self) -> None:
        """Fehler „Backslash bleibt im Pfadteil“ (safe_part): „\\“ wird wie „/“ und „:“ zu „ - “; sonst erzeugt die Regel
        Teile, die rel_ok (Schutz für gemerkte Pfade) selbst ablehnt."""
        from studi_sync.moodle import files

        self.assertEqual(files.safe_part("Kapitel 1\\2"), "Kapitel 1 - 2")
        self.assertEqual(files.safe_part("Lösung\\\\Blatt 3.pdf", is_file=True), "Lösung - Blatt 3.pdf")
        for name in ("a\\b", "C:\\Uni\\Skript.pdf", "x/y:z\\w"):
            with self.subTest(name=name):
                self.assertTrue(files.rel_ok(files.safe_part(name, is_file=True)))

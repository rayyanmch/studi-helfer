"""Lücken-Tests aus dem Test der Tests in Prüfrunde 21 (Vorschläge des Agenten): jeder ist mit dem Original grün und mit
dem im Test genannten eingebauten Fehler rot. Laufen ohne Test-Moodle; nur Helfer aus den anderen Testmodulen
importieren (keine TestCase-Klassen, sonst laufen deren Tests hier ein zweites Mal).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import dataclasses
import io
import json
import os
import threading
import unicodedata
import unittest
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from studi_sync import sync
from studi_sync.appapi import deadlines as app
from studi_sync.common import AppError
from studi_sync.moodle import files
from studi_sync.moodle.client import MoodleClient, MoodleSite, MoodleToken
from tests.test_golden_ilias import Workspace
from tests.test_moodle_app import clean
from tests.test_moodle_client import FakeResponse as ClientFakeResponse
from tests.test_moodle_client import FakeSession as ClientFakeSession
from tests.test_moodle_files import BASE, DUMMY_TOKEN, FileSession, Resp, course, fixture, tmpdir, walk


def moodle_entry(course: str, title: str, day: str, **extra: Any) -> dict[str, Any]:
    return {"id": f"{course}|{title.lower()}|{day}", "courseId": course, "title": title, "date": day,
            "time": "by 10:00", "kind": "abgabe", "category": "exercise", "source": "Moodle",
            "start": f"{day}T10:00:00+01:00", "url": "https://moodle.example.org/", "location": None, **extra}


class AppMoodleGapTest(unittest.TestCase):
    """Lücken in test_moodle_app (appapi/deadlines.py, Moodle-Quelle in get_deadlines)."""

    def setUp(self) -> None:
        clean()
        self.addCleanup(clean)
        # seit R32 liest die App moodle-deadlines.json nur mit Schalter an
        config = tests.DATA_DIR / "config.json"
        saved = config.read_bytes()
        self.addCleanup(config.write_bytes, saved)
        config.write_text(json.dumps({**json.loads(saved), "moodle": {"enabled": True}}))

    def write(self, name: str, text: str) -> None:
        (tests.DATA_DIR / name).write_text(text)

    def test_stand_unendlich_zaehlt_nicht(self) -> None:
        """Fehler „updatedAt ohne Prüfung auf endliche Zahl“: `1e400` liest Python als inf, Node als Infinity; beide
        verwerfen den Moodle-Stand (Number.isFinite), es gilt der ILIAS-Stand. Sonst stünde „Infinity“ bzw. ein
        Stand weit in der Zukunft in der Oberfläche, und jeder echte Stand wäre „älter“."""
        self.write("deadlines.json", json.dumps({"updatedAt": 1000, "deadlines": []}))
        self.write("moodle-deadlines.json", '{"updatedAt": 1e400, "deadlines": []}')
        self.assertEqual(app.get_deadlines()["updatedAt"], 1_000_000)
        self.write("moodle-deadlines.json", '{"updatedAt": -1e400, "deadlines": []}')
        self.assertEqual(app.get_deadlines()["updatedAt"], 1_000_000)

    def test_nur_submitted_true_ist_erledigt(self) -> None:
        """Fehler „submitted nach Wahrheit statt nur true“: Node rechnet `d.submitted === true`. Ein anderer Wert
        (kaputte oder fremde Datei: "yes", 1, "false") macht eine Frist nie von selbst erledigt."""
        entries = [moodle_entry("mdl-86", f"Blatt {i}", "2026-12-20", submitted=v)
                   for i, v in enumerate(("yes", 1, "false", True))]
        self.write("moodle-deadlines.json", json.dumps({"updatedAt": 1, "deadlines": entries}))
        done = {d["title"]: d["done"] for d in app.get_deadlines()["deadlines"] if d["courseId"] == "mdl-86"}
        self.assertEqual(done, {"Blatt 0": False, "Blatt 1": False, "Blatt 2": False, "Blatt 3": True})

    def test_aufgabe_und_test_am_selben_tag_bleiben(self) -> None:
        """Fehler „Doppel-Regel verschont exercise nicht mehr“: Aufgabe und Online-Test im selben Moodle-Kurs am selben
        Tag sind beide „abgabe“; moodle/deadlines.py gibt Tests deshalb `category` „exercise“ (README „Fristen“), damit
        sie die Regel „gleiches Modul, Tag, Art“ überleben. Beide müssen in der Übersicht stehen."""
        entries = [moodle_entry("mdl-86", "Übungsblatt 5", "2026-12-20"),
                   moodle_entry("mdl-86", "Online-Quiz 5", "2026-12-20", time="by 23:59")]
        self.write("moodle-deadlines.json", json.dumps({"updatedAt": 1, "deadlines": entries}))
        titles = sorted(d["title"] for d in app.get_deadlines()["deadlines"] if d["courseId"] == "mdl-86")
        self.assertEqual(titles, ["Online-Quiz 5", "Übungsblatt 5"])


class DownloadGapTest(unittest.TestCase):
    """Lücken in test_moodle_files (files.download: Fehler-JSON mit HTTP 200; sync_course: Abbruch vor dem Übernehmen)."""

    def test_echte_json_datei_in_fehlerform_wird_geladen(self) -> None:
        """Fehler „echte JSON-Datei in Fehlerform gilt als Fehler“: Lädt jemand eine JSON-Datei hoch, die zufällig wie
        eine Moodle-Fehlermeldung aussieht (z. B. Beispieldaten im Kurs „Web-Programmierung“), und hat sie genau die
        in Moodle angegebene Größe, ist es die Datei, kein Fehler (Regel in files._error_json)."""
        session = FileSession("ads")
        client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=session)  # type: ignore[arg-type]
        remote, _ = files.list_remote(client, course("ads")["id"])
        body = json.dumps(fixture("error_file_without_token")).encode()
        f = dataclasses.replace(next(r for r in remote if r.filename == "Orga_ADS.pdf"), filesize=len(body))
        session.override[urlsplit(f.fileurl).path] = Resp(200, body, "application/json")
        folder = tmpdir(self)
        with contextlib.redirect_stderr(io.StringIO()):
            tmp = files.download(client, f, folder)
        self.addCleanup(tmp.unlink, missing_ok=True)
        self.assertEqual(tmp.read_bytes(), body)
        # gegenprobe: andere Größe als angegeben → doch die Fehlermeldung (moodle_error), nichts bleibt liegen
        session.override[urlsplit(f.fileurl).path] = Resp(200, body, "application/json")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(AppError):
                files.download(client, dataclasses.replace(f, filesize=len(body) + 1), folder)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [tmp.name])

    def test_nach_abbruch_nichts_mehr_uebernommen(self) -> None:
        """Fehler „nach Abbruch trotzdem übernehmen“ (Prüfung vor apply in sync_course): Zwei Downloads sind fertig und
        kommen im selben Durchgang an; nach dem ersten übernommenen wird abgebrochen → der zweite fertige wird nicht
        mehr übernommen (README Punkt 7: der Stand fertiger Dateien bleibt, danach nichts mehr). Deterministisch:
        Der aufrufende Thread reicht den dritten Download erst ein, wenn die ersten beiden fertig sind; so liegen sie
        beim nächsten wait() beide vor (test_abbrechen trifft das nur je nach Zeitablauf)."""
        root = tmpdir(self)
        client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=FileSession("ads"))  # type: ignore[arg-type]
        finished = threading.Semaphore(0)
        original = files.download

        def counting(*a: Any, **kw: Any) -> Any:
            try:
                return original(*a, **kw)
            finally:
                finished.release()

        main_calls = {"n": 0}
        stop = threading.Event()

        def cancelled() -> bool:
            if threading.current_thread() is threading.main_thread() and not stop.is_set():
                main_calls["n"] += 1
                if main_calls["n"] == 3:  # vor dem dritten Einreichen: die ersten beiden müssen fertig sein
                    for _ in range(2):
                        self.assertTrue(finished.acquire(timeout=10))
            return stop.is_set()

        applied: list[str] = []

        def on_applied(kind: str, rel: str, previous: Any) -> None:
            applied.append(rel)
            stop.set()  # Abbruch direkt nach der ersten übernommenen Datei

        files.download = counting  # type: ignore[assignment]
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                r = files.sync_course(client, course("ads")["id"], root / "ADS", cancelled=cancelled,
                                      on_applied=on_applied, workers=3, state_dir=root / "state",
                                      versions=root / "versions")
        finally:
            files.download = original  # type: ignore[assignment]
        self.assertGreaterEqual(main_calls["n"], 3)  # das Warten vor dem dritten Einreichen fand statt
        self.assertTrue(r["cancelled"])
        self.assertEqual(len(applied), 1, applied)
        self.assertEqual(r["added"], applied)
        self.assertEqual(sorted(walk(root / "ADS")), applied)  # nur die eine Datei liegt da, keine Temp-Dateien
        self.assertEqual(list((root / "ADS").rglob(".*")), [])


class StateGapTest(unittest.TestCase):
    """Lücke in test_moodle_files (files.load_state/rel_ok: gemerkter Stand ist fremde Daten auf der Platte)."""

    def test_gemerkter_stand_nur_mit_regelkonformen_teilen(self) -> None:
        """Fehler „Abschnitts-/Verzeichnis-Ordner ohne rel_ok“ und „rel_ok ohne NFC-Prüfung“: Ein Ordner „..“ (ohne
        Schrägstrich, also nicht von `"/" not in folder` erfasst), „.“ oder mit Leerzeichen am Rand und ein zerlegt
        (NFD) gespeicherter Pfad kann die Regel nie erzeugen → verworfen; neue Dateien bekommen dann einen Pfad nach
        der Regel. (test_kaputter_stand_wird_ignoriert nimmt „../x“, das fällt schon am Schrägstrich.)"""
        d = tmpdir(self)
        nfd = unicodedata.normalize("NFD", "Übungen/Blatt.pdf")
        self.assertNotEqual(nfd, unicodedata.normalize("NFC", nfd))
        (d / "s.json").write_text(json.dumps({
            "version": 1, "course": 3, "sections": {"1": "..", "2": "Gut", "3": ".", "4": " Gut"},
            "modules": {"7": "..", "8": "Ordner"},
            "files": [{"cmid": 1, "filepath": "/", "filename": "a", "path": nfd},
                      {"cmid": 2, "filepath": "/", "filename": "b", "path": "Gut/b"}]}))
        state = files.load_state(d / "s.json", 3)
        self.assertEqual(state["sections"], {"2": "Gut"})
        self.assertEqual(state["modules"], {"8": "Ordner"})
        self.assertEqual(list(state["files"]), [(2, "/", "b")])
        paths, _ = files.assign_paths([files.RemoteFile(9, "resource", 1, "Woche 1", "A", "/", "c.pdf", 1, 1, "")], state)
        self.assertEqual(paths[(9, "/", "c.pdf")], "Woche 1/c.pdf")  # Abschnitt 1 nach der Regel, nicht „..“


class ClientGapTest(unittest.TestCase):
    """Lücken in test_moodle_client (client.py)."""

    def test_wwwroot_nie_von_https_auf_http_auch_lokal(self) -> None:
        """Fehler „wwwroot von https auf http“: Für fremde Hosts fängt check_secure das ohnehin ab (darum blieb der
        Fehler unbemerkt); für localhost ist http erlaubt, eingetippt war aber https → kein Wechsel auf http."""
        entered = BASE.replace("http://", "https://", 1)
        self.assertTrue(entered.startswith("https://localhost"), entered)

        class S(ClientFakeSession):
            def post(self, url: str, data: Any = None, json: Any = None, timeout: Any = None,
                     allow_redirects: bool = True) -> Any:
                return super().post(url.replace(entered, BASE, 1), data, json, timeout, allow_redirects)

        site = MoodleSite(entered, session=S())  # type: ignore[arg-type]  # wwwroot im Fixture: http://localhost…
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(AppError) as cm:
                site.public_config()
        self.assertEqual(cm.exception.code, "insecure")
        self.assertEqual(site.url, entered)  # nichts übernommen

    def test_andere_fehlercodes_ohne_neuanmeldung(self) -> None:
        """Fehler „invalidlogin löst Neuanmeldung aus“: Nur invalidtoken/accessexception dürfen das Passwort noch einmal
        benutzen (README „Anmeldung“, Kontosperre nach Fehlversuchen); jeder andere errorcode aus server.php geht
        sofort als sein Code nach oben, ohne Neuanmeldung."""
        cases = {"invalidlogin": "wrong_password", "passwordisexpired": "password_expired",
                 "sitemaintenance": "maintenance", "wsaccessusersuspended": "account_suspended",
                 "irgendwas": "moodle_error"}
        for errorcode, code in cases.items():
            relogins: list[int] = []

            class S(ClientFakeSession):
                def post(self, url: str, data: Any = None, json: Any = None, timeout: Any = None,
                         allow_redirects: bool = True) -> Any:
                    if url.endswith("/webservice/rest/server.php"):
                        return ClientFakeResponse({"status": 200, "contentType": "application/json", "response": {
                            "exception": "moodle_exception", "errorcode": errorcode, "message": "x"}})
                    return super().post(url, data, json, timeout, allow_redirects)

            def relogin() -> MoodleToken:
                relogins.append(1)
                return MoodleToken(DUMMY_TOKEN)

            with self.subTest(errorcode=errorcode):
                mc = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=S(), relogin=relogin)  # type: ignore[arg-type]
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(AppError) as cm:
                        mc.call("core_course_get_contents", courseid=1)
                self.assertEqual((cm.exception.code, relogins), (code, []))


class DigestGapTest(unittest.TestCase):
    """Lücke im Golden-Test (sync.deadline_digest: Übungsblatt-Kopie einer ILIAS-Abgabe am selben Tag)."""

    FILES = ("deadlines.json", "sheet-deadlines.json", "deadlines-done.json", "custom-events.json", "reminders-sent.json")

    def setUp(self) -> None:
        self.clean()
        self.addCleanup(self.clean)

    def clean(self) -> None:
        for name in self.FILES:
            (tests.DATA_DIR / name).unlink(missing_ok=True)

    def test_blatt_kopie_zaehlt_nicht_doppelt(self) -> None:
        """Fehler „Fristen-Erinnerung zählt Blatt-Kopie doppelt“: ILIAS-Abgabe und die Frist aus dem Übungsblatt
        (gleicher Kurs, gleicher Tag) sind dieselbe Abgabe → ein Satz für eine Frist, nicht „2 deadlines today“.
        Die Blatt-Frist eines anderen Kurses zählt dagegen mit. Der Golden-Test hat keine sheet-deadlines.json."""
        def d(cid: str, title: str, src: str) -> dict[str, Any]:
            return {"id": f"{cid}|{title.lower()}|2026-12-14", "courseId": cid, "title": title, "date": "2026-12-14",
                    "time": "by 10:00", "kind": "abgabe", "source": src}

        (tests.DATA_DIR / "deadlines.json").write_text(json.dumps({"deadlines": [d("crs-1", "Homework 3", "ILIAS")]}))
        (tests.DATA_DIR / "sheet-deadlines.json").write_text(json.dumps({"deadlines": [
            d("crs-1", "Submission Homework 3", "Übungsblatt: HW3.pdf")]}))
        now = datetime(2026, 12, 14, 8, 0)
        self.assertEqual(sync.deadline_digest(now), "Due today: Homework 3, by 10:00")
        (tests.DATA_DIR / "reminders-sent.json").unlink()
        (tests.DATA_DIR / "sheet-deadlines.json").write_text(json.dumps({"deadlines": [
            d("crs-1", "Submission Homework 3", "Übungsblatt: HW3.pdf"), d("crs-2", "Blatt 7", "Übungsblatt: B7.pdf")]}))
        self.assertEqual(sync.deadline_digest(now), "2 deadlines today: Homework 3, Blatt 7")


class GoldenGapTest(unittest.TestCase):
    """Lücke im Golden-Test (sync.py, Status „offline“): gemischte Fehler. Läuft wie der Golden-Test als eigener Prozess
    über tests/golden_sync.py (PFERD-Crawler „local“, Netz gesperrt)."""

    def test_netzfehler_und_anderer_fehler_ist_error(self) -> None:
        """Fehler „offline schon bei einem Netzfehler“ (all → any in _sync_logged): Im einen Kurs sieht die Fehlerzeile
        wie ein Netzfehler aus (Dateiname „Cannot connect to host.txt“, wie „Login failed.txt“ im Golden-Test), im
        anderen nicht → Status „error“ (sonst sagte die App „check your internet“ und ließe die Fristen aus). Je Kurs
        nur eine gesperrte Datei: PFERD bricht einen Kurs beim ersten Fehler ab, eine zweite käme nur je nach Zeitablauf."""
        self.assertNotEqual(os.geteuid(), 0, "nicht als root starten: Dateien ohne Leserecht")
        ws = Workspace("r21-gemischt")
        ws.put("101/Woche 1/Blatt 1.txt", "Blatt\n", mtime=1_790_000_100)
        ws.put("202/Blatt 1.txt", "Gruppe\n", mtime=1_790_001_000)
        locked = [ws.put("101/Woche 2/Cannot connect to host.txt", "x\n"), ws.put("202/Gesperrt.txt", "y\n")]
        for p in locked:
            p.chmod(0)
        try:
            snap = ws.run()
        finally:
            for p in locked:
                p.chmod(0o644)
        run = snap["runs"][0]
        messages = [p["message"] for p in run["problems"]]
        self.assertTrue(any("Cannot connect to host" in m for m in messages), messages)  # sieht wie ein Netzfehler aus
        self.assertTrue(any("Gesperrt.txt" in m for m in messages), messages)  # anderer Fehler
        self.assertEqual((run["status"], run["iliasDown"]), ("error", False))
        self.assertIn("Fristen aus Übungsblättern (Regeln): 0", snap["log"])  # Schritte nach dem Abruf liefen


if __name__ == "__main__":
    unittest.main()

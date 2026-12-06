"""Lücken-Tests aus dem Test der Tests in Prüfrunde 15 (studi_sync/moodle/run.py und files.py), vom Agenten
vorgeschlagen und übernommen: jeder ist mit dem Original grün und mit dem im Test genannten eingebauten Fehler rot.
Nutzt nur die Helfer aus test_moodle_files und test_moodle_run (keine TestCase-Klassen importieren, sonst laufen deren
Tests hier ein zweites Mal).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import io
import json
import threading
import time
import unicodedata
import unittest
from typing import Any, Optional
from urllib.parse import urlsplit

import requests

from studi_sync import sync
from studi_sync.appapi import files as appfiles
from studi_sync.common import STATE
from studi_sync.moodle import files, run
from studi_sync.moodle.client import MSG_UNREACHABLE, MoodleClient, MoodleToken
from tests.test_moodle_files import BASE, DUMMY_TOKEN, MANIFEST, FileSession, Resp, course, fixture, tmpdir, walk
from tests.test_moodle_run import COURSE_KEYS, MultiSession, clean_data, config_courses

ADS = course("ads")
ERROR_JSON = json.dumps(fixture("error_file_without_token")).encode()  # Moodle-Fehler mit HTTP 200


def url_path(key: str, rel: str) -> str:
    """Adresse (Pfad) einer Datei aus dem Manifest, gelesen aus den Fixtures."""
    f = next(f for f in course(key)["files"] if f["path"] == rel)
    for sec in fixture(f"contents_{key}"):
        for mod in sec["modules"]:
            if mod["id"] == f["cmid"]:
                for x in mod.get("contents") or []:
                    if x.get("filename") == f["filename"] and x.get("filepath") == f["filepath"]:
                        return urlsplit(x["fileurl"]).path
    for c in fixture("assignments")["courses"]:
        for a in c["assignments"]:
            if a["cmid"] == f["cmid"]:
                return urlsplit(a["introattachments"][0]["fileurl"]).path
    raise AssertionError(rel)


class RunGapTest(unittest.TestCase):
    """Lücken in test_moodle_run (run.py)."""

    def setUp(self) -> None:
        clean_data()
        self.addCleanup(clean_data)
        self.target = tmpdir(self) / "Uni"
        self.courses = config_courses(MANIFEST)
        self.ads = self.courses[0]
        self.use(MultiSession())

    def use(self, session: MultiSession) -> None:
        self.session = session
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=session)  # type: ignore[arg-type]

    def run_once(self, **kw: Any) -> dict[str, Any]:
        with contextlib.redirect_stderr(io.StringIO()):
            return run.run_once(self.client, self.courses, self.target, **kw)

    def sync_courses(self, r: sync.Run) -> dict[str, Any]:
        with contextlib.redirect_stderr(io.StringIO()):
            return run.sync_courses(r, self.client, self.courses, self.target)

    # R19 (Kursstatus done trotz Datei-Problem), R8 (exit immer 0)
    def test_datei_fehler_macht_kurs_error(self) -> None:
        """Eine Datei scheitert, der Rest des Kurses lädt: Kurs `error` (nicht `done`: die App zeigte ihn als fertig,
        und seine Dauer zählte in course_history), Lauf `error` mit exit 1 wie sync.py."""
        rel = "Allgemeines/Orga_ADS.pdf"
        self.session.override[url_path("ads", rel)] = Resp(200, ERROR_JSON, "application/json")
        r = self.run_once()
        msg = f"Moodle: couldn't download {rel} (moodle_error)"
        self.assertEqual((r["status"], r["exit"]), ("error", 1))
        entry = r["courses"][self.ads["id"]]
        self.assertEqual((entry["status"], entry["problems"], entry["added"]), ("error", [msg], len(ADS["files"]) - 1))
        self.assertEqual(r["problems"], [{"course": self.ads["id"], "message": msg}])
        for c in self.courses[1:]:
            self.assertEqual(r["courses"][c["id"]]["status"], "done")

    # R3 (offline schon bei einem Netzfehler)
    def test_netzfehler_und_anderer_fehler_ist_error(self) -> None:
        """Eine Datei scheitert am Netz, eine andere mit einem Moodle-Fehler: nicht alle Probleme sind Netzfehler,
        also `error` (wie sync.py), nicht `offline` (dann sagte die App „check your internet“)."""
        net, bad = "5. Oktober - 11. Oktober/Folien.pdf", "Allgemeines/Orga_ADS.pdf"
        net_path = url_path("ads", net)

        class Mixed(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                if urlsplit(url).path == net_path:
                    raise requests.ConnectionError("weg")
                return super().post(url, data, **kw)

        self.use(Mixed())
        self.session.override[url_path("ads", bad)] = Resp(200, ERROR_JSON, "application/json")
        r = self.run_once()
        self.assertEqual(r["status"], "error")
        self.assertEqual(sorted(p["message"] for p in r["problems"]),
                         sorted([f"Moodle: couldn't download {net} (unreachable)",
                                 f"Moodle: couldn't download {bad} (moodle_error)"]))

    # R7 (offline: Probleme immer durch „Can't reach Moodle“ ersetzt)
    def test_offline_nach_fertigem_kurs_behaelt_meldung(self) -> None:
        """Netz fällt nach dem ersten Kurs aus: Status offline, die Meldung bleibt aber beim betroffenen Kurs;
        „Can't reach Moodle“ ohne Kurs nur, wenn kein Kurs fertig wurde (test_offline)."""
        n = {"contents": 0}

        class Drops(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                if (data or {}).get("wsfunction") == "core_course_get_contents":
                    n["contents"] += 1
                    if n["contents"] > 1:
                        raise requests.ConnectionError("weg")
                return super().post(url, data, **kw)

        self.use(Drops())
        r = self.run_once()
        self.assertEqual(r["status"], "offline")
        self.assertEqual(r["problems"], [{"course": self.courses[1]["id"], "message": MSG_UNREACHABLE}])

    # R11 (policy_not_accepted nicht fatal), R12 (mobile_disabled nicht fatal), ebenso jeder andere Code aus _FATAL
    def test_jeder_fatale_code_bricht_den_lauf_ab(self) -> None:
        """Jeder Code aus _FATAL (README: alle weiteren Kurse würden gleich scheitern): kein weiterer Kurs wird
        versucht, Status `error`, genau ein Problem. Feste Liste errorcode → Code, nicht aus dem Code gelesen."""
        cases = {"sitemaintenance": "maintenance", "servicenotavailable": "mobile_disabled",
                 "requirecorrectaccess": "access_denied", "passwordisexpired": "password_expired",
                 "wsaccessusersuspended": "account_suspended", "sitepolicynotagreed": "policy_not_accepted",
                 "HTTP 500": "moodle_down"}
        first = int(self.ads["refId"])
        for errorcode in cases:
            with self.subTest(errorcode=errorcode):
                clean_data()
                self.target = tmpdir(self) / "Uni"
                calls: list[int] = []

                class Counting(MultiSession):
                    def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                        if (data or {}).get("wsfunction") == "core_course_get_contents":
                            calls.append(int(data["courseid"]))  # type: ignore[index]
                            if errorcode == "HTTP 500":
                                return Resp(500, b"<html>Fehler</html>", "text/html")
                        return super().post(url, data, **kw)

                self.use(Counting())
                if errorcode != "HTTP 500":
                    self.session.contents_error[first] = errorcode
                r = self.run_once()
                self.assertEqual(calls, [first])  # nach dem ersten Kurs kein weiterer Versuch
                self.assertEqual(r["status"], "error")
                self.assertEqual({c["status"] for c in r["courses"].values()}, {"error"})
                self.assertEqual(len(r["problems"]), 1)
                self.assertEqual(r["added"], [])

    # R13 (wrong_password nicht login)
    def test_geloeschtes_konto_gibt_login(self) -> None:
        """README: `login` auch für `wrong_password` (Moodle meldet ein gelöschtes oder gesperrtes Login-Verfahren
        beim Abruf als `wsaccessuserdeleted`/`wsaccessusernologin`)."""
        self.session.contents_error[int(self.ads["refId"])] = "wsaccessuserdeleted"
        r = self.run_once()
        self.assertEqual(r["status"], "login")

    # R14 (Dotfiles zählen als Inhalt), R16 (nur ein fehlender Ordner zählt als erster Import)
    def test_erster_import_mit_leerem_ordner_und_finder_datei(self) -> None:
        """Kursordner schon da, aber leer (von der Einrichtung angelegt) bzw. nur mit .DS_Store und leerem
        Unterordner: trotzdem erster Import, „New“ bleibt leer."""
        bwl = self.courses[1]
        (self.target / self.ads["folder"]).mkdir(parents=True)
        (self.target / bwl["folder"] / "Woche 1 - Einführung").mkdir(parents=True)
        (self.target / bwl["folder"] / ".DS_Store").write_bytes(b"Finder")
        r = self.run_once()
        self.assertEqual(r["initialCourses"], sorted(c["id"] for c in self.courses))
        self.assertEqual(appfiles.recent_changes()[0], set())

    # R18 (finish_course nach AppError fehlt)
    def test_dauer_auch_fuer_gescheiterten_kurs(self) -> None:
        """Wie bei PFERD (_after_pferd → finish_course) bekommt jeder begonnene Kurs eine Dauer, auch einer, der
        mit einem fatalen Fehler endet (kein nächster start_course, der sie nachträgt)."""
        self.session.contents_error[int(self.ads["refId"])] = "sitemaintenance"
        r = self.run_once()
        self.assertEqual(set(r["courses"][self.ads["id"]]), COURSE_KEYS)
        self.assertGreaterEqual(r["courses"][self.ads["id"]]["duration"], 0)

    # R23 (added ohne disk_form)
    def test_plattenform_im_lauf(self) -> None:
        """Ordner liegt zerlegt (NFD) auf der Platte (HFS+, Netzlaufwerk; hier auf APFS nachgestellt): gemeldet
        wird der Pfad, wie readdir/listFiles ihn liefert, sonst passt der Schlüssel in recentChanges() nicht."""
        nfd = unicodedata.normalize("NFD", "Material zur Übung")
        (self.target / self.ads["folder"] / "19. Oktober - 25. Oktober" / nfd).mkdir(parents=True)
        r = self.run_once()
        mine = {a["path"] for a in r["added"] if a["course"] == self.ads["id"]}
        self.assertEqual(mine, set(walk(self.target / self.ads["folder"])))
        self.assertIn(f"19. Oktober - 25. Oktober/{nfd}/Hinweise.pdf", mine)

    # R27 (Fortschritt schreibt keinen Zwischenstand)
    def test_zwischenstand_mit_fortschritt(self) -> None:
        """README: Zwischenstand über run.state(moodleProgress=…); während der Downloads steht er in state.json
        (Grundlage für die Restzeit aus den Bytes)."""
        seen: list[dict[str, Any]] = []

        class Peek(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                if "pluginfile.php" in url:
                    seen.append(json.loads(STATE.read_text()))
                return super().post(url, data, **kw)

        self.use(Peek())
        self.run_once()
        first = next(s for s in seen if s["currentCourse"] == self.ads["id"])
        self.assertTrue(first["running"])
        self.assertEqual(set(first["moodleProgress"]), {"files", "total", "bytes", "totalBytes"})
        self.assertEqual(first["moodleProgress"]["total"], len(ADS["files"]))

    # R29 (cancelled() prüft nur SyncControl, nicht run.cancelled)
    def test_abbruch_ueber_run_cancelled(self) -> None:
        """Mac (M3): Der SIGTERM-Handler setzt in der Moodle-Phase nur `run.cancelled` (kein SyncControl). Der
        laufende Kurs hält an, die übrigen werden nicht mehr versucht."""
        r = sync.Run("manual", self.courses)  # ohne control, wie auf dem Mac

        def sigterm(_s: Any) -> None:
            r.cancelled = True

        self.session.on_contents[int(self.courses[1]["refId"])] = sigterm
        self.sync_courses(r)
        self.assertTrue(r.cancelled)
        self.assertEqual(r.courses[self.ads["id"]]["status"], "done")
        for c in self.courses[1:]:
            self.assertEqual(r.courses[c["id"]]["status"], "cancelled")
        self.assertEqual({a["course"] for a in r.added}, {self.ads["id"]})

    # R30 (offline zählt fremde Probleme mit)
    def test_offline_trotz_ilias_problem_im_selben_lauf(self) -> None:
        """Im selben Run hat PFERD schon ein ILIAS-Problem gemeldet: Moodle ohne Netz ist trotzdem offline (nur die
        eigenen Probleme zählen), und das ILIAS-Problem bleibt stehen."""
        class Offline(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                raise requests.ConnectionError("kein Netz")

        self.use(Offline())
        ilias_problem = {"course": "crs-123", "message": "Error: Could not download file"}
        r = sync.Run("manual", [{"id": "crs-123", "title": "ILIAS-Kurs"}, *self.courses])
        r.problems.append(ilias_problem)
        out = self.sync_courses(r)
        self.assertTrue(out["offline"])
        self.assertEqual(r.problems[0], ilias_problem)

    # R31 (run.current bleibt auf dem letzten Moodle-Kurs)
    def test_kein_moodle_kurs_bleibt_aktuell(self) -> None:
        """Nach sync_courses steht kein Moodle-Kurs mehr als aktueller Kurs im Run (state.json zeigte ihn sonst
        als laufend, bis PFERD den nächsten Kurs meldet)."""
        r = sync.Run("manual", [{"id": "crs-123", "title": "ILIAS-Kurs"}, *self.courses])
        self.sync_courses(r)
        self.assertIsNone(r.current)


class FilesGapTest(unittest.TestCase):
    """Lücken in test_moodle_files (files.py, Abbruch und Fortschritt)."""

    def setUp(self) -> None:
        self.root = tmpdir(self)
        self.dir = self.root / "Uni" / "ADS"
        self.session = FileSession("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]

    def run_sync(self, **kw: Any) -> dict[str, Any]:
        with contextlib.redirect_stderr(io.StringIO()):
            return files.sync_course(self.client, ADS["id"], self.dir, state_dir=self.root / "state",
                                     versions=self.root / "versions", **kw)

    # F1 (Abbruch nicht vor dem Start geprüft)
    def test_kein_request_nach_abbruch_vor_dem_start(self) -> None:
        """Schon abgebrochen, bevor der Download-Thread loslegt: keine Anfrage an Moodle, keine Temp-Datei."""
        remote, _ = files.list_remote(self.client, ADS["id"])
        folder = tmpdir(self)
        with self.assertRaises(files.DownloadStopped):
            files.download(self.client, remote[0], folder, should_stop=lambda: True)
        self.assertEqual(self.session.downloads, [])
        self.assertEqual(list(folder.iterdir()), [])

    # F5 (Byte-Zähler ohne Obergrenze), F9 (zu lange Antwort angenommen)
    def test_zu_lange_antwort(self) -> None:
        """Der Server schickt mehr Bytes als angegeben: Datei verworfen (wie bei zu kurzen), und `bytes` steigt nie
        über `totalBytes` (sonst über 100 % / negative Restzeit)."""
        rel = "Allgemeines/Orga_ADS.pdf"
        path = url_path("ads", rel)
        self.session.override[path] = Resp(200, self.session.body(path) + b"ANGEHAENGT", "application/pdf")
        seen: list[dict[str, int]] = []
        r = self.run_sync(progress=seen.append)
        self.assertIn(f"Moodle: couldn't download {rel} (moodle_error)", r["problems"])
        self.assertFalse((self.dir / rel).exists())
        for p in seen:
            self.assertLessEqual(p["bytes"], p["totalBytes"], p)
        self.assertLessEqual(r["bytes"], seen[-1]["totalBytes"])

    # F7 (finished bei Fehlern nicht gezählt)
    def test_fortschritt_zaehlt_gescheiterte_dateien(self) -> None:
        """Eine Datei scheitert: der Fortschritt endet trotzdem bei „alle Dateien“ (sonst bleibt der Balken stehen)."""
        rel = "Allgemeines/Orga_ADS.pdf"
        self.session.override[url_path("ads", rel)] = Resp(200, ERROR_JSON, "application/json")
        seen: list[dict[str, int]] = []
        r = self.run_sync(progress=seen.append)
        self.assertEqual(len(r["problems"]), 1)
        self.assertEqual(seen[-1]["files"], seen[-1]["total"])
        self.assertEqual(seen[-1]["total"], len(ADS["files"]))

    # F8 (STOP_WAIT 0)
    def test_nach_rueckkehr_laeuft_kein_download_weiter(self) -> None:
        """Nach dem Abbruch kehrt sync_course erst zurück, wenn die Download-Threads angehalten haben (höchstens
        STOP_WAIT): Danach liest kein Thread mehr (der nächste Kurs oder das Ende des Laufs folgt sofort)."""
        rel = "26. Oktober - 1. November/Messdaten_gross.csv"
        path = url_path("ads", rel)
        body = self.session.body(path)
        flag = threading.Event()
        served: list[int] = []

        class Slow(Resp):
            def iter_content(self, size: int) -> Any:
                for i in range(0, len(body), 2):
                    if i == 4:
                        flag.set()       # Abbruch, während dieser Download noch liest
                        time.sleep(1.0)
                    served.append(i)
                    yield body[i:i + 2]

        self.session.override[path] = Slow(200, body, "text/csv")
        r = self.run_sync(cancelled=flag.is_set)
        n = len(served)
        time.sleep(1.3)
        self.assertTrue(r["cancelled"])
        self.assertEqual(len(served), n)  # nach der Rückkehr kein weiterer Block
        self.assertLess(n, len(body) // 2)
        self.assertEqual(list(self.dir.rglob(".*")), [])

    # F11 (Temp-Dateien nach dem Abbruch nicht aufgeräumt)
    def test_fertige_temp_datei_nach_ausnahme_geloescht(self) -> None:
        """Ausnahme im aufrufenden Thread, während der andere Download schon fertig ist, aber noch nicht übernommen:
        seine Temp-Datei wird trotzdem gelöscht (nicht erst beim nächsten Lauf)."""
        class Stop(Exception):
            pass

        def on_applied(kind: str, rel: str, previous: Optional[str]) -> None:
            time.sleep(0.5)  # der zweite Download wird in der Zeit fertig
            raise Stop()

        with self.assertRaises(Stop):
            self.run_sync(on_applied=on_applied)
        self.assertEqual(len(walk(self.dir)), 1)
        self.assertEqual(list(self.dir.rglob(".*")), [])


if __name__ == "__main__":
    unittest.main()

"""Moodle-Lauf über alle Kurse (studi_sync/moodle/run.py): Eintrag in runs.jsonl und state.json wie sync.py.

Offline mit der nachgebauten Sitzung aus test_moodle_files (Fixtures je Kurs), live gegen das Test-Moodle. Geprüft
wird auch der wichtigste Andockpunkt: `recent_changes()` im Python-Port der App erkennt neue Moodle-Dateien.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import io
import json
import os
import shutil
import time
import unicodedata
import unittest
from pathlib import Path
from typing import Any, Optional

import requests

from studi_sync import sync
from studi_sync.appapi import files as appfiles
from studi_sync.common import RUNS, STATE
from studi_sync.moodle import files, run
from studi_sync.moodle.client import (MSG_MAINTENANCE, MSG_MOODLE_ERROR, MSG_POLICY, MSG_TOKEN_INVALID, MoodleClient,
                                      MoodleSite, MoodleToken)
from tests.test_moodle_files import BASE, DUMMY_TOKEN, MANIFEST, FileSession, Resp, tmpdir, walk

# Felder des Eintrags, den sync.py (_sync_logged, `record`) schreibt – feste Liste, nicht aus dem Code gelesen
RECORD_KEYS = {"id", "start", "end", "duration", "trigger", "status", "attempts", "exit", "iliasDown", "courses",
               "initialCourses", "added", "changed", "deleted", "problems"}
COURSE_KEYS = {"title", "status", "added", "changed", "problems", "duration"}
BY_ID = {c["id"]: c for c in MANIFEST["courses"]}


def config_courses(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Kurse, wie sie die Einrichtung in config.json schreiben würde (Ordner je Kurs festgelegt)."""
    return [{"id": f"mdl-{c['id']}", "title": c["title"], "refId": str(c["id"]), "folder": c["key"]}
            for c in manifest["courses"]]


def expected_added(manifest: dict[str, Any]) -> list[dict[str, str]]:
    return sorted(({"course": f"mdl-{c['id']}", "path": f["path"]} for c in manifest["courses"] for f in c["files"]),
                  key=lambda a: (a["course"], a["path"]))


class MultiSession(FileSession):
    """FileSession für alle Kurse: Inhalte je `courseid`; Hooks für Fehler und Beobachtungen je Kurs."""

    def __init__(self) -> None:
        super().__init__("ads")
        self.on_contents: dict[int, Any] = {}   # Kurs-Id → Funktion(session) vor der Antwort
        self.contents_error: dict[int, str] = {}
        self.delay = 0.0       # je Download
        self.list_delay = 0.0  # je Inhaltsabfrage (ein Lauf ohne Neues dauert sonst 0,0 s)

    def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
        if "service-nologin.php" in url:  # öffentliche Konfiguration (der Client fragt sie bei invalidtoken)
            fx = json.loads((Path(tests.__file__).parent / "fixtures/moodle/public_config.json").read_text())
            return Resp(fx["status"], json.dumps(fx["response"]).encode(), fx["contentType"])
        data = dict(data or {})
        if data.get("wsfunction") == "core_course_get_contents":
            time.sleep(self.list_delay)
            cid = int(data["courseid"])
            if cid in self.on_contents:
                self.on_contents[cid](self)
            if cid in self.contents_error:
                body = json.dumps({"exception": "x", "errorcode": self.contents_error[cid], "message": "m"})
                return Resp(200, body.encode(), "application/json")
            self.key = BY_ID[cid]["key"]
        elif "pluginfile.php" in url and self.delay:
            time.sleep(self.delay)
        return super().post(url, data, **kw)


def clean_data() -> None:
    RUNS.unlink(missing_ok=True)
    STATE.unlink(missing_ok=True)
    shutil.rmtree(files.STATE_DIR, ignore_errors=True)


class RunOfflineTest(unittest.TestCase):
    def setUp(self) -> None:
        clean_data()
        self.addCleanup(clean_data)
        self.target = tmpdir(self) / "Uni"
        self.session = MultiSession()
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        self.courses = config_courses(MANIFEST)
        self.log: list[str] = []

    def run_once(self, **kw: Any) -> dict[str, Any]:
        with contextlib.redirect_stderr(io.StringIO()):
            return run.run_once(self.client, self.courses, self.target, log=self.log.append, **kw)

    def runs(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in RUNS.read_text(encoding="utf-8").splitlines()]

    def test_eintrag_wie_sync(self) -> None:
        self.session.delay = 0.12  # damit jeder Kurs eine messbare Dauer hat
        self.session.list_delay = 0.12
        r1 = self.run_once()
        self.assertEqual(set(r1), RECORD_KEYS)
        self.assertEqual((r1["status"], r1["trigger"], r1["attempts"], r1["exit"], r1["iliasDown"]),
                         ("ok", "manual", 1, 0, False))
        ids = [c["id"] for c in self.courses]
        self.assertEqual(r1["initialCourses"], sorted(ids))  # leere Ordner = erster Import
        self.assertEqual(sorted(r1["added"], key=lambda a: (a["course"], a["path"])), expected_added(MANIFEST))
        self.assertEqual((r1["changed"], r1["deleted"], r1["problems"]), ([], [], []))
        for cid, c in r1["courses"].items():
            with self.subTest(course=cid):
                self.assertEqual(set(c), COURSE_KEYS)
                self.assertEqual(c["status"], "done")
                self.assertEqual(c["added"], len(BY_ID[int(cid[4:])]["files"]))
                self.assertGreater(c["duration"], 0)
        self.assertEqual(self.runs(), [json.loads(json.dumps(r1))])  # genau eine Zeile, gleicher Inhalt
        self.assertEqual({k: v for k, v in json.loads(STATE.read_text()).items() if k != "lastEnd"},
                         {"running": False, "lastStatus": "ok"})
        for c in self.courses:  # Pfade = Dateien auf der Platte im Kursordner
            self.assertEqual(set(walk(self.target / c["folder"])),
                             {a["path"] for a in r1["added"] if a["course"] == c["id"]})

        r2 = self.run_once(trigger="auto")
        self.assertEqual((r2["status"], r2["initialCourses"], r2["added"], r2["changed"]), ("ok", [], [], []))
        history = sync.course_history()  # Restzeit wie bei ILIAS: Kursdauern aus normalen Läufen
        self.assertEqual(set(history), set(ids))

    def test_neue_datei_wird_new_in_der_app(self) -> None:
        """recent_changes() aus dem Python-Port der App (gleiche Regel wie backend.js) erkennt die Moodle-Datei als
        neu; der Schlüssel `<Kurs>\\0<Pfad>` passt zu dem, was listFiles von der Platte liest (Datei, die Moodle
        zerlegt (NFD) gespeichert hat)."""
        self.run_once()
        self.assertEqual(appfiles.recent_changes()[0], set())  # erster Import zählt nicht als neu
        bwl = next(c for c in self.courses if c["folder"] == "bwl")
        nfd = next(f["path"] for f in BY_ID[int(bwl["refId"])]["files"]
                   if unicodedata.normalize("NFC", f["filename"]) != f["filename"])
        (self.target / "bwl" / nfd).unlink()
        r = self.run_once()
        self.assertEqual(r["added"], [{"course": bwl["id"], "path": nfd}])
        on_disk = {f"{bwl['id']}\x00{rel}" for rel in walk(self.target / "bwl")}
        added, _changed = appfiles.recent_changes()
        self.assertEqual(added, {f"{bwl['id']}\x00{nfd}"})
        self.assertTrue(added <= on_disk)

    def test_geaenderte_datei_mit_vorgaenger(self) -> None:
        self.run_once()
        ads = next(c for c in self.courses if c["folder"] == "ads")
        rel = "12. Oktober - 18. Oktober/Übungsblatt_2.pdf"
        cmid = next(f["cmid"] for f in BY_ID[int(ads["refId"])]["files"] if f["path"] == rel)
        for sec in json.loads((Path(tests.__file__).parent / "fixtures/moodle/contents_ads.json").read_text())["response"]:
            for mod in sec["modules"]:
                if mod["id"] == cmid:
                    path = mod["contents"][0]["fileurl"].split("8360", 1)[1].split("?")[0]
        self.session.version[path] = 2
        self.session.bump_time[path] = 60
        r = self.run_once()
        self.assertEqual(len(r["changed"]), 1)
        ch = r["changed"][0]
        self.assertEqual((ch["course"], ch["path"]), (ads["id"], rel))
        self.assertTrue(Path(ch["previous"]).is_file())
        self.assertEqual(r["courses"][ads["id"]]["changed"], 1)
        _added, changed = appfiles.recent_changes()
        self.assertEqual(changed, {f"{ads['id']}\x00{rel}": ch["previous"]})

    def test_state_waehrend_des_laufs(self) -> None:
        seen: dict[str, Any] = {}
        second = self.courses[1]

        def look(_s: Any) -> None:
            seen.update(json.loads(STATE.read_text()))

        self.session.on_contents[int(second["refId"])] = look
        self.run_once()
        self.assertTrue(seen["running"])
        self.assertEqual(seen["currentCourse"], second["id"])
        self.assertEqual(seen["courses"][second["id"]]["status"], "running")
        self.assertEqual(seen["courses"][self.courses[0]["id"]]["status"], "done")
        self.assertEqual(seen["order"], [c["id"] for c in self.courses])
        self.assertEqual(set(seen["initialCourses"]), {c["id"] for c in self.courses})

    def test_fehler_in_einem_kurs(self) -> None:
        bad = self.courses[1]
        self.session.contents_error[int(bad["refId"])] = "invalidrecord"
        r = self.run_once()
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["courses"][bad["id"]]["status"], "error")
        self.assertEqual(r["problems"], [{"course": bad["id"], "message": MSG_MOODLE_ERROR}])
        for c in self.courses:
            if c is not bad:
                self.assertEqual(r["courses"][c["id"]]["status"], "done")

    def test_abgelaufene_anmeldung(self) -> None:
        self.session.contents_error[int(self.courses[0]["refId"])] = "invalidtoken"
        r = self.run_once()
        self.assertEqual(r["status"], "login")
        self.assertEqual(r["problems"], [{"course": self.courses[0]["id"], "message": MSG_TOKEN_INVALID}])
        self.assertEqual({c["status"] for c in r["courses"].values()}, {"error"})  # Rest nicht mehr versucht
        self.assertEqual(r["added"], [])

    def test_offline(self) -> None:
        class Offline(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                raise requests.ConnectionError("kein Netz")

        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=Offline())  # type: ignore[arg-type]
        r = self.run_once()
        self.assertEqual(r["status"], "offline")
        self.assertEqual(r["problems"], [{"course": None, "message": "Can't reach Moodle"}])

    def test_abbrechen_mit_synccontrol(self) -> None:
        control = sync.SyncControl()
        second = self.courses[1]
        self.session.on_contents[int(second["refId"])] = lambda s: control.cancel()
        r = self.run_once(control=control)
        self.assertEqual(r["status"], "cancelled")
        self.assertEqual(r["courses"][self.courses[0]["id"]]["status"], "done")
        for c in self.courses[1:]:
            self.assertEqual(r["courses"][c["id"]]["status"], "cancelled")
        self.assertEqual({a["course"] for a in r["added"]}, {self.courses[0]["id"]})
        self.assertEqual(json.loads(STATE.read_text())["lastStatus"], "cancelled")

    def test_abbruch_waehrend_einer_haengenden_abfrage(self) -> None:
        """Abbruch, während die Abfrage eines Kurses hängt und dann mit einem Netzfehler endet: Kurs `cancelled`,
        kein Problem, Lauf `cancelled` (ergänzt R15, Skeptiker: vorher Kurs `error`)."""
        control = sync.SyncControl()
        second = self.courses[1]

        def hang_then_fail(_s: Any) -> None:
            control.cancel()
            raise requests.ConnectionError("Lese-Timeout nach dem Abbruch")

        self.session.on_contents[int(second["refId"])] = hang_then_fail
        r = self.run_once(control=control)
        self.assertEqual(r["status"], "cancelled")
        self.assertEqual(r["courses"][second["id"]]["status"], "cancelled")
        self.assertEqual(r["problems"], [])

    def test_kaputter_kurseintrag(self) -> None:
        self.courses[0] = {**self.courses[0], "refId": "abc"}
        r = self.run_once()
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["courses"][self.courses[0]["id"]]["status"], "error")
        self.assertEqual(r["courses"][self.courses[1]["id"]]["status"], "done")

    def test_ohne_schreiben(self) -> None:
        r = self.run_once(write=False)
        self.assertEqual(r["status"], "ok")
        self.assertFalse(RUNS.exists())
        self.assertFalse(STATE.exists())  # auch kein Zwischenstand „running“ (Prüfer R14)

    def test_unerwartete_ausnahme_in_einem_kurs(self) -> None:
        """Kursordner ist eine Datei (oder Platte voll): nur dieser Kurs scheitert, der Lauf wird eingetragen, das
        bis dahin Übernommene geht nicht verloren (Prüfer R14)."""
        bad = self.courses[1]
        self.target.mkdir(parents=True)
        (self.target / bad["folder"]).write_text("ich bin eine Datei")
        r = self.run_once()
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["courses"][bad["id"]]["status"], "error")
        self.assertEqual(r["problems"], [{"course": bad["id"], "message": run.MSG_COURSE_FAILED}])
        for c in self.courses:
            if c is not bad:
                self.assertEqual(r["courses"][c["id"]]["status"], "done")
        self.assertEqual(len(self.runs()), 1)
        self.assertFalse(json.loads(STATE.read_text())["running"])

    def test_netz_faellt_mittendrin_aus(self) -> None:
        """Erster Kurs fertig, dann kein Netz mehr: Status offline wie bei ILIAS (alle Probleme sind Netzfehler),
        der fertige Kurs bleibt done, die übrigen werden nicht mehr versucht (Prüfer R14)."""
        state = {"n": 0}

        class Drops(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                if (data or {}).get("wsfunction") == "core_course_get_contents":
                    state["n"] += 1
                    if state["n"] > 1:
                        raise requests.ConnectionError("weg")
                return super().post(url, data, **kw)

        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=Drops())  # type: ignore[arg-type]
        r = self.run_once()
        self.assertEqual(r["status"], "offline")
        self.assertEqual(r["courses"][self.courses[0]["id"]]["status"], "done")
        self.assertEqual(state["n"], 2)  # nach dem ersten Netzfehler kein weiterer Kurs
        self.assertEqual(len(r["problems"]), 1)

    def test_netz_faellt_beim_laden_aus(self) -> None:
        class NoFiles(MultiSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                if "pluginfile.php" in url:
                    raise requests.ConnectionError("weg")
                return super().post(url, data, **kw)

        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=NoFiles())  # type: ignore[arg-type]
        r = self.run_once()
        self.assertEqual(r["status"], "offline")
        self.assertEqual(r["added"], [])

    def test_wartung_bricht_lauf_ab(self) -> None:
        self.session.contents_error[int(self.courses[0]["refId"])] = "sitemaintenance"
        r = self.run_once()
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["problems"], [{"course": self.courses[0]["id"], "message": MSG_MAINTENANCE}])
        self.assertEqual({c["status"] for c in r["courses"].values()}, {"error"})

    def test_konto_fehler_bricht_lauf_ab(self) -> None:
        """Falsches Passwort bzw. gelöschtes Konto gilt für alle Kurse: nach dem ersten Kurs kein weiterer Versuch,
        ein Problem, Status login (ergänzt R15)."""
        calls: list[int] = []
        first = int(self.courses[0]["refId"])
        self.session.on_contents = {int(c["refId"]): (lambda s, cid=int(c["refId"]): calls.append(cid))
                                    for c in self.courses}
        self.session.contents_error[first] = "wsaccessuserdeleted"
        r = self.run_once()
        self.assertEqual(calls, [first])
        self.assertEqual(r["status"], "login")
        self.assertEqual(len(r["problems"]), 1)

    def test_richtlinie_ist_kein_anmeldeproblem(self) -> None:
        """Richtlinie nicht akzeptiert: Status error mit Text, nicht login (sonst zeigt die App „Sign in again“ und
        sperrt den Abruf, obwohl das Token gilt; Prüfer R14)."""
        self.session.contents_error[int(self.courses[0]["refId"])] = "sitepolicynotagreed"
        r = self.run_once()
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["problems"][0]["message"], MSG_POLICY)

    def test_fremde_kurse_im_lauf_bleiben_unberuehrt(self) -> None:
        """Im selben Run warten ILIAS-Kurse auf PFERD: sync_courses ändert nur die eigenen (Prüfer R14)."""
        ilias = {"id": "crs-123", "title": "ILIAS-Kurs"}
        r = sync.Run("manual", [ilias, *self.courses])
        with contextlib.redirect_stderr(io.StringIO()):
            run.sync_courses(r, self.client, self.courses, self.target)
        self.assertEqual(r.courses["crs-123"]["status"], "waiting")
        self.assertEqual(r.live, {})  # nichts doppelt über run.live (_after_pferd übernähme es noch einmal)
        self.assertEqual({r.courses[c["id"]]["status"] for c in self.courses}, {"done"})

    def test_moodle_id_streng(self) -> None:
        self.assertEqual(run.moodle_id({"id": "mdl-86", "refId": "86"}), 86)
        self.assertEqual(run.moodle_id({"id": "mdl-86"}), 86)
        for bad in ({"id": "crs-86", "refId": "86"}, {"id": "mdl-87", "refId": "86"}, {"id": "mdl-1_000"},
                    {"id": "mdl-\u0661\u0662"}, {"id": "mdl-0"}, {"id": "mdl-"}, {"id": 86}, {}):
            with self.subTest(course=bad):
                with self.assertRaises(ValueError):
                    run.moodle_id(bad)


class RunLiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)
        clean_data()
        self.addCleanup(clean_data)

    def test_lauf_gleich_manifest(self) -> None:
        manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())
        site = MoodleSite(self.url)
        token = site.login_password("student1", "ordo-test-PW-1")
        client = MoodleClient(site.url, token)
        target = tmpdir(self) / "Uni"
        err = io.StringIO()
        log: list[str] = []
        try:
            with contextlib.redirect_stderr(err):
                r1 = run.run_once(client, config_courses(manifest), target, log=log.append)
                r2 = run.run_once(client, config_courses(manifest), target, log=log.append)
        finally:
            client.close()
            site.close()
        self.assertEqual(set(r1), RECORD_KEYS)
        self.assertEqual((r1["status"], r1["problems"]), ("ok", []))
        self.assertEqual(sorted(r1["added"], key=lambda a: (a["course"], a["path"])), expected_added(manifest))
        self.assertEqual((r2["status"], r2["added"], r2["changed"], r2["initialCourses"]), ("ok", [], [], []))
        for p in (RUNS, STATE):
            self.assertNotIn(token.token, p.read_text())
        self.assertNotIn(token.token, err.getvalue() + "\n".join(log))
        self.assertFalse([p for p in target.rglob(".*")])


if __name__ == "__main__":
    unittest.main()

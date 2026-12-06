"""Weiche Teil 2a gegen das Test-Moodle (M3, Runde 25): die Moodle-Phase in sync.py.

Der Lauf läuft wie in der App als eigener Prozess über tests/golden_sync.py: ILIAS ist durch PFERDs Crawler „local“
ersetzt, das Netz ist bis auf den eigenen Rechner gesperrt, der Schlüsselbund ist aufzeichnend; für den Dienst
„Ordo Moodle“ liefert er ein Token des Test-Moodles aus einer Datei (GOLDEN_MOODLE_SECRET_FILE, nur Dummy-Konto).
Braucht MOODLE_TEST_URL (sonst übersprungen, gesetzt aber nicht erreichbar → Fehler) und hält die geteilte Sperre.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import os
import signal
import time
import unittest
from typing import Any

from studi_sync.moodle.client import MoodleSite
from tests.test_golden_ilias import Workspace, kill_group, wait_for
from tests.test_moodle_run import config_courses, expected_added

PASSWORD = "ordo-test-PW-1"  # Dummy-Passwort des Test-Moodles (README „Test-Moodle“), nie ein echtes Konto


class WeicheMoodleLiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)  # geteilte Sperre für den ganzen Test, der Unterprozess läuft darin
        self.manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())
        site = MoodleSite(self.url)
        try:
            self.token = site.login_password("student1", PASSWORD).token
        finally:
            site.close()
        self.expected = expected_added(self.manifest)
        self.deadlines_expected = sum(1 for c in self.manifest["courses"] for d in c.get("deadlines", [])
                                      if d.get("expected") != "none") + \
            sum(len(c.get("events", [])) for c in self.manifest["courses"])

    def workspace(self, name: str, secret: dict[str, Any], with_ilias: bool = False) -> tuple[Workspace, dict[str, str]]:
        ws = Workspace(name)
        if with_ilias:
            ws.put("101/Blatt 1.txt", "A\n", mtime=1_790_000_100)
            ws.put("202/Blatt 1.txt", "B\n", mtime=1_790_000_200)
        else:
            for c in ws.config["courses"]:
                c["selected"] = False
            del ws.config["username"]  # nur Moodle: kein ILIAS-Konto
        ws.config["courses"] += [{**c, "source": "moodle", "kind": "crs", "selected": True}
                                 for c in config_courses(self.manifest)]
        ws.config["moodle"] = {"enabled": True, "url": self.url, "username": "student1", "login": "password"}
        ws.save_config()
        secret_file = ws.root / "moodle-secret.json"
        secret_file.write_text(json.dumps(secret))
        secret_file.chmod(0o600)
        return ws, {"GOLDEN_MOODLE_SECRET_FILE": str(secret_file)}

    def moodle_added(self, run: dict[str, Any]) -> list[dict[str, str]]:
        return sorted((a for a in run["added"] if a["course"].startswith("mdl-")), key=lambda a: (a["course"], a["path"]))

    def assert_no_secret(self, ws: Workspace, snap: dict[str, Any]) -> None:
        texts = [json.dumps(snap), *(p.read_text(errors="replace") for p in ws.data.rglob("*")
                                     if p.is_file() and p.suffix in (".json", ".jsonl", ".log", ".cfg"))]
        for text in texts:
            self.assertNotIn(self.token, text)
            self.assertNotIn(PASSWORD, text)

    def test_nur_moodle_wie_manifest(self) -> None:
        ws, env = self.workspace("live-nur-moodle", {"token": self.token})
        snap = ws.run(**env)
        run = snap["runs"][0]
        self.assertEqual((snap["rc"], run["status"], run["moodleLogin"], run["problems"]), (0, "ok", False, []), snap)
        self.assertEqual(self.moodle_added(run), self.expected)
        self.assertEqual(sorted(run["courses"]), sorted(f"mdl-{c['id']}" for c in self.manifest["courses"]))
        self.assertTrue(all(c["status"] == "done" for c in run["courses"].values()))
        # nie der ILIAS-Weg
        self.assertEqual((snap["calls"]["ilias.login"], snap["calls"]["pferdCfg"], snap["calls"]["wait_for_network"]),
                         ([], [], []))
        self.assertFalse([k for k in snap["calls"]["keyring"] if k[1] != "Ordo Moodle"])
        self.assertEqual((snap["calls"]["http"], snap["calls"]["blocked"]), ([], {}))
        self.assertGreater(snap["calls"]["httpLocal"], 0)
        # Seite erreichbar: das Warten vor dem Abruf (R35) prüft einmal und wartet nicht
        self.assertFalse([line for line in snap["log"] if line.startswith("Moodle nicht erreichbar")], snap["log"])
        # Fristen aus Moodle im selben Lauf
        deadlines = json.loads((ws.data / "moodle-deadlines.json").read_text())
        self.assertEqual(len(deadlines["deadlines"]), self.deadlines_expected)
        self.assertIn(f"Fristen aus Moodle: {self.deadlines_expected}", snap["log"])
        self.assertEqual(snap["state"], {"running": False, "lastEnd": "<t>", "lastStatus": "ok"})
        # keine ILIAS-Schritte (Fristen vorab, ILIAS-Kalender, Lernmodule), auch nicht als gescheiterter Versuch
        ilias_lines = [line for line in snap["log"] if line.startswith(
            ("Fristen vorab", "Fristen aus dem ILIAS-Kalender", "Fristen konnten", "Lernmodule", "<PFERD>"))]
        self.assertEqual(ilias_lines, [])
        self.assert_no_secret(ws, snap)
        # zweiter Lauf: nichts Neues, kein erster Import mehr
        again = ws.run(**env)["runs"][0]
        self.assertEqual((again["status"], again["added"], again["changed"], again["initialCourses"]), ("ok", [], [], []))

    def test_ilias_und_moodle_in_einem_lauf(self) -> None:
        ws, env = self.workspace("live-gemischt", {"token": self.token}, with_ilias=True)
        snap = ws.run(**env)
        run = snap["runs"][0]
        self.assertEqual(run["status"], "ok", snap)
        self.assertEqual(sorted(a["path"] for a in run["added"] if not a["course"].startswith("mdl-")),
                         ["Blatt 1.txt", "Blatt 1.txt"])
        self.assertEqual(self.moodle_added(run), self.expected)
        cfg_text = snap["calls"]["pferdCfg"][0]
        self.assertFalse([c for c in run["courses"] if c.startswith("mdl-") and f"[crawl:{c}]" in cfg_text])
        self.assertEqual(run["courses"]["crs-101"]["status"], "done")
        self.assertIn("<PFERD>", snap["log"])
        self.assert_no_secret(ws, snap)

    def test_stop_in_der_moodle_phase(self) -> None:
        """SIGTERM an die pid aus state.json, während Moodle-Dateien laden: nur das Flag (keine Ausnahme mitten in den
        Downloads), Lauf endet sauber als cancelled, fertige Dateien bleiben und stehen im Eintrag."""
        ws, env = self.workspace("live-stop", {"token": self.token})
        proc = ws.start(GOLDEN_MOODLE_SLOW="0.3", **env)
        try:
            def moodle_running() -> bool:
                st = ws.state()
                cur = st.get("currentCourse") or ""
                return cur.startswith("mdl-") and (st.get("courses") or {}).get(cur, {}).get("added", 0) >= 1
            wait_for(moodle_running, timeout=60)
            mid = ws.state()
            self.assertEqual(mid["pid"], proc.pid)  # vor dem Signal: nie einen fremden Prozess treffen
            # Zwischenstand: noch nicht gestartete Moodle-Kurse sind „waiting“, nicht schon „error“ (_after_pferd lässt
            # Moodle-Kurse in Ruhe, Skeptiker R27)
            self.assertNotIn("error", [c["status"] for k, c in mid["courses"].items() if k.startswith("mdl-")])
            self.assertIn("waiting", [c["status"] for k, c in mid["courses"].items() if k.startswith("mdl-")])
            t0 = time.time()
            os.kill(mid["pid"], signal.SIGTERM)
            out, err = proc.communicate(timeout=60)
        finally:
            kill_group(proc)
        took = time.time() - t0
        snap = ws.snapshot(proc.returncode, out, err)
        run = snap["runs"][0]
        self.assertEqual((snap["rc"], run["status"]), (0, "cancelled"), snap)
        self.assertNotIn("stderr", snap)  # keine Ausnahme
        self.assertEqual(snap["state"], {"running": False, "lastEnd": "<t>", "lastStatus": "cancelled"})
        statuses = [c["status"] for c in run["courses"].values()]
        self.assertIn("cancelled", statuses)
        self.assertTrue(set(statuses) <= {"done", "cancelled"}, statuses)
        on_disk = {(cid, path) for cid, path in ((f"mdl-{c['id']}", p.removeprefix(c["key"] + "/"))
                                                 for c in self.manifest["courses"] for p in snap["tree"]
                                                 if p.startswith(c["key"] + "/"))}
        self.assertEqual({(a["course"], a["path"]) for a in run["added"]}, on_disk)
        self.assertTrue(0 < len(on_disk) < len(self.expected), len(on_disk))
        self.assertFalse([h for h in snap["hidden"] if ".ordo-part" in h], snap["hidden"])  # keine halben Dateien
        self.assertLess(took, 10)

    def test_abgelaufenes_token_still_neu(self) -> None:
        """Ungültiges Token, aber Passwort-Anmeldung mit Passwort im Schlüsselbund: der Client holt einmal still ein
        neues Token, speichert es (Schlüsselbund) und der Lauf ist ok."""
        ws, env = self.workspace("live-neu-anmelden", {"token": "0" * 32, "password": PASSWORD})
        snap = ws.run(**env)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["moodleLogin"]), ("ok", False), snap)
        self.assertEqual(self.moodle_added(run), self.expected)
        self.assertIn(["set", "Ordo Moodle", "student1@localhost:8360"], snap["calls"]["keyring"])
        self.assertNotIn(PASSWORD, json.dumps(snap))

    def test_falsches_passwort_nie_status_login(self) -> None:
        """Token ungültig, Passwort falsch: Moodle-Anmeldung nötig → `moodleLogin` und Status „error“, nie „login“
        (der führt die App zur ILIAS-Anmeldung und sperrt den Abruf)."""
        ws, env = self.workspace("live-falsch", {"token": "0" * 32, "password": "falsch-für-den-Test"})
        snap = ws.run(**env)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["moodleLogin"]), ("error", True), snap)
        self.assertEqual(self.moodle_added(run), [])
        self.assertEqual(snap["tree"], {})
        self.assertNotIn("falsch-für-den-Test", json.dumps(snap))


    def test_mitteilungen_nennen_die_quelle(self) -> None:
        """R34: Automatischer Lauf bei geschlossener App: neue Dateien „from Moodle“ bzw. „from ILIAS and Moodle“
        (ohne Moodle wie bisher „from ILIAS“, Golden-Test); fehlt nur die Moodle-Anmeldung, sagt die Mitteilung das."""
        ws, env = self.workspace("live-mitteilung", {"token": self.token})
        notes = ws.run("--auto", GOLDEN_NOTIFY="1", **env)["calls"]["notify"]
        self.assertEqual(notes[0], f"{len(self.expected)} new files from Moodle")
        ws, env = self.workspace("live-mitteilung-gemischt", {"token": self.token}, with_ilias=True)
        notes = ws.run("--auto", GOLDEN_NOTIFY="1", **env)["calls"]["notify"]
        self.assertEqual(notes[0], f"{len(self.expected) + 2} new files from ILIAS and Moodle")
        ws, env = self.workspace("live-mitteilung-falsch", {"token": "0" * 32, "password": "falsch-für-den-Test"})
        notes = ws.run("--auto", GOLDEN_NOTIFY="1", **env)["calls"]["notify"]
        self.assertEqual(notes[0], "Your Moodle sign-in has expired. Please sign in again in Ordo.")
        # bewusst abgemeldet (Konto ohne Anmeldeart, wie nach moodleLogout): keine Mitteilung dazu
        ws, env = self.workspace("live-mitteilung-abgemeldet", {})
        del ws.config["moodle"]["login"]
        ws.save_config()
        snap = ws.run("--auto", GOLDEN_NOTIFY="1", **env)
        self.assertEqual((snap["runs"][0]["status"], snap["runs"][0]["moodleLogin"]), ("error", True))
        self.assertFalse([n for n in snap["calls"]["notify"] if "Moodle" in n or "Couldn't" in n], snap["calls"]["notify"])

    def test_ilias_offline_moodle_ok(self) -> None:
        """ILIAS nicht erreichbar, Moodle schon: Status „error“ (nicht offline), die ILIAS-Kurse sind „error“ mit Text
        (sonst zeigt die App gar keinen Hinweis), die Moodle-Kurse sind fertig (Prüfer R25)."""
        ws, env = self.workspace("live-ilias-offline", {"token": self.token}, with_ilias=True)
        snap = ws.run(GOLDEN_OFFLINE="1", GOLDEN_FAST_CLOCK="1", **env)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["iliasDown"]), ("error", False), snap)
        for cid in ("crs-101", "grp-202"):
            self.assertEqual((run["courses"][cid]["status"], run["courses"][cid]["problems"]), ("error", ["Can't reach ILIAS"]))
        self.assertTrue(all(c["status"] == "done" for k, c in run["courses"].items() if k.startswith("mdl-")))
        self.assertEqual(self.moodle_added(run), self.expected)

    def test_ipad_im_selben_prozess(self) -> None:
        """iPad-Weg: sync.sync() im selben Prozess mit SyncControl (kein Unterprozess, kein SIGTERM), Schlüssel im
        Schlüsselbund des Prozesses; die Vorprüfung lässt den reinen Moodle-Abruf mit Schalter an zu."""
        from studi_sync import sync as sync_mod
        from studi_sync.appapi import session
        from studi_sync.common import CONFIG, RUNS, STATE
        from studi_sync.moodle import credentials
        from studi_sync.moodle import files as mfiles
        from studi_sync.moodle.client import MoodleToken
        from studi_sync.moodle.deadlines import MOODLE_DEADLINES

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        target = tests.TEST_ROOT / "live-ipad" / "Uni"
        cfg = {k: v for k, v in json.loads(saved).items() if k != "username"}
        cfg.update(targetDir=str(target), moodle={"enabled": True, "url": self.url, "username": "student1",
                                                   "login": "password"},
                   courses=[{**c, "source": "moodle", "kind": "crs", "selected": True}
                            for c in config_courses(self.manifest)])
        CONFIG.write_text(json.dumps(cfg))
        credentials.save(self.url, "student1", MoodleToken(self.token))
        self.addCleanup(credentials.delete, self.url, "student1")
        for f in (RUNS, STATE, MOODLE_DEADLINES):
            self.addCleanup(f.unlink, missing_ok=True)
        import shutil
        self.addCleanup(shutil.rmtree, mfiles.STATE_DIR, True)
        self.assertIsNone(session._precheck())
        record = sync_mod.sync(False, control=sync_mod.SyncControl())
        self.assertEqual((record["status"], record["moodleLogin"]), ("ok", False))
        self.assertEqual(self.moodle_added(record), self.expected)
        self.assertEqual(len(json.loads(MOODLE_DEADLINES.read_text())["deadlines"]), self.deadlines_expected)


class FristenAbbruchTest(unittest.TestCase):
    """Abbruch während der Moodle-Fristen (Prüfer R25): vor jeder Abfrage wird das Flag gefragt, die alte Datei bleibt."""

    def test_stop_vor_jeder_abfrage(self) -> None:
        from studi_sync.moodle import deadlines as md
        from tests.test_moodle_deadlines import MANIFEST, RECORDED, FixtureClient

        md.MOODLE_DEADLINES.write_text('{"alt": true}')
        self.addCleanup(md.MOODLE_DEADLINES.unlink, missing_ok=True)
        client = FixtureClient()
        calls: list[str] = []
        real = client.call

        def counting(function: str, **params: Any) -> Any:
            calls.append(function)
            return real(function, **params)

        client.call = counting  # type: ignore[method-assign]
        ids = [c["id"] for c in MANIFEST["courses"]]
        with self.assertRaises(md.DeadlinesStopped):
            md.refresh(client, ids, RECORDED, stop=lambda: len(calls) >= 1)  # type: ignore[arg-type]
        self.assertEqual(len(calls), 1)  # nach der ersten Abfrage nichts mehr gefragt
        self.assertEqual(md.MOODLE_DEADLINES.read_text(), '{"alt": true}')
        result = md.refresh(client, ids, RECORDED, stop=lambda: False)  # type: ignore[arg-type]
        self.assertTrue(result["deadlines"])

    def test_keine_fristen_nach_abbruch_im_lauf(self) -> None:
        """Wird während der Dateien abgebrochen, fragt sync_in_run die Fristen gar nicht erst."""
        from unittest import mock

        from studi_sync import sync as sync_mod
        from studi_sync.moodle import deadlines as md
        from studi_sync.moodle import run as mrun

        courses = [{"id": "mdl-86", "refId": "86", "title": "Analysis", "folder": "Analysis"}]
        run = sync_mod.Run("manual", courses)
        run.state = lambda **extra: None  # type: ignore[method-assign]

        def cancel_during(r: Any, *_a: Any, **_k: Any) -> dict[str, Any]:
            r.cancelled = True
            return {"login": False, "offline": False, "fatal": None, "network": 0}

        refreshed: list[Any] = []
        with mock.patch.object(mrun, "open_client", lambda _cfg: mock.Mock()), \
                mock.patch.object(mrun, "sync_courses", cancel_during), \
                mock.patch.object(md, "refresh", lambda *a, **k: refreshed.append(a)):
            mrun.sync_in_run(run, {}, courses, tests.TEST_ROOT / "abbruch-fristen")
        self.assertEqual(refreshed, [])


if __name__ == "__main__":
    unittest.main()
